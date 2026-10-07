"""xsec scratch: causal signals on the panel + portfolio builders. Every
signal row i uses panel rows <= i only."""
import numpy as np

COUNT = [0]


def logret(P):
    c = P.c
    r = np.full_like(c, np.nan)
    r[1:] = np.log(c[1:] / c[:-1])
    return r


def roll_mean(x, n, minp=None):
    """nan-aware trailing mean over rows [i-n+1, i]."""
    minp = minp or n
    v = np.nan_to_num(x)
    m = (~np.isnan(x)).astype(float)
    cv = np.cumsum(np.vstack([np.zeros((1, x.shape[1])), v]), 0)
    cm = np.cumsum(np.vstack([np.zeros((1, x.shape[1])), m]), 0)
    s = cv[n:] - cv[:-n]
    k = cm[n:] - cm[:-n]
    out = np.full_like(x, np.nan, dtype=float)
    with np.errstate(invalid="ignore", divide="ignore"):
        out[n - 1:] = np.where(k >= minp, s / np.maximum(k, 1), np.nan)
    return out


def roll_std(x, n, minp=None):
    m1 = roll_mean(x, n, minp)
    m2 = roll_mean(x * x, n, minp)
    return np.sqrt(np.maximum(m2 - m1 * m1, 0))


def mom(P, L, skip=0):
    c = P.c
    out = np.full_like(c, np.nan)
    out[L:] = c[L - skip:len(c) - skip] / c[:-L] - 1 if skip else c[L:] / c[:-L] - 1
    return out


def beta_btc(P, r, n):
    b = r[:, P.keys.index("perp:BTC")][:, None]
    rb = np.repeat(b, r.shape[1], 1)
    mxy = roll_mean(r * rb, n)
    mx = roll_mean(r, n)
    my = roll_mean(rb, n)
    vy = roll_mean(rb * rb, n) - my * my
    return (mxy - mx * my) / vy


def rank_ls(P, sig, q=8, every=7, long_only=False, short_only=False, gross=1.0, mask=None,
            lw=0.5, sw=0.5, offset=0):
    """Long the q members with the HIGHEST sig, short the q LOWEST, equal weight,
    long leg lw x gross, short leg sw x gross; decided every `every` days and
    held (membership as of the decision day)."""
    T, K = sig.shape
    Wp = np.zeros((T, K))
    cur = np.zeros(K)
    for i in range(T):
        if (i - offset) % every == 0:
            cur = np.zeros(K)
            ok = P.mem[i] & ~np.isnan(sig[i]) & ~np.isnan(P.c[i])
            if mask is not None:
                ok &= mask[i]
            idx = np.nonzero(ok)[0]
            if len(idx) >= 2 * q:
                order = idx[np.argsort(sig[i, idx], kind="stable")]
                lo, hi = order[:q], order[-q:]
                if not short_only:
                    cur[hi] = lw * gross / q
                if not long_only:
                    cur[lo] = -sw * gross / q
        Wp[i] = cur
    return Wp


def rank_weight(P, sig, every=7, mask=None, offset=0, scale=None, min_n=6, gross=1.0):
    """Demeaned cross-sectional RANK weights over every eligible member (no q
    cut), dollar-neutral, sum|w| = gross; optional per-coin risk scale
    (e.g. 1/vol) applied to each side separately so each leg stays 0.5."""
    T, K = sig.shape
    Wp = np.zeros((T, K)); cur = np.zeros(K)
    for i in range(T):
        if (i - offset) % every == 0:
            cur = np.zeros(K)
            ok = P.mem[i] & ~np.isnan(sig[i]) & ~np.isnan(P.c[i])
            if mask is not None:
                ok &= mask[i]
            if scale is not None:
                ok &= ~np.isnan(scale[i]) & (scale[i] > 0)
            idx = np.nonzero(ok)[0]
            if len(idx) >= min_n:
                rk = np.argsort(np.argsort(sig[i, idx], kind="stable"), kind="stable").astype(float)
                z = rk - rk.mean()
                if scale is not None:
                    z = z * scale[i, idx]
                pos, neg = z.clip(min=0), (-z).clip(min=0)
                w = np.zeros(len(idx))
                if pos.sum() > 0 and neg.sum() > 0:
                    w = 0.5 * gross * pos / pos.sum() - 0.5 * gross * neg / neg.sum()
                cur[idx] = w
        Wp[i] = cur
    return Wp


def xrank(sig, mask):
    """cross-sectional percentile rank in [0,1] among mask & finite; nan elsewhere."""
    out = np.full(sig.shape, np.nan)
    for i in range(sig.shape[0]):
        ok = mask[i] & ~np.isnan(sig[i])
        idx = np.nonzero(ok)[0]
        if len(idx) >= 2:
            rk = np.argsort(np.argsort(sig[i, idx], kind="stable"), kind="stable").astype(float)
            out[i, idx] = rk / (len(idx) - 1)
    return out
