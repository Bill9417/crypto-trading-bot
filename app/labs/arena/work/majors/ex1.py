from lab import *
import pandas as pd

def donch_nan(c, n_in, n_out):
    s = donch(c, n_in, n_out)
    s[:max(n_in, n_out)] = np.nan
    return s

def tsmom(c, L):
    s = np.full(len(c), np.nan)
    s[L:] = (c[L:] > c[:-L]).astype(float)
    return s

def above_sma(c, L):
    m = ind.sma(c, L)
    s = np.where(np.isnan(m), np.nan, (c > m).astype(float))
    return s

def ens(sigs):
    a = np.vstack(sigs)
    cnt = np.sum(~np.isnan(a), axis=0)
    with np.errstate(invalid="ignore"):
        m = np.nansum(a, axis=0) / np.maximum(cnt, 1)
    m[cnt == 0] = 0.0
    return m

def W_of(fn):
    return {k: 0.5 * fn(D[k]["c"]) for k in KEYS}

print("--- single Donchian grid (plateau context)")
for ni in (20, 40, 55, 80, 120):
    for no in (10, 20, 40):
        if no >= ni: continue
        evaluate(W_of(lambda c: donch(c, ni, no)), f"donch {ni}/{no}")

print("--- ensembles")
LB = (20, 30, 40, 55, 70, 90, 120, 150)
evaluate(W_of(lambda c: ens([donch_nan(c, n, max(5, n // 2)) for n in LB])), "ENS donch in/half 20..150")
evaluate(W_of(lambda c: ens([donch_nan(c, n, max(5, int(n * 0.4))) for n in LB])), "ENS donch in/0.4 20..150")
TL = (20, 40, 60, 90, 120, 180, 250)
evaluate(W_of(lambda c: ens([tsmom(c, L) for L in TL])), "ENS tsmom 20..250")
evaluate(W_of(lambda c: ens([tsmom(c, L) for L in (20, 40, 60, 90, 120)])), "ENS tsmom 20..120")
evaluate(W_of(lambda c: ens([above_sma(c, L) for L in TL])), "ENS >sma 20..250")
evaluate(W_of(lambda c: ens([above_sma(c, L) for L in (20, 40, 60, 90, 120)])), "ENS >sma 20..120")
