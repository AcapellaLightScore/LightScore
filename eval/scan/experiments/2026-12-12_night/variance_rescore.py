"""Score the page-subset runs page by page: each kept page is compared with the ground truth cut to
the measures that page has in a full run (2026-12-12_v14, I Sing: 2026-12-12_isys-new). Free.
Usage: variance_rescore.py <run id> [<run id> ...]"""
import sys, json, re, glob
from pathlib import Path
import music21 as m21
from scaneval import evaluate, scoretext

ROOT = Path(__file__).resolve().parents[2]
SEL = json.load(open(Path(__file__).with_name("variance_pages.json")))
TMP = Path("<SCRATCH>/var"); TMP.mkdir(parents=True, exist_ok=True)
num = lambda x: int(re.match(r"\d+", str(x)).group())


def page_ranges(pid):
    ref = "2026-12-12_isys-new" if pid == "i-sing-you-sing" else "2026-12-12_v14"
    L = json.load(open(glob.glob(str(ROOT / f"runs/{ref}/work/{pid}__photo__*/log.json"))[0]))
    out = {}
    for u in L["units"]:
        pg = int(re.match(r"p(\d+)s", u["unit"]).group(1))
        ms = [int(x) for x in re.findall(r"^m(\d+)", u["text"], re.M)]
        if ms:
            a, b = out.get(pg, (10 ** 9, 0)); out[pg] = (min(a, min(ms)), max(b, max(ms)))
    return out


def cut_gt(pid, lo, hi, dst):
    """GT with only the measures lo..hi; returns (path, time signature in effect at lo)."""
    s = m21.converter.parse(ROOT / f"benchmark/gt/{pid}.musicxml")
    ts_at = None
    for p in s.parts:
        ms = list(p.getElementsByClass("Measure"))
        first = next((m for m in ms if lo <= num(m.number) <= hi), None)
        ks = ts = None
        for m in ms:
            if first is not None and num(m.number) > num(first.number): break
            ks = m.keySignature or ks; ts = m.timeSignature or ts
        for m in ms:
            if not (lo <= num(m.number) <= hi): p.remove(m)
        if first is not None:
            if first.keySignature is None and ks is not None: first.insert(0, m21.key.KeySignature(ks.sharps))
            if first.timeSignature is None and ts is not None: first.insert(0, m21.meter.TimeSignature(ts.ratioString))
        ts_at = ts_at or ts
    s.write("musicxml", fp=str(dst))
    return dst, ts_at


def score_page(pid, tag, head, lines, lo, hi, pad):
    """(errors, notes) of one page against GT measures lo-pad..hi+pad, counted between the first
    and the last GT measure the page was aligned to."""
    g, ts = cut_gt(pid, lo - pad, hi + pad, TMP / f"{tag}_gt{pad}.musicxml")
    lines = list(lines)
    if ts is not None and "time=" not in lines[0].split("|")[0]:
        lines[0] = lines[0].replace(" |", f" time={ts.ratioString} |", 1)
    x = TMP / f"{tag}_pred.musicxml"
    scoretext.to_musicxml(head + "\n" + "\n".join(lines) + "\n", x, pitch_mode="written")
    r = evaluate.evaluate_files(g, x)
    cov = {}
    for gi, (pj, pairs) in r.alignment.items():
        al = [num(a) for a, b in pairs if a is not None and b is not None]
        cov[gi] = set(range(min(al), max(al) + 1)) if al else set()
    notes = sum(len(m.pitched()) for gi, part in enumerate(r.gt_ev.parts) for m in part.measures if num(m.number) in cov.get(gi, ()))
    errs = 0
    for er in r.errors:
        c = cov.get(er.part_index, set())
        if er.kind in ("pitch", "duration", "missing", "extra"):
            errs += er.gt_measure is None or num(er.gt_measure) in c
        elif er.kind == "measure_missing" and num(er.gt_measure) in c:
            errs += int(re.match(r"\d+", er.gt).group())
        elif er.kind == "measure_extra":
            errs += int(re.match(r"\d+", er.pred).group())
    return errs, notes


rows = {}
for run in sys.argv[1:]:
    for W in sorted(glob.glob(str(ROOT / f"runs/{run}/work/*__photo__pages"))):
        W = Path(W); pid = W.name.split("__")[0]
        if not (W / "log.json").exists(): continue
        L = json.load(open(W / "log.json")); head = (W / "scoretext.txt").read_text().splitlines()[0]
        want = sorted({SEL[pid]["critical"], SEL[pid]["random"]} - {None}); rng = page_ranges(pid)
        # A page from the middle of a piece may be in another key than the piece's beginning. The
        # harness distrusts a key that differs from the start key (_stabilize_keys) and set it back:
        # an artefact of running single pages. Put the key that was read back.
        read = {}
        for f in L.get("fixes", []):
            km = re.match(r"(p\d+s\d+): key=(-?\d+) read, kept key=(-?\d+)", f)
            if km: read[km.group(1)] = (km.group(2), km.group(3))
        key = None; texts = {}
        for u in L["units"]:
            ul = [ln for ln in u["text"].splitlines() if re.match(r"m\d", ln)]
            if not ul: continue
            hd = ul[0].split("|")[0]
            km = re.search(r"key=(-?\d+)", hd)
            if u["unit"] in read:
                key = int(read[u["unit"]][0])
                ul[0] = (re.sub(r"key=-?\d+", f"key={key}", ul[0], count=1) if km else ul[0].replace(" |", f" key={key} |", 1))
            elif km:
                key = int(km.group(1))
            elif key is not None:
                ul[0] = ul[0].replace(" |", f" key={key} |", 1)  # the key in effect, stated for a page read on its own
            for ln in ul[1:]:
                k2 = re.search(r"key=(-?\d+)", ln.split("|")[0])
                key = int(k2.group(1)) if k2 else key
            texts[u["unit"]] = ul
        e = n = 0; detail = []
        for k, pg in enumerate(want, start=1):
            lines = [ln for lab, ul in texts.items() if lab.startswith(f"p{k}s") for ln in ul]
            if not lines or pg not in rng:
                detail.append((pg, None, 0, 0)); continue
            lo, hi = rng[pg]
            # the full run's numbering can be off by a measure, so a wider window is tried too
            pe, pn = min((score_page(pid, f"{run}_{pid}_{pg}", head, lines, lo, hi, pad) for pad in (0, 2)), key=lambda t: t[0])
            e += pe; n += pn; detail.append((pg, f"m{lo}-{hi}", pe, pn))
        rows.setdefault(pid, {})[run] = (e, n, detail, sorted(read))
runs = sys.argv[1:]
T = {r: [0, 0] for r in runs}
for pid in sorted(rows, key=lambda p: -sum(v[0] for v in rows[p].values())):
    cells = []
    for r in runs:
        e, n, d, rd = rows[pid].get(r, (None, 0, [], []))
        if n: T[r][0] += e; T[r][1] += n
        cells.append(f"{e}/{n} " + " ".join(f"[S.{x[0]} {x[1]}: {x[2]}]" for x in d) + (f" keys restored {rd}" if rd else ""))
    print(f"{pid:28} " + "  ||  ".join(cells))
for r in runs: print(r, T[r], f"{100 * (1 - T[r][0] / T[r][1]):.2f}%")
json.dump({p: {r: {"errors": v[0], "notes": v[1], "pages": v[2], "keys_restored": v[3]} for r, v in d.items()} for p, d in rows.items()},
          open(Path(__file__).with_name("variance_result.json"), "w"), indent=1)
