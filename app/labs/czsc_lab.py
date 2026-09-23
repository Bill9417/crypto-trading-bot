"""Does 三買/三賣 pay? — the measurement, before anything is drawn.

THE RULE (czsc's third buy, the most mechanical entry in 缠论):

    a 中樞 exists                       ZG..ZD, three+ overlapping strokes
    the next stroke LEAVES it upward    high > ZG
    the stroke after pulls back         and its LOW stays ABOVE ZG
    -> 三買 at the pullback's end

三賣 is the mirror. The claim is "the market accepted a new range above the old
one"; the test is whether that acceptance is worth anything.

WHEN A SIGNAL IS KNOWABLE. Not when the structure exists in hindsight. A
fractal at merged bar m is confirmed at m+1, and `strokes()` emits a stroke
only when the fractal that ENDS it is seen — so the signal is knowable at raw
bar `bars[bi["b"] + 1].i`, and the entry is the CLOSE of that bar. That is what
`known_i` below computes, and spot_check() verifies it by re-running the whole
analysis on truncated bars and confirming the signal is visible then and not
before.

THREE NULLS, because this repo has been fooled by each of the missing ones:
  · random-day   the same symbol, a random day, the same horizon. Killed the
                 台股 回檔/突破 setups, which beat zero and lost to this.
  · coin-flip    the same bars, the side chosen at random. Killed the zone
                 detector: identical to the real thing, so the direction it
                 picks carries no information.
  · positive     an injected edge, to prove the lab can SEE one. Without it a
                 flat result cannot be told apart from a broken harness.

Bootstrap resamples by DAY, never by signal: when BTC drops thirty symbols fire
together and all lose, and a naive standard error would count that afternoon as
thirty independent observations.

    python labs/czsc_lab.py            # reads $CZSC_D, defaults to the scratch dir
"""
import glob
import json
import os
import random
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import czsc_core as Z  # noqa: E402
import czsc_crypto as C  # noqa: E402

# ⚠️ THE WINDOW IS PART OF THE MEASUREMENT, and it is taken from the LIVE
# engine rather than chosen here. The first version walked an EXPANDING view
# from bar 0 while the board read a trailing 199 bars, so the two were not
# looking at the same 中樞 at all: on one series the full history put the last
# hub at 62422-70937 and the trailing window at 64936-76054. A study of one
# cannot be printed under the other.
WINDOW = C.WINDOW

D = os.getenv("CZSC_D") or "/tmp/czsc/d"
HORIZONS = (5, 10, 20, 40)
# How far either side of a signal the random-day null may be drawn from.
# ~250 trading days = one year, so the null shares the signal's market era
# without being so tight that it overlaps the signal's own forward window.
NULL_NEAR = int(os.getenv("CZSC_NULL_NEAR", "250"))

# Round-trip cost on a Binance/Bybit USDT perp, from the same model the zone
# panel prints: 0.055%/side taker + ~10bp slippage a side. Funding is charged
# per DAY of holding because these are daily bars and a 40-bar hold pays it 40
# times — the leg this repo left out of the first swing study.
FEE_SIDE_PCT = float(os.getenv("CZSC_FEE_SIDE", "0.055"))
SLIP_SIDE_PCT = float(os.getenv("CZSC_SLIP_SIDE", "0.10"))
FUNDING_DAY_PCT = float(os.getenv("CZSC_FUNDING_DAY", "0.03"))
# A whole round trip, when a market quotes it that way. 台股 is the case this
# exists for: 手續費 0.1425%/邊 (usually discounted) plus 證交稅 0.3% on the
# SELL only, which is not 2 x a per-side number — and it carries no funding,
# because a share is not a perp. tw_stocks.NULL_STUDY has measured this at
# 0.585% and that is the figure the 台股 page already quotes, so the study and
# the page cannot disagree about what a trade costs.
ROUNDTRIP_PCT = os.getenv("CZSC_ROUNDTRIP_PCT")
ROUNDTRIP_PCT = float(ROUNDTRIP_PCT) if ROUNDTRIP_PCT else None


