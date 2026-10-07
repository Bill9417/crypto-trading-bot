"""multi family scratch helpers — design data only (arena.data.load_all)."""
import sys
import time

import numpy as np

sys.path.insert(0, "/Users/wolfman/wolfscanner/app/labs")
from arena import baselines, data, engine, ind  # noqa: E402

DAY = data.DAY
CUT = data.CUT
HALF = 1514764800000            # 2018-01-01 00:00 UTC — the half boundary
_D = None
COUNT = [0]                     # variants evaluated


def D():
    global _D
    if _D is None:
        _D = data.load_all()
    return _D


def ev(W, label="", show=True, count=True):
    if count:
        COUNT[0] += 1
        with open("/Users/wolfman/wolfscanner/app/labs/arena/work/multi/variants.log", "a") as fh:
            fh.write(label + "\n")
    d = D()
    res = engine.run(W, d)
    full = engine.stats(res, None, CUT)
    h1 = engine.stats(res, None, HALF)
    h2 = engine.stats(res, HALF, CUT)
    out = {"full": full, "h1": h1, "h2": h2, "over": res["over_gross"], "res": res}
    if show:
        print(f"{label:44} F {full['cagr']:+6.1f}% {full['mdd']:6.1f}% S{full['sharpe']:5.2f} | "
              f"H1 {h1['cagr']:+6.1f}% {h1['mdd']:6.1f}% S{h1['sharpe']:5.2f} | "
              f"H2 {h2['cagr']:+6.1f}% {h2['mdd']:6.1f}% S{h2['sharpe']:5.2f} | ex{full['exposure']:3.0f}%"
              + (f" OVER{res['over_gross']}" if res["over_gross"] else ""))
    return out


def base():
    d = D()
    for name, fn in baselines.ALL.items():
        if "basket" in name:
            continue
        ev(fn(d), "BASE " + name, count=False)


def f(t):
    return time.strftime("%Y-%m-%d", time.gmtime(t / 1000))


# ---------- calendar helpers -------------------------------------------------
def us_calendar(keys):
    """master US calendar = SPY's bars; returns t array and per-key index maps."""
    d = D()
    t = d["us:SPY"]["t"]
    return t


def align(key, t_master):
    """close/open arrays of `key` on the master calendar (nan before it exists,
    forward-filled through rare gaps)."""
    d = D()
    x = d[key]
    pos = np.searchsorted(x["t"], t_master, side="right") - 1
    ok = pos >= 0
    c = np.full(len(t_master), np.nan)
    c[ok] = x["c"][pos[ok]]
    return c


def back(key, t_master, w_master):
    """map master-calendar weights back to the asset's own bars (exact dates)."""
    d = D()
    x = d[key]
    idx = {int(t): i for i, t in enumerate(t_master)}
    out = np.zeros(len(x["t"]))
    for j, t in enumerate(x["t"]):
        i = idx.get(int(t))
        if i is not None:
            out[j] = w_master[i]
    return out


# ---------- sleeves ----------------------------------------------------------
def rets(c):
    r = np.full(len(c), np.nan)
    r[1:] = c[1:] / c[:-1] - 1
    return r


def rstd(r, n):
    """rolling std of the last n returns (incl. i), nan-safe-ish."""
    out = np.full(len(r), np.nan)
    rr = np.nan_to_num(r)
    c1 = np.cumsum(np.insert(rr, 0, 0.0))
    c2 = np.cumsum(np.insert(rr * rr, 0, 0.0))
    for_i = np.arange(len(r))
    lo = np.maximum(0, for_i - n + 1)
    cnt = for_i - lo + 1
    m = (c1[for_i + 1] - c1[lo]) / cnt
    v = (c2[for_i + 1] - c2[lo]) / cnt - m * m
    out = np.sqrt(np.maximum(v, 0) * cnt / np.maximum(cnt - 1, 1))
    valid = ~np.isnan(r)
    nvalid = np.cumsum(valid)
    first = np.argmax(valid) if valid.any() else len(r)
    out[: first + n - 1] = np.nan
    return out


