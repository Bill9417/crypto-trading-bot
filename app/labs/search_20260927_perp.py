"""
⚡ 2026-09-27 — the 55/20 breakout as a PERPETUAL strategy: long, long+short,
short, and leverage — with every real funding print and liquidation read off
the bars' own wicks. Binance USDT-M perps since listing (BTC 2019-09, ETH
2019-11); common window 2020-01-26 → 2026-09-26.

Pre-registered: P1 long only, P2 long+short (short < 55-day low, cover >
20-day high; a short RECEIVES positive funding), P3 short only; sized 1x / 2x
/ 3x fixed at entry, and VOL = clip(0.5 / realised 20-day vol, 0.25, 3).

  50/50 BTC+ETH           CAGR     MDD    Sharpe  liquidations
  buy & hold (funding)   +32.0%  -77.2%   0.76
  P1 long 1x             +31.4%  -39.6%   0.94    0     null p=0.065
  P1 long VOL            +36.0%  -37.9%   1.01    0
  P1 long 2x / 3x        +51.4% / +51.8%   MDD -67.7% / -86.2%
  P2 long+short 1x       +19.7%  -63.9%   0.61    0     (2x: +1.5%, 1 liq.)
  P3 short 1x             -9.1%  -74.8%  -0.09

Shorting loses: crypto's bear-market rallies squeeze the breakdown short
harder than the funding it collects. Leverage peaks near 2x (3x earns the same
with -86% drawdowns).

Frontier (robustness, run AFTER P1 won — used to choose a size, not a rule):
  vol target 30% +22.3%/-23.6% · 50% +36.0%/-37.9% · 75% +48.6%/-53.3%
  (avg 1.52x) · 100% +58.7%/-63.3% (avg 1.95x) — vol sizing beats fixed
  leverage at the same average size. strategy9.py defaults to 75%.

Usage:  SP=... python labs/search_20260927_perp.py
        (data: perp_BTC/ETH.json and pfund_BTC/ETH.json from Binance USDT-M;
         see search_20260927_data.py for the Bybit side)
"""

import json
import os
import time

import numpy as np

SP = os.environ["SP"]

SIDE = 0.00105
DAY = 86400000


def load(b):
    a = np.array(json.load(open(f"{SP}/perp_{b}.json")), dtype=float)
    f = {}
    for ts, r in json.load(open(f"{SP}/pfund_{b}.json")):
        d = int(ts) // DAY * DAY
        f[d] = f.get(d, 0.0) + float(r)
    return {"t": a[:, 0].astype(np.int64), "o": a[:, 1], "h": a[:, 2], "l": a[:, 3],
            "c": a[:, 4], "f": np.array([f.get(int(t), 0.0) for t in a[:, 0]])}


def states(c, n_in=55, n_out=20, mode="LS"):
    """+1 long / -1 short / 0 flat, decided on each close."""
    s = np.zeros(len(c)); st = 0
    for i in range(n_in, len(c)):
        hi_in, lo_in = c[i - n_in:i].max(), c[i - n_in:i].min()
        hi_out, lo_out = c[i - n_out:i].max(), c[i - n_out:i].min()
        if st == 1 and c[i] < lo_out: st = 0
        elif st == -1 and c[i] > hi_out: st = 0
        if st == 0:
            if mode in ("L", "LS") and c[i] > hi_in: st = 1
            elif mode in ("S", "LS") and c[i] < lo_in: st = -1
        s[i] = st
    return s


def simulate(x, s, lev="1", start=0):
    """Sleeve equity path. Position s[t] decided at close t, held open t+1 → open t+2.
    Returns daily returns (fraction of sleeve equity) and liquidation count."""
    o, h, l, c, f = x["o"], x["h"], x["l"], x["c"], x["f"]
    n = len(c)
    rets, liq = [], 0
    pos, size, entry = 0.0, 0.0, None
    lr = np.diff(np.log(c)); vol = np.full(n, np.nan)
    for i in range(21, n): vol[i] = lr[i - 20:i].std(ddof=1) * np.sqrt(365)
    for t in range(start, n - 2):
        want = s[t]
        r = 0.0
        if want != pos:                                    # trade at open t+1
            if pos != 0: r -= size * SIDE
            if want != 0:
                if lev == "VOL":
                    size = float(np.clip(0.5 / vol[t], 0.25, 3.0)) if vol[t] == vol[t] else 1.0
                else:
                    size = float(lev)
                r -= size * SIDE
                entry = o[t + 1]
            else:
                size, entry = 0.0, None
            pos = want
        if pos != 0:
            j = t + 1                                        # the day held: open j → open j+1
            move = (o[j + 1] / o[j] - 1) if j + 1 < n else 0.0
            # liquidation: adverse wick from ENTRY beyond margin
            if size > 1.0:
                lim = 1.0 / size - 0.005
                adverse = (entry - l[j]) / entry if pos > 0 else (h[j] - entry) / entry
                if adverse >= lim:
                    rets.append(r - 1.0 + 1e-9)             # sleeve margin gone
                    liq += 1
                    pos, size, entry = 0.0, 0.0, None
                    continue            # flat until the rule's state changes
            r += size * pos * move - size * pos * f[j]      # long pays funding, short receives
        rets.append(r)
    return np.array(rets), liq


