"""End-to-end test of the local render service: starts it, renders the bass of Evening Rise, checks
the audio, the cache, cancelling, errors and CORS. Needs ./setup_mac.sh to have run (models in .local).

  .local/venv/bin/python -m unittest test_render_service -v
"""
import json, os, shutil, socket, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request, wave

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

if __name__ == '__main__':
    unittest.main()
