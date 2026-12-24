import json, sys, collections
d = json.load(open(sys.argv[1])); R = d["rows"]; TN, TE = d["total_notes"], d["total_errors"]
print("notes", TN, "errors", TE)
def tab(key, rows):
    c = collections.defaultdict(lambda: [0, 0, 0, 0])
    for r in rows:
        k = key(r); c[k][0] += 1; c[k][1] += r["notes"]; c[k][2] += r["errors"]; c[k][3] += r["errors"] > 0
    for k in sorted(c, key=str):
        n = c[k]; print(f"  {str(k):38} cells {n[0]:4} notes {n[1]:5} ({n[1]/TN:5.1%}) errors {n[2]:4} ({n[2]/max(1,TE):5.1%}) bad cells {n[3]:3}  err/note {n[2]/max(1,n[1]):.3f}")
print("by sys_ok"); tab(lambda r: r["sys_ok"], R)
print("by sys_ok x status"); tab(lambda r: (r["sys_ok"], r["status"]), R)
print("agree x rhythm_same x regrouped"); tab(lambda r: (r["sys_ok"], r["status"], r.get("rhythm_same"), r.get("regrouped")), [r for r in R if r["status"] in ("agree","d_homr","d_llm")])
print("by unit"); tab(lambda r: (r["unit"], r["sys_ok"]), R)
print("by st_ok in not-normal"); tab(lambda r: (r.get("st_ok"),), [r for r in R if not r["sys_ok"]])
print("error kinds", collections.Counter(k for r in R for k, v in r["kinds"].items() for _ in range(v)))
