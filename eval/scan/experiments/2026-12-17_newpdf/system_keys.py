"""Free: the key signature of every system, as the LLM wrote it and as homr read it on the staves,
against the GT key at the system's first measure.
Usage (from eval/scan, SCANEVAL_DATA set): uv run python experiments/2026-12-17_newpdf/system_keys.py <run> ..."""
import collections, json, re, sys
from pathlib import Path

import music21

from scaneval import manifest

KEY = re.compile(r"key=(-?\d+)")


def gt_keys(pid):
    s = music21.converter.parse(str(manifest.ROOT / manifest.piece(pid)["ground_truth"]["normalized"]))
    out, k = {}, None
    for m in s.parts[0].getElementsByClass(music21.stream.Measure):
        ks = m.getElementsByClass(music21.key.KeySignature)
        if ks:
            k = ks[0].sharps
        n = re.match(r"\d+", str(m.number))
        if n and int(n.group()) not in out:
            out[int(n.group())] = k
    return out


tot = collections.Counter()
for run in sys.argv[1:]:
    for W in sorted((manifest.ROOT / "runs" / run / "work").glob("*__*__*")):
        pid, kind = W.name.split("__")[:2]
        if not (W / "log.json").exists():
            continue
        L = json.load(open(W / "log.json"))
        try:
            gk = gt_keys(pid)
        except Exception:  # noqa: BLE001
            continue
        key = (L.get("overview") or {}).get("key_fifths")
        for u in L["units"]:
            lines = [l for l in (u.get("text") or "").splitlines() if re.match(r"m\d", l)]
            if not lines:
                continue
            m = KEY.search(lines[0].split("|")[0])
            if m:
                key = int(m.group(1))
            first = int(re.match(r"m(\d+)", lines[0]).group(1))
            log = W / "homr" / f"{u['unit']}.homr.log"
            hk = collections.Counter()
            if log.exists():
                t = log.read_text()
                i = t.find("Writing XML [[")
                for staff in t[i:].split("newline") if i >= 0 else []:
                    f = re.search(r"keySignature_(-?\d+)", staff)
                    if f:
                        hk[int(f.group(1))] += 1
            g = gk.get(first)
            for l in lines[1:]:  # a key change inside the system: only the opening is compared
                pass
            if not hk or g is None:
                tot["no homr key / no gt"] += 1
                continue
            h, n = hk.most_common(1)[0]
            share = n / sum(hk.values())
            tot["systems"] += 1
            if h == key:
                tot["agree" + (" (both wrong)" if key != g else "")] += 1
                continue
            who = "llm" if key == g else "homr" if h == g else "neither"
            strong = share >= 0.7 and sum(hk.values()) >= 2
            tot[f"differ {'clear' if strong else 'weak'} majority: right={who}"] += 1
            if who != "llm" or strong:
                print(f"{run[:16]} {pid:20} {kind:5} {u['unit']:6} m{first:<4} llm {key} homr {dict(hk)} gt {g} -> {who}")
for k, v in sorted(tot.items()):
    print(f"  {k:45} {v}")
