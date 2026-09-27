"""
🔬 2026-09-27 — every long rule measured on today's large caps, re-measured
POINT-IN-TIME. The result that matters is the second column.

Pre-registered before any result: A Turtle-55/20 breakout, B weekly 28-day
momentum rotation (top 5, BTC>SMA200), C Double-7s, plus S7 as the control.
Costs: 0.21% round trip + REAL Bybit funding. Universe (i) today's top 40,
(ii) each day's top 40 by trailing 30-day turnover among all listed perps —
which is exactly what a live sweep sees when it runs on that day.

                         today's top 40            point-in-time top 40
  A breakout   /trade   +8.74%  CI [-0.40,+17.87]  +1.19%  CI [-3.79,+6.17]
               5-slot    CAGR +47.5%, MDD -49%     CAGR -14.5%, MDD -82%
  B momentum   weekly    CAGR +53.8%, MDD -72%     CAGR -40.0%, MDD -94%
  C Double-7s  /trade   +0.17%                     -1.45%  CI [-2.70,-0.19]
  S7           /trade   +3.87%  CI [+1.85,+5.89]   +1.27%  CI [-0.58,+3.12]
               median   +5.31%, win 75%            +4.33%, win 65%
               5-slot    CAGR +26.3%, MDD -33%     CAGR -17.3%, MDD -66%

Today's top 40 is a list of coins that ROSE — that is how they got there —
so any long rule tested on it is partly measuring the list. The worst
point-in-time S7 trades are real crashes (PIPPIN -77%, KAITO -54%, H -45%),
not data errors; 10.7% of its trades lose more than 20%. Delisted coins are
still missing, so even the second column is optimistic.

Usage:  SP=... python labs/search_20260927_pit.py   (data: search_20260927_data.py)
"""

import glob
import json
import math
import os

import numpy as np

SP = os.environ["SP"]
DAY = 86400000
FEE = (0.00055 + 0.0005) * 2          # round trip, fraction


# ── data ──────────────────────────────────────────────────────────────────
def load_bars():
    out = {}
    for d in ("cd", "cd_all"):
        for fn in glob.glob(os.path.join(SP, d, "*.json")):
            b = os.path.basename(fn)[:-5]
            rows = json.load(open(fn))
            if len(rows) < 260:
                continue
            a = np.array(rows, dtype=float)
            out[b] = {"t": a[:, 0].astype(np.int64), "o": a[:, 1], "h": a[:, 2],
                      "l": a[:, 3], "c": a[:, 4], "v": a[:, 5] * a[:, 4]}
    return out


def load_funding():
    """{base: {day_ms: summed daily funding rate}} from the 8h prints."""
    out = {}
    for fn in glob.glob(os.path.join(SP, "fund", "*.json")):
        b = os.path.basename(fn)[:-5]
        per = {}
        for ts, r in json.load(open(fn)):
            day = int(ts) // DAY * DAY
            per[day] = per.get(day, 0.0) + float(r or 0.0)
        out[b] = per
    return out


def funding_median(fund):
    days = {}
    for per in fund.values():
        for d, r in per.items():
            days.setdefault(d, []).append(r)
    return {d: float(np.median(v)) for d, v in days.items()}


def funding_cost(fund, fmed, base, d0, d1):
    """Summed funding a LONG pays from day d0 (inclusive) to d1 (exclusive)."""
    per = fund.get(base)
    tot = 0.0
    for d in range(int(d0), int(d1), DAY):
        if per is not None and d in per:
            tot += per[d]
        else:
            tot += fmed.get(d, 0.0001 * 3)   # no print for ANY coin: 0.01%/8h
    return tot


def sma(x, n):
    c = np.cumsum(np.insert(x, 0, 0.0))
    out = np.full(len(x), np.nan)
    out[n - 1:] = (c[n:] - c[:-n]) / n
    return out


# ── universes ─────────────────────────────────────────────────────────────
def today_top40():
    return sorted(os.path.basename(f)[:-5] for f in glob.glob(os.path.join(SP, "cd", "*.json")))


