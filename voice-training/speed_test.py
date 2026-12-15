"""How fast this computer sings, and which speedups help: renders the same two voices (Evening Rise,
bass and tenor) in several ways and prints the times. Nothing is kept; the cache is not touched.

  ./speed_test.sh            (after ./setup_mac.sh)
"""
import os, subprocess, sys, tempfile, time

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
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)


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
    notes = sorted({line[:160] for e in errors for line in e.splitlines() if 'GPU' in line or 'CoreML' in line})
    sung = sum(seconds(v) for v in VOICES)
    print(f'{name:<44} {took:6.1f} s   ({took / sung:.2f} s per sung second)' + (f'   FAILED: {bad[0]}' if bad else ''), flush=True)
    for n in notes:
        print(f'{"":<44} {n}')
    return took


def main():
    sys.path.insert(0, HERE)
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
        trial('+ half the diffusion steps (sound may change)', ['--device', 'auto', '--steps', '10'], True, tmp)
        trial('  as before, CPU only, for comparison', ['--device', 'cpu', '--acoustic', 'onnx'], False, tmp)
    print('\nPlease send these lines to Claude.')


if __name__ == '__main__':
    main()