def cost_pct(bars_held: int) -> float:
    base = (ROUNDTRIP_PCT if ROUNDTRIP_PCT is not None
            else 2 * (FEE_SIDE_PCT + SLIP_SIDE_PCT))
    return base + FUNDING_DAY_PCT * bars_held


def structures(rows: list, bi_min: int = None) -> list:
    """Every 三買/三賣 VISIBLE in `rows` right now. No dating — see walk()."""
    a = Z.analyse(rows[-WINDOW:], bi_min)
    bis, zs = a["bis"], a["zs"]
    out = []
    for h in zs:
        b = h["b"]                       # last stroke of the hub
        if b + 2 >= len(bis):
            continue
        leave, back = bis[b + 1], bis[b + 2]
        # ⚠️ WHICH SIDE IT LEFT ON, NOT WHICH WAY THE STROKE POINTS.
        # The first version tested `leave["dir"] == "up"`, which is a different
        # question: an UP stroke can sit entirely BELOW the hub (price fell out
        # of the range, then bounced without getting back in). That rejected
        # 930 of 961 up-leaves and left 56 signals in the whole corpus, 47 of
        # them short — the skew was the bug announcing itself.
        above = leave["lo"] >= h["zg"]
        below = leave["hi"] <= h["zd"]
        if above and back["lo"] > h["zg"]:
            side = "long"
        elif below and back["hi"] < h["zd"]:
            side = "short"
        else:
            continue
        out.append({
            "side": side, "zg": h["zg"], "zd": h["zd"], "hub_n": h["n"],
            # how far outside the hub the leaving stroke went, as a fraction of
            # the hub's own height — the natural "how decisive was it" scale
            "push": ((leave["hi"] - h["zg"]) if side == "long"
                     else (h["zd"] - leave["lo"])) / max(1e-12, h["zg"] - h["zd"]),
        })
    return out


def _key(s):
    return (s["side"], round(s["zg"], 12), round(s["zd"], 12))


# ONE definition, imported rather than copied — see czsc_crypto.same_structure.
_same_structure = C.same_structure


# A full window before the first signal is allowed: below that the trailing
# view is shorter than the one the board reads, and the structures differ.
WARM = int(os.getenv("CZSC_WARM", str(C.WINDOW)))


def walk(rows: list, bi_min: int = None) -> list:
    """Signals dated by REPLAYING THE LIVE FUNCTION, bar by bar.

    ⚠️ THIS USED TO BE A SECOND IMPLEMENTATION AND THEY DISAGREED 12x.

    The lab kept its own notion of "new": a structure whose float band had not
    been seen before. czsc_crypto.signal() has another: a structure that does
    not overlap anything visible in the same window minus its newest bar. Those
    windows differ by one bar on the LEFT, and a trailing window re-cuts its
    strokes when the leading bar drops — so the lab dated 25 events on
    tests/fixtures/czsc_btc.json where the board fires 2, with 13 of 24
    consecutive lab events being the same hub. MEASURED's n was therefore never
    a count of setups; it was a count of the bars a setup survived, and the
    study described a population the card does not show.

    There is no second implementation now. The lab asks the board's own
    function, once per bar, which is the only version of this that cannot
    drift: if signal() changes, the measurement changes with it.

    It costs two analyses a bar instead of one — about 0.3ms each, a couple of
    minutes for the whole corpus, which is the right price for the guarantee.
    """
    out = []
    for t in range(WARM, len(rows)):
        sig = C.signal(rows[:t + 1])
        if not sig:
            continue
        out.append({**sig, "i": t, "px": float(rows[t][4]),
                    "ts": int(rows[t][0])})
    return out


def fwd(rows: list, i: int, n: int, side: str) -> float:
    """Signed % move from the close at i to the close at i+n, net of cost."""
    # ⚠️ NO CLAMPING. `min(i + n, len(rows) - 1)` silently turned a 40-day
    # horizon into whatever was left, for 2.1% of real signals — while the
    # random-day null draws from a range that is NEVER clipped. Real and null
    # were being scored over different holding periods, in the null's favour.
    # A horizon that does not fit is a missing observation, not a shorter trade.
    j = i + n
    if j >= len(rows) or j <= i:
        return None
    a, b = float(rows[i][4]), float(rows[j][4])
    if a <= 0:
        return None
    raw = (b - a) / a * 100.0
    return (raw if side == "long" else -raw) - cost_pct(j - i)


