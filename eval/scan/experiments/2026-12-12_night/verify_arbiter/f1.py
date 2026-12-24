import json, glob, re, collections
from pathlib import Path
from scaneval import homr, arbiter
w = Path(glob.glob("runs/2026-12-11_chilly-v10/work/*")[0])
d = json.load(open(w/"homr/disputes.json"))
print(len(d), collections.Counter((x['part'], x['clef'], x['octave']) for x in d))
x = next(x for x in d if x['unit']=='p2s3' and x['measure']==28 and x['part']=='T')
print(x['clef'], x['octave'], [[arbiter._name(n) for n in e] for e in x['llm']], [[arbiter._name(n) for n in e] for e in x['homr']], x['verdict'], x['extra'])
# homr log vs its xml for the tenor staff
log = (w/"homr/p2s3.homr.log").read_text()
toks = homr.parse_tokens(log)
print([t for t in toks[x['staff_index']] if 'clef' in t or 'note' in t][:12])
xml = (w/"homr/p2s3.musicxml").read_text()
parts = re.findall(r'<part id="[^"]+">(.*?)</part>', xml, re.S)
p = parts[x['staff_index']]
print(re.findall(r'<clef>.*?</clef>', p, re.S)[:1])
print(re.findall(r'<step>(.)</step>\s*(?:<alter>[^<]*</alter>\s*)?<octave>(\d)</octave>', p)[:10])
# LLM text
log2 = json.load(open(w/"log.json"))
u = next(u for u in log2['units'] if u['unit']=='p2s3')
print([l for l in u['text'].splitlines() if l.startswith('m28')])
# labels as drawn
print("labels drawn:", [f"{s}{o+x['octave']}" for s,o in arbiter.LINES[x['clef']]])
