"""Local render service: the app asks it to sing a piece with the trained voice and fetches one audio
file per part. Same API the cloud service will offer later (docs/PLAN.md, "Singing voice in the app").

  python render_service.py [--port 8765] [--host 127.0.0.1] [--origin http://localhost:5173 ...]

Started by ./serve.sh after ./setup_mac.sh. Binds to 127.0.0.1 only; answers CORS requests from
localhost origins (and any --origin). One piece renders at a time, phrase by phrase in the order of the
music (phrases.py: each voice is cut at its rests), by render workers that stay loaded (render.py
--serve); on an Apple-silicon Mac two workers side by side. Each phrase is offered as soon as it is
sung (parts[id].segments), so the app can play the start while the rest renders; finished parts are kept in a
cache (.local/cache), so asking again for the same piece and settings is answered at once. Asking
while it is still being rendered (the app reloaded) gives the job already running, not a second one.

  GET    /v1/health                       {ok, version, model}
  GET    /v1/voices                       [{id, name, lowMidi, highMidi, languages, licence, styles}]: the voices the model has
  POST   /v1/jobs                         {timeline | score, parts?, voice?, voices?, style?, styles?, language?, tempo?, transpose?, swing?,
                                           title?, from?, dryRun?} (from: as /listen's at) -> 202 {id, key, estimateSec}
                                           (dryRun: 200 {key, estimateSec, cached, active: id of the job rendering it, or null, voices})
    voices: {partId: voice id}, who sings which part; voice: one for all others. A part without either
    gets the one its name is cast with (CAST: tenors Matteo, altos Alt 1 ...), else the voice its notes suit best. Each part is cached by itself: another voice (or another note)
    in one part renders only that part again.
    style: how all parts are coloured, styles: {partId: style} on top of it, value by value. A style has
    any of breath, power, tension, tone, consonants, expression, each -1..1 (render.py's STYLES; a voice's
    `styles` are those the model can do; the first three it must have been trained with).
    timeline: the app's own notes (timeline_score.py): {bpm, parts: [{id, name, notes: [{start, dur,
    midi, lyric?, join?, sing?}]}]} (sing: for the balance, balance.py;
    a part may carry of: the id of the part it is a further singer of, and is then sung with its voice) -- preferred, it lines up exactly with the app's playback. score:
    MusicXML text, converted here (tempo and swing apply to it only).
  GET    /v1/jobs                         [{id, key, title, state, progress}]: queued and running, in turn
  GET    /v1/jobs/{id}                    {state, progress, parts: {id: {name, voice, state, url?, segments}}, offsetSec, error?,
                                           balanced: whether the audio comes with the balance}
                                           segments: [{start, url}] the phrases sung so far; start: seconds into
                                           the part's file (which has offsetSec before beat 0)
  GET    /v1/jobs/{id}/parts/{partId}     audio/wav (44.1 kHz mono): the whole part, once done
  GET    /v1/jobs/{id}/parts/{partId}/segments/{n}   audio/wav: one phrase
  DELETE /v1/jobs/{id}                    cancel
  POST   /v1/jobs/{id}/listen             {at}: where the listener is (seconds of music from beat 0): the phrases
                                           from there on are sung first, those before it after them
  GET    /v1/glossary                     {de: [{text, group, suggested, say, ok, word}], en: [...]}
  PUT    /v1/glossary                     {lang, text, say, ok, group?}   (decided by ear, kept in .local)
  GET    /lab                             the listening lab: try spellings of a cappella syllables
  (POST /v1/jobs with glossary: false renders the lyrics as written: what the lab does)
"""
import argparse, hashlib, json, os, platform, re, shutil, subprocess, sys, tempfile, threading, time, uuid
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from balance import asked

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL = os.path.join(HERE, '.local')
# Bump when the rendered audio for the same request changes (renderer or converter behaviour).
VERSION = '2027.01.01'
# Clearer consonants (render.py --clear) and English passages in German pieces read as English (g2p.mark_english):
# on since 2027.01.01 (the owner heard them, VOICE-CARE.md). Switching it needs a new VERSION.
CLEAR = True
OFFSET_SEC = 0.4          # render.py starts every voice with this much silence before beat 0
MAX_BODY = 20 * 1024 * 1024
# speaker: the singer's name in the model. sung: what the training recordings cover (1st and 99th
# percentile of the sung time) and its middle (median), MIDI: who suits a part (suits()). sound: a fixed
# treatment after the singing (sound.py). style: how this voice always sings (render.py's STYLES); what the
# app asks for a piece or part comes on top. Both are in the cache key: a change renders this voice again.
VOICES = [{
    'id': 'frederick', 'name': 'Frederick', 'lowMidi': 31, 'highMidi': 80, 'languages': ['de', 'en'],
    'licence': 'Voice: Frederick (private). Vocoder: OpenVPI PC-NSF-HiFiGAN, CC BY-NC-SA 4.0.',
    'speaker': 'bass', 'sung': (35, 49, 71),
}, {
    'id': 'matteo', 'name': 'Matteo', 'lowMidi': 36, 'highMidi': 72, 'languages': ['de', 'en'],
    'licence': 'Voice: Matteo (private). Vocoder: OpenVPI PC-NSF-HiFiGAN, CC BY-NC-SA 4.0.',
    'speaker': 'matteo', 'sung': (39, 55, 64),
    # Owner (2026-12-22, "leicht"): on the same notes he has about 9 dB less than Frederick at 2-4 kHz and got lost.
    # The gain makes up for the compressor and adds 1 dB (measured on three Evening Rise voices).
    'sound': {'bells': [[2900, 4, 0.9], [220, -1.5, 0.8]], 'threshold': -24, 'ratio': 2, 'gain': 6.5},
}, {
    'id': 'alt1', 'name': 'Alt 1', 'lowMidi': 48, 'highMidi': 85, 'languages': ['de', 'en'],
    'licence': 'Voice: Alt 1 (private). Vocoder: OpenVPI PC-NSF-HiFiGAN, CC BY-NC-SA 4.0.',
    'speaker': 'alt1', 'sung': (53, 62, 75),
    # Owner (2026-12-28): steadier. Held notes move by 34 cents by themselves (Matteo 29, Frederick 41); towards -1 straighter.
    'style': {'expression': -0.3},
}]


