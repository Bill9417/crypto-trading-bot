from sig import *
print("--- vol halflife sweep")
for sn, sf in {"d55/20": lambda c: donch(c, 55, 20), "ENSd.4": lambda c: ens_donch(c)}.items():
    S_ = {k: sf(D[k]["c"]) for k in KEYS}
    for hl in (7, 14, 30, 60):
        W = finalize({k: size(S_[k], D[k]["c"], tv=0.4, hl=hl) for k in KEYS})
        evaluate(W, f"{sn} tv0.4 hl{hl}")
print("--- ensemble span/ratio at tv0.4 hl20")
for lbs in ((10, 15, 20, 30, 40, 55, 70, 100), (20, 30, 40, 55, 70, 90, 120, 150), (30, 40, 55, 70, 90, 120, 150, 200), (20, 40, 80, 160)):
    for ratio in (0.3, 0.4, 0.5):
        S_ = {k: ens_donch(D[k]["c"], lbs, ratio) for k in KEYS}
        W = finalize({k: size(S_[k], D[k]["c"], tv=0.4, hl=20) for k in KEYS})
        evaluate(W, f"ENSd {lbs[0]}..{lbs[-1]}/{len(lbs)} r{ratio}")
