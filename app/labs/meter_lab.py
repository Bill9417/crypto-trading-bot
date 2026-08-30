"""S2 信心量表 — does the confidence score predict anything, factor by factor?

WHY THIS EXISTS. The meter's seven weights were copied from a TradingView
indicator (All-in-One_ULTIMATE_Pro.pine) and have never been checked against an
outcome. They are somebody's opinion about how much an EMA stack is worth
relative to a swing-structure read, encoded to the point, and the site gates
alerts on the number that comes out.

WHAT THE LIVE BOOK SAYS TODAY (signal_outcomes.json, 4,360 evaluated signals):

    Pearson r(conviction, R) = +0.05        — essentially no information
    premium ⭐ tier            -0.254R, 25% win   ← the WORST bucket
    everything                -0.006R, 33% win
    median R                  -1.000 in every bucket

and it says it on FOUR DISTINCT DAYS, with conviction never recorded below 71
because the meter only records what it already likes. Four days is a
hypothesis, and a sample with no low-conviction control cannot tell you whether
the score discriminates — only what happened to the trades it liked.

So the score is measured here on HISTORY instead, where the sample is months
rather than days and every bar has a reading whether the meter liked it or not.

THE QUESTION IS PER FACTOR, NOT PER SCORE. A blended number can look useless
while two of its parts are informative and three are actively wrong, and
re-weighting a blend you have not decomposed is how the vegas scanner shipped
four gates of which exactly one did anything.

═══════════════════════════════════════════════════════════════════════════
WHAT IT MEASURED — 2026-08-30, 25 Binance perps, 15m, 2025-12 → 2026-08.
582,204 readings over 264 days. Every number below is MARKET-NEUTRAL: the
forward return minus what every other coin did the same minute.

That neutralisation is not a refinement, it is the test. On raw returns every
factor looked strong — each one's UP vote averaged +0.20 to +0.46 ATR while its
DOWN vote averaged about zero. That asymmetry is a rising market, not an
indicator; all seven factors are some form of "price is above a moving
average", and the sample is a crypto bull run.

1. THE SCORE DOES CARRY INFORMATION — more than the live book could see:

       score 0-9    -0.106 ATR        score 70-79   +0.177
       score 45-54  -0.225            score 90-100  +0.166
       long >=70    +0.164 ATR, interval clear of zero

2. THE WEIGHTS ARE NEARLY ANTI-CORRELATED WITH IT:

       factor          Pine w   measured edge
       smc                 25   +0.031   ← the LARGEST weight, and the only
       ema_stack           20   +0.146      one whose interval touches zero
       price_ema200        15   +0.095
       vegas               15   +0.094
       tunnel              10   +0.119   ← the SMALLEST weight, 4x smc
       volume              10   +0.106
       trendline            5    abstains, always

3. AND REFITTING THEM CHANGES NOTHING. Weights fitted on the first 132 days
   (smc 25→2.2, ema_stack 20→27.8, tunnel 10→22.1) scored +0.1148 ATR on the
   held-out 132 days against the Pine weights' +0.1153. Identical. The blend is
   insensitive to its weights because the factors agree with each other most of
   the time — so "fix the weights" was the wrong hypothesis, and this is the
   result that says so.

4. COST IS THE WHOLE STORY. At the measured price/ATR of ~249 on 15m bars, a
   0.31% taker round trip is 0.772 ATR — SIX TIMES the gross edge:

       hold    gross     net      win%
       12h    +0.121   -0.651     49.3
       48h    +0.234   -0.538     50.5
       96h    +0.591   -0.181     50.9
      192h    +0.761   -0.011     52.2   ← break-even, at eight days

   The edge grows with the hold because the cost does not. Nothing reaches
   profitable; an eight-day hold reaches zero, with an interval so wide
   ([-0.249, +1.871]) that it is not a claim.

5. THE ⭐ PREMIUM GATE SELECTS WORSE TRADES. Its docstring called it "the
   measured best gate"; it never was.

       conviction only (>=70/<=30)          +0.1188
       + ADX >= 20                          +0.1258   marginally better
       + aligned with the BTC regime        +0.0911   WORSE than no filter
       PREMIUM (conv>=85 + aligned + ADX)   +0.0981   worse than plain
       AGAINST the BTC regime               +0.1972   nearly double

   The alignment requirement — the thing that earns a signal its star — is the
   part that hurts. The live book agrees from a different direction: the ⭐
   tier is -0.254R at 25% win against -0.006R for everything.

CONCLUSION. The confidence score is not broken and cannot be fixed by
re-weighting. It measures something real and far too small to trade on a 15m
bar, where one round trip costs six times what the read is worth. This is the
same wall zones hit (+0.168R gross, -0.171R net) and the same one S6 and S7 got
over by trading a venue where costs are a fifth as large.

Vectorised because the live compute_meter() rebuilds every EMA from scratch on
each call — O(n) per bar, O(n²) over a series, and the outer tunnel alone needs
676 bars of warm-up. tests/test_meter_lab.py checks this file's factors against
compute_meter()'s bar for bar; a rule measured in one form and traded in
another is not the rule that was measured.
"""
import glob
import json
import os
import sys

