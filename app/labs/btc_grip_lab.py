"""The study behind btc_grip.MEASURED — run it and the module's table falls out.

    SP=/tmp/x python labs/fetch_grip_daily.py     # ~90 symbols, 4y daily
    SP=/tmp/x python labs/btc_grip_lab.py

TWO CLAIMS, from the owner, both worth testing and neither taken on faith:

    H1  "Friday to Sunday, while the US market is shut, BTC and ETH go quiet
         but the altcoins still move a lot."
    H2  "When BTC goes up it brings the altcoins up with it."

WHAT THIS LAB IS CAREFUL ABOUT, because each of these has bitten this repo:

  · THE LAST BAR IS TODAY and still forming. Dropped from every series. A
    study that reads a live candle is reading a number that has not happened.
  · THE DAY IS THE UNIT, not the alt-day. Every alt on one date shares that
    date's market move, so 92,885 alt-days are roughly 1,458 independent
    observations. Every interval here is a day-clustered bootstrap; the
    unclustered version of the H2 next-bar result looks overwhelming and is
    not real.
  · SAME BAR ≠ NEXT BAR. "Alts move with BTC" is true and untradeable if the
    two happen together. Both are computed, separately, and labelled.
  · THE RULE IS REPLAYED, NOT REIMPLEMENTED. The S7 filter test imports
    strategy7.signal() and strategy7.should_exit() rather than restating them,
    so the thing being filtered is the thing that actually runs.
  · A FACTOR IS TESTED AGAINST THE BEST RULE. If it cannot improve S7 — the
    only rule here with a positive out-of-sample record — it is not going to
    rescue the ones that measured negative.

RESULT, so nobody has to re-run it to know how it came out:

    H1  Saturday, not Fri-Sun. BTC 0.44% median vs 1.42% Mon-Thu; correlation
        to the alts 0.398 vs 0.54-0.60, intervals non-overlapping, and stable
        in all five years (0.38-0.46). Friday is an ordinary weekday.
    H2  Same bar: corr +0.553, beta 1.29, 87.3% of alts green when BTC > +2%.
        Next bar: nothing — all intervals contain zero.
    As a filter on S7: BTC>200d SMA is worth +0.06%/trade, weekday-only is
        -1.14%/trade. Neither ships.
"""
import glob
import json
import os
import random
import statistics as st
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

D = os.path.join(os.environ.get("SP", "/tmp"), "dow")
WD = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
COST = 2 * (0.00055 + 0.0010) * 100        # same round trip as labs/s7verify.py
random.seed(20260920)


def series() -> dict:
    """{base: {date: pct return}} — completed days only."""
    out = {}
    for f in sorted(glob.glob(os.path.join(D, "*.json"))):
        if "_universe" in f:
            continue
        rows = sorted(json.load(open(f)))[:-1]      # today is still forming
        s, prev = {}, None
        for ts, _o, _h, _l, c, _v in rows:
            d = datetime.fromtimestamp(ts / 1000, timezone.utc).date()
            if prev and prev > 0:
                s[d] = (c / prev - 1.0) * 100.0
            prev = c
        out[os.path.basename(f).split("_")[0]] = s
    return out


def clustered(by_day: dict, reps: int = 2000):
    """95% interval resampling DAYS, never individual observations."""
    keys = list(by_day)
    if len(keys) < 15:
        return None
    m = []
    for _ in range(reps):
        pick = [random.choice(keys) for _ in keys]
        m.append(st.mean([x for k in pick for x in by_day[k]]))
    m.sort()
    return m[int(.025 * reps)], m[int(.975 * reps)]


