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
        svc.lock, svc.wake, svc.speed = th.Lock(), th.Event(), 2.0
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
        seq, word_div, _, notes, _, _, _ = self.render.build('en', items, self.g, {'de/ə': 1})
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
        _, _, _, _, _, _, held = r.build('en', [('dunn', [['C3']], [[1.0]]), ('dun', [['C3']], [[1.0]])], self.g, {'de/ə': 1})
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

    def test_schwa_keeps_its_note(self):
        groups, notes = self.groups([('cares', ['C3']), ('away', ['D3', 'E3'])])
        self.assertEqual(groups, ['SP en/k', 'en/eh en/r en/z', 'de/ə en/w', 'en/ey', 'SP'])
        self.assertEqual(notes, [None, 'C3', 'D3', 'E3', None])
        groups, notes = self.groups([('christmas', ['C3', 'D3'])])
        self.assertEqual(groups, ['SP en/k en/r', 'en/ih en/s en/m', 'de/ə en/s', 'SP'])
        self.assertEqual(notes, [None, 'C3', 'D3', None])


if __name__ == '__main__':
    unittest.main()
