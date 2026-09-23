"""籌碼集中度 — does whale-vs-retail divergence predict the next 4h / 24h?

    大戶 (whales) = topLongShortPositionRatio   — top traders BY POSITION SIZE
    散戶 (crowd)  = globalLongShortAccountRatio — every account weighted equally
    share = r / (1 + r);   spread = whale_long_share - crowd_long_share

Run labs/chips_fetch.py first; this reads the panel it writes.

════════════════════════════════════════════════════════════════════════════
MEASURED 2026-09-07 · 40 liquid USDT perps · 228,393 coin-hours ·
2026-01-10 → 2026-09-04 (238 days) · Binance public archive, 5m→hourly

  THE BASE RATE, which is the whole finding:
      24h forward bar is UP  48.06%  of the time  (n=199,593)
       4h forward bar is UP  48.27%
      per-coin 24h up-rate: min 42.6% · median 48.1% · max 52.4%
      24h mean +0.373% but MEDIAN -0.129% — the distribution is right-skewed,
      so "more than half the bars are red" and "the average bar is green" are
      both true at once. A single up/down probability cannot express that.

  A competitor panel showing "24h 漲跌機率 51.6% / 48.4%" is quoting a number
  that is ~3.5pp from the unconditional base rate and inside the spread of
  per-coin base rates. Every conditional up-rate measured below lands within
  ~2pp of the base rate too. The number is not a forecast; it is a base rate
  with a decimal point.

  THE LEVEL IS NOT CENTRED ON 0.5, which breaks the rule this repo ships:
      whale long share  median 0.619 [p10 0.515, p90 0.718]
      92.7% of ALL coin-hours have whale share > 0.50 (crowd 86.4%)
      per-coin MEDIAN whale share spans 0.497 .. 0.753
  market_intel.py:554 flags divergence as `(wl >= .5) != (rl >= .5)`, i.e. it
  treats 0.5 as neutral when the actual centre is ~0.62 and moves by coin. A
  displayed 0.547 reads as "balanced, mildly long" and is in fact the 19th
  percentile — bearish-looking, if you know the distribution. A raw level
  needs a per-coin baseline or it means the opposite of what it looks like.

  THE SIGNAL: 36 rules — the divergence rule this repo already ships
  (market_intel.py:554), trailing-30d spread percentiles, fixed spread levels,
  and each level on its own — scored against a matched null (same coins, same
  count per coin, random hours, same hold, same de-clustering, 200 reps):

      rules whose 95% CI on the gross mean excludes their own null:  0 of 36
      largest |edge vs null| anywhere:      0.338% (n=527, p=0.060)
      min p over 36 tests:                  0.060
      expected min p over 36 tests if every rule were noise:  ~0.027
      per-coin Spearman(spread, fwd):  4h -0.006 [-0.016,+0.003] 12/40 positive
                                      24h -0.019 [-0.043,+0.005] 16/40 positive

  The min p of 0.060 is itself WORSE than the ~0.027 that 36 pure-noise tests
  would be expected to produce, and it does not survive any of three checks:
    · ROTATION NULL — the matched null draws each coin's hours independently,
      so it cannot reproduce firings arriving together across coins in a
      market-wide move; its spread is too narrow. Re-scored against a null
      that rotates every coin's firing times by one shared offset, that rule
      goes from p=0.060 to p=0.250, and no headline rule is under 0.23.
    · SPLIT-HALF — first half edge +0.127% (p=0.435, n=385), second half
      -2.925% on n=83 with a +/-5.4pp interval. The sign flips.
    · CONCENTRATION — 51% of its 527 firings come from 3 of 25 coins
      (FLOCK 135, DOOD 84, ENA 52); dropping one coin moves the gross mean
      from -0.128% to -0.640%, a swing larger than the claimed edge. It beats
      its own coin's average on 6 of 17 coins, where a coin flip gives ~8.

  NO CONDITIONAL UP-RATE ESCAPES THE BASE RATE: over all 24h rules the largest
  deviation from the 48.06% base is 3.92pp (n=504), inside its own +/-4.37pp
  sampling error. There is no cut of this data that moves the probability of
  an up-move outside noise.

  Costs make it worse, not marginal: a round trip is 0.310% (taker 0.055%/side
  + 10bp slippage/side, trade_costs.py) against a best-case edge of 0.02%.

  VERDICT: no edge. 籌碼集中度 may be DISPLAYED as positioning — it is a real
  reading of who is on which side — but it must not vote in coin_analysis, and
  no up/down probability may be printed next to it. Same posture as read_cvd
  (coin_analysis.py:131-158): shown, with the measurement in the note, and
  read hard-wired NEUTRAL.
════════════════════════════════════════════════════════════════════════════
"""
import datetime as dt
import json
import os
import sys
import tempfile

