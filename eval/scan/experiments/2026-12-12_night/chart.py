"""Overview chart for BERICHT.md from runs/results.jsonl and final_runs.json."""
import json, matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
rows = [json.loads(l) for l in open("runs/results.jsonl")]
F = json.load(open("experiments/2026-12-12_night/final_runs.json"))
def get(kind, p):
    rid = F[kind][p][0]; tag = ":medium+" if kind == "medium" else ":none+"
    return [r for r in rows if r["run_id"] == rid and r["piece"] == p and tag in r["method"] and not r["error"]][-1]
ps = sorted(F["none"], key=lambda p: F["none"][p][1])
fig, ax = plt.subplots(1, 3, figsize=(17, 5.2), gridspec_kw={"width_ratios": [1.0, 1.5, 1.0]})
steps = ["Start\n11.12. abends", "2 Stufen\n(v10)", "Wellen\n(v5)", "Falten\n(v6)", "v6 ohne\nDenkschritt"]
acc = [76.3, 93.3, 96.8, 99.55, 99.64]
ax[0].bar(steps, acc, color=["#b0b7c3", "#8fa6c9", "#5b84c4", "#1f5fbf", "#16a05a"])
for i, v in enumerate(acc): ax[0].text(i, v + 0.6, f"{v:.1f} %".replace(".", ","), ha="center", fontsize=10)
ax[0].set_ylim(70, 103); ax[0].set_title("Chilly (Fotos): Notengenauigkeit"); ax[0].tick_params(axis="x", labelsize=9)
y = list(range(len(ps)))
am = [100 * get("medium", p)["metrics"]["note_accuracy"] for p in ps]; an = [100 * get("none", p)["metrics"]["note_accuracy"] for p in ps]
ax[1].barh([i + 0.2 for i in y], am, height=0.38, color="#1f5fbf", label="Denkaufwand mittel")
ax[1].barh([i - 0.2 for i in y], an, height=0.38, color="#16a05a", label="ohne Denkschritt")
ax[1].axvline(99, color="gray", ls="--", lw=1); ax[1].text(99.03, len(ps) - 0.4, "Ziel 99 %", fontsize=9, color="gray")
ax[1].set_yticks(y); ax[1].set_yticklabels(ps); ax[1].set_xlim(85, 100.5)
ax[1].set_title("13 Stücke (Fotos): Notengenauigkeit in %, je ein Lauf"); ax[1].legend(loc="lower right", fontsize=9)
cm = [100 * get("medium", p)["cost_usd"] / get("medium", p)["extra"]["units"] for p in ps]
cn = [100 * get("none", p)["cost_usd"] / get("none", p)["extra"]["units"] for p in ps]
ax[2].barh([i + 0.2 for i in y], cm, height=0.38, color="#1f5fbf"); ax[2].barh([i - 0.2 for i in y], cn, height=0.38, color="#16a05a")
ax[2].axvline(1.33, color="gray", ls="--", lw=1); ax[2].text(1.36, len(ps) - 0.4, "Ziel ≈ 1,3 ct", fontsize=9, color="gray")
ax[2].set_yticks(y); ax[2].set_yticklabels([]); ax[2].set_title("Kosten in Cent pro System")
for a in ax: a.spines[["top", "right"]].set_visible(False)
plt.tight_layout(); plt.savefig("experiments/2026-12-12_night/uebersicht.png", dpi=120)
