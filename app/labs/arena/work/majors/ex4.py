from sig import *
C = {k: D[k]["c"] for k in KEYS}
def run(S_, label, tv=0.4, hl=20):
    W = finalize({k: size(S_[k], C[k], tv=tv, hl=hl) for k in KEYS})
    return evaluate(W, label)

base = {k: ens_donch(C[k]) for k in KEYS}
print("--- regime filters on ENSd.4 (20..150) tv0.4")
for L in (100, 200):
    f = {k: np.nan_to_num((C[k] > ind.sma(C[k], L)).astype(float)) for k in KEYS}
    run({k: base[k] * f[k] for k in KEYS}, f"ENSd.4 & close>sma{L}")
# BTC regime gates ETH
fb = (C["spot:BTC"] > ind.sma(C["spot:BTC"], 200)).astype(float)
run({"spot:BTC": base["spot:BTC"], "spot:ETH": base["spot:ETH"] * fb}, "ENSd.4, ETH gated by BTC>sma200")
# shared signal: average of both assets' ensembles drives both
avg = 0.5 * (base["spot:BTC"] + base["spot:ETH"])
run({k: avg for k in KEYS}, "ENSd.4 shared avg signal")
run({k: np.minimum(base[k], base["spot:BTC"]) for k in KEYS}, "ENSd.4 min(own, BTC)")
print("--- mixed signal families")
sma_e = {k: ens([above_sma(C[k], L) for L in (20, 40, 60, 90, 120, 150)]) for k in KEYS}
ts_e = {k: ens([tsmom(C[k], L) for L in (20, 40, 60, 90, 120, 150)]) for k in KEYS}
run({k: (base[k] + sma_e[k]) / 2 for k in KEYS}, "mix donch+sma")
run({k: (base[k] + sma_e[k] + ts_e[k]) / 3 for k in KEYS}, "mix donch+sma+tsmom")
run({k: base[k] * sma_e[k] for k in KEYS}, "donch x sma (product)")
