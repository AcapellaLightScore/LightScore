import sys
exec(open("<SCRATCH>/chk/anchor.py").read().split("print(\"systems with")[0])
def pred_notes(sc):
    out=collections.defaultdict(list)
    for i,p in enumerate(sc.parts):
        for mm in p.measures:
            for n in mm.pitched():
                out[(i,system_of(mm.number))].append((dia(n.spelling)-CONST[i], mm.number))
    return out
def align(pr, det):
    n,m=len(pr),len(det); S=np.zeros((n+1,m+1)); S[:,0]=-np.arange(n+1)*0.5; S[0,:]=-np.arange(m+1)*0.5
    B=np.zeros((n+1,m+1),int)
    for i in range(1,n+1):
        for j in range(1,m+1):
            d=det[j-1]-pr[i-1][0]
            sc=2 if d==0 else (1 if abs(d)==1 else -2)
            opts=(S[i-1,j-1]+sc, S[i-1,j]-0.5, S[i,j-1]-0.5)
            k=int(np.argmax(opts)); S[i,j]=opts[k]; B[i,j]=k
    i,j=n,m; pairs=[]
    while i>0 and j>0:
        k=B[i,j]
        if k==0: pairs.append((i-1,det[j-1]-pr[i-1][0])); i-=1; j-=1
        elif k==1: i-=1
        else: j-=1
    return pairs[::-1]
def flags(sc, run=3):
    P=pred_notes(sc); fl=set(); judged=set()
    for s,u in enumerate(units):
        if u is None: continue
        for i in range(6):
            pr=P.get((i,s),[])
            if len(pr)<3 or len(u[i])<3: continue
            judged.add((i,s))
            pairs=align(pr,u[i])
            # runs of same nonzero shift among consecutive aligned notes
            k=0
            while k<len(pairs):
                d=pairs[k][1]; e=k
                while e+1<len(pairs) and pairs[e+1][1]==d: e+=1
                if d!=0 and e-k+1>=run:
                    for q in range(k,e+1): fl.add((i,str(pr[pairs[q][0]][1])))
                k=e+1
    return fl, judged
def err_cells(errfile,names):
    E=json.load(open(errfile)); c=collections.Counter()
    for e in E:
        if e["kind"]=="pitch" and abs(dia(e["pred"].split("@")[0])-dia(e["gt"].split("@")[0]))==1:
            c[(names.index(e["part"]),e["gt_measure"])]+=1
    return c
for run in (2,3):
  print("min run",run)
  for tag,src in [("GT",None)]+list(runs().items()):
    xml=f"{ROOT}/benchmark/gt/butterfly.musicxml" if src is None else src[0]
    sc=events.extract(xml); names=[p.name for p in sc.parts]
    F,J=flags(sc,run)
    allcells={(i,m.number) for i,p in enumerate(sc.parts) for m in p.measures if (i,system_of(m.number)) in J and m.pitched()}
    if src is None:
        print(f"  GT: flagged {len(F)} of {len(allcells)} cells (all false)"); continue
    C=err_cells(src[1],names); Cj={k:v for k,v in C.items() if (k[0],system_of(k[1])) in J}
    caught=sum(v for k,v in Cj.items() if k in F); tot=sum(Cj.values())
    print(f"  {tag}: +-1 errors in judged systems {tot} (of {sum(C.values())}); caught {caught} ({caught/max(tot,1):.0%}); flagged cells {len(F)}/{len(allcells)}, false {len([k for k in F if k not in C])}")