def voices_in(model: str) -> list[dict]:
    """The voices this model sings with: those it has as speakers; a model of one voice is the first's."""
    from render import speakers_of
    there = speakers_of(os.path.join(model, 'acoustic'))
    if not there:
        return [VOICES[0] | {'speaker': None}]
    return [v for v in VOICES if v['speaker'] in there]


# The ensemble's casting (owner, 2026-12-28), by the part's name: basses and baritones Frederick, tenors Matteo,
# sopranos and altos Alt 1. A model without the first one named sings with the next. Everyone else (melody,
# "Voice 3") goes by the notes.
CAST = [(re.compile(r'(s|sop\w*|sopr\w*)', re.I), ('alt1', 'frederick')),
        (re.compile(r'(a|alt|alto|altos|alti|altus|contralto\w*)', re.I), ('alt1', 'matteo')),
        (re.compile(r'(t|ten|tenor\w*|ténor\w*)', re.I), ('matteo',)),
        (re.compile(r'(b|bs|bass\w*|bar|barit\w*|baryton\w*)', re.I), ('frederick',))]


def cast(name: str, voices: list[dict]) -> dict | None:
    """Who sings a part of this name, if the casting says so: read from its first word (T2, Tenor II, B. 1)."""
    word = re.match(r'[^\W\d_]+', name.strip())
    who = next((who for rx, who in CAST if word and rx.fullmatch(word.group())), ())
    return next((v for w in who for v in voices if v['id'] == w), None)


def with_own_style(voice: dict, style: dict[str, float]) -> dict[str, float]:
    """What a part asks for, on top of how its voice always sings."""
    own = voice.get('style') or {}
    out = {k: round(max(-1.0, min(1.0, own.get(k, 0) + style.get(k, 0))), 3) for k in sorted({*own, *style})}
    return {k: v for k, v in out.items() if v}


def suits(notes: list[tuple[float, float]], voices: list[dict]) -> dict:
    """The voice for a part, by its notes (midi, length): the one whose middle is nearest, notes outside
    what it recorded counting extra (a soprano line goes to the voice with the falsetto)."""
    def strain(v):
        low, middle, high = v['sung']
        return sum(d * (abs(m - middle) + 2 * max(0, low - m, m - high)) for m, d in notes)
    return min(voices, key=strain)


def score_notes(score: str) -> dict[str, list[tuple[float, float]]]:
    """(midi, length) of every note of every part of a MusicXML score."""
    step = dict(zip('CDEFGAB', (0, 2, 4, 5, 7, 9, 11)))
    out = {}
    for p in ET.fromstring(score).iter('part'):
        notes, div = out.setdefault(p.get('id'), []), 1
        for m in p.findall('measure'):
            for e in m:
                if e.tag == 'attributes':
                    div = int(e.findtext('divisions') or div)
                pitch = e.find('pitch') if e.tag == 'note' else None
                if pitch is not None:
                    midi = 12 * (int(pitch.findtext('octave')) + 1) + step[pitch.findtext('step')] + float(pitch.findtext('alter') or 0)
                    notes.append((midi, float(e.findtext('duration') or 0) / div))
    return out


def apple_silicon() -> bool:
    return sys.platform == 'darwin' and platform.machine() == 'arm64'


def model_id(paths) -> str:
    """A short id of the model files (names and sizes): part of the cache key."""
    h = hashlib.sha256()
    for root in paths:
        for dirpath, _, files in sorted(os.walk(root)):
            for f in sorted(files):
                if f.endswith('.coreml.onnx'):            # coreml_patch.py's copies compute the same
                    continue
                p = os.path.join(dirpath, f)
                h.update(f'{os.path.relpath(p, root)}:{os.path.getsize(p)}'.encode())
    return h.hexdigest()[:12]


def parts_of(score: str):
    """(id, name, has notes) of every part, and all lyric words (for the language)."""
    root = ET.fromstring(score)
    names = {sp.get('id'): sp.findtext('part-name') or sp.get('id') for sp in root.iter('score-part')}
    parts = []
    for p in root.iter('part'):
        has_notes = any(n.find('pitch') is not None for n in p.iter('note'))
        parts.append((p.get('id'), names.get(p.get('id'), p.get('id')), has_notes))
    words = [w for l in root.iter('lyric') for w in re.findall(r"[a-zäöüß']+", (l.findtext('text') or '').lower())]
    return parts, words


def timeline_words(timeline: dict) -> list[str]:
    """The lyric words of a timeline (for the language): its syllables joined into words, as the
    app sends one syllable per note ("Har" join, "der" -> "harder")."""
    words = []
    for p in timeline['parts']:
        word = ''
        for n in p['notes']:
            text = (n.get('lyric') or '').strip()
            if not text:
                continue
            word += text.strip('-')
            if not n.get('join'):
                words += re.findall(r"[a-zäöüß']+", word.lower())
                word = ''
        words += re.findall(r"[a-zäöüß']+", word.lower())
    return words


GLOSSARY = os.path.join(HERE, 'glossary.json')                 # the list (in Git)
GLOSSARY_LOCAL = os.path.join(LOCAL, 'glossary-local.json')    # the ear's decisions (this computer)


