"""xsec scratch: a dense day x coin panel over the perps, PIT membership, and
a quick evaluator that defers to arena.engine (so numbers match the judge)."""
import calendar
import sys
import time

import numpy as np

sys.path.insert(0, "/Users/wolfman/wolfscanner/app/labs")
from arena import data, engine  # noqa: E402

DAY = data.DAY


def ms(s):
    return calendar.timegm(time.strptime(s, "%Y-%m-%d")) * 1000


def day(t):
    return time.strftime("%Y-%m-%d", time.gmtime(t / 1000))


class Panel:
    def __init__(self, D, n=40, min_history=230):
        self.D = D
        self.keys = sorted(k for k in D if k.startswith("perp:"))
        t0 = min(int(D[k]["t"][0]) for k in self.keys)
        t1 = max(int(D[k]["t"][-1]) for k in self.keys)
        self.t = np.arange(t0, t1 + DAY, DAY, dtype=np.int64)
        T, K = len(self.t), len(self.keys)
        self.T, self.K = T, K
        self.idx = {}
        for f in ("o", "h", "l", "c", "v"):
            setattr(self, f, np.full((T, K), np.nan))
        for j, k in enumerate(self.keys):
            x = D[k]
            r = ((x["t"] - t0) // DAY).astype(int)
            self.idx[k] = r
            for f in ("o", "h", "l", "c", "v"):
                getattr(self, f)[r, j] = x[f]
        # funding panel (nan where no print)
        self.fund = np.full((T, K), np.nan)
        fd = D.get("_funding", {})
        for j, k in enumerate(self.keys):
            per = fd.get(k.split(":", 1)[1])
            if not per:
                continue
            for d, rr in per.items():
                i = (int(d) - t0) // DAY
                if 0 <= i < T:
                    self.fund[i, j] = rr
        # membership at the CLOSE of day i = pit_members(day i + 1)
        self.mem = np.zeros((T, K), dtype=bool)
        col = {k: j for j, k in enumerate(self.keys)}
        for i in range(T):
            for k in data.pit_members(D, int(self.t[i]) + DAY, n=n, min_history=min_history):
                self.mem[i, col[k]] = True

    def to_W(self, Wp):
        """dense (T,K) weights -> engine dict."""
        W = {}
        for j, k in enumerate(self.keys):
            w = np.nan_to_num(Wp[self.idx[k], j])
            if np.any(w != 0):
                W[k] = w
        return W


HALF = ms("2022-11-01")
MID = ms("2023-02-24")
ACTIVE = ms("2022-04-21")


def evaluate(P, Wp, extra=None, label="", show=True):
    W = P.to_W(Wp)
    res = engine.run(W, P.D)
    g = np.abs(np.nan_to_num(Wp)).sum(1)
    out = {
        "all": engine.stats(res, None, data.CUT),
        "h1": engine.stats(res, ACTIVE, HALF),
        "h2": engine.stats(res, HALF, data.CUT),
        "m1": engine.stats(res, ACTIVE, MID),
        "m2": engine.stats(res, MID, data.CUT),
        "maxgross": float(g.max()),
        "res": res,
    }
    if show:
        a, h1, h2, m1, m2 = (out[x] for x in ("all", "h1", "h2", "m1", "m2"))
        print(f"{label:40} ALL cagr {a['cagr']:+6.1f} mdd {a['mdd']:6.1f} sh {a['sharpe']:5.2f} | "
              f"H1 {h1['sharpe']:5.2f} ({h1['cagr']:+6.1f}) H2 {h2['sharpe']:5.2f} ({h2['cagr']:+6.1f}) | "
              f"M1 {m1['sharpe']:5.2f} M2 {m2['sharpe']:5.2f} | g {out['maxgross']:.2f} expo {a.get('exposure',0):.0f}",
              flush=True)
    return out
