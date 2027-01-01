"""End-to-end test of the local render service: starts it, renders the bass of Evening Rise, checks
the audio, the cache, cancelling, errors and CORS. Needs ./setup_mac.sh to have run (models in .local).

  .local/venv/bin/python -m unittest test_render_service -v
"""
import json, os, shutil, socket, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request, wave

try:
    import numpy as np
except ImportError:      # only the renderer tests need it
    np = None

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, '..', 'public', 'evening-rise.musicxml'), encoding='utf-8') as _f:
    SCORE = _f.read()


def bass_timeline(bpm=80):
    """Evening Rise's bass as the app would send it: notes with beats, pitch and syllables."""
    import xml.etree.ElementTree as ET
    part = next(p for p in ET.fromstring(SCORE).iter('part') if p.get('id') == 'P6')
    notes, pos, div = [], 0.0, 1
    for m in part.findall('measure'):
        d = m.find('attributes/divisions')
        div = int(d.text) if d is not None else div
        for n in m.findall('note'):
            dur = int(n.findtext('duration')) / div
            pt = n.find('pitch')
            if pt is not None:
                midi = 12 * (int(pt.findtext('octave')) + 1) + [0, 2, 4, 5, 7, 9, 11]['CDEFGAB'.index(pt.findtext('step'))] \
                    + int(float(pt.findtext('alter') or 0))
                ly = n.find('lyric')
                e = {'start': pos, 'dur': dur, 'midi': midi}
                if ly is not None:
                    e['lyric'] = ly.findtext('text').replace('ot', 'of')
                    e['join'] = ly.findtext('syllabic') in ('begin', 'middle')
                notes.append(e)
            pos += dur
    return {'bpm': bpm, 'parts': [{'id': 'P6', 'name': 'B', 'notes': notes}]}


def free_port() -> int:
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


class RenderServiceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.base = f'http://127.0.0.1:{cls.port}'
        cls.cache = tempfile.mkdtemp()             # a fresh cache: every run really renders
        cls.proc = subprocess.Popen([sys.executable, os.path.join(HERE, 'render_service.py'), '--port', str(cls.port),
                                     '--cache', cls.cache],
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        cls.proc.stdout.readline()                 # "LightScore render service on …": ready

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait()
        cls.proc.stdout.close()
        shutil.rmtree(cls.cache, ignore_errors=True)

    def call(self, method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={'Content-Type': 'application/json', **(headers or {})})
        try:
            with urllib.request.urlopen(req) as r:
                raw = r.read()
                return r.status, r.headers, (json.loads(raw) if r.headers.get('Content-Type') == 'application/json' else raw)
        except urllib.error.HTTPError as e:
            return e.code, e.headers, json.loads(e.read())

    def wait(self, jid, timeout=900):
        end = time.time() + timeout
        while time.time() < end:
            _, _, st = self.call('GET', f'/v1/jobs/{jid}')
            if st['state'] in ('done', 'failed', 'cancelled'):
                return st
            time.sleep(2)
        self.fail('job did not finish')

    def test_health_and_voices(self):
        code, _, body = self.call('GET', '/v1/health')
        self.assertEqual(code, 200)
        self.assertTrue(body['ok'])
        code, _, voices = self.call('GET', '/v1/voices')
        self.assertEqual(voices[0]['id'], 'frederick')

    def test_render_cache_and_audio(self):
        req = {'score': SCORE, 'parts': ['P6'], 'tempo': 80}
        code, _, job = self.call('POST', '/v1/jobs', req)
        self.assertEqual(code, 202)
        self.assertGreater(job['estimateSec'], 0)
        st = self.wait(job['id'])
        self.assertEqual(st['state'], 'done', st)
        self.assertEqual(st['language'], 'en')
        self.assertEqual(st['offsetSec'], 0.4)
        code, headers, audio = self.call('GET', st['parts']['P6']['url'])
        self.assertEqual(code, 200)
        self.assertEqual(headers.get('Content-Type'), 'audio/wav')
        path = os.path.join(HERE, '.local', 'test.wav')
        with open(path, 'wb') as f:
            f.write(audio)
        with wave.open(path) as w:
            seconds = w.getnframes() / w.getframerate()
            self.assertEqual(w.getframerate(), 44100)
        os.remove(path)
        self.assertAlmostEqual(seconds, 24.8, delta=0.5)       # 8 bars of 4/4 at 80 bpm + 2 × 0.4 s
        # The same request again: answered from the cache at once.
        code, _, again = self.call('POST', '/v1/jobs', req)
        self.assertEqual(again['key'], job['key'])
        _, _, st2 = self.call('GET', f"/v1/jobs/{again['id']}")
        self.assertEqual(st2['state'], 'done')

    def test_timeline(self):
        tl = bass_timeline(96)
        code, _, dry = self.call('POST', '/v1/jobs', {'timeline': tl, 'dryRun': True})
        self.assertEqual(code, 200)
        self.assertFalse(dry['cached'])
        self.assertGreater(dry['estimateSec'], 0)
        code, _, job = self.call('POST', '/v1/jobs', {'timeline': tl})
        self.assertEqual(code, 202)
        self.assertEqual(job['key'], dry['key'])
        st = self.wait(job['id'])
        self.assertEqual(st['state'], 'done', st)
        self.assertEqual(st['language'], 'en')
        code, _, audio = self.call('GET', st['parts']['P6']['url'])
        path = os.path.join(self.cache, 'tl.wav')
        with open(path, 'wb') as f:
            f.write(audio)
        with wave.open(path) as w:
            seconds = w.getnframes() / w.getframerate()
        # 32 beats at 96 bpm = 20 s, and the silence before and after.
        self.assertAlmostEqual(seconds, 20.0 + 0.8, delta=0.3)
        self.assertTrue(self.call('POST', '/v1/jobs', {'timeline': tl, 'dryRun': True})[2]['cached'])

    def test_cancel(self):
        code, _, job = self.call('POST', '/v1/jobs', {'score': SCORE, 'tempo': 61, 'transpose': -1})
        self.assertEqual(code, 202)
        code, _, st = self.call('DELETE', f"/v1/jobs/{job['id']}")
        self.assertEqual(code, 200)
        self.assertEqual(self.wait(job['id'], 120)['state'], 'cancelled')

    def test_errors(self):
        self.assertEqual(self.call('POST', '/v1/jobs', {'score': 'nope'})[0], 400)
        self.assertEqual(self.call('POST', '/v1/jobs', {'score': SCORE, 'transpose': 20})[0], 400)
        self.assertEqual(self.call('POST', '/v1/jobs', {'score': SCORE, 'parts': ['P99']})[0], 400)
        self.assertEqual(self.call('GET', '/v1/jobs/abc123')[0], 404)
        self.assertEqual(self.call('POST', '/v1/jobs', {'timeline': {'bpm': 90, 'parts': [{'id': 'P1', 'notes': [{'start': -1, 'dur': 1, 'midi': 60}]}]}})[0], 400)
        self.assertEqual(self.call('POST', '/v1/jobs', {'timeline': {'bpm': 5, 'parts': []}})[0], 400)

    def test_cors(self):
        req = urllib.request.Request(self.base + '/v1/jobs', method='OPTIONS', headers={'Origin': 'http://localhost:5173'})
        with urllib.request.urlopen(req) as r:
            self.assertEqual(r.headers.get('Access-Control-Allow-Origin'), 'http://localhost:5173')
        req = urllib.request.Request(self.base + '/v1/health', headers={'Origin': 'https://evil.example'})
        with urllib.request.urlopen(req) as r:
            self.assertIsNone(r.headers.get('Access-Control-Allow-Origin'))



class TimelineWords(unittest.TestCase):
    def test_syllables_join_into_words(self):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from render_service import timeline_words
        tl = {'parts': [{'notes': [{'lyric': 'Har', 'join': True}, {'lyric': 'der'}, {}, {'lyric': 'Fas', 'join': True},
                                   {'lyric': 'ter'}, {'lyric': 'one'}]}]}
        self.assertEqual(timeline_words(tl), ['harder', 'faster', 'one'])


class ScoreLines(unittest.TestCase):
    def test_odd_lyrics_keep_the_line_format(self):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import musicxml_score
        from timeline_score import timeline_lines
        known = musicxml_score.known_words
        musicxml_score.known_words = lambda: set()
        try:
            for lyric in ('rest', 'breath', 'dyn', '—', '…'):
                part = {'notes': [{'start': 0, 'dur': 1, 'midi': 70, 'lyric': lyric}, {'start': 1, 'dur': 1, 'midi': 70, 'lyric': 'oh'}]}
                first = timeline_lines(part, 120, 'en')[1].split()
                self.assertEqual(len(first), 3, lyric)
                self.assertNotIn(first[0], ('rest', 'breath', 'dyn'), lyric)
        finally:
            musicxml_score.known_words = known


class LyricsWithoutLetters(unittest.TestCase):
    """A verse's "2.", "…" or a lone dash under a note stopped the whole piece (IndexError, 2026-12-25)."""
    def lines(self, *lyrics):
        from timeline_score import timeline_lines
        notes = [{'start': i, 'dur': 1, 'midi': 60 + i, 'lyric': t} for i, t in enumerate(lyrics)]
        return [l.split() for l in timeline_lines({'id': 'P', 'name': 'T', 'notes': notes}, 60, 'de')[1:]]

    def test_they_are_no_syllables(self):
        for odd in ('2.', '…', '–', '-', '♪', '_', '’', '十'):
            rows = self.lines('la', odd, 'du')
            self.assertEqual([r[0] for r in rows], ['la', 'du'], odd)
            self.assertTrue(all(len(r) == 3 for r in rows), odd)
            self.assertEqual(self.lines(odd, 'du')[0][0], 'du', odd)      # at the start: the first real one
            self.assertEqual(self.lines(odd)[0][0], 'a', odd)

    def test_no_syllable_is_lost_in_espeaks_reading(self):
        """espeak writes the ur of durch as "??": "durchzudreh'n" was sung "dchzudrehn" (owner, 2026-12-27)."""
        import g2p, os
        g = g2p.G2P(g2p.fetch_german_dict(os.path.expanduser('~/.cache/lightscore-voice')))
        self.assertEqual(''.join(g.word("durchzudreh'n", 'de')[0]), 'dʊʁçtsuːdʁeːn')
        self.assertIn('ʁ', g.word('durch', 'de')[0][1:])
        self.assertEqual(g2p.from_espeak(['a', 'aʊ', 'ɑb'], g2p.ESPEAK_DE, {'a', 'b'}), ['a', 'aw', 'a', 'b'])

    def test_every_phone_of_the_readings_has_a_sung_one(self):
        import render
        sung = {f'de/{p}' for p in 'a aː b d eː f h iː j k l m n oː p s t uː v øː ŋ ɡ ʁ ʃ tʃ'.split()} | {'en/zh', 'en/jh', 'en/w'}
        for p in render.NEAREST:
            self.assertIn(render.name_of('de', p.split('/')[1], sung), sung, p)
        self.assertEqual(render.name_of('de', 'i', {'de/i': 1, 'de/iː': 2}), 'de/i')     # a voice that has it keeps it

    def test_accents_are_read_as_their_letter(self):
        from g2p import words_of
        self.assertEqual(words_of('José cælis scho\u0308n fu\u0308r Ärger süß'), ['jose', 'celis', 'schön', 'für', 'ärger', 'süß'])


class GlossaryTests(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import render_service
        self.rs = render_service
        self.dir = tempfile.mkdtemp()
        base = os.path.join(self.dir, 'g.json')
        with open(base, 'w') as f:
            json.dump({'en': [{'text': 'u', 'say': 'oo', 'group': 'Vowels'}, {'text': 'doo-wop', 'say': 'doo-wop', 'group': 'X'},
                              {'text': 'i', 'say': 'ee', 'group': 'Vowels', 'ok': True}]}, f)
        self.g = render_service.Glossary(base, os.path.join(self.dir, 'local', 'mine.json'))

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_only_ticked_entries_apply(self):
        self.assertEqual(self.g.mapping('en'), {'i': 'ee'})                      # ticked in the list itself
        self.g.decide('en', 'u', 'oo', True)
        self.g.decide('en', 'Da!', 'dah', False)
        self.g.decide('en', 'i', 'ee', False)                                    # the lab wins over the list
        self.assertEqual(self.g.mapping('en'), {'u': 'oo'})
        texts = {e['text']: e for e in self.g.entries('en')}
        self.assertTrue(texts['u']['ok'])
        self.assertEqual(texts['da']['group'], 'Eigene')
        self.assertRaises(ValueError, self.g.decide, 'la', 'u', 'oo', True)

    def test_words_are_respelt_syllable_by_syllable(self):
        tl = {'bpm': 100, 'parts': [{'id': 'P', 'notes': [
            {'start': 0, 'dur': 1, 'midi': 50, 'lyric': 'U,'},
            {'start': 1, 'dur': 1, 'midi': 50, 'lyric': 'doo', 'join': True},
            {'start': 2, 'dur': 1, 'midi': 50, 'lyric': 'wop'},
            {'start': 3, 'dur': 1, 'midi': 50},
            {'start': 4, 'dur': 1, 'midi': 50, 'lyric': 'Ca', 'join': True},
            {'start': 5, 'dur': 1, 'midi': 50, 'lyric': 'u'}]}]}
        out = self.rs.apply_glossary(tl, {'u': 'oo', 'doo-wop': 'du-wap', 'ca': 'kah'})
        lyr = [(n.get('lyric'), n.get('join')) for n in out['parts'][0]['notes']]
        self.assertEqual(lyr, [('oo', False), ('du', True), ('wap', False), (None, None), ('Ca', True), ('u', None)])
        self.assertEqual(tl['parts'][0]['notes'][0]['lyric'], 'U,')          # the input is left as it was
        out = self.rs.apply_glossary(tl, {'doo-wop': 'dwop'})
        self.assertEqual([n.get('lyric') for n in out['parts'][0]['notes'][1:3]], ['dwop', None])

    def test_real_words_only_among_scat(self):
        def lyrics(*ls, joins=()):
            tl = {'bpm': 100, 'parts': [{'id': 'P', 'notes': [{'start': i, 'dur': 1, 'midi': 50, 'lyric': l, 'join': i in joins}
                                                              for i, l in enumerate(ls)]}]}
            out = self.rs.apply_glossary(tl, {'i': 'ee', 'do': 'doh', 'du': 'duu', 'da': 'dah'},
                                         lambda w: w in {'i', 'do', 'feel', 'it', 'du', 'bist', 'da', 'damals'}, {'i', 'do', 'da', 'du', 'doo'})
            return [n.get('lyric') for n in out['parts'][0]['notes']]
        self.assertEqual(lyrics('I', 'feel', 'it'), ['I', 'feel', 'it'])
        self.assertEqual(lyrics('do', 'do', 'do'), ['doh', 'doh', 'doh'])
        self.assertEqual(lyrics('Du', 'bist', 'du', 'du', 'du'), ['Du', 'bist', 'du', 'duu', 'duu'])
        self.assertEqual(lyrics('doo', 'do', 'dm'), ['doo', 'doh', 'dm'])           # dm: no dictionary word, so scat
        self.assertEqual(lyrics('Da', 'mals', joins={0}), ['Da', 'mals'])          # a syllable inside a word: never

    def test_lab_and_glossary_over_http(self):
        from http.server import ThreadingHTTPServer
        import threading as th
        g2p = type('G', (), {'known': staticmethod(lambda w, lang: w == 'u')})()
        fake = type('S', (), {'glossary': self.g, 'jobs': {}, 'g2p': g2p})()
        server = ThreadingHTTPServer(('127.0.0.1', 0), self.rs.handler(fake, []))
        th.Thread(target=server.serve_forever, daemon=True).start()
        url = f'http://127.0.0.1:{server.server_address[1]}'
        try:
            page = urllib.request.urlopen(url + '/lab').read().decode()
            self.assertIn('Silben-Labor', page)
            req = urllib.request.Request(url + '/v1/glossary', method='PUT', data=json.dumps({'lang': 'en', 'text': 'u', 'say': 'ooh', 'ok': True}).encode(),
                                         headers={'Content-Type': 'application/json'})
            self.assertEqual(urllib.request.urlopen(req).status, 200)
            g = json.loads(urllib.request.urlopen(url + '/v1/glossary').read())
            self.assertEqual([(e['say'], e['word']) for e in g['en'] if e['text'] == 'u'], [('ooh', True)])
            bad = urllib.request.Request(url + '/v1/glossary', method='PUT', data=b'{"lang": "xx"}')
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(bad)
            self.assertEqual(e.exception.code, 400)
        finally:
            server.shutdown()

    def test_the_list_is_well_formed(self):
        with open(self.rs.GLOSSARY, encoding='utf-8') as f:
            g = json.load(f)
        for lang in ('de', 'en'):
            texts = [e['text'] for e in g[lang]]
            self.assertGreater(len(texts), 150)
            self.assertEqual(len(texts), len(set(texts)), lang)
            for e in g[lang]:
                self.assertEqual(e['text'], self.rs.norm_syllable(e['text']), e)
                self.assertTrue(0 < len(e['say']) <= 60 and e['say'] == e['say'].strip().lower(), e)
                self.assertIn(e.get('ok', False), (True, False), e)
            self.assertGreater(sum(1 for e in g[lang] if e.get('ok')), 150, lang)   # the owner's ticks (2026-12-14)


class Jobs(unittest.TestCase):
    """Asked again while it renders (the app reloaded): the same job, listed and cancellable. No models:
    the worker is not started, so jobs stay in the queue."""
    def setUp(self):
        sys.path.insert(0, HERE)
        import render_service as rs
        import threading as th
        from http.server import ThreadingHTTPServer
        self.cache = tempfile.mkdtemp()
        svc = rs.Service.__new__(rs.Service)
        svc.a, svc.cache, svc.model, svc.jobs, svc.queue = None, self.cache, 'test', {}, []
        svc.lock, svc.wake, svc.speed, svc.parallel = th.Lock(), th.Event(), 2.0, 1
        svc.glossary = rs.Glossary(os.path.join(self.cache, 'g.json'), os.path.join(self.cache, 'mine.json'))
        svc.g2p = type('G', (), {'known': staticmethod(lambda w, lang: False), 'language': staticmethod(lambda w, d: 'en')})()
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), rs.handler(svc, []))
        th.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f'http://127.0.0.1:{self.server.server_address[1]}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.cache, ignore_errors=True)

    call = RenderServiceTest.call

    def test_asked_again_while_rendering(self):
        tl = bass_timeline()
        code, _, first = self.call('POST', '/v1/jobs', {'timeline': tl, 'title': 'Evening Rise'})
        self.assertEqual(code, 202)
        _, _, dry = self.call('POST', '/v1/jobs', {'timeline': tl, 'dryRun': True})
        self.assertEqual((dry['active'], dry['cached']), (first['id'], False))
        _, _, again = self.call('POST', '/v1/jobs', {'timeline': tl, 'title': 'Evening Rise'})
        self.assertEqual(again['id'], first['id'])                                # not a second job
        _, _, other = self.call('POST', '/v1/jobs', {'timeline': tl, 'transpose': 2})
        self.assertNotEqual(other['id'], first['id'])                             # another key: its own
        _, _, todo = self.call('GET', '/v1/jobs')
        self.assertEqual([(j['id'], j['title'], j['state']) for j in todo],
                         [(first['id'], 'Evening Rise', 'queued'), (other['id'], '', 'queued')])
        self.assertEqual(self.call('DELETE', f"/v1/jobs/{first['id']}")[2]['state'], 'cancelled')
        self.assertEqual([j['id'] for j in self.call('GET', '/v1/jobs')[2]], [other['id']])
        self.assertIsNone(self.call('POST', '/v1/jobs', {'timeline': tl, 'dryRun': True})[2]['active'])
        _, _, fresh = self.call('POST', '/v1/jobs', {'timeline': tl})
        self.assertNotIn(fresh['id'], (first['id'], other['id']))                 # cancelled: asked anew
        self.assertEqual(self.call('POST', '/v1/jobs', {'timeline': tl, 'title': 3})[0], 400)


