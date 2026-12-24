"""Evaluate marking rules on a cell table (cells.py). Metrics as scaneval/marking.py:
marked share = GT pitched notes in marked cells / all; errors = note-kind errors by (gt part, gt measure)."""
import json, sys
UNDECIDED = ("d_neither", "d_nocrop")
NOPITCH = ("barrest", "restonly")

def confirmed(r, strict=False):
    """homr independently read the same staff positions (plain agreement, no arbiter involved)"""
    return r["status"] == "agree" and (not strict or r.get("rhythm_same"))

RULES = {
 "R0 baseline: not-normal system + undecided cells":
    lambda r: (not r["sys_ok"]) or r["status"] in UNDECIDED,
 "R1 not-normal system AND not homr-confirmed; + undecided":
    lambda r: ((not r["sys_ok"]) and not confirmed(r)) or r["status"] in UNDECIDED,
 "R1b like R1, arbiter->homr also counts as confirmed":
    lambda r: ((not r["sys_ok"]) and not (confirmed(r) or r["status"] == "d_homr")) or r["status"] in UNDECIDED,
 "R2 R1 + arbiter->llm anywhere":
    lambda r: ((not r["sys_ok"]) and not confirmed(r)) or r["status"] in UNDECIDED + ("d_llm",),
 "R3 any system: not confirmed, except arbiter->homr on normal systems":
    lambda r: not (confirmed(r) or r["status"] in NOPITCH or (r["sys_ok"] and r["status"] == "d_homr")),
 "R4 any system: not confirmed (arbiter->homr marked everywhere)":
    lambda r: not (confirmed(r) or r["status"] in NOPITCH),
 "R5 any system: not confirmed and not arbiter->homr":
    lambda r: not (confirmed(r) or r["status"] in NOPITCH or r["status"] == "d_homr"),
 "R6 only undecided cells (old cell-only marking)":
    lambda r: r["status"] in UNDECIDED,
 "R7 R3, on normal systems only disputes (d_llm+undecided), unread cells unmarked":
    lambda r: ((not r["sys_ok"]) and not confirmed(r)) or (r["sys_ok"] and r["status"] in UNDECIDED + ("d_llm",)),
 "R8 any system: not strictly confirmed (pitches AND rhythm equal), except arbiter->homr w/ same rhythm on normal systems":
    lambda r: not (confirmed(r, True) or r["status"] in NOPITCH or (r["sys_ok"] and r["status"] == "d_homr" and r.get("rhythm_same"))),
 "R9 any system: not strictly confirmed (arbiter->homr marked everywhere)":
    lambda r: not (confirmed(r, True) or r["status"] in NOPITCH),
 "R10 R1 + cells where homr's rhythm differs (any system)":
    lambda r: ((not r["sys_ok"]) and not confirmed(r, True)) or r["status"] in UNDECIDED or r.get("rhythm_same") is False,
 "R11 R8 but unread cells (noread/shape/divisi/nohomr) on normal systems unmarked":
    lambda r: not (confirmed(r, True) or r["status"] in NOPITCH or (r["sys_ok"] and r["status"] == "d_homr" and r.get("rhythm_same"))
                   or (r["sys_ok"] and r["status"] in ("noread", "shape", "divisi", "nohomr", "nostaff"))),
}

def metrics(R, TN, TE, rule):
    mk = [r for r in R if rule(r)]
    nm = sum(r["notes"] for r in mk); em = sum(r["errors"] for r in mk)
    return {"marked_share": nm / TN, "errors_in": em / TE if TE else None, "errors_out": TE - em,
            "acc_out": 1 - (TE - em) / (TN - nm), "acc_in": 1 - em / nm if nm else None, "cells": len(mk), "notes_marked": nm,
            "precision": em / nm if nm else None, "bad_cell_share": sum(r["errors"] > 0 for r in mk) / len(mk) if mk else None}

if __name__ == "__main__":
    for f in sys.argv[1:]:
        d = json.load(open(f)); R, TN, TE = d["rows"], d["total_notes"], d["total_errors"]
        print(f"\n{f}: notes {TN} errors {TE} accuracy {1-TE/TN:.4f}")
        print(f"{'rule':88} marked  err.in  out.err acc.out  acc.in  cells(bad)")
        for name, rule in RULES.items():
            m = metrics(R, TN, TE, rule)
            print(f"{name[:88]:88} {m['marked_share']:6.1%} {m['errors_in'] if m['errors_in'] is None else format(m['errors_in'],'6.1%')}   {m['errors_out']:4}  {m['acc_out']:7.2%} {('%6.1f%%' % (100*m['acc_in'])) if m['acc_in'] is not None else '   -  '}  {m['cells']:4} ({(m['bad_cell_share'] or 0):.0%})")
