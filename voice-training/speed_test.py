"""How fast this computer sings, and which speedups help: renders the same two voices (Evening Rise,
bass and tenor) in several ways and prints the times. Nothing is kept; the cache is not touched.

  ./speed_test.sh            (after ./setup_mac.sh)
  ./speed_test.sh --warm     only as the render service sings (models loaded once)
"""
import json, os, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL = os.path.join(HERE, '.local')
VOICES = [os.path.join(HERE, 'scores', f) for f in ('evening-rise-bass.txt', 'evening-rise-tenor.txt')]


def seconds(score):
    from render_service import seconds_of
    return seconds_of(score)


def render(score, out, extra):
    return subprocess.Popen([sys.executable, os.path.join(HERE, 'render.py'), score, out,
                             '--model', os.path.join(LOCAL, 'models', 'onnx'), '--vocoder', os.path.join(LOCAL, 'models', 'vocoder'),
                             '--diffsinger', os.path.join(LOCAL, 'DiffSinger')] + extra,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True) if '--steps' in extra else \
        render(score, out, extra + ['--steps', '20'])     # the trials compare against the trained 20


def trial(name, extra, together, tmp):
    start = time.time()
    procs = []
    for i, score in enumerate(VOICES):
        procs.append(render(score, os.path.join(tmp, f'{i}.wav'), extra))
        if not together:
            procs[-1].wait()
    errors = [p.communicate()[1] for p in procs]
    took = time.time() - start
    bad = [e.strip().splitlines()[-1] for p, e in zip(procs, errors) if p.returncode != 0 and e.strip()]
    notes = sorted({line[:160] for e in errors for line in e.splitlines() if ('GPU' in line or 'CoreML' in line) and '[W:onnxruntime' not in line})
    sung = sum(seconds(v) for v in VOICES)
    print(f'{name:<44} {took:6.1f} s   ({took / sung:.2f} s per sung second)' + (f'   FAILED: {bad[0]}' if bad else ''), flush=True)
    for n in notes:
        print(f'{"":<44} {n}')
    return took


def warm_trial(name, extra, tmp, workers=2):
    """As the render service sings: workers that loaded their models once (render.py --serve), then
    the two voices, one per worker. Loading is timed apart; the voices are sung twice and the second
    time counts (the first can still compile or warm up kernels)."""
    base = [sys.executable, os.path.join(HERE, 'render.py'), '--serve', '--model', os.path.join(LOCAL, 'models', 'onnx'),
            '--vocoder', os.path.join(LOCAL, 'models', 'vocoder'), '--diffsinger', os.path.join(LOCAL, 'DiffSinger')]
    start = time.time()
    logs = [open(os.path.join(tmp, f'worker-{i}.log'), 'w') for i in range(workers)]
    extra = extra if '--steps' in extra else extra + ['--steps', '20']
    procs = [subprocess.Popen(base + extra, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=logs[i], text=True) for i in range(workers)]
    try:
        for p in procs:
            if not json.loads(p.stdout.readline() or '{}').get('ready'):
                raise RuntimeError('a worker did not start')
        loaded = time.time() - start
        times = []
        for _ in range(2):
            t = time.time()
            pending = list(enumerate(VOICES))
            while pending:
                batch, pending = pending[:workers], pending[workers:]
                for (i, score), p in zip(batch, procs):
                    p.stdin.write(json.dumps({'score': score, 'out': os.path.join(tmp, f'w{i}.wav')}) + '\n')
                    p.stdin.flush()
                for (i, _), p in zip(batch, procs):
                    answer = json.loads(p.stdout.readline() or '{}')
                    if not answer.get('ok'):
                        raise RuntimeError(answer.get('error', 'no answer'))
            times.append(time.time() - t)
        sung = sum(seconds(v) for v in VOICES)
        print(f'{name:<44} {times[1]:6.1f} s   ({times[1] / sung:.2f} s per sung second; loading {loaded:.0f} s, first time {times[0]:.1f} s)', flush=True)
    except Exception as e:  # noqa: BLE001
        for log in logs:
            log.flush()
        tail = open(logs[0].name).read().strip().splitlines()[-1:] or ['']
        print(f'{name:<44}   FAILED: {e} {tail[0][:200]}', flush=True)
    finally:
        for p in procs:
            try:
                p.stdin.close()
            except OSError:
                pass
            try:
                p.wait(timeout=20)
            except subprocess.TimeoutExpired:
                p.kill()
        for log in logs:
            log.close()


def warm_trials(tmp):
    print('\nAs the service sings: models loaded once, two workers, the two voices at once.\n', flush=True)
    import torch_acoustic as ta
    warm_trial('vocoder on the GPU, rest on the CPU', ['--device', 'auto', '--acoustic', 'onnx'], tmp)
    if ta.ready() and ta.gpu():
        warm_trial('+ acoustic model on the GPU (PyTorch)', ['--device', 'auto', '--acoustic', 'torch'], tmp)
        warm_trial('  the same, a single worker', ['--device', 'auto', '--acoustic', 'torch'], tmp, workers=1)
    if os.path.exists(os.path.join(LOCAL, 'models', 'onnx', 'bass_acoustic.coreml.onnx')):
        warm_trial('+ voice models on the Neural Engine (CoreML)', ['--device', 'auto', '--acoustic', 'onnx', '--onnx', 'coreml'], tmp)
    warm_trial('+ half the diffusion steps (the default now)', ['--device', 'auto', '--steps', '10'], tmp)
    warm_trial('  as before, CPU only, for comparison', ['--device', 'cpu', '--acoustic', 'onnx'], tmp)


def main():
    sys.path.insert(0, HERE)
    if '--warm' in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            warm_trials(tmp)
        print('\nPlease send these lines to Claude.')
        return
    print(f'Two voices, {sum(seconds(v) for v in VOICES):.0f} s of singing in all.\n', flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        render(VOICES[0], os.path.join(tmp, 'warm.wav'), ['--device', 'cpu']).communicate()   # first run loads files from disk
        trial('as before (CPU only, one after the other)', ['--device', 'cpu', '--acoustic', 'onnx'], False, tmp)
        trial('vocoder on the GPU', ['--device', 'auto', '--acoustic', 'onnx'], False, tmp)
        trial('vocoder on the GPU, two voices at once', ['--device', 'auto', '--acoustic', 'onnx'], True, tmp)
        import torch_acoustic as ta
        if ta.ready() and ta.gpu():
            trial('+ acoustic model on the GPU (PyTorch)', ['--device', 'auto', '--acoustic', 'torch'], True, tmp)
            trial('  the same, one voice after the other', ['--device', 'auto', '--acoustic', 'torch'], False, tmp)
        if subprocess.run([sys.executable, os.path.join(HERE, 'coreml_patch.py')]).returncode == 0:
            trial('+ voice models on the Neural Engine (CoreML)', ['--device', 'auto', '--acoustic', 'onnx', '--onnx', 'coreml'], True, tmp)
            trial('  the same, one voice after the other', ['--device', 'auto', '--acoustic', 'onnx', '--onnx', 'coreml'], False, tmp)
        trial('+ half the diffusion steps (the default now)', ['--device', 'auto', '--steps', '10'], True, tmp)
        trial('  as before, CPU only, for comparison', ['--device', 'cpu', '--acoustic', 'onnx'], False, tmp)
        warm_trials(tmp)
    print('\nPlease send these lines to Claude.')


if __name__ == '__main__':
    main()
