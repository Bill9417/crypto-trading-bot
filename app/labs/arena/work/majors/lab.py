"""Scratch harness for the majors family (BTC/ETH spot timing). Design data only."""
import calendar
import os
import sys

import numpy as np

sys.path.insert(0, "/Users/wolfman/wolfscanner/app/labs")
from arena import baselines, data, engine, ind  # noqa: E402

DAY = data.DAY


def ms(y, m, d):
    return calendar.timegm((y, m, d, 0, 0, 0)) * 1000


START = None
MID = ms(2020, 10, 24)          # midpoint of 2017-08-17 .. 2023-12-31
COMMON = ms(2018, 3, 1)         # post-warmup start shared by every lookback <= 200
END = data.CUT

D = data.load_all()
KEYS = ("spot:BTC", "spot:ETH")
N_VARIANTS = [0]
LOG = os.path.join(os.path.dirname(__file__), "variants.log")


def S(k):
    return D[k]


def roll_max_prior(x, n):
    import pandas as pd
    return pd.Series(x).shift(1).rolling(n).max().to_numpy()


def roll_min_prior(x, n):
    import pandas as pd
    return pd.Series(x).shift(1).rolling(n).min().to_numpy()


def donch(c, n_in, n_out):
    hi = roll_max_prior(c, n_in)
    lo = roll_min_prior(c, n_out)
    s = np.zeros(len(c))
    on = False
    for i in range(len(c)):
        if not on and not np.isnan(hi[i]) and c[i] > hi[i]:
            on = True
        elif on and not np.isnan(lo[i]) and c[i] < lo[i]:
            on = False
        s[i] = on
    return s


def realized_vol(c, n):
    import pandas as pd
    r = np.diff(np.log(c), prepend=np.nan)
    return pd.Series(r).rolling(n).std().to_numpy() * np.sqrt(365)


def ewm_vol(c, halflife):
    import pandas as pd
    r = pd.Series(np.diff(np.log(c), prepend=np.nan))
    return np.sqrt((r ** 2).ewm(halflife=halflife, min_periods=20).mean().to_numpy() * 365)


def banded(target, band):
    """Rebalance only when the target drifts more than `band` from the held weight,
    or crosses to/from zero. Causal (sequential)."""
    out = np.zeros(len(target))
    cur = 0.0
    for i, t in enumerate(np.nan_to_num(target)):
        if (t == 0.0) != (cur == 0.0) or abs(t - cur) > band:
            cur = t
        out[i] = cur
    return out


def evaluate(W, label="", log=True, count=True):
    if count:
        N_VARIANTS[0] += 1
    res = engine.run(W, D)
    out = {}
    for nm, a, b in (("full", START, END), ("h1", START, MID), ("h2", MID, END),
                     ("c1", COMMON, MID), ("com", COMMON, END)):
        out[nm] = engine.stats(res, a, b)
    out["over"] = res["over_gross"]
    if log:
        f, h1, h2, c1 = out["full"], out["h1"], out["h2"], out["c1"]
        s = (f"{label:44} full S{f['sharpe']:5.2f} C{f['cagr']:+6.1f} M{f['mdd']:6.1f} | "
             f"h1 S{h1['sharpe']:5.2f} C{h1['cagr']:+6.1f} M{h1['mdd']:6.1f} | "
             f"c1 S{c1['sharpe']:5.2f} | h2 S{h2['sharpe']:5.2f} C{h2['cagr']:+6.1f} M{h2['mdd']:6.1f} "
             f"| exp {f['exposure']:3.0f}% n{f['n']}" + (f" OVER{out['over']}" if out['over'] else ""))
        print(s)
        with open(LOG, "a") as fh:
            fh.write(s + "\n")
    return out