class Glossary:
    """How a cappella syllables are spelt for the voice, per language: the list in glossary.json
    (syllable, spelling, group, ok: ticked by the owner's ear and brought into the repo), and what is
    decided by listening in the lab (/lab) -- a spelling and a tick, kept in .local so pulling never
    clashes; it wins over the list. Only ticked entries change a piece's lyrics."""

    def __init__(self, path=GLOSSARY, local=GLOSSARY_LOCAL):
        self.path, self.local = path, local
        self.lock = threading.Lock()

    def _read(self, path, default):
        try:
            with open(path, encoding='utf-8') as f:
                return json.load(f)
        except (OSError, ValueError):
            return default

    def entries(self, lang: str) -> list[dict]:
        base = self._read(self.path, {}).get(lang, [])
        mine = self._read(self.local, {}).get(lang, {})
        out, seen = [], set()
        for e in base:
            d = mine.get(e['text'], {})
            out.append({'text': e['text'], 'group': e.get('group', ''), 'suggested': e.get('say', e['text']),
                        'say': d.get('say', e.get('say', e['text'])), 'ok': bool(d.get('ok', e.get('ok')))})
            seen.add(e['text'])
        for text, d in mine.items():
            if text not in seen:
                out.append({'text': text, 'group': d.get('group') or 'Eigene', 'suggested': text,
                            'say': d.get('say', text), 'ok': bool(d.get('ok'))})
        return out

    def decide(self, lang: str, text: str, say: str, ok: bool, group: str = ''):
        text, say = norm_syllable(text), say.strip().lower()
        if lang not in ('de', 'en') or not text or not say or len(text) > 60 or len(say) > 60:
            raise ValueError('glossary: lang de or en, text and say (at most 60 characters)')
        with self.lock:
            mine = self._read(self.local, {})
            entry = {'say': say, 'ok': bool(ok)}
            if group:
                entry['group'] = group[:40]
            mine.setdefault(lang, {})[text] = entry
            os.makedirs(os.path.dirname(self.local), exist_ok=True)
            tmp = self.local + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(mine, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.local)

    def mapping(self, lang: str) -> dict[str, str]:
        """Ticked entries only: written syllable (or hyphenated word) -> spelling for the voice."""
        return {e['text']: e['say'] for e in self.entries(lang) if e['ok'] and e['say'] != e['text']}


def norm_syllable(text: str) -> str:
    """A lyric as the glossary writes it: lower case, no punctuation but hyphens and apostrophes."""
    return re.sub(r"[^\w'’-]", '', (text or '').strip().lower()).strip('-')


def apply_glossary(timeline: dict, mapping: dict[str, str], is_word=None, scat=()) -> dict:
    """The timeline with its scat respelt: a word (one syllable, or syllables joined by the app's
    join flags) found in the mapping gets the mapping's spelling, syllable by syllable. Only whole
    words: a syllable inside a word (the "da" of "da-mals") is never touched. A real word that is
    also a scat syllable (is_word: in the language's dictionary; en I, a, do, no; de du, da, ja) is
    respelt only among scat: when the words before and after it in the voice are scat too (in
    `scat`, the glossary's syllables, or no dictionary word): "du du du", not "du bist"."""
    if not mapping:
        return timeline
    parts = []
    for p in timeline['parts']:
        notes = [dict(n) for n in p['notes']]
        words, cur = [], []
        for i, n in enumerate(notes):
            if not (n.get('lyric') or '').strip():
                continue
            cur.append(i)
            if not n.get('join'):
                words.append(cur)
                cur = []
        if cur:
            words.append(cur)
        written = [[norm_syllable(notes[i]['lyric']) for i in w] for w in words]

        def is_scat(k):
            joined = ''.join(written[k])
            return '-'.join(written[k]) in scat or joined in scat or joined in mapping or not is_word(joined)

        for k, word in enumerate(words):
            syls = written[k]
            say = mapping.get('-'.join(syls)) or mapping.get(''.join(syls))
            if not say:
                continue
            if is_word and is_word(''.join(syls)) and not all(is_scat(j) for j in (k - 1, k + 1) if 0 <= j < len(words)):
                continue
            new = say.split('-')
            if len(new) != len(word):        # another number of syllables: all on the first note
                new = [say.replace('-', '')] + [''] * (len(word) - 1)
            for i, t in zip(word, new):
                if t:
                    notes[i]['lyric'] = t
                else:
                    notes[i].pop('lyric', None)
                    notes[i].pop('join', None)
            notes[word[-1]]['join'] = False
            for i in word[:-1]:
                if 'lyric' in notes[i]:
                    notes[i]['join'] = len(new) == len(word)
        parts.append({**p, 'notes': notes})
    return {**timeline, 'parts': parts}


def seconds_of(score_txt: str) -> float:
    """Length of a converted voice (render.py score): its beats at its tempo, plus the silences."""
    with open(score_txt, encoding='utf-8') as f:
        lines = [l.split() for l in f if l.split()]
    bpm = float(lines[0][1])
    beats = 0.0
    for r in lines[1:]:
        if r[0] == 'dyn':
            continue
        if r[0] in ('rest', 'breath'):
            beats += float(r[1])
        else:
            beats += sum(float(b) for x in r[2].split(',') for b in x.split('~'))
    return beats * 60 / bpm + 2 * OFFSET_SEC


def listen_at(value) -> float:
    """Seconds of music where the listener is (POST /v1/jobs from, /listen at); 0 if not a number."""
    try:
        at = float(value)
    except (TypeError, ValueError):
        return 0.0
    return at if 0 < at < 1e6 else 0.0


