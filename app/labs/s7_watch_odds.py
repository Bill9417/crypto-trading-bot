"""
🎯 How often does a coin at a given distance from S7's trigger actually fire?

The watchlist (watch_setups.py) places every large cap against S7's trigger.
A distance alone is a guess about the future; this turns it into a MEASURED
rate. For every coin-day in an uptrend (close > SMA200) that was not itself a
signal day, it records how far the next close had to fall to fire —

    z1  the drop to strategy7.trigger()'s fire_below, in the coin's own
        20-day daily-return stdev (None when no single close can fire)
    z   the gentlest even k-day slide from strategy7.path(), in vol·√k

— and whether S7 actually fired on the next day, and within 4 days. The
buckets go to app/s7_watch_odds.json, which the board reads.

MEASURED 2026-09-26 on 40 Bybit large caps, every daily bar since 2021-09
(13,802 trend-days; base rate 2.45% next day, 9.47% within 4 days):

    z1 < 0.25   fires next day 34.4%   within 4 days 41.8%   n=244
    z1 0.5–1    17.3%                  34.4%                 n=579
    z1 1–1.5     7.6%                  28.8%                 n=538
    z1 ≥ 3       0.3%                  15.2%                 n=1,437
    no single close, slide possible     0%        ~2–7%
    no slide within 4 days at all       0%         0%        n=3,391

Stable across time: the early and late halves agree within a few points in
every bucket. It is monotone in z1, which is what a real distance does.

⚠️ This is the rate of FIRING, not of making money. What a fire is worth is
S7's own measurement (strategy7.py) and its forward book. The watchlist never
scores a "near" coin as a signal.

Usage:  SP=/some/cache/dir python labs/s7_watch_odds.py
        (fetches Bybit daily bars into $SP/cd/ once, then measures)
"""
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, APP)
os.chdir(APP)

import strategy7 as S  # noqa: E402

SP = os.environ["SP"]
CD = os.path.join(SP, "cd")
import paths  # noqa: E402
OUT = paths.data("s7_watch_odds.json")
EDGES = [0, 0.25, 0.5, 1, 1.5, 2, 3, 99]
L, N, RMAX = S.SMA_TREND, S.RSI_LEN, S.RSI_MAX


def fetch():
    import strategy7_scan as SC
    os.makedirs(CD, exist_ok=True)
    c = SC._SWEEP.client()
    for sym in SC.universe(c):
        fn = f"{CD}/{sym.split('/')[0]}.json"
        if os.path.exists(fn):
            continue
        rows, since = [], c.parse8601("2021-09-01T00:00:00Z")
        while True:
            b = c.fetch_ohlcv(sym, "1d", since=since, limit=1000)
            if not b:
                break
            rows += [r for r in b if not rows or r[0] > rows[-1][0]]
            if len(b) < 1000:
                break
            since = b[-1][0] + 1
            time.sleep(0.2)
        today = int(time.time() * 1000) // 86400000 * 86400000
        json.dump([r for r in rows if r[0] < today], open(fn, "w"))
        time.sleep(0.2)


def _rsi(au, ad):
    return 100 - 100 / (1 + au / (ad if ad else 1e-12))


def _step(au, ad, prev, c):
    d = c - prev
    return (max(d, 0) + (N - 1) * au) / N, (max(-d, 0) + (N - 1) * ad) / N


def fast_path(cl, t, au, ad, maxk=4, maxx=30.0):
    """strategy7.path() from the Wilder state instead of the full series —
    the same answer (asserted in main) at 1/1000th of the cost."""
    out, prev = [], cl[t]
    for k in range(1, maxk + 1):
        def fires(x, k=k):
            a, b, p = au, ad, prev
            for _ in range(k):
                c = p * (1 - x / 100)
                a, b = _step(a, b, p, c)
                p = c
            return _rsi(a, b) < RMAX
        if not fires(maxx):
            continue
        lo, hi = 0.0, maxx
        if fires(0.0):
            hi = 0.0
        for _ in range(40):
            if hi - lo < 1e-4:
                break
            m = (lo + hi) / 2
            if fires(m):
                hi = m
            else:
                lo = m
        news = [prev * (1 - hi / 100) ** i for i in range(1, k + 1)]
        if news[-1] <= (sum(cl[t - (L - k) + 1:t + 1]) + sum(news)) / L:
            continue
        out.append((k, (news[-1] / prev - 1) * 100))
    return out


