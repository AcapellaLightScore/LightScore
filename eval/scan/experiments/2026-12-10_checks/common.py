import json, glob, re, collections, bisect
from scaneval import events
STARTS=[1,7,13,19,25,31,39,46,53,59,66,74,82,89]; END=92
STEP={"C":0,"D":1,"E":2,"F":3,"G":4,"A":5,"B":6}
def dia(sp):
    m=re.match(r"([A-G])[#b\-]*(-?\d+)",sp); return STEP[m[1]]+7*int(m[2])
def system_of(m): return bisect.bisect_right(STARTS,int(m))-1
def runs():
    out={}
    for f in sorted(glob.glob("<SCANEVAL_DATA>/runs/2026-12-10_photos-*/butterfly__photo__*.musicxml")):
        tag=f.split("photos-")[1][0]+("W" if "warp" in f else "C")
        out[tag]=(f, f.replace(".musicxml",".errors.json"))
    return out
def truth(errfile, names):
    """per (part_index, system): list of pitch offsets (steps) of errors"""
    E=json.load(open(errfile)); t=collections.defaultdict(list)
    for e in E:
        if e["kind"]!="pitch": continue
        d=dia(e["pred"].split("@")[0])-dia(e["gt"].split("@")[0])
        t[(names.index(e["part"]), system_of(e["gt_measure"]))].append(d)
    return t
def shifted(lst):
    """unit truly shifted: >=3 errors with the same +-1 offset"""
    c=collections.Counter(d for d in lst if abs(d)==1)
    return bool(c) and c.most_common(1)[0][1]>=3
