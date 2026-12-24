"""copisteria as a reader next to homr and Terra, measured per cell (measure x staff) against the GT.

copisteria (github.com/kobimusic/copisteria, Apache-2.0 code and weights) is installed outside the
repo, in the data folder (.copisteria.nosync), and is run on the straightened system images a stored
harness run kept (work/<job>/<unit>.jpg):

    uv run python experiments/2026-12-17_copisteria/compare.py read <run> <out dir> [--jobs piece__kind ...] [--parallel 3]
    uv run python experiments/2026-12-17_copisteria/compare.py score <run> <out dir> [--cells out.jsonl]

`read` calls copisteria (local, CPU, free) on every system image not read yet. `score` compares the
notes of every cell with the GT measure, for three readers: copisteria and homr on the same system
image, and Terra's final reading of the run (prediction.musicxml). A cell's notes are a multiset of
(MIDI pitch, duration in quarters), rests and grace notes left out (grace notes are counted on their
own). copisteria and homr may write a treble8 staff an octave off: the shift per staff (-1, 0, +1
octave) that matches the GT best is applied to both. A system is skipped for a reader whose
measure count or staff count does not match the GT's (counted as "layout")."""
import argparse, collections, json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import music21

from scaneval import manifest

COP = Path(os.environ.get("COPISTERIA_DIR", str(manifest.ROOT / ".copisteria.nosync")))


def jobs(run: Path, only: list[str] | None):
    for w in sorted((run / "work").glob("*__*__*")):
        pid, kind = w.name.split("__")[:2]
        if only and f"{pid}__{kind}" not in only:
            continue
        yield pid, kind, w


def cmd_read(a) -> None:
    run, out = manifest.ROOT / "runs" / a.run, Path(a.out)
    todo = []
    for pid, kind, w in jobs(run, a.jobs):
        for img in sorted(w.glob("p*s*.jpg")):
            name = f"{pid}__{kind}__{img.stem}"
            if not (out / f"{name}.musicxml").exists():
                todo.append((img, name))
    print(f"{len(todo)} systems to read")
    (out / "in").mkdir(parents=True, exist_ok=True)

    def one(job):
        img, name = job
        src = out / "in" / f"{name}.jpg"
        if not src.exists():
            src.symlink_to(img)
        r = subprocess.run([str(COP / "venv/bin/python"), "-m", "copisteria.pipeline", str(src), "--out", str(out)],
                           cwd=COP / "src", capture_output=True, text=True)
        return None if r.returncode == 0 else f"{name}: {r.stderr.strip().splitlines()[-1:]}"

    with ThreadPoolExecutor(a.parallel) as ex:
        fails = [f for f in ex.map(one, todo) if f]
    print(f"read {len(todo) - len(fails)}, failed {len(fails)}", *fails[:5], sep="\n  ")


def cell_notes(m) -> tuple[collections.Counter, int]:
    """(MIDI pitch, quarter length) of every sounding note in a measure (all voices), and the grace notes."""
    c, grace = collections.Counter(), 0
    for n in m.recurse().notes:
        if n.duration.isGrace:
            grace += len(n.pitches)
            continue
        for p in n.pitches:
            c[(p.midi, float(n.quarterLength))] += 1
    return c, grace


def parts_measures(path: Path) -> list[list]:
    s = music21.converter.parse(str(path))
    return [list(p.getElementsByClass(music21.stream.Measure)) for p in s.parts]


_gt_cache: dict = {}


def gt_cells(pid: str) -> list[dict]:
    """per GT part: measure number -> notes"""
    if pid not in _gt_cache:
        out = []
        for ms in parts_measures(manifest.ROOT / manifest.piece(pid)["ground_truth"]["normalized"]):
            d = {}
            for m in ms:
                k = re.match(r"\d+", str(m.number))
                if k and int(k.group()) not in d:
                    d[int(k.group())] = cell_notes(m)
            out.append(d)
        _gt_cache[pid] = out
    return _gt_cache[pid]


def shifted(c: collections.Counter, k: int) -> collections.Counter:
    return collections.Counter({(p + k, q): n for (p, q), n in c.items()})


