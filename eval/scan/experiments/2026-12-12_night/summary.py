"""Table of runs from runs/results.jsonl. Usage: summary.py <run_id> [<run_id> ...]"""
import json, sys
rows = [json.loads(l) for l in open("runs/results.jsonl")]
tot = 0
for rid in sys.argv[1:]:
    for r in [r for r in rows if r["run_id"] == rid]:
        m = r["metrics"]; k = m.get("marking") or {}; x = r["extra"]; c = m["counts"]; tot += r["cost_usd"]
        ne = c["pitch"] + c["duration"] + c["missing"] + c["extra"]
        print(f"{r['piece']:28} acc {m['note_accuracy']:.4f} err {ne:4}/{c['gt_notes']:5} (p{c['pitch']} d{c['duration']} m{c['missing']} x{c['extra']}) | marked {k.get('marked_share', 0):.1%} outside {k.get('accuracy_unmarked') or 0:.4f} ({k.get('errors_unmarked')}) | units {x.get('units')} notnormal {x.get('units_not_normal')} | ${r['cost_usd']:.3f} = {100 * r['cost_usd'] / max(1, x.get('units') or 1):.1f} ct/system {r['latency_s']:.0f}s {(r['error'] or '')[:80]}")
print("total $", round(tot, 3))