def stats(r):
    eq = np.cumprod(1 + np.maximum(r, -1.0)); yrs = len(r) / 365
    peak = np.maximum.accumulate(eq)
    sd = r.std(ddof=1)
    return {"cagr": (eq[-1] ** (1 / yrs) - 1) * 100 if eq[-1] > 0 else -100.0,
            "mdd": (eq / peak - 1).min() * 100, "sharpe": r.mean() / sd * np.sqrt(365) if sd else 0,
            "x": eq[-1]}


def fmt(d):
    return f"CAGR {d['cagr']:+7.1f}%  MDD {d['mdd']:6.1f}%  Sharpe {d['sharpe']:5.2f}  x{d['x']:8.2f}"


def main():
    X = {b: load(b) for b in ("BTC", "ETH")}
    # common calendar from ETH's listing + 60 days warm-up
    t0 = int(X["ETH"]["t"][60])
    for b in X:
        X[b]["start"] = int(np.searchsorted(X[b]["t"], t0))
    n_common = min(len(X[b]["t"]) - X[b]["start"] - 2 for b in X)
    split = n_common // 2
    print(f"period {time.strftime('%Y-%m-%d', time.gmtime(t0/1000))} → {time.strftime('%Y-%m-%d', time.gmtime(int(X['BTC']['t'][-1])/1000))}, {n_common} days; halves split at day {split}")
    bh = []
    for b, x in X.items():
        st = x["start"]
        r = (x["o"][st + 2:] / x["o"][st + 1:-1] - 1) - x["f"][st + 1:-1]    # a held perp pays funding
        bh.append(r[:n_common])
    print("buy&hold perp 50/50:", fmt(stats((bh[0] + bh[1]) / 2)))
    rng = np.random.default_rng(11)
    for mode, name in (("L", "P1 long only"), ("LS", "P2 long+short"), ("S", "P3 short only")):
        print(f"\n════ {name} ════")
        for lev in ("1", "2", "3", "VOL"):
            sleeves, liqs = [], 0
            for b, x in X.items():
                s = states(x["c"], mode=mode)
                r, lq = simulate(x, s, lev, start=x["start"])
                sleeves.append(r[:n_common]); liqs += lq
            book = (sleeves[0] + sleeves[1]) / 2
            h1, h2 = stats(book[:split]), stats(book[split:])
            print(f"  {lev:>3}x  {fmt(stats(book))}  liquidations {liqs}  | halves CAGR {h1['cagr']:+.1f}% / {h2['cagr']:+.1f}%")
        # rotation null at 1x
        pos = {}; ret = {}
        for b, x in X.items():
            st = x["start"]
            pos[b] = states(x["c"], mode=mode)[st:st + n_common]
            ret[b] = (x["o"][st + 2:st + 2 + n_common] / x["o"][st + 1:st + 1 + n_common] - 1)
            ret[b + "f"] = x["f"][st + 1:st + 1 + n_common]
        def book1(shift, pos=pos, ret=ret):
            rs = []
            for b in X:
                p = np.roll(pos[b], shift); tr = np.abs(np.diff(np.insert(p, 0, 0.0)))
                rs.append(p * ret[b] - p * ret[b + "f"] - tr * SIDE)
            return (rs[0] + rs[1]) / 2
        act = stats(book1(0))["sharpe"]
        null = np.array([stats(book1(int(rng.integers(90, n_common - 90))))["sharpe"] for _ in range(2000)])
        print(f"  rotation null (1x): Sharpe {act:.2f} vs null median {np.median(null):.2f}, p95 {np.quantile(null,.95):.2f} → p={np.mean(null >= act):.3f}")


if __name__ == "__main__":
    main()
