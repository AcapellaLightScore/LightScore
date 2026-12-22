"""Free: how well homr reads Daft Punk's vocal percussion staff (positions and rhythm; homr has no
cross noteheads). Usage: homr_vp.py <folder with p<N>s1.homr.log> <GT MusicXML>
The pages were read whole; homr returns each voice's staves of a page system by system, so the VP
staff of system k is the (4 + 1) * n_systems ... see VP below."""
import collections, sys, xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

from scaneval import homr, percussion as P

folder, gt = Path(sys.argv[1]), Path(sys.argv[2])
VP = {1: [None, 8], 6: [12, 13, 14], 17: [4]}  # staff index of the VP line per system; default [8, 9]
DUR = {"1": 4, "2": 2, "4": 1, "8": Fraction(1, 2), "16": Fraction(1, 4), "32": Fraction(1, 8)}


def dur(d: str) -> Fraction:
    base = Fraction(DUR.get(d.rstrip("."), 1))
    return base * (Fraction(3, 2) if d.endswith(".") and not d.endswith("..") else Fraction(7, 4) if d.endswith("..") else 1)


homr_meas = []
for page in range(1, 18):
    st = homr.parse_log((folder / f"p{page}s1.homr.log").read_text())
    for idx in VP.get(page, [8, 9]):
        if idx is None:
            homr_meas += [[]] * 4  # system 1 of page 1: VP staff not found (rests only)
            continue
        # a percussion staff has no clef that moves notes: only the line counts. homr puts a treble,
        # treble8 or bass clef on it; its pitches are taken back to treble-staff positions
        shift = {"bass": 12, "treble8": 7}.get(st[idx].clef, 0)
        for m in st[idx].measures:
            on, hs = Fraction(0), []
            for e in m:
                if not e.rest:
                    for s_, o, _ in e.pitches:
                        k = "CDEFGAB".index(s_) + 7 * o + shift
                        hs.append((on, "CDEFGAB"[k % 7] + str(k // 7)))
                on += dur(e.dur)
            homr_meas.append(hs)

root = ET.fromstring(gt.read_text())
pid, name, part, gm = next(x for x in P._parts(root) if P.is_percussion_part(x[2]))
gt_meas = [[] for _ in part.findall("measure")]
for h in P.hits(part, name, gm):
    gt_meas[h.measure].append(h)
print("measures: homr", len(homr_meas), "GT", len(gt_meas))
c = collections.Counter()
conf = collections.Counter()
for g, h in zip(gt_meas, homr_meas):
    c["gt"] += len(g); c["homr"] += len(h)
    free = list(h)
    for x in sorted(g, key=lambda x: x.onset):
        on = next((y for y in free if y[0] == x.onset), None)
        if on is None:
            continue
        c["onset"] += 1
        same = next((y for y in free if y[0] == x.onset and y[1] == x.place), None)
        if same is not None:
            c["place"] += 1; free.remove(same)
            # homr cannot see crosses: the class from the place alone, the notehead guessed as the
            # table's usual one at that place
            guess = P.classify(x.place, x.place in ("G5", "C5x", "D4", "B5", "A5"), None, name)
            c["group"] += P.SOUNDS[guess].group == P.SOUNDS[x.cls].group
        else:
            free.remove(on); conf[(x.place, on[1])] += 1
f = lambda k, d: round(c[k] / c[d], 3) if c[d] else None
print(dict(c))
print("recall onset", f("onset", "gt"), "precision onset", f("onset", "homr"), "| place right where onset right",
      f("place", "onset"))
print("most frequent place confusions (GT, homr):", conf.most_common(8))
