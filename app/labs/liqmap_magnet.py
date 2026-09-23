"""爆倉地圖 — do modelled liquidation clusters pull price? Measured: NO.

The competitor screenshot (blava.org) shows a Coinglass-style liquidation map:
cumulative long-liq below price, short-liq above, plus a per-bucket histogram.
This app already computes that map (app.py:4994-5117, /api/liq_heatmap) and a
second one for Telegram (liq_alerts.liq_map). Neither has ever been scored.
The only tradable claim behind such a chart is "price is drawn toward the
larger cluster". This lab measures exactly that claim.

THE MAP (transcribed from production, assumptions unchanged)
  * lookback 96 x 1h bars; each bar's CLOSE is the assumed entry price
  * bar weight = quote volume, or positive open-interest change (--w oi)
  * longs/shorts split 50/50 — production calls this its largest assumption
  * leverage mix 10/25/50/100x at .35/.30/.25/.10; liq = entry * (1 -/+ 1/L)
  * maintenance margin, fees and funding IGNORED, so real liquidations fire
    slightly EARLIER (nearer spot) than this model places them
  * 64 price bins; a bin traded through since creation is CLEARED, so only
    un-swept levels survive — surviving long-liq mass therefore sits below
    spot and short-liq mass above it, which is the screenshot's red/green

THE TEST
  fire LONG when above >= R x below, SHORT when below >= R x above.
  Forward return at 4h and 24h. Overlapping firings on one coin inside the
  holding period collapse to ONE observation (greedy first-wins lockout, so a
  cluster that stays lopsided for two days is one trade, not forty-eight).
  MATCHED NULL: same coins, same number AND direction mix of entries per coin,
  random entry hours, same holding period, same lockout, 200 repetitions —
  this is what removes the window's market drift (+0.22%/24h here, which is
  why the long legs "win" and the short legs "lose" before it is subtracted).
  95% CI resamples whole DAYS, because 41 coins share one crypto beta and a
  naive per-trade CI would be far too tight.
  Costs: taker 0.055%/side + 10bp slippage = 0.210% per round trip.

RESULT — 41 USDT perps, 250 days (2025-12-31 → 2026-09-07), volume-weighted:

    R    hold      n   gross%    net%    day-boot 95% CI      null%   edge%
   1.5     4h  42117   -0.027  -0.237  [-0.097, +0.045]     -0.003  -0.023
   2.0     4h  25933   -0.022  -0.232  [-0.112, +0.073]     -0.007  -0.015
   3.0     4h   9768   -0.065  -0.275  [-0.243, +0.137]     -0.005  -0.060
   1.5    24h   8197   -0.180  -0.390  [-0.484, +0.122]     +0.013  -0.193
   2.0    24h   5593   -0.156  -0.366  [-0.566, +0.236]     -0.015  -0.141
   3.0    24h   2607   -0.324  -0.534  [-0.944, +0.295]     -0.018  -0.306

  Every rung: gross <= 0, every CI straddles zero, edge-vs-null negative, and
  net of costs every rung loses. The within-coin decile curve is non-monotone
  (D1 is the BEST decile at both horizons, D10 second — a U, i.e. noise), and
  D10-minus-D1 is -0.09% gross at 24h with CI [-0.86, +0.69].
  Fading the map is not a trade either: +0.156% gross at 24h, net -0.054%,
  CI [-0.236, +0.566]. Split halves -0.005%/+0.318% (24h) both straddle zero.
  Re-run OI-weighted (production's primary weighting, but only 31 days of
  openInterestHist retention): same sign, edge-vs-null -1.07% at 24h.

  REPLICATED 2026-09-07 by a second pass that re-derived the table from the
  cache and added four checks the first pass did not run:

  * The map is exact. shipped_split() was diffed against a literal
    transcription of app.py:5062-5091 on 246 random windows — 0 mismatches.
    This lab scores the SHIPPED model, not a lookalike.
  * Leg breakdown, and it is the whole story. The window drifted +0.224%/24h,
    so the legs must be read against that, not against zero:
        24h R=1.5   LONG n=4548 +0.099%   SHORT n=3649 -0.528%
        24h R=3.0   LONG n=1396 +0.330%   SHORT n=1211 -1.079%
    The long leg UNDER-performs the drift it was handed and the short leg is
    far worse than the -0.224% a random short earns. Both legs lose to the
    matched null; the map's "magnet" direction is wrong on both sides.
  * Permutation p-values (obs vs the 200 matched nulls) come out 0.025-0.19 in
    the BELOW-null tail. Do NOT read that as a tradable anti-signal: the null
    resamples entry times independently per coin, so it ignores the shared
    crypto beta that the day-bootstrap does capture. The day-boot CI is the
    honest one, it straddles zero at every rung, and the verdict is NO EDGE —
    not a significant negative.
  * Per-coin consistency is worse than a coin flip: of 41 coins with n>=20 at
    R=2.0, 12 are positive gross at 24h (29%) and 15 at 4h (37%); median coin
    -0.092% / -0.021%. BTC alone is negative too (24h n=119, gross -0.062%,
    CI [-0.597,+0.450]), so this is not "works on majors, fails on alts".

  THE ONE POSITIVE CELL IS A THRESHOLD-SWEEP ARTEFACT — do not resurrect it.
  Sweeping R over 1.2/1.5/2/3/5/10 at both horizons (12 cells), eleven are
  negative gross and only the extreme R=10 rung flips positive: +0.632% (4h,
  n=537) and +1.717% (24h, n=320), CIs [-0.400,+1.510] and [-1.238,+4.479].
  It is non-monotone (R=5 is -0.011%/-0.566%), and it is an ILLIQUIDITY
  bucket, not a signal: the coins supplying it are BULLAUSDT, AKEUSDT,
  UAIUSDT, USELESSUSDT, which trade $43k-$71k per HOUR. Restricting to the 11
  coins above $5M/hour collapses it to n=62 / n=45 with CIs of +/-3-5% and a
  NEGATIVE net at 4h. The 0.210% cost model is fantasy on a coin that trades
  $50k/hour anyway, so the cell is untradable even at face value. A 10:1
  cluster ratio is mostly a statement that the book is empty.

WHAT THE MAP ACTUALLY IS
  log(above/below) correlates -0.79 with where spot sits in its own 96h range
  and -0.45 with 96h momentum (n=241,930; measured over every valid bar —
  the first pass sampled non-overlapping bars and got -0.72/-0.48, same
  story). The map is largely a repackaged position-in-range reading wearing a
  leverage costume, which is why its extreme deciles behave like
  mean-reversion buckets rather than magnets. The sign is the giveaway: price
  near the TOP of its 96h range leaves the surviving mass BELOW spot, so the
  map prints "short" — it is selling strength, not locating a magnet.

REALISED LIQUIDATIONS CANNOT BE TESTED AT ALL
  liquidations.py trims its deque to WINDOW_SEC = 24h (liquidations.py:52), so
  the buffer is a 24-hour rolling window, not a record. Re-counted 2026-09-07:
  10,715 events spanning exactly 24.00h (2026-09-06 10:23 -> 2026-09-07 10:23
  UTC), of which only 408 (3.8%) carry a usable price — Bybit and OKX report
  BANKRUPTCY prices and are deliberately stored px=0.0 — and those 408 cover
  just TWO distinct symbols. The one older copy
  (backups/wipe-20260825-113411, 2026-08-24 03:34 -> 2026-08-25 03:34 UTC) is
  a disjoint 24h window of 18,579 events with px>0 on ZERO of them: it is
  OKX+Bybit only, so it carries no price axis at all.
  Total realised price-bearing history in this repo is therefore ONE 24-hour
  window on TWO coins — at most six non-overlapping 4h observations and one
  24h observation, on a two-coin universe. That cannot be measured, and there
  is no free historical source (Binance removed theirs in 2021), so no amount
  of analysis will change it until a collector runs for months. If the owner
  wants this answered, the only path is to start persisting beyond the 24h
  trim NOW and revisit in a quarter.

VERDICT: show the map as a LEVELS picture if the owner wants it, labelled a
model. It must not become a directional vote in coin_analysis — same posture
as read_cvd (coin_analysis.py:131-158): shown, never voting.

Usage:
  python labs/liqmap_magnet.py --fetch      # ~45 REST calls, cached to disk
  python labs/liqmap_magnet.py --w vol      # headline table + decile shape
  python labs/liqmap_magnet.py --w oi       # OI-weighted, 31d retention wall
"""
import argparse
import json
import os
import time