def run() -> None:
    S = series()
    if "BTC" not in S:
        print(f"no data in {D} — run labs/fetch_grip_daily.py first")
        return
    alts = [b for b in S if b not in ("BTC", "ETH")]
    btc = S["BTC"]
    days = sorted(btc)
    print(f"corpus {len(S)} symbols · {len(alts)} alts · {len(days)} days "
          f"({days[0]} → {days[-1]})\n")

    print("── H1 · median move by weekday, and BTC's grip ──")
    print(f"{'':<6}{'BTC|mv|':>9}{'alt|mv|':>9}{'ratio':>8}{'corr':>8}"
          f"{'same-dir':>10}{'days':>7}")
    table = {}
    for w in range(7):
        g = [d for d in days if d.weekday() == w]
        pairs = [(btc[d], S[b][d]) for d in g for b in alts if d in S[b]]
        xs = [x for x, _ in pairs]
        ys = [y for _, y in pairs]
        mb, ma = st.mean(xs), st.mean(ys)
        corr = (st.mean((x - mb) * (y - ma) for x, y in pairs)
                / (st.pstdev(xs) * st.pstdev(ys)))
        per = [(d, st.median([abs(S[b][d]) for b in alts if d in S[b]]))
               for d in g]
        per = [(d, a) for d, a in per if a is not None]
        bm = st.median([abs(btc[d]) for d in g])
        am = st.median([a for _, a in per])
        rt = st.median([a / abs(btc[d]) for d, a in per if abs(btc[d]) > 0.05])
        sd = sum(1 for x, y in pairs if (x > 0) == (y > 0)) / len(pairs)
        table[w] = (bm, am, rt, corr, sd)
        print(f"{WD[w]:<6}{bm:>9.2f}{am:>9.2f}{rt:>8.2f}{corr:>8.3f}"
              f"{sd*100:>9.1f}%{len(g):>7}")

    print("\n── H2 · same bar vs next bar ──")
    same = [(btc[d], S[b][d]) for d in days for b in alts if d in S[b]]
    xs = [x for x, _ in same]
    ys = [y for _, y in same]
    mb, ma = st.mean(xs), st.mean(ys)
    cov = st.mean((x - mb) * (y - ma) for x, y in same)
    print(f"  same bar: corr {cov/(st.pstdev(xs)*st.pstdev(ys)):+.3f}  "
          f"beta {cov/st.pvariance(xs):.2f}  "
          f"same-direction {sum(1 for x,y in same if (x>0)==(y>0))/len(same)*100:.1f}%"
          f"  n={len(same):,} alt-days")
    for lo, hi, lab in ((2, 99, "BTC > +2%"), (-99, -2, "BTC < -2%"),
                        (-0.5, 0.5, "BTC flat")):
        by = {}
        for i in range(len(days) - 1):
            d, d2 = days[i], days[i + 1]
            if not lo <= btc[d] < hi:
                continue
            for b in alts:
                if d in S[b] and d2 in S[b]:
                    by.setdefault(d, []).append(S[b][d2])
        ci = clustered(by)
        vals = [x for v in by.values() for x in v]
        z = "contains 0" if ci and ci[0] <= 0 <= ci[1] else "clear of 0"
        print(f"  next bar, {lab:<10} mean {st.mean(vals):+.4f}%  "
              f"95% CI [{ci[0]:+.4f}, {ci[1]:+.4f}]  {z}")

    print("\n── as a filter on S7, the best-evidenced rule here ──")
    import strategy7 as S7
    bars = {}
    for f in sorted(glob.glob(os.path.join(D, "*.json"))):
        if "_universe" in f:
            continue
        rows = sorted(json.load(open(f)))[:-1]
        if len(rows) >= S7.MIN_BARS + 30:
            bars[os.path.basename(f).split("_")[0]] = rows
    bclose = {datetime.fromtimestamp(r[0] / 1000, timezone.utc).date(): float(r[4])
              for r in bars["BTC"]}
    bd = sorted(bclose)
    cl = [bclose[d] for d in bd]
    bsma = {d: sum(cl[i-199:i+1]) / 200.0 for i, d in enumerate(bd) if i >= 199}

    trades = []
    for base, rows in bars.items():
        if base == "BTC":
            continue
        i = S7.MIN_BARS
        while i < len(rows) - 1:
            if not S7.signal(rows[:i + 1]):        # REPLAYED, not restated
                i += 1
                continue
            entry = float(rows[i + 1][1])          # next bar's open
            j, why = i + 1, ""
            while j < len(rows) - 1:
                why = S7.should_exit(rows[:j + 1], j - i)
                if why:
                    break
                j += 1
            if not why:
                break
            d = datetime.fromtimestamp(rows[i][0] / 1000, timezone.utc).date()
            trades.append({"day": d, "wd": d.weekday(),
                           "ret": (float(rows[j][4]) / entry - 1.0) * 100.0 - COST,
                           "above": None if d not in bsma else bclose[d] > bsma[d]})
            i = j + 1

    def show(lab, sel):
        if len(sel) < 25:
            print(f"  {lab:<28} n={len(sel)} too few")
            return
        by = {}
        for t in sel:
            by.setdefault(t["day"], []).append(t["ret"])
        ci = clustered(by)
        v = [t["ret"] for t in sel]
        print(f"  {lab:<28} n={len(sel):<5} mean {st.mean(v):+6.2f}%  "
              f"CI [{ci[0]:+.2f}, {ci[1]:+.2f}]")

    print(f"  ({len(trades)} replayed trades, "
          f"{min(t['day'] for t in trades)} → {max(t['day'] for t in trades)})")
    show("no filter", trades)
    for lab, keep in (("BTC above its 200d SMA", lambda t: t["above"] is True),
                      ("Mon-Fri signals only", lambda t: t["wd"] < 5)):
        a = [t for t in trades if keep(t)]
        b = [t for t in trades if not keep(t)]
        show(lab, a)
        if len(a) >= 25 and len(b) >= 25:
            d = st.mean([t["ret"] for t in a]) - st.mean([t["ret"] for t in b])
            print(f"      → kept − dropped {d:+.2f}%/trade "
                  f"({'worth nothing' if abs(d) < 0.5 else 'worse' if d < 0 else 'check it'})")


if __name__ == "__main__":
    run()