def next_task(tasks, at: float) -> int:
    """Which phrase to sing next: the first (in the music's order) still to come from where the listener
    is -- one that has started there included --, and once those are sung, the first of those before."""
    return min(range(len(tasks)), key=lambda i: (tasks[i][5] <= at, tasks[i][0], tasks[i][1]))


class Job:
    def __init__(self, key, req, parts, language, title='', voices=None, part_keys=None, styles=None):
        self.id = uuid.uuid4().hex[:12]
        self.key = key
        self.title = title           # the piece's name, only to show which one is rendering
        self.req = req
        self.language = language
        self.voices = voices or {}         # part id -> who sings it (a VOICES entry)
        self.styles = styles or {}         # part id -> how it is coloured
        self.part_keys = part_keys or {}   # part id -> its own cache key
        self.parts = {pid: {'name': name, 'state': 'queued'} for pid, name in parts}
        self.state = 'queued'
        self.error = None
        self.cancelled = False
        self.halted = False          # another voice of it failed: the rest stop
        self.at = 0.0                # where the listener is (seconds of music): sung from there first
        self.procs = set()           # the render processes running for it (several voices at once)
        self.current = {}            # (part id, phrase) -> (start time, estimated seconds, sung seconds): rendering now
        self.done_parts = 0
        self.total_sec = 0.0         # sung seconds of all phrases to render, and of those done
        self.done_sec = 0.0

    def progress(self) -> float:
        if not self.total_sec:
            return round(min(1.0, self.done_parts / (len(self.parts) or 1)), 3)
        p = self.done_sec
        if self.state == 'running':
            for start, est, sec in list(self.current.values()):
                p += min(0.95, (time.time() - start) / max(0.5, est)) * sec
        return round(min(1.0, p / self.total_sec), 3)


