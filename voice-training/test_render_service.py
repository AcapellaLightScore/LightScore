"""End-to-end test of the local render service: starts it, renders the bass of Evening Rise, checks
the audio, the cache, cancelling, errors and CORS. Needs ./setup_mac.sh to have run (models in .local).

  .local/venv/bin/python -m unittest test_render_service -v
"""
import json, os, shutil, socket, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request, wave

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, '..', 'public', 'evening-rise.musicxml'), encoding='utf-8') as _f:
    SCORE = _f.read()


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

    def test_cors(self):
        req = urllib.request.Request(self.base + '/v1/jobs', method='OPTIONS', headers={'Origin': 'http://localhost:5173'})
        with urllib.request.urlopen(req) as r:
            self.assertEqual(r.headers.get('Access-Control-Allow-Origin'), 'http://localhost:5173')
        req = urllib.request.Request(self.base + '/v1/health', headers={'Origin': 'https://evil.example'})
        with urllib.request.urlopen(req) as r:
            self.assertIsNone(r.headers.get('Access-Control-Allow-Origin'))


if __name__ == '__main__':
    unittest.main()