def trend_sig(c, kind, n):
    """1/0 (or fractional) long signal at close i from closes <= i."""
    c = np.asarray(c, float)
    if kind == "sma":
        s = ind.sma(c, n)
        sig = (c > s).astype(float)
        sig[np.isnan(s)] = 0
    elif kind == "mom":                    # close vs close n bars ago
        sig = np.zeros(len(c))
        sig[n:] = (c[n:] > c[:-n]).astype(float)
    elif kind == "blend":                  # average of mom signs over n/4, n/2, 3n/4, n... (n = longest)
        sig = np.zeros(len(c))
        for m in (n // 4, n // 2, 3 * n // 4, n):
            s = np.zeros(len(c))
            s[m:] = (c[m:] > c[:-m]).astype(float)
            sig += s / 4
    elif kind == "smablend":
        sig = np.zeros(len(c))
        for m in (n // 2, n, 2 * n):
            s = ind.sma(c, m)
            x = (c > s).astype(float)
            x[np.isnan(s)] = 0
            sig += x / 3
    elif kind == "don":
        sig = ind.donchian_state(c, n, max(2, n * 20 // 55))
    elif kind == "one":
        sig = np.ones(len(c))
    else:
        raise ValueError(kind)
    sig[np.isnan(c)] = 0
    return sig


def own(key):
    x = D()[key]
    return x["t"], x["c"]


def to_master(key, arr, t_master):
    """asset-bar array -> master calendar by exact date (nan where absent)."""
    t = D()[key]["t"]
    out = np.full(len(t_master), np.nan)
    pos = np.searchsorted(t_master, t)
    ok = (pos < len(t_master))
    ok[ok] &= t_master[pos[ok]] == t[ok]
    out[pos[ok]] = arr[ok]
    return out


def from_master(key, w_master, t_master):
    t = D()[key]["t"]
    pos = np.searchsorted(t_master, t)
    out = np.zeros(len(t))
    ok = pos < len(t_master)
    ok[ok] &= t_master[pos[ok]] == t[ok]
    out[ok] = np.nan_to_num(w_master[pos[ok]])
    return out


def rolling_median(x, n):
    """median of the last n values incl. i (nan-aware; nan until n valid)."""
    out = np.full(len(x), np.nan)
    from numpy.lib.stride_tricks import sliding_window_view
    if len(x) >= n:
        win = sliding_window_view(x, n)
        with np.errstate(all="ignore"):
            m = np.nanmedian(win, axis=1)
        cnt = np.sum(~np.isnan(win), axis=1)
        m[cnt < n // 2] = np.nan
        out[n - 1:] = m
    return out


def sleeve(keys, kind="sma", n=200, volwin=60, budget=1.0, scheme="iv", t_master=None,
           tv=None, cap=None, sigfn=None, relwin=365):
    """Trend x sizing sleeve on one calendar. Returns {key: own-bar weights}."""
    d = D()
    keys = [k for k in keys if k in d]
    if t_master is None:
        t_master = d[keys[0]]["t"]
    S, V = [], []
    for k in keys:
        t, c = own(k)
        sg = sigfn(k, c) if sigfn else trend_sig(c, kind, n)
        r = rets(c)
        v = rstd(r, volwin)
        S.append(to_master(k, sg, t_master))
        V.append(to_master(k, v, t_master))
    S = np.array(S); V = np.array(V)
    avail = ~np.isnan(V) & ~np.isnan(S)
    S = np.where(avail, S, 0.0)
    inv = np.where(avail, 1.0 / np.where(avail, V, 1.0), 0.0)
    if scheme == "iv":            # fixed risk slot per asset, off -> cash
        tot = inv.sum(0)
        W = np.where(tot > 0, S * inv / np.where(tot > 0, tot, 1), 0.0) * budget
    elif scheme == "eq":
        nav = avail.sum(0)
        W = np.where(nav > 0, S / np.maximum(nav, 1), 0.0) * budget
    elif scheme == "ivon":        # inverse vol among ON assets only (fully invested when any on)
        x = S * inv
        tot = x.sum(0)
        W = np.where(tot > 0, x / np.where(tot > 0, tot, 1), 0.0) * budget
    elif scheme == "tv":          # per-asset vol target tv/N, scaled down if gross > budget
        nav = np.maximum(avail.sum(0), 1)
        x = S * inv * (tv / np.sqrt(365 if keys[0].startswith("spot") else 252)) / nav
        if cap is not None:
            x = np.minimum(x, cap)
        g = x.sum(0)
        W = np.where(g > budget, x * budget / np.where(g > 0, g, 1), x)
    elif scheme == "tvb":         # sleeve's OWN capital vol-targeted: w = budget * S * min(1, tv/vol) / N
        nav = np.maximum(avail.sum(0), 1)
        ann = np.sqrt(365 if keys[0].startswith("spot") else 252)
        x = S * np.minimum(1.0, (tv / ann) * inv) / nav
        W = x * budget
    elif scheme == "tvbiv":       # inverse-vol split inside, then sleeve vol-target on the blend (approx: per-asset)
        ann = np.sqrt(365 if keys[0].startswith("spot") else 252)
        tot = inv.sum(0)
        share = np.where(tot > 0, inv / np.where(tot > 0, tot, 1), 0.0)
        x = S * share * np.minimum(1.0, (tv / ann) * inv)
        W = x * budget
    elif scheme in ("rel", "reliv"):  # w = S * min(1, median_L(vol)/vol), L = relwin bars of the asset's own vol
        R = []
        for j, k in enumerate(keys):
            t, c = own(k)
            v = rstd(rets(c), volwin)
            med = rolling_median(v, relwin)
            R.append(to_master(k, np.minimum(1.0, med / v), t_master))
        R = np.nan_to_num(np.array(R))
        if scheme == "rel":
            nav = np.maximum(avail.sum(0), 1)
            W = S * R / nav * budget
        else:
            tot = inv.sum(0)
            share = np.where(tot > 0, inv / np.where(tot > 0, tot, 1), 0.0)
            W = S * R * share * budget
    else:
        raise ValueError(scheme)
    return {k: from_master(k, W[j], t_master) for j, k in enumerate(keys)}


def combine(*parts):
    out = {}
    for p in parts:
        for k, w in p.items():
            out[k] = out.get(k, 0) + w
    return out


def scale(W, s):
    return {k: w * s for k, w in W.items()}


def rotation(keys, look=126, top=1, absfilter=True, every=1, volwin=60, sizing="eq", budget=1.0,
             skip=0, t_master=None):
    """relative momentum: hold the top-k by `look`-bar return (skipping `skip`
    recent bars), only if that return > 0 when absfilter; rebalance every `every` bars."""
    d = D()
    keys = [k for k in keys if k in d]
    if t_master is None:
        t_master = d["us:SPY"]["t"]
    M, V = [], []
    for k in keys:
        t, c = own(k)
        m = np.full(len(c), np.nan)
        m[look + skip:] = c[look:len(c) - skip] / c[:len(c) - look - skip] - 1 if skip else c[look:] / c[:-look] - 1
        M.append(to_master(k, m, t_master))
        V.append(to_master(k, rstd(rets(c), volwin), t_master))
    M = np.array(M); V = np.array(V)
    n = len(t_master)
    W = np.zeros((len(keys), n))
    cur = np.zeros(len(keys))
    for i in range(n):
        if i % every == 0:
            m = M[:, i]
            ok = ~np.isnan(m) & ~np.isnan(V[:, i])
            cur = np.zeros(len(keys))
            if ok.any():
                order = np.argsort(np.where(ok, -m, np.inf))
                pick = [j for j in order[:top] if ok[j] and (not absfilter or m[j] > 0)]
                if pick:
                    if sizing == "eq":
                        for j in pick:
                            cur[j] = 1.0 / top
                    else:
                        iv = np.array([1 / V[j, i] for j in pick])
                        for j, x in zip(pick, iv / iv.sum() * len(pick) / top):
                            cur[j] = x
        W[:, i] = cur * budget
    return {k: from_master(k, W[j], t_master) for j, k in enumerate(keys)}


# ---------- dynamic two-sleeve portfolio (strictly gross-safe) ---------------
def wd(t):
    """weekday 0=Mon .. 6=Sun of a day-ms timestamp"""
    return ((np.asarray(t) // DAY) + 3) % 7


def dyn(Cdes, Edes, emax=1.0, strict=True):
    """Cdes: {crypto key: desired weight on its own bars} (sleeve total <= cmax)
    Edes: {us key: desired weight as a FRACTION of the equity budget (sum<=1)}
    Equity budget at US day D = min(emax, 1 - cd(D-1)) (crypto data <= D-1).
    Crypto actual at d = min over the window of cd so gross <= 1 on every day.
    Returns combined weights."""
    d = D()
    ck = list(Cdes)
    tc = d[ck[0]]["t"]
    for k in ck:
        assert np.array_equal(d[k]["t"], tc)
    cd = np.sum([Cdes[k] for k in ck], axis=0)          # desired crypto total, crypto calendar
    # equity side
    out = {}
    spy_t = d["us:SPY"]["t"]
    # cd at D-1 for each US day D
    pos = np.searchsorted(tc, spy_t - DAY)
    ok = (pos < len(tc)) & (tc[np.minimum(pos, len(tc) - 1)] == spy_t - DAY)
    cprev = np.where(ok, cd[np.minimum(pos, len(tc) - 1)], 0.0)
    ebud = np.minimum(emax, 1.0 - cprev)
    for k, w in Edes.items():
        bud_k = from_master(k, ebud, spy_t)
        out[k] = w * bud_k
    # crypto side
    if strict:
        # u = last US bar strictly before d (US bars <= d-1)
        us_t = spy_t
        allowed = np.empty(len(tc))
        for i, t in enumerate(tc):
            w = wd(t)
            if w == 5:                                    # Saturday: next day Sunday, no US holding
                allowed[i] = np.inf
                continue
            j = np.searchsorted(us_t, t) - 1              # last US bar < t  (dated <= d-1)
            u = us_t[j] if j >= 0 else t - DAY
            lo = int(np.searchsorted(tc, u - DAY))
            hi = i                                        # cd indices for days u-1 .. d-1
            if hi <= lo:
                allowed[i] = cd[i - 1] if i > 0 else 0.0
            else:
                allowed[i] = cd[lo:hi].min()
        scale_c = np.where(cd > 0, np.minimum(1.0, allowed / np.where(cd > 0, cd, 1)), 0.0)
    else:
        scale_c = np.ones(len(tc))
    for k in ck:
        out[k] = Cdes[k] * scale_c
    return out
