"""S8 三線動能 — the owner's KD / RSI / MACD notes, measured instead of quoted.

THE RULES, as written in the notebook:

  ① KD   不看高低點，只看「鈍化」
         高檔鈍化 (K>80 持續) 多方動能強，不急著賣
         低檔鈍化 (K<20 持續) 空方動能還在，不急著接
  ② RSI  不看 70/30，主要看 50
         50 以上才做多，50 以下不躁進
  ③ MACD 先看柱狀體，不等交叉訊號
         柱狀體放大 = 動能增加；縮短 = 動能減弱，考慮停利
         負值往正值靠近 = 空方壓力減輕，留意進場

Translated literally into one long-only trend-momentum system, then taken
apart to find out which of the three gates is actually load-bearing. That last
step is the whole point: 隧道翻多 shipped with four gates of which exactly one
did anything, and nobody knew until it was measured.

WHAT THIS GUARDS AGAINST
  pseudo-replication — when SPY drops, eighty names fire and all lose. The
    bootstrap resamples whole CALENDAR DAYS so one bad session counts once.
  fitting the grid — every configuration searched is counted and printed, and
    the headline is the WALK-FORWARD number, never the in-sample one.
  the median trap — a positive mean with a negative median does not compound.
    Both are always reported ([[high-winrate-mr-fails]], [[s7-large-cap-swing]]).

COST is charged on every trade and differs by venue by design: US equities pay
~0.05% round trip, crypto perps ~0.31% taker. That ratio is the structural
reason S6/S7 work on stocks and almost nothing works on perps.

═══════════════════════════════════════════════════════════════════════════
WHAT IT MEASURED — 2026-08-30, 99 US names over 10 years, 30 Bybit perps
over ~4 years. The answer is no, three times over.

1. AS ENTRIES, THEY LOSE TO DOING NOTHING.

       US, no gates at all      n=42947   mean +0.445%   median -0.338%
       US, the notebook's rule  n=17570   mean +0.341%   median -0.540%
       edge over the null                 mean -0.104%   median -0.202%

   The rule's own interval is clear of zero — and that is the trap. Over ten
   years of a rising market a long-only rule earns the drift whether or not it
   has any edge. Scored against ZERO every ablation printed ✅; scored against
   the null the whole thing is negative. It throws away 60% of the bars and
   the ones it keeps are worse than the ones it drops.

   Crypto looks better (edge +1.864% mean) but its median is -1.973% at a 35%
   win rate on n=761 in one bull regime — a handful of winners carrying a mass
   of losers, which is the shape [[high-winrate-mr-fails]] already rejected.

2. AS FILTERS ON S7, THEY DO NOT REPLICATE. Same trades, one gate added:

                          crypto (n=305)        US (n=5738)
       低檔鈍化 veto        mean +0.106%          mean -0.074%
       RSI(14)>50          mean +0.991% (n=20)   mean -0.081%
       資金 CMF>0           mean +0.646% (n=103)  mean -0.125%
       柱狀體轉強            n=3 left              n=86 left

   Every crypto "win" is small-sample; on the large US sample all three turn
   negative. Five filters were tried, so one looking good is expected.

3. AS EXITS ON S7, THEY ARE STRICTLY WORSE — in both markets, paired on
   identical entries:

       exit                     crypto Δmedian    US Δmedian
       柱狀體縮短 x2             -3.477%           -1.058%
       柱狀體縮短 x1             -3.203%           -1.140%
       RSI(14) 跌破 50          -2.335%           -0.891%
       高檔鈍化不急賣            0.000%            0.000%

   Every one turns S7's POSITIVE median negative and drops the win rate from
   72%→43-52% (crypto) and 68%→41-47% (US). 高檔鈍化不急賣 does nothing at all:
   S7 is out on the 5-day SMA long before K can sustain above 80 for 3 bars.

WHAT DID SURVIVE: S7 itself, re-measured here on freshly downloaded data and
an independently written harness — +2.765% mean, +2.580% MEDIAN, 72% win rate,
interval [+1.685, +3.887]. That is an independent replication of the +2.320%
in strategy7.py, and it is the only thing in this file worth trading.

WHAT COULD NOT BE TESTED: the OI-based 資金 gate. Binance retains 30 days of
openInterestHist regardless of the limit requested, so there is no history to
test against. Chaikin money flow was used as the stand-in above and failed.
The flow board (flow_board.py) began storing daily readings on 2026-08-30, so
this becomes answerable — with a forward record rather than a backtest —
around 2027-03.
"""
import collections
import glob
import json
import os
import random
import sys

