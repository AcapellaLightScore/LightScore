import json,re,copy,traceback
from pathlib import Path
from types import SimpleNamespace
from scaneval import events, evaluate, marking
from scaneval.runners.harness import Unit, _stabilize_keys, _fix_rhythm_scale, _uncertain, _uncertain_spots, HarnessRunner
IMG=("image/jpeg",b"")
def U(p,i,t,first=None,last=None): return Unit(p,i,IMG,first=first,last=last,text=t)

print("--- A: key change in last two systems")
us=[U(1,i,f"m{i+1} key={k} | S: F4/1") for i,k in enumerate([0,0,0,3,3])]
print(_stabilize_keys(us,0), [u.text.split('|')[0] for u in us])

print("--- B: chilly layout, p4s4 misses the in-system change at m64")
us=[U(4,3,"m61 key=0 | S: F4/1\nm64 | S: F4/1"),U(5,0,"m65 key=-4 | S: F4/1\nm68 key=3 | S: F4/1"),U(5,1,"m69 key=3 | S: F4/1\nm72 key=0 | S: F4/1"),U(5,2,"m73 key=0 | S: F4/1")]
print(_stabilize_keys(us,0)); print(us[1].text)

print("--- C: rhythm scale with one unparseable duration")
for bad in ["C4/3","C4/8x","C4/0","C4/5."]:
    u=U(1,0,f"m5 | S: C4/2\nm6 | S: C4/4 C4/4\nm7 | S: C4/2\nm8 | S: D4/4 D4/4\nm9 | S: {bad} C4/4")
    try: print(bad,_fix_rhythm_scale([u],"4/4"), u.text.splitlines()[-1])
    except Exception as e: print(bad,"CRASH",repr(e))
print("--- C2: scale 1/2 of small values")
for tok in ["C4/64 C4/64","C4/8t C4/8t C4/8t","C4/16.. C4/32"]:
    u=U(1,0,f"m5 | S: C4/1 C4/1\nm6 | S: C4/1 C4/1\nm7 | S: C4/1 C4/1\nm8 | S: C4/1 C4/1\nm9 | S: C4/1 {tok}")
    try: print(tok,_fix_rhythm_scale([u],"4/4"), u.text.splitlines()[-1])
    except Exception as e: print(tok,"CRASH",repr(e))

print("--- D: first line without pipe")
for fn,name in [(lambda: _stabilize_keys([U(1,0,"m1 key=3")],0),"stab"),(lambda: HarnessRunner._merge("PARTS: S=S",[U(1,0,"m1 key=3")],"4/4"),"merge")]:
    try: print(name, fn())
    except Exception as e: print(name,"CRASH",repr(e))

print("--- E: empty not-normal unit")
u=U(1,0,"",first=5,last=8); u.normal={"ok":False,"traced":0}
print(_uncertain([u],[]), _uncertain_spots([u],[]))
