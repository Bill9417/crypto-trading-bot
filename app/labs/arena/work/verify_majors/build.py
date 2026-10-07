"""Parametrised rebuild of majors_final pieces, for ablations / neighbours."""
from common import *


def score(c, lookbacks=(20, 28, 40, 56, 80, 113, 160), ratio=0.4):
    votes = np.vstack([MF._donchian_vote(c, n, max(5, int(round(n * ratio)))) for n in lookbacks])
    cnt = np.sum(~np.isnan(votes), axis=0)
    s = np.nansum(votes, axis=0) / np.maximum(cnt, 1)
    s[cnt == 0] = 0.0
    return s


def volsize(c, tv=0.4, hl=20):
    v = MF.ewma_vol(c, halflife=hl)
    return np.where(np.isnan(v) | (v <= 0), 0.0, np.minimum(1.0, tv / np.where(v > 0, v, 1.0)))


def cap(W):
    tot = sum(np.abs(W[k]) for k in W)
    sc = np.where(tot > 1.0, 1.0 / np.maximum(tot, 1e-12), 1.0)
    return {k: W[k] * sc for k in W}


def majors(lookbacks=(20, 28, 40, 56, 80, 113, 160), ratio=0.4, tv=0.4, hl=20, sig=None, size="vol", split=(0.5, 0.5)):
    W = {}
    for j, k in enumerate(KEYS):
        c = D[k]["c"]
        s = score(c, lookbacks, ratio) if sig is None else sig(c)
        if size == "vol":
            W[k] = s * volsize(c, tv, hl)
        else:
            W[k] = s * split[j]
    return cap(W)


def s9sig(n_in=55, n_out=20):
    return lambda c: ind.donchian_state(c, n_in, n_out)