def pit_members(bars, day, n=40, window=30):
    """Top n by trailing `window`-day turnover AS OF `day` (needs 200d history)."""
    scored = []
    for b, x in bars.items():
        i = np.searchsorted(x["t"], day)          # bars strictly before `day`
        if i < 230:
            continue
        if x["t"][i - 1] != day - DAY:            # must have traded yesterday
            continue
        scored.append((float(np.sum(x["v"][i - window:i])), b))
    scored.sort(reverse=True)
    return {b for _, b in scored[:n]}


# ── per-trade rules (A, C) ────────────────────────────────────────────────
def trades_for(rule, b, x):
    c, o, t = x["c"], x["o"], x["t"]
    s200 = sma(c, 200)
    out, i, n = [], 230, len(c)
    while i < n - 2:
        if rule == "A":
            enter = c[i] > np.max(c[i - 55:i]) and c[i] > s200[i]
        else:  # C
            enter = c[i] > s200[i] and c[i] <= np.min(c[i - 6:i + 1])
        if not enter:
            i += 1
            continue
        j = i + 1                                  # filled at open j
        k = j
        while k < n - 1:
            if rule == "A":
                ex = c[k] < np.min(c[k - 20:k])
            else:
                ex = c[k] >= np.max(c[k - 6:k + 1])
            if ex:
                break
            k += 1
        if k >= n - 1:                             # still open at the end
            break
        out.append({"b": b, "sig": int(t[i]), "t0": int(t[j]), "t1": int(t[k + 1]),
                    "p0": float(o[j]), "p1": float(o[k + 1]),
                    "hold": k + 1 - j})
        i = k + 1
    return out


def net(tr, fund, fmed):
    g = tr["p1"] / tr["p0"] - 1.0
    f = funding_cost(fund, fmed, tr["b"], tr["t0"], tr["t1"])
    return g - FEE - f, g, f


def clustered_ci(vals, keys):
    v = np.asarray(vals, dtype=float)
    if len(v) < 10:
        return None
    m = v.mean()
    groups = {}
    for x, k in zip(v, keys, strict=True):
        groups.setdefault(k, 0.0)
        groups[k] += x - m
    G = len(groups)
    if G < 5:
        return None
    s = sum(r * r for r in groups.values())
    se = math.sqrt(s * G / (G - 1)) / len(v)
    return (m - 1.96 * se, m + 1.96 * se)


def summarize(name, trs, fund, fmed):
    if not trs:
        print(f"{name}: no trades"); return None
    nets = [net(t, fund, fmed) for t in trs]
    r = np.array([n[0] for n in nets]) * 100
    fcost = np.array([n[2] for n in nets]) * 100
    ci = clustered_ci(r, [t["sig"] for t in trs])
    hold = np.mean([t["hold"] for t in trs])
    print(f"{name}: n={len(r)} mean {r.mean():+.3f}% median {np.median(r):+.3f}% "
          f"win {100*np.mean(r>0):.1f}% hold {hold:.1f}d funding {fcost.mean():+.3f}% "
          f"CI [{ci[0]:+.3f}, {ci[1]:+.3f}]" if ci else f"{name}: n={len(r)} mean {r.mean():+.3f}% (no CI)")
    return r


def portfolio(trs, fund, fmed, slots=5):
    """Equal-slot compounding book: each accepted trade takes 1/slots of equity
    at entry. Signals that arrive with the book full are skipped (first come,
    ties by coin name — no hindsight priority). Returns (equity by exit day)."""
    trs = sorted(trs, key=lambda t: (t["t0"], t["b"]))
    open_, eq = [], 1.0
    events = []
    for t in trs:
        # close anything finished before this entry
        still = []
        for p in open_:
            if p["t1"] <= t["t0"]:
                eq += p["alloc"] * p["ret"]
                events.append((p["t1"], eq))
            else:
                still.append(p)
        open_ = still
        if len(open_) >= slots:
            continue
        n, _, _ = net(t, fund, fmed)
        open_.append({"t1": t["t1"], "alloc": eq / slots, "ret": n})
    for p in sorted(open_, key=lambda p: p["t1"]):
        eq += p["alloc"] * p["ret"]
        events.append((p["t1"], eq))
    events.sort()
    return events


