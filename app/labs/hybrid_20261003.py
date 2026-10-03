"""
🧬 2026-10-03 — S9 × S7: can one rule have S9's profit AND S7's win rate?

Owner: 「there is no possibility that is ultimate strategy that take like s9
s7 's good part and make the strategy have the best profit and winning rate
please analyze」.

S9 (BTC/ETH Donchian 55/20) earns by riding long trends: few trades, win
~55-58%, the top 3 trades are 60-67% of the gains. S7 (RSI(2) < 5 above the
200-day, out above the 20-day) wins often (65-73%) but small, and its
point-in-time mean includes zero. Win rate and profit are traded through the
EXIT (take profit sooner → win more, keep less), so "best of both" can only
mean a hybrid that beats S9 on Sharpe AND win rate together. Gating S7 by
BTC's trend already FAILED (labs/ultimate_20261003.py H1).

PRE-REGISTERED — written before any number below existed; results appended
under RESULTS, never edited in:

  H5  dip in the trend, ride the trend — BTC/ETH: enter when S9's state is
      long AND RSI(2) < 10; exit when S9's state goes flat. S7's entry, S9's
      exit. One position per coin.
  H6  core + dip add-on — BTC/ETH: 50% exposure while S9 is long, +50% while
      an S7 trade opened INSIDE the trend is open (S7's own exit, or S9's).
      Never above 1x — spot can hold it.
  H7  H5 on the alts — point-in-time top 40 Bybit perps: enter RSI(2) < 10
      while the coin's OWN 55/20 state is long; exit when it goes flat. Entry
      at the next close; 0.21% round trip + real funding; 5-slot book.
  H8  S9's entry with S7's kind of exit (the trade-off, shown on purpose):
      in on S9's breakout, out at the first of RSI(2) > 90 or S9's own exit;
      back in on the next breakout. Win more, keep less?

PASS for H5/H6/H8 (vs S9 on the same data): Sharpe above S9's AND trade win
rate above S9's, max drawdown no worse than S9's, both halves (2018-21 /
2022-26) positive, and a rotation null on the position series p < 0.05.
PASS for H7: clustered CI lower bound > 0, both halves > 0, above its PIT
null (same coin, same hold, random day with the coin's trend on).

Costs as the labs this extends: BTC/ETH spot 0.15% a side (search_20260927_trend);
perps 0.21% round trip + real funding (search_20260927_pit).

Usage: SP=app/research_cache/ultimate python labs/hybrid_20261003.py

RESULTS (appended after the run; the hypotheses above were not edited)
  BTC+ETH spot 50/50, 2018-03 → 2026-10        CAGR    MDD   Sharpe  win   median  null p
    S9 (baseline)                              +36.3%  -37.4%  1.05  55.4%  +2.58%  0.009
    M1 = S7 on majors (baseline)                +4.3%  -45.7%  0.32  79.3%  +3.56%  0.384
    H5 dip in trend → ride trend               +10.8%  -47.6%  0.55  30.4%  -4.44%  0.182  FAILS
    H6 core 50% + dip add-on 50%               +18.7%  -21.1%  1.02  57.1%  +1.72%  0.013  FAILS (Sharpe)
    H8 breakout in, RSI(2)>90 out               +2.3%  -18.5%  0.28  70.2%  +1.31%  0.298  FAILS
  H7 PIT top-40 perps: n=529, -3.656%/trade CI [-5.886, -1.427], win 18.7%,
     halves -3.38% / -3.92%, -3.86% vs its null; 5-slot book -42.9%/yr, MDD -92%. FAILS
  The trade-off is the whole story: the higher the win rate (M1 79%, H8 70%)
  the less it keeps (+4.3%, +2.3% a year) — S9's gains are a few long trends
  (top 3 = 60-67%), and any exit that "wins more often" cuts exactly those.
  Waiting for a dip inside a trend (H5) buys the dips that END trends (win
  30%). H6 is S9 at half size plus noise. Nothing beats S9 alone here; the
  combination that did improve on it is a DIFFERENT market (S9 + S6, 👑).
"""
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import search_20260927_pit as P  # noqa: E402  (reads $SP)

SP = os.environ["SP"]
DAY = 86400000
SIDE = 0.0015
START = 200
RNG = np.random.default_rng(20261003)


def load(b):
    a = np.array(json.load(open(f"{SP}/spot_{b}.json")), dtype=float)
    return {"t": a[:, 0].astype(np.int64), "o": a[:, 1], "c": a[:, 4]}


def donchian(c, n_in=55, n_out=20):
    s = np.zeros(len(c))
    on = False
    for i in range(max(n_in, n_out), len(c)):
        if not on and c[i] > c[i - n_in:i].max():
            on = True
        elif on and c[i] < c[i - n_out:i].min():
            on = False
        s[i] = on
    return s


