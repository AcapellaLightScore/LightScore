"""Check the sung output (scaneval.sung) against the ground truths, without any model call.

Two checks per development piece (held-back test pieces are left out):

1. Melismas: every slur and extender line is removed from the ground truth, then `sing` puts them
   back. Compared with the print: extender lines (on the syllable note) and melisma slurs (slurs
   that start on a syllable and carry no further syllable).
2. Text from parallel lines: the first-verse text of one line at a time is removed, then `sing`
   fills it in. Per removed syllable: the same text back, other text, held as a melisma, or
   left without a syllable. Split by whether another line sings the same syllable at the same
   time in the print ("shared": the fill can be right) or not ("own": the line's own words, which
   no rule can restore; filling them is the risk).

Usage, from eval/scan:
    SCANEVAL_DATA=/path/to/data uv run python tools/sung_check.py --out /tmp/sung
Writes sung_check.json and prints a table.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scaneval import manifest  # noqa: E402
from scaneval.sung import _plain, _State, _verse1, events, sing  # noqa: E402


def _note_ids(root):
    """(part index, note index in part) for every <note>, in the same order as events()."""
    out = {}
    for pi, part in enumerate(root.findall("part")):
        for ni, n in enumerate(part.iter("note")):
            out[id(n)] = (pi, ni)
    return out


def _strip_melismas(root):
    for parent in root.iter():
        for c in list(parent):
            if c.tag == "notations":
                for s in list(c):
                    if s.tag == "slur":
                        c.remove(s)
                if len(c) == 0:
                    parent.remove(c)
            elif c.tag == "lyric":
                for x in list(c):
                    if x.tag == "extend":
                        c.remove(x)
                if c.find("text") is None:
                    parent.remove(c)


def _melisma_marks(root):
    """Extender starts and melisma slurs (start note, stop note) as note ids."""
    ids = _note_ids(root)
    ev = events(root)
    ext = {ids[id(e.el)] for e in ev if e.syl and e.extend in ("start",)}
    slurs = set()
    by_part = {}
    for e in ev:
        by_part.setdefault(e.part, []).append(e)
    for pi, L in by_part.items():
        L = [e for e in L if e.el.find("chord") is None]
        L.sort(key=lambda e: e.t)
        open_ = {}
        for e in L:
            for s in e.el.findall("notations/slur"):
                n = s.get("number", "1")
                if s.get("type") == "start":
                    open_[n] = e
                elif s.get("type") == "stop" and n in open_:
                    a = open_.pop(n)
                    inner = [x for x in L if a.t < x.t <= e.t and x.voice == a.voice and x.sung]
                    if a.syl and inner and not any(x.syl for x in inner):
                        slurs.add((ids[id(a.el)], ids[id(e.el)]))
    return ext, slurs


def check_melismas(text: str) -> dict:
    root = ET.fromstring(text)
    ext_t, slur_t = _melisma_marks(root)
    ids = _note_ids(root)
    printed = {ids[id(e.el)] for e in events(root) if e.syl}  # notes with printed text
    _strip_melismas(root)
    out, _ = sing(ET.tostring(root, encoding="unicode"), unfold=False)
    ext_p, slur_p = _melisma_marks(ET.fromstring(out))
    # only melismas of printed text count (text filled in from other lines has none in the print)
    ext_p = {x for x in ext_p if x in printed}
    slur_p = {x for x in slur_p if x[0] in printed}
    return {"ext_gt": len(ext_t), "ext_pred": len(ext_p), "ext_match": len(ext_t & ext_p),
            "slur_gt": len(slur_t), "slur_pred": len(slur_p), "slur_match": len(slur_t & slur_p)}


def check_text(text: str) -> Counter:
    root0 = ET.fromstring(text)
    st0 = _State(root0)
    shared_at = {}
    for line, L in st0.lines.items():
        for e in L:
            if e.sung and e.syl:
                shared_at.setdefault((e.t, _plain(e.syl)), set()).add(line)
    c = Counter()
    for line, L in st0.lines.items():
        if sum(1 for e in L if e.sung and e.syl) < 10:
            continue
        root = ET.fromstring(text)
        st = _State(root)
        truth = {}
        for e in st.lines[line]:
            if e.sung and e.syl:
                truth[id(e.el)] = (e.t, e.syl)
            for ly in e.el.findall("lyric"):
                e.el.remove(ly)
        ids = {id(e.el): k for k, e in enumerate(st.lines[line])}
        out, _ = sing(ET.tostring(root, encoding="unicode"), unfold=False)
        # read back: the same line's notes, in the same order
        r2 = ET.fromstring(out)
        st2 = _State(r2)
        L2 = st2.lines[line]
        L1 = st.lines[line]
        for k, e in enumerate(L1):
            if id(e.el) not in truth:
                continue
            t, syl = truth[id(e.el)]
            kind = "shared" if len(shared_at.get((t, _plain(syl)), set()) - {line}) else "own"
            got = L2[k]
            ly = _verse1(got.el)
            gtext = "".join(x.text or "" for x in ly.findall("text")) if ly is not None else ""
            if gtext and _plain(gtext) == _plain(syl):
                c[(kind, "same")] += 1
            elif gtext:
                c[(kind, "other")] += 1
            elif ly is not None or _held(L2, k):
                c[(kind, "melisma")] += 1
            else:
                c[(kind, "none")] += 1
    return c


def _held(L, k):
    """Is L[k] inside a melisma (an extender or slur open from an earlier syllable)?"""
    for j in range(k - 1, -1, -1):
        if L[j].rest:
            return False
        if L[j].sung and _verse1(L[j].el) is not None and "".join(x.text or "" for x in _verse1(L[j].el).findall("text")):
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for p in manifest.load()["pieces"]:
        if p.get("split") != "dev":
            continue
        gt = manifest.ROOT / p["ground_truth"]["normalized"]
        if not gt.exists():
            continue
        text = gt.read_text(encoding="utf-8")
        m = check_melismas(text)
        t = check_text(text)
        _, rep = sing(text, unfold=False)
        row = {"piece": p["id"], **m, **{f"{k}_{v}": n for (k, v), n in t.items()},
               "sung_notes": rep.sung_notes, "with_syllable": rep.with_syllable_before,
               "filled_parallel": rep.filled_parallel, "filled_vocable": rep.filled_vocable, "filled_repeat": rep.filled_repeat,
               "melisma_notes": rep.melisma_notes, "unresolved": rep.unresolved}
        rows.append(row)
        print(json.dumps(row))
    (out / "sung_check.json").write_text(json.dumps(rows, indent=1))
    tot = Counter()
    for r in rows:
        for k, v in r.items():
            if k != "piece":
                tot[k] += v
    print("\nTOTAL", json.dumps(dict(tot)))


if __name__ == "__main__":
    main()
