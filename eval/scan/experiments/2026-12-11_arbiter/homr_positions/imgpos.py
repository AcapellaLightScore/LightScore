import re, sys, collections
from scaneval import homr
def notes(xml):
    t = open(xml).read()
    out = []
    for pm in re.finditer(r'<part id="([^"]+)">(.*?)</part>', t, re.S):
        for mm in re.finditer(r'<measure number="(\d+)">(.*?)</measure>', pm.group(2), re.S):
            for nm in re.finditer(r"<note[^>]*>(.*?)</note>", mm.group(2), re.S):
                b = nm.group(1)
                pos = re.search(r"imgpos: (-?\d+), (-?\d+)", b)
                st = re.search(r"<staff>(\d+)", b)
                p = re.search(r"<step>(\w)</step>(?:<alter>[^<]*</alter>)?<octave>(\d)", b)
                out.append((pm.group(1), int(mm.group(1)), int(st.group(1)) if st else 0, "rest" if "<rest" in b else p.group(1)+p.group(2),
                            "chord" in b, "grace" in b, (int(pos.group(1)), int(pos.group(2))) if pos else None))
    return out
if __name__ == "__main__":
    base = sys.argv[1]
    ns = notes(base + ".musicxml")
    c = collections.Counter((n[0], n[2]) for n in ns)
    print("parts/staffs:", dict(c), "measures:", max(n[1] for n in ns), "no pos:", sum(n[6] is None for n in ns), "rests no pos:", sum(n[6] is None and n[3]=="rest" for n in ns), "of", len(ns))
    st = homr.parse_log(open(base + ".homr.log").read())
    print("log staves:", [(s.clef, len(s.measures), sum(len(m) for m in s.measures)) for s in st])
    for n in ns[:12]: print(n)
