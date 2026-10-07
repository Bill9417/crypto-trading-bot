from sig import *
C = {k: D[k]["c"] for k in KEYS}
GEO = (20, 28, 40, 56, 80, 113, 160)
def ens2(c, lbs, ratios):
    return ens([donch_nan(c, n, max(5, int(round(n * r)))) for n in lbs for r in ratios])
for ratios in ((0.25, 0.5), (0.3, 0.4, 0.5)):
    g = {k: ens2(C[k], GEO, ratios) for k in KEYS}
    for tv in (0.3, 0.4, 0.5):
        W = finalize({k: size(g[k], C[k], tv=tv, hl=20) for k in KEYS})
        evaluate(W, f"A2 GEO x r{ratios} tv{tv}")
