from lab import *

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
    return np.where(np.isnan(m), np.nan, (c > m).astype(float))

def ens(sigs):
    a = np.vstack(sigs)
    cnt = np.sum(~np.isnan(a), axis=0)
    m = np.nansum(a, axis=0) / np.maximum(cnt, 1)
    m[cnt == 0] = 0.0
    return m

LB = (20, 30, 40, 55, 70, 90, 120, 150)

def ens_donch(c, lbs=LB, ratio=0.4):
    return ens([donch_nan(c, n, max(5, int(round(n * ratio)))) for n in lbs])

def size(sig, c, tv=None, hl=20, budget=0.5, cap=1.0, band=0.0, volfn=None):
    """per-asset weight = sig * budget, or sig * min(cap, tv/vol) when tv given"""
    if tv is None:
        w = sig * budget
    else:
        v = ewm_vol(c, hl) if volfn is None else volfn(c)
        lev = np.where(np.isnan(v) | (v <= 0), 0.0, np.minimum(cap, tv / np.where(v > 0, v, 1)))
        w = sig * lev
    return w

def finalize(W, band=0.0):
    keys = list(W)
    tot = sum(np.abs(W[k]) for k in keys)
    sc = np.where(tot > 1.0, 1.0 / np.maximum(tot, 1e-12), 1.0)
    W = {k: W[k] * sc for k in keys}
    if band > 0:
        W = {k: banded(W[k], band) for k in keys}
        tot = sum(np.abs(W[k]) for k in keys)
        sc = np.where(tot > 1.0, 1.0 / np.maximum(tot, 1e-12), 1.0)
        W = {k: W[k] * sc for k in keys}
    return W