def curve_stats(events, t_start, t_end):
    if not events:
        return {}
    eq = [1.0] + [e for _, e in events]
    peak, mdd = 1.0, 0.0
    for v in eq:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    years = (t_end - t_start) / DAY / 365.25
    cagr = eq[-1] ** (1 / years) - 1 if eq[-1] > 0 else -1
    return {"final": eq[-1], "cagr": cagr * 100, "mdd": mdd * 100}


def null_trades(trs, bars, rng, reps=20):
    """Same coin, same hold, random entry day with close > SMA200."""
    pool = {}
    out = []
    for t in trs:
        x = bars[t["b"]]
        if t["b"] not in pool:
            s200 = sma(x["c"], 200)
            pool[t["b"]] = [i for i in range(230, len(x["c"]) - 2) if x["c"][i] > s200[i]]
        idx = pool[t["b"]]
        for _ in range(reps):
            i = idx[rng.integers(len(idx))]
            j, k = i + 1, i + 1 + t["hold"]
            if k >= len(x["c"]):
                continue
            out.append({"b": t["b"], "sig": int(x["t"][i]), "t0": int(x["t"][j]),
                        "t1": int(x["t"][k]), "p0": float(x["o"][j]),
                        "p1": float(x["o"][k]), "hold": t["hold"]})
    return out


def main_ac():
    bars = load_bars()
    fund = load_funding()
    fmed = funding_median(fund)
    print("coins with bars", len(bars), "with funding", len(fund))
    top40 = today_top40()
    rng = np.random.default_rng(20260927)
    for rule in ("A", "C"):
        print(f"\n════ RULE {rule} ════")
        trs = [t for b in top40 if b in bars for t in trades_for(rule, b, bars[b])]
        r = summarize(f"{rule} today-top40", trs, fund, fmed)
        if r is None:
            continue
        nl = null_trades(trs, bars, rng)
        rn = summarize(f"{rule} NULL (random entry, same hold)", nl, fund, fmed)
        if rn is not None:
            print(f"   edge over null {r.mean() - rn.mean():+.3f}%")
        mid = np.median([t["sig"] for t in trs])
        summarize(f"{rule} first half", [t for t in trs if t["sig"] < mid], fund, fmed)
        summarize(f"{rule} second half", [t for t in trs if t["sig"] >= mid], fund, fmed)
        by = {}
        for t, v in zip(trs, r, strict=True):
            by.setdefault(t["b"], []).append(v)
        best = sorted(by, key=lambda b: -sum(by[b]))[:3]
        summarize(f"{rule} drop best 3 {best}", [t for t in trs if t["b"] not in best], fund, fmed)
        pos = sum(1 for b in by if sum(by[b]) > 0)
        print(f"   coins positive {pos}/{len(by)}")
        years = {}
        for t, v in zip(trs, r, strict=True):
            y = __import__("time").strftime("%Y", __import__("time").gmtime(t["sig"] / 1000))
            years.setdefault(y, []).append(v)
        print("   by year: " + "  ".join(f"{y} {np.mean(v):+.2f}% (n={len(v)})" for y, v in sorted(years.items())))
        ev = portfolio(trs, fund, fmed)
        t0 = min(t["t0"] for t in trs); t1 = max(t["t1"] for t in trs)
        print("   5-slot book:", {k: round(v, 2) for k, v in curve_stats(ev, t0, t1).items()})
        # point-in-time universe
        members_cache = {}
        pit = []
        for b, x in bars.items():
            for t in trades_for(rule, b, x):
                d = t["sig"] + DAY          # decided at the close of sig → day after
                if d not in members_cache:
                    members_cache[d] = pit_members(bars, d)
                if b in members_cache[d]:
                    pit.append(t)
        rp = summarize(f"{rule} POINT-IN-TIME top40", pit, fund, fmed)
        if rp is not None:
            ev = portfolio(pit, fund, fmed)
            t0 = min(t["t0"] for t in pit); t1 = max(t["t1"] for t in pit)
            print("   5-slot book (PIT):", {k: round(v, 2) for k, v in curve_stats(ev, t0, t1).items()})
            npit = null_trades(pit, bars, rng)
            rnp = summarize(f"{rule} PIT NULL", npit, fund, fmed)
            if rnp is not None:
                print(f"   PIT edge over null {rp.mean() - rnp.mean():+.3f}%")




