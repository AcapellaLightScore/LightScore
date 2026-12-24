import sys, cv2, numpy as np
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from imgpos import notes
COL = [(0,0,255),(0,160,0),(255,0,0),(0,140,255),(200,0,200),(160,160,0)]
def draw(base, out):
    img = cv2.imread(base + ".jpg")
    for part, m, st, p, ch, gr, pos in notes(base + ".musicxml"):
        if pos is None: continue
        c = COL[(m-1) % len(COL)]
        if p == "rest": cv2.rectangle(img, (pos[0]-7,pos[1]-7), (pos[0]+7,pos[1]+7), c, 2)
        else: cv2.circle(img, pos, 9, c, 2)
        cv2.line(img, (pos[0], pos[1]-30), (pos[0], pos[1]-16), c, 2)
    cv2.imwrite(out, img)
if __name__ == "__main__":
    draw(sys.argv[1], sys.argv[2])
