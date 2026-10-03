"""
🏆 2026-10-03 — the owner: 「base on all strategy i have and indicator you must
combine and find a ultimate signal that must can earn money」.

Nothing can be promised to earn money. What can be done is to combine what
the evidence supports and test the combination the hard way. PRE-REGISTERED —
this docstring was written while the data was still downloading, before any
number below existed; results are appended under RESULTS, never edited in.

Not combined, because already measured here (not re-run):
  · confluence of the live crypto boards — the engine-count watchlist,
    803 recorded picks, -1.48% vs its null at 24h
  · an additive indicator scorecard — 8/8 variants straddle zero (rival_score)
  · zones, flips, S2, vegas, thrust, OI radar — each no edge or negative

H1  S7 dip-buying on the point-in-time top 40, ONLY while BTC's S9 state is
    long (55-day breakout, not yet below the 20-day low). Mechanism: S7's PIT
    losses were crashes in whatever was hot; S9's is the one validated crypto
    regime. PASS: clustered CI lower bound > 0, both halves > 0, and above a
    regime-matched null (same coin, same hold, random day inside the regime).
H2  S6 dips, ONLY while SPY closes above its 200-day average. Mechanism: S6's
    losing years were the bear markets (2018, 2022). PASS: as H1, and not
    worse per trade than S6 unfiltered.
H3  The portfolio, 50/50 capital rebalanced monthly:
      crypto sleeve = S9 on BTC+ETH spot (50/50 inside the sleeve)
      stock sleeve  = S6 (H2 instead if H2 passed), a 10-slot book
    with H1 as a third sleeve (1/3 each) ONLY if H1 passed.
    PASS: Sharpe above each sleeve alone, max drawdown smaller than the worse
    sleeve's, >= 75% of calendar years positive, both halves positive.
H4  "Every indicator": a cross-sectional daily composite on the PIT top 40 of
    RSI(2), RSI(14), MACD histogram/price, stochastic %K(14), distance to
    SMA200, SMA20 slope, ATR%(14), 5d/30d turnover ratio, 7d and 28d return.
    Z-scored across coins each decision day; weights = each indicator's rank
    IC with the next-5-day return over the TRAILING 365 days only (windows
    that had ended), so nothing comes from the future. Every 5th day: long the
    top 5 for 5 days, measured as picked MINUS the same day's universe mean,
    net of 0.21% round trip + real funding. PASS: CI lower bound > 0 and both
    halves > 0.

Costs: crypto perps 0.21% round trip + real funding (as the PIT lab); BTC/ETH
spot 0.15% a side; US 0.06% round trip (maker both ways — S6's binding
assumption: post-only entries).

Usage: SP=app/research_cache/ultimate python labs/ultimate_20261003.py [h1 h2 h3 h4]

RESULTS (appended after the run; the hypotheses above were not edited)
  H1 FAILS  S7 PIT, BTC regime on: n=232, +0.77%/trade CI [-2.13, +3.67], first
            half -0.29%; a random day in the same regime did +1.82% — the dip
            does 1.05%/trade WORSE than no signal. (S7 PIT all: +1.268%, as 09-27.)
  H2 PASSES, barely: S6 +0.283% [+0.195, +0.371] n=11,941 → gated +0.292%
            [+0.208, +0.376]; the skipped trades still averaged +0.189%, and 2022
            got worse (-1.23% vs -0.25%). The filter is nearly nothing; S6 is the edge.
  H3 PASSES 2018-03 → 2026-10, 50/50 monthly:
              crypto S9 BTC+ETH   CAGR +36.3%  MDD -37.4%  Sharpe 1.05
              stock  H2 10-slot   CAGR  +4.5%  MDD -14.8%  (4.7 of 10 slots used)
              PORTFOLIO           CAGR +21.3%  MDD -22.5%  Sharpe 1.07  x5.25
              years 18:-14 19:+36 20:+81 21:+53 22:-14 23:+25 24:+35 25:+5 26:+6
              halves +28.8% / +14.3% · monthly correlation of the sleeves +0.08
            Robustness (not used to choose): S6 unfiltered +20.8%/-24.1%/1.03;
            double costs +19.4%/-23.4%/0.99.
            Caveats: S9 was chosen on this same BTC/ETH history (beat its rotation
            null, p≈0.02-0.03, mid-plateau) — so this is not out of sample for it;
            most of the CAGR is 2019-2021; 2025-26 were +5% / +6%.
  H4 FAILS  10 indicators IC-weighted walk-forward, 272 rebalances from 2023-01:
            edge +0.17%/5d CI [-0.36, +0.69]; first half -0.59% (CI below 0),
            second +0.93% — the weights flip with the regime. Long-only x0.38,
            MDD -82%.
"""
import glob
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import search_20260927_pit as P  # noqa: E402  (reads $SP)

