"""Arbiter: show one staff of one measure, zoomed and with labelled staff lines, plus two candidate
readings that differ only in pitch; the model picks 1, 2 or neither. Order of the candidates is
randomised per item (fixed seed) so a position bias cannot look like accuracy."""
import sys, json, random, io, re, time, concurrent.futures as cf
from PIL import Image
sys.path.insert(0, "<SCANEVAL_DATA>")
from scaneval import llm
ROOT = "<SCANEVAL_DATA>"; X = f"{ROOT}/experiments/2026-12-11_arbiter"
KEY = {"butterfly": "no sharps or flats", "i-sing-you-sing": "two sharps (F#, C#)"}
CLEF = {"treble": "treble clef", "treble8": "treble clef with a small 8 below (sounds an octave lower; the line labels already show sounding pitch)", "bass": "bass clef"}
DUR = {"1": "whole", "2": "half", "2.": "dotted half", "4": "quarter", "4.": "dotted quarter", "8": "eighth", "8.": "dotted eighth", "16": "16th", "32": "32nd"}
SYSTEM = "You check sheet-music transcriptions against the image. Answer only with the requested JSON."


def fmt(pitches, durs):
    return ", ".join(("rest" if p == "r" else p) + f" ({DUR.get(d, d)})" for p, d in zip(pitches, durs))


def prompt(d, first, second):
    return (f"The image shows one staff ({CLEF[d['clef']]}, key signature: {KEY[d['piece']]}) from a photographed choir score, "
            "straightened and enlarged. The thin orange lines lie on the five staff lines and are labelled with the pitch of that line. "
            "The measure in question lies between the two small blue marks at the top edge (a little of the neighbouring measures is visible "
            "at the sides). Two transcriptions of this measure agree on the rhythm but differ in pitch (pitches are sounding pitch, accidentals "
            "already applied from the key signature):\n"
            f"1: {fmt(first, d['durs'])}\n2: {fmt(second, d['durs'])}\n"
            "Look at each notehead: does it sit on a line or in a space, and which one? Then decide which transcription matches the image. "
            'Reply with JSON only: {"choice": "1" | "2" | "neither", "sure": true | false}')


def image(path, maxw=1400):
    im = Image.open(path)
    if im.width > maxw:
        im = im.resize((maxw, round(im.height * maxw / im.width)), Image.LANCZOS)
    b = io.BytesIO(); im.save(b, "PNG"); return ("image/png", b.getvalue())


def judge(d, provider, model, effort, seed):
    flip = random.Random(f"{seed}-{d['piece']}-{d['run']}-{d['measure']}-{d['part']}").random() < 0.5
    first, second = (d["B"], d["A"]) if flip else (d["A"], d["B"])
    t = time.time()
    r = llm.complete(provider, model, SYSTEM, [image(d["crop"])], prompt(d, first, second), effort=effort, max_tokens=4000)
    m = re.search(r'"choice"\s*:\s*"?(1|2|neither)', r.text)
    c = m.group(1) if m else "?"
    pick = {"1": "B" if flip else "A", "2": "A" if flip else "B"}.get(c, "N")
    sure = bool(re.search(r'"sure"\s*:\s*true', r.text))
    return {"pick": pick, "sure": sure, "raw": r.text[:200], "cost": r.cost_usd, "secs": round(time.time() - t, 1),
            "in": r.input_tokens, "out": r.output_tokens}


def run(provider, model, effort, limit=None, tag=None):
    D = [d for d in json.load(open(f"{X}/disputes.json")) if d.get("crop")]
    D = D[:limit] if limit else D
    with cf.ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda d: judge(d, provider, model, effort, 1), D))
    out = [dict(d, **r) for d, r in zip(D, res)]
    json.dump(out, open(f"{X}/result_{tag or model.split('/')[-1]}.json", "w"), indent=0)
    ok = sum(o["pick"] == o["truth"] for o in out); cost = sum(o["cost"] for o in out)
    print(f"{model:28} {ok}/{len(out)} right, cost ${cost:.4f}, avg in {sum(o['in'] for o in out)/len(out):.0f} out {sum(o['out'] for o in out)/len(out):.0f}")
    return out


if __name__ == "__main__":
    prov, model, effort = sys.argv[1], sys.argv[2], sys.argv[3]
    run(prov, model, effort, int(sys.argv[4]) if len(sys.argv) > 4 else None)