# ── S7 and rule B (the second half of the pre-registered search) ──



def rsi2(c):
    au = ad = 0.0
    out = np.full(len(c), 50.0)
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        up, dn = max(d, 0.0), max(-d, 0.0)
        if i == 1:
            au, ad = up, dn
        else:
            au = (up + au) / 2
            ad = (dn + ad) / 2
        out[i] = 100 - 100 / (1 + au / (ad if ad else 1e-12))
    return out


def s7_trades(b, x, delay=1):
    """delay=1: enter at the close of the day AFTER the signal (as measured);
    exit at the close of the exit day. Prices are closes throughout."""
    c, t = x["c"], x["t"]
    s200, r = sma(c, 200), rsi2(c)
    out, i, n = [], 230, len(c)
    while i < n - delay - 1:
        if not (c[i] > s200[i] and r[i] < 5):
            i += 1
            continue
        j = i + delay
        k = j + 1
        while k < n:
            s20k = c[k - 19:k + 1].mean()
            if c[k] > s20k or k - j >= 20:
                break
            k += 1
        if k >= n:
            break
        out.append({"b": b, "sig": int(t[i]), "t0": int(t[j]) + DAY, "t1": int(t[k]) + DAY,
                    "p0": float(c[j]), "p1": float(c[k]), "hold": k - j})
        i = k + 1
    return out


def run_s7(bars, fund, fmed, rng):
    print("\n════ S7 (the live paper rule) ════")
    top40 = today_top40()
    trs = [t for b in top40 if b in bars for t in s7_trades(b, bars[b])]
    r = summarize("S7 today-top40", trs, fund, fmed)
    nl = null_trades(trs, bars, rng)
    rn = summarize("S7 NULL", nl, fund, fmed)
    print(f"   edge over null {r.mean() - rn.mean():+.3f}%")
    mid = np.median([t["sig"] for t in trs])
    summarize("S7 first half", [t for t in trs if t["sig"] < mid], fund, fmed)
    summarize("S7 second half", [t for t in trs if t["sig"] >= mid], fund, fmed)
    ev = portfolio(trs, fund, fmed)
    print("   5-slot book:", {k: round(v, 2) for k, v in curve_stats(ev, min(t["t0"] for t in trs), max(t["t1"] for t in trs)).items()})
    cache, pit = {}, []
    for b, x in bars.items():
        for t in s7_trades(b, x):
            d = t["sig"] + DAY
            if d not in cache:
                cache[d] = pit_members(bars, d)
            if b in cache[d]:
                pit.append(t)
    rp = summarize("S7 POINT-IN-TIME top40", pit, fund, fmed)
    npit = null_trades(pit, bars, rng)
    rnp = summarize("S7 PIT NULL", npit, fund, fmed)
    print(f"   PIT edge over null {rp.mean() - rnp.mean():+.3f}%")
    mid = np.median([t["sig"] for t in pit])
    summarize("S7 PIT first half", [t for t in pit if t["sig"] < mid], fund, fmed)
    summarize("S7 PIT second half", [t for t in pit if t["sig"] >= mid], fund, fmed)
    ev = portfolio(pit, fund, fmed)
    print("   5-slot book (PIT):", {k: round(v, 2) for k, v in curve_stats(ev, min(t["t0"] for t in pit), max(t["t1"] for t in pit)).items()})
    for n in (20, 80):
        cache2, pit2 = {}, []
        for b, x in bars.items():
            for t in s7_trades(b, x):
                d = t["sig"] + DAY
                if d not in cache2:
                    cache2[d] = pit_members(bars, d, n=n)
                if b in cache2[d]:
                    pit2.append(t)
        summarize(f"S7 PIT top{n}", pit2, fund, fmed)