def bucket(kind, v):
    for lo, hi in zip(EDGES, EDGES[1:], strict=False):
        if lo <= v < hi:
            return f"{kind}:{lo}"
    return f"{kind}:{EDGES[-2]}"


def key_of(z1, z):
    if z1 is not None:
        return bucket("1d", z1)
    if z is not None:
        return bucket("nd", z)
    return "none"


def measure():
    import glob
    rows = []
    for fn in sorted(glob.glob(CD + "/*.json")):
        cl = [float(r[4]) for r in json.load(open(fn))]
        if len(cl) < L + 60:
            continue
        au = ad = 0.0
        A, B = [0.0] * len(cl), [0.0] * len(cl)
        for i in range(1, len(cl)):
            d = cl[i] - cl[i - 1]
            up, dn = max(d, 0), max(-d, 0)
            au, ad = (up, dn) if i == 1 else ((up + (N - 1) * au) / N,
                                              (dn + (N - 1) * ad) / N)
            A[i], B[i] = au, ad
        cs = [0.0]
        for c in cl:
            cs.append(cs[-1] + c)

        def sma(t, cs=cs):
            return (cs[t + 1] - cs[t + 1 - L]) / L
        fire = [False] * len(cl)
        for t in range(L, len(cl)):
            fire[t] = cl[t] > sma(t) and _rsi(A[t], B[t]) < RMAX
        for t in range(L + 30, len(cl) - 4):
            if not cl[t] > sma(t) or fire[t]:
                continue
            rets = [(cl[i] / cl[i - 1] - 1) * 100 for i in range(t - 19, t + 1)]
            m = sum(rets) / 20
            vol = (sum((x - m) ** 2 for x in rets) / 19) ** .5
            p = fast_path(cl, t, A[t], B[t])
            z = min((abs(tot) / (vol * math.sqrt(k)) for k, tot in p), default=None)
            z1 = next((abs(tot) / vol for k, tot in p if k == 1), None)
            rows.append({"t": t, "key": key_of(z1, z),
                         "f1": fire[t + 1], "f4": any(fire[t + 1:t + 5])})
    return rows


def main():
    fetch()
    # the fast path must be the module's path, or the table measures a
    # different rule from the one the board applies
    import glob
    import random
    random.seed(1)
    cl = [float(r[4]) for r in json.load(open(sorted(glob.glob(CD + "/*.json"))[0]))]
    for t in random.sample(range(L + 60, len(cl)), 30):
        a = S.path(cl[:t + 1])
        au, ad = S._wilder(cl[:t + 1], N)
        b = fast_path(cl, t, au, ad)
        assert [x["days"] for x in a] == [k for k, _ in b]
        assert all(abs(x["total_pct"] - tot) < 0.02 for x, (_, tot) in zip(a, b, strict=True))
    rows = measure()
    half = sorted(r["t"] for r in rows)[len(rows) // 2]
    table = {}
    for r in rows:
        b = table.setdefault(r["key"], {"n": 0, "f1": 0, "f4": 0,
                                        "early": [0, 0], "late": [0, 0]})
        b["n"] += 1
        b["f1"] += r["f1"]
        b["f4"] += r["f4"]
        h = b["early" if r["t"] < half else "late"]
        h[0] += 1
        h[1] += r["f4"]
    out = {"measured": time.strftime("%Y-%m-%d"), "trend_days": len(rows),
           "base_f1": round(100 * sum(r["f1"] for r in rows) / len(rows), 2),
           "base_f4": round(100 * sum(r["f4"] for r in rows) / len(rows), 2),
           "edges": EDGES, "buckets": {}}
    for k, b in sorted(table.items()):
        out["buckets"][k] = {
            "n": b["n"], "f1": round(100 * b["f1"] / b["n"], 1),
            "f4": round(100 * b["f4"] / b["n"], 1),
            "f4_early": round(100 * b["early"][1] / max(b["early"][0], 1), 1),
            "f4_late": round(100 * b["late"][1] / max(b["late"][0], 1), 1)}
    json.dump(out, open(OUT, "w"), indent=1)
    for k, v in out["buckets"].items():
        print(k, v)
    print("base", out["base_f1"], out["base_f4"], "n", out["trend_days"])


if __name__ == "__main__":
    main()
