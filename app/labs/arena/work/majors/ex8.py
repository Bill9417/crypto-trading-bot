from sig import *
C = {k: D[k]["c"] for k in KEYS}
GEO = (20, 28, 40, 56, 80, 113, 160)
smaE = {k: ens([above_sma(C[k], L) for L in GEO]) for k in KEYS}
g = {k: ens_donch(C[k], GEO, 0.4) for k in KEYS}
for tv in (0.3, 0.5, 0.6):
    W = finalize({k: size(g[k] * smaE[k], C[k], tv=tv, hl=20) for k in KEYS})
    evaluate(W, f"B: GEO r0.4 x smaGEO tv{tv}")
print("--- per-asset: each coin alone (1.0 budget, vol target 0.4) vs its own 55/20 at 1.0")
for k in KEYS:
    evaluate({k: donch(C[k], 55, 20)}, f"{k} d55/20 full weight")
    evaluate({k: np.minimum(1, size(g[k], C[k], tv=0.4, hl=20))}, f"{k} A")
    evaluate({k: np.minimum(1, size(g[k]*smaE[k], C[k], tv=0.4, hl=20))}, f"{k} B")
print("--- sma ensemble alone x vol target (is the sma part doing the work?)")
W = finalize({k: size(smaE[k], C[k], tv=0.4, hl=20) for k in KEYS}); evaluate(W, "smaGEO alone tv0.4")