def score_system(gt: list[dict], first: int, last: int, staves: list[list] | None, octave_fit: bool) -> dict | None:
    """per staff/measure cells of a system reader against the GT; None if the layout does not match"""
    n = last - first + 1
    if staves is None or len(staves) != len(gt) or any(len(ms) != n for ms in staves):
        return None
    cells = []
    for si, ms in enumerate(staves):
        read = [cell_notes(m) for m in ms]
        want = [gt[si].get(first + k, (collections.Counter(), 0)) for k in range(n)]
        best = 0
        if octave_fit:
            best = max((-12, 0, 12), key=lambda s: sum(sum((shifted(r[0], s) & w[0]).values()) for r, w in zip(read, want)))
        for k, (r, w) in enumerate(zip(read, want)):
            rc = shifted(r[0], best)
            cells.append({"staff": si, "measure": first + k, "gt": sum(w[0].values()), "read": sum(rc.values()),
                          "hit": sum((rc & w[0]).values()),
                          "pitch_hit": sum((collections.Counter(p for p, _ in rc.elements())
                                            & collections.Counter(p for p, _ in w[0].elements())).values()),
                          "grace_gt": w[1], "grace_read": r[1]})
    return {"cells": cells}


def cmd_score(a) -> None:
    run, out = manifest.ROOT / "runs" / a.run, Path(a.out)
    tot = collections.defaultdict(collections.Counter)
    rows = []
    for pid, kind, w in jobs(run, a.jobs):
        if pid == "in-the-bleak":
            continue
        gt = gt_cells(pid)
        log = json.loads((w / "log.json").read_text())
        terra = parts_measures(w / "prediction.musicxml") if (w / "prediction.musicxml").exists() else []
        terra_by = [{int(re.match(r"\d+", str(m.number)).group()): m for m in ms if re.match(r"\d+", str(m.number))}
                    for ms in terra]
        status = {}
        for u in log["units"]:
            first, last = u.get("first"), u.get("last")
            if first is None or last is None:
                continue
            f = out / f"{pid}__{kind}__{u['unit']}.musicxml"
            h = w / "homr" / f"{u['unit']}.musicxml"
            readers = {
                "copisteria": parts_measures(f) if f.exists() else None,
                "homr": parts_measures(h) if h.exists() else None,
                # Terra's final reading, cut to this system's measures
                "terra": ([[tb.get(m) for m in range(first, last + 1)] for tb in terra_by]
                          if terra_by and all(all(tb.get(m) is not None for m in range(first, last + 1)) for tb in terra_by)
                          else None),
            }
            for name, staves in readers.items():
                kind_tot = tot[(name, kind)]
                kind_tot["systems"] += 1
                try:
                    r = score_system(gt, first, last, staves, octave_fit=name != "terra")
                except Exception:  # noqa: BLE001 - an unreadable file counts as a layout miss
                    r = None
                if r is None:
                    kind_tot["layout"] += 1
                    continue
                for c in r["cells"]:
                    kind_tot["cells"] += 1
                    kind_tot["cells_ok"] += c["hit"] == c["gt"] == c["read"]
                    kind_tot["gt"] += c["gt"]
                    kind_tot["read"] += c["read"]
                    kind_tot["hit"] += c["hit"]
                    kind_tot["pitch_hit"] += c["pitch_hit"]
                    kind_tot["grace_extra"] += max(0, c["grace_read"] - c["grace_gt"])
                    rows.append({"piece": pid, "input": kind, "unit": u["unit"], "reader": name, **c})
    print(f"{'reader':11} {'input':5} {'systems':>7} {'layout miss':>11} {'cells':>6} {'cells right':>11} "
          f"{'notes found':>11} {'extra':>6} {'pitch only':>10} {'grace extra':>11}")
    for (name, kind), t in sorted(tot.items(), key=lambda x: (x[0][1], x[0][0])):
        g = max(1, t["gt"])
        print(f"{name:11} {kind:5} {t['systems']:7} {t['layout']:11} {t['cells']:6} {t['cells_ok'] / max(1, t['cells']):11.1%} "
              f"{t['hit'] / g:11.2%} {(t['read'] - t['hit']) / g:6.2%} {t['pitch_hit'] / g:10.2%} {t['grace_extra']:11}")
    if a.cells:
        with open(a.cells, "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("read", "score"):
        s = sub.add_parser(name)
        s.add_argument("run")
        s.add_argument("out")
        s.add_argument("--jobs", nargs="*")
        if name == "read":
            s.add_argument("--parallel", type=int, default=3)
        else:
            s.add_argument("--cells")
    a = ap.parse_args(argv)
    {"read": cmd_read, "score": cmd_score}[a.cmd](a)


if __name__ == "__main__":
    main()