FAKE_RENDER = """import json, sys, time
import numpy as np, soundfile as sf
log = open(sys.argv[0] + '.log', 'a', buffering=1)
print(json.dumps({'ready': True}), flush=True)
for line in sys.stdin:
    req = json.loads(line)
    name = req['score'].rsplit('/', 1)[-1][:-4]
    log.write(f'{name} {time.time()} {req["speaker"]} {json.dumps(req.get("style"))}\\n')
    if name.startswith('bad'):
        time.sleep(0.2)
        print(json.dumps({'error': 'boom: ' + name}), flush=True)
        continue
    time.sleep(1.5 if name.startswith('slow') else 0.3)
    sf.write(req['out'], np.full(44100, 0.1, np.float32), 44100, subtype='FLOAT')
    print(json.dumps({'ok': True, 'seconds': 1.0}), flush=True)
"""


class Phrases(unittest.TestCase):
    """Voices cut at their rests and sung phrase by phrase, in the order of the music, by workers that
    stay loaded: the phrases are offered as they come, a failing phrase fails the piece, cancelling
    stops after the phrases being sung, and asked again the phrases already sung are kept. render.py
    is a stand-in that sleeps: no models."""
    def setUp(self):
        sys.path.insert(0, HERE)
        import render_service as rs
        import threading as th
        self.rs, self.here = rs, rs.HERE
        self.cache, self.fake = tempfile.mkdtemp(), tempfile.mkdtemp()
        with open(os.path.join(self.fake, 'render.py'), 'w') as f:
            f.write(FAKE_RENDER)
        rs.HERE = self.fake
        svc = rs.Service.__new__(rs.Service)
        svc.a = type('A', (), {'model': 'm', 'vocoder': 'v', 'diffsinger': 'd'})()
        svc.cache, svc.model, svc.jobs, svc.queue = self.cache, 'test', {}, []
        svc.lock, svc.wake, svc.speed, svc.parallel = th.Lock(), th.Event(), 2.0, 2
        svc.workers = [rs.Worker(svc, n) for n in range(2)]
        svc.glossary = rs.Glossary(os.path.join(self.cache, 'g.json'), os.path.join(self.cache, 'mine.json'))
        svc.g2p = type('G', (), {'known': staticmethod(lambda w, lang: False), 'language': staticmethod(lambda w, d: 'en')})()
        th.Thread(target=svc.worker, daemon=True).start()
        self.svc = svc

    def tearDown(self):
        for w in self.svc.workers:
            w.stop()
        self.rs.HERE = self.here
        shutil.rmtree(self.cache, ignore_errors=True)
        shutil.rmtree(self.fake, ignore_errors=True)

    @staticmethod
    def piece(*ids, phrases=2):
        """Parts with `phrases` phrases each: two notes, then two beats' rest (at 60 bpm)."""
        notes = [{'start': 4.0 * k + j, 'dur': 1.0, 'midi': 48, 'lyric': 'la'} for k in range(phrases) for j in range(2)]
        return {'bpm': 60, 'parts': [{'id': i, 'name': i, 'notes': notes} for i in ids]}

    def until(self, job, states, limit=20):
        end = time.time() + limit
        while job.state not in states and time.time() < end:
            time.sleep(0.05)
        return job.state

    def log(self):
        path = os.path.join(self.fake, 'render.py.log')
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return [(line.split()[0], float(line.split()[1])) for line in f]

    def test_phrases_in_the_order_of_the_music(self):
        job = self.svc.submit({'timeline': self.piece('a', 'b', phrases=2)})
        self.assertEqual(self.until(job, ('done', 'failed')), 'done', job.error)
        order = [name for name, _ in self.log()]
        self.assertEqual(sorted(order[:2]), ['a-0', 'b-0'])          # the start of every voice first
        self.assertEqual(sorted(order[2:]), ['a-1', 'b-1'])
        st = dict(self.log())
        self.assertLess(abs(st['a-0'] - st['b-0']), 0.25)            # two workers side by side
        status = self.svc.status(job)
        segs = status['parts']['a']['segments']
        self.assertEqual([round(s['start'], 3) for s in sorted(segs, key=lambda s: s['start'])], [0.0, 4.0])
        self.assertTrue(segs[0]['url'].startswith(f"/v1/jobs/{job.id}/parts/a/segments/"))
        import soundfile as sf
        whole, rate = sf.read(self.svc.part_path(job.part_keys['a'], 'a'))
        self.assertAlmostEqual(len(whole) / rate, 6 + 0.8, places=2)  # the whole voice, with its silences
        self.assertAlmostEqual(float(whole[int(4.5 * rate)]), 0.2, places=2)   # phrase 2 at 4 s, level x2
        self.assertEqual(job.done_parts, 2)
        self.assertEqual(job.progress(), 1.0)

    def test_a_failing_phrase_fails_the_piece(self):
        job = self.svc.submit({'timeline': self.piece('slow', 'bad', phrases=3)})
        self.assertEqual(self.until(job, ('done', 'failed')), 'failed')
        self.assertIn('boom: bad-0', job.error)
        self.assertLessEqual(len(self.log()), 3)                     # no phrase begun after the failure

    def test_cancel_then_ask_again_keeps_what_was_sung(self):
        tl = self.piece('slow1', 'slow2', phrases=3)
        job = self.svc.submit({'timeline': tl})
        end = time.time() + 10
        while len(self.log()) < 2 and time.time() < end:
            time.sleep(0.05)
        self.svc.cancel(job)
        self.assertEqual(job.state, 'cancelled')
        time.sleep(2)                                                  # the phrases being sung finish
        self.assertEqual(len(self.log()), 2)                          # and no others begin
        again = self.svc.submit({'timeline': tl})
        self.assertEqual(self.until(again, ('done', 'failed')), 'done', again.error)
        names = [n for n, _ in self.log()]
        self.assertEqual(len(names), 6)                               # 2 before, 4 now: none twice
        self.assertEqual(len(set(names)), 6)

    def test_a_voice_for_each_part(self):
        self.svc.voices = self.rs.VOICES
        tl = self.piece('low', 'mid', 'high', phrases=1)
        for part, midi in zip(tl['parts'], (43, 57, 70)):
            part['notes'] = [{**n, 'midi': midi} for n in part['notes']]
        job = self.svc.submit({'timeline': tl})
        self.assertEqual(self.until(job, ('done', 'failed')), 'done', job.error)
        # By range: the bass line, the tenor line, and a high line.
        self.assertEqual({p: s['voice'] for p, s in self.svc.status(job)['parts'].items()},
                         {'low': 'frederick', 'mid': 'matteo', 'high': 'alt1'})
        with open(os.path.join(self.fake, 'render.py.log')) as f:
            self.assertEqual({line.split()[0]: line.split()[2] for line in f}, {'low-0': 'bass', 'mid-0': 'matteo', 'high-0': 'alt1'})
        # Another voice for one part: only that part is sung again.
        other = self.svc.submit({'timeline': tl, 'voices': {'low': 'matteo'}})
        self.assertNotEqual(other.key, job.key)
        self.assertEqual(self.until(other, ('done', 'failed')), 'done', other.error)
        self.assertEqual([n for n, _ in self.log()][3:], ['low-0'])
        # One voice for all; an unknown one is refused.
        self.assertEqual({v['id'] for v in self.svc.submit({'timeline': tl, 'voice': 'matteo', 'dryRun': True}).voices.values()}, {'matteo'})
        for bad in ({'voice': 'jonas'}, {'voices': {'low': 'jonas'}}, {'voices': ['matteo']}, {'voice': ['matteo']}):
            with self.assertRaises(ValueError):
                self.svc.submit({'timeline': tl, **bad})

    def test_a_style_for_the_piece_and_for_a_part(self):
        tl = self.piece('a', 'b', phrases=1)
        job = self.svc.submit({'timeline': tl, 'style': {'tone': -0.5}, 'styles': {'b': {'tone': 0, 'expression': -1}}})
        self.assertEqual(job.styles, {'a': {'tone': -0.5}, 'b': {'expression': -1.0}})
        self.assertEqual(self.until(job, ('done', 'failed')), 'done', job.error)
        plain = self.svc.submit({'timeline': tl, 'dryRun': True})
        self.assertEqual(plain.done_parts, 0)                         # another style: another recording
        same = self.svc.submit({'timeline': tl, 'styles': {'a': {'tone': -0.5, 'consonants': 0}}, 'dryRun': True})
        self.assertEqual(same.part_keys['a'], job.part_keys['a'])     # neutral values do not count
        # The one-voice model never learnt breath; values beyond 1 and unknown names are refused.
        for bad in ({'style': {'breath': 0.5}}, {'style': {'tone': 2}}, {'styles': {'a': {'hall': 1}}}, {'style': 'soft'}, {'styles': [1]}):
            with self.assertRaises(ValueError):
                self.svc.submit({'timeline': tl, **bad})
        self.svc.styles = list(self.rs.Service.styles) + ['breath']
        self.assertEqual(self.svc.submit({'timeline': tl, 'style': {'breath': 0.5}, 'dryRun': True}).styles['a'], {'breath': 0.5})

    def test_a_voice_with_its_own_style(self):
        self.svc.voices = self.rs.VOICES
        own = next(v for v in self.rs.VOICES if v['id'] == 'alt1')
        self.assertEqual(self.rs.with_own_style(own, {}), {'expression': -0.3})
        self.assertEqual(self.rs.with_own_style(own, {'expression': -1, 'tone': 0.5}), {'expression': -1.0, 'tone': 0.5})
        self.assertEqual(self.rs.with_own_style(self.rs.VOICES[0], {'tone': 0.5}), {'tone': 0.5})
        tl = self.piece('x', phrases=1)
        self.assertEqual(self.until(self.svc.submit({'timeline': tl, 'voice': 'alt1'}), ('done', 'failed')), 'done')
        with open(os.path.join(self.fake, 'render.py.log')) as f:
            self.assertEqual(json.loads(f.read().split(' ', 3)[3]), {'expression': -0.3})
        # Changed: only this voice is sung anew.
        keys = lambda who: self.svc.submit({'timeline': tl, 'voice': who, 'dryRun': True}).part_keys['x']
        before = {w: keys(w) for w in ('frederick', 'alt1')}
        self.svc.voices = [v | {'style': {'expression': -0.6}} if v['id'] == 'alt1' else v for v in self.rs.VOICES]
        self.assertEqual(keys('frederick'), before['frederick'])
        self.assertNotEqual(keys('alt1'), before['alt1'])

    def test_the_balance(self):
        import io
        import soundfile as sf
        tl = self.piece('a', phrases=2)
        plain = self.svc.submit({'timeline': tl})
        self.assertEqual(self.until(plain, ('done', 'failed')), 'done', plain.error)
        self.assertFalse(self.svc.status(plain)['balanced'])
        asked = json.loads(json.dumps(tl))
        for n in asked['parts'][0]['notes']:
            n['sing'] = {'lead': 1, 'weight': 0.5}
        job = self.svc.submit({'timeline': asked})
        self.assertEqual((job.state, job.part_keys), ('done', plain.part_keys))       # nothing is sung anew ...
        self.assertNotEqual(job.key, plain.key)                                       # ... but another job
        self.assertTrue(self.svc.status(job)['balanced'])
        # The stand-in sings 0.1 (0.2 at the file's scale, -14 dB): brought most of the way to -20.5, and leant on.
        with open(self.svc.part_path(plain.part_keys['a'], 'a'), 'rb') as f:
            self.assertEqual(self.svc.audio(plain, 'a'), f.read())
        whole, rate = sf.read(io.BytesIO(self.svc.audio(job, 'a')))
        self.assertAlmostEqual(20 * np.log10(whole[int(0.9 * rate)] / 0.2), 0.8 * (-20.5 + 13.98) + 2.3 * 0.5, delta=0.7)
        # A phrase as it comes sounds as in the whole.
        phrase = plain.parts['a']['segments'][-1]
        job.parts['a']['segments'] = plain.parts['a']['segments']
        one, at = sf.read(io.BytesIO(self.svc.audio(job, 'a', phrase['index'])))[0], int(phrase['start'] * rate)
        self.assertAlmostEqual(one[rate // 2], whole[at + rate // 2], delta=0.015)
        for bad in ({'weight': 'x'}, {'weight': 2}, {'weight': float('nan')}, {'ends': 1}, 'loud'):
            with self.assertRaises(ValueError):
                self.svc.submit({'timeline': {'bpm': 60, 'parts': [{'id': 'a', 'notes': [{'start': 0, 'dur': 1, 'midi': 60, 'sing': bad}]}]}})

    def test_a_further_singer_has_the_voice_of_the_first(self):
        self.svc.voices = self.rs.VOICES
        low = [{'start': k, 'dur': 1, 'midi': 45, 'lyric': 'la'} for k in range(4)]
        high = [{**n, 'midi': 70} for n in low[:2]]                                   # by its range alone: another voice
        ask = lambda second={}, **more: self.svc.submit({'timeline': {'bpm': 60, 'parts': [
            {'id': 'X~2', 'name': '?', 'notes': high, **second}, {'id': 'X', 'name': '?', 'notes': low}]}, 'dryRun': True, **more})
        who = lambda job: (job.voices['X']['id'], job.voices['X~2']['id'])
        self.assertNotEqual(*who(ask()))
        self.assertEqual(*who(ask({'of': 'X'})))
        self.assertEqual(who(ask({'of': 'X'}, voices={'X': 'matteo'})), ('matteo', 'matteo'))

    def test_a_voice_with_its_own_sound(self):
        import numpy as np
        from sound import treat
        sound = next(v for v in self.rs.VOICES if v['id'] == 'matteo')['sound']
        t = np.arange(44100) / 44100
        tone = lambda hz, a: (a * np.sin(2 * np.pi * hz * t)).astype(np.float32)
        db = lambda y: 10 * np.log10(np.mean(y[11025:33075] ** 2))
        lift = lambda hz, a: db(treat(tone(hz, a), sound)) - db(tone(hz, a))
        self.assertAlmostEqual(lift(2900, 0.01) - lift(700, 0.01), 4, delta=0.7)     # presence
        self.assertGreater(lift(700, 0.01) - lift(700, 0.5), 5)                      # loud notes less than quiet ones
        self.assertEqual(float(np.abs(treat(np.zeros(5000, np.float32), sound)).max()), 0)
        self.assertEqual(len(treat(np.zeros(0, np.float32), sound)), 0)
        # Only his parts are sung anew when it changes; the service does not tell the app about it.
        self.svc.voices = self.rs.VOICES
        tl = self.piece('x', phrases=1)
        keys = lambda who: self.svc.submit({'timeline': tl, 'voice': who, 'dryRun': True}).part_keys['x']
        before = {w: keys(w) for w in ('frederick', 'matteo')}
        self.svc.voices = [{k: v for k, v in voice.items() if k != 'sound'} for voice in self.rs.VOICES]
        self.assertEqual(keys('frederick'), before['frederick'])
        self.assertNotEqual(keys('matteo'), before['matteo'])

    def test_the_casting_by_part_name(self):
        all3 = self.rs.VOICES
        who = lambda name, voices=all3: (self.rs.cast(name, voices) or {}).get('id')
        basses = ('B', 'B1', 'Bass 2', 'Bass II', 'Bar.', 'Bariton', 'Baritone', ' Bassus')
        sopranos = ('S', 'S 1', 'Sopran', 'Soprano IV')
        tenors = ('T', 'T2', 'T 1', 'Tenor', 'Tenor II', 'Ten. 2', 'TENOR 1')
        altos = ('A', 'A 1', 'A2', 'Alt', 'Alt 2', 'Alto', 'Alto IV')
        for names, now, before in ((basses, 'frederick', 'frederick'), (sopranos, 'alt1', 'frederick'), (tenors, 'matteo', 'matteo'), (altos, 'alt1', 'matteo')):
            for name in names:
                self.assertEqual(who(name), now, name)
                self.assertEqual(who(name, all3[:2]), before, name)    # the model before: no woman's voice
        for name in ('', 'Altsaxophon', 'Mel.', 'Voice 3', 'Stimme 1', 'Solo', 'Trumpet', 'Beatbox', '1'):
            self.assertIsNone(who(name), name)
        self.assertIsNone(self.rs.cast('Tenor', all3[:1]))             # the older model: no Matteo
        # The name decides before the notes: a low tenor part is still Matteo's; a voice chosen wins.
        self.svc.voices = all3
        tl = self.piece('x', phrases=1)
        tl['parts'][0].update(name='Tenor 2')
        self.assertEqual(self.svc.submit({'timeline': tl, 'dryRun': True}).voices['x']['id'], 'matteo')
        self.assertEqual(self.svc.submit({'timeline': tl, 'voices': {'x': 'frederick'}, 'dryRun': True}).voices['x']['id'], 'frederick')

    def test_voices_of_a_model(self):
        aco = os.path.join(self.cache, 'm', 'acoustic')
        os.makedirs(aco)
        self.assertEqual([(v['id'], v['speaker']) for v in self.rs.voices_in(os.path.join(self.cache, 'm'))], [('frederick', None)])
        for name in ('bass', 'matteo', 'alt1'):
            open(os.path.join(aco, f'voices_acoustic.{name}.emb'), 'w').close()
        self.assertEqual([(v['id'], v['speaker']) for v in self.rs.voices_in(os.path.join(self.cache, 'm'))],
                         [('frederick', 'bass'), ('matteo', 'matteo'), ('alt1', 'alt1')])

    def test_from_where_the_listener_is(self):
        # Phrase k of each voice is at 4k s; the listener jumped to 9 s (inside phrase 2).
        job = self.svc.submit({'timeline': self.piece('a', 'b', phrases=4), 'from': 9})
        self.assertEqual(self.until(job, ('done', 'failed')), 'done', job.error)
        order = [name for name, _ in self.log()]
        self.assertEqual(sorted(order[:2]), ['a-2', 'b-2'])
        self.assertEqual(sorted(order[2:4]), ['a-3', 'b-3'])
        self.assertEqual(sorted(order[4:6]), ['a-0', 'b-0'])          # then the start, in order

    def test_listen_over_http(self):
        import threading as th
        from http.server import ThreadingHTTPServer
        server = ThreadingHTTPServer(('127.0.0.1', 0), self.rs.handler(self.svc, []))
        th.Thread(target=server.serve_forever, daemon=True).start()
        base = f'http://127.0.0.1:{server.server_address[1]}'

        def post(path, body):
            req = urllib.request.Request(base + path, json.dumps(body).encode(), {'Content-Type': 'application/json'})
            try:
                with urllib.request.urlopen(req) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read())
        try:
            code, body = post('/v1/jobs', {'timeline': self.piece('slow1', phrases=3), 'from': 4.5})
            self.assertEqual(code, 202)
            job = self.svc.jobs[body['id']]
            self.assertEqual(job.at, 4.5)
            self.assertEqual(post(f'/v1/jobs/{job.id}/listen', {'at': 8.25}), (200, {'ok': True, 'at': 8.25}))
            self.assertEqual(job.at, 8.25)
            self.assertEqual(post('/v1/jobs/000000000000/listen', {'at': 1})[0], 404)
            self.svc.cancel(job)
        finally:
            server.shutdown()

    def test_next_task(self):
        tasks = [(0, 0, 'a', 0, 1, 2), (0, 1, 'b', 0, 1, 2), (4, 0, 'a', 1, 1, 6), (8, 0, 'a', 2, 1, 10)]
        self.assertEqual(self.rs.next_task(tasks, 0), 0)
        self.assertEqual(self.rs.next_task(tasks, 5), 2)              # the phrase being heard
        self.assertEqual(self.rs.next_task(tasks, 6.5), 3)
        self.assertEqual(self.rs.next_task(tasks, 99), 0)             # past the end: from the start
        self.assertEqual([self.rs.listen_at(v) for v in (3, '2.5', -1, 'x', None, float('nan'))], [3, 2.5, 0, 0, 0, 0])


class Balance(unittest.TestCase):
    """balance.py: what is made of the notes' `sing` and of what is heard."""
    def line(self, **sing):
        import balance
        return balance.shape([{'start': 2.0 * k, 'dur': 2.0, 'midi': 60, 'sing': sing} for k in range(4)], 60)

    def test_phrases_grow_and_let_go(self):
        self.assertGreater(self.line(weight=1)[150], self.line()[150] + 2)
        self.assertLess(self.line(ends=True)[195], self.line()[195] - 1)
        for c in (self.line(weight=1), self.line(weight=-1, ends=True)):
            self.assertLess(np.abs(c).max(), 5)

    def test_voices_are_brought_near_one_level(self):
        import balance
        t = np.arange(4 * 44100) / 44100
        out = []
        for a in (0.05, 0.4):
            x = (a * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
            x[2 * 44100:] = 0                         # a rest does not make it louder
            out.append(20 * np.log10(a) + balance.gain(x, 44100, 0.0, np.zeros(400))[50])
        self.assertLess(out[1] - out[0], 18 * 0.35)

    def test_any_length(self):
        import balance
        for n in (0, 1, 9000, 25 * 44100):            # the last in several pieces
            y = balance.balanced(np.full(n, 0.1, np.float32), 44100, -0.4, np.zeros(400))
            self.assertEqual(len(y), n)
            self.assertTrue(np.isfinite(y).all())
        self.assertLess(np.abs(np.diff(y)).max(), 1e-3)


class PhraseCuts(unittest.TestCase):
    """A voice that doesn't rest is still sung in short phrases: cut at its breaths, else after a word
    on a held note, at most every MOST seconds; the first phrase short, so the piece is heard soon."""
    def phrases(self, body):
        import phrases
        return phrases.split('en 60\n' + body)[1]

    def test_cut_after_held_words(self):
        import phrases
        # 30 words of one beat (1 s at 60 bpm), every fifth held for two: no rests, no breaths.
        body = ''.join(f'la{k} C3 {2 if k % 5 == 4 else 1}\n' for k in range(30))
        ps = self.phrases(body)
        self.assertGreater(len(ps), 3)
        self.assertLessEqual(ps[0]['end'] - ps[0]['start'], phrases.FIRST_LONG + 2)
        for a, b in zip(ps, ps[1:]):
            self.assertAlmostEqual(a['end'], b['start'])                 # nothing lost, nothing doubled
            self.assertTrue(a['lines'][-1].endswith(' 2'), a['lines'])  # cut after a held word
        for p in ps:
            self.assertLessEqual(p['end'] - p['start'], phrases.MOST + 2)
        self.assertEqual(sum(len(p['lines']) for p in ps), 30)

    def test_cut_after_any_word_at_most(self):
        import phrases
        ps = self.phrases(''.join(f'la{k} C3 0.25\n' for k in range(120)))   # 30 s of short notes
        self.assertGreater(len(ps), 2)
        for p in ps:
            self.assertLessEqual(p['end'] - p['start'], phrases.MOST + 0.3)

    def test_cut_at_breaths(self):
        ps = self.phrases('a C3 2\nb C3 1\nbreath 0.5\nc C3 2\nd C3 1\nbreath 0.5\ne C3 1\n')
        self.assertEqual([p['lines'][0].split()[0] for p in ps], ['a', 'breath', 'breath'])

    def test_short_voices_whole(self):
        self.assertEqual(len(self.phrases('a C3 1\nb C3 2\nc C3 1\n')), 1)


class CoremlPatch(unittest.TestCase):
    """coreml_patch.py drops a Concat's empty Slice (CoreML refuses empty tensors) and nothing else."""
    def test_empty_slice_dropped_same_result(self):
        try:
            import onnx
            from onnx import TensorProto, helper as h
        except ImportError:
            self.skipTest('onnx not installed')
        import numpy as np
        sys.path.insert(0, HERE)
        import coreml_patch as cp
        const = lambda n, v: h.make_node('Constant', [], [n], value=h.make_tensor(n, TensorProto.INT64, [1], [v]))  # noqa: E731
        nodes = [const('s', 3), const('e', 99), const('ax', 1), const('z', 0), const('o', 1),
                 h.make_node('Slice', ['x', 's', 'e', 'ax'], ['rest']),           # x[:, 3:]: empty
                 h.make_node('Slice', ['x', 'z', 'o', 'ax'], ['first']),          # x[:, :1]: kept
                 h.make_node('Neg', ['x'], ['n']),
                 h.make_node('Concat', ['n', 'rest'], ['y'], axis=1),
                 h.make_node('Concat', ['n', 'first'], ['w'], axis=1)]
        g = h.make_graph(nodes, 'g', [h.make_tensor_value_info('x', TensorProto.FLOAT, [2, 3])],
                         [h.make_tensor_value_info('y', TensorProto.FLOAT, None), h.make_tensor_value_info('w', TensorProto.FLOAT, None)])
        model = h.make_model(g, opset_imports=[h.make_opsetid('', 17)], ir_version=8)
        path = os.path.join(tempfile.mkdtemp(), 'm.onnx')
        onnx.save(model, path)
        feed = {'x': np.arange(6, dtype=np.float32).reshape(2, 3)}
        loaded, empty = cp.empty_slices(path, [feed])
        self.assertEqual(empty, {'rest'})
        patched = cp.without(loaded, empty)
        self.assertEqual([n.op_type for n in patched.graph.node if 'y' in n.output], ['Identity'])
        self.assertNotIn('rest', [o for n in patched.graph.node for o in n.output])
        self.assertTrue(cp.same(loaded, patched, [feed]))
        shutil.rmtree(os.path.dirname(path))


class TorchAcousticParity(unittest.TestCase):
    """The acoustic model in PyTorch (for the Apple GPU) computes the ONNX model's spectrogram, given
    the same noise. Needs the models and `torch_acoustic.py prepare`; skipped without them."""
    def test_same_spectrogram(self):
        local = os.path.join(HERE, '.local')
        sys.path.insert(0, HERE)
        try:
            import numpy as np, onnx, onnxruntime as ort, torch
            import torch_acoustic as ta
        except ImportError as e:
            self.skipTest(str(e))
        folder = os.path.join(local, 'models', 'torch', 'acoustic')
        if not ta.ready(folder) or not os.path.isdir(os.path.join(local, 'DiffSinger')):
            self.skipTest('no prepared PyTorch model')
        import coreml_patch as cp
        feed = cp.record_feeds(os.path.join(local, 'models', 'onnx'), os.path.join(HERE, 'scores', 'schnell-de.txt'))['bass_acoustic.onnx']
        model = onnx.load(os.path.join(local, 'models', 'onnx', 'acoustic', 'bass_acoustic.onnx'))
        rn = next(n for n in model.graph.node if n.op_type == 'RandomNormalLike')   # the noise: an input instead
        model.graph.node.remove(rn)
        model.graph.input.append(onnx.helper.make_tensor_value_info(rn.output[0], onnx.TensorProto.FLOAT, None))
        noise = np.random.RandomState(0).randn(1, 1, 128, feed['f0'].shape[1]).astype(np.float32)
        ref = ort.InferenceSession(model.SerializeToString(), providers=['CPUExecutionProvider']).run(
            None, dict(feed, **{rn.output[0]: noise}))[0]
        mine = ta.TorchAcoustic(os.path.join(local, 'DiffSinger'), 'cpu', folder)
        real = torch.randn
        torch.randn = lambda *a, **k: torch.from_numpy(noise).to(k.get('device', 'cpu'))
        try:
            mel = mine.run(None, feed)[0]
        finally:
            torch.randn = real
        self.assertEqual(mel.shape, ref.shape)
        self.assertLess(float(np.abs(mel - ref).max()), 1e-3)


class EnglishInGerman(unittest.TestCase):
    class Dictionaries:
        import cmudict
        cmu = cmudict.dict()

    def marked(self, text):
        from g2p import mark_english
        lines = ['de 60', 'rest 1'] + [f'{w} A3 1' for w in text.split()]
        return ' '.join(l.split()[0] for l in mark_english(lines, self.Dictionaries())[2:])

    def test_english_is_marked(self):
        self.assertEqual(self.marked("Freund that's how I feel heute"), "Freund that's@en how@en I@en feel@en heute")
        self.assertEqual(self.marked('we will find you sagt er'), 'we@en will@en find@en you@en sagt er')
        self.assertEqual(self.marked('mein Job ist amazing und easy'), 'mein Job@en ist amazing@en und easy@en')

    def test_german_and_scat_stay(self):
        for text in ('ich war so in dich', 'am was man will so in der hand', 'Baby Song Team', 'ich find dich so', 'des is red net',
                     'der Tag am See', 'dub dub dub', 'ba be bi bo bu', 'we wi wo', 'Tick tack'):
            self.assertEqual(self.marked(text), text)


class HumsAndScat(unittest.TestCase):
    """Hums, however they are written, are one held nasal (espeak spelt "mmmm" as "em em em em");
    "nga" and "ngga" give a voiced, soft g to try."""
    def setUp(self):
        try:
            import cmudict  # noqa: F401
        except ImportError:
            self.skipTest('cmudict not installed')
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from g2p import G2P
        self.dir = tempfile.mkdtemp()
        path = os.path.join(self.dir, 'de.dict')
        with open(path, 'w', encoding='utf-8') as f:
            f.write('m\tɛ m\nhm\th m̩\n')       # the letter, and the dictionary's own hum
        self.g = G2P(path)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_hums(self):
        de = {'m': ['m'], 'mm': ['m'], 'mmmm': ['m'], 'hm': ['h', 'm'], 'hmmm': ['h', 'm'], 'nnn': ['n'], 'ng': ['ŋ'], 'nng': ['ŋ'], 'hng': ['h', 'ŋ']}
        for word, phones in de.items():
            self.assertEqual(self.g.german(word), (phones, 'hum'), word)
        en = {'m': ['m'], 'mmmm': ['m'], 'hmm': ['hh', 'm'], 'nng': ['ng']}
        for word, phones in en.items():
            self.assertEqual(self.g.english(word), (phones, 'hum'), word)
        self.assertEqual(self.g.language(['mmmm', 'hmm'], 'en'), 'en')

    def test_scat_g(self):
        self.assertEqual(self.g.german('ga')[0], ['ɡ', 'aː'])
        self.assertEqual(self.g.german('nga')[0], ['ŋ', 'aː'])
        self.assertEqual(self.g.german('ngga')[0], ['ŋ', 'ɡ', 'aː'])
        self.assertEqual(self.g.german('nang')[0], ['n', 'a', 'ŋ'])
        self.assertEqual(self.g.german('dm')[0], ['d', 'ʊ', 'm'])

    def test_doubled_vowel_is_one(self):
        # Letter names in the dictionary (de: d eː eː) and stretched spellings (duub) sing one vowel.
        self.assertEqual(self.g.word('de', 'de')[0], ['d', 'eː'])
        self.assertEqual(self.g.word('duub', 'de')[0], ['d', 'uː', 'p'])
        self.assertEqual(self.g.word('uu', 'de')[0], ['uː'])



class RenderGroups(unittest.TestCase):
    """English singing borrows the German schwa (bass-v1 has no en/ax): it is still a vowel, so every
    syllable keeps its own note ("a-way", "Christ-mas")."""
    def setUp(self):
        try:
            import cmudict, onnxruntime, soundfile  # noqa: F401
        except ImportError:
            self.skipTest('cmudict, onnxruntime or soundfile not installed')
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from g2p import G2P
        import render
        self.render = render
        self.dir = tempfile.mkdtemp()
        path = os.path.join(self.dir, 'de.dict')
        with open(path, 'w', encoding='utf-8') as f:
            f.write('du\td uː\n')
        self.g = G2P(path)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def groups(self, words):
        items = [(w, [[n] for n in notes], [[0.5] for _ in notes]) for w, notes in words]
        seq, word_div, _, notes, _, _, _, _ = self.render.build('en', items, self.g, {'de/ə': 1})
        out, k = [], 0
        for n in word_div:
            out.append(' '.join(seq[k:k + n]))
            k += n
        return out, [n for n, _ in notes]

    def test_long_n_and_ng_give_way_to_the_vowel(self):
        r = self.render
        seq = ['SP', 'en/d', 'en/ih', 'en/ng', 'en/d', 'en/ao', 'en/ng', 'de/d', 'de/ʏ', 'de/n', 'SP']
        word_div = [2, 3, 3, 2, 1]
        dur = np.array([20, 10, 36, 50, 5, 30, 40, 8, 30, 50, 30])
        out = r.short_codas(dur, seq, word_div, held={3})
        lim = int(round(0.15 / r.FRAME))
        self.assertEqual(list(out[[3, 6]]), [lim, lim])                  # ding, dong: the ng short
        self.assertEqual(out[2], 36 + 50 - lim)                           # the vowel takes the rest
        self.assertEqual(out[9], 50)                                      # dünn: written to be held
        self.assertEqual(out.sum(), dur.sum())
        _, _, _, _, _, _, held, _ = r.build('en', [('dunn', [['C3']], [[1.0]]), ('dun', [['C3']], [[1.0]])], self.g, {'de/ə': 1})
        self.assertEqual(held, {1})

    def test_a_big_leap_moves_on_the_consonant(self):
        r = self.render
        # dah (48) with the b of boom at its end, then boom (36): the model slid down early.
        seq, word_div = ['en/d', 'en/ah', 'en/b', 'en/uw'], [3, 1]
        ph_dur = np.array([5, 85, 5, 60])
        pitch = np.concatenate([np.full(70, 48.0), np.linspace(48, 36, 25), np.full(60, 36.0)])
        out = r.quick_leaps(pitch, [(48, 95), (36, 60)], ph_dur, seq, word_div)
        self.assertTrue((out[:90] >= 47).all())                           # held until the b (frame 90)
        self.assertAlmostEqual(out[100], 36.0)
        small = r.quick_leaps(pitch, [(48, 95), (43, 60)], ph_dur, seq, word_div)
        self.assertTrue(np.array_equal(small, pitch))                     # a fourth: left to the model

    def marks(self, onsets=(), glides=(), ends=(), hums=()):
        m = self.render.Marks()
        m.onsets, m.glides, m.ends, m.hums = set(onsets), set(glides), set(ends), set(hums)
        return m

    def test_word_onsets_get_their_room(self):
        r, fr = self.render, self.render.fr
        # After a rest: S and p of Spatz drawn out to 0.42 s, the app lets the voice in 0.15 s early.
        dur = np.array([68, 27, 9, 20, 30])
        out = r.onset_room(dur, ['SP', 'de/ʃ', 'de/p', 'de/a', 'SP'], self.marks({1, 2}))
        self.assertLessEqual(out[1] + out[2], fr(r.GATE_EARLY))
        self.assertGreaterEqual(out[2], 3)                                   # the p keeps closure and release
        self.assertEqual((out[3], out.sum()), (20, dur.sum()))              # the vowel stays on its beat
        # vor Tod: the t squeezed into the short R glide gets its time from the o before it.
        dur = np.array([30, 7, 9, 2, 2, 40, 30])
        out = r.onset_room(dur, ['SP', 'de/f', 'de/oː', 'de/ɐ', 'de/t', 'de/oː', 'SP'], self.marks({1, 4}, glides={3}))
        self.assertEqual(out[4], fr(0.05))
        self.assertEqual((out[2], out[3], out[5]), (9 - (fr(0.05) - 2), 2, 40))
        # how life: a long l is heard as part of "how"; the aw takes it back.
        dur = np.array([30, 7, 36, 22, 15, 30])
        out = r.onset_room(dur, ['SP', 'en/hh', 'en/aw', 'en/l', 'en/ay', 'SP'], self.marks({1, 3}))
        self.assertEqual((out[2], out[3], out[4]), (36 + 22 - fr(0.1), fr(0.1), 15))

    def test_crowded_syllables_keep_every_sound(self):
        r, fr = self.render, self.render.fr
        # das viel on a sixteenth: the s grows, the i stays on its beat; before the a the rest gives a little.
        seq = ['SP', 'de/d', 'de/a', 'de/s', 'de/f', 'de/iː', 'de/l', 'SP']
        dur = np.array([60, 4, 5, 4, 4, 20, 9, 30])
        out = r.crowded_syllables(dur, seq, self.marks({1, 4}, ends={3, 6}))
        self.assertEqual(out[3], fr(0.085))
        self.assertGreaterEqual(out[2], fr(0.06))
        self.assertEqual((out[:5].sum(), out[5], out.sum()), (dur[:5].sum(), 20, dur.sum()))
        self.assertLessEqual(dur[0] - out[0], fr(0.045))
        # After a rest never earlier than the app lets the voice in.
        dur = np.array([60, 10, 5, 4, 4, 20, 9, 30])
        out = r.crowded_syllables(dur, seq, self.marks({1, 4}, ends={3, 6}))
        self.assertLessEqual(dur[0] - out[0] + 10, max(10, fr(r.GATE_EARLY)))
        # A syllable with time enough stays as it is.
        dur = np.array([60, 4, 30, 10, 6, 20, 9, 30])
        self.assertTrue(np.array_equal(r.crowded_syllables(dur, seq, self.marks({1, 4}, ends={3, 6})), dur))

    def test_clear_consonants_only_where_meant(self):
        r, fr = self.render, self.render.fr
        # music back: the b grows; und der (t, d: one closure) does not.
        dur = np.array([30, 12, 5, 5, 40, 30])
        out = r.clear_consonants(dur, ['SP', 'en/ih', 'en/k', 'en/b', 'en/ae', 'SP'], self.marks({3}, ends={2}))
        self.assertEqual((out[3], out[4], out.sum()), (fr(0.085), 40, dur.sum()))
        same = r.clear_consonants(dur, ['SP', 'de/ʊ', 'de/t', 'de/d', 'de/eː', 'SP'], self.marks({3}, ends={2}))
        self.assertTrue(np.array_equal(same, dur))
        # flattern: a longer t after a long held short a; spa-ter (long vowel) stays.
        dur = np.array([30, 30, 5, 17, 30])
        fast = np.array([30, 20, 5, 13, 30])                                 # faster: less of it
        self.assertLess(r.clear_consonants(fast, ['SP', 'de/a', 'de/t', 'de/ɐ', 'SP'], self.marks())[2], fr(0.1))
        self.assertEqual(r.clear_consonants(dur, ['SP', 'de/a', 'de/t', 'de/ɐ', 'SP'], self.marks())[2], fr(0.11))
        self.assertEqual(r.clear_consonants(dur, ['SP', 'de/ɛː', 'de/t', 'de/ɐ', 'SP'], self.marks())[2], 5)

    def test_gap_between_ch_and_z_only(self):
        r = self.render
        dur = np.array([30, 5, 7, 9, 6, 20, 30])
        seq = ['SP', 'de/ʊ', 'de/ʁ', 'de/ç', 'de/ts', 'de/iː', 'SP']
        marks = self.marks({4}, ends={3})
        self.assertEqual(r.word_gaps(seq, dur, marks), [(51, 53, None)])
        out = r.clear_consonants(dur, seq, marks)
        self.assertEqual((out[4], out[5], out.sum()), (8, 20, dur.sum()))
        for before, start in (('de/s', 'de/ts'), ('de/ç', 'de/t'), ('de/ʃ', 'de/t')):      # das Zelt, durch Tau
            other = seq[:3] + [before, start] + seq[5:]
            self.assertEqual(r.word_gaps(other, dur, marks), [])
        self.assertEqual(r.word_gaps(seq, dur, self.marks({4})), [])                       # inside a word

    def test_voiceless_stops_lose_their_voice_only(self):
        r = self.render
        seq = ['SP', 'de/ɔʏ', 'de/t', 'de/ə', 'de/d', 'de/a', 'SP']
        dur = np.array([5, 10, 5, 10, 5, 10, 5])
        curves = {'voicing': np.full((1, 50), -20.0, np.float32), 'breathiness': np.full((1, 50), -45.0, np.float32)}
        out = r.voiceless_stops(curves, seq, dur)
        self.assertTrue((out['voicing'][0, 15:20] <= -45).all())
        rest = np.r_[0:15, 20:50]
        self.assertTrue((out['voicing'][0, rest] == -20).all())                   # vowels and the d as they were
        self.assertIs(out['breathiness'], curves['breathiness'])
        self.assertTrue((curves['voicing'] == -20).all())
        # water: Americans voice that t.
        water = r.voiceless_stops(curves, ['SP', 'en/ao', 'en/t', 'en/er', 'en/d', 'en/aa', 'SP'], dur)
        self.assertTrue((water['voicing'] == -20).all())

    def test_consonants_neither_lost_nor_drawn_out(self):
        r, fr = self.render, self.render.fr
        # fürs er-: the s of 0.035 s gets 0.06 s, from the glide and the ü (the glide keeps a little).
        seq = ['SP', 'de/f', 'de/ʏ', 'de/ɐ', 'de/s', 'de/eː', 'SP']
        dur = np.array([30, 4, 15, 4, 3, 20, 30])
        out = r.consonant_room(dur, seq, self.marks({1}, glides={3}, ends={4}))
        self.assertEqual(out[4], fr(0.06))
        self.assertEqual((out[2] + out[3] + out[4], out[5]), (22, 20))
        # Käfig: the f between the vowels at most 0.09 s, the ä longer.
        seq = ['SP', 'de/k', 'de/ɛː', 'de/f', 'de/ɪ', 'de/ç', 'SP']
        dur = np.array([30, 5, 59, 12, 42, 5, 30])
        out = r.consonant_room(dur, seq, self.marks({1}, ends={5}))
        self.assertEqual((out[2], out[3]), (59 + 12 - fr(0.09), fr(0.09)))
        # Ziel on a long note: the l at most 0.15 s (as n and ng).
        seq, wd = ['SP', 'de/ts', 'de/iː', 'de/l', 'de/d', 'de/a', 'SP'], [2, 3, 1, 1]
        out = r.short_codas(np.array([30, 7, 49, 63, 5, 16, 30]), seq, wd)
        self.assertEqual((out[2], out[3]), (49 + 63 - fr(0.15), fr(0.15)))
        # A bass Dm on a half note: the vowel 0.25 s, the hum holds the rest.
        out = r.held_hums(np.array([23, 11, 86, 8, 60]), ['SP', 'de/d', 'de/ʏ', 'de/m', 'SP'], [2, 2, 1], {1})
        self.assertEqual((out[2], out[3]), (fr(0.25), 86 + 8 - fr(0.25)))

    def test_a_stop_after_a_sung_sound_starts_in_silence(self):
        r = self.render
        seq = ['SP', 'de/ts', 'de/uː', 'de/t', 'de/aw', 'de/d', 'de/ʊ', 'de/m', 'de/d', 'de/ʊ', 'de/oː', 'de/ɐ', 'de/k', 'de/a', 'SP']
        dur = np.array([28, 6, 20, 5, 40, 5, 9, 10, 5, 9, 30, 6, 5, 20, 30])
        marks = self.marks({1, 3, 5, 8, 12}, glides={11})
        out, spans = r.stop_closures(seq, dur, marks)
        start = np.concatenate([[0], np.cumsum(dur)])
        gap, voiced = int(round(0.03 / r.FRAME)), int(round(0.025 / r.FRAME))
        self.assertEqual(spans, [(start[3] - gap, start[3] + 2, None),          # zu Tau: before the t and its first half
                                 (start[12] - gap, start[12] + 2, None)])       # Labor, klettert
        # Before a d (da ba, dm dm): left as sung, its time still from the sound before.
        r.VOICED_DIP_DB = 6.0
        try:
            _, dipped = r.stop_closures(seq, dur, marks)
        finally:
            r.VOICED_DIP_DB = None
        self.assertEqual([sp[:2] for sp in dipped if sp[2]], [(start[5] - voiced, start[5]), (start[8] - voiced, start[8])])
        self.assertEqual(out.sum(), dur.sum())
        self.assertEqual((out[7], out[6]), (10 + voiced, 9 - voiced))           # the m keeps its length, the u gives
        self.assertEqual((out[11], out[10]), (6 + gap, 30 - gap))               # and the r of Labor too
        # Inside a word (Au-to) and at its end (geht): none (choppy, and a final t came out as a snap).
        _, inside = r.stop_closures(['SP', 'de/aw', 'de/t', 'de/oː', 'de/k', 'de/eː', 'de/t', 'SP'],
                                    np.array([30, 20, 5, 20, 5, 30, 5, 30]), self.marks({4}))
        self.assertEqual(len(inside), 1)                                         # only the word's k
        mel = np.full((int(dur.sum()), 4), 5.0)
        mel[2:12] = -9.0                                                         # the lead-in rest
        quiet = r.silence(mel, spans)
        self.assertTrue((quiet[spans[0][0]:spans[0][1]] == -9.0).all())
        self.assertTrue((quiet[spans[0][0] - 2] == 5.0).all())                  # around it, as sung
        d = [sp for sp in dipped if sp[2]][0]
        soft = r.silence(mel, [d])                                               # --voiced-dip 6: 6 dB quieter
        self.assertTrue(np.allclose(soft[d[0]:d[1]], 5.0 - 6 / 20 * np.log(10)))

    def test_a_held_vowel_stays_sung(self):
        import numpy as np
        import render as r
        seq, dur = ['SP', 'en/n', 'en/aw', 'en/ih', 'en/n', 'SP'], np.array([25, 8, 112, 20, 6, 30])
        n, a = int(dur.sum()), 33
        whole = np.full((1, n), -24.0, np.float32)
        whole[0][:25] = whole[0][-30:] = -90.0
        curves = lambda v: {'voicing': v, 'breathiness': v - 25, 'tension': np.zeros_like(v)}  # noqa: E731
        broken = whole.copy()
        broken[0][a + 10:a + 80] = -80.0                                   # "now", gone after 0.1 s
        out = r.held_voice(curves(broken), seq, dur)
        self.assertTrue((np.abs(out['voicing'][0][a:a + 112] + 24) < 1).all())
        self.assertTrue((np.abs(out['breathiness'][0][a:a + 112] + 49) < 1).all())
        self.assertTrue((out['voicing'][0][:25] == -90).all())              # rests stay silent
        silent = whole.copy()
        silent[0][a:a + 112] = -80.0                                        # no level of its own: the voice's usual one
        self.assertTrue((np.abs(r.held_voice(curves(silent), seq, dur)['voicing'][0][a:a + 112] + 24) < 1).all())
        # A swell, a short sound and the fade before a rest are the singer's own.
        swell = whole.copy()
        swell[0][a:a + 112] = np.linspace(-32, -24, 112)
        fade = np.full((1, 160), -24.0, np.float32)
        fade[0][100:130] = np.linspace(-24, -60, 30)
        fade[0][130:] = -90.0
        for v, s, d in ((swell, seq, dur), (fade, ['SP', 'en/aw', 'SP'], np.array([0, 130, 30])),
                        (broken, ['SP'] + ['en/ih'] * 8 + ['SP'], np.array([25] + [18] * 8 + [32]))):
            self.assertTrue((r.held_voice(curves(v), s, d)['voicing'] == v).all())

    def test_readings_as_sung(self):
        g = self.g
        self.assertEqual(g.word('wind', 'en')[0], ['w', 'ih1', 'n', 'd'])            # the wind, not to wind
        self.assertEqual(g.word('tears', 'en')[0], ['t', 'ih1', 'r', 'z'])
        self.assertEqual(g.word('beloved', 'en', 3)[0], ['b', 'ih0', 'l', 'ah1', 'v', 'ah0', 'd'])   # be-lov-ed
        self.assertEqual(g.word('beloved', 'en', 2)[0], ['b', 'ih0', 'l', 'ah1', 'v', 'd'])
        self.assertEqual(g.word('dm', 'en')[0], ['d', 'ah1', 'm'])                    # not "dee-em"
        self.assertEqual(g.word('ner', 'de')[0], ['n', 'ɐ'])                          # zu 'ner Taube
        from g2p import words_of
        self.assertEqual(words_of("Sah´n geht`s, we’ll 'ner"), ["sah'n", "geht's", "we'll", 'ner'])

    def test_schwa_keeps_its_note(self):
        groups, notes = self.groups([('cares', ['C3']), ('away', ['D3', 'E3'])])
        self.assertEqual(groups, ['SP en/k', 'en/eh en/r en/z', 'de/ə en/w', 'en/ey', 'SP'])
        self.assertEqual(notes, [None, 'C3', 'D3', 'E3', None])
        groups, notes = self.groups([('christmas', ['C3', 'D3'])])
        self.assertEqual(groups, ['SP en/k en/r', 'en/ih en/s en/m', 'de/ə en/s', 'SP'])
        self.assertEqual(notes, [None, 'C3', 'D3', None])


if __name__ == '__main__':
    unittest.main()
