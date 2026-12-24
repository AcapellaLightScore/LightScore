"""Free: a part's clef per system from homr (treble <-> treble with an 8 below), applied to the stored
final readings. Daft Punk's alto changes to a treble8 clef at m25 (back at m71, once more at m91);
the harness keeps one clef per part for the whole piece, so those measures came out an octave high.
Variant "to8": only where the overview says treble and homr reads treble8 (the text is moved an
octave down). Variant "both": also where the overview says treble8 and homr reads a plain treble
(moved up). Scored without the second channel, next to the same build without the change.
Usage: uv run python experiments/2026-12-17_clefs/replay_clefs.py <run> [piece ...]"""
import json, re, sys, tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from scaneval import evaluate, manifest, scoretext
from scaneval.arbiter import split_line, join_line, shift_octave
from scaneval.runners import harness

run = sys.argv[1]
tmp = Path(tempfile.mkdtemp(prefix="replay_clefs_"))


def homr_clefs(path: Path) -> list[list[str]] | None:
    """Per homr staff, the clef that applies in each measure ("G", "G-1", "F", ...)."""
    try:
        root = ET.parse(path).getroot()
    except Exception:
        return None
    out = []
    for p in root.findall("part"):
        cur, per = None, []
        for m in p.findall("measure"):
            for c in m.iter("clef"):
                cur = (c.findtext("sign") or "") + (c.findtext("clef-octave-change") or "")
            per.append(cur)
        out.append(per)
    return out


for W in sorted((manifest.ROOT / "runs" / run / "work").glob("*__*__*")):
    pid, kind = W.name.split("__")[:2]
    if len(sys.argv) > 2 and pid not in sys.argv[2:] or not (W / "log.json").exists():
        continue
    L = json.load(open(W / "log.json"))
    ov = L.get("overview") or {}
    parts = ov.get("parts") or []
    ids = [p["id"] for p in parts]
    clef = {p["id"]: str(p.get("clef", "")).lower() for p in parts}
    n_perc = len(ov.get("percussion") or [])
    stored = (W / "scoretext.txt").read_text().splitlines()
    head = [l for l in stored if not re.match(r"m\d", l)]

    def build(texts, name):
        body = [ln for t in texts for ln in harness._measure_lines(t)]
        x = tmp / f"{pid}_{kind}_{name}.musicxml"
        scoretext.to_musicxml("\n".join(head) + "\n" + "\n".join(body) + "\n", x, pitch_mode="written")
        return evaluate.evaluate_files(manifest.ROOT / manifest.piece(pid)["ground_truth"]["normalized"], x).counts

    res = {}
    for variant in ("to8", "both"):
        texts, moved, skipped = [], [], 0
        for u in L["units"]:
            lines = u["text"].splitlines()
            hc = homr_clefs(W / "homr" / f"{u['unit']}.musicxml")
            mlines = [i for i, l in enumerate(lines) if re.match(r"m\d", l)]
            if not hc or len(hc) not in (len(ids), len(ids) + n_perc):
                skipped += 1
                texts.append(u["text"])
                continue
            for pi, p in enumerate(ids):
                if len(hc[pi]) != len(mlines):
                    continue
                for li, i in enumerate(mlines):
                    k = 0
                    if clef[p] == "treble" and hc[pi][li] == "G-1":
                        k = -1
                    elif variant == "both" and clef[p] == "treble8" and hc[pi][li] == "G":
                        k = 1
                    if k:
                        h, cells = split_line(lines[i])
                        cells[p] = shift_octave(cells[p], k)
                        lines[i] = join_line(h, cells, ids)
                        moved.append(f"{re.match(r'm(-?\d+)', lines[i]).group(1)}{p}{'+' if k > 0 else '-'}")
            texts.append("\n".join(lines))
        res[variant] = (build(texts, variant).note_errors, moved, skipped)
    before = build([u["text"] for u in L["units"]], "before")
    print(f"{pid:20} {kind:5} note errors {before.note_errors} (of {before.gt_notes}) -> to8 {res['to8'][0]} "
          f"({len(res['to8'][1])} measures moved) | both {res['both'][0]} ({len(res['both'][1])}) "
          f"| units skipped {res['to8'][2]}/{len(L['units'])} | to8 moved: {' '.join(res['to8'][1][:60])}", flush=True)