SP = os.environ["SP"]
DAY = 86400000
US_COST = 0.06 / 100            # round trip, fraction
SPOT_SIDE = 0.0015
RNG = np.random.default_rng(20261003)


# ── shared ─────────────────────────────────────────────────────────────────
def year_of(ms):
    return time.strftime("%Y", time.gmtime(ms / 1000))


def ci_mean(v, keys):
    v = np.asarray(v, dtype=float)
    ci = P.clustered_ci(v, keys)
    return v.mean(), ci


def line(name, v, keys):
    v = np.asarray(v, dtype=float)
    if len(v) < 10:
        return f"{name:38} n={len(v)}"
    m, ci = ci_mean(v, keys)
    c = f"[{ci[0]:+.3f}, {ci[1]:+.3f}]" if ci else "(no CI)"
    return (f"{name:38} n={len(v):<5} mean {m:+.3f}%  median {np.median(v):+.3f}%  "
            f"win {100 * np.mean(v > 0):4.1f}%  CI {c}")


def curve(daily):
    """daily: list of (day_ms, return) in date order → stats."""
    r = np.array([x[1] for x in daily])
    eq = np.cumprod(1 + r)
    peak = np.maximum.accumulate(eq)
    yrs = (daily[-1][0] - daily[0][0]) / DAY / 365.25
    sd = r.std(ddof=1)
    per_year = {}
    for (d, x) in daily:
        per_year.setdefault(year_of(d), []).append(x)
    return {"cagr": (eq[-1] ** (1 / yrs) - 1) * 100 if eq[-1] > 0 else -100.0,
            "mdd": (eq / peak - 1).min() * 100,
            "sharpe": r.mean() / sd * math.sqrt(365) if sd else 0.0,
            "x": eq[-1],
            "years": {y: (np.prod(1 + np.array(v)) - 1) * 100 for y, v in sorted(per_year.items())}}


def fmt_curve(name, st):
    ys = " ".join(f"{y[2:]}:{v:+.0f}%" for y, v in st["years"].items())
    return (f"{name:26} CAGR {st['cagr']:+6.1f}%  MDD {st['mdd']:6.1f}%  Sharpe {st['sharpe']:.2f}  "
            f"x{st['x']:.2f}\n{'':26} {ys}")


# ── BTC regime (S9's state machine, on Binance spot) ──────────────────────
def load_spot(b):
    a = np.array(json.load(open(f"{SP}/spot_{b}.json")), dtype=float)
    return {"t": a[:, 0].astype(np.int64), "o": a[:, 1], "c": a[:, 4]}


def donchian_state(c, n_in=55, n_out=20):
    s = np.zeros(len(c))
    on = False
    for i in range(max(n_in, n_out), len(c)):
        if not on and c[i] > c[i - n_in:i].max():
            on = True
        elif on and c[i] < c[i - n_out:i].min():
            on = False
        s[i] = on
    return s


def btc_regime():
    """{day_ms: True/False} — S9 on BTC as of that day's close."""
    x = load_spot("BTC")
    s = donchian_state(x["c"])
    return {int(t): bool(v) for t, v in zip(x["t"], s, strict=True)}


