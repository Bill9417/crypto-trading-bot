"""Final-shape candidates: 7-day average of daily rank books; renormalized; membership-masked."""
import sys
sys.path.insert(0, ".")
import numpy as np
import panel, lib
from arena import data

D = data.load_all()
P = panel.Panel(D)
N = 0
def ev(lbl, Wp):
    global N; N += 1
    return panel.evaluate(P, Wp, label=lbl)
def smooth_book(sig, k=7, renorm=False, strict=False):
    R = lib.rank_weight(P, sig, every=1)           # daily rank book, gross 1
    W = np.zeros_like(R)
    for i in range(P.T):
        W[i] = R[max(0, i - k + 1):i + 1].mean(0)
    if strict:
        W = np.where(P.mem, W, 0.0)
    if renorm:
        for i in range(P.T):
            pos, neg = W[i].clip(min=0), (-W[i]).clip(min=0)
            if pos.sum() > 0 and neg.sum() > 0:
                W[i] = 0.5 * pos / pos.sum() - 0.5 * neg / neg.sum()
            else:
                W[i] = 0
    return W
for lb in (5, 7, 10):
    f = lib.roll_mean(P.fund, lb, lb // 2 + 1)
    ev(f"avg7 lb{lb}", smooth_book(-f))
    ev(f"avg7 lb{lb} renorm", smooth_book(-f, renorm=True))
    ev(f"avg7 lb{lb} strict+renorm", smooth_book(-f, renorm=True, strict=True))
f = lib.roll_mean(P.fund, 7, 4)
for k in (3, 5, 10, 14):
    ev(f"avg{k} lb7 strict+renorm", smooth_book(-f, k=k, renorm=True, strict=True))
print("variants", N)