def s7_state(c, gate=None, rsi_max=5.0, exit_sma=20, cap=20):
    """S7's position: in at the close when c > SMA200 and RSI(2) < rsi_max
    (and gate[i], when given); out at the first close above SMA20, after cap
    days, or the moment the gate closes."""
    s200, s20, r = P.sma(c, 200), P.sma(c, exit_sma), P.rsi2(c)
    s = np.zeros(len(c))
    on, held = False, 0
    for i in range(200, len(c)):
        if on:
            held += 1
            if c[i] > s20[i] or held >= cap or (gate is not None and not gate[i]):
                on = False
        elif c[i] > s200[i] and r[i] < rsi_max and (gate is None or gate[i]):
            on, held = True, 0
        s[i] = on
    return s


def h5_state(c, trend, rsi_max=10.0):
    r = P.rsi2(c)
    s = np.zeros(len(c))
    on = False
    for i in range(1, len(c)):
        if on and not trend[i]:
            on = False
        elif not on and trend[i] and r[i] < rsi_max:
            on = True
        s[i] = on
    return s


def h8_state(c, trend):
    """In on a FRESH breakout (trend flat → long), out at RSI(2) > 90 or when
    the trend ends; no re-entry until the next breakout."""
    r = P.rsi2(c)
    s = np.zeros(len(c))
    on = False
    for i in range(1, len(c)):
        fresh = trend[i] and not trend[i - 1]
        if on and (r[i] > 90 or not trend[i]):
            on = False
        elif not on and fresh:
            on = True
        s[i] = on
    return s


def daily(x, s):
    """Signal at the close of t, held from the open of t+1 (the trend lab's
    convention). Returns per-day net return, gross return, position."""
    o = x["o"]
    ret = o[2:] / o[1:-1] - 1
    pos = s[:-2]
    turn = np.abs(np.diff(np.insert(pos, 0, 0.0)))
    return (pos * ret - turn * SIDE)[START:], ret[START:], pos[START:]


def trades(net, pos):
    """Each run of pos > 0 is one trade; its return compounds the run's days."""
    out, acc, inside = [], 1.0, False
    for r, p in zip(net, pos, strict=True):
        if p > 0:
            acc *= 1 + r
            inside = True
        elif inside:
            acc *= 1 + r                     # the exit day's cost lands here
            out.append(acc - 1)
            acc, inside = 1.0, False
    return np.array(out)


def stats(r, days=365):
    eq = np.cumprod(1 + r)
    yrs = len(r) / days
    sd = r.std(ddof=1)
    return {"cagr": (eq[-1] ** (1 / yrs) - 1) * 100,
            "mdd": (eq / np.maximum.accumulate(eq) - 1).min() * 100,
            "sharpe": r.mean() / sd * np.sqrt(days) if sd else 0.0}


def report(name, X, states, split):
    nets, poss, rets, trs = [], [], [], []
    for b in ("BTC", "ETH"):
        n, g, p = daily(X[b], states[b])
        nets.append(n)
        poss.append(p)
        rets.append(g)
        trs.append(trades(n, p))
    book = (nets[0] + nets[1]) / 2
    st = stats(book)
    tr = np.concatenate(trs)
    a, b2 = stats(book[:split]), stats(book[split:])
    # rotation null: both coins' position series shifted by the same k
    obs, null = st["sharpe"], []
    for _ in range(1000):
        k = int(RNG.integers(90, len(book) - 90))
        rs = []
        for g, p in zip(rets, poss, strict=True):
            pr = np.roll(p, k)
            rs.append(pr * g - np.abs(np.diff(np.insert(pr, 0, 0.0))) * SIDE)
        null.append(stats((rs[0] + rs[1]) / 2)["sharpe"])
    pval = float(np.mean(np.array(null) >= obs))
    expo = float(np.mean([p.mean() for p in poss])) * 100
    res = {"cagr": st["cagr"], "mdd": st["mdd"], "sharpe": st["sharpe"],
           "win": 100 * float(np.mean(tr > 0)) if len(tr) else 0.0,
           "median": 100 * float(np.median(tr)) if len(tr) else 0.0,
           "mean": 100 * float(np.mean(tr)) if len(tr) else 0.0,
           "n": len(tr), "expo": expo, "h1": a["cagr"], "h2": b2["cagr"], "p": pval}
    print(f"{name:34} CAGR {res['cagr']:+6.1f}%  MDD {res['mdd']:6.1f}%  Sharpe {res['sharpe']:.2f}  "
          f"win {res['win']:4.1f}%  median {res['median']:+5.2f}%  mean {res['mean']:+5.2f}%  "
          f"n={res['n']:<3} in-market {expo:3.0f}%  halves {a['cagr']:+.1f}/{b2['cagr']:+.1f}%  null p={pval:.3f}")
    return res