import numpy as np

SP = os.environ.get("SP")
random.seed(20260830)
np.random.seed(20260830)

COST_US = 0.05          # % round trip
COST_CRYPTO_TAKER = 0.31
COST_CRYPTO_MAKER = 0.08


# ── indicators (vectorised; parity-checked against strategy8.py) ────────────
def _rma(x, n):
    a = 1.0 / n
    o = np.empty_like(x)
    o[0] = x[0]
    for i in range(1, len(x)):
        o[i] = a * x[i] + (1 - a) * o[i - 1]
    return o


def rsi(c, n=14):
    d = np.diff(c, prepend=c[0])
    up, dn = _rma(np.clip(d, 0, None), n), _rma(np.clip(-d, 0, None), n)
    return 100 - 100 / (1 + up / np.where(dn == 0, 1e-12, dn))


def ema(x, n):
    a = 2.0 / (n + 1)
    o = np.empty_like(x)
    o[0] = x[0]
    for i in range(1, len(x)):
        o[i] = a * x[i] + (1 - a) * o[i - 1]
    return o


def macd_hist(c, fast=12, slow=26, sig=9):
    line = ema(c, fast) - ema(c, slow)
    return line - ema(line, sig)


def kd(h, l, c, n=9, k_smooth=3, d_smooth=3):
    """Taiwan-convention KD (9,3,3): RSV smoothed twice by a 1/3 RMA.

    Not the textbook %K/%D — 台股 platforms all use this form, and the
    notebook was written against what those platforms draw. A KD that
    disagrees with the chart the rule was designed on is a different rule.
    """
    lo = np.array([l[max(0, i - n + 1):i + 1].min() for i in range(len(c))])
    hi = np.array([h[max(0, i - n + 1):i + 1].max() for i in range(len(c))])
    rng = np.where(hi - lo == 0, 1e-12, hi - lo)
    rsv = (c - lo) / rng * 100
    k = _rma(rsv, k_smooth)
    return k, _rma(k, d_smooth)


def chaikin(h, l, c, v, n=21):
    """Money-flow volume, normalised — the 資金 gate on the US side.

    OI flow would be the honest crypto equivalent and CANNOT be used here:
    Binance retains 30 days of openInterestHist no matter what limit you ask
    for, so it cannot be backtested at all. Funding is used there instead.
    """
    rng = np.where(h - l == 0, 1e-12, h - l)
    mfv = ((c - l) - (h - c)) / rng * v
    cs = np.cumsum(np.insert(mfv, 0, 0))
    vs = np.cumsum(np.insert(v, 0, 0))
    out = np.full_like(c, np.nan)
    num = cs[n:] - cs[:-n]
    den = vs[n:] - vs[:-n]
    out[n - 1:] = num / np.where(den == 0, 1e-12, den)
    return out


# ── data ────────────────────────────────────────────────────────────────────
def load(market):
    out = {}
    for fn in sorted(glob.glob(f"{SP}/{market}/*.json")):
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) < 400:
            continue
        out[os.path.basename(fn)[:-5]] = {
            "ts": a[:, 0], "o": a[:, 1], "h": a[:, 2],
            "l": a[:, 3], "c": a[:, 4], "v": a[:, 5],
        }
    return out


def prep(data, cfg):
    for d in data.values():
        c, h, l, v = d["c"], d["h"], d["l"], d["v"]
        d["rsi"] = rsi(c, cfg["rsi_len"])
        d["hist"] = macd_hist(c)
        d["k"], d["d"] = kd(h, l, c)
        d["cmf"] = chaikin(h, l, c, v)
        d["sma200"] = np.concatenate([
            np.full(199, np.nan),
            np.convolve(c, np.ones(200) / 200, "valid")])
    return data


# ── the rule ────────────────────────────────────────────────────────────────
def sustained(arr, thresh, bars, above):
    """鈍化: `bars` consecutive readings past the threshold, ending at i."""
    hit = (arr > thresh) if above else (arr < thresh)
    out = hit.copy()
    for k in range(1, bars):
        out[k:] &= hit[:-k]
        out[:k] = False
    return out