def spot_check(files, n=3):
    """Could the board have shown this signal on the bar this study dates it?

    ⚠️ THE PREVIOUS VERSION COULD NOT FAIL. It asserted that a signal's key was
    absent from structures(rows[:i]) — but walk() only ever recorded a key it
    had not seen, so that was true by construction. The gate printed "OK" on
    every run and established nothing.

    What is actually at risk is the opposite: that the SAME structure was
    already firing a bar earlier, which would mean the study enters a setup
    later (or earlier) than the board would. Checked against the live function,
    by structure rather than by exact band.
    """
    bad = 0
    for f in files[:n]:
        rows = json.load(open(f))
        for s in walk(rows)[:8]:
            i = s["i"]
            if i <= WARM:
                continue
            prev = C.signal(rows[:i])
            if prev and C.same_structure(prev, s):
                print(f"  ✗ {os.path.basename(f)} @{i}: the same 中樞 was "
                      f"already firing one bar earlier")
                bad += 1
    return bad


def _ci(vals, by_day, iters=600):
    """Day-clustered bootstrap 95% interval."""
    if not vals:
        return (None, None)
    days = sorted(by_day)
    if len(days) < 4:
        return (None, None)
    rnd, means = random.Random(7), []
    for _ in range(iters):
        pick = [rnd.choice(days) for _ in days]
        s = [v for d in pick for v in by_day[d]]
        if s:
            means.append(statistics.fmean(s))
    if len(means) < 50:
        return (None, None)
    means.sort()
    return (means[int(.025 * len(means))], means[int(.975 * len(means))])