# ── H1 ─────────────────────────────────────────────────────────────────────
def h1():
    bars, fund = P.load_bars(), P.load_funding()
    fmed = P.funding_median(fund)
    reg = btc_regime()
    cache, pit = {}, []
    for b, x in bars.items():
        for t in P.s7_trades(b, x):
            d = t["sig"] + DAY
            if d not in cache:
                cache[d] = P.pit_members(bars, d)
            if b in cache[d]:
                pit.append(t)
    on = [t for t in pit if reg.get(t["sig"]) is True]
    off = [t for t in pit if reg.get(t["sig"]) is False]
    nets = lambda trs: [P.net(t, fund, fmed)[0] * 100 for t in trs]   # noqa: E731
    print("\n════ H1 · S7 point-in-time, gated by BTC's S9 state ════")
    print(line("S7 PIT (all)", nets(pit), [t["sig"] for t in pit]))
    print(line("  BTC regime ON  (H1)", nets(on), [t["sig"] for t in on]))
    print(line("  BTC regime OFF", nets(off), [t["sig"] for t in off]))
    mid = np.median([t["sig"] for t in on])
    a = [t for t in on if t["sig"] < mid]
    b2 = [t for t in on if t["sig"] >= mid]
    print(line("  H1 first half", nets(a), [t["sig"] for t in a]))
    print(line("  H1 second half", nets(b2), [t["sig"] for t in b2]))
    # regime-matched null: same coin, same hold, random day with close > SMA200
    # AND BTC regime on
    pool, nl = {}, []
    for t in on:
        x = bars[t["b"]]
        if t["b"] not in pool:
            s200 = P.sma(x["c"], 200)
            pool[t["b"]] = [i for i in range(230, len(x["c"]) - 2)
                            if x["c"][i] > s200[i] and reg.get(int(x["t"][i])) is True]
        idx = pool[t["b"]]
        for _ in range(20):
            if not idx:
                break
            i = idx[RNG.integers(len(idx))]
            j, k = i + 1, i + 1 + t["hold"]
            if k >= len(x["c"]):
                continue
            nl.append({"b": t["b"], "sig": int(x["t"][i]), "t0": int(x["t"][j]) + DAY,
                       "t1": int(x["t"][k]) + DAY, "p0": float(x["c"][j]),
                       "p1": float(x["c"][k]), "hold": t["hold"]})
    rn = nets(nl)
    print(line("  regime-matched NULL", rn, [t["sig"] for t in nl]))
    print(f"  H1 edge over its null: {np.mean(nets(on)) - np.mean(rn):+.3f}%/trade")
    for name, trs in (("S7 PIT 5-slot book", pit), ("H1 5-slot book", on)):
        ev = P.portfolio(trs, fund, fmed)
        st = P.curve_stats(ev, min(t["t0"] for t in trs), max(t["t1"] for t in trs))
        print(f"  {name:22} CAGR {st['cagr']:+.1f}%  MDD {st['mdd']:.1f}%  x{st['final']:.2f}")
    v = nets(on)
    _, ci = ci_mean(v, [t["sig"] for t in on])
    passed = bool(ci and ci[0] > 0 and np.mean(nets(a)) > 0 and np.mean(nets(b2)) > 0
                  and np.mean(v) > np.mean(rn))
    print(f"  H1 {'PASSES' if passed else 'FAILS'} its pre-registered test")
    # its daily book, for H3 (entry at the close of j, exit at the close of k)
    series = {b: {"t": x["t"], "c": x["c"]} for b, x in bars.items()}
    pidx = {b: {int(tt): i for i, tt in enumerate(x["t"])} for b, x in bars.items()}
    for t in on:
        t["j"] = pidx[t["b"]][t["t0"] - DAY]
        t["k"] = pidx[t["b"]][t["t1"] - DAY]
    sleeve = daily_book(series, on, 5, lambda t: P.FEE + P.funding_cost(fund, fmed, t["b"], t["t0"], t["t1"]))
    return passed, sleeve


# ── US (S6) ────────────────────────────────────────────────────────────────
def load_us():
    out = {}
    for fn in sorted(glob.glob(f"{SP}/us/*.json")):
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) > 800:
            day = (a[:, 0].astype(np.int64) * 1000) // DAY * DAY
            out[os.path.basename(fn)[:-5]] = {"t": day, "c": a[:, 4]}
    return out