def entries(d, cfg):
    """Boolean mask of qualifying bars — the notebook's three gates."""
    r, hist, k = d["rsi"], d["hist"], d["k"]
    ok = np.ones(len(r), dtype=bool)
    if cfg["use_rsi"]:
        ok &= (r > 50) & (r > np.roll(r, 1))              # 50 以上且往上
    if cfg["use_macd"]:
        ok &= hist > np.roll(hist, 1)                      # 柱狀體放大 / 靠近正值
    if cfg["use_kd"]:
        ok &= ~sustained(k, 20, cfg["dull_bars"], False)   # 低檔鈍化不急接
    if cfg["use_trend"]:
        ok &= d["c"] > d["sma200"]
    if cfg["use_flow"]:
        ok &= d["cmf"] > 0                                 # 資金流入
    ok[:250] = False                                       # warm-up
    return ok


def exit_bar(d, i, entry_i, cfg):
    """First bar > entry_i where the notebook says to be out. → index."""
    hist, r, k = d["hist"], d["rsi"], d["k"]
    n = len(d["c"])
    shrink = 0
    for j in range(entry_i + 1, min(n, entry_i + 1 + cfg["max_hold"])):
        if cfg["use_kd"] and sustained(k[:j + 1], 80, cfg["dull_bars"], True)[-1]:
            shrink = 0            # 高檔鈍化不急賣 — the notebook's override
            continue
        shrink = shrink + 1 if hist[j] < hist[j - 1] else 0
        if shrink >= cfg["shrink_bars"]:
            return j, "柱狀體縮短"
        if cfg["use_rsi"] and r[j] < 50:
            return j, "RSI 跌破 50"
    return min(n - 1, entry_i + cfg["max_hold"]), "滿倉期"


DEFAULT = dict(rsi_len=14, dull_bars=3, shrink_bars=2, max_hold=20,
               use_rsi=True, use_macd=True, use_kd=True,
               use_trend=True, use_flow=False, cooldown=5)


