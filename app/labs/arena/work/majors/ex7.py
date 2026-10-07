from sig import *
C = {k: D[k]["c"] for k in KEYS}
GEO = (20, 28, 40, 56, 80, 113, 160)
def run(S_, label, tv=0.4, hl=20):
    W = finalize({k: size(S_[k], C[k], tv=tv, hl=hl) for k in KEYS})
    return evaluate(W, label)
print("--- neighbours of GEO r0.4 tv0.4")
for lbs in ((10, 14, 20, 28, 40, 56, 80, 113), (28, 40, 56, 80, 113, 160, 226)):
    run({k: ens_donch(C[k], lbs, 0.4) for k in KEYS}, f"GEO {lbs[0]}..{lbs[-1]} r0.4")
g = {k: ens_donch(C[k], GEO, 0.4) for k in KEYS}
for hl in (10, 40):
    run(g, f"GEO20..160 r0.4 hl{hl}", hl=hl)
print("--- soft trend confirmation: donch-ens x sma-ens")
smaE = {k: ens([above_sma(C[k], L) for L in GEO]) for k in KEYS}
for r in (0.3, 0.4, 0.5):
    gg = {k: ens_donch(C[k], GEO, r) for k in KEYS}
    for tv in (0.4, 0.5):
        run({k: gg[k] * smaE[k] for k in KEYS}, f"GEO r{r} x smaGEO tv{tv}")
