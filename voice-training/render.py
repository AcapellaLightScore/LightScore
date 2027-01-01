"""Sings a phrase with a trained voice: lyrics and notes in, a WAV file out. Uses the ONNX export
(variance: linguistic encoder, durations, pitch; acoustic: mel spectrogram) and a NSF-HiFiGAN vocoder
checkpoint (DiffSinger's community vocoder, run with DiffSinger's own model code).

  python render.py SCORE.txt OUT.wav --model ONNX_DIR --vocoder VOCODER_DIR --diffsinger DIFFSINGER_DIR

SCORE.txt, one word per line (tab- or space-separated), ' #' starts a comment:
  lang  bpm               first line: the language (de or en) and the tempo
  word  NOTE[,NOTE…]  BEATS[,BEATS…]
One note per sung syllable (vowel) of the word, each with its length in beats; a word with more
syllables than notes repeats its last note. Several notes on one syllable (a melisma) are joined
with '~', their beats too: 'rise  D3~B2  1~2'. 'rest BEATS' is a pause, 'breath BEATS' a breath.
Notes as C3, F#2, Bb2 (cents allowed: E2+20).
"""
import argparse, glob, json, os, re, sys
import numpy as np
import onnxruntime as ort
import soundfile as sf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from g2p import ENGLISH_MARK, G2P, VOCABLE, fetch_german_dict, words_of  # noqa: E402
from phones import is_vowel  # noqa: E402
from phrases import gain_curve  # noqa: E402

RATE, HOP = 44100, 512
PEAK = 0.9          # every rendered voice is scaled so that its loudest sample sits here
FRAME = HOP / RATE
NAMES = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}


def midi_of(note: str) -> float:
    m = re.match(r'^([A-G])([#b]?)(-?\d)([+-]\d+)?$', note)
    if not m:
        raise SystemExit(f'not a note: {note}')
    v = NAMES[m.group(1)] + {'#': 1, 'b': -1, '': 0}[m.group(2)] + 12 * (int(m.group(3)) + 1)
    return v + (int(m.group(4)) / 100 if m.group(4) else 0)


def frames(seconds: float) -> int:
    return max(1, int(round(seconds / FRAME)))


def read_score(path: str):
    # '#' starts a comment at the line's start or after a space (F#3 is a note).
    rows = [re.sub(r'(^|\s)#.*$', '', l).split() for l in open(path, encoding='utf-8')]
    rows = [r for r in rows if r]
    lang, bpm = rows[0][0], float(rows[0][1])
    beat = 60.0 / bpm
    items = []
    for r in rows[1:]:
        if r[0] == 'dyn':
            # Loudness from here on, in dB against mf; 'ramp': reached by a line from the point before.
            items.append(('dyn', float(r[1]), len(r) > 2 and r[2] == 'ramp'))
            continue
        if r[0] in ('rest', 'breath'):
            items.append((r[0], [], [[float(r[1]) * beat]]))
        else:
            notes = [n.split('~') for n in r[1].split(',')]
            beats = [[float(b) * beat for b in x.split('~')] for x in r[2].split(',')]
            if len(beats) == 1 and len(notes) > 1:
                beats = beats * len(notes)
            items.append((r[0], notes, beats))
    return lang, items


# Phones the readings know but the voices never sang (Latin and foreign words): the nearest one they did.
NEAREST = {'de/e': ['de/eː'], 'de/i': ['de/iː'], 'de/o': ['de/oː'], 'de/ø': ['de/øː'], 'de/u': ['de/uː'],
           'de/ʒ': ['en/zh', 'de/ʃ'], 'de/dʒ': ['en/jh', 'de/tʃ'], 'de/w': ['en/w', 'de/v'], 'de/r': ['de/ʁ'], 'de/ɾ': ['de/ʁ'],
           'de/c': ['de/k'], 'de/cʰ': ['de/k'], 'de/ɟ': ['de/ɡ'], 'de/ʎ': ['de/l'], 'de/ɫ': ['de/l'], 'de/ɱ': ['de/m'],
           'de/n̩': ['de/n'], 'de/m̩': ['de/m'], 'de/l̩': ['de/l'], 'de/kʰ': ['de/k'], 'de/pʰ': ['de/p'], 'de/tʰ': ['de/t']}


def name_of(lang: str, p: str, ph_map: dict) -> str:
    """A phone's name in the voice's phone set. English unstressed AH is a schwa: en/ax where the voice
    has it (v2); bass-v1 merged it with stressed AH (a full "ah"), so there the German schwa stands in."""
    if lang == 'en' and p.lower() == 'ah0':
        for cand in ('en/ax', 'de/ə'):
            if cand in ph_map:
                return cand
    name = f'{lang}/{p.rstrip("012")}'
    return name if name in ph_map else next((c for c in NEAREST.get(name, []) if c in ph_map), name)


def vowel(p: str) -> bool:
    """A phone of the voice's set ('en/ey', 'de/ə') is a vowel by its own language: English singing
    borrows the German schwa (name_of), and read as English it was no vowel, so the syllable was lost
    ("a-way": the a slid onto "throw cares", "Christ-mas": the mas came a bar late)."""
    tag, _, ph = p.partition('/')
    return bool(ph) and is_vowel(tag, ph)


class Marks:
    """What build() knows of the phones beyond their groups, by place in seq (groups: by index)."""
    def __init__(self):
        self.onsets = set()     # the consonants that start a word before its vowel: the S and p of Spatz
        self.glides = set()     # a vocalised R that is no syllable of its own (vor: oː ɐ)
        self.ends = set()       # the last phone of each word
        self.hums = set()       # groups of a scat syllable closed by m (düm, bom)