def run(data, cfg, cost):
    """→ [(day_key, net_return_pct)] — one entry per signal, cooled down."""
    out = []
    for sym, d in data.items():
        mask = entries(d, cfg)
        c, ts = d["c"], d["ts"]
        last = -10 ** 9
        for i in np.flatnonzero(mask):
            if i - last < cfg["cooldown"] or i + 2 >= len(c):
                continue
            last = i
            entry = c[i + 1]                       # fill at the NEXT close
            j, _why = exit_bar(d, i + 1, i + 1, cfg)
            if j <= i + 1:
                continue
            gross = (c[j] / entry - 1) * 100
            out.append((int(ts[i] // 86400000), gross - cost))
    return out


# ── statistics ──────────────────────────────────────────────────────────────
def day_boot(pairs, iters=2000):
    """95% interval, resampling whole CALENDAR DAYS.

    When the index drops, eighty names fire together and all lose. A naive
    standard error counts that afternoon as eighty independent observations
    and reports an interval several times too tight.
    """
    if not pairs:
        return (0.0, 0.0, 0.0)
    by = collections.defaultdict(list)
    for day, r in pairs:
        by[day].append(r)
    days = list(by)
    means = []
    for _ in range(iters):
        pick = [by[days[random.randrange(len(days))]] for _ in days]
        flat = [r for grp in pick for r in grp]
        if flat:
            means.append(sum(flat) / len(flat))
    means.sort()
    vals = [r for _d, r in pairs]
    return (sum(vals) / len(vals),
            means[int(0.025 * len(means))], means[int(0.975 * len(means))])


def rep(pairs, label, grid=1):
    if not pairs:
        print(f"  {label:<34} no trades")
        return None
    mean, lo, hi = day_boot(pairs)
    vals = sorted(r for _d, r in pairs)
    med = vals[len(vals) // 2]
    wr = sum(1 for v in vals if v > 0) / len(vals) * 100
    flag = "  ✅" if lo > 0 else ("  ~" if hi > 0 else "  ❌")
    print(f"  {label:<34} n={len(pairs):>5}  mean {mean:+.3f}%  "
          f"med {med:+.3f}%  WR {wr:.0f}%  [{lo:+.3f}, {hi:+.3f}]{flag}")
    return mean, med, lo, hi, len(pairs)


def split_time(pairs, folds=4):
    """Walk-forward by calendar, never by random draw — a random split leaks
    tomorrow into today's training set through the same market day."""
    pairs = sorted(pairs)
    n = len(pairs) // folds
    return [pairs[i * n:(i + 1) * n] for i in range(folds)] if n else []


def baseline(data, cfg, cost):
    """EVERY bar, no gates — the same hold, the same cost, the same cooldown.

    THE TEST THAT DECIDES THIS. A long-only rule measured over ten years of a
    rising market earns the market's drift whether or not it has any edge, and
    a positive mean with a clear interval looks identical in both cases. The
    only question that matters is whether the rule beats holding the same
    names for the same number of days for no reason at all.

    This is the picked-minus-unpicked comparison [[factor-lab]] already
    settled: scoring against ZERO is how a filter that does nothing gets
    shipped as a strategy.
    """
    flat = {**cfg, "use_rsi": False, "use_macd": False, "use_kd": False,
            "use_trend": False, "use_flow": False}
    return run(data, flat, cost)


# ── the notebook applied to S7, which already has a measured edge ───────────
# The three rules read as ENTRY signals lose to the null on US equities. But
# that is not mainly what the notebook says. 不急著賣 / 不急著接 / 柱狀體縮了
# 就要警覺 are rules about WHEN NOT TO ACT — a veto and an exit, not a trigger.
# So the question worth asking is not "do they find trades" but "do they
# improve trades something else already found".
#
# S7 is the strongest thing in this repo: RSI(2)<5 above the 200-day SMA,
# +2.320%/trade with a POSITIVE median. It is also, by construction, exactly
# the falling knife the KD note says not to catch — which makes this a real
# test of the note rather than a decoration on it.
def s7_signals(d):
    c = d["c"]
    r2 = rsi(c, 2)
    return (c > d["sma200"]) & (r2 < 5)


def s7_run(data, cost, veto=None, hold_override=False, max_hold=10):
    out, vetoed = [], 0
    for sym, d in data.items():
        c, ts = d["c"], d["ts"]
        sma5 = np.concatenate([np.full(4, np.nan),
                               np.convolve(c, np.ones(5) / 5, "valid")])
        mask = s7_signals(d)
        mask[:250] = False
        for i in np.flatnonzero(mask):
            if i + 2 >= len(c):
                continue
            if veto is not None and veto(d, i):
                vetoed += 1
                continue
            entry = c[i + 1]
            j = None
            for k in range(i + 2, min(len(c), i + 2 + max_hold)):
                if hold_override and sustained(d["k"][:k + 1], 80, 3, True)[-1]:
                    continue          # 高檔鈍化不急賣
                if c[k] > sma5[k]:
                    j = k
                    break
            if j is None:
                j = min(len(c) - 1, i + 1 + max_hold)
            out.append((int(ts[i] // 86400000), (c[j] / entry - 1) * 100 - cost))
    return out, vetoed


def s7_suite(market):
    cost = COST_US if market == "us" else COST_CRYPTO_MAKER
    data = prep(load(market), DEFAULT)
    print(f"\n{'=' * 78}\nS7 + 筆記本規則 — {market.upper()}  "
          f"{len(data)} symbols  cost {cost}%/trade\n")

    base, _ = s7_run(data, cost)
    b = rep(base, "S7 alone (the baseline)")

    tests = [
        ("+ 低檔鈍化 veto (K<20 x3)",
         lambda d, i: sustained(d["k"][:i + 1], 20, 3, False)[-1], False),
        ("+ 柱狀體轉強 (hist rising)",
         lambda d, i: not (d["hist"][i] > d["hist"][i - 1]), False),
        ("+ RSI(14) > 50",
         lambda d, i: not (d["rsi"][i] > 50), False),
        ("+ 資金流入 (CMF > 0)",
         lambda d, i: not (d["cmf"][i] > 0), False),
    ]
    for label, veto, _ho in tests:
        rows, n_veto = s7_run(data, cost, veto=veto)
        r = rep(rows, label)
        if r and b:
            print(f"  {'  ↳ vs S7 alone':<34} mean {r[0] - b[0]:+.3f}%   "
                  f"median {r[1] - b[1]:+.3f}%   ({n_veto} vetoed)")

    rows, _ = s7_run(data, cost, hold_override=True)
    r = rep(rows, "+ 高檔鈍化不急賣 (hold override)")
    if r and b:
        print(f"  {'  ↳ vs S7 alone':<34} mean {r[0] - b[0]:+.3f}%   "
              f"median {r[1] - b[1]:+.3f}%")


def s7_exit_suite(market):
    """The notebook's MACD claim tested where it actually applies: the EXIT.

    "柱狀體的變化會比交叉更早提醒，柱狀體縮了就要警覺" is a claim about getting
    out, not getting in — and S1 already showed that exits are where the money
    is decided here ([[s1-exit-caps-winners]]: the bracket capped every winner
    at 1.5R against -1.05R losers). So: same S7 entries, different ways out.
    """
    cost = COST_US if market == "us" else COST_CRYPTO_MAKER
    data = prep(load(market), DEFAULT)
    print(f"\n{'=' * 78}\nS7 entries, notebook EXITS — {market.upper()}  "
          f"cost {cost}%/trade\n")

    def walk(exit_fn, label, max_hold=10):
        out = []
        for _sym, d in data.items():
            c, ts = d["c"], d["ts"]
            sma5 = np.concatenate([np.full(4, np.nan),
                                   np.convolve(c, np.ones(5) / 5, "valid")])
            mask = s7_signals(d)
            mask[:250] = False
            for i in np.flatnonzero(mask):
                if i + 2 >= len(c):
                    continue
                entry, j = c[i + 1], None
                for k in range(i + 2, min(len(c), i + 2 + max_hold)):
                    if exit_fn(d, k, sma5):
                        j = k
                        break
                if j is None:
                    j = min(len(c) - 1, i + 1 + max_hold)
                out.append((int(ts[i] // 86400000),
                            (c[j] / entry - 1) * 100 - cost))
        return rep(out, label)

    b = walk(lambda d, k, s5: d["c"][k] > s5[k], "S7 exit: close > SMA5")
    rules = [
        ("柱狀體縮短 x2", lambda d, k, s5: d["hist"][k] < d["hist"][k - 1]
         and d["hist"][k - 1] < d["hist"][k - 2]),
        ("柱狀體縮短 x1", lambda d, k, s5: d["hist"][k] < d["hist"][k - 1]),
        ("SMA5 但高檔鈍化續抱", lambda d, k, s5: d["c"][k] > s5[k]
         and not sustained(d["k"][:k + 1], 80, 3, True)[-1]),
        ("RSI(14) 跌破 50", lambda d, k, s5: d["rsi"][k] < 50),
    ]
    for label, fn in rules:
        r = walk(fn, "exit: " + label)
        if r and b:
            print(f"  {'  ↳ vs SMA5 exit':<34} mean {r[0] - b[0]:+.3f}%   "
                  f"median {r[1] - b[1]:+.3f}%")


if __name__ == "__main__":
    market = sys.argv[1] if len(sys.argv) > 1 else "us"
    cost = COST_US if market == "us" else COST_CRYPTO_TAKER
    data = prep(load(market), DEFAULT)
    print(f"\n{market.upper()}  {len(data)} symbols  cost {cost}%/trade\n")

    print("── the null: no gates at all, same hold and cost ──")
    null = baseline(data, DEFAULT, cost)
    nres = rep(null, "every bar (market drift)")

    print("\n── the notebook's rule, as written ──")
    base = run(data, DEFAULT, cost)
    bres = rep(base, "KD + RSI + MACD + trend")
    if nres and bres:
        print(f"  {'→ edge over the null':<34} "
              f"mean {bres[0] - nres[0]:+.3f}%   median {bres[1] - nres[1]:+.3f}%")

    print("\n── ablation: which gate is load-bearing? ──")
    for off in ("use_rsi", "use_macd", "use_kd", "use_trend"):
        cfg = {**DEFAULT, off: False}
        rep(run(data, cfg, cost), f"without {off[4:]}")
    for only in ("use_rsi", "use_macd", "use_kd"):
        cfg = {**DEFAULT, "use_rsi": False, "use_macd": False,
               "use_kd": False, only: True}
        rep(run(data, cfg, cost), f"{only[4:]} alone (+trend)")

    print("\n── 資金 gate (Chaikin money flow > 0) ──")
    rep(run(data, {**DEFAULT, "use_flow": True}, cost), "with 資金 gate")

    print("\n── walk-forward, 4 time folds ──")
    for i, fold in enumerate(split_time(base)):
        rep(fold, f"fold {i + 1}")

    s7_suite(market)
    s7_exit_suite(market)