import numpy as np

_APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _APP)

import strategy2_meter as M  # noqa: E402

SP = os.environ.get("SP")

# The Pine's weights, for reference and as the baseline every refit must beat.
PINE_WEIGHTS = {k: w for k, _label, w in M._FACTORS}


# ── vectorised indicators ───────────────────────────────────────────────────
def ema(x, span):
    a = 2.0 / (span + 1)
    out = np.empty_like(x)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def _sma(x, n):
    out = np.full_like(x, np.nan)
    if len(x) >= n:
        cs = np.cumsum(np.insert(x, 0, 0.0))
        out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def _leg_series(h, l, size):
    """smc._leg at every bar, mirrored EXACTLY — including its naming.

    The pivot candidate is the bar `size` BACK; the window is the `size` bars
    ending at idx. A candidate that is higher than everything after it returns
    0, and one lower than everything after it returns 1. Those labels read
    backwards ("0 = bearish leg start") and they are copied rather than
    corrected, because _find_swing_pivots consumes them with the same
    convention and a tidier version here would be a different indicator.

    My first draft guessed this — "new high over the last `size` bars" — and
    the parity test caught it: SMC read -1 where the live meter read +1, and
    it carries the largest weight of the seven.
    """
    n = len(h)
    leg = np.full(n, -1, dtype=int)
    for idx in range(size, n):
        if h[idx - size] > h[idx - size + 1:idx + 1].max():
            leg[idx] = 0
        elif l[idx - size] < l[idx - size + 1:idx + 1].min():
            leg[idx] = 1
    return leg


def smc_trend_series(h, l, size=None):
    """SMC structure bias at EVERY bar, in one forward pass.

    A pivot at index idx-size is CONFIRMED at idx, so appending it when idx is
    reached is exactly what the live meter sees on a window ending at idx.
    Recomputing from scratch per bar gives the same answer at n times the cost;
    doing it any other way would be lookahead.
    """
    size = M.smc.INTERNAL_LENGTH if size is None else size
    leg = _leg_series(h, l, size)
    n = len(h)
    out = np.zeros(n, dtype=int)
    highs, lows = [], []
    prev = None
    for idx in range(size, n):
        lg = leg[idx]
        if lg != -1:
            if prev is not None and lg != prev:
                # mirrors _find_swing_pivots: prev_leg 1 ends at a swing HIGH
                if prev == 1:
                    highs.append(h[idx - size])
                else:
                    lows.append(l[idx - size])
            prev = lg
        if highs and lows:
            last_h = highs[-1]
            prev_h = highs[-2] if len(highs) > 1 else last_h
            last_l = lows[-1]
            prev_l = lows[-2] if len(lows) > 1 else last_l
            hh, hl = last_h > prev_h, last_l > prev_l
            lh, ll = last_h < prev_h, last_l < prev_l
            if hh and hl:
                out[idx] = 1
            elif lh and ll:
                out[idx] = -1
            elif hh and ll:
                out[idx] = -1
            elif lh and hl:
                out[idx] = 1
    return out


