import json,re,copy,glob,dataclasses
def bump(m):
    m.notes=[n if n.is_rest else dataclasses.replace(n,midi=n.midi+2) for n in m.notes]
from pathlib import Path
from scaneval import events, evaluate, marking
def run(gt,pred,spots,tag):
    r=evaluate.compare(gt,pred)
    m=marking.marked_metrics(gt,pred,r,spots)
    print(tag,"note_errors",r.counts.note_errors,"marking errs",m["errors_marked"],"+",m["errors_unmarked"],"notes",m["notes_marked"],m["notes_unmarked"],"acc_unmarked",m["accuracy_unmarked"],"acc_marked",m["accuracy_marked"],"true overall",1-r.counts.note_errors/r.counts.gt_notes)
    return r,m
# 1. real run with dropped measures
gt=events.extract("benchmark/gt/butterfly.musicxml")
p=glob.glob("runs/2026-12-10_photos-a/butterfly__photo__*.musicxml")
for f in p:
    pred=events.extract(f); run(gt,pred,[],"butterfly photos-a "+f[-40:])
gt=events.extract("benchmark/gt/i-sing-you-sing.musicxml")
for f in glob.glob("runs/2026-12-10_isys/i-sing*__photo__*.musicxml"):
    run(gt,events.extract(f),[],"isys")
# 2. synthetic: prediction lacks measures 10-13 entirely
gt=events.extract("benchmark/gt/nachtigall.musicxml")
pred=copy.deepcopy(gt)
for pt in pred.parts: pt.measures=[m for m in pt.measures if not 10<=int(m.number)<=13]
run(gt,pred,[],"nachtigall minus m10-13")
# 2b whole part missing
pred=copy.deepcopy(gt); pred.parts=pred.parts[:3]
run(gt,pred,[],"nachtigall minus Bass part")
# 3. duplicate part names
gt=events.extract("benchmark/gt/sandman.musicxml")
pred=copy.deepcopy(gt)
n=[x for x in pred.parts[0].measures[19].notes if not x.is_rest]
print("sandman part names",[p.name for p in gt.parts], "m", pred.parts[0].measures[19].number, len(n))
bump(pred.parts[0].measures[19])
num=int(pred.parts[0].measures[19].number)
r,m=run(gt,pred,[{"first":num,"last":num,"part":0}],"sandman: errors in Tenor(1), spot on pred part 0")
r,m=run(gt,pred,[{"first":num,"last":num,"part":1}],"sandman: errors in Tenor(1), spot on pred part 1 (wrong part)")
# 4. numbering offset: pred numbered +1 (GT pickup = measure 0)
gt=events.extract("benchmark/gt/wie-kann-es-sein.musicxml")
pred=copy.deepcopy(gt)
for pt in pred.parts:
    for m_ in pt.measures: m_.number=str(int(m_.number)+1)
bump(pred.parts[0].measures[20])
pn=int(pred.parts[0].measures[20].number)
print("pred number",pn,"gt number",gt.parts[0].measures[20].number, "pitched",len(gt.parts[0].measures[20].pitched()))
run(gt,pred,[{"first":pn,"last":pn,"part":0}],"wie-kann: spot on the pred measure with the errors")