def s6_trades(us, regime=None):
    """Connors RSI(2) as S6 runs it: close > SMA200, RSI(2) < 10, enter at the
    NEXT close, exit at the first close above SMA5, cap 10 days."""
    out = []
    for sym, x in us.items():
        c, t = x["c"], x["t"]
        r, s200, s5 = P.rsi2(c), P.sma(c, 200), P.sma(c, 5)
        i = 210
        while i < len(c) - 12:
            if not (c[i] > s200[i] and r[i] < 10):
                i += 1
                continue
            if regime is not None and regime.get(int(t[i])) is not True:
                i += 1
                continue
            j = i + 1
            k = j + 1
            while k < len(c) - 1 and not (c[k] > s5[k]) and k - j < 10:
                k += 1
            out.append({"b": sym, "sig": int(t[i]), "j": j, "k": k,
                        "ret": (c[k] / c[j] - 1) - US_COST})
            i = k + 1
    return out


def spy_regime(us):
    x = us["SPY"]
    s200 = P.sma(x["c"], 200)
    return {int(t): bool(c > s) for t, c, s in zip(x["t"], x["c"], s200, strict=True) if not np.isnan(s)}


def h2(us):
    reg = spy_regime(us)
    base = s6_trades(us)
    gated = s6_trades(us, reg)
    pc = lambda trs: [t["ret"] * 100 for t in trs]   # noqa: E731
    print("\n════ H2 · S6 gated by SPY above its 200-day ════")
    print(line("S6 (all)", pc(base), [t["sig"] for t in base]))
    print(line("  SPY regime ON (H2)", pc(gated), [t["sig"] for t in gated]))
    off = [t for t in base if reg.get(t["sig"]) is False]
    print(line("  SPY regime OFF", pc(off), [t["sig"] for t in off]))
    for name, trs in (("S6", base), ("H2", gated)):
        mid = np.median([t["sig"] for t in trs])
        print(line(f"  {name} first half", pc([t for t in trs if t["sig"] < mid]),
                   [t["sig"] for t in trs if t["sig"] < mid]))
        print(line(f"  {name} second half", pc([t for t in trs if t["sig"] >= mid]),
                   [t["sig"] for t in trs if t["sig"] >= mid]))
        by = {}
        for t in trs:
            by.setdefault(year_of(t["sig"]), []).append(t["ret"] * 100)
        print(f"  {name} by year: " + " ".join(f"{y[2:]}:{np.mean(v):+.2f}" for y, v in sorted(by.items())))
    # null: same ticker, same hold, random day with close > SMA200 (and, for
    # H2, inside the regime) — entry/exit at closes like the rule
    for name, trs, need in (("S6", base, None), ("H2", gated, reg)):
        nl = []
        pool = {}
        for t in trs:
            x = us[t["b"]]
            if t["b"] not in pool:
                s200 = P.sma(x["c"], 200)
                pool[t["b"]] = [i for i in range(210, len(x["c"]) - 12)
                                if x["c"][i] > s200[i] and (need is None or need.get(int(x["t"][i])) is True)]
            idx = pool[t["b"]]
            hold = t["k"] - t["j"]
            for _ in range(10):
                if not idx:
                    break
                i = idx[RNG.integers(len(idx))]
                nl.append((x["c"][i + 1 + hold] / x["c"][i + 1] - 1 - US_COST) * 100)
        print(f"  {name} edge over its null: {np.mean(pc(trs)) - np.mean(nl):+.3f}%/trade "
              f"(null {np.mean(nl):+.3f}%)")
        if name == "H2":
            h2_null = np.mean(nl)
    v = pc(gated)
    _, ci = ci_mean(v, [t["sig"] for t in gated])
    mid = np.median([t["sig"] for t in gated])
    passed = bool(ci and ci[0] > 0
                  and np.mean([t["ret"] for t in gated if t["sig"] < mid]) > 0
                  and np.mean([t["ret"] for t in gated if t["sig"] >= mid]) > 0
                  and np.mean(v) > h2_null and np.mean(v) >= np.mean(pc(base)))
    print(f"  H2 {'PASSES' if passed else 'FAILS'} its pre-registered test")
    return base, gated, passed