def volume_bias_series(c, v, span=None):
    """Price vs the volume-weighted mean price of the last `span` bars."""
    span = M.VOL_BIAS_LEN if span is None else span
    n = len(c)
    out = np.zeros(n, dtype=int)
    speaks = np.zeros(n, dtype=bool)
    pv = np.cumsum(np.insert(c * v, 0, 0.0))
    vv = np.cumsum(np.insert(v, 0, 0.0))
    for i in range(span - 1, n):
        lo = i - span + 1
        vsum = vv[i + 1] - vv[lo]
        if vsum <= 0:
            continue
        vmean = (pv[i + 1] - pv[lo]) / vsum
        speaks[i] = True
        out[i] = 1 if c[i] > vmean else -1 if c[i] < vmean else 0
    return out, speaks


# ── the seven factors, every bar ────────────────────────────────────────────
def factors(o, h, l, c, v):
    """→ (states, speaks): dicts of int8 / bool arrays, one entry per factor."""
    n = len(c)
    e20, e50, e100, e200 = (ema(c, s) for s in (20, 50, 100, 200))
    t144, t169 = ema(c, M.TUNNEL_INNER_A), ema(c, M.TUNNEL_INNER_B)
    t576, t676 = ema(c, M.TUNNEL_OUTER_A), ema(c, M.TUNNEL_OUTER_B)

    idx = np.arange(n)
    states, speaks = {}, {}

    # A factor ABSTAINS until its longest input exists. Voting 0 instead would
    # assert "this factor saw no bias" for a reading that does not exist —
    # the fabricated-zero mistake, at full weight.
    states["ema_stack"] = np.where(
        (e20 > e50) & (e50 > e100) & (e100 > e200), 1,
        np.where((e20 < e50) & (e50 < e100) & (e100 < e200), -1, 0)).astype(np.int8)
    speaks["ema_stack"] = idx >= 200

    states["price_ema200"] = np.sign(c - e200).astype(np.int8)
    speaks["price_ema200"] = idx >= 200

    st = smc_trend_series(h, l)
    states["smc"] = st.astype(np.int8)
    speaks["smc"] = np.ones(n, dtype=bool)

    vg = _sma(ema(c, 200), 5)
    d = np.diff(vg, prepend=np.nan)
    states["vegas"] = np.where(d > 0, 1, np.where(d < 0, -1, 0)).astype(np.int8)
    speaks["vegas"] = (idx >= 200) & ~np.isnan(d)

    hi_in, lo_in = np.maximum(t144, t169), np.minimum(t144, t169)
    hi_out, lo_out = np.maximum(t576, t676), np.minimum(t576, t676)
    states["tunnel"] = np.where((c > hi_in) & (c > hi_out), 1,
                                np.where((c < lo_in) & (c < lo_out), -1,
                                         0)).astype(np.int8)
    speaks["tunnel"] = idx >= M.TUNNEL_OUTER_B

    vb, vs = volume_bias_series(c, v)
    states["volume"] = vb.astype(np.int8)
    speaks["volume"] = vs

    states["trendline"] = np.zeros(n, dtype=np.int8)
    speaks["trendline"] = np.zeros(n, dtype=bool)   # abstains, always
    return states, speaks


def score_series(states, speaks, weights=None):
    """0–100, 50 = neutral. Abstaining factors leave the DENOMINATOR."""
    w = dict(PINE_WEIGHTS if weights is None else weights)
    n = len(next(iter(states.values())))
    net = np.zeros(n, dtype=float)
    active = np.zeros(n, dtype=float)
    for k, wk in w.items():
        sp = speaks[k].astype(float)
        net += states[k] * wk * sp
        active += wk * sp
    with np.errstate(divide="ignore", invalid="ignore"):
        sc = np.where(active > 0, 50 + 50.0 * net / np.where(active > 0, active, 1),
                      50.0)
    return np.clip(np.round(sc), 0, 100)