class Service:
    voices = VOICES[:1]
    styles = ['tone', 'consonants', 'expression']

    balancing = threading.Lock()

    def __init__(self, a):
        self.a = a
        self.voices = voices_in(a.model)
        from render import styles_of
        self.styles = styles_of(a.model)
        if not self.voices:
            raise SystemExit(f'{a.model}: none of its singers is in VOICES')
        self.cache = a.cache
        os.makedirs(self.cache, exist_ok=True)
        self.model = model_id([a.model, a.vocoder])
        self.jobs: dict[str, Job] = {}
        self.glossary = Glossary()
        self.queue: list[Job] = []
        self.lock = threading.Lock()
        self.parallel = max(1, a.parallel or (2 if apple_silicon() else 1))
        self.workers = [Worker(self, n) for n in range(self.parallel)]
        # Loaded now (a few seconds each), so the first piece starts singing at once.
        for w in self.workers:
            threading.Thread(target=w.warm, daemon=True).start()
        self.wake = threading.Event()
        speed_file = os.path.join(self.cache, 'speed.json')
        # Render seconds per second of singing, learnt from finished parts (2.0 on a 4-core container).
        self.speed = 2.0
        if os.path.exists(speed_file):
            with open(speed_file) as f:
                self.speed = json.load(f).get('speed', 2.0)
        sys.path.insert(0, HERE)
        from g2p import G2P, fetch_german_dict
        self.g2p = G2P(fetch_german_dict(os.path.expanduser('~/.cache/lightscore-voice')))
        threading.Thread(target=self.worker, daemon=True).start()

    # --- requests ---------------------------------------------------------------------------------
    def submit(self, req: dict) -> Job:
        timeline = req.get('timeline')
        score = req.get('score')
        if timeline is not None:
            from timeline_score import check
            if not isinstance(timeline, dict):
                raise ValueError('timeline: an object')
            check(timeline)
            score = None
        elif not isinstance(score, str) or '<score-partwise' not in score:
            raise ValueError('timeline (the app\'s notes) or score (MusicXML score-partwise text) expected')
        by_id = {v['id']: v for v in self.voices}
        chosen = req.get('voices') or {}
        if not isinstance(chosen, dict):
            raise ValueError('voices: {part id: voice id}')
        from render import check_style
        base, own = check_style(req.get('style')), req.get('styles') or {}
        if not isinstance(own, dict):
            raise ValueError('styles: {part id: style}')
        for style in (base, *own.values()):
            lacking = set(check_style(style)) - set(self.styles)
            if lacking:
                raise ValueError(f'style: this model has no {", ".join(sorted(lacking))}')
        for v in [req.get('voice'), *chosen.values()]:
            if v is not None and (not isinstance(v, str) or v not in by_id):
                raise ValueError(f'voice: unknown (there are {", ".join(by_id)})')
        transpose = float(req.get('transpose', 0))
        if abs(transpose) > 12:
            raise ValueError('transpose: at most 12 semitones')
        swing = float(req.get('swing', 0.5))
        if not 0.5 <= swing <= 0.75:
            raise ValueError('swing: 0.5 (straight) to 0.75')
        tempo = req.get('tempo')
        if tempo is not None and not 20 <= float(tempo) <= 400:
            raise ValueError('tempo: 20 to 400 quarter notes per minute')
        if timeline is not None:
            all_parts = [(p['id'], p.get('name') or p['id'], bool(p['notes'])) for p in timeline['parts']]
            words = timeline_words(timeline)
        else:
            try:
                all_parts, words = parts_of(score)
            except ET.ParseError as e:
                raise ValueError(f'score: not valid XML ({e})')
        wanted = req.get('parts')
        parts = [(pid, name) for pid, name, notes in all_parts if notes and (not wanted or pid in wanted)]
        if not parts:
            raise ValueError('parts: none with notes')
        language = req.get('language') or self.g2p.language(words, 'de')
        if language not in ('de', 'en'):
            raise ValueError('language: de or en')
        if timeline is not None and req.get('glossary', True):
            timeline = apply_glossary(timeline, self.glossary.mapping(language), lambda w: self.g2p.known(w, language),
                                      {e['text'] for e in self.glossary.entries(language)})
        settings = {'language': language, 'tempo': tempo, 'transpose': transpose, 'swing': swing}
        if timeline is not None:
            # Without what the balance is made of: it is laid over what is sung, which stays the same.
            sources = {p['id']: [timeline['bpm'], [{k: v for k, v in n.items() if k != 'sing'} for n in p['notes']]] for p in timeline['parts']}
            notes = {p['id']: [(n['midi'], n['dur']) for n in p['notes']] for p in timeline['parts']}
        else:
            sources, notes = {pid: score for pid, _ in parts}, score_notes(score)
        voices, styles, part_keys = {}, {}, {}
        # A part that divides comes as one per singer: the further ones (`of` the part) sing with its voice and values.
        of = {p['id']: p['of'] for p in timeline['parts'] if p.get('of')} if timeline is not None else {}
        for pid, name in sorted(parts, key=lambda p: p[0] in of):
            first = of.get(pid)
            named = chosen.get(pid) or (voices[first]['id'] if first in voices else None) or req.get('voice')
            voices[pid] = by_id[named] if named else cast(name, self.voices) or suits([(m + transpose, d) for m, d in notes[pid]], self.voices)
            # Over the piece's style the part's own values, a 0 included (this voice as it is).
            styles[pid] = check_style({**base, **(own.get(pid) or own.get(first) or {})})
            sound = voices[pid].get('sound')
            part_keys[pid] = hashlib.sha256(json.dumps([sources[pid], settings, voices[pid]['id'], with_own_style(voices[pid], styles[pid]), VERSION, self.model]
                                                       + ([sound] if sound else []), sort_keys=True).encode()).hexdigest()[:20]
        balance = timeline is not None and any(asked(p['notes']) for p in timeline['parts'])
        key = hashlib.sha256(json.dumps(sorted(part_keys.items()) + (['balance'] if balance else [])).encode()).hexdigest()[:20]
        title = req.get('title') or ''
        if not isinstance(title, str):
            raise ValueError('title: text')
        job = Job(key, settings | {'score': score, 'timeline': timeline}, parts, language, title.strip()[:120],
                  voices, part_keys, styles)
        for pid in job.parts:
            if os.path.exists(self.part_path(part_keys[pid], pid)):
                job.parts[pid]['state'] = 'done'
                job.done_parts += 1
        if req.get('dryRun'):
            return job
        at = listen_at(req.get('from', 0))
        with self.lock:
            # Already being rendered (asked again after the app reloaded): that job, not a second one.
            running = self.active(key)
            if running:
                running.at = at
                return running
            job.at = at
            self.jobs[job.id] = job
            if job.done_parts == len(job.parts):
                job.state = 'done'
            else:
                self.queue.append(job)
                self.wake.set()
        return job

    def active(self, key: str):
        """The job queued or rendering this key, if any."""
        return next((j for j in self.jobs.values() if j.key == key and j.state in ('queued', 'running') and not j.cancelled), None)

    def running(self) -> list:
        """The jobs still to finish: the one rendering first, then the queue in turn."""
        with self.lock:
            todo = [j for j in self.jobs.values() if j.state == 'running' and not j.cancelled]
            todo += [j for j in self.queue if not j.cancelled]
        return [{'id': j.id, 'key': j.key, 'title': j.title, 'state': j.state, 'progress': j.progress()} for j in todo]

    def estimate(self, job: Job) -> float:
        todo = [pid for pid, p in job.parts.items() if p['state'] != 'done']
        tl = job.req.get('timeline')
        if tl is not None:
            ends = {p['id']: max((n['start'] + n['dur'] for n in p['notes']), default=0) for p in tl['parts']}
            return round(sum(ends.get(pid, 0) * 60 / tl['bpm'] for pid in todo) * self.speed / self.at_once(len(todo)), 1)
        bpm = job.req['tempo'] or 90
        root = ET.fromstring(job.req['score'])
        first = root.find('part')
        div, beats = 1, 0.0
        for m in first.findall('measure'):
            d = m.find('attributes/divisions')
            div = int(d.text) if d is not None else div
            beats += sum(int(n.findtext('duration') or 0) / div for n in m.findall('note') if n.find('chord') is None)
        todo = sum(1 for p in job.parts.values() if p['state'] != 'done')
        return round(todo * (beats * 60 / bpm) * self.speed / self.at_once(todo), 1)

    def at_once(self, parts: int) -> int:
        """How many voices render side by side (speed is learnt per voice, so the whole takes less)."""
        return max(1, min(self.parallel, parts))

    def status(self, job: Job) -> dict:
        out = {'id': job.id, 'key': job.key, 'state': job.state, 'progress': 1.0 if job.state == 'done' else job.progress(),
               'language': job.language, 'offsetSec': OFFSET_SEC, 'parts': {},
               'balanced': self.balances(job)}
        for pid, p in job.parts.items():
            out['parts'][pid] = {'name': p['name'], 'voice': job.voices[pid]['id'], 'state': p['state'], 'segments': [
                {'start': round(seg['start'], 6), 'url': f'/v1/jobs/{job.id}/parts/{pid}/segments/{seg["index"]}'}
                for seg in list(p.get('segments', []))]}
            if p['state'] == 'done':
                out['parts'][pid]['url'] = f'/v1/jobs/{job.id}/parts/{pid}'
        if job.error:
            out['error'] = job.error
        return out

    def cancel(self, job: Job):
        job.cancelled = True
        with self.lock:
            if job in self.queue:
                self.queue.remove(job)
        for proc in list(job.procs):
            if proc.poll() is None:
                proc.terminate()
        if job.state in ('queued', 'running'):
            job.state = 'cancelled'

    def part_path(self, key: str, pid: str) -> str:
        return os.path.join(self.cache, key, re.sub(r'[^A-Za-z0-9_-]', '_', pid) + '.wav')

    def segment_path(self, key: str, pid: str, index: int) -> str:
        return os.path.join(self.cache, key, 'segments', re.sub(r'[^A-Za-z0-9_-]', '_', pid) + f'-{int(index)}.wav')

    # --- rendering --------------------------------------------------------------------------------
    def worker(self):
        while True:
            self.wake.wait()
            with self.lock:
                job = self.queue.pop(0) if self.queue else None
                if not self.queue:
                    self.wake.clear()
            if job is None or job.cancelled:
                continue
            job.state = 'running'
            try:
                self.render(job)
                if not job.cancelled:
                    job.state = 'done'
            except Exception as e:                          # reported to the app, not fatal here
                if job.cancelled:
                    job.state = 'cancelled'
                else:
                    job.state, job.error = 'failed', str(e)[-500:]
            job.current = {}

    def run(self, job: Job, cmd):
        with self.lock:
            if job.cancelled or job.halted:
                raise RuntimeError('cancelled')
            proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            job.procs.add(proc)
        try:
            _, err = proc.communicate()
        finally:
            job.procs.discard(proc)
        if job.cancelled or job.halted:
            raise RuntimeError('cancelled')
        if proc.returncode != 0:
            raise RuntimeError(err.strip().splitlines()[-1] if err.strip() else f'exit {proc.returncode}')

    def render(self, job: Job):
        """The job's voices phrase by phrase, in the order of the music, on the render workers; every
        phrase is offered as soon as it is sung, every voice is kept once all its phrases are."""
        from phrases import OFFSET_SEC as LEAD, RATE, Voice
        r = job.req
        todo = [pid for pid, part in job.parts.items() if part['state'] != 'done']
        for pid in todo:
            os.makedirs(os.path.join(self.cache, job.part_keys[pid], 'segments'), exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            xml = os.path.join(tmp, 'score.musicxml')
            if r.get('score'):
                with open(xml, 'w', encoding='utf-8') as f:
                    f.write(r['score'])
            voices, tasks, remaining = {}, [], {}
            for order, pid in enumerate(todo):
                voice = voices[pid] = Voice(self.score_text(job, pid, tmp, xml), job.voices[pid].get('sound'))
                part = job.parts[pid]
                part['segments'] = []
                remaining[pid] = 0
                for k, ph in enumerate(voice.phrases):
                    seg = self.segment_path(job.part_keys[pid], pid, k)
                    if os.path.exists(seg):          # sung before (a cancelled or interrupted run): kept
                        import soundfile as sf
                        voice.add(k, sf.read(seg, dtype='float32')[0])
                        part['segments'].append({'start': voice.start(k) / RATE, 'index': k})
                        continue
                    sec = ph['end'] - ph['start'] + 2 * LEAD
                    tasks.append((ph['start'], order, pid, k, sec, ph['end']))
                    remaining[pid] += 1
                    job.total_sec += sec
                if not remaining[pid]:
                    self.finish_part(job, pid, voice)
            tasks.sort()
            lock = threading.Lock()

            def sing(worker):
                import soundfile as sf
                while True:
                    with lock:
                        if job.cancelled or job.halted or not tasks:
                            return
                        _, _, pid, k, sec, _ = tasks.pop(next_task(tasks, job.at))
                    voice, part = voices[pid], job.parts[pid]
                    part['state'] = 'running'
                    score, out = os.path.join(tmp, f'{pid}-{k}.txt'), os.path.join(tmp, f'{pid}-{k}.wav')
                    with open(score, 'w', encoding='utf-8') as f:
                        f.write(voice.score(k))
                    start = time.time()
                    job.current[(pid, k)] = (start, sec * self.speed, sec)
                    try:
                        worker.sing(score, out, r['transpose'], job.voices[pid]['speaker'],
                                    with_own_style(job.voices[pid], job.styles[pid]))
                    except RuntimeError as e:
                        if job.cancelled or job.halted:
                            raise
                        # Where: the voice and the phrase's first words, so the note can be found in the score.
                        words = [r[0] for r in map(str.split, voice.score(k).splitlines()[1:]) if r and r[0] not in ('rest', 'breath', 'dyn')]
                        raise RuntimeError(f'{e} ({part["name"]}: {" ".join(words[:6])})') from e
                    finally:
                        job.current.pop((pid, k), None)
                    raw = sf.read(out, dtype='float32')[0]
                    with lock:
                        sung, at = voice.place(k, raw)
                    path = self.segment_path(job.part_keys[pid], pid, k)
                    sf.write(path + '.part', sung, RATE, format='WAV', subtype='PCM_16')
                    os.replace(path + '.part', path)
                    with lock:
                        part['segments'].append({'start': at / RATE, 'index': k})
                        self.speed = 0.7 * self.speed + 0.3 * (time.time() - start) / max(1.0, sec)
                        with open(os.path.join(self.cache, 'speed.json'), 'w') as f:
                            json.dump({'speed': round(self.speed, 3)}, f)
                        job.done_sec += sec
                        remaining[pid] -= 1
                        last = remaining[pid] == 0
                    if last:
                        self.finish_part(job, pid, voice)

            n = self.at_once(len(tasks))
            with ThreadPoolExecutor(n) as pool:
                futures = [pool.submit(sing, w) for w in self.workers[:n]]
                done, _ = wait(futures, return_when=FIRST_EXCEPTION)
                failed = next((f for f in futures if f in done and f.exception()), None)
                if failed:
                    # One phrase failed: the other workers stop after theirs, and the job reports the error.
                    job.halted = True
                    wait(futures)
                    raise failed.exception()

    def finish_part(self, job: Job, pid: str, voice):
        import soundfile as sf
        from phrases import RATE
        path = self.part_path(job.part_keys[pid], pid)
        sf.write(path + '.part', voice.whole(), RATE, format='WAV', subtype='PCM_16')
        os.replace(path + '.part', path)
        with self.lock:
            job.parts[pid]['state'] = 'done'
            job.done_parts += 1

    @staticmethod
    def balances(job: Job) -> bool:
        return any(asked(p['notes']) for p in (job.req.get('timeline') or {}).get('parts', []))

    def audio(self, job: Job, pid: str, index: int | None = None) -> bytes:
        """A voice, or one phrase of it, as WAV: as it was sung, with the balance if the app asked for it."""
        file = self.part_path(job.part_keys[pid], pid) if index is None else self.segment_path(job.part_keys[pid], pid, index)
        if not self.balances(job):
            with open(file, 'rb') as f:
                return f.read()
        import io
        import soundfile as sf
        from balance import balanced, shape
        from phrases import OFFSET_SEC
        start = 0.0 if index is None else next(s['start'] for s in list(job.parts[pid]['segments']) if s['index'] == index)
        tl = job.req['timeline']
        with self.balancing:                                 # one at a time: the app asks for all voices at once
            sung, rate = sf.read(file, dtype='float32')
            out = io.BytesIO()
            sf.write(out, balanced(sung, rate, start - OFFSET_SEC, shape(next(p for p in tl['parts'] if p['id'] == pid)['notes'], tl['bpm'])),
                     rate, format='WAV', subtype='PCM_16')
        return out.getvalue()

    def score_text(self, job: Job, pid: str, tmp: str, xml: str) -> str:
        text = self.converted(job, pid, tmp, xml)
        if CLEAR and job.language == 'de':
            from g2p import mark_english
            text = '\n'.join(mark_english(text.splitlines(), self.g2p)) + '\n'
        return text

    def converted(self, job: Job, pid: str, tmp: str, xml: str) -> str:
        """The voice as a render.py score: from the app's timeline, or converted from MusicXML."""
        r = job.req
        if r.get('timeline') is not None:
            from timeline_score import timeline_lines
            tl = r['timeline']
            return '\n'.join(timeline_lines(next(p for p in tl['parts'] if p['id'] == pid), tl['bpm'], job.language)) + '\n'
        txt = os.path.join(tmp, f'{pid}.txt')
        conv = [sys.executable, os.path.join(HERE, 'musicxml_score.py'), xml, pid, txt, '--lang', job.language,
                '--swing', str(r['swing'])] + (['--tempo', str(r['tempo'])] if r['tempo'] else [])
        self.run(job, conv)
        with open(txt, encoding='utf-8') as f:
            return f.read()


class Worker:
    """A render.py --serve process: the voice stays loaded, one phrase after the other."""
    def __init__(self, service: Service, n: int):
        self.service, self.n = service, n
        self.proc = None
        self.lock = threading.Lock()
        self.log = os.path.join(service.cache, f'worker-{n}.log')

    def command(self):
        a = self.service.a
        return [sys.executable, os.path.join(HERE, 'render.py'), '--serve', '--model', a.model,
                '--vocoder', a.vocoder, '--diffsinger', a.diffsinger] + (['--clear'] if CLEAR else [])

    def warm(self):
        try:
            with self.lock:
                self.ensure()
        except Exception as e:  # noqa: BLE001  (tried again, and reported, when a piece needs it)
            print(f'render worker {self.n} did not start: {e}', file=sys.stderr)

    def ensure(self):
        if self.proc and self.proc.poll() is None:
            return
        log = open(self.log, 'w')
        self.proc = subprocess.Popen(self.command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True)
        log.close()
        if not self.proc.stdout.readline():
            self.proc = None
            raise RuntimeError(f'render worker did not start: {self.tail()}')

    def tail(self) -> str:
        try:
            with open(self.log, encoding='utf-8', errors='replace') as f:
                lines = [l.strip() for l in f if l.strip()]
            return lines[-1][-300:] if lines else 'no message'
        except OSError:
            return 'no log'

    def sing(self, score: str, out: str, key_shift: float, speaker: str | None = None, style=None):
        with self.lock:
            self.ensure()
            try:
                self.proc.stdin.write(json.dumps({'score': score, 'out': out, 'keyShift': key_shift, 'speaker': speaker,
                                                  'style': style or {}}) + '\n')
                self.proc.stdin.flush()
                line = self.proc.stdout.readline()
            except (BrokenPipeError, OSError):
                line = ''
            if not line:
                self.proc = None
                raise RuntimeError(f'render worker stopped: {self.tail()}')
            answer = json.loads(line)
        if 'error' in answer:
            raise RuntimeError(answer['error'])
        return answer['seconds']

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

def handler(service: Service, origins: list[str]):
    local = re.compile(r'^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$')

    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):            # quiet: one line per request
            sys.stderr.write('%s %s\n' % (self.command, self.path))

        def cors(self):
            origin = self.headers.get('Origin')
            if origin and (local.match(origin) or origin in origins):
                self.send_header('Access-Control-Allow-Origin', origin)
                self.send_header('Vary', 'Origin')
                self.send_header('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE, OPTIONS')
                self.send_header('Access-Control-Allow-Headers', 'Content-Type')
                self.send_header('Access-Control-Allow-Private-Network', 'true')

        def send_json(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.cors()
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def job_or_404(self, jid):
            job = service.jobs.get(jid)
            if job is None:
                self.send_json(404, {'error': 'no such job'})
            return job

        def do_OPTIONS(self):
            self.send_response(204)
            self.cors()
            self.end_headers()

        def do_GET(self):
            path = urlparse(self.path).path
            if path == '/v1/health':
                return self.send_json(200, {'ok': True, 'version': VERSION, 'model': service.model})
            if path == '/v1/voices':
                return self.send_json(200, [{k: x for k, x in v.items() if k not in ('speaker', 'sung', 'sound', 'style')} | {'styles': service.styles} for v in service.voices])
            if path == '/v1/glossary':
                # word: also a real word (du, I): respelt in a piece only among other syllables.
                return self.send_json(200, {lang: [e | {'word': service.g2p.known(e['text'].replace('-', ''), lang)}
                                                   for e in service.glossary.entries(lang)] for lang in ('de', 'en')})
            if path in ('/lab', '/lab/'):
                with open(os.path.join(HERE, 'lab.html'), 'rb') as f:
                    data = f.read()
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(data)
                return
            if path == '/v1/jobs':
                return self.send_json(200, service.running())
            m = re.fullmatch(r'/v1/jobs/([0-9a-f]+)', path)
            if m:
                job = self.job_or_404(m.group(1))
                return job and self.send_json(200, service.status(job))
            m = re.fullmatch(r'/v1/jobs/([0-9a-f]+)/parts/([^/]+?)(?:/segments/(\d+))?', path)
            if m:
                job = self.job_or_404(m.group(1))
                if not job:
                    return
                part = job.parts.get(m.group(2))
                if m.group(3) is not None:
                    if not part or not any(seg['index'] == int(m.group(3)) for seg in list(part.get('segments', []))):
                        return self.send_json(404, {'error': 'phrase not ready'})
                    data = service.audio(job, m.group(2), int(m.group(3)))
                elif not part or part['state'] != 'done':
                    return self.send_json(404, {'error': 'part not ready'})
                else:
                    data = service.audio(job, m.group(2))
                self.send_response(200)
                self.cors()
                self.send_header('Content-Type', 'audio/wav')
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'private, max-age=31536000, immutable')
                self.end_headers()
                self.wfile.write(data)
                return
            self.send_json(404, {'error': 'not found'})

        def do_POST(self):
            m = re.fullmatch(r'/v1/jobs/([0-9a-f]+)/listen', urlparse(self.path).path)
            if m:
                job = self.job_or_404(m.group(1))
                if not job:
                    return
                try:
                    body = json.loads(self.rfile.read(min(4096, int(self.headers.get('Content-Length') or 0))) or b'{}')
                    job.at = listen_at(body.get('at', 0) if isinstance(body, dict) else 0)
                except (ValueError, json.JSONDecodeError):
                    return self.send_json(400, {'error': 'at: seconds'})
                return self.send_json(200, {'ok': True, 'at': job.at})
            if urlparse(self.path).path != '/v1/jobs':
                return self.send_json(404, {'error': 'not found'})
            n = int(self.headers.get('Content-Length') or 0)
            if n > MAX_BODY:
                return self.send_json(413, {'error': 'score too large'})
            try:
                req = json.loads(self.rfile.read(n) or b'{}')
                job = service.submit(req)
            except (ValueError, json.JSONDecodeError) as e:
                return self.send_json(400, {'error': str(e)})
            if req.get('dryRun'):
                active = service.active(job.key)
                return self.send_json(200, {'key': job.key, 'estimateSec': service.estimate(job),
                                            'cached': job.done_parts == len(job.parts), 'active': active and active.id,
                                            'voices': {pid: v['id'] for pid, v in job.voices.items()}})
            self.send_json(202, {'id': job.id, 'key': job.key, 'estimateSec': service.estimate(job)})

        def do_PUT(self):
            if urlparse(self.path).path != '/v1/glossary':
                return self.send_json(404, {'error': 'not found'})
            n = int(self.headers.get('Content-Length') or 0)
            if n > 4096:
                return self.send_json(413, {'error': 'too large'})
            try:
                b = json.loads(self.rfile.read(n) or b'{}')
                service.glossary.decide(b.get('lang', ''), str(b.get('text', '')), str(b.get('say', '')), bool(b.get('ok')),
                                        str(b.get('group', '')))
            except (ValueError, json.JSONDecodeError) as e:
                return self.send_json(400, {'error': str(e)})
            self.send_json(200, {'ok': True})

        def do_DELETE(self):
            m = re.fullmatch(r'/v1/jobs/([0-9a-f]+)', urlparse(self.path).path)
            job = m and self.job_or_404(m.group(1))
            if job:
                service.cancel(job)
                self.send_json(200, service.status(job))
            elif not m:
                self.send_json(404, {'error': 'not found'})

    return H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--origin', action='append', default=[], help='an app origin allowed besides localhost')
    ap.add_argument('--model', default=os.path.join(LOCAL, 'models', 'onnx'))
    ap.add_argument('--vocoder', default=os.path.join(LOCAL, 'models', 'vocoder'))
    ap.add_argument('--diffsinger', default=os.path.join(LOCAL, 'DiffSinger'))
    ap.add_argument('--cache', default=os.path.join(LOCAL, 'cache'), help='where finished parts are kept')
    ap.add_argument('--parallel', type=int, default=0,
                    help='voices rendered side by side (default 2 on an Apple-silicon Mac, where the vocoder runs on '
                         'the GPU; else 1: on CPU cores alone two were slower). See ./speed_test.sh')
    a = ap.parse_args()
    service = Service(a)
    server = ThreadingHTTPServer((a.host, a.port), handler(service, a.origin))
    print(f'LightScore render service on http://{a.host}:{a.port} (model {service.model}, version {VERSION})', flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
