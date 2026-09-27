"""
📈 2026-09-27 — the one candidate that survived: a 55/20-day breakout on BTC
and ETH SPOT. Two coins that were #1 and #2 for the whole sample, so nothing
here can be a survivor list; Binance spot since 2017-08 (two full cycles).

Pre-registered: T1 close>SMA200, T2 SMA50>SMA200, T3 Donchian 55/20, M1 S7's
rule on BTC/ETH. Signal on the close, position from the next open, 0.30% round
trip. Null = the rule's own in/out series rotated against the returns.

2018-03 → 2026-09 (after SMA200 warm-up), 50/50 BTC+ETH:
                    CAGR     MDD     Sharpe   vs rotation null
  buy & hold       +23.5%  -81.9%    0.66
  T1 SMA200        +33.3%  -62.4%    0.85     p=0.128 / 0.057 (BTC / ETH)
  T2 golden cross  +20.9%  -73.0%    0.64     p=0.295 / 0.225
  T3 Donchian      +36.3%  -37.4%    1.05     p=0.034 / 0.021; book p=0.019
  M1 S7 on majors   +4.3%  -45.7%    0.32     p=0.512 / 0.272

T3 robustness (decided after it passed, used ONLY to ask plateau-or-peak):
  · every in/out setting from 20-100 / 10-50 days: CAGR +25..45%, Sharpe
    0.83-1.07, MDD -24..-56% — all beat buy & hold; 55/20 is mid-plateau
  · trades BTC n=31 win 58% median +2.6% worst -16%; ETH n=29 win 55%
    median +3.7% worst -18%; top 3 trades = 60-67% of gross gains
  · years: 2018 -20% (B&H -76%), 2022 -23% (B&H -66%); lags every bull year;
    2025 +3.6%, 2026 -2.1% — flat for the last ~20 months
  · +1 day execution delay: CAGR +38.5%; 2x costs: +34.9%
  · 2022-2026 on SPOT +12.6%/yr MDD -27%; on PERPS with real funding +8.8%/yr
    (a permanently long perp paid ~30% funding since 2022) — run it on spot

Usage:  SP=... python labs/search_20260927_trend.py
"""

import json
import os
import time

import numpy as np

SIDE = 0.0015
DAY = 86400000


SP = os.environ["SP"]


def load(b):
    a = np.array(json.load(open(f"{SP}/spot_{b}.json")), dtype=float)
    return {"t": a[:, 0].astype(np.int64), "o": a[:, 1], "h": a[:, 2], "l": a[:, 3], "c": a[:, 4]}


def sma(x, n):
    c = np.cumsum(np.insert(x, 0, 0.0)); out = np.full(len(x), np.nan)
    out[n - 1:] = (c[n:] - c[:-n]) / n; return out


def rsi2(c):
    au = ad = 0.0; out = np.full(len(c), 50.0)
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]; up, dn = max(d, 0.0), max(-d, 0.0)
        au, ad = (up, dn) if i == 1 else ((up + au) / 2, (dn + ad) / 2)
        out[i] = 100 - 100 / (1 + au / (ad if ad else 1e-12))
    return out


def signal(rule, x):
    c = x["c"]; n = len(c); s = np.zeros(n)
    s200, s50, s20 = sma(c, 200), sma(c, 50), sma(c, 20)
    if rule == "T1":
        s = (c > s200).astype(float)
    elif rule == "T2":
        s = (s50 > s200).astype(float)
    elif rule == "T3":
        on = False
        for i in range(55, n):
            if not on and c[i] > c[i - 55:i].max(): on = True
            elif on and c[i] < c[i - 20:i].min(): on = False
            s[i] = on
    elif rule == "M1":
        r = rsi2(c); on = False; held = 0
        for i in range(200, n):
            if on:
                held += 1
                if c[i] > s20[i] or held >= 20: on = False
            elif c[i] > s200[i] and r[i] < 5:
                on = True; held = 0
            s[i] = on
    s[np.isnan(s200)] = 0
    return s


def daily(x, s):
    """Open-to-open returns with position s[t] held from open t+1 to open t+2."""
    o = x["o"]
    ret = o[2:] / o[1:-1] - 1                 # interval starting at open t+1
    pos = s[:-2]
    turn = np.abs(np.diff(np.insert(pos, 0, 0.0)))
    return pos * ret - turn * SIDE, ret, pos


def stats(r, days=365):
    eq = np.cumprod(1 + r); yrs = len(r) / days
    peak = np.maximum.accumulate(eq)
    sd = r.std(ddof=1)
    return {"cagr": (eq[-1] ** (1 / yrs) - 1) * 100, "mdd": (eq / peak - 1).min() * 100,
            "sharpe": r.mean() / sd * np.sqrt(days) if sd else 0.0, "x": eq[-1]}


