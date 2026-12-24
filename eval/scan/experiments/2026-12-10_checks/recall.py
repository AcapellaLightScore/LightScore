exec(open("<SCRATCH>/chk/anchor2.py").read().split("def err_cells")[0])
sc=events.extract(f"{ROOT}/benchmark/gt/butterfly.musicxml"); P=pred_notes(sc)
tot=m0=det=0
for s,u in enumerate(units):
    if u is None: continue
    for i in range(6):
        pr=P.get((i,s),[]); 
        if not pr: continue
        pairs=align(pr,u[i]); tot+=len(pr); det+=len(u[i]); m0+=sum(d==0 for _,d in pairs)
print(f"GT notes in traced systems {tot}, detected blobs {det}, GT notes matched at correct position {m0} ({m0/tot:.0%})")