def run_b(bars, fund, fmed, rng, universe="pit", top=5, look=28):
    btc = bars["BTC"]
    bs200 = sma(btc["c"], 200)
    t_btc = {int(t): i for i, t in enumerate(btc["t"])}
    mondays = [int(t) for t in btc["t"] if (int(t) // DAY + 4) % 7 == 0]   # 1970-01-05 was a Monday
    top40 = set(today_top40())
    weeks, nulls, holdings_prev = [], [], set()
    for m in mondays:
        i = t_btc.get(m)
        if i is None or i < 230 or i + 7 >= len(btc["c"]):
            continue
        if not btc["c"][i - 1] > bs200[i - 1]:           # regime from Sunday's close
            weeks.append((m, 0.0, [])); nulls.append(0.0); holdings_prev = set()
            continue
        members = pit_members(bars, m) if universe == "pit" else {b for b in top40 if b in bars}
        cand = []
        for b in members:
            x = bars[b]
            j = np.searchsorted(x["t"], m)
            if j < look + 1 or j + 7 >= len(x["t"]) or x["t"][j] != m or x["t"][j + 7] != m + 7 * DAY:
                continue
            mom = x["c"][j - 1] / x["c"][j - 1 - look] - 1
            ret = x["o"][j + 7] / x["o"][j] - 1
            f = funding_cost(fund, fmed, b, m, m + 7 * DAY)
            cand.append((mom, b, ret, f))
        if len(cand) < top * 2:
            continue
        cand.sort(reverse=True)
        pick = cand[:top]
        hold = {b for _, b, _, _ in pick}
        changed = len(hold - holdings_prev) + len(holdings_prev - hold)
        cost = changed / (2 * top) * FEE          # round trips per slot, averaged
        wr = np.mean([ret - f for _, _, ret, f in pick]) - cost
        weeks.append((m, wr, sorted(hold)))
        holdings_prev = hold
        # null: 5 random coins from the same candidates, same cost convention
        sims = []
        for _ in range(200):
            idx = rng.choice(len(cand), top, replace=False)
            sims.append(np.mean([cand[k][2] - cand[k][3] for k in idx]) - FEE)  # full turnover
        nulls.append(float(np.mean(sims)))
    w = np.array([x[1] for x in weeks]) * 100
    nu = np.array(nulls) * 100
    inv = np.array([bool(x[2]) for x in weeks])
    eq = np.cumprod(1 + w / 100)
    peak = np.maximum.accumulate(eq)
    mdd = (eq / peak - 1).min() * 100
    yrs = len(w) / 52.18
    print(f"B[{universe}] weeks {len(w)} invested {inv.sum()} · mean/wk {w.mean():+.3f}% "
          f"(invested weeks {w[inv].mean():+.3f}%) · CAGR {(eq[-1] ** (1/yrs) - 1) * 100:+.1f}% · MDD {mdd:.1f}% · final x{eq[-1]:.2f}")
    d = w[inv] - nu[inv]
    se = d.std(ddof=1) / np.sqrt(len(d))
    print(f"   vs random-5 null (invested weeks): {d.mean():+.3f}%/wk  CI [{d.mean()-1.96*se:+.3f}, {d.mean()+1.96*se:+.3f}]")
    h = len(w) // 2
    print(f"   halves: {w[:h].mean():+.3f}%/wk  {w[h:].mean():+.3f}%/wk")
    return weeks


def main():
    main_ac()
    bars = load_bars()
    fund = load_funding()
    fmed = funding_median(fund)
    rng = np.random.default_rng(20260927)
    run_s7(bars, fund, fmed, rng)
    print("\n════ RULE B (weekly momentum rotation) ════")
    run_b(bars, fund, fmed, rng, "today")
    run_b(bars, fund, fmed, rng, "pit")


if __name__ == "__main__":
    main()
