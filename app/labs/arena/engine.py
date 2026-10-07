"""
🏟 Arena engine — one backtest, one set of rules, for every strategy.

A strategy returns target weights per asset: W["perp:SOL"][i] is the share
of capital it wants in SOL as decided at the CLOSE of bar i (positive long,
negative short). The engine holds that weight from the OPEN of bar i+1 to the
open of bar i+2 — no fill inside the bar that produced the decision.

Costs, per side on every change of weight (fraction of capital traded):
    spot  0.15%   (Binance spot taker + slippage, as search_20260927_trend)
    perp  0.105%  (Bybit taker + slippage, 0.21% round trip, as the PIT lab)
          plus FUNDING on the held weight: long pays the day's summed rate,
          short receives it; a coin without prints pays that day's median
    us    0.03%   (0.06% round trip, as S6)
Gross exposure (sum of |weights| on a day) is capped at 1.0 — no leverage. A
day above it is scaled down to 1.0 and counted in `over_gross`.
"""
import collections
import time

import numpy as np

DAY = 86400000
COST = {"spot": 0.0015, "perp": 0.00105, "us": 0.0003}
DEFAULT_FUNDING = 0.0003                   # 0.01%/8h, when no coin has a print


def _funding_median(fund: dict) -> dict:
    days = collections.defaultdict(list)
    for per in fund.values():
        for d, r in per.items():
            days[d].append(r)
    return {d: float(np.median(v)) for d, v in days.items()}


def run(W: dict, D: dict, max_gross: float = 1.0) -> dict:
    """→ {"days": int64 array, "ret": float array, "gross": float array,
          "trades": [(asset, side, t_in, t_out, ret)], "over_gross": int}"""
    keys = [k for k, w in W.items() if k in D and w is not None and np.any(np.asarray(w) != 0)]
    if not keys:
        return {"days": np.array([], dtype=np.int64), "ret": np.array([]), "gross": np.array([]),
                "trades": [], "over_gross": 0}
    t0 = min(int(D[k]["t"][0]) for k in keys)
    t1 = max(int(D[k]["t"][-1]) for k in keys)
    n = (t1 - t0) // DAY + 1
    ret = np.zeros(n)
    gross = np.zeros(n)
    fund = D.get("_funding") or {}
    fmed = _funding_median(fund)
    trades = []
    for k in keys:
        x = D[k]
        t, o = x["t"], x["o"]
        w = np.nan_to_num(np.asarray(W[k], dtype=float))
        if len(w) != len(t):
            raise ValueError(f"{k}: {len(w)} weights for {len(t)} bars")
        m = len(t)
        if m < 3:
            continue
        mk = k.split(":")[0]
        hold = w[0:m - 2]                                  # decided at close k-1
        prev = np.concatenate([[0.0], w[0:m - 3]])         # what was held before it
        r = hold * (o[2:m] / o[1:m - 1] - 1.0) - np.abs(hold - prev) * COST[mk]
        days = t[1:m - 1]
        if mk == "perp":
            per = fund.get(k.split(":", 1)[1], {})
            fr = np.array([per.get(int(d), fmed.get(int(d), DEFAULT_FUNDING)) for d in days])
            r = r - hold * fr
        idx = ((days - t0) // DAY).astype(int)
        np.add.at(ret, idx, r)
        np.add.at(gross, idx, np.abs(hold))
        # trades: runs of same-sign weight, each run's own return (unlevered)
        side, start, acc = 0, None, 1.0
        for j in range(len(hold)):
            s = int(np.sign(hold[j]))
            if s != side:
                if side != 0:
                    trades.append((k, side, int(start), int(days[j]), acc - 1.0))
                side, start, acc = s, days[j], 1.0
            if s != 0:
                acc *= 1.0 + r[j] / abs(hold[j])
        if side != 0:
            trades.append((k, side, int(start), int(days[-1]), acc - 1.0))
    over = gross > max_gross + 1e-9
    if over.any():
        ret[over] *= max_gross / gross[over]
        gross[over] = max_gross
    return {"days": t0 + np.arange(n, dtype=np.int64) * DAY, "ret": ret, "gross": gross,
            "trades": trades, "over_gross": int(over.sum())}


def stats(res: dict, start: int = None, end: int = None) -> dict:
    """Metrics on calendar days in [start, end); trades that ENTERED there."""
    d, r = res["days"], res["ret"]
    if len(d) == 0:
        return {"cagr": 0.0, "mdd": 0.0, "sharpe": 0.0, "years": {}, "n": 0}
    sel = np.ones(len(d), dtype=bool)
    if start is not None:
        sel &= d >= start
    if end is not None:
        sel &= d < end
    d, r, g = d[sel], r[sel], res["gross"][sel]
    if len(r) < 30:
        return {"cagr": 0.0, "mdd": 0.0, "sharpe": 0.0, "years": {}, "n": 0}
    eq = np.cumprod(1 + r)
    yrs = len(r) / 365.0
    sd = r.std(ddof=1)
    years = {}
    for y in sorted({time.gmtime(x / 1000).tm_year for x in d}):
        ys = np.array([time.gmtime(x / 1000).tm_year == y for x in d])
        years[str(y)] = float((np.prod(1 + r[ys]) - 1) * 100)
    tr = [x for x in res["trades"] if (start is None or x[2] >= start) and (end is None or x[2] < end)]
    tret = np.array([x[4] for x in tr]) if tr else np.array([])
    return {
        "cagr": float((eq[-1] ** (1 / yrs) - 1) * 100) if eq[-1] > 0 else -100.0,
        "mdd": float((eq / np.maximum.accumulate(eq) - 1).min() * 100),
        "sharpe": float(r.mean() / sd * np.sqrt(365)) if sd > 0 else 0.0,
        "x": float(eq[-1]), "years": years,
        "years_up": sum(v > 0 for v in years.values()), "n_years": len(years),
        "exposure": float(g.mean() * 100),
        "n": len(tr), "win": float((tret > 0).mean() * 100) if len(tret) else 0.0,
        "median": float(np.median(tret) * 100) if len(tret) else 0.0,
        "mean": float(tret.mean() * 100) if len(tret) else 0.0,
        "from": time.strftime("%Y-%m-%d", time.gmtime(d[0] / 1000)),
        "to": time.strftime("%Y-%m-%d", time.gmtime(d[-1] / 1000)),
    }


def line(name: str, s: dict) -> str:
    if not s.get("n_years"):
        return f"{name:34} (no data in window)"
    return (f"{name:34} CAGR {s['cagr']:+6.1f}%  MDD {s['mdd']:6.1f}%  Sharpe {s['sharpe']:5.2f}  "
            f"x{s['x']:.2f}  win {s['win']:4.1f}% (n={s['n']})  median {s['median']:+.2f}%  "
            f"in-market {s['exposure']:3.0f}%  {s['from']}→{s['to']}")