import numpy as np

DIR = os.getenv("CHIPS_DIR", os.path.join(tempfile.gettempdir(), "chips"))
PANEL = os.path.join(DIR, "panel.npz")
RESULT = os.path.join(DIR, "chips_result.json")

TS, WS, RS, SPREAD, F4, F24 = range(6)
HOLDS = (4, 24)
COST_RT_PCT = 100 * 2 * (0.00055 + 0.0010)   # trade_costs.py, round trip
TRAIL = 720          # 30 days of hourly readings behind each percentile
WARMUP = 720         # no coin fires — or is sampled by the null — before this
NULL_REPS = 200
RNG = np.random.default_rng(20260907)

MEASURED = {"verdict": "no edge", "n_rules": 36, "coins": 40,
            "coin_hours": 228393, "span_days": 238,
            "base_up_rate_24h": 48.06, "base_up_rate_4h": 48.27,
            "max_abs_edge_pct": 0.338, "min_p": 0.060,
            "min_p_rotation_null": 0.250, "whale_share_median": 0.619,
            "coin_hours_whale_above_half_pct": 92.7,
            "max_up_rate_dev_pp": 3.92, "up_rate_dev_err_pp": 4.37,
            "rules_beating_null": 0, "should_vote": False}


# ── panel ───────────────────────────────────────────────────────────────────
def pctile(x: np.ndarray) -> np.ndarray:
    """Trailing rank of x[i] within x[i-TRAIL:i], 0-100; NaN before WARMUP.

    Self-calibrated per coin and strictly causal — a coin whose whales sit at
    70% long all year is not permanently "extreme".
    """
    out = np.full(len(x), np.nan)
    for i in range(WARMUP, len(x)):
        h = x[max(0, i - TRAIL):i]
        out[i] = 100.0 * np.count_nonzero(h < x[i]) / len(h)
    return out


def prep(panel: dict) -> dict:
    return {s: {"a": a, "pct": pctile(a[:, SPREAD]),
                "wpct": pctile(a[:, WS]), "rpct": pctile(a[:, RS])}
            for s, a in panel.items()}


# ── firing, de-clustering, matched null ─────────────────────────────────────
def decluster(idx: np.ndarray, hold: int) -> np.ndarray:
    """Overlapping firings on one coin inside the hold are ONE observation.

    Rows are strictly hourly and increasing, so an index gap >= hold is a time
    gap >= hold hours. Keep the first firing, drop the rest of the window.
    """
    keep, last = [], -10**9
    for i in idx:
        if i - last < hold:
            continue
        keep.append(i)
        last = i
    return np.array(keep, dtype=int)


def fire(P: dict, hold: int, pred) -> dict:
    out = {}
    for s, d in P.items():
        m = np.asarray(pred(d), dtype=bool)
        m[:WARMUP] = False
        out[s] = decluster(np.flatnonzero(m), hold)
    return out


def collect(P, picks, hold, side):
    col = F4 if hold == 4 else F24
    v = [side * P[s]["a"][i, col] * 100.0 for s, i in picks.items() if len(i)]
    return np.concatenate(v) if v else np.array([])


def null_sample(n_pool: int, k: int, hold: int) -> np.ndarray:
    """Uniform over k positions in [0,n_pool) with a minimum gap of `hold`.

    Exact, not rejection-sampled: choosing k gap-separated points out of n is a
    bijection with choosing k free points out of n-(k-1)*(hold-1), then pushing
    the j-th pick right by j*(hold-1).
    """
    free = n_pool - (k - 1) * (hold - 1)
    if k <= 0 or free < k:
        return np.array([], dtype=int)
    p = np.sort(RNG.choice(free, k, replace=False))
    return p + np.arange(k) * (hold - 1)


def matched_null(P, picks, hold, side, reps=NULL_REPS):
    """Same coins, same count per coin, random hours, same hold, same gap."""
    col = F4 if hold == 4 else F24
    means, ups = [], []
    for _ in range(reps):
        vals = []
        for s, idx in picks.items():
            k = len(idx)
            if not k:
                continue
            a = P[s]["a"]
            j = null_sample(len(a) - WARMUP, k, hold)
            if len(j):
                vals.append(side * a[j + WARMUP, col] * 100.0)
        if vals:
            v = np.concatenate(vals)
            means.append(v.mean())
            ups.append(100.0 * (v > 0).mean())
    return np.array(means), np.array(ups)