def daily_book(series, trs, slots, cost_of):
    """Daily mark-to-market, equal-slot compounding book over the union of the
    series' dates. A trade enters at the close of index j (1/slots of equity
    at that moment) and leaves at the close of index k, paying cost_of(t) on
    the way out. Signals arriving with the book full are skipped; ties are
    alphabetical — no hindsight priority."""
    dates = sorted({int(d) for x in series.values() for d in x["t"]})
    idx = {s2: {int(d): i for i, d in enumerate(x["t"])} for s2, x in series.items()}
    by_entry = {}
    for t in trs:
        by_entry.setdefault(int(series[t["b"]]["t"][t["j"]]), []).append(t)
    cash, open_, eq_prev, daily = 1.0, [], 1.0, []
    for d in dates:
        keep = []
        for p in open_:
            x = series[p["b"]]
            i = idx[p["b"]].get(d)
            if i is not None and i > p["j"]:
                p["v"] *= x["c"][i] / x["c"][i - 1]
                if i >= p["k"]:
                    cash += p["v"] * (1 - p["cost"])
                    continue
            keep.append(p)
        open_ = keep
        eq = cash + sum(p["v"] for p in open_)
        for t in sorted(by_entry.get(d, []), key=lambda t: t["b"]):
            if len(open_) >= slots:
                break
            v = eq / slots
            cash -= v
            open_.append({"b": t["b"], "j": t["j"], "k": t["k"], "v": v, "cost": cost_of(t)})
        daily.append((d, eq / eq_prev - 1))
        eq_prev = eq
    return daily


# ── H3 ─────────────────────────────────────────────────────────────────────
def s9_daily():
    """50/50 BTC+ETH spot Donchian 55/20; return of calendar day d = open d →
    open d+1 with the position decided at the close of d-1."""
    sleeves = []
    for b in ("BTC", "ETH"):
        x = load_spot(b)
        s = donchian_state(x["c"])
        o, t = x["o"], x["t"]
        m = {}
        for i in range(1, len(o) - 1):
            pos, prev = s[i - 1], (s[i - 2] if i >= 2 else 0.0)
            m[int(t[i])] = pos * (o[i + 1] / o[i] - 1) - abs(pos - prev) * SPOT_SIDE
        sleeves.append(m)
    days = sorted(set(sleeves[0]) & set(sleeves[1]))
    return [(d, (sleeves[0][d] + sleeves[1][d]) / 2) for d in days]


def mix(sleeves, weights, start, end):
    """Calendar-day portfolio, rebalanced to `weights` on the 1st of each
    month. A sleeve with no entry for a day (US weekends) returns 0."""
    maps = [dict(s) for s in sleeves]
    w = list(weights)
    out, month = [], None
    d = start
    while d <= end:
        mth = time.strftime("%Y-%m", time.gmtime(d / 1000))
        if mth != month:
            w, month = list(weights), mth
        rs = [m.get(d, 0.0) for m in maps]
        port = sum(wi * ri for wi, ri in zip(w, rs, strict=True))
        tot = sum(wi * (1 + ri) for wi, ri in zip(w, rs, strict=True))
        w = [wi * (1 + ri) / tot for wi, ri in zip(w, rs, strict=True)]
        out.append((d, port))
        d += DAY
    return out