import numpy as np
import requests

FAPI = "https://fapi.binance.com"
DATA = os.environ.get(
    "LIQMAP_DATA", os.path.expanduser("~/.cache/wolfscanner/liqmap"))
LEV_MIX = ((10, 0.35), (25, 0.30), (50, 0.25), (100, 0.10))
COST = 0.055 * 2 / 100 + 0.0010          # taker both sides + 10bp slippage
NBARS = 96                               # lookback bars, = production's NBARS
NB = 64                                  # price bins, = production's NB
DAYS = 250
LP = np.array([1 - 1 / L for L, _ in LEV_MIX] + [1 + 1 / L for L, _ in LEV_MIX])
SH = np.array([s for _, s in LEV_MIX] * 2) * 0.5     # x0.5 = the 50/50 split


# ── data ────────────────────────────────────────────────────────────────────
def _get(path, **p):
    for a in range(5):
        try:
            r = requests.get(FAPI + path, params=p, timeout=20)
            if r.status_code == 200:
                return r.json()
        except Exception as e:  # noqa: BLE001
            print("  err", e)
        time.sleep(1.5 * (a + 1))
    return None


def fetch(n=45):
    """Top-n liquid USDT perps by 24h quote volume, TradFi perps excluded."""
    os.makedirs(f"{DATA}/k1h", exist_ok=True)
    os.makedirs(f"{DATA}/oi", exist_ok=True)
    info = _get("/fapi/v1/exchangeInfo")
    sub = {s["symbol"]: (s.get("underlyingSubType") or []) for s in info["symbols"]
           if s.get("contractType") == "PERPETUAL"
           and s.get("quoteAsset") == "USDT" and s.get("status") == "TRADING"}
    tradfi = {"Index", "Commodity", "Stock", "Equity", "Forex"}
    rows = sorted(((float(t["quoteVolume"]), t["symbol"]) for t in _get("/fapi/v1/ticker/24hr")
                   if t["symbol"] in sub and not set(sub[t["symbol"]]) & tradfi),
                  reverse=True)
    u = [s for _, s in rows[:n]]
    json.dump(u, open(f"{DATA}/universe.json", "w"))
    for sym in u:
        f = f"{DATA}/k1h/{sym}.json"
        if not os.path.exists(f):
            end, out = int(time.time() * 1000), []
            while len(out) < DAYS * 24:
                j = _get("/fapi/v1/klines", symbol=sym, interval="1h",
                         limit=1500, endTime=end)
                if not j:
                    break
                out, end = j + out, j[0][0] - 1
                time.sleep(0.2)
                if len(j) < 1500:
                    break
            json.dump(sorted([[int(c[0]), float(c[1]), float(c[2]), float(c[3]),
                               float(c[4]), float(c[7])] for c in out]), open(f, "w"))
        g = f"{DATA}/oi/{sym}.json"
        if not os.path.exists(g):
            # openInterestHist is retention-capped at ~744 rows / 31 days at 1h
            j = _get("/futures/data/openInterestHist", symbol=sym,
                     period="1h", limit=1000) or []
            json.dump(sorted([[int(r["timestamp"]), float(r["sumOpenInterestValue"])]
                              for r in j if r.get("timestamp")
                              and r.get("sumOpenInterestValue") not in (None, "")]),
                      open(g, "w"))
            time.sleep(0.2)
        print(f"  {sym}")
    return u


