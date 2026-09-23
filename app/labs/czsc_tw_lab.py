"""Does 中樞 pay on 台股? — the same question, the other market.

RUN 2026-09-14. TW50 (49 names, 6488 is OTC and 404s), 10 years of daily bars
BACK-ADJUSTED for dividends and splits, 7,967 三買/三賣, cost 0.585% round trip
(手續費 + 證交稅, tw_stocks.NULL_STUDY's own figure), no funding.

ANSWER: no. Every interval straddles zero once the null is matched in time, and
the positives that remain do not survive dropping three names out of 49.

    hold   rule%   null%    EDGE%   95% interval
      5    -0.05   +0.08   -0.132   [-0.357, +0.097]     三買 only
     10    +0.56   +0.62   -0.053   [-0.380, +0.274]
     20    +1.77   +1.70   +0.071   [-0.404, +0.543]
     40    +4.62   +4.04   +0.576   [-0.095, +1.289]

    三買 + 紅綠燈 ON, 40d   +0.801   [-0.044, +1.645]    straddles
    drop the top 3 names   +0.290   [-0.532, +1.121]    straddles
    2019 -1.67 · 2021 -1.00 · 2023 +2.98 · 2026 +4.17   six of eight years flat

⚠️ TWO THINGS THIS STUDY GOT WRONG FIRST, both worth keeping written down.

1. YAHOO'S TW OHLC IS RAW. open/high/low/close are unadjusted and adjclose is a
   separate series; on 2330, 358 of 485 closes differ by >0.5% across 7
   dividend events. 台股 yields run 3-6% paid in one lump, so unadjusted every
   ex-div day is a 4% gap the structure reads as price leaving its 中樞. Every
   bar is scaled by adjclose/close, which preserves the bar's shape and makes
   the series continuous. Verified: on 2330's 31 ex-div days the mean raw
   return is -0.42% and the adjusted +0.36%.

2. THE NULL WAS NOT MATCHED IN TIME, and that is what produced the only
   "finding" this study ever had. Drawn across ten years, a 2026 signal was
   compared against an average of ten years including the bad ones, so the
   edge tracked the ERA: -2.47%/trade in 2019 and +9.63% in 2026 for one
   unchanged rule, and a 40-day "edge over the null" of +1.23% that cleared
   zero. Matched to within ±250 bars the same cut reads +0.80% and straddles.
   That fix was carried back into labs/czsc_lab.py, so the CRYPTO numbers in
   czsc_crypto.MEASURED are the corrected ones too.

Reads $CZSC_D for the bars. Run:

    CZSC_D=<tw bars> CZSC_ROUNDTRIP_PCT=0.585 CZSC_FUNDING_DAY=0 \
        python labs/czsc_tw_lab.py
"""
import json, os, statistics, random, sys, collections
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import io, contextlib
from labs import czsc_lab as L

TAIEX = os.getenv("CZSC_TAIEX") or "/tmp/czsc/taiex.json"

buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    res = L.run()
real, null = res["real"], res["null"]
assert len(real) == len(null), "the two books are not paired"

# ── TAIEX regime per day: above the 100d SMA AND above its close 20 back ────
tx = json.load(open(TAIEX))
closes = [r[4] for r in tx]
days = [int(r[0]) // 86400000 for r in tx]
regime = {}
for i in range(len(tx)):
    if i < 120:
        continue
    sma100 = sum(closes[i - 99:i + 1]) / 100
    regime[days[i]] = (closes[i] >= sma100) and (closes[i] > closes[i - 20])
# a signal's day may be a non-trading day boundary; fall back to the last known
known = sorted(regime)
def reg_at(d):
    if d in regime: return regime[d]
    lo, hi = 0, len(known) - 1
    if d < known[0]: return None
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if known[mid] <= d: lo = mid
        else: hi = mid - 1
    return regime[known[lo]]

def boot(pairs, iters=2000, seed=5):
    """pairs = [(day, diff)] -> mean and a day-clustered 95% interval."""
    if len(pairs) < 30: return None
    by = collections.defaultdict(list)
    for d, v in pairs: by[d].append(v)
    ds = sorted(by)
    if len(ds) < 8: return None
    rnd, means = random.Random(seed), []
    for _ in range(iters):
        pick = [rnd.choice(ds) for _ in ds]
        s = [v for d in pick for v in by[d]]
        if s: means.append(statistics.fmean(s))
    means.sort()
    return (statistics.fmean([v for _, v in pairs]),
            means[int(.025 * len(means))], means[int(.975 * len(means))], len(pairs))

def show(title, sel):
    print(f"\n{title}")
    print(f"  {'hold':>5} {'n':>6} {'rule%':>8} {'null%':>8} {'EDGE%':>8}  95% interval of the EDGE")
    for h in L.HORIZONS:
        pairs, rs, ns = [], [], []
        for r, nd in zip(real, null, strict=True):
            if not sel(r): continue
            a, b = r.get(h), nd.get(h)
            if a is None or b is None: continue
            pairs.append((r["day"], a - b)); rs.append(a); ns.append(b)
        b = boot(pairs)
        if not b:
            print(f"  {h:>5} {'—':>6}  too few"); continue
        m, lo, hi, n = b
        flag = "  <-- clear of zero" if (lo > 0 or hi < 0) else ""
        print(f"  {h:>5} {n:>6} {statistics.fmean(rs):>+8.2f} {statistics.fmean(ns):>+8.2f} "
              f"{m:>+8.3f}  [{lo:+.3f}, {hi:+.3f}]{flag}")

print("=" * 78)
print("台股 TW50 · 中樞 三買/三賣 · 10y back-adjusted daily · cost 0.585% round trip")
print("=" * 78)
print(f"signals: {len(real)}   三買 {sum(1 for r in real if r['side']=='long')}"
      f" / 三賣 {sum(1 for r in real if r['side']=='short')}")

show("ALL SIGNALS", lambda r: True)
show("三買 ONLY (long) — the half 台股 retail can actually trade",
     lambda r: r["side"] == "long")
show("三賣 ONLY (short) — restricted/costly for retail in 台股",
     lambda r: r["side"] == "short")
show("三買 + TAIEX 紅綠燈 ON (大盤多頭)",
     lambda r: r["side"] == "long" and reg_at(r["day"]) is True)
show("三買 + TAIEX 紅綠燈 OFF (大盤觀望)",
     lambda r: r["side"] == "long" and reg_at(r["day"]) is False)
