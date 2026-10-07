from sig import *
import pandas as pd
C = {k: D[k]["c"] for k in KEYS}
def run(S_, label, tv=0.4, hl=20, cap=1.0):
    W = finalize({k: size(S_[k], C[k], tv=tv, hl=hl, cap=cap) for k in KEYS})
    return evaluate(W, label)

base = {k: ens_donch(C[k]) for k in KEYS}
print("--- per-asset cap 0.5 (S9-like split) vs 1.0")
run(base, "ENSd.4 tv0.4 cap0.5", cap=0.5)
run(base, "ENSd.4 tv0.6 cap0.5", tv=0.6, cap=0.5)

print("--- continuous vol-normalised momentum ensemble")
def zmom(c, L, hl=20):
    lc = np.log(c)
    sd = np.sqrt(pd.Series(np.diff(lc, prepend=np.nan) ** 2).ewm(halflife=hl, min_periods=20).mean().to_numpy())
    z = np.full(len(c), np.nan)
    z[L:] = (lc[L:] - lc[:-L]) / (sd[L:] * np.sqrt(L))
    return z
for scale in (0.5, 1.0):
    S_ = {k: ens([np.where(np.isnan(z := zmom(C[k], L)), np.nan, np.clip(z / scale, 0, 1)) for L in (20, 40, 60, 90, 120, 150)]) for k in KEYS}
    run(S_, f"zmom clip(z/{scale},0,1) 20..150")

print("--- chandelier exit added to Donchian 55 entry")
def donch_chand(c, h, l, n_in, n_out, m):
    a = ind.atr(h, l, c, 14)
    hi = roll_max_prior(c, n_in); lo = roll_min_prior(c, n_out)
    s = np.zeros(len(c)); on = False; peak = 0
    for i in range(len(c)):
        if not on:
            if not np.isnan(hi[i]) and c[i] > hi[i] and not np.isnan(a[i]):
                on = True; peak = c[i]
        else:
            peak = max(peak, c[i])
            if c[i] < lo[i] or c[i] < peak - m * a[i]:
                on = False
        s[i] = on
    return s
for m in (3.0, 4.0, 6.0):
    S_ = {k: donch_chand(C[k], D[k]["h"], D[k]["l"], 55, 20, m) for k in KEYS}
    run(S_, f"d55/20 + chandelier {m}ATR")