def load(w_mode="vol", min_days=150):
    u = json.load(open(f"{DATA}/universe.json"))
    out = []
    for sym in u:
        k = np.array(json.load(open(f"{DATA}/k1h/{sym}.json")), dtype=float)
        if len(k) < min_days * 24:          # new listings cannot answer this
            continue
        if w_mode == "vol":
            wt = k[:, 5].copy()
        else:
            oi = {int(a): b for a, b in json.load(open(f"{DATA}/oi/{sym}.json"))}
            wt = np.zeros(len(k))
            prev = first = None
            for i, ts in enumerate(k[:, 0]):
                v = oi.get(int(ts))
                if v is None:               # a missing reading stays MISSING:
                    continue                # weight 0 here means "no OI growth
                if first is None:           # observed", never a filled-in zero,
                    first = i               # which is why the series is cut to
                if prev is not None:        # start at the first real reading.
                    wt[i] = max(0.0, v - prev)
                prev = v
            if first is None or len(k) - first < 200:
                continue
            k, wt = k[first:], wt[first:]
        out.append((sym, k, wt))
    return out


# ── the map ─────────────────────────────────────────────────────────────────
def shipped_split(oh, w):
    """(below_usd, above_usd) from production's 64-bin grid.

    Exact, but vectorised. Production adds each bar's levels then zeroes every
    bin that bar traded through, so mass placed by bar i survives iff NO bar
    j >= i covers its bin — i.e. iff last_cov[bin] < i. That identity replaces
    the sequential add-then-zero loop with one masked scatter-add. Verified
    equal to a literal transcription of app.py:5054-5098 on 70/70 windows.
    """
    lo_p, hi_p, spot = oh[:, 3].min(), oh[:, 2].max(), oh[-1, 4]
    pad = (hi_p - lo_p) * 0.35 or hi_p * 0.02
    lo_p = min(lo_p - pad, spot * 0.975)        # production's HEAT_MIN_HALF_SPAN
    hi_p = max(hi_p + pad, spot * 1.025)
    step = (hi_p - lo_p) / NB
    n = len(oh)
    last_cov = np.full(NB, -1)
    for j in range(n):
        low, high = oh[j, 3], oh[j, 2]
        if lo_p <= low < hi_p and lo_p <= high < hi_p:
            last_cov[int((low - lo_p) / step):int((high - lo_p) / step) + 1] = j
    px = oh[:, 4:5] * LP                        # (n, 8) liquidation prices
    ms = w[:, None] * SH                        # (n, 8) usd mass
    inb = (px >= lo_p) & (px < hi_p)
    b = np.where(inb, ((px - lo_p) / step).astype(int), 0)
    born = np.arange(n)[:, None] * np.ones(len(LP), int)
    keep = inb & (last_cov[b] < born)           # un-swept only, no ghosts
    live = np.zeros(NB)
    np.add.at(live, b[keep], ms[keep])
    mid = lo_p + (np.arange(NB) + 0.5) * step
    return live[mid < spot].sum(), live[mid > spot].sum()


