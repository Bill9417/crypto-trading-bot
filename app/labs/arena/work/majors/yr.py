from sig import *
C = {k: D[k]["c"] for k in KEYS}
GEO = (20, 28, 40, 56, 80, 113, 160)
cands = {
 "S9": baselines.s9(D),
 "S9 vt0.4": finalize({k: size(donch(C[k],55,20), C[k], tv=0.4, hl=20) for k in KEYS}),
 "GEO r0.4 tv0.4": finalize({k: size(ens_donch(C[k], GEO, 0.4), C[k], tv=0.4, hl=20) for k in KEYS}),
 "GEO r0.4 fixed0.5": {k: 0.5*ens_donch(C[k], GEO, 0.4) for k in KEYS},
 "hold": baselines.hold_majors(D),
}
for n, W in cands.items():
    res = engine.run(W, D)
    s = engine.stats(res, None, END)
    turn = sum(np.abs(np.diff(W[k], prepend=0)).sum() for k in W) / (len(res['ret'])/365)
    print(f"{n:20}", " ".join(f"{y[2:]}:{v:+5.0f}%" for y, v in s["years"].items()), f" turnover/yr {turn:.1f}x  cost/yr ~{turn*0.15:.1f}%")