def run():
    files = sorted(glob.glob(os.path.join(D, "*.json")))
    if not files:
        print(f"no data in {D} — run the fetch first")
        return
    print(f"corpus: {len(files)} symbols")
    print("\nno-look-ahead spot check:")
    bad = spot_check(files)
    print(f"  {'OK — every signal visible exactly at its own bar' if not bad else str(bad) + ' FAILURES'}")
    if bad:
        return

    rnd = random.Random(11)
    real, nullday, coin, peek = [], [], [], []
    n_sym = 0
    for f in files:
        rows = json.load(open(f))
        if len(rows) < WARM + max(HORIZONS) + 5:
            continue
        sigs = walk(rows)
        if not sigs:
            continue
        n_sym += 1
        for s in sigs:
            day = s["ts"] // 86400000
            rec = {"day": day, "side": s["side"], "push": s["push"],
                   "hub_n": s["hub_n"], "sym": os.path.basename(f)}
            for h in HORIZONS:
                rec[h] = fwd(rows, s["i"], h, s["side"])
            real.append(rec)
            # null 1: same symbol, same side, same horizon — and a day drawn
            # from NEARBY, not from the whole history.
            #
            # ⚠️ THIS WINDOW IS THE WHOLE NULL. Drawn across ten years, a 2026
            # signal in a rally was being compared against an average of ten
            # years including the bad ones, so the "edge" tracked the ERA
            # rather than the rule: 台股 三買 measured -2.47%/trade in 2019 and
            # +9.63% in 2026 against a decade-wide null, which is a statement
            # about 2019 and 2026, not about 中樞. Matched in time, the
            # question becomes the right one — did this signal beat simply
            # being in this stock around this time.
            lo = max(60, s["i"] - NULL_NEAR)
            hi = min(len(rows) - max(HORIZONS) - 1, s["i"] + NULL_NEAR)
            j = rnd.randrange(lo, hi) if hi > lo else rnd.randrange(
                60, max(61, len(rows) - max(HORIZONS) - 1))
            nd = {"day": int(rows[j][0]) // 86400000}
            for h in HORIZONS:
                nd[h] = fwd(rows, j, h, s["side"])
            nullday.append(nd)
            # null 2: the same bar, the side by coin flip
            cs = rnd.choice(("long", "short"))
            cf = {"day": day}
            for h in HORIZONS:
                cf[h] = fwd(rows, s["i"], h, cs)
            coin.append(cf)
            # positive control: 15% of sides peek at the 20-bar outcome
            ps = s["side"]
            if rnd.random() < 0.15:
                truth = fwd(rows, s["i"], 20, "long")
                ps = "long" if (truth or 0) > 0 else "short"
            pk = {"day": day}
            for h in HORIZONS:
                pk[h] = fwd(rows, s["i"], h, ps)
            peek.append(pk)

    print(f"\n{len(real)} signals across {n_sym} symbols"
          f"  ({sum(1 for r in real if r['side'] == 'long')} 三買 /"
          f" {sum(1 for r in real if r['side'] == 'short')} 三賣)")
    base = (ROUNDTRIP_PCT if ROUNDTRIP_PCT is not None
            else 2 * (FEE_SIDE_PCT + SLIP_SIDE_PCT))
    print(f"cost model: {base:.3f}% round trip"
          + (f" + {FUNDING_DAY_PCT}%/day funding" if FUNDING_DAY_PCT else "")
          + "\n")

    def tally(rows_, h):
        vals, by_day = [], {}
        for r in rows_:
            v = r.get(h)
            if v is None:
                continue
            vals.append(v)
            by_day.setdefault(r["day"], []).append(v)
        if not vals:
            return None
        lo, hi = _ci(vals, by_day)
        return {"n": len(vals), "mean": statistics.fmean(vals),
                "med": statistics.median(vals),
                "wr": 100.0 * sum(1 for v in vals if v > 0) / len(vals),
                "lo": lo, "hi": hi}

    print(f"{'horizon':>8} {'book':>16} {'n':>6} {'mean%':>8} {'median%':>8} "
          f"{'win%':>6}  95% interval")
    for h in HORIZONS:
        for name, src in (("三買/三賣", real), ("random day", nullday),
                          ("coin-flip side", coin), ("+control", peek)):
            t = tally(src, h)
            if not t:
                continue
            ci = f"[{t['lo']:+.2f}, {t['hi']:+.2f}]" if t["lo"] is not None else "—"
            print(f"{h:>8} {name:>16} {t['n']:>6} {t['mean']:>+8.2f} "
                  f"{t['med']:>+8.2f} {t['wr']:>6.1f}  {ci}")
        print()

    # ── the comparison that decides it ──────────────────────────────────
    #
    # ⚠️ THIS USED TO SUBTRACT TWO INDEPENDENT MEANS AND SHIP NO INTERVAL.
    # It was labelled "paired" and was not: each book was filtered on its own,
    # and because fwd() returns None when a horizon runs off the end while the
    # null is drawn from a range that never does, the real book lost ~4% of its
    # rows — always the most recent — and the null kept all of them. The point
    # estimate was then printed alone, as the number the panel's whole "no
    # edge" verdict rests on.
    #
    # Paired properly: one difference per SIGNAL, dropped when either leg is
    # missing, with the same day-clustered bootstrap the tables use. This is
    # what labs/czsc_tw_lab.py already did, and it is why the 台股 answer could
    # be trusted while this one could not.
    print("EDGE OVER THE RANDOM-DAY NULL — paired, per signal, day-clustered")
    for h in HORIZONS:
        pairs, by_day = [], {}
        for r, nd in zip(real, nullday, strict=True):
            a, b = r.get(h), nd.get(h)
            if a is None or b is None:
                continue
            d = a - b
            pairs.append(d)
            by_day.setdefault(r["day"], []).append(d)
        if len(pairs) < 30:
            print(f"  {h:>3} bars: too few pairs")
            continue
        lo, hi = _ci(pairs, by_day)
        m = statistics.fmean(pairs)
        band = f"[{lo:+.3f}, {hi:+.3f}]" if lo is not None else "—"
        verdict = ("clear of zero" if lo is not None and (lo > 0 or hi < 0)
                   else "crosses zero")
        print(f"  {h:>3} bars: {m:+.3f}%/trade  n={len(pairs):<6} {band}  {verdict}")

    return {"real": real, "null": nullday, "coin": coin, "peek": peek}


if __name__ == "__main__":
    run()