# ── data ────────────────────────────────────────────────────────────────────
def load(min_bars=5000):
    out = {}
    for fn in sorted(glob.glob(f"{SP}/m15/*.json")):
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) < min_bars:
            continue
        out[os.path.basename(fn)[:-5]] = dict(
            ts=a[:, 0], o=a[:, 1], h=a[:, 2], l=a[:, 3], c=a[:, 4], v=a[:, 5])
    return out


# ── forward outcome ─────────────────────────────────────────────────────────
def atr(h, l, c, n=14):
    pc = np.concatenate([[c[0]], c[:-1]])
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    out = np.empty_like(tr)
    out[0] = tr[0]
    a = 1.0 / n
    for i in range(1, len(tr)):
        out[i] = a * tr[i] + (1 - a) * out[i - 1]
    return out


def forward(c, h, l, bars):
    """Return over the next `bars`, in ATR units.

    ATR units, not percent: a factor that fires on a quiet coin and a violent
    one is being asked the same question, and raw percent would let the
    violent one dominate every average it appears in.
    """
    a = atr(h, l, c)
    fut = np.roll(c, -bars)
    fut[-bars:] = np.nan
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(a > 0, (fut - c) / a, np.nan)


WARMUP = M.TUNNEL_OUTER_B + 20      # nothing before this has a full reading


