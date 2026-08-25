"""Find a rule with higher per-trade expectancy than S5, without retuning S4.

S4's live book is -0.295R (n=67, 28% win, 46 stops vs 18 targets). Its five
gates select a chart that looks right and carry no directional information —
the same shape as the 46-of-48 losing mean-reversion configs. Tight 2R
brackets on a 15m triangle are a tax, not an edge.

S5 already operationalises the feature scan (RSI<30 above EMA200, 24h hold).
This file asks whether a DIFFERENT cut of the same two facts — short-term
extension reverts, long-term trend persists — earns more PER TRADE.

Universe: research_cache 15m, ~64 days, ~60 Bybit linear perps. USDC out.
Cost: 0.31% taker round trip. Cooldown = hold, one trade per coin at a time.
Null: one random entry per real trade, same symbol, same calendar day.
Split: first half of the sample vs second half (time OOS).
"""
import collections
import glob
import json
import os
import random

import numpy as np

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "research_cache")
random.seed(20260825)
COST = 2 * (0.00055 + 0.0010) * 100          # 0.31%
COST_MAKER = ((0.0002 + 0.0002) + (0.00055 + 0.0010)) * 100
HOLD = 96
SKIP = {"USDC", "USDCUSDT", "USDC_15m"}


def ema(x, n):
    a = 2 / (n + 1)
    o = np.empty_like(x)
    o[0] = x[0]
    for i in range(1, len(x)):
        o[i] = a * x[i] + (1 - a) * o[i - 1]
    return o


def rma(x, n):
    a = 1 / n
    o = np.empty_like(x)
    o[0] = x[0]
    for i in range(1, len(x)):
        o[i] = a * x[i] + (1 - a) * o[i - 1]
    return o


def rsi(c, n=14):
    d = np.diff(c, prepend=c[0])
    up = rma(np.clip(d, 0, None), n)
    dn = rma(np.clip(-d, 0, None), n)
    return 100 - 100 / (1 + up / np.where(dn == 0, 1e-12, dn))


def load():
    out = {}
    for fn in sorted(glob.glob(os.path.join(ROOT, "*_15m.json"))):
        base = os.path.basename(fn).replace("_15m.json", "")
        if base in SKIP or base.startswith("USDC"):
            continue
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) < 800:
            continue
        ts, h, l, c, v = a[:, 0], a[:, 2], a[:, 3], a[:, 4], a[:, 5]
        tr = np.maximum(h - l, np.maximum(np.abs(h - np.roll(c, 1)),
                                          np.abs(l - np.roll(c, 1))))
        tr[0] = h[0] - l[0]
        atr = rma(tr, 14)
        atr = np.where(atr <= 0, np.nan, atr)
        e20, e50, e200 = ema(c, 20), ema(c, 50), ema(c, 200)
        hi96 = np.full_like(c, np.nan)
        lo96 = np.full_like(c, np.nan)
        for i in range(96, len(c)):
            hi96[i] = h[i - 96:i].max()
            lo96[i] = l[i - 96:i].min()
        rng = hi96 - lo96
        out[base] = {
            "ts": ts, "h": h, "l": l, "c": c, "v": v, "atr": atr,
            "e20": e20, "e50": e50, "e200": e200,
            "rsi": rsi(c, 14), "rsi2": rsi(c, 2),
            "ema20_d": (c - e20) / atr,
            "ema200_d": (c - e200) / atr,
            "tunnel": (e20 - e50) / atr,
            "range_pos": (c - lo96) / np.where(rng <= 0, np.nan, rng),
            "dist_lo": (c - lo96) / atr,
            "mom4h": (c - np.roll(c, 16)) / atr,
            "mom24h": (c - np.roll(c, 96)) / atr,
        }
    return out


def boot(vals, dd, iters=800):
    by = collections.defaultdict(list)
    for d, r in zip(dd, vals, strict=True):
        by[d].append(r)
    bl = list(by.values())
    if len(bl) < 8:
        return None, None
    ms = []
    for _ in range(iters):
        fl = [r for b in (random.choice(bl) for _ in range(len(bl))) for r in b]
        ms.append(sum(fl) / len(fl))
    ms.sort()
    return ms[int(.025 * len(ms))], ms[int(.975 * len(ms))]


