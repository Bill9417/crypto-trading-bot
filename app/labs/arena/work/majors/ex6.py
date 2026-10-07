from sig import *
C = {k: D[k]["c"] for k in KEYS}
GEO = (20, 28, 40, 56, 80, 113, 160)
rows = []
for ratio in (0.3, 0.4, 0.5):
    S_ = {k: ens_donch(C[k], GEO, ratio) for k in KEYS}
    for tv in (0.3, 0.4, 0.5):
        W = finalize({k: size(S_[k], C[k], tv=tv, hl=20) for k in KEYS})
        o = evaluate(W, f"GEO20..160 r{ratio} tv{tv}")
        rows.append((ratio, tv, o["full"]["sharpe"], o["h1"]["sharpe"], o["h2"]["sharpe"], o["full"]["mdd"]))