def rotation_null(P, picks, hold, side, reps=400):
    """Null that keeps the cross-coin TIME SHAPE of a firing episode.

    matched_null draws each coin's hours independently, so it cannot reproduce
    the fact that real firings arrive together — a market-wide move fires many
    coins in the same hours. That makes its spread too narrow and its p too
    small. Here ONE random offset per rep is applied to every coin's firing
    times at once, so coins that fired together still fire together; only the
    tie to the signal is broken. Same count, same coins, same de-clustering.
    """
    col = F4 if hold == 4 else F24
    lens = {s: len(P[s]["a"]) for s in picks}
    span = min(lens.values()) - WARMUP
    means = []
    for _ in range(reps):
        d = int(RNG.integers(1, span))
        vals = []
        for s, idx in picks.items():
            if not len(idx):
                continue
            n = lens[s]
            j = WARMUP + (idx - WARMUP + d) % (n - WARMUP)
            vals.append(side * P[s]["a"][j, col] * 100.0)
        if vals:
            means.append(np.concatenate(vals).mean())
    return np.array(means)


def ci95(a):
    a = np.asarray(a, float)
    n = len(a)
    if n < 2:
        return float("nan"), float("nan"), float("nan"), n
    m = a.mean()
    se = a.std(ddof=1) / np.sqrt(n)
    return m, m - 1.96 * se, m + 1.96 * se, n


def report(tag, P, picks, hold, side, out, indent="  "):
    v = collect(P, picks, hold, side)
    if len(v) < 30:
        print(f"{indent}{tag:38s} {hold:2d}h  n={len(v):4d}  — too few")
        return None
    m, lo, hi, n = ci95(v)
    nm, nup = matched_null(P, picks, hold, side)
    nmean = float(nm.mean())
    nlo, nhi = np.percentile(nm, [2.5, 97.5])
    p = float((np.abs(nm - nmean) >= abs(m - nmean)).mean())
    wr = 100.0 * (v > 0).mean()
    row = {"rule": tag, "hold_h": hold, "side": side, "n": int(n),
           "gross_pct": m, "ci95": [lo, hi], "net_pct": m - COST_RT_PCT,
           "up_rate": wr, "null_pct": nmean,
           "null_ci95": [float(nlo), float(nhi)],
           "null_up_rate": float(nup.mean()), "edge_vs_null": m - nmean, "p": p}
    out.append(row)
    print(f"{indent}{tag:38s} {hold:2d}h  n={n:5d}  gross {m:+.3f}% "
          f"[{lo:+.3f},{hi:+.3f}]  net {m-COST_RT_PCT:+.3f}%  "
          f"up {wr:4.1f}% (null {nup.mean():4.1f}%)  null {nmean:+.3f}%  "
          f"edge {m-nmean:+.3f}%  p={p:.3f}")
    return row


def spearman(x, y):
    def rank(a):
        o = a.argsort()
        r = np.empty(len(a))
        r[o] = np.arange(len(a))
        return r
    rx, ry = rank(x), rank(y)
    rx -= rx.mean()
    ry -= ry.mean()
    d = np.sqrt((rx * rx).sum() * (ry * ry).sum())
    return float((rx * ry).sum() / d) if d else float("nan")


def band(key, lo_, hi_):
    return lambda d: (d[key] > lo_) & (d[key] <= hi_)


def col_band(idx, lo_, hi_):
    return lambda d: (d["a"][:, idx] >= lo_) & (d["a"][:, idx] <= hi_)