def fmt(d):
    return f"CAGR {d['cagr']:+6.1f}%  MDD {d['mdd']:6.1f}%  Sharpe {d['sharpe']:.2f}  x{d['x']:.2f}"


def main():
    rng = np.random.default_rng(20260927)
    X = {b: load(b) for b in ("BTC", "ETH")}
    start = 200                                     # SMA200 warm-up
    split = int(np.searchsorted(X["BTC"]["t"], int(time.mktime((2022, 1, 1, 0, 0, 0, 0, 0, 0)) * 1000)))
    for b, x in X.items():
        _, ret, _ = daily(x, np.ones(len(x["c"])))
        print(f"\n{b} buy&hold            {fmt(stats(ret[start:]))}")
        print(f"{b}   halves             1st {fmt(stats(ret[start:split]))}\n{'':21s}2nd {fmt(stats(ret[split:]))}")
    for rule in ("T1", "T2", "T3", "M1"):
        print(f"\n════ {rule} ════")
        both = []
        for b, x in X.items():
            s = signal(rule, x)
            r, ret, pos = daily(x, s)
            r, ret, pos = r[start:], ret[start:], pos[start:]
            st = stats(r)
            # rotation null
            nulls = []
            for _ in range(2000):
                k = rng.integers(90, len(pos) - 90)
                p2 = np.roll(pos, k)
                t2 = np.abs(np.diff(np.insert(p2, 0, 0.0)))
                nulls.append(stats(p2 * ret - t2 * SIDE)["sharpe"])
            nulls = np.array(nulls)
            pval = np.mean(nulls >= st["sharpe"])
            trades = int(np.sum(np.diff(np.insert(pos, 0, 0.0)) > 0))
            print(f"{b}: {fmt(st)}  in-market {pos.mean()*100:.0f}%  entries {trades}  "
                  f"null Sharpe p50 {np.median(nulls):.2f} p95 {np.quantile(nulls, .95):.2f} → p={pval:.3f}")
            h1, h2 = r[:split - start], r[split - start:]
            print(f"      1st half {fmt(stats(h1))}\n      2nd half {fmt(stats(h2))}")
            both.append(r)
        pr = (both[0] + both[1]) / 2
        print(f"50/50 BTC+ETH: {fmt(stats(pr))}   halves: 1st {stats(pr[:split-start])['cagr']:+.1f}%  2nd {stats(pr[split-start:])['cagr']:+.1f}%")