def sample(data, bars=48, cost_atr=0.0):
    """[(day, factor_states..., score, fwd)] over every symbol and bar."""
    rows = []
    for _sym, d in data.items():
        st, sp = factors(d["o"], d["h"], d["l"], d["c"], d["v"])
        sc = score_series(st, sp)
        fwd = forward(d["c"], d["h"], d["l"], bars)
        day = (d["ts"] // 86400000).astype(np.int64)
        ok = np.isfinite(fwd)
        ok[:WARMUP] = False
        idx = np.flatnonzero(ok)
        for i in idx:
            rows.append((int(day[i]), {k: int(st[k][i]) for k in st},
                         {k: bool(sp[k][i]) for k in sp}, float(sc[i]),
                         float(fwd[i]) - cost_atr))
    return rows


def day_boot(pairs, iters=1500, seed=20260830):
    """95% interval resampling whole CALENDAR DAYS. 25 symbols move together;
    counting one afternoon as 25 observations reports an interval several
    times too tight and turns a coin flip into a finding."""
    import collections
    import random as _r
    rng = _r.Random(seed)
    if not pairs:
        return (0.0, 0.0, 0.0)
    by = collections.defaultdict(list)
    for day, x in pairs:
        by[day].append(x)
    days = list(by)
    means = []
    for _ in range(iters):
        flat = [x for _ in days for x in by[days[rng.randrange(len(days))]]]
        if flat:
            means.append(sum(flat) / len(flat))
    means.sort()
    vals = [x for _d, x in pairs]
    return (sum(vals) / len(vals),
            means[int(0.025 * len(means))], means[int(0.975 * len(means))])


def market_neutral(data, bars=48):
    """Forward return MINUS the cross-sectional mean at the same timestamp.

    THE TEST THAT DECIDES THIS. Every one of the seven factors is some form of
    "price is above a moving average", and across 2025-12 → 2026-08 the market
    rose. In a rising market that reading predicts an up move whether or not it
    carries any information, and the raw numbers show exactly that signature:
    each factor's UP vote averages strongly positive while its DOWN vote
    averages about zero.

    Subtracting what every other coin did at the same minute leaves only the
    part that is specific to this coin — beta out, alpha in. It is the same
    picked-minus-unpicked comparison factor_lab already settled, and the same
    reason the S8 lab needed a no-gate null: scoring a long-only reading
    against ZERO measures the market, not the rule.
    """
    per_sym = {}
    for sym, d in data.items():
        st, sp = factors(d["o"], d["h"], d["l"], d["c"], d["v"])
        per_sym[sym] = {
            "st": st, "sp": sp, "sc": score_series(st, sp),
            "fwd": forward(d["c"], d["h"], d["l"], bars), "ts": d["ts"],
        }
    # mean forward return across symbols, per timestamp
    import collections
    acc = collections.defaultdict(lambda: [0.0, 0])
    for v in per_sym.values():
        for t, f in zip(v["ts"], v["fwd"], strict=True):
            if np.isfinite(f):
                a = acc[int(t)]
                a[0] += f
                a[1] += 1
    rows = []
    for v in per_sym.values():
        ok = np.isfinite(v["fwd"])
        ok[:WARMUP] = False
        for i in np.flatnonzero(ok):
            t = int(v["ts"][i])
            s, n = acc[t]
            if n < 5:            # too few peers to define a market that minute
                continue
            rel = float(v["fwd"][i]) - (s - v["fwd"][i]) / (n - 1)
            rows.append((int(t // 86400000),
                         {k: int(v["st"][k][i]) for k in v["st"]},
                         {k: bool(v["sp"][k][i]) for k in v["sp"]},
                         float(v["sc"][i]), rel))
    return rows


# ── refitting the weights ───────────────────────────────────────────────────
def factor_edges(rows, keys=None):
    """Measured edge per factor: mean(fwd | vote=+1) − mean(fwd | vote=−1).

    A factor carrying no information scores 0 whatever the market did, because
    both halves move with it. This is the quantity the Pine weights are
    supposed to approximate and never were.
    """
    keys = keys or [k for k, _, _ in M._FACTORS]
    out = {}
    for k in keys:
        pos = [r[4] for r in rows if r[2][k] and r[1][k] == 1]
        neg = [r[4] for r in rows if r[2][k] and r[1][k] == -1]
        if len(pos) < 200 or len(neg) < 200:
            out[k] = 0.0
            continue
        out[k] = sum(pos) / len(pos) - sum(neg) / len(neg)
    return out


def weights_from_edges(edges, total=100.0, floor=0.0):
    """Edge-proportional weights, renormalised to the same total.

    Proportional rather than a 7-parameter fit ON PURPOSE. With 264 days and
    seven factors a regression will happily hand back weights that are mostly
    noise, and this project's whole history is rules that fitted a grid and
    then failed forward. One number per factor, straight from its own measured
    edge, is the smallest model that can express the finding.

    A NEGATIVE edge is clamped to the floor, not inverted. A factor that
    predicts backwards on one sample is far more likely to be noise than a
    reliable contrarian signal — [[inverting-cannot-work]] settled that.
    """
    pos = {k: max(v, floor) for k, v in edges.items()}
    s = sum(pos.values())
    if s <= 0:
        return dict(PINE_WEIGHTS)
    return {k: round(total * v / s, 1) for k, v in pos.items()}


def split_days(rows, folds=2):
    days = sorted({r[0] for r in rows})
    cut = [days[len(days) * i // folds] for i in range(folds)] + [days[-1] + 1]
    return [[r for r in rows if cut[i] <= r[0] < cut[i + 1]] for i in range(folds)]


def evaluate(rows, weights, long_th=70, short_th=30):
    """Rescore every reading with `weights` and settle the long/short trade."""
    keys = list(weights)
    grp = []
    for day, st, sp, _old, fwd in rows:
        net = sum(st[k] * weights[k] for k in keys if sp[k])
        act = sum(weights[k] for k in keys if sp[k])
        if act <= 0:
            continue
        sc = max(0.0, min(100.0, 50 + 50.0 * net / act))
        if sc >= long_th:
            grp.append((day, fwd))
        elif sc <= short_th:
            grp.append((day, -fwd))
    return grp
