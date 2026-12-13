"""Round trip of the structure through ScoreText v2, on every ground truth (free, no model).

For each piece: ground truth -> ScoreText with structure -> MusicXML -> read again. Counts per piece
what the ground truth prints (repeat signs, ending measures, jump marks, verses beyond the first)
and what comes back the same: the Bar of every measure, and the syllable (text and syllabic) of
every verse on every note. The notes themselves are checked by the existing scaneval comparison
(first verse, as before), which must stay at 100 %. Syllable types are counted apart: ScoreText
derives them from the hyphens, so a ground truth that is inconsistent there (begin after begin,
"ty" of "mis-ty" marked single) does not come back the same; that is no loss of the format.

    SCANEVAL_DATA=... uv run python tools/structure_check.py [--pieces a,b] [--out DIR]
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from scaneval import evaluate, events, manifest, scoretext, structure


def _texts(row) -> tuple:
    return tuple(t for t, _ in row) if row else ()


def check(gt: Path) -> dict:
    s = events.parse(gt)
    text = scoretext.from_score(s, structure=True)
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "rt.musicxml"
        rep = scoretext.to_musicxml(text, out)
        s2 = events.parse(out)
        acc = evaluate.evaluate_files(str(gt), str(out)).summary()
    b1, b2 = structure.bars(s), structure.bars(s2)
    v1, v2 = structure.verses(s), structure.verses(s2)
    later = {k: v[1:] for k, v in v1.items() if any(t for t, _ in v[1:])}
    return {
        "measures": len(b1),
        "repeat_start": sum(b.repeat_start for b in b1),
        "repeat_end": sum(bool(b.repeat_end) for b in b1),
        "ending_measures": sum(bool(b.ending) for b in b1),
        "marks": sum(len(b.marks) for b in b1),
        "bars_same": sum(x == y for x, y in zip(b1, b2)) if len(b1) == len(b2) else 0,
        "bars_diff": [f"{i + 1}: {x.head()!r} -> {y.head()!r}" for i, (x, y) in enumerate(zip(b1, b2)) if x != y][:5],
        "verses": max((len(v) for v in v1.values()), default=0),
        "notes_with_text": len(v1),
        "notes_with_later_verse": len(later),
        "syllables_same": sum(v2.get(k) == v for k, v in v1.items()),
        "later_same": sum(tuple(v2.get(k, ())[1:]) == v for k, v in later.items()),
        # the text alone: what differs beyond it is the syllable type, which ScoreText derives from
        # the hyphens (a ground truth that marks "ty" in "mis-ty" as a word of its own loses that)
        "texts_same": sum(_texts(v2.get(k)) == _texts(v) for k, v in v1.items()),
        "later_texts_same": sum(_texts(v2.get(k))[1:] == _texts(v) for k, v in later.items()),
        "missing": sum(k not in v2 for k in v1),
        "note_acc": acc["note_accuracy"],
        "lyric_acc": acc["lyric_accuracy"],
        "bad_tokens": len(rep.bad_tokens),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pieces", default="all")
    ap.add_argument("--out")
    a = ap.parse_args()
    rows = []
    for p in manifest.load()["pieces"]:
        if a.pieces != "all" and p["id"] not in a.pieces.split(","):
            continue
        r = {"piece": p["id"], "split": p.get("split"), **check(manifest.ROOT / p["ground_truth"]["normalized"])}
        rows.append(r)
        print(json.dumps(r, ensure_ascii=False), flush=True)
    if a.out:
        Path(a.out).mkdir(parents=True, exist_ok=True)
        (Path(a.out) / "structure_check.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
