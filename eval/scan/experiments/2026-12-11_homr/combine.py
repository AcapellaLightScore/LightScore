"""Terra gives structure/rhythm/lyrics, homr gives pitches: per (measure, part) cell, if both read
the same rhythm, take homr's pitches; where pitches then differ, the cell counts as 'disputed'."""
import sys, re, glob, collections, tempfile
sys.path.insert(0, "<SCANEVAL_DATA>/experiments/2026-12-11_homr")
import music21 as m21
from scaneval import scoretext, evaluate
ROOT = "<SCANEVAL_DATA>"
TOK = re.compile(r'(\[[^\]]+\]|[A-G][#b]*-?\d|r)/(\S+?)(~)?("[^"]*")?(?=\s|$)')


def table(txt):
    head, rows = None, {}
    for l in txt.splitlines():
        if l.startswith("PARTS"):
            head = l
        elif re.match(r"m\d", l):
            segs = l.split(" | ")
            rows[int(re.match(r"m(\d+)", segs[0])[1])] = (segs[0], [s.split(":", 1)[1].strip() for s in segs[1:]])
    return head, rows


def parse_cell(c):
    return [(m.group(1), m.group(2).rstrip("~"), m.group(3) or "", m.group(4) or "") for m in TOK.finditer(c)]


def combine(terra_xml, homr_txt, gt):
    tt = scoretext.from_score(m21.converter.parse(terra_xml))
    th, trow = table(tt); _, hrow = table(open(homr_txt).read())
    out = [th]; same = took = disputed = 0
    for n in sorted(trow):
        h0, cells = trow[n]; new = []
        for p, c in enumerate(cells):
            hc = hrow.get(n, (None, []))[1]
            if p < len(hc) and " & " not in c:
                a, b = parse_cell(c), parse_cell(hc[p])
                if a and len(a) == len(b) and all(x[1] == y[1] and (x[0] == "r") == (y[0] == "r") for x, y in zip(a, b)):
                    same += 1
                    if any(x[0] != y[0] for x, y in zip(a, b)):
                        disputed += 1
                        c = " ".join(f"{y[0]}/{x[1]}{x[2]}{x[3]}" for x, y in zip(a, b))
                        took += 1
            new.append(f"P{p+1}: {c}")
        out.append(h0 + " | " + " | ".join(new))
    txt = "\n".join(out); p = tempfile.mktemp(suffix=".musicxml")
    scoretext.to_musicxml(txt, p, pitch_mode="absolute")
    r = evaluate.evaluate_files(gt, p); total = sum(len(v[1]) for v in trow.values())
    return r.summary()["note_accuracy"], same, disputed, total


if __name__ == "__main__":
    H = f"{ROOT}/runs/2026-12-11_homr"
    sets = {"butterfly": sorted(glob.glob(f"{ROOT}/runs/2026-12-10_photos-*/butterfly__photo__*.musicxml")),
            "i-sing-you-sing": ["<SCRATCH>/isys_v7.musicxml"]}
    for pid, terras in sets.items():
        gt = f"{ROOT}/benchmark/gt/{pid}.musicxml"
        for t in terras:
            base = evaluate.evaluate_files(gt, t).summary()["note_accuracy"]
            acc, same, disp, total = combine(t, f"{H}/{pid}__homr-units_absolute.txt", gt)
            print(f"{pid:16} {t.split('/')[-2][-9:]:10} {'warp' if 'warp' in t else 'crop':5} Terra {base:.4f} -> combined {acc:.4f}; "
                  f"same rhythm {same}/{total} cells, pitch disputed {disp}")