def series(k, w):
    """Rolling (below, above) for every bar; NaN before the 96-bar warmup."""
    n = len(k)
    bel, abv = np.full(n, np.nan), np.full(n, np.nan)
    for i in range(NBARS - 1, n):
        bel[i], abv[i] = shipped_split(k[i - NBARS + 1:i + 1], w[i - NBARS + 1:i + 1])
    return bel, abv


# ── scoring ─────────────────────────────────────────────────────────────────
def declust(idx, lock):
    """Overlapping firings inside one holding period are ONE observation."""
    out, last = [], -10**9
    for i in idx:
        if i - last >= lock:
            out.append(i)
            last = i
    return out


def day_boot(vals, days, reps=2000, seed=7):
    """95% CI resampling whole DAYS — 41 coins share one crypto beta."""
    rng = np.random.default_rng(seed)
    vals, days = np.asarray(vals, float), np.asarray(days)
    uq = np.unique(days)
    by = {d: vals[days == d] for d in uq}
    ms = [np.concatenate([by[d] for d in rng.choice(uq, len(uq), replace=True)]).mean()
          for _ in range(reps)]
    return float(np.percentile(ms, 2.5)), float(np.percentile(ms, 97.5))


def fire(k, bel, abv, ratio, hold):
    """De-clustered firings as (index, side) plus the forward-return array."""
    n = len(k)
    fwd = np.full(n, np.nan)
    fwd[: n - hold] = k[hold:, 4] / k[: n - hold, 4] - 1.0
    ok = ~np.isnan(abv) & ~np.isnan(fwd) & ((abv + bel) > 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.where(bel > 0, abv / bel, np.inf)
    hits = sorted([(i, 1) for i in np.where(ok & (r >= ratio))[0]]
                  + [(i, -1) for i in np.where(ok & (r <= 1 / ratio))[0]])
    keep = set(declust([i for i, _ in hits], hold))
    out = []
    for i, s in hits:
        if i in keep:
            keep.discard(i)
            out.append((i, s))
    return out, fwd, np.where(ok)[0]


def score(built, ratio, hold, nulls=200, seed=1):
    rng = np.random.default_rng(seed)
    obs, days, per = [], [], {}
    for sym, k, bel, abv in built:
        hits, fwd, valid = fire(k, bel, abv, ratio, hold)
        sides = [s for _, s in hits]
        for i, s in hits:
            obs.append(s * fwd[i])
            days.append(int(k[i, 0] // 86400000))
        per[sym] = (sides, valid, fwd)
    nm = []
    for _ in range(nulls):
        v = []
        for sides, valid, fwd in per.values():
            if not sides:
                continue
            dc = []
            for _t in range(40):        # oversample, then apply the same lockout
                pick = np.sort(rng.choice(valid, min(len(sides) * 3, len(valid)), False))
                dc = declust(list(pick), hold)
                if len(dc) >= len(sides):
                    break
            dc = dc[: len(sides)]
            v.extend(rng.permutation(sides)[: len(dc)] * fwd[np.array(dc)])
        nm.append(np.mean(v) if v else np.nan)
    return np.asarray(obs), np.asarray(days), np.asarray(nm)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--w", default="vol", choices=("vol", "oi"))
    args = ap.parse_args()
    if args.fetch:
        fetch()
        return
    built = [(sym, k, *series(k, w)) for sym, k, w in load(args.w)]
    span = max((k[-1, 0] - k[0, 0]) / 86400e3 for _, k, _, _ in built)
    print(f"weighting={args.w}  coins={len(built)}  span={span:.1f}d  "
          f"cost/round-trip={COST * 100:.3f}%")
    print(f"\n{'R':>4} {'hold':>5} {'n':>6} {'gross%':>8} {'net%':>8} "
          f"{'day-boot 95% CI':>22} {'null%':>8} {'edge vs null%':>14}")
    for hold in (4, 24):
        for ratio in (1.5, 2.0, 3.0):
            obs, days, nulls = score(built, ratio, hold)
            if len(obs) < 30:
                print(f"{ratio:>4} {hold:>5} {len(obs):>6}  too few")
                continue
            m = obs.mean()
            lo, hi = day_boot(obs, days)
            nn = float(np.nanmean(nulls))
            print(f"{ratio:>4} {hold:>5} {len(obs):>6} {m * 100:>8.3f} "
                  f"{(m - COST) * 100:>8.3f} [{lo * 100:>8.3f},{hi * 100:>8.3f}] "
                  f"{nn * 100:>8.3f} {(m - nn) * 100:>14.3f}")

    print("\n--- shape: within-coin deciles of above/below, NON-overlapping ---")
    for hold in (4, 24):
        S, T, LR, F = [], [], [], []
        for sym, k, bel, abv in built:
            for i in range(NBARS - 1, len(k) - hold, hold):
                if not (abv[i] > 0 and bel[i] > 0):
                    continue
                S.append(sym)
                T.append(int(k[i, 0]))
                LR.append(np.log(abv[i] / bel[i]))
                F.append(k[i + hold, 4] / k[i, 4] - 1.0)
        S, T, LR, F = map(np.asarray, (S, T, LR, F))
        dec = np.zeros(len(LR), int)
        for s in np.unique(S):
            m = S == s
            dec[m] = np.minimum(np.argsort(np.argsort(LR[m])) * 10 // m.sum(), 9)
        print(f"  hold={hold}h n={len(F)} base={F.mean() * 100:+.4f}%  "
              + " ".join(f"d{d + 1}:{(F[dec == d].mean() - F.mean()) * 100:+.3f}"
                         for d in range(10)))
        sp = F[dec == 9].mean() - F[dec == 0].mean()
        lo, hi = day_boot(np.concatenate([F[dec == 9], -F[dec == 0]]),
                          np.concatenate([T[dec == 9] // 86400000,
                                          T[dec == 0] // 86400000]))
        print(f"    D10-D1 gross {sp * 100:+.4f}%  net/trade "
              f"{(sp / 2 - COST) * 100:+.4f}%  CI [{lo * 100:+.4f},{hi * 100:+.4f}]")


if __name__ == "__main__":
    main()
