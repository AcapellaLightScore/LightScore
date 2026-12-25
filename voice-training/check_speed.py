"""How fast the render service's workers sing: as until 2026-12-25 (idle cores spin) and now, with fewer cores
each, by how many sing side by side, and with the model from before. Same phrases each time (Evening
Rise, bass and tenor, cut as the service cuts them). Run by check_speed.sh; the cache is only read.
"""
import argparse, glob, json, os, queue, subprocess, sys, tempfile, threading, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL = os.path.join(HERE, '.local')
sys.path.insert(0, HERE)


def phrases(tmp, most):
    """[(score file, sung seconds)], in the order of the music."""
    from phrases import OFFSET_SEC, Voice
    out = []
    for name in ('bass', 'tenor'):
        with open(os.path.join(HERE, 'scores', f'evening-rise-{name}.txt')) as f:
            voice = Voice(f.read())
        for k, p in enumerate(voice.phrases):
            path = os.path.join(tmp, f'{name}-{k}.txt')
            with open(path, 'w') as f:
                f.write(voice.score(k))
            out.append((p['start'], path, p['end'] - p['start'] + 2 * OFFSET_SEC))
    return [(path, sec) for _, path, sec in sorted(out)][:most]


class Singer:
    def __init__(self, a, model, tmp, n, extra=()):
        self.log = os.path.join(tmp, f'{n}.log')
        with open(self.log, 'w') as log:
            self.proc = subprocess.Popen([sys.executable, os.path.join(HERE, 'render.py'), '--serve', '--model', model,
                                          '--vocoder', a.vocoder, '--diffsinger', a.diffsinger, *extra],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True)
        self.out = os.path.join(tmp, f'{n}.wav')
        if not self.proc.stdout.readline():
            raise RuntimeError('did not start: ' + open(self.log).read().strip()[-300:])

    def sing(self, score):
        self.proc.stdin.write(json.dumps({'score': score, 'out': self.out}) + '\n')
        self.proc.stdin.flush()
        answer = json.loads(self.proc.stdout.readline() or '{"error": "stopped"}')
        if 'error' in answer:
            raise RuntimeError(answer['error'])


def trial(name, singers, work):
    """The phrases sung by `singers` (each takes the next one); a first round, not counted, warms them up."""
    try:
        for counted in (False, True):
            todo, failed = queue.Queue(), []
            for w in (work if counted else work[:1] * len(singers)):
                todo.put(w[0])

            def run(s):
                try:
                    while True:
                        s.sing(todo.get_nowait())
                except queue.Empty:
                    pass
                except Exception as e:  # noqa: BLE001
                    failed.append(e)
            start = time.time()
            threads = [threading.Thread(target=run, args=(s,)) for s in singers]
            [t.start() for t in threads]
            [t.join() for t in threads]
            took = time.time() - start
            if failed:
                raise failed[0]
        sung = sum(sec for _, sec in work)
        print(f'{name:<36}{took:6.1f} s for {sung:.0f} s of singing   ({took / sung:.3f})', flush=True)
    except Exception as e:  # noqa: BLE001
        print(f'{name:<36}FAILED: {str(e)[-200:]}', flush=True)
    for s in singers:
        for line in open(s.log, errors='replace'):
            if 'on the CPU' in line:
                print('   ' + line.strip()[:200])
                break


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', required=True)
    ap.add_argument('--before', default=os.path.join(LOCAL, 'models', 'onnx'), help='the model from before, if it is still there')
    ap.add_argument('--vocoder', default=os.path.join(LOCAL, 'models', 'vocoder'))
    ap.add_argument('--diffsinger', default=os.path.join(LOCAL, 'DiffSinger'))
    ap.add_argument('--trials', type=int, default=100)
    ap.add_argument('--phrases', type=int, default=100)
    a = ap.parse_args()
    import torch
    gpu = getattr(torch.backends, 'mps', None) and torch.backends.mps.is_available()
    print(f'{os.cpu_count()} cores, busy with {os.getloadavg()[0]:.1f}; Apple GPU: {"yes" if gpu else "NO"}')
    try:
        with open(os.path.join(LOCAL, 'cache', 'speed.json')) as f:
            print(f'The service lately: {json.load(f)["speed"]} s per second of singing and voice (fewer is faster)')
    except (OSError, KeyError, ValueError):
        pass
    try:
        with urllib.request.urlopen('http://127.0.0.1:8765/v1/jobs', timeout=3) as r:
            for job in json.load(r):
                print(f'NOTE: the service is singing "{job["title"]}" just now ({job["progress"]:.0%}): the times below are too long.')
    except (OSError, ValueError, KeyError):
        pass
    print(flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        work = phrases(tmp, a.phrases)
        trials = [('2 side by side, as until now', a.model, 2, ['--spin']), ('2, idle cores sleep (new)', a.model, 2, []),
                  ('2, and 8 cores each', a.model, 2, ['--threads', '8']), ('2, and 4 cores each', a.model, 2, ['--threads', '4']),
                  ('1 alone, idle cores sleep', a.model, 1, []), ('3, and 4 cores each', a.model, 3, ['--threads', '4'])]
        if glob.glob(os.path.join(a.before, 'acoustic', '*.onnx')) and os.path.realpath(a.before) != os.path.realpath(a.model):
            trials.append(('2, new, with the model from before', a.before, 2, []))
        for name, model, count, extra in trials[:a.trials]:
            singers = []
            try:
                for n in range(count):
                    singers.append(Singer(a, model, tmp, n, extra))
                trial(name, singers, work)
            except RuntimeError as e:
                print(f'{name:<36}FAILED: {e}', flush=True)
            finally:
                for s in singers:
                    s.proc.terminate()
    print('\nPlease send these lines to Claude.')


if __name__ == '__main__':
    main()
