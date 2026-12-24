import sys, json, collections
sys.path.insert(0,"<SCRATCH>/chk")
from common import *
import numpy as np, cv2, music21 as m21
from PIL import Image
from scaneval import staffwarp as sw, events
ROOT="<SCANEVAL_DATA>"
LOC=json.load(open(f"{ROOT}/runs/2026-12-10_photos-b/work/butterfly__photo/log.json"))["located"]
SP=sw.SPACE; MID=sw.ABOVE*SP
def heads(strip):
    b=cv2.adaptiveThreshold(strip,255,cv2.ADAPTIVE_THRESH_MEAN_C,cv2.THRESH_BINARY_INV,51,15)
    b=cv2.morphologyEx(b,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(int(.75*SP),int(.6*SP))))
    n,lab,st,cen=cv2.connectedComponentsWithStats(b)
    out=[]
    for i in range(1,n):
        x,y,w,h,a=st[i]
        if .8*SP<=w<=1.9*SP and .7*SP<=h<=1.4*SP and a>.55*w*h:
            out.append((cen[i][0], int(round((MID-cen[i][1])/(SP/2)))))
        elif .8*SP<=w<=1.9*SP and 1.4*SP<h<=3.2*SP:  # stacked chord: take both ends
            out.append((cen[i][0], int(round((MID-(y+SP*0.5))/(SP/2)))))
            out.append((cen[i][0]+0.1, int(round((MID-(y+h-SP*0.5))/(SP/2)))))
    out.sort(); return [p for _,p in out]
def lcs(a,b):
    if not a or not b: return 0
    prev=[0]*(len(b)+1)
    for x in a:
        cur=[0]
        for j,y in enumerate(b): cur.append(prev[j]+1 if x==y else max(prev[j+1],cur[j]))
        prev=cur
    return prev[-1]
# system -> list of 6 detected-position sequences (or None)
units=[]
for pi,regs in enumerate(LOC):
    g=np.asarray(Image.open(f"{ROOT}/benchmark/cache/butterfly__photo__prep-v2/page-{pi+1:03d}.png").convert("L"))
    for r in regs:
        w=g.shape[1]; reg=np.ascontiguousarray(g[:,int(r["left"]*w):int(round(r["right"]*w))])
        staves,_=sw.trace_staves(reg); h=reg.shape[0]
        for s in r["systems"]:
            t,b=s["top"]*h,s["bottom"]*h; m=.25*(b-t)/6
            mine=sorted([st for st in staves if t-m<=float(np.median(st.ys))<=b+m], key=lambda st: float(np.median(st.ys)))
            units.append([heads(sw.rectify(reg,st)) for st in mine] if len(mine)==6 else None)
gt=m21.converter.parse(f"{ROOT}/benchmark/gt/butterfly.musicxml")
def clefconst(p):
    c=p.recurse().getElementsByClass(m21.clef.Clef)[0]
    base={"G":34,"F":22,"C":28}[c.sign]
    return base+7*(c.octaveChange or 0)
CONST=[clefconst(p) for p in gt.parts]
def pred_positions(sc):
    out=collections.defaultdict(list)  # (part,sys) -> positions in time order
    for i,p in enumerate(sc.parts):
        for mm in p.measures:
            for n in mm.pitched():
                out[(i,system_of(mm.number))].append(dia(n.spelling)-CONST[i])
    return out
def judge(seqs):
    res={}
    for s,u in enumerate(units):
        if u is None: continue
        for i in range(6):
            pr=seqs.get((i,s),[]); det=u[i]
            if len(pr)<4 or len(det)<4: continue
            sc={k:lcs([x+k for x in pr],det) for k in (-2,-1,0,1,2)}
            best=max(sc,key=sc.get)
            res[(i,s)]=(best,sc,len(pr),len(det))
    return res
print("systems with 6 traced staves:",sum(u is not None for u in units),"/",len(units))
G=judge(pred_positions(events.extract(f"{ROOT}/benchmark/gt/butterfly.musicxml")))
ok=sum(v[0]==0 and v[1][0]>max(v[1][-1],v[1][1]) for v in G.values())
print(f"GT self-check: {ok}/{len(G)} units clearly at shift 0; wrong:",[(k,v[0],v[1]) for k,v in G.items() if v[0]!=0][:8])
for tag,(xml,err) in runs().items():
    sc=events.extract(xml); names=[p.name for p in sc.parts]; T=truth(err,names)
    J=judge(pred_positions(sc))
    pos=[k for k in J if shifted(T.get(k,[]))]
    flag=[k for k,v in J.items() if v[0]!=0 and v[1][v[0]]>=v[1][0]+2]
    allpos=[k for k in T if shifted(T[k])]
    tp=[k for k in flag if k in pos]
    print(f"{tag}: judged {len(J)} units; shifted units {len(allpos)} (judgeable {len(pos)}); flagged {len(flag)}, of which truly shifted {len(tp)}; missed {[k for k in pos if k not in flag]}")
    for k in flag:
        if k not in pos: print("   false flag",k,J[k][0],J[k][1],"errs",T.get(k))

if __name__=="__main__" and len(sys.argv)>1:
    pass