def build(lang: str, items, g2p: G2P, ph_map: dict):
    """Phones, word division (DiffSinger's groups: one per vowel, consonants join the group before),
    word durations and notes, all in frames."""
    seq, word_div, word_dur, notes, heads = [], [], [], [], []
    held = set()        # groups whose closing nasal is written to be held (dünn, bomm, dumm)
    marks = Marks()
    onsets = marks.onsets

    def group(phones, n_frames, note):
        # n_frames and note may be lists: the notes of a melisma, all on this one syllable.
        fs = n_frames if isinstance(n_frames, list) else [n_frames]
        ns = note if isinstance(note, list) else [note]
        seq.extend(phones)
        word_div.append(len(phones))
        word_dur.append(sum(fs))
        notes.extend(zip(ns, fs))
        heads.append(ns[0])

    # Lengths are rounded on the running clock, not note by note: over hundreds of notes the rounding
    # would otherwise drift, and voices rendered apart would no longer line up.
    clock = [0.0]

    def frames(seconds: float) -> int:
        start = int(round(clock[0] / FRAME))
        clock[0] += seconds
        return max(1, int(round(clock[0] / FRAME)) - start)

    group(['SP'], frames(0.4), None)
    sung = [k for k, it in enumerate(items) if it[0] not in ('rest', 'breath', 'dyn')]
    loudness = []
    piece_lang = lang
    for idx, (word, ns, secs) in enumerate(items):
        # An English passage in a German piece (g2p.mark_english).
        lang = 'en' if word.endswith(ENGLISH_MARK) else piece_lang
        word = word.removesuffix(ENGLISH_MARK)
        if word == 'dyn':
            loudness.append((clock[0], ns, secs))
            continue
        if word == 'rest':
            group(['SP'], frames(secs[0][0]), None)
            continue
        if word == 'breath':
            # In training a breath always followed a moment of silence (segments start with SP AP); a
            # breath right after a sung phone comes out voiced ("Regen-ah"). So: a short rest, then the breath.
            gap = min(0.15, secs[0][0] * 0.35)
            group(['SP'], frames(gap), None)
            group(['AP'], frames(secs[0][0] - gap), None)
            continue
        ws = words_of(word) or ['a']                # no letters in it: still a note to sing
        first_group = len(word_div)
        phones = [p for w in ws for p in g2p.word(w, lang, len(ns) if len(ws) == 1 else None)[0]]
        # English "the" before a vowel is "thee" (the only, the act).
        if lang == 'en' and ws == ['the']:
            nxt = next((items[k][0].removesuffix(ENGLISH_MARK) for k in sung if k > idx), None)
            first = g2p.word(words_of(nxt)[0], lang)[0][:1] if nxt and words_of(nxt) else []
            if first and is_vowel(lang, first[0].rstrip('012').lower()):
                phones = ['dh', 'iy0']
        phones = [name_of(lang, p, ph_map) for p in phones if p != 'ʔ'] or [name_of(lang, 'a' if lang == 'de' else 'aa1', ph_map)]
        # Split into groups at each vowel; consonants before the first vowel go to the group before.
        groups, lead = [], []
        for p in phones:
            if vowel(p):
                groups.append([p])
            elif groups:
                groups[-1].append(p)
            else:
                lead.append(p)
        if not groups:
            # A hum (mm, dm, bn): the last nasal carries the note and starts on the beat; an attack
            # before it (the d of dm) comes just before the beat, like any consonant before a vowel.
            nasal = [i for i, p in enumerate(lead) if p.split('/', 1)[1] in ('m', 'n', 'ŋ', 'ng')]
            k = nasal[-1] if nasal else len(lead) - 1
            groups, lead = [lead[k:]], lead[:k]
        # Consonants at the end of a group belong to the next group's start in DiffSinger's scheme
        # only within a word; at the word's end they stay. Leading consonants join the previous group.
        if lead:
            onsets.update(range(len(seq), len(seq) + len(lead)))
            seq.extend(lead)
            word_div[-1] += len(lead)
        # A vocalised R after a vowel (war, sehr: aː ɐ) is a group of its own, as in training, but not a
        # syllable of its own: it takes its time from the vowel before it, on the same note.
        # Only right after a vowel (war: aː ɐ), and only where the word has more vowels than written
        # syllables; after a consonant -er is a syllable (spä-ter, je-der).
        n_syl = len(ns)
        glide = [k > 0 and g[0].endswith('/ɐ') and vowel(groups[k - 1][-1])
                 for k, g in enumerate(groups)]
        if len(groups) <= n_syl:
            glide = [False] * len(groups)
        else:
            # Keep only as many glides as there are vowels too many, the last ones first.
            surplus = len(groups) - n_syl
            for k in range(len(groups) - 1, -1, -1):
                if glide[k]:
                    if surplus > 0:
                        surplus -= 1
                    else:
                        glide[k] = False
        main = [k for k in range(len(groups)) if not glide[k]] or [0]
        # Fewer vowels than written syllables (the score splits a word the dictionary reads shorter):
        # the extra syllables' notes become a melisma on the last vowel.
        if len(ns) > len(main):
            k = len(main) - 1
            ns = ns[:k] + [[n for x in ns[k:] for n in x]]
            secs = secs[:k] + [[b for x in secs[k:] for b in x]]
        # Per group: its notes and their lengths. More vowels than syllables: the last syllable is
        # shared out, never repeated (repeating lengthened the word and the voice fell out of time).
        plan = []
        for j, k in enumerate(main):
            last = k == main[-1]
            members = [k] + [q for q in range(k + 1, len(groups)) if glide[q] and (q < (main[j + 1] if j + 1 < len(main) else len(groups)))]
            if j >= len(ns):
                continue
            plan.append((members, ns[j], list(secs[j])))
        extra = [k for k in main[len(ns):]]
        if extra and plan:
            members, nts, ss = plan[-1]
            share = sum(ss) / (1 + len(extra))
            ss = [b * (1 - len(extra) / (1 + len(extra))) for b in ss]
            plan[-1] = (members, nts, ss)
            for k in extra:
                plan.append(([k], [nts[-1]], [share]))
        for members, nts, ss in plan:
            if len(members) == 1:
                group(groups[members[0]], [frames(x) for x in ss], nts)
                continue
            # The vowel keeps most of the syllable; each R glide gets 30 % of its last note, at most 0.2 s.
            cut = min(0.2, ss[-1] * 0.3)
            n_gl = len(members) - 1
            group(groups[members[0]], [frames(x) for x in ss[:-1]] + [frames(ss[-1] - cut)], nts)
            for q in members[1:]:
                marks.glides.add(len(seq))
                group(groups[q], [frames(cut / n_gl)], [nts[-1]])
        if ws and re.search(r'(mm|nn)$', ws[-1]) and len(word_div) > first_group:
            held.add(len(word_div) - 1)
        if len(word_div) > first_group:
            marks.ends.add(len(seq) - 1)
            # Scat closed by m (düm, bom): on a long note the hum carries it, not the vowel.
            if VOCABLE.match(ws[-1]) and seq[-1].endswith('/m') and any(vowel(p) for p in seq[-word_div[-1]:]):
                marks.hums.add(len(word_div) - 1)
    group(['SP'], frames(0.4), None)
    return seq, word_div, word_dur, notes, heads, loudness, held, marks


def model_file(folder: str, ending: str) -> str:
    """The one file of an export with this ending; its first name is the training run's (bass_acoustic,
    voices_acoustic)."""
    found = [f for f in glob.glob(os.path.join(glob.escape(folder), '*' + ending)) if not f.endswith('.coreml.onnx')]
    if len(found) != 1:
        raise SystemExit(f'{folder}: one *{ending} expected, found {len(found)}')
    return found[0]


def speakers_of(folder: str) -> dict[str, str]:
    """The singers of an exported model: name -> embedding file (RUN.NAME.emb). Empty for a model of one voice."""
    return {os.path.basename(f).split('.')[-2]: f for f in sorted(glob.glob(os.path.join(glob.escape(folder), '*.emb')))}


# How a voice can be coloured, each -1..1 with 0 = as the voice sings by itself. The first three move the
# curves the variance model predicts (what the recordings taught it), by at most this much: breath and
# power in dB, tension in its own unit (half of the recorded singing lies within about 2.3 of it).
CURVES = {'breath': ('breathiness', 10.0, -96.0, -20.0), 'power': ('voicing', 6.0, -96.0, -12.0), 'tension': ('tension', 2.0, -10.0, 10.0)}
# These every model has: tone (brighter/darker: the formants, at most 2 of the 5 semitones trained),
# consonants (crisper/softer: their speed) and expression (0 = its own, towards -1 straighter notes).
SCALARS = ('tone', 'consonants', 'expression')
STYLES = (*CURVES, *SCALARS)


def check_style(style) -> dict[str, float]:
    """A style request as numbers, neutral ones left out; ValueError for anything else."""
    if style is None:
        return {}
    if not isinstance(style, dict):
        raise ValueError(f'style: an object with any of {", ".join(STYLES)}')
    out = {}
    for name, v in style.items():
        if name not in STYLES or isinstance(v, bool) or not isinstance(v, (int, float)) or not -1 <= v <= 1:
            raise ValueError(f'style: {", ".join(STYLES)}, each from -1 to 1')
        if v:
            out[name] = round(float(v), 3)
    return out


def styles_of(model: str) -> list[str]:
    """The styles this model can sing."""
    learnt = glob.glob(os.path.join(glob.escape(os.path.join(model, 'variance')), '*.variance.onnx'))
    return list(STYLES if learnt else SCALARS)