def main():
    if not os.path.exists(PANEL):
        print(f"no panel at {PANEL} — run labs/chips_fetch.py first")
        return 1
    z = np.load(PANEL)
    P = prep({k: z[k] for k in z.files})
    n_rows = sum(len(d["a"]) for d in P.values())
    t0 = min(d["a"][0, TS] for d in P.values())
    t1 = max(d["a"][-1, TS] for d in P.values())
    d0 = dt.datetime.fromtimestamp(t0 / 1000, dt.UTC).date()
    d1 = dt.datetime.fromtimestamp(t1 / 1000, dt.UTC).date()
    span = (t1 - t0) / 86400_000
    print(f"PANEL  {len(P)} coins · {n_rows} coin-hours · {d0} .. {d1} "
          f"({span:.0f} days)")
    print(f"COSTS  round trip {COST_RT_PCT:.3f}% (taker 0.055%/side + 10bp "
          f"slippage/side, trade_costs.py)\n")

    # ── 1. THE BASE RATE — what any "probability" must be compared against ──
    print("=== UNCONDITIONAL BASE RATE — no signal, every coin-hour ===")
    base = {}
    for hold, col in ((4, F4), (24, F24)):
        a = np.concatenate([d["a"][WARMUP:, col] for d in P.values()]) * 100
        m, lo, hi, n = ci95(a)
        up = 100.0 * (a > 0).mean()
        print(f"  {hold:2d}h forward  n={n}  UP {up:.2f}% / DOWN {100-up:.2f}%"
              f"   mean {m:+.4f}% [{lo:+.4f},{hi:+.4f}]  "
              f"median {np.median(a):+.4f}%")
        base[f"{hold}h"] = {"n": int(n), "up_rate": up, "mean_pct": m,
                            "median_pct": float(np.median(a)), "ci95": [lo, hi]}
    per = sorted(100.0 * (d["a"][WARMUP:, F24] > 0).mean() for d in P.values())
    print(f"  per-coin 24h up-rate: min {per[0]:.1f}% · "
          f"median {np.median(per):.1f}% · max {per[-1]:.1f}%")
    base["per_coin_24h_up_rate"] = {"min": per[0], "median": float(np.median(per)),
                                    "max": per[-1]}
    ws = np.concatenate([d["a"][:, WS] for d in P.values()])
    sp = np.concatenate([d["a"][:, SPREAD] for d in P.values()])
    print(f"\n  whale long share  median {np.median(ws):.3f} "
          f"[p10 {np.percentile(ws, 10):.3f}, p90 {np.percentile(ws, 90):.3f}]")
    print(f"  spread whale-crowd median {np.median(sp):+.3f} "
          f"[p10 {np.percentile(sp, 10):+.3f}, "
          f"p90 {np.percentile(sp, 90):+.3f}]")

    out = []
    print("\n=== SHIPPED RULE — whales and crowd opposite sides of 50% "
          "(market_intel.py:554) ===")
    hi_lo = lambda d: (d["a"][:, WS] >= .5) & (d["a"][:, RS] < .5)   # noqa: E731
    lo_hi = lambda d: (d["a"][:, WS] < .5) & (d["a"][:, RS] >= .5)   # noqa: E731
    for hold in HOLDS:
        report("whale>50 crowd<50 → LONG", P, fire(P, hold, hi_lo), hold, +1, out)
        report("whale<50 crowd>50 → SHORT", P, fire(P, hold, lo_hi), hold, -1, out)
        report("whale<50 crowd>50 → LONG (inverted)", P, fire(P, hold, lo_hi),
               hold, +1, out)

    print("\n=== SPREAD PERCENTILE — trailing 30d, per coin ===")
    for hold in HOLDS:
        for tag, lo_, hi_, side in (
            ("pct>=80 whales rel-long → LONG", 80, 101, +1),
            ("pct>=90 whales rel-long → LONG", 90, 101, +1),
            ("pct>=95 whales rel-long → LONG", 95, 101, +1),
            ("pct<=20 whales rel-short → SHORT", -1, 20, -1),
            ("pct<=10 whales rel-short → SHORT", -1, 10, -1),
            ("pct<=5  whales rel-short → SHORT", -1, 5, -1),
            ("pct>=90 → SHORT (inverted)", 90, 101, -1),
            ("pct<=10 → LONG (inverted)", -1, 10, +1),
        ):
            report(tag, P, fire(P, hold, band("pct", lo_, hi_)), hold, side, out)

    print("\n=== RAW SPREAD LEVELS (fixed, not fitted) ===")
    for hold in HOLDS:
        for tag, lo_, hi_, side in (
            ("spread >= +0.10 → LONG", 0.10, 9, +1),
            ("spread <= -0.10 → SHORT", -9, -0.10, -1),
            ("spread <= -0.20 → SHORT", -9, -0.20, -1),
        ):
            report(tag, P, fire(P, hold, col_band(SPREAD, lo_, hi_)),
                   hold, side, out)

    print("\n=== LEVEL ONLY — the panel's single number, each side alone ===")
    for hold in HOLDS:
        for tag, key, lo_, hi_, side in (
            ("whale share pct>=90 → LONG", "wpct", 90, 101, +1),
            ("whale share pct<=10 → SHORT", "wpct", -1, 10, -1),
            ("crowd share pct>=90 → SHORT (contrarian)", "rpct", 90, 101, -1),
            ("crowd share pct<=10 → LONG (contrarian)", "rpct", -1, 10, +1),
        ):
            report(tag, P, fire(P, hold, band(key, lo_, hi_)), hold, side, out)

    print("\n=== RANK CORRELATION (spread vs forward return, per coin) ===")
    corr = {}
    for hold, col in ((4, F4), (24, F24)):
        rhos = np.array([spearman(d["a"][WARMUP:, SPREAD], d["a"][WARMUP:, col])
                         for d in P.values()])
        m, lo, hi, n = ci95(rhos)
        print(f"  {hold:2d}h  mean rho {m:+.4f} [{lo:+.4f},{hi:+.4f}]  "
              f"{int((rhos > 0).sum())}/{n} coins positive")
        corr[f"{hold}h"] = {"mean_rho": m, "ci95": [lo, hi],
                            "coins_positive": int((rhos > 0).sum()), "coins": n}

    # ── the only defence against 36 tests: say how many were run ────────────
    print("\n=== MULTIPLE COMPARISONS + SPLIT-HALF ===")
    beat = sum(1 for r in out
               if not r["ci95"][0] <= r["null_pct"] <= r["ci95"][1])
    ranked = sorted(out, key=lambda r: r["p"])
    best = ranked[0]
    print(f"  {len(out)} rules tested · {beat} have a 95% CI that excludes "
          f"their own null")
    print(f"  min p = {best['p']:.3f} ({best['rule']}, {best['hold_h']}h, "
          f"n={best['n']}); under pure noise the expected min p over "
          f"{len(out)} tests is ~{1/(len(out)+1):.3f}")
    pred = lo_hi if best["rule"].startswith("whale<50") else hi_lo
    hold, side = best["hold_h"], best["side"]
    bp = fire(P, hold, pred)
    bv = collect(P, bp, hold, side)
    rn = rotation_null(P, bp, hold, side)
    rot_edge = float(bv.mean() - rn.mean())
    rot_p = float((np.abs(rn - rn.mean()) >= abs(rot_edge)).mean())
    rlo, rhi = np.percentile(rn, [2.5, 97.5])
    print(f"    rotation null (keeps cross-coin clustering): "
          f"null {rn.mean():+.3f}% [{rlo:+.3f},{rhi:+.3f}]  "
          f"edge {rot_edge:+.3f}%  p={rot_p:.3f}  "
          f"— vs p={best['p']:.3f} under independent hours")
    halves = {}
    for half in (0, 1):
        sub = {}
        for s_, d in P.items():
            n = len(d["a"])
            sl = slice(0, n // 2) if half == 0 else slice(n // 2, n)
            if len(d["a"][sl]) > WARMUP + 50:
                sub[s_] = {"a": d["a"][sl], "pct": d["pct"][sl],
                           "wpct": d["wpct"][sl], "rpct": d["rpct"][sl]}
        halves[half] = report(f"half {half+1} · {best['rule']}", sub,
                              fire(sub, hold, pred), hold, side, [], indent="    ")
    col = F4 if hold == 4 else F24
    picks = fire(P, hold, pred)
    wins = tot = 0
    for s_, idx in picks.items():
        if len(idx) < 5:
            continue
        tot += 1
        a = P[s_]["a"]
        wins += (side * a[idx, col]).mean() > (side * a[WARMUP:, col]).mean()
    print(f"    beats its own coin's average on {wins}/{tot} coins "
          f"(a coin flip gives ~{tot/2:.0f})")

    json.dump({"panel": {"coins": len(P), "coin_hours": int(n_rows),
                         "start": str(d0), "end": str(d1),
                         "span_days": round(span, 1)},
               "cost_round_trip_pct": COST_RT_PCT, "base_rate": base,
               "rules": out, "rank_corr": corr, "n_rules_tested": len(out),
               "rules_beating_null": beat, "best_rule": best,
               "best_rule_rotation_null": {"edge_pct": rot_edge, "p": rot_p,
                                           "null_pct": float(rn.mean())},
               "split_half": {str(k): v for k, v in halves.items()}},
              open(RESULT, "w"), indent=1)
    print(f"\nwrote {RESULT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