def h3(us, s6_base, s6_gated, h2_passed, h1_sleeve=None):
    crypto = s9_daily()
    stock = daily_book(us, s6_gated if h2_passed else s6_base, 10, lambda t: US_COST)
    start = max(crypto[200][0], stock[0][0])          # S9 after its SMA200-era warm-up
    end = min(crypto[-1][0], stock[-1][0])
    cut = lambda s: [x for x in s if start <= x[0] <= end]   # noqa: E731
    print("\n════ H3 · the portfolio ════")
    print(f"window {time.strftime('%Y-%m-%d', time.gmtime(start / 1000))} → "
          f"{time.strftime('%Y-%m-%d', time.gmtime(end / 1000))} · stock sleeve = {'H2' if h2_passed else 'S6'}")
    sleeves = [mix([crypto], [1.0], start, end), mix([stock], [1.0], start, end)]
    names = ["crypto: S9 BTC+ETH", "stock: " + ("H2" if h2_passed else "S6") + " 10-slot"]
    if h1_sleeve is not None:
        sleeves.append(mix([h1_sleeve], [1.0], start, end))
        names.append("crypto dips: H1")
    for nm, s in zip(names, sleeves, strict=True):
        print(fmt_curve(nm, curve(s)))
    k = len(sleeves)
    port = mix([cut(crypto), cut(stock)] + ([cut(h1_sleeve)] if h1_sleeve is not None else []),
               [1.0 / k] * k, start, end)
    st = curve(port)
    print(fmt_curve(f"PORTFOLIO 1/{k} each", st))
    mid = start + (end - start) // 2
    h_a = curve([x for x in port if x[0] < mid])
    h_b = curve([x for x in port if x[0] >= mid])
    print(f"{'':26} halves: CAGR {h_a['cagr']:+.1f}% / {h_b['cagr']:+.1f}%  "
          f"years positive {sum(v > 0 for v in st['years'].values())}/{len(st['years'])}")
    # correlation of monthly returns between the first two sleeves
    def monthly(s):
        m = {}
        for d, r in s:
            key = time.strftime("%Y-%m", time.gmtime(d / 1000))
            m[key] = m.get(key, 1.0) * (1 + r)
        return {k2: v - 1 for k2, v in m.items()}
    a, b = monthly(sleeves[0]), monthly(sleeves[1])
    ks = sorted(set(a) & set(b))
    print(f"{'':26} monthly correlation crypto vs stock: "
          f"{np.corrcoef([a[x] for x in ks], [b[x] for x in ks])[0, 1]:+.2f}")
    alone = [curve(x) for x in sleeves]
    passed = (all(st["sharpe"] > q["sharpe"] for q in alone)
              and st["mdd"] > min(q["mdd"] for q in alone)
              and sum(v > 0 for v in st["years"].values()) >= 0.75 * len(st["years"])
              and h_a["cagr"] > 0 and h_b["cagr"] > 0)
    print(f"  H3 {'PASSES' if passed else 'FAILS'} its pre-registered test")
    return port, sleeves, passed


# ── H4 ─────────────────────────────────────────────────────────────────────
def wilder(x, n):
    out = np.full(len(x), np.nan)
    if len(x) <= n:
        return out
    a = np.mean(x[1:n + 1])
    out[n] = a
    for i in range(n + 1, len(x)):
        a = (a * (n - 1) + x[i]) / n
        out[i] = a
    return out


def ema(x, n):
    out = np.empty(len(x))
    k = 2 / (n + 1)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = x[i] * k + out[i - 1] * (1 - k)
    return out


FEATURES = ("rsi2", "rsi14", "macd", "stoch", "d200", "slope20", "atr", "turn", "r7", "r28")


def features(x):
    c, h, l, v = x["c"], x["h"], x["l"], x["v"]
    d = np.diff(c, prepend=c[0])
    up, dn = np.clip(d, 0, None), np.clip(-d, 0, None)
    au, ad = wilder(up, 14), wilder(dn, 14)
    rsi14 = 100 - 100 / (1 + au / np.where(ad == 0, 1e-12, ad))
    macd = ema(c, 12) - ema(c, 26)
    hist = (macd - ema(macd, 9)) / c
    lo14 = np.array([l[max(0, i - 13):i + 1].min() for i in range(len(c))])
    hi14 = np.array([h[max(0, i - 13):i + 1].max() for i in range(len(c))])
    stoch = (c - lo14) / np.where(hi14 - lo14 == 0, np.nan, hi14 - lo14) * 100
    s200, s20 = P.sma(c, 200), P.sma(c, 20)
    tr = np.maximum(h - l, np.maximum(abs(h - np.roll(c, 1)), abs(l - np.roll(c, 1))))
    tr[0] = h[0] - l[0]
    atr = wilder(tr, 14) / c
    v5, v30 = P.sma(v, 5), P.sma(v, 30)
    out = {"rsi2": P.rsi2(c), "rsi14": rsi14, "macd": hist, "stoch": stoch,
           "d200": c / s200 - 1, "slope20": s20 / np.roll(s20, 5) - 1, "atr": atr,
           "turn": v5 / np.where(v30 == 0, np.nan, v30),
           "r7": c / np.roll(c, 7) - 1, "r28": c / np.roll(c, 28) - 1}
    for k in ("slope20", "r7", "r28"):
        out[k][:30] = np.nan
    return out


def rank(a):
    r = np.empty(len(a))
    r[np.argsort(a, kind="mergesort")] = np.arange(len(a))
    return r