def majors():
    X = {b: load(b) for b in ("BTC", "ETH")}
    t = X["BTC"]["t"][2:][START:]
    split = int(np.searchsorted(t, int(time.mktime((2022, 1, 1, 0, 0, 0, 0, 0, 0)) * 1000)))
    print("════ BTC + ETH spot, 50/50, 2018-03 → now ════")
    trend = {b: donchian(X[b]["c"]) for b in X}
    rows = {
        "S9 (baseline)": trend,
        "M1 = S7 on majors (baseline)": {b: s7_state(X[b]["c"]) for b in X},
        "H5 dip in trend → ride trend": {b: h5_state(X[b]["c"], trend[b]) for b in X},
        "H6 core 50% + dip add-on 50%": {b: 0.5 * trend[b] + 0.5 * s7_state(X[b]["c"], gate=trend[b].astype(bool))
                                         for b in X},
        "H8 breakout in, RSI(2)>90 out": {b: h8_state(X[b]["c"], trend[b]) for b in X},
    }
    out = {k: report(k, X, v, split) for k, v in rows.items()}
    base = out["S9 (baseline)"]
    for k in ("H5 dip in trend → ride trend", "H6 core 50% + dip add-on 50%", "H8 breakout in, RSI(2)>90 out"):
        r = out[k]
        ok = (r["sharpe"] > base["sharpe"] and r["win"] > base["win"] and r["mdd"] >= base["mdd"]
              and r["h1"] > 0 and r["h2"] > 0 and r["p"] < 0.05)
        print(f"  {k.split()[0]} {'PASSES' if ok else 'FAILS'} — Sharpe {r['sharpe']:.2f} vs {base['sharpe']:.2f}, "
              f"win {r['win']:.1f}% vs {base['win']:.1f}%, MDD {r['mdd']:.1f}% vs {base['mdd']:.1f}%")
    return out


def alts():
    bars, fund = P.load_bars(), P.load_funding()
    fmed = P.funding_median(fund)
    cache, trs = {}, []
    for b, x in bars.items():
        c, t = x["c"], x["t"]
        trend, r = donchian(c), P.rsi2(c)
        i, n = 230, len(c)
        while i < n - 2:
            if not (trend[i] and r[i] < 10):
                i += 1
                continue
            j = i + 1                                   # entry at the next close
            k = j + 1
            while k < n and trend[k]:
                k += 1
            if k >= n:
                break
            d = int(t[i]) + DAY
            if d not in cache:
                cache[d] = P.pit_members(bars, d)
            if b in cache[d]:
                trs.append({"b": b, "sig": int(t[i]), "t0": int(t[j]) + DAY, "t1": int(t[k]) + DAY,
                            "p0": float(c[j]), "p1": float(c[k]), "hold": k - j})
            i = k + 1
    print("\n════ H7 · dip in the coin's own trend → ride it (PIT top 40 perps) ════")
    v = [P.net(tt, fund, fmed)[0] * 100 for tt in trs]
    ci = P.clustered_ci(v, [tt["sig"] for tt in trs])
    print(f"H7 n={len(v)} mean {np.mean(v):+.3f}% median {np.median(v):+.3f}% win {100 * np.mean(np.array(v) > 0):.1f}% "
          f"hold {np.mean([tt['hold'] for tt in trs]):.1f}d CI [{ci[0]:+.3f}, {ci[1]:+.3f}]")
    mid = np.median([tt["sig"] for tt in trs])
    h1 = [x for x, tt in zip(v, trs, strict=True) if tt["sig"] < mid]
    h2 = [x for x, tt in zip(v, trs, strict=True) if tt["sig"] >= mid]
    print(f"   halves {np.mean(h1):+.3f}% / {np.mean(h2):+.3f}%")
    pool, nl = {}, []
    for tt in trs:
        x = bars[tt["b"]]
        if tt["b"] not in pool:
            tr_ = donchian(x["c"])
            pool[tt["b"]] = [i for i in range(230, len(x["c"]) - 2) if tr_[i]]
        idx = pool[tt["b"]]
        for _ in range(20):
            if not idx:
                break
            i = idx[RNG.integers(len(idx))]
            j, k = i + 1, i + 1 + tt["hold"]
            if k >= len(x["c"]):
                continue
            nl.append(P.net({"b": tt["b"], "t0": int(x["t"][j]) + DAY, "t1": int(x["t"][k]) + DAY,
                             "p0": float(x["c"][j]), "p1": float(x["c"][k])}, fund, fmed)[0] * 100)
    print(f"   PIT null (random day in the coin's trend, same hold) {np.mean(nl):+.3f}% → edge {np.mean(v) - np.mean(nl):+.3f}%")
    ev = P.portfolio(trs, fund, fmed)
    st = P.curve_stats(ev, min(tt["t0"] for tt in trs), max(tt["t1"] for tt in trs))
    print(f"   5-slot book CAGR {st['cagr']:+.1f}%  MDD {st['mdd']:.1f}%  x{st['final']:.2f}")
    ok = bool(ci and ci[0] > 0 and np.mean(h1) > 0 and np.mean(h2) > 0 and np.mean(v) > np.mean(nl))
    print(f"  H7 {'PASSES' if ok else 'FAILS'} its pre-registered test")


if __name__ == "__main__":
    majors()
    alts()
