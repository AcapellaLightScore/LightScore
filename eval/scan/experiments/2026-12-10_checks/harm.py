import sys, collections
sys.path.insert(0,"<SCRATCH>/chk")
from common import *
from scaneval import events
def notes_by_part(sc):
    """part -> list of (measure, onset, end, dia)"""
    out=[]
    for p in sc.parts:
        L=[]
        for m in p.measures:
            for n in m.pitched():
                if n.grace: continue
                L.append((m.number, n.offset, n.offset+n.duration, dia(n.spelling)))
        out.append(L)
    return out
def unit_scores(sc):
    P=notes_by_part(sc); n=len(P)
    bym=[collections.defaultdict(list) for _ in P]
    for i,L in enumerate(P):
        for x in L: bym[i][x[0]].append(x)
    res={}
    for i in range(n):
        for s in range(len(STARTS)):
            cnt={-1:0,0:0,1:0}; pairs=0
            for (mn,on,en,d) in P[i]:
                if system_of(mn)!=s: continue
                for j in range(n):
                    if j==i: continue
                    for (_,on2,en2,d2) in bym[j][mn]:
                        if on2<=on<en2 or on<=on2<en:
                            pairs+=1
                            for sh in cnt:
                                if (d+sh-d2)%7 in (1,6): cnt[sh]+=1
            res[(i,s)]=(pairs,cnt)
    return res
allrows=[]
for tag,(xml,err) in runs().items():
    sc=events.extract(xml); names=[p.name for p in sc.parts]
    T=truth(err,names); U=unit_scores(sc)
    for k,(pairs,c) in U.items():
        if pairs<8: continue
        gain=(c[0]-min(c[-1],c[1]))/pairs
        allrows.append((gain, shifted(T.get(k,[])), len(T.get(k,[])), tag, k, pairs, c))
allrows.sort(key=lambda r:-r[0])
pos=sum(r[1] for r in allrows); errs=sum(r[2] for r in allrows if r[1])
print("units",len(allrows),"truly shifted",pos)
for thr in (0.25,0.15,0.10,0.05,0.0):
    fl=[r for r in allrows if r[0]>thr]
    print(f"gain>{thr}: flagged {len(fl)} ({len(fl)/len(allrows):.0%}), caught {sum(r[1] for r in fl)}/{pos} shifted units")
print("top 25:")
for r in allrows[:25]: print(f"  {r[0]:.2f} shifted={r[1]} errs={r[2]} {r[3]} part{r[4][0]} sys{r[4][1]} pairs={r[5]} {dict(r[6])}")
print("shifted units and their gain:")
for r in allrows:
    if r[1]: print(f"  {r[0]:.2f} errs={r[2]} {r[3]} part{r[4][0]} sys{r[4][1]} {dict(r[6])}")