def h4(hold=5, top=5, lookback_days=365):
    bars, fund = P.load_bars(), P.load_funding()
    fmed = P.funding_median(fund)
    feat = {b: features(x) for b, x in bars.items()}
    pos = {b: {int(t): i for i, t in enumerate(x["t"])} for b, x in bars.items()}
    btc_t = [int(t) for t in bars["BTC"]["t"]]
    days = btc_t[240::hold]
    rec = []                       # (day, {feature: ic}, picked_net, universe_net, picked)
    for D in days:
        members = P.pit_members(bars, D + DAY)
        rows = []
        for b in members:
            i = pos[b].get(D)
            x = bars[b]
            if i is None or i + 1 + hold >= len(x["t"]):
                continue
            fv = [feat[b][k][i] for k in FEATURES]
            if any(not np.isfinite(v) for v in fv):
                continue
            t0, t1 = int(x["t"][i + 1]), int(x["t"][i + 1 + hold])
            g = x["o"][i + 1 + hold] / x["o"][i + 1] - 1
            f = P.funding_cost(fund, fmed, b, t0, t1)
            rows.append((b, fv, g - P.FEE - f, g))
        if len(rows) < top * 3:
            continue
        F = np.array([r[1] for r in rows])
        Z = (F - F.mean(0)) / np.where(F.std(0) == 0, 1, F.std(0))
        y = np.array([r[3] for r in rows])          # gross forward return for the IC
        ry = rank(y)
        ics = {k: float(np.corrcoef(rank(Z[:, n]), ry)[0, 1]) for n, k in enumerate(FEATURES)}
        rec.append({"D": D, "Z": Z, "net": np.array([r[2] for r in rows]),
                    "names": [r[0] for r in rows], "ics": ics})
    out = []
    for n, r in enumerate(rec):
        past = [q for q in rec[:n] if q["D"] + (hold + 1) * DAY <= r["D"]
                and q["D"] >= r["D"] - lookback_days * DAY]
        if len(past) < 50:
            continue
        w = np.array([np.nanmean([q["ics"][k] for q in past]) for k in FEATURES])
        score = r["Z"] @ w
        pick = np.argsort(-score)[:top]
        out.append({"D": r["D"], "picked": float(r["net"][pick].mean()), "univ": float(r["net"].mean()),
                    "w": dict(zip(FEATURES, np.round(w, 3), strict=True)),
                    "who": [r["names"][i] for i in pick]})
    edge = [(o["picked"] - o["univ"]) * 100 for o in out]
    keys = [o["D"] for o in out]
    print("\n════ H4 · every indicator, IC-weighted, walk-forward (PIT top 40) ════")
    print(f"{len(out)} rebalances of {hold} days from "
          f"{time.strftime('%Y-%m-%d', time.gmtime(out[0]['D'] / 1000))}")
    print(line("picked minus universe (net)", edge, keys))
    print(line("picked, absolute (net)", [o["picked"] * 100 for o in out], keys))
    print(line("universe, absolute (net)", [o["univ"] * 100 for o in out], keys))
    h = len(edge) // 2
    print(line("  edge first half", edge[:h], keys[:h]))
    print(line("  edge second half", edge[h:], keys[h:]))
    print("  last weights:", out[-1]["w"])
    eq = np.cumprod([1 + o["picked"] for o in out])
    print(f"  long-only book (top {top}, {hold}-day holds, compounding): x{eq[-1]:.2f}, "
          f"MDD {(eq / np.maximum.accumulate(eq) - 1).min() * 100:.1f}%")
    _, ci = ci_mean(edge, keys)
    passed = bool(ci and ci[0] > 0 and np.mean(edge[:h]) > 0 and np.mean(edge[h:]) > 0)
    print(f"  H4 {'PASSES' if passed else 'FAILS'} its pre-registered test")
    return out, passed


def main():
    which = sys.argv[1:] or ["h1", "h2", "h3", "h4"]
    us = load_us() if {"h2", "h3"} & set(which) else None
    h1_pass, h1_sleeve = (h1() if ("h1" in which or "h3" in which) else (False, None))
    base = gated = None
    h2_pass = False
    if "h2" in which or "h3" in which:
        base, gated, h2_pass = h2(us)
    if "h3" in which:
        h3(us, base, gated, h2_pass, h1_sleeve if h1_pass else None)
    if "h4" in which:
        h4()


if __name__ == "__main__":
    main()
