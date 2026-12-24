"""Free: where Terra and homr put a note on the same staff position but with another accidental, who
is right? And: grace notes Terra writes that homr does not have.

    uv run python experiments/2026-12-17_accidentals/measure.py <run> [<run> ...]

Per system and staff of a stored run, Terra's final reading (prediction.musicxml, cut to the
system's measures) and homr's reading of the same system image (homr/<unit>.musicxml) are lined up
note by note (sounding notes in time order, chord notes low to high, grace notes apart). A "sign
difference" is a note at the same staff position (diatonic number, after homr's octave shift for
the staff) with another alteration. The GT measure decides where it has the same staff positions."""
import collections, json, re, sys
from pathlib import Path

import music21

from scaneval import manifest


def seq(m) -> tuple[list[tuple[int, int, float]], list[int]]:
    notes, grace = [], []
    for n in sorted(m.recurse().notes, key=lambda n: (n.getOffsetInHierarchy(m), )):
        ps = sorted(n.pitches, key=lambda p: p.diatonicNoteNum)
        if n.duration.isGrace:
            grace += [p.diatonicNoteNum for p in ps]
            continue
        notes += [(p.diatonicNoteNum, int(p.alter), float(n.quarterLength)) for p in ps]
    return notes, grace


def measures(path: Path) -> list[list]:
    s = music21.converter.parse(str(path))
    return [list(p.getElementsByClass(music21.stream.Measure)) for p in s.parts]


def by_number(ms) -> dict[int, object]:
    out = {}
    for m in ms:
        k = re.match(r"\d+", str(m.number))
        if k and int(k.group()) not in out:
            out[int(k.group())] = m
    return out


def main(runs: list[str]) -> list[dict]:
    tot = collections.Counter()
    cases = []
    for run in runs:
        for w in sorted((manifest.ROOT / "runs" / run / "work").glob("*__*__*")):
            pid, kind = w.name.split("__")[:2]
            if pid == "in-the-bleak" or not (w / "prediction.musicxml").exists():
                continue
            gt = [by_number(ms) for ms in measures(manifest.ROOT / manifest.piece(pid)["ground_truth"]["normalized"])]
            terra = [by_number(ms) for ms in measures(w / "prediction.musicxml")]
            log = json.loads((w / "log.json").read_text())
            for u in log["units"]:
                first, last = u.get("first"), u.get("last")
                h = w / "homr" / f"{u['unit']}.musicxml"
                if first is None or last is None or not h.exists():
                    continue
                try:
                    hom = measures(h)
                except Exception:  # noqa: BLE001
                    continue
                n = last - first + 1
                if len(hom) != len(terra) or len(gt) != len(terra) or any(len(ms) != n for ms in hom):
                    tot["layout"] += 1
                    continue
                for si, hms in enumerate(hom):
                    pairs = []
                    for k in range(n):
                        tm, gm = terra[si].get(first + k), gt[si].get(first + k)
                        if tm is None or gm is None:
                            continue
                        pairs.append((first + k, seq(tm), seq(hms[k]), seq(gm)))
                    # homr's octave shift for this staff: the one that puts most of its notes on Terra's positions
                    def agree(s):
                        return sum(a[0] == b[0] + s for _, t, hh, _ in pairs if len(t[0]) == len(hh[0])
                                   for a, b in zip(t[0], hh[0]))
                    shift = max((-7, 0, 7), key=agree)
                    for meas, (tn, tg), (hn, hg), (gn, gg) in pairs:
                        # grace notes
                        hset = collections.Counter(x + shift for x in hg)
                        for x in tg:
                            tot["grace_terra"] += 1
                            in_homr = hset[x] > 0
                            in_gt = x in gg
                            tot[f"grace homr={'yes' if in_homr else 'no'} gt={'yes' if in_gt else 'no'}"] += 1
                            if not in_homr:
                                cases.append({"kind": "grace", "piece": pid, "input": kind, "measure": meas, "staff": si, "gt_has": in_gt})
                        tot["grace_gt"] += len(gg)
                        if len(tn) != len(hn) or [a[0] for a in tn] != [b[0] + shift for b in hn]:
                            continue
                        tot["cells_same_positions"] += 1
                        tot["notes_same_positions"] += len(tn)
                        gt_ok = len(gn) == len(tn) and [a[0] for a in gn] == [a[0] for a in tn]
                        for i, (a, b) in enumerate(zip(tn, hn)):
                            if a[1] == b[1]:
                                continue
                            tot["sign_diff"] += 1
                            if not gt_ok:
                                tot["sign_diff_no_gt"] += 1
                                continue
                            g = gn[i][1]
                            who = "terra" if g == a[1] else "homr" if g == b[1] else "neither"
                            tot[f"sign_diff right={who}"] += 1
                            cases.append({"kind": "sign", "piece": pid, "input": kind, "measure": meas, "staff": si,
                                          "terra": a[1], "homr": b[1], "gt": g, "right": who})
    for k, v in sorted(tot.items()):
        print(f"  {k:40} {v}")
    by = collections.Counter((c["piece"], c["input"], c["right"]) for c in cases if c["kind"] == "sign")
    print("sign differences per piece (piece, input, who is right):")
    for k, v in sorted(by.items()):
        print("   ", k, v)
    return cases


if __name__ == "__main__":
    main(sys.argv[1:])
