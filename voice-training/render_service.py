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
  GET    /v1/voices                       [{id, name, lowMidi, highMidi, languages, licence}]
  POST   /v1/jobs                         {timeline | score, parts?, voice?, language?, tempo?, transpose?, swing?,
                                           title?, from?, dryRun?} (from: as /listen's at) -> 202 {id, key, estimateSec}
                                           (dryRun: 200 {key, estimateSec, cached, active: id of the job rendering it, or null})
    timeline: the app's own notes (timeline_score.py): {bpm, parts: [{id, name, notes: [{start, dur,
    midi, lyric?, join?}]}]} -- preferred, it lines up exactly with the app's playback. score:
    MusicXML text, converted here (tempo and swing apply to it only).
  GET    /v1/jobs                         [{id, key, title, state, progress}]: queued and running, in turn
  GET    /v1/jobs/{id}                    {state, progress, parts: {id: {name, state, url?, segments}}, offsetSec, error?}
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

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL = os.path.join(HERE, '.local')
# Bump when the rendered audio for the same request changes (renderer or converter behaviour).
VERSION = '2026.12.25'
OFFSET_SEC = 0.4          # render.py starts every voice with this much silence before beat 0
MAX_BODY = 20 * 1024 * 1024
VOICES = [{
    'id': 'frederick', 'name': 'Frederick', 'lowMidi': 31, 'highMidi': 80, 'languages': ['de', 'en'],
    'licence': 'Voice: Frederick (private). Vocoder: OpenVPI PC-NSF-HiFiGAN, CC BY-NC-SA 4.0.',
}]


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
    def __init__(self, key, req, parts, language, title=''):
        self.id = uuid.uuid4().hex[:12]
        self.key = key
        self.title = title           # the piece's name, only to show which one is rendering
        self.req = req
        self.language = language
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
    def __init__(self, a):
        self.a = a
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
        if req.get('voice', 'frederick') not in [v['id'] for v in VOICES]:
            raise ValueError('voice: unknown')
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
        settings = {'voice': req.get('voice', 'frederick'), 'language': language, 'tempo': tempo,
                    'transpose': transpose, 'swing': swing}
        source = timeline if timeline is not None else score
        key = hashlib.sha256(json.dumps([source, settings, VERSION, self.model], sort_keys=True).encode()).hexdigest()[:20]
        title = req.get('title') or ''
        if not isinstance(title, str):
            raise ValueError('title: text')
        job = Job(key, settings | {'score': score, 'timeline': timeline}, parts, language, title.strip()[:120])
        for pid in job.parts:
            if os.path.exists(self.part_path(key, pid)):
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
               'language': job.language, 'offsetSec': OFFSET_SEC, 'parts': {}}
        for pid, p in job.parts.items():
            out['parts'][pid] = {'name': p['name'], 'state': p['state'], 'segments': [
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
        os.makedirs(os.path.join(self.cache, job.key, 'segments'), exist_ok=True)
        todo = [pid for pid, part in job.parts.items() if part['state'] != 'done']
        with tempfile.TemporaryDirectory() as tmp:
            xml = os.path.join(tmp, 'score.musicxml')
            if r.get('score'):
                with open(xml, 'w', encoding='utf-8') as f:
                    f.write(r['score'])
            voices, tasks, remaining = {}, [], {}
            for order, pid in enumerate(todo):
                voice = voices[pid] = Voice(self.score_text(job, pid, tmp, xml))
                part = job.parts[pid]
                part['segments'] = []
                remaining[pid] = 0
                for k, ph in enumerate(voice.phrases):
                    seg = self.segment_path(job.key, pid, k)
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
                        worker.sing(score, out, r['transpose'])
                    finally:
                        job.current.pop((pid, k), None)
                    raw = sf.read(out, dtype='float32')[0]
                    with lock:
                        sung, at = voice.place(k, raw)
                    path = self.segment_path(job.key, pid, k)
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
        path = self.part_path(job.key, pid)
        sf.write(path + '.part', voice.whole(), RATE, format='WAV', subtype='PCM_16')
        os.replace(path + '.part', path)
        with self.lock:
            job.parts[pid]['state'] = 'done'
            job.done_parts += 1

    def score_text(self, job: Job, pid: str, tmp: str, xml: str) -> str:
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
                '--vocoder', a.vocoder, '--diffsinger', a.diffsinger]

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

    def sing(self, score: str, out: str, key_shift: float):
        with self.lock:
            self.ensure()
            try:
                self.proc.stdin.write(json.dumps({'score': score, 'out': out, 'keyShift': key_shift}) + '\n')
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
                return self.send_json(200, VOICES)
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
                    file = service.segment_path(job.key, m.group(2), int(m.group(3)))
                elif not part or part['state'] != 'done':
                    return self.send_json(404, {'error': 'part not ready'})
                else:
                    file = service.part_path(job.key, m.group(2))
                with open(file, 'rb') as f:
                    data = f.read()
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
                                            'cached': job.done_parts == len(job.parts), 'active': active and active.id})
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