def robustness():
    def donchian(c, n_in, n_out, delay=0):  # noqa: E306
        s = np.zeros(len(c)); on = False
        for i in range(max(n_in, n_out), len(c)):
            if not on and c[i] > c[i - n_in:i].max(): on = True
            elif on and c[i] < c[i - n_out:i].min(): on = False
            s[i] = on
        if delay:
            s = np.concatenate([np.zeros(delay), s[:-delay]])
        return s

    X = {b: load(b) for b in ("BTC", "ETH")}
    START = 200

    def port(n_in, n_out, delay=0, side=SIDE):
        rs = []
        for b, x in X.items():
            s = donchian(x["c"], n_in, n_out, delay)
            o = x["o"]; ret = o[2:] / o[1:-1] - 1; pos = s[:-2]
            turn = np.abs(np.diff(np.insert(pos, 0, 0.0)))
            rs.append((pos * ret - turn * side)[START:])
        return (rs[0] + rs[1]) / 2

    print("① PARAMETER NEIGHBOURHOOD — 50/50 BTC+ETH, CAGR / Sharpe / MDD")
    ins, outs = (20, 40, 55, 70, 100), (10, 20, 30, 50)
    print("        " + "".join(f"exit {m:>3}d            " for m in outs))
    for n in ins:
        cells = []
        for m in outs:
            if m >= n: cells.append(" " * 22); continue
            st = stats(port(n, m))
            cells.append(f"{st['cagr']:+5.1f}% {st['sharpe']:.2f} {st['mdd']:5.0f}%  ")
        print(f"in {n:>3}d " + "".join(cells))
    bh = [x["o"][2:] / x["o"][1:-1] - 1 for x in X.values()]
    bh = ((bh[0] + bh[1]) / 2)[START:]
    print("50/50 buy&hold:", fmt(stats(bh)))

    print("\n② TRADES — 55/20, each coin")
    for b, x in X.items():
        c, o = x["c"], x["o"]
        s = donchian(c, 55, 20)
        trades = []; i = 1
        while i < len(s) - 2:
            if s[i] and not s[i - 1]:
                j = i
                while j < len(s) - 2 and s[j]: j += 1
                p0, p1 = o[i + 1], o[j + 1]
                trades.append((p1 / p0 - 1 - 2 * SIDE, i, j))
                i = j
            i += 1
        r = np.array([z[0] for z in trades]) * 100
        gains = np.sort(r)[::-1]
        top3 = gains[:3].sum() / r[r > 0].sum() * 100
        streak = best = 0
        for v in r:
            streak = streak + 1 if v <= 0 else 0; best = max(best, streak)
        print(f"{b}: n={len(r)} win {np.mean(r>0)*100:.0f}% mean {r.mean():+.1f}% median {np.median(r):+.1f}% "
              f"avg win {r[r>0].mean():+.1f}% avg loss {r[r<=0].mean():+.1f}% best {r.max():+.0f}% worst {r.min():+.0f}% "
              f"hold {np.mean([z[2]-z[1] for z in trades]):.0f}d · top-3 trades = {top3:.0f}% of gross gains · longest losing run {best}")

    print("\n③ BY CALENDAR YEAR — 50/50, T3 vs buy&hold")
    tt = X["BTC"]["t"][2:][START:]
    r = port(55, 20)
    yrs = sorted(set(time.gmtime(v / 1000).tm_year for v in tt))
    for y in yrs:
        m = np.array([time.gmtime(v / 1000).tm_year == y for v in tt])
        print(f"  {y}: T3 {(np.prod(1 + r[m]) - 1) * 100:+7.1f}%   buy&hold {(np.prod(1 + bh[m]) - 1) * 100:+7.1f}%")

    print("\n④ EXECUTION — one extra day of delay, and double the costs")
    print("  as tested        ", fmt(stats(port(55, 20))))
    print("  +1 day delay     ", fmt(stats(port(55, 20, delay=1))))
    print("  2× costs         ", fmt(stats(port(55, 20, side=SIDE * 2))))

    print("\n⑤ ROTATION NULL ON THE 50/50 BOOK (same offset for both sleeves)")
    rng = np.random.default_rng(7)
    pos = {b: donchian(x["c"], 55, 20)[:-2][START:] for b, x in X.items()}
    ret = {b: (x["o"][2:] / x["o"][1:-1] - 1)[START:] for b, x in X.items()}
    def book(shift):
        rs = []
        for b in X:
            p = np.roll(pos[b], shift); tr = np.abs(np.diff(np.insert(p, 0, 0.0)))
            rs.append(p * ret[b] - tr * SIDE)
        return (rs[0] + rs[1]) / 2
    act = stats(book(0))["sharpe"]
    null = np.array([stats(book(int(rng.integers(90, len(pos['BTC']) - 90))))["sharpe"] for _ in range(3000)])
    print(f"  Sharpe {act:.2f} vs null median {np.median(null):.2f}, 95th pct {np.quantile(null, .95):.2f} → p = {np.mean(null >= act):.4f}")


def write_curve(out_path=None):
    """The S9 equity curve the dashboard draws (static/s9_curve.json): the
    55/20 rule 50/50 BTC+ETH spot at 1x vs buy & hold, sampled weekly. A
    BACKTEST, labelled with its span — the forward record is the paper book."""
    out_path = out_path or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                        "static", "s9_curve.json")
    X = {b: load(b) for b in ("BTC", "ETH")}
    start = 200
    rs, bh = [], []
    for x in X.values():
        r, ret, _ = daily(x, signal("T3", x))
        rs.append(r[start:])
        bh.append(ret[start:])
    r = (rs[0] + rs[1]) / 2
    b = (bh[0] + bh[1]) / 2
    eq, eqb = np.cumprod(1 + r), np.cumprod(1 + b)
    t = X["BTC"]["t"][2:][start:]
    idx = list(range(0, len(eq), 7)) + [len(eq) - 1]
    st, sb = stats(r), stats(b)
    doc = {"t": [int(t[i]) for i in idx], "s9": [round(float(eq[i]), 4) for i in idx],
           "bh": [round(float(eqb[i]), 4) for i in idx],
           "s9_cagr": round(st["cagr"], 1), "s9_mdd": round(st["mdd"], 1),
           "bh_cagr": round(sb["cagr"], 1), "bh_mdd": round(sb["mdd"], 1),
           "source": "Binance spot daily, 50/50 BTC+ETH, 1x, 0.30% round trip",
           "lab": "labs/search_20260927_trend.py"}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"))
    return doc


if __name__ == "__main__":
    main()
    robustness()
    write_curve()