def options(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('score', nargs='?')
    ap.add_argument('out', nargs='?')
    ap.add_argument('--model', required=True, help='folder with acoustic/ and variance/ (ONNX export)')
    ap.add_argument('--vocoder', required=True)
    ap.add_argument('--diffsinger', required=True, help='a DiffSinger checkout (for the vocoder code)')
    ap.add_argument('--key-shift', type=float, default=0.0, help='semitones (sung pitch moves, timbre stays)')
    ap.add_argument('--speaker', help='who sings, in a model of several voices (default: its first)')
    ap.add_argument('--style', type=json.loads, help=f'JSON, each -1..1: {", ".join(STYLES)}, e.g. \'{{"breath": 0.6, "tension": -0.5}}\'')
    ap.add_argument('--compare', help='a second vocoder: the same singing is also written with it, as OUT-compare.wav')
    ap.add_argument('--voiced-dip', type=float, default=None,
                    help='dB the voice dips before a voiced stop that starts a word (default: none)')
    ap.add_argument('--steps', type=int, default=10)   # half of the trained 20: as good by measure (HANDOFF), twice as fast
    ap.add_argument('--depth', type=float, default=0.6)
    ap.add_argument('--expr', type=float, default=1.0, help='pitch expressiveness 0-1: lower = steadier notes, less drift')
    ap.add_argument('--device', default='auto', choices=['auto', 'cpu', 'mps'],
                    help='where the vocoder runs: auto = the Apple GPU (mps) when there is one, else cpu')
    ap.add_argument('--onnx', default='cpu', choices=['cpu', 'coreml'],
                    help='where the voice models run: coreml tries the Apple Neural Engine/GPU with the copies '
                         'coreml_patch.py makes (NAME.coreml.onnx); the CPU sings what it cannot')
    ap.add_argument('--acoustic', default='onnx', choices=['auto', 'onnx', 'torch'],
                    help='the acoustic model: onnx (default; measured on an M5 Pro with loaded workers, '
                         'PyTorch on the GPU was no faster); auto = PyTorch on the Apple GPU when there is '
                         'one and torch_acoustic.py prepare has run, else ONNX; torch = PyTorch (GPU or CPU)')
    ap.add_argument('--clear', action=argparse.BooleanOptionalAction, default=False,
                    help='clearer consonants in crowded syllables and between words (on trial, VOICE-CARE.md)')
    ap.add_argument('--threads', type=int, default=0, help='CPU threads per voice model (default: one per core)')
    ap.add_argument('--spin', action='store_true', help='idle threads wait busily, as before (for check_speed.py)')
    ap.add_argument('--cache', default=os.path.expanduser('~/.cache/lightscore-voice'))
    ap.add_argument('--serve', action='store_true',
                    help='stay loaded and sing one score per request: JSON lines on stdin '
                         '{"score", "out", "keyShift", "speaker", "style"}, answered on stdout {"ok", "seconds"} or {"error"}. '
                         'OUT is the raw voice (32-bit float, not scaled); render_service.py uses this')
    a = ap.parse_args(argv)
    if not a.serve and not (a.score and a.out):
        ap.error('SCORE and OUT are needed (or --serve)')
    return a


class Singer:
    """The voice, loaded once: models, phone sets, dictionaries, vocoder. sing() renders one score."""
    def __init__(self, a):
        self.a = a
        global VOICED_DIP_DB
        VOICED_DIP_DB = getattr(a, 'voiced_dip', None)
        self.g2p = G2P(fetch_german_dict(a.cache))
        var, aco = os.path.join(a.model, 'variance'), os.path.join(a.model, 'acoustic')
        with open(model_file(var, '.phonemes.json')) as f:
            self.ph_map = json.load(f)
        with open(model_file(var, '.languages.json')) as f:
            self.lang_map = json.load(f)
        sess = lambda f: Session(f, a.onnx == 'coreml', cpu_options(a.threads, a.spin))  # noqa: E731
        self.linguistic = sess(model_file(var, '.linguistic.onnx'))
        self.dur = sess(model_file(var, '.dur.onnx'))
        self.pitch = sess(model_file(var, '.pitch.onnx'))
        self.curves = sess(model_file(var, '.variance.onnx')) if 'breath' in styles_of(a.model) else None
        self.acoustic = acoustic_model(a, aco, sess)
        self._vocoder = None
        # Per singer the embedding of each model (they were trained apart, so each has its own).
        load = lambda folder: {n: np.fromfile(f, np.float32) for n, f in speakers_of(folder).items()}  # noqa: E731
        self.speakers = {'variance': load(var), 'acoustic': load(aco)}
        if set(self.speakers['variance']) != set(self.speakers['acoustic']):
            raise SystemExit(f'{a.model}: acoustic and variance know different singers')

    def singer_input(self, model: str, speaker: str | None, length: int) -> dict:
        """The model's input saying who sings (none in a model of one voice), over `length` phones or frames."""
        known = self.speakers[model]
        if not known:
            if speaker:
                raise ValueError(f'speaker {speaker}: this model has one voice only')
            return {}
        speaker = speaker or next(iter(known))
        if speaker not in known:
            raise ValueError(f'speaker {speaker}: unknown (there are {", ".join(known)})')
        return {'spk_embed': np.tile(known[speaker], (1, length, 1))}

    def coloured(self, style: dict, enc, ph_dur, pitch, speaker, seq=()) -> dict:
        """The acoustic model's breathiness, voicing and tension: as predicted for this voice and line, moved
        by the style. Empty for a model that never learnt them."""
        if self.curves is None:
            if set(style) & set(CURVES):
                raise ValueError(f'style: this model has {", ".join(SCALARS)} only')
            return {}
        n = pitch.shape[1]
        blank = {c: np.zeros((1, n), np.float32) for c, *_ in CURVES.values()}
        names = [f'{c}_pred' for c in blank]
        out = self.curves.run(names, {
            'encoder_out': enc, 'ph_dur': ph_dur[None].astype(np.int64), 'pitch': pitch.astype(np.float32), **blank,
            'retake': np.ones((1, n, len(blank)), bool), 'steps': np.array(self.a.steps, np.int64),
            **self.singer_input('variance', speaker, n)})
        predicted = held_voice(dict(zip(blank, out)), seq, ph_dur)
        if self.a.clear:
            predicted = voiceless_stops(predicted, seq, ph_dur)
        return {c: np.clip(predicted[c] + style.get(name, 0) * most, low, high).astype(np.float32)
                for name, (c, most, low, high) in CURVES.items()}

    @property
    def vocoder(self):
        if self._vocoder is None:                   # loaded at first use (coreml_patch.py never gets there)
            self._vocoder = Vocoder(self.a.vocoder, self.a.diffsinger, self.a.device)
        return self._vocoder

    def sing(self, lang: str, items, key_shift: float = 0.0, speaker: str | None = None, style=None):
        """(wav with its dynamics, not yet scaled; phones; mel; f0)."""
        a, ph_map, lang_map = self.a, self.ph_map, self.lang_map
        style = check_style(style)
        expr = a.expr * min(1.0, 1 + 0.8 * style.get('expression', 0))
        seq, word_div, word_dur, notes, heads, loudness, held, marks = build(lang, items, self.g2p, ph_map)
        missing = [p for p in seq if p not in ph_map]
        if missing:
            raise ValueError(f'phones the voice never sang: {sorted(set(missing))}')
        tokens = np.array([[ph_map[p] for p in seq]], np.int64)
        # As in training: every phone carries its language, rests the phrase's language.
        languages = np.array([[lang_map[p.split('/', 1)[0]] if '/' in p else lang_map[lang] for p in seq]], np.int64)
        wd = np.array([word_div], np.int64)
        wdur = np.array([word_dur], np.int64)
        enc, mask = self.linguistic.run(None, {'tokens': tokens, 'languages': languages, 'word_div': wd, 'word_dur': wdur})
        # Notes (a melisma has several per syllable); rests take the next sung note's pitch.
        note_midi = [midi_of(n) + key_shift if n else None for n, _ in notes]
        filled = list(note_midi)
        for i in range(len(filled) - 2, -1, -1):
            if filled[i] is None:
                filled[i] = filled[i + 1]
        for i in range(1, len(filled)):
            if filled[i] is None:
                filled[i] = filled[i - 1]
        # Per phone: the first note of its syllable (rests take the next sung note).
        head_midi = [midi_of(n) + key_shift if n else None for n in heads]
        for i in range(len(head_midi) - 2, -1, -1):
            if head_midi[i] is None:
                head_midi[i] = head_midi[i + 1]
        for i in range(1, len(head_midi)):
            if head_midi[i] is None:
                head_midi[i] = head_midi[i - 1]
        ph_midi = np.array([[int(round(head_midi[g])) for g, n in enumerate(word_div) for _ in range(n)]], np.int64)
        ph_dur = self.dur.run(None, {'encoder_out': enc, 'x_masks': mask, 'ph_midi': ph_midi, 'word_div': wd, 'word_dur': wdur,
                                 **self.singer_input('variance', speaker, len(seq))})[0]
        ph_dur = regulate(ph_dur[0], word_div, word_dur)
        ph_dur = short_closures(ph_dur, seq, word_div, lang)
        ph_dur = short_codas(ph_dur, seq, word_div, held)
        ph_dur = held_hums(ph_dur, seq, word_div, marks.hums)
        ph_dur = onset_room(ph_dur, seq, marks)
        ph_dur = consonant_room(ph_dur, seq, marks)
        if a.clear:
            ph_dur = crowded_syllables(ph_dur, seq, marks)
            ph_dur = clear_consonants(ph_dur, seq, marks)
        n_frames = int(ph_dur.sum())
        nm = np.array([[f for f in filled]], np.float32)
        rest = np.array([[n is None for n in note_midi]], bool)
        nd = np.array([[f for _, f in notes]], np.int64)
        base = np.repeat(nm[0], nd[0])[None].astype(np.float32)
        pitch = self.pitch.run(None, {
            'encoder_out': enc, 'ph_dur': ph_dur[None].astype(np.int64), 'note_midi': nm, 'note_rest': rest, 'note_dur': nd,
            'pitch': base, 'expr': np.full((1, n_frames), expr, np.float32), 'retake': np.ones((1, n_frames), bool),
            'steps': np.array(a.steps, np.int64), **self.singer_input('variance', speaker, n_frames)})[0]
        pitch[0] = quick_leaps(pitch[0], [(midi_of(n) + key_shift if n else None, f) for n, f in notes], ph_dur, seq, word_div)
        f0 = (440.0 * 2 ** ((pitch - 69) / 12)).astype(np.float32)
        # Silence before a word's stop (zu Taube, fast dm dm): made on the spectrogram, after timing and pitch
        # (the closure's time comes from the vowel before it, so what precedes it keeps its length).
        ph_dur, quiet = stop_closures(seq, ph_dur, marks)
        if a.clear:
            quiet += word_gaps(seq, ph_dur, marks)
        # The lead-in rest silent up to the first word: before a voiced stop (d, b, g) the voice hummed
        # through it, 0.15 s nearly as loud as the singing -- heard where a phrase starts right after the
        # one before ("down | day": a dull extra syllable after "down"). Made silent with the quietest
        # the spectrogram gets, not the lead-in's own level: that is a faint buzz at about 1.6 kHz
        # (-44 dB), heard as an electronic "zzz" once it lasted the whole lead-in.
        lead = int(ph_dur[0]) - 1 if seq and seq[0] == 'SP' and len(seq) > 1 and seq[1] != 'AP' else 0
        mel = self.acoustic.run(None, {
            'tokens': tokens, 'languages': languages, 'durations': ph_dur[None].astype(np.int64), 'f0': f0,
            # gender: 1 = the formants 5 semitones up (measured: 0.4 moves them up by 2.05).
            'gender': np.full((1, n_frames), 0.4 * style.get('tone', 0), np.float32),
            'velocity': np.full((1, n_frames), 2 ** (0.5 * style.get('consonants', 0)), np.float32),
            **self.coloured(style, enc, ph_dur, pitch, speaker, seq),
            'depth': np.array(a.depth, np.float32), 'steps': np.array(a.steps, np.int64),
            **self.singer_input('acoustic', speaker, n_frames)})[0]
        mel[0] = silence(mel[0], quiet)
        if a.clear:
            mel[0] = louder_ch(mel[0], seq, ph_dur, marks)
        if lead > 0:
            floor = mel[0].min(axis=0)
            mel[0][:lead] = floor
            mel[0][lead] = 0.5 * (mel[0][lead] + floor)
        wav = self.vocoder(mel, f0)
        return wav * gain_curve(loudness, len(wav)), seq, mel, f0, loudness


def most_memory() -> float:
    """The most memory this process has held, in GB (for the worker's log: it should level off)."""
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == 'darwin' else 1024) / 1e9


