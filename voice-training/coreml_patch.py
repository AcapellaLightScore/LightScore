"""Makes the voice models runnable on Apple's Neural Engine/GPU (ONNX Runtime's CoreML provider).

The exported encoders apply rotary position embedding to the whole head and then append the rest of the
head, an empty slice (shape [1, n, heads, 0]). The CPU does not mind; the CoreML provider refuses
tensors with no elements. This writes a copy of each model (NAME.coreml.onnx next to it) without those
empty slices, after checking on the CPU that the copy computes exactly the same. render.py --onnx coreml
uses the copies.

  python coreml_patch.py [--model .local/models/onnx]        (once; ./speed_test.sh runs it)
"""
import argparse, copy, os, sys

import numpy as np
import onnx
import onnxruntime as ort

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = [os.path.join(HERE, 'scores', f) for f in ('evening-rise-bass.txt', 'schnell-de.txt')]


class Stop(Exception):
    pass


def record_feeds(model_dir, score):
    """The inputs every model gets when render.py sings `score` (it stops before the vocoder)."""
    sys.path.insert(0, HERE)
    import render
    feeds, real = {}, render.ort.InferenceSession

    class Recorder:
        def __init__(self, path, options=None, **kw):
            self.path, self.sess = path, real(path, providers=['CPUExecutionProvider'])

        def run(self, names, feed):
            feeds[os.path.basename(self.path)] = {k: np.array(v) for k, v in feed.items()}
            out = self.sess.run(names, feed)
            if 'acoustic' in self.path:
                raise Stop
            return out

    argv = sys.argv
    sys.argv = ['render.py', score, os.devnull, '--model', model_dir, '--vocoder', '-', '--diffsinger', '-', '--acoustic', 'onnx']
    render.ort.InferenceSession = Recorder
    try:
        render.main()
    except Stop:
        pass
    finally:
        render.ort.InferenceSession, sys.argv = real, argv
    return feeds


def slices_into_concats(model):
    prod = {o: n for n in model.graph.node for o in n.output}
    return [(c, i) for c in model.graph.node if c.op_type == 'Concat'
            for i in c.input if i in prod and prod[i].op_type == 'Slice']


def empty_slices(path, feed_sets):
    """Names of Slice outputs into a Concat that are empty for every sample."""
    model = onnx.load(path)
    names = sorted({i for _, i in slices_into_concats(model)})
    probe = copy.deepcopy(model)
    probe.graph.output.extend(onnx.helper.make_tensor_value_info(n, onnx.TensorProto.FLOAT, None) for n in names)
    sess = ort.InferenceSession(probe.SerializeToString(), providers=['CPUExecutionProvider'])
    empty = set(names)
    for feed in feed_sets:
        outs = sess.run(names, feed)
        empty &= {n for n, v in zip(names, outs) if v.size == 0}
    return model, empty


def without(model, empty):
    out = copy.deepcopy(model)
    for node in out.graph.node:
        if node.op_type == 'Concat' and any(i in empty for i in node.input):
            keep = [i for i in node.input if i not in empty]
            del node.input[:]
            node.input.extend(keep)
            if len(keep) == 1:                   # concatenating one tensor: the tensor itself
                node.op_type = 'Identity'
                del node.attribute[:]
    # Slices nobody reads any more go too.
    used = {o.name for o in out.graph.output}
    def reads(g):                              # subgraphs (If, Loop) read outer names too
        for n in g.node:
            used.update(n.input)
            for at in n.attribute:
                if at.type == onnx.AttributeProto.GRAPH:
                    reads(at.g)
    reads(out.graph)
    keep = [n for n in out.graph.node if not (n.op_type == 'Slice' and all(o not in used for o in n.output))]
    del out.graph.node[:]
    out.graph.node.extend(keep)
    return out


def seeded(model):
    m = copy.deepcopy(model)
    def walk(g):
        for n in g.node:
            if n.op_type.startswith('Random'):
                n.attribute.append(onnx.helper.make_attribute('seed', 1.0))
            for a in n.attribute:
                if a.type == onnx.AttributeProto.GRAPH:
                    walk(a.g)
    walk(m.graph)
    return m


def same(a, b, feed_sets):
    sa = ort.InferenceSession(seeded(a).SerializeToString(), providers=['CPUExecutionProvider'])
    sb = ort.InferenceSession(seeded(b).SerializeToString(), providers=['CPUExecutionProvider'])
    for feed in feed_sets:
        for x, y in zip(sa.run(None, feed), sb.run(None, feed)):
            if x.shape != y.shape or not np.allclose(x, y, rtol=1e-5, atol=1e-5):
                return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', default=os.path.join(HERE, '.local', 'models', 'onnx'))
    a = ap.parse_args()
    feeds = [record_feeds(a.model, s) for s in SAMPLES]
    for sub in sorted(os.listdir(a.model)):
        folder = os.path.join(a.model, sub)
        for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            if not f.endswith('.onnx') or f.endswith('.coreml.onnx'):
                continue
            path = os.path.join(folder, f)
            sets = [fs[f] for fs in feeds if f in fs]
            model, empty = empty_slices(path, sets)
            target = path[:-len('.onnx')] + '.coreml.onnx'
            if not empty:
                print(f'{f}: nothing to change')
                if os.path.exists(target):
                    os.remove(target)
                continue
            patched = without(model, empty)
            if not same(model, patched, sets):
                raise SystemExit(f'{f}: the patched copy computes something else; not written')
            onnx.save(patched, target)
            print(f'{f}: {len(empty)} empty slices removed, same results -> {os.path.basename(target)}')


if __name__ == '__main__':
    main()