def pick(D, pred, hold=HOLD, cool=None):
    cool = cool or hold
    out = []
    for sym, d in D.items():
        c, ts, n = d["c"], d["ts"], len(d["c"])
        last = -10**9
        for i in range(300, n - hold - 1):
            if i - last < cool:
                continue
            if not pred(d, i):
                continue
            g = (c[i + hold] - c[i]) / c[i] * 100
            out.append((int(ts[i]) // 86400000, g, sym, i))
            last = i
    return out


def randomised(D, template, hold=HOLD):
    byday = collections.defaultdict(list)
    for sym, d in D.items():
        days = (d["ts"] // 86400000).astype(np.int64)
        for i in range(300, len(d["c"]) - hold - 1):
            byday[(sym, int(days[i]))].append(i)
    out = []
    for day, _g, sym, _i in template:
        cand = byday.get((sym, day))
        if not cand:
            continue
        i = random.choice(cand)
        d = D[sym]
        g = (d["c"][i + hold] - d["c"][i]) / d["c"][i] * 100
        out.append((day, g, sym, i))
    return out


def split_time(tr):
    if not tr:
        return [], []
    days = sorted({t[0] for t in tr})
    mid = days[len(days) // 2]
    return [t for t in tr if t[0] < mid], [t for t in tr if t[0] >= mid]


def line(tr, label, cost=COST):
    if len(tr) < 15:
        print(f"  {label:<46} n={len(tr)}")
        return None
    net = [t[1] - cost for t in tr]
    lo, hi = boot(net, [t[0] for t in tr])
    w = sum(1 for x in net if x > 0)
    med = float(np.median(net))
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<46} n={len(tr):<5} net {np.mean(net):+.3f}%  "
          f"gross {np.mean([t[1] for t in tr]):+.3f}%  wr {w/len(net)*100:3.0f}%  "
          f"med {med:+.3f}%  CI [{lo:+.3f},{hi:+.3f}]{star}")
    return np.mean(net)


def above200(d, i):
    return d["c"][i] > d["e200"][i] and np.isfinite(d["atr"][i])


RULES = [
    ("S5  RSI<30 above EMA200",
     lambda d, i: above200(d, i) and d["rsi"][i] < 30),
    ("S5  RSI<25",
     lambda d, i: above200(d, i) and d["rsi"][i] < 25),
    ("S5  RSI<20",
     lambda d, i: above200(d, i) and d["rsi"][i] < 20),
    ("S5 + tunnel EMA20>EMA50",
     lambda d, i: above200(d, i) and d["rsi"][i] < 30 and d["e20"][i] > d["e50"][i]),
    ("S5 + ema200_d > 1 ATR",
     lambda d, i: above200(d, i) and d["rsi"][i] < 30 and d["ema200_d"][i] > 1),
    ("Connors RSI2<10 above 200",
     lambda d, i: above200(d, i) and d["rsi2"][i] < 10),
    ("Connors RSI2<5",
     lambda d, i: above200(d, i) and d["rsi2"][i] < 5),
    ("stretch: ema20_d < -0.5 ATR",
     lambda d, i: above200(d, i) and d["ema20_d"][i] < -0.5),
    ("stretch: ema20_d < -1.0 ATR",
     lambda d, i: above200(d, i) and d["ema20_d"][i] < -1.0),
    ("stretch: ema20_d < -1.5 ATR",
     lambda d, i: above200(d, i) and d["ema20_d"][i] < -1.5),
    ("near 24h low  range_pos<0.15",
     lambda d, i: above200(d, i) and d["range_pos"][i] < 0.15),
    ("near 24h low  range_pos<0.20",
     lambda d, i: above200(d, i) and d["range_pos"][i] < 0.20),
    ("range_pos<0.20 + tunnel",
     lambda d, i: (above200(d, i) and d["range_pos"][i] < 0.20
                   and d["e20"][i] > d["e50"][i])),
    ("range_pos<0.15 + tunnel + ema20_d<-0.5",
     lambda d, i: (above200(d, i) and d["range_pos"][i] < 0.15
                   and d["e20"][i] > d["e50"][i] and d["ema20_d"][i] < -0.5)),
    ("range_pos<0.20 + ema200_d>1 + tunnel",
     lambda d, i: (above200(d, i) and d["range_pos"][i] < 0.20
                   and d["ema200_d"][i] > 1 and d["e20"][i] > d["e50"][i])),
    ("dump 4h mom<-1.5 ATR above 200",
     lambda d, i: above200(d, i) and d["mom4h"][i] < -1.5),
    ("dump 24h mom<-2 ATR above 200",
     lambda d, i: above200(d, i) and d["mom24h"][i] < -2),
    ("dist_lo < 0.4 ATR (sitting on 24h low)",
     lambda d, i: above200(d, i) and d["dist_lo"][i] < 0.4),
    ("S5 + range_pos<0.25",
     lambda d, i: above200(d, i) and d["rsi"][i] < 30 and d["range_pos"][i] < 0.25),
    ("S5 + ema20_d < -0.5",
     lambda d, i: above200(d, i) and d["rsi"][i] < 30 and d["ema20_d"][i] < -0.5),
]


def cross_section(D, base_pred, rank_key, keep_frac=0.3, hold=HOLD):
    """Among same-bar candidates, keep the strongest `keep_frac` by rank_key."""
    cand = []
    for sym, d in D.items():
        n = len(d["c"])
        for i in range(300, n - hold - 1):
            if not base_pred(d, i):
                continue
            rk = d[rank_key][i]
            if not np.isfinite(rk):
                continue
            cand.append((int(d["ts"][i]), rk, sym, i))
    bybar = collections.defaultdict(list)
    for ts, rk, sym, i in cand:
        bybar[ts].append((rk, sym, i))
    out = []
    last = {}
    for ts in sorted(bybar):
        rows = sorted(bybar[ts], reverse=True)  # highest rank first
        k = max(1, int(round(len(rows) * keep_frac)))
        for rk, sym, i in rows[:k]:
            if ts - last.get(sym, -10**18) < hold * 15 * 60 * 1000:
                continue
            d = D[sym]
            g = (d["c"][i + hold] - d["c"][i]) / d["c"][i] * 100
            out.append((int(ts) // 86400000, g, sym, i))
            last[sym] = ts
    return out


def main():
    D = load()
    print(f"{len(D)} symbols · {min(len(d['c']) for d in D.values())}-"
          f"{max(len(d['c']) for d in D.values())} bars · "
          f"cost {COST:.2f}% taker / {COST_MAKER:.2f}% maker\n")

    print("── candidate rules, 24h hold, taker ──")
    scored = []
    for name, pred in RULES:
        tr = pick(D, pred)
        m = line(tr, name)
        if m is not None:
            scored.append((m, name, tr, pred))

    print("\n── time split (first half / second half) for the best 8 ──")
    scored.sort(reverse=True)
    for m, name, tr, pred in scored[:8]:
        a, b = split_time(tr)
        print(f"  {name}")
        line(a, "    first half")
        line(b, "    second half")

    print("\n── cross-sectional: among a base filter, keep the strongest trends ──")
    xs = [
        ("S5, top 30% ema200_d that bar",
         lambda d, i: above200(d, i) and d["rsi"][i] < 30, "ema200_d", 0.3),
        ("S5, top 50% ema200_d",
         lambda d, i: above200(d, i) and d["rsi"][i] < 30, "ema200_d", 0.5),
        ("range_pos<0.20, top 30% ema200_d",
         lambda d, i: above200(d, i) and d["range_pos"][i] < 0.20, "ema200_d", 0.3),
        ("ema20_d<-0.5, top 30% ema200_d",
         lambda d, i: above200(d, i) and d["ema20_d"][i] < -0.5, "ema200_d", 0.3),
        ("range_pos<0.20 + tunnel, top 40% ema200_d",
         lambda d, i: (above200(d, i) and d["range_pos"][i] < 0.20
                       and d["e20"][i] > d["e50"][i]), "ema200_d", 0.4),
    ]
    xscored = []
    for name, pred, key, frac in xs:
        tr = cross_section(D, pred, key, frac)
        m = line(tr, name)
        if m is not None:
            xscored.append((m, name, tr))

    print("\n── vs random same-day/symbol, for S5 and the two best new rules ──")
    focus = [("S5", scored[-1][2] if False else None)]
    # always include S5
    s5 = next(t for m, n, t, p in scored if n.startswith("S5  RSI<30"))
    print("  S5 vs null")
    line(s5, "    S5 real")
    line(randomised(D, s5), "    S5 NULL")
    for m, name, tr, pred in scored[:3]:
        print(f"  {name} vs null")
        line(tr, "    real")
        line(randomised(D, tr), "    NULL")
    if xscored:
        xscored.sort(reverse=True)
        m, name, tr = xscored[0]
        print(f"  {name} vs null")
        line(tr, "    real")
        line(randomised(D, tr), "    NULL")

    print("\n── hold-period grid on the single best new rule (not S5) ──")
    best_new = next(((m, n, t, p) for m, n, t, p in scored
                     if not n.startswith("S5  RSI<30 above")), None)
    if best_new:
        _m, name, _tr, pred = best_new
        print(f"  rule: {name}")
        for hold in (48, 96, 192):
            tr = pick(D, pred, hold=hold)
            line(tr, f"    hold {hold//4}h taker")
            line(tr, f"    hold {hold//4}h maker", cost=COST_MAKER)


if __name__ == "__main__":
    main()
