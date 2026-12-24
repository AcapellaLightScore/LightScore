import collections, re, sys
from pathlib import Path
from scaneval import events
for f in sorted(Path("benchmark/gt").glob("*.musicxml")):
    try: s=events.extract(f)
    except Exception as e: print(f.stem,"ERR",e); continue
    names=[p.name for p in s.parts]
    dupn=[n for n,c in collections.Counter(names).items() if c>1]
    p0=s.parts[0]
    nums=[m.number for m in p0.measures]
    dupm=[n for n,c in collections.Counter(nums).items() if c>1]
    nonint=[n for n in nums if not re.fullmatch(r"\d+",str(n))]
    keys=[(m.number,m.key_sig) for m in p0.measures if m.key_sig is not None]
    print(f.stem, names, "dupnames",dupn, "first",nums[:2],"last",nums[-1],"n",len(nums),"dupnum",dupm[:5],"nonint",nonint[:5],"keys",keys[:8])