def serve(a):
    """Requests on stdin, answers on stdout; everything else printed (model loading, warnings) goes to
    stderr, so the answers stay readable."""
    answers = os.fdopen(os.dup(1), 'w', buffering=1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    singer = Singer(a)
    singer.vocoder                                    # everything loaded before the first request
    answers.write(json.dumps({'ready': True}) + '\n')
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            req = json.loads(line)
            lang, items = read_score(req['score'])
            wav = singer.sing(lang, items, float(req.get('keyShift', 0)), req.get('speaker'), req.get('style'))[0]
            sf.write(req['out'], wav.astype(np.float32), RATE, subtype='FLOAT')
            answer = {'ok': True, 'seconds': round(len(wav) / RATE, 3)}
            print(f'{answer["seconds"]} s sung, memory at most {most_memory():.1f} GB', file=sys.stderr, flush=True)
        except Exception as e:  # noqa: BLE001  (the service reports it for this score)
            answer = {'error': f'{type(e).__name__}: {e}'[-500:]}
        answers.write(json.dumps(answer) + '\n')


def main():
    a = options()
    if a.serve:
        return serve(a)
    lang, items = read_score(a.score)
    singer = Singer(a)
    try:
        wav, seq, mel, f0, loudness = singer.sing(lang, items, a.key_shift, a.speaker, a.style)
    except ValueError as e:
        raise SystemExit(str(e))
    # The loudest moment of every voice at the same level: quiet passages stay quiet only relative to it.
    sf.write(a.out, wav / max(1e-6, float(np.abs(wav).max())) * PEAK, RATE)
    if a.compare:
        other = Vocoder(a.compare, a.diffsinger, a.device)(mel, f0) * gain_curve(loudness, len(wav))
        sf.write(os.path.splitext(a.out)[0] + '-compare.wav', other / max(1e-6, float(np.abs(other).max())) * PEAK, RATE)
    print(f'{a.out}: {len(wav) / RATE:.1f} s, phones: {" ".join(seq)}')

STOPS = {'p', 't', 'k', 'b', 'd', 'g', 'ɡ'}


def short_closures(ph_dur: np.ndarray, seq, word_div, lang: str, cap: float = 0.06) -> np.ndarray:
    """A stop consonant at most `cap` seconds; the rest goes to the vowel of its group. The duration
    model holds closures long, and in legato a word then breaks in two (wel | come)."""
    out = ph_dur.copy()
    lim = max(1, int(round(cap / FRAME)))
    k = 0
    for n in word_div:
        idx = list(range(k, k + n))
        vowel = next((i for i in idx if '/' in seq[i] and is_vowel(seq[i].split('/', 1)[0], seq[i].split('/', 1)[1])), None)
        if vowel is not None:
            for i in idx:
                ph = seq[i].split('/', 1)[1] if '/' in seq[i] else seq[i]
                if ph in STOPS and out[i] > lim:
                    out[vowel] += out[i] - lim
                    out[i] = lim
        k += n
    return out


NASALS = {'n', 'ŋ', 'ng'}
CODAS = NASALS | {'l'}
FRICATIVES = {'f', 's', 'ʃ', 'ç', 'x', 'ts', 'pf', 'tʃ', 'th', 'sh', 'ch', 'hh', 'h'}
SONORANTS = {'m', 'n', 'ŋ', 'ng', 'l', 'r', 'ʁ', 'j', 'w', 'y', 'v'}
VOICED = SONORANTS | {'ɐ', 'z', 'ʒ', 'dh', 'zh', 'b', 'd', 'g', 'ɡ'}
# The app opens a sung voice 0.15 s before a note that starts on a consonant (singing.ts, stemGatePlan);
# what the voice sings earlier after a rest is cut off.
GATE_EARLY = 0.13


def _ph(p: str) -> str:
    return p.split('/', 1)[1] if '/' in p else p


def fr(seconds: float) -> int:
    return max(1, int(round(seconds / FRAME)))


def _donors(seq, before: int, marks) -> list:
    """The phones that may give time to what follows `before`, nearest first: closing consonants and R
    glides back to the syllable's vowel. Shortening them moves no vowel's start, so no note moves."""
    out = []
    for d in range(before, -1, -1):
        if seq[d] in ('SP', 'AP'):
            break
        out.append(d)
        if vowel(seq[d]) and d not in marks.glides:
            break
    return out


def _borrow(out: np.ndarray, seq, donors, need: int, vowel_keep: float = 0.06) -> int:
    """Takes up to `need` frames from donors (each keeps a little: a vowel `vowel_keep` s); returns how many."""
    got = 0
    for d in donors:
        if got >= need:
            break
        keep = fr(vowel_keep) if vowel(seq[d]) else fr(0.03)
        take = int(min(need - got, max(0, out[d] - keep)))
        out[d] -= take
        got += take
    return got


def onset_room(ph_dur: np.ndarray, seq, marks) -> np.ndarray:
    """Room for the consonants that start a word, the next note's vowel staying where it is.

    After a rest the duration model draws them out (Spatz: S and p 0.42 s before the vowel), but the
    app lets the voice in only 0.15 s before the note: they fit in GATE_EARLY, the rest goes to the rest
    ("'atz", "'ächeln"). After a vowel a long l or m is heard as part of the word before ("how life":
    0.26 s of l, heard "how-l aif"): at most 0.1 s, the vowel before takes the rest. After a short
    R glide (vor Tod: 0.02 s of t) a consonant gets at least 0.05 s, from the vowel before it."""
    out = ph_dur.copy()
    onsets = marks.onsets
    i = 0
    while i < len(seq):
        if i not in onsets:
            i += 1
            continue
        j = i
        while j + 1 < len(seq) and j + 1 in onsets:
            j += 1
        run = list(range(i, j + 1))
        before = i - 1
        if before >= 0 and seq[before] in ('SP', 'AP'):
            room = fr(GATE_EARLY)
            total = int(out[run].sum())
            if total > room:
                # Each keeps a minimum (a stop three frames: closure and release), the rest shared out.
                low = np.array([min(int(out[q]), 3 if _ph(seq[q]) in STOPS else 1) for q in run])
                spare = (out[run] - low).astype(np.float64)
                share = low + np.floor(spare * max(0, room - low.sum()) / max(1.0, spare.sum())).astype(np.int64)
                out[before] += total - int(share.sum())
                out[run] = share
        elif before >= 0:
            # The phones before the cluster that may give time, nearest first: a closing consonant,
            # an R glide (vor: oː ɐ), down to the syllable's own vowel.
            donors = _donors(seq, before, marks)
            for q in run:
                ph = _ph(seq[q])
                if ph in SONORANTS and vowel(seq[before]) and out[q] > fr(0.1):
                    out[before] += out[q] - fr(0.1)
                    out[q] = fr(0.1)
                need = fr(0.05) - out[q]
                if need > 0:
                    out[q] += _borrow(out, seq, donors, need)
        i = j + 1
    return out


def consonant_room(ph_dur: np.ndarray, seq, marks) -> np.ndarray:
    """A word's closing s, f, sch at least 0.06 s ("fürs er-ste": 0.035 s of s, not heard), from the vowel
    before it; and inside a word an f, s, sch, ch between two vowels at most 0.09 s, the vowel before it
    taking the rest (Käfig: 0.14 s of f, heard "Käffich")."""
    out = ph_dur.copy()
    for i, p in enumerate(seq):
        ph = _ph(p)
        if ph not in FRICATIVES or i == 0:
            continue
        if i in marks.ends and out[i] < fr(0.06):
            out[i] += _borrow(out, seq, _donors(seq, i - 1, marks), fr(0.06) - int(out[i]))
        elif (i not in marks.onsets and i + 1 < len(seq) and vowel(seq[i - 1]) and vowel(seq[i + 1])
              and i - 1 not in marks.glides and out[i] > fr(0.09)):
            out[i - 1] += out[i] - fr(0.09)
            out[i] = fr(0.09)
    return out


def _final_before_consonant(seq, i: int, marks) -> bool:
    """A word's last sound with the next word's consonant straight after it (das | viel)."""
    return i in marks.ends and i + 1 in marks.onsets


def crowded_syllables(ph_dur: np.ndarray, seq, marks, early: float = 0.045, final: float = 0.085,
                      swallowed: int = 2) -> np.ndarray:
    """Room for every sound of a crowded syllable. On a sixteenth the closing consonants and the next word's
    first share 0.15 s with the vowel, and one of them is not heard: the s of "das viel", the r of "nervös",
    the whole "un" of "was uns noch".

    Looked at: syllables whose vowel is `swallowed` (two frames or less), and those whose word ends on s, f, sch, ch
    before a consonant. (All syllables under 0.2 s: alt1 then read worse in fast German.) Each sound
    has a least length (such an ending `final`, a vowel or other fricative 0.06 s, the rest 0.045 s, stops as they
    are); what is missing comes first from the syllable's own longer sounds, then from what is before it: the
    syllable starts up to `early` s before its note. Not where the app would cut that off (it lets the voice in
    0.15 s before a consonant after a rest, 0.04 s before a vowel) or dip in it (vowel after vowel).
    German only: English lines read no better with it (18 lines, 0.15 s a syllable), so they stay as they are."""
    out = ph_dur.copy()
    n = len(seq)
    syllable = lambda k: vowel(seq[k]) and k not in marks.glides  # noqa: E731
    for v in [k for k in range(n) if syllable(k)]:
        e = v + 1
        while e < n and seq[e] not in ('SP', 'AP') and not syllable(e):
            e += 1
        idx = range(v, e)
        ending = [k for k in idx if _ph(seq[k]) in FRICATIVES and _final_before_consonant(seq, k, marks)]
        if len(idx) < 3 or not seq[v].startswith('de/') or not (ending or out[v] <= swallowed):
            continue
        least = {}
        for k in idx:
            ph = _ph(seq[k])
            least[k] = (int(out[k]) if ph in STOPS else fr(final) if k in ending
                        else fr(0.06) if k == v or ph in FRICATIVES else fr(0.045))

        def shortest():
            """The sound missing most of its least length, or None."""
            short = [k for k in idx if out[k] < least[k]]
            return min(short, key=lambda k: out[k] / least[k]) if short else None

        q = shortest()
        while q is not None:
            d = max(idx, key=lambda k: out[k] - least[k])
            if out[d] <= least[d]:
                break
            out[d] -= 1
            out[q] += 1
            q = shortest()
        if q is None:
            continue
        b = v - 1
        while b in marks.onsets:
            b -= 1
        if b < 0:
            continue
        left = fr(early)
        if seq[b] in ('SP', 'AP'):
            left = min(left, fr(GATE_EARLY) - int(out[b + 1:v].sum()) if b < v - 1 else fr(0.03))
            givers = [b]
        elif b == v - 1 and vowel(seq[b]):
            continue
        else:
            givers = _donors(seq, b, marks)
        while left > 0 and q is not None:
            d = next((k for k in givers if out[k] > fr(0.06)), None)
            if d is None:
                break
            out[d] -= 1
            out[q] += 1
            left -= 1
            q = shortest()
    return out


# Stops made elsewhere in the mouth: "und der" (t, d: one closure) flows on as before.
OTHER_STOPS = {'b': ('t', 'k'), 'd': ('p', 'k'), 'g': ('p', 't'), 'ɡ': ('p', 't')}
SHORT_VOWELS = {'a', 'ɛ', 'ɪ', 'ɔ', 'ʊ', 'œ', 'ʏ'}


def _soft_ch(seq, i: int, marks) -> bool:
    """The ch of "durch" before a consonant: after an R, much softer than the vowel."""
    return (seq[i] == 'de/ç' and i > 0 and _ph(seq[i - 1]) in ('ʁ', 'ɐ') and _final_before_consonant(seq, i, marks))


def clear_consonants(ph_dur: np.ndarray, seq, marks) -> np.ndarray:
    """Longer, their time from the vowel before (no note moves):
    - the ch of "durch" before a consonant (0.11 s);
    - a b, d, g that starts a word right after another word's p, t, k of another place (music back: 0.085 s);
    - a z after another word's ch, two frames for its closure (word_gaps);
    - in German a p, t, k after a short vowel held over 0.2 s (flattern: up to 0.11 s, else heard "flaatern")."""
    out = ph_dur.copy()
    for i in range(1, len(seq)):
        ph = _ph(seq[i])
        want, donors, keep = 0.0, [], 0.06
        if _z_after_ch(seq, i, marks):
            out[i] += _borrow(out, seq, _donors(seq, i - 2, marks), 2, 0.045)
            continue
        if _soft_ch(seq, i, marks):
            want, donors = 0.11, _donors(seq, i - 1, marks)
        elif i in marks.onsets and i - 1 in marks.ends and _ph(seq[i - 1]) in OTHER_STOPS.get(ph, ()):
            want, donors = 0.085, _donors(seq, i - 2, marks)
        elif (ph in ('p', 't', 'k') and seq[i].startswith('de/') and i not in marks.onsets and i + 1 < len(seq)
              and vowel(seq[i + 1]) and _ph(seq[i - 1]) in SHORT_VOWELS and out[i - 1] > fr(0.2)):
            want = min(0.11, 0.28 * float(out[i - 1] + out[i]) * FRAME)      # faster: shorter, or it reads "flatsern"
            donors, keep = [i - 1], 0.15
        need = fr(want) - int(out[i]) if want else 0
        if need > 0:
            out[i] += _borrow(out, seq, donors, need, keep)
    return out


def _z_after_ch(seq, i: int, marks) -> bool:
    return _ph(seq[i]) == 'ts' and _ph(seq[i - 1]) in ('ç', 'x') and _final_before_consonant(seq, i - 1, marks)


def word_gaps(seq, ph_dur: np.ndarray, marks) -> list:
    """Two frames of silence as the closure of a z that starts a word right after another word's ch ("durch
    ziehn": ch and z were one hiss, heard "dur-ziehn"); clear_consonants gives the z that time. After s, sch, f, and
    before t, k, p it did harm: "das Zelt" read as "Welt", "Tal" as "Dal"."""
    starts = [int(ph_dur[:i].sum()) for i in range(1, len(seq)) if _z_after_ch(seq, i, marks) and ph_dur[i] > 3]
    return [(a, a + 2, None) for a in starts]


def louder_ch(mel: np.ndarray, seq, ph_dur: np.ndarray, marks, db: float = 5.0) -> np.ndarray:
    """The ch of "durch" before a consonant `db` louder, its first and last frame half of that."""
    out = mel.copy()
    for i in range(len(seq)):
        if _soft_ch(seq, i, marks) and ph_dur[i] > 0:
            a = int(ph_dur[:i].sum())
            gain = np.full(int(ph_dur[i]), db / 20 * np.log(10))
            gain[0] /= 2
            gain[-1] /= 2
            out[a:a + len(gain)] += gain[:, None]
    return out


def voiceless_stops(curves: dict, seq, ph_dur: np.ndarray, less: float = 30.0, most: float = -45.0) -> dict:
    """p, t, k sung without voice. In quick singing the variance model often lets the voice sound on through them
    (voicing -20 dB in the t of "heute", -65 in that of "Latein"), alt1 most, and the t is heard as d (klimatisiert:
    "klimadisiert"). Only that curve is lowered: no length, note or spectrogram is touched. Not an English t
    between two vowels (water), which Americans do voice."""
    if 'voicing' not in curves:
        return curves
    voice = np.array(curves['voicing'], copy=True)
    ends = np.cumsum(ph_dur).astype(int)
    for i, p in enumerate(seq):
        if _ph(p) not in ('p', 't', 'k') or (p == 'en/t' and 0 < i < len(seq) - 1 and vowel(seq[i - 1]) and vowel(seq[i + 1])):
            continue
        a, b = int(ends[i] - ph_dur[i]), int(ends[i])
        voice[0, a:b] = np.maximum(-96.0, np.minimum(voice[0, a:b] - less, most))
    return {**curves, 'voicing': voice}


def held_hums(ph_dur: np.ndarray, seq, word_div, hums, vowel_max: float = 0.25) -> np.ndarray:
    """A scat syllable closed by m (düm, the glossary's dm) on a long note: the vowel at most 0.25 s, the
    m holds the rest. A vowel of 1 s broke in two (a bass "Dm" on a half note: "Dmm dm"); a bass holds
    such a note on the hum."""
    out = ph_dur.copy()
    k = 0
    for g, n in enumerate(word_div):
        if g in hums:
            idx = list(range(k, k + n))
            vs = [i for i in idx if vowel(seq[i])]
            m = idx[-1]
            if vs and out[vs[0]] > fr(vowel_max):
                out[m] += out[vs[0]] - fr(vowel_max)
                out[vs[0]] = fr(vowel_max)
        k += n
    return out


# Before a voiced stop (da ba, dm dm) the spectrogram is left as sung (None), or made this much quieter.
# Silent, as before a voiceless one, it was heard as chopped in fast scat (Carol of the Bells: da ba da
# ba, a hole of 60 ms before every syllable); the owner chose none by ear (2026-12-18).
VOICED_DIP_DB = None


def stop_closures(seq, ph_dur: np.ndarray, marks, before: float = 0.03, voiced: float = 0.025):
    """Silence (as frame spans) just before a stop that starts a word after a sung sound; for t, k, p
    through the first half of the stop too, as a closure sounds. Returns the durations (changed) and
    the spans.

    Right after a short note the voice runs through a word's stop as if it were not there: "zu Taube"
    became "zu Daube", fast "dm dm" a single hum. After a rest the stops come out clean. A rest phone
    (SP) put in front does not help (the voice sings a short one through), so the spectrogram is made
    silent there. The silence's time comes from the vowel before: an r or m before the stop keeps its
    length ("Labor, klettert": the r was cut). Only at a word's start: inside words and at their ends
    (Au-to, geht) it made fast singing choppy, and a final t after silence came out as a snap."""
    out = ph_dur.copy()
    t = lambda i: int(out[:i].sum())  # noqa: E731
    spans = []
    for i, p in enumerate(seq):
        ph = _ph(p)
        if i == 0 or ph not in STOPS or seq[i - 1] in ('SP', 'AP'):
            continue
        is_voiced = ph in ('b', 'd', 'g', 'ɡ')
        if i not in marks.onsets:
            continue
        prev = seq[i - 1]
        if not (vowel(prev) or _ph(prev) in VOICED):
            continue
        want = int(round((voiced if is_voiced else before) / FRAME))
        if vowel(prev) and i - 1 not in marks.glides:
            # The vowel itself gives its end; it keeps at least half of itself.
            gap = min(want, int(out[i - 1]) // 2)
        else:
            donors = [d for d in _donors(seq, i - 2, marks)]
            gap = 0
            for d in donors:
                if gap >= want:
                    break
                keep = max(fr(0.035), (int(out[d]) + 1) // 2) if vowel(seq[d]) else int(out[d])
                take = int(min(want - gap, max(0, out[d] - keep)))
                out[d] -= take
                gap += take
            out[i - 1] += gap
        stop = 0 if is_voiced else int(out[i]) // 2
        if gap + stop > 0 and not (is_voiced and VOICED_DIP_DB is None):
            spans.append((t(i) - gap, t(i) + stop, VOICED_DIP_DB if is_voiced else None))
    return out, spans


def silence(mel: np.ndarray, spans) -> np.ndarray:
    """mel (frames x bins, the acoustic model's log mel) with the given frame spans replaced by the
    silence the voice sings at the very start (the lead-in rest), the edges blended over a frame. A span
    (a, b, dB) is only made that much quieter (never below that silence)."""
    if not spans:
        return mel
    out = mel.copy()
    quiet = np.median(mel[2:12], axis=0)
    for span in spans:
        a, b, db = (span + (None,))[:3]
        a, b = max(0, a), min(len(out), b)
        if b <= a:
            continue
        out[a:b] = quiet if db is None else np.maximum(quiet, mel[a:b] - db / 20 * np.log(10))
        if a > 0:
            out[a - 1] = 0.5 * (mel[a - 1] + quiet)
        if b < len(out):
            out[b] = 0.5 * (mel[b] + quiet)
    return out


def short_codas(ph_dur: np.ndarray, seq, word_div, held=(), cap: float = 0.15) -> np.ndarray:
    """An n, ng or l after the vowel at most `cap` seconds; the rest goes to the vowel. The duration model
    gives it more than half of a long note ("ding, dong": 0.6 s of a 1 s note, and quieter), heard as
    a gap or a breath between the words; "Ziel" on a long note: 0.73 s of l, heard "Zil". m is left as it is (short anyway; the bass's "bomm"), and so
    is a nasal written double (dünn, dumm), meant to be held. Before a rest the word ends there and
    nothing follows to carry it: up to 0.25 s ("sah'n" was heard as "sah")."""
    out = ph_dur.copy()
    k = 0
    for g, n in enumerate(word_div):
        idx = list(range(k, k + n))
        vs = [i for i in idx if vowel(seq[i])]
        last = k + n < len(seq) and seq[k + n] in ('SP', 'AP')

        lim = max(1, int(round((max(cap, 0.25) if last else cap) / FRAME)))
        if vs and g not in held:
            for i in idx:
                if i > vs[-1] and seq[i].split('/', 1)[-1] in CODAS and out[i] > lim:
                    out[vs[-1]] += out[i] - lim
                    out[i] = lim
        k += n
    return out


# Sounds a singer holds: vowels, hums and l.
HELD_SOUNDS = {'m', 'n', 'ŋ', 'ng', 'l'}


def held_voice(curves: dict, seq, ph_dur, shortest: float = 0.3, fall: float = 9.0, edge: float = 0.08) -> dict:
    """A held sound stays sung. The variance model at times lets the voice of a long vowel fall silent
    halfway (voicing from -24 to -80 dB, and there it stays) and the acoustic model follows: "now" on a dotted
    half was gone after 0.1 s of 1.3 s, in three voices at once. By chance, so another take breaks elsewhere;
    most often on sounds with few long examples (en aw) and on closed vowels (i, u) of bass and tenor.

    Where a vowel, hum or l of at least `shortest` s has the voicing more than `fall` dB below its own level for
    longer than `edge` s, voicing, breathiness and tension go on from the sung part before to the one after.
    A swell or a slow fade within `fall` dB, short sounds and a fade in the last third before a rest stay."""
    if 'voicing' not in curves:
        return curves
    out = {c: np.array(v, copy=True) for c, v in curves.items()}
    voice = curves['voicing'][0]
    starts = np.concatenate([[0], np.cumsum(ph_dur)]).astype(int)
    held = [i for i, p in enumerate(seq) if ph_dur[i] >= fr(shortest) and (vowel(p) or _ph(p) in HELD_SOUNDS)]
    if not held:
        return out
    sounds = held + [i for i, p in enumerate(seq) if vowel(p) and fr(0.06) <= ph_dur[i] < fr(shortest)]
    top = {i: float(np.percentile(voice[starts[i]:starts[i + 1]], 90)) for i in sounds}
    usual = float(np.percentile(list(top.values()), 50, method='higher'))
    side = fr(0.06)                                 # the slope into the gap belongs to the gap
    for i in held:
        a, b = int(starts[i]), int(starts[i + 1])
        n = b - a
        # A sound silent from its start has no level of its own: what this voice usually sings.
        level = max(top[i], usual - 6)
        low = voice[a:b] < level - fall
        gaps, k = [], 0
        while k < n:
            if not low[k]:
                k += 1
                continue
            e = k
            while e < n and low[e]:
                e += 1
            fade = e == n and i + 1 < len(seq) and seq[i + 1] in ('SP', 'AP') and k >= n - max(n // 3, fr(edge))
            if e - k > fr(edge) and not fade:
                gaps.append((k, e))
            k = e
        if not gaps:
            continue
        good = ~low
        for k, e in gaps:
            good[max(0, k - side):min(n, e + side)] = False
        x = np.arange(n)
        for c in out:
            y = curves[c][0][a:b]
            if good.sum() >= 3:
                # Anchored on the middle of what is sung on either side, not on single frames.
                smooth = np.array([np.median(y[max(0, j - 5):j + 6][good[max(0, j - 5):j + 6]]) if good[j] else 0.0 for j in x])
                fill = np.interp(x, x[good], smooth[good])
            else:
                sung = [np.median(curves[c][0][starts[j]:starts[j + 1]][voice[starts[j]:starts[j + 1]] > top[j] - fall])
                        for j in sounds if top[j] > usual - 6]
                fill = np.full(n, np.median(sung))
            mend = np.zeros(n)
            for k, e in gaps:
                mend[max(0, k - side):min(n, e + side)] = 1.0
            out[c][0][a:b] = y * (1 - mend) + fill * mend
    return out


def quick_leaps(pitch: np.ndarray, notes, ph_dur, seq, word_div, leap: float = 7, hold: int = 20) -> np.ndarray:
    """A leap of a fifth or more: the old note is held until the consonants before the new syllable,
    and the voice moves across them. The pitch model slid the vowel down an octave over 0.2 s before
    the consonant, heard as an extra syllable ("da (dum) bom"). notes: (midi or None, frames)."""
    out = pitch.astype(np.float64).copy()
    ph_start = np.concatenate([[0], np.cumsum(ph_dur)]).astype(int)
    tail = {}       # where a group ends -> where its consonants after the vowel begin
    k = 0
    for n in word_div:
        vs = [i for i in range(k, k + n) if vowel(seq[i])]
        tail[int(ph_start[k + n])] = int(ph_start[vs[-1] + 1]) if vs else int(ph_start[k + n])
        k += n
    starts = np.concatenate([[0], np.cumsum([f for _, f in notes])]).astype(int)
    for j in range(1, len(notes)):
        a, b = notes[j - 1][0], notes[j][0]
        if a is None or b is None or abs(b - a) < leap:
            continue
        B = int(starts[j])
        c = tail.get(B, B)
        if c >= B - 1:                   # no consonant between (a melisma, vowel to vowel): a short move
            c = B - 3
        end = min(len(out) - 1, B + 2)
        lo = max(0, c - hold)
        if c <= lo or end <= c:
            continue
        out[lo:c] = np.maximum(out[lo:c], a - 1) if b < a else np.minimum(out[lo:c], a + 1)
        out[c:end] = np.linspace(out[c - 1], out[end], end - c, endpoint=False)
    return out.astype(pitch.dtype)


class Fallback:
    """The acoustic model on the GPU (PyTorch); should that fail, the ONNX model on the CPU sings."""
    def __init__(self, first, second):
        self.first, self.second = first, second

    def run(self, names, feed):
        try:
            out = self.first.run(names, feed)
            if np.isfinite(out[0]).all():
                return out
            print('acoustic model on the GPU gave no spectrogram; again with ONNX', file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            print(f'acoustic model on the GPU failed ({str(e)[:200]}); again with ONNX', file=sys.stderr)
        return self.second().run(names, feed)


def acoustic_model(a, aco: str, sess):
    onnx_model = lambda: sess(model_file(aco, '.onnx'))  # noqa: E731
    if a.acoustic == 'onnx':
        return onnx_model()
    if speakers_of(aco):                           # torch_acoustic.py knows the one-voice model only
        if a.acoustic == 'torch':
            raise SystemExit('--acoustic torch: not for a model of several voices')
        return onnx_model()
    import torch_acoustic as ta
    folder = os.path.join(os.path.dirname(os.path.abspath(a.model)), 'torch', 'acoustic')
    if not ta.ready(folder):
        if a.acoustic == 'torch':
            raise SystemExit(f'no PyTorch acoustic model in {folder}: run torch_acoustic.py prepare')
        return onnx_model()
    device = ta.gpu()
    if device is None and a.acoustic == 'auto':
        return onnx_model()                        # on the CPU the ONNX model is faster
    try:
        return Fallback(ta.TorchAcoustic(a.diffsinger, device or 'cpu', folder), onnx_model)
    except Exception as e:  # noqa: BLE001
        print(f'PyTorch acoustic model not loaded ({str(e)[:200]}); ONNX instead', file=sys.stderr)
        return onnx_model()


def cpu_options(threads: int = 0, spin: bool = False):
    """Idle threads sleep instead of spinning. ONNX Runtime's default keeps every core busy waiting, per model
    and per render worker: two workers then sing slower than one, and anything else on the computer makes it
    much worse (measured on 4 cores, two workers: half the time and less than half the CPU without)."""
    o = ort.SessionOptions()
    o.intra_op_num_threads = threads
    if not spin:
        o.add_session_config_entry('session.intra_op.allow_spinning', '0')
    return o


class Session:
    """A voice model on the CPU, or (coreml) on the Apple Neural Engine/GPU through the copy that
    coreml_patch.py made; should that fail to load or run, the CPU takes over."""
    def __init__(self, path: str, coreml: bool = False, options=None):
        self.path, self.coreml, self.options = path, None, options or cpu_options()
        patched = path[:-len('.onnx')] + '.coreml.onnx'
        if coreml and os.path.exists(patched) and 'CoreMLExecutionProvider' in ort.get_available_providers():
            for opts in ({'ModelFormat': 'MLProgram', 'MLComputeUnits': 'ALL'}, {}):
                try:
                    self.coreml = ort.InferenceSession(patched, providers=[('CoreMLExecutionProvider', opts), 'CPUExecutionProvider'])
                    break
                except Exception as e:  # noqa: BLE001
                    print(f'CoreML: {os.path.basename(patched)} not loaded ({str(e)[:200]})', file=sys.stderr)
        self.cpu = None if self.coreml else ort.InferenceSession(path, self.options, providers=['CPUExecutionProvider'])

    def run(self, names, feed):
        if self.coreml:
            try:
                return self.coreml.run(names, feed)
            except Exception as e:  # noqa: BLE001
                print(f'CoreML: {os.path.basename(self.path)} failed, on the CPU instead ({str(e)[:200]})', file=sys.stderr)
                self.coreml = None
        if self.cpu is None:
            self.cpu = ort.InferenceSession(self.path, self.options, providers=['CPUExecutionProvider'])
        return self.cpu.run(names, feed)


def regulate(pred: np.ndarray, word_div, word_dur) -> np.ndarray:
    """Phone durations scaled so that each group lasts exactly its note (DiffSinger's rhythm regulator)."""
    out, k = [], 0
    for n, total in zip(word_div, word_dur):
        p = np.maximum(pred[k:k + n].astype(np.float64), 1e-3)
        cum = np.round(np.cumsum(p) / p.sum() * total).astype(int)
        d = np.diff(np.concatenate([[0], cum]))
        out.extend(np.maximum(d, 0))
        k += n
    return np.array(out, np.int64)


class Vocoder:
    """NSF-HiFiGAN, loaded once: spectrogram and f0 in, samples out."""
    def __init__(self, vocoder_dir: str, diffsinger_dir: str, device: str = 'cpu'):
        import pathlib, types
        os.environ.setdefault('PYTORCH_ENABLE_MPS_FALLBACK', '1')   # an operation the GPU lacks runs on the CPU
        import torch
        self.torch = torch
        # DiffSinger's vocoder code imports lightning only for a log line; a stand-in keeps it light
        # (when lightning is installed, for the PyTorch acoustic model, the real one serves).
        try:
            import lightning.pytorch.utilities.rank_zero  # noqa: F401
        except ImportError:
            stub = types.ModuleType('lightning.pytorch.utilities.rank_zero')
            stub.rank_zero_info = print
            for name in ('lightning', 'lightning.pytorch', 'lightning.pytorch.utilities'):
                sys.modules.setdefault(name, types.ModuleType(name))
            sys.modules['lightning.pytorch.utilities.rank_zero'] = stub
        sys.path.insert(0, diffsinger_dir)
        from modules.nsf_hifigan.models import load_model  # noqa: E402
        ckpt = next(pathlib.Path(vocoder_dir).rglob('model.ckpt'))
        self.gen, _ = load_model(ckpt)
        if device == 'auto':
            device = 'mps' if getattr(torch.backends, 'mps', None) and torch.backends.mps.is_available() else 'cpu'
        self.device = device
        if device != 'cpu':
            self.gen = self.gen.to(device)

    def __call__(self, mel: np.ndarray, f0: np.ndarray) -> np.ndarray:
        torch = self.torch
        if self.device != 'cpu':
            # The Apple GPU: several times faster than the CPU. Should it fail, the CPU sings it as before.
            try:
                with torch.no_grad():
                    y = self.gen(torch.from_numpy(mel).transpose(1, 2).to(self.device), torch.from_numpy(f0).to(self.device))
                out = y.view(-1).float().cpu().numpy()
                if np.isfinite(out).all():
                    return out
                print('vocoder on the GPU gave no sound; again on the CPU', file=sys.stderr)
            except Exception as e:  # noqa: BLE001
                print(f'vocoder on the GPU failed ({e}); again on the CPU', file=sys.stderr)
            self.gen, self.device = self.gen.to('cpu'), 'cpu'
        # Without oneDNN: it compiles its kernels for every new length and keeps them. Phrases all differ in
        # length, so that cost about 0.3 GB and several seconds each (15 GB in 30 phrases: killed).
        with torch.no_grad(), torch.backends.mkldnn.flags(enabled=False):
            y = self.gen(torch.from_numpy(mel).transpose(1, 2), torch.from_numpy(f0))
        return y.view(-1).numpy()

if __name__ == '__main__':
    main()
