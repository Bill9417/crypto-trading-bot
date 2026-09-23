"""缠论 structure — 包含處理 → 分型 → 筆 → 中樞.

WHY THIS EXISTS. Every engine in this repo reads price through an INDICATOR
(RSI, EMA, ATR, funding, OI) or through a level drawn from swing highs. None of
them reads STRUCTURE: where price sits relative to a region the market has
actually spent time overlapping. 中樞 is that region, and it is defined by
overlap rather than by a lookback window anybody chose — which is the one thing
here that is not another parameter to tune.

Ported from the idea in waditu/czsc, NOT from its code: that library is a Rust
core behind PyO3 needing Python ≥3.10, and the four rules below are short
enough that a dependency would cost more than it saves. It also ships no
evidence of its own — "open source for technical exchange only" — so what is
borrowed here is the vocabulary, and whether it pays is measured in
labs/czsc_lab.py like everything else.

THE FOUR RULES, in order. Each one consumes the output of the one above.

1. 包含處理 (inclusion). If bar B's range is entirely inside bar A's, they are
   one bar. Which way they merge depends on the direction of travel INTO the
   pair — up-trend keeps the higher high and the higher low, down-trend the
   lower of each. Without this the fractal test below fires on noise.

2. 分型 (fractal). Three consecutive MERGED bars where the middle one has the
   highest high (頂分型) or the lowest low (底分型). This is a local extreme
   that the next bar has already confirmed — it is never read off the forming
   bar, which is how this repo's phantom fills happened once already.

3. 筆 (stroke). A move from a 頂 to a 底 or back. The two fractals must be of
   OPPOSITE kind and far enough apart (BI_MIN merged bars) that the stroke is a
   move rather than a wobble. Strokes strictly alternate.

4. 中樞 (hub). Three consecutive strokes whose ranges all overlap. ZG is the
   lowest of their highs, ZD the highest of their lows; the hub exists only if
   ZG > ZD. That overlap is the market agreeing on a price for a while.

NO LOOK-AHEAD ANYWHERE. Every function takes bars up to an index and uses only
bars at or before it. A fractal at i is known at i+1, a stroke only once its
closing fractal is known, a hub only once its third stroke is complete. The
tests assert this by re-running on truncated input and demanding the same
answer — the failure mode that made 22 phantom losses look like a strategy.
"""
from __future__ import annotations

import os

# A stroke needs this many MERGED bars from one fractal's peak to the next.
# czsc's own default is 5 (the "old" 筆 definition wants 7); it is exposed
# because it is the one number here that is a choice, and the lab sweeps it.
BI_MIN = int(os.getenv("CZSC_BI_MIN", "5"))


class Bar:
    """One merged K-line. `i` is the index of the LAST raw bar folded in, so a
    structure can always be mapped back to a real timestamp."""

    __slots__ = ("ts", "hi", "lo", "i")

    def __init__(self, ts, hi, lo, i):
        self.ts, self.hi, self.lo, self.i = ts, float(hi), float(lo), int(i)

    def __repr__(self):  # pragma: no cover — debugging only
        return f"Bar({self.i} {self.lo:.6g}-{self.hi:.6g})"


def merge_include(ohlcv: list) -> list:
    """包含處理. ohlcv rows are [ts, o, h, l, c, v]; returns merged Bars.

    The direction is taken from the last two ACCEPTED bars, not from the raw
    series — after a merge the previous bar's range has changed, and using the
    raw pair is the classic way to get this subtly wrong.
    """
    out: list[Bar] = []
    for i, r in enumerate(ohlcv or []):
        hi, lo = float(r[2]), float(r[3])
        if hi < lo:                       # a corrupt row, not a market event
            hi, lo = lo, hi
        if len(out) < 2:
            out.append(Bar(r[0], hi, lo, i))
            continue
        prev = out[-1]
        contains = (hi <= prev.hi and lo >= prev.lo) or (hi >= prev.hi and lo <= prev.lo)
        if not contains:
            out.append(Bar(r[0], hi, lo, i))
            continue
        up = prev.hi > out[-2].hi         # direction of travel into the pair
        if up:
            prev.hi, prev.lo = max(prev.hi, hi), max(prev.lo, lo)
        else:
            prev.hi, prev.lo = min(prev.hi, hi), min(prev.lo, lo)
        prev.ts, prev.i = r[0], i
    return out


def fractals(bars: list) -> list:
    """分型. [{k: 'top'|'bottom', m: index of the middle bar in `bars`}].

    Strictly greater / strictly less: an equal high is not a new extreme, and
    treating it as one produces two fractals where the market made one.
    """
    out = []
    for j in range(1, len(bars) - 1):
        a, b, c = bars[j - 1], bars[j], bars[j + 1]
        if b.hi > a.hi and b.hi > c.hi:
            out.append({"k": "top", "m": j})
        elif b.lo < a.lo and b.lo < c.lo:
            out.append({"k": "bottom", "m": j})
    return out


def strokes(bars: list, fx: list = None, bi_min: int = None) -> list:
    """筆. [{dir: 'up'|'down', a, b, hi, lo, ...}] where a/b index `bars`.

    Two fractals of OPPOSITE kind, at least `bi_min` merged bars apart, and the
    closing one must actually be more extreme than any competing fractal of its
    own kind in between — otherwise a weak top ends a stroke that the market
    went on to extend, and every hub built on it is drawn at the wrong price.
    """
    bi_min = BI_MIN if bi_min is None else bi_min
    fx = fractals(bars) if fx is None else fx
    if not fx:
        return []
    out, cur = [], fx[0]
    for f in fx[1:]:
        if f["k"] == cur["k"]:
            # Same kind: keep whichever is the real extreme and move on. This
            # is the "a new low makes the old low irrelevant" rule.
            better = (bars[f["m"]].hi > bars[cur["m"]].hi) if f["k"] == "top" \
                else (bars[f["m"]].lo < bars[cur["m"]].lo)
            if better and not out:
                cur = f
            elif better and out:
                # Extend the stroke already recorded rather than starting a new
                # one that would overlap it.
                last = out[-1]
                if last["b"] == cur["m"]:
                    last["b"] = f["m"]
                    last["hi"] = max(bars[k].hi for k in range(last["a"], f["m"] + 1))
                    last["lo"] = min(bars[k].lo for k in range(last["a"], f["m"] + 1))
                    last["end_i"] = bars[f["m"]].i
                cur = f
            continue
        if f["m"] - cur["m"] < bi_min:
            continue                       # a wobble, not a stroke
        a, b = cur["m"], f["m"]
        out.append({
            "dir": "up" if cur["k"] == "bottom" else "down",
            "a": a, "b": b,
            "hi": max(bars[k].hi for k in range(a, b + 1)),
            "lo": min(bars[k].lo for k in range(a, b + 1)),
            "start_i": bars[a].i, "end_i": bars[b].i,
        })
        cur = f
    return out


def hubs(bis: list) -> list:
    """中樞. Three consecutive overlapping strokes → one region.

    ZG = min of the three highs, ZD = max of the three lows. A hub exists only
    where ZG > ZD; that inequality IS the definition of overlap, which is why
    there is no threshold to pick here.

    A fourth stroke that still overlaps EXTENDS the hub rather than starting a
    new one (中樞延伸) — without that, a long consolidation reads as a run of
    separate hubs and every "broke out of the hub" test fires repeatedly inside
    one range.
    """
    out = []
    i = 0
    while i + 2 < len(bis):
        tri = bis[i:i + 3]
        zg = min(b["hi"] for b in tri)
        zd = max(b["lo"] for b in tri)
        if zg <= zd:
            i += 1
            continue
        # ⚠️ THE BAND IS FIXED BY THE FIRST THREE STROKES AND NEVER NARROWS.
        # The first version re-ran min/max over every absorbed stroke, so each
        # extension tightened ZG..ZD; a long consolidation collapsed the band
        # toward a point, and the stroke that "left the hub" had usually left
        # nothing — the band had just become too thin to overlap. Measured on
        # 139 symbols: 1,689 hubs, mean 6.6 strokes and one of 24, and only 57
        # entries survived out of the whole corpus, 48 of them short, because
        # the collapse was not symmetric.
        # Extension means price kept COMING BACK to the original range, which
        # is what 中樞延伸 says and what makes "price left the hub" mean
        # something.
        j = i + 3
        while j < len(bis) and bis[j]["lo"] < zg and bis[j]["hi"] > zd:
            j += 1
        out.append({
            "zg": zg, "zd": zd,
            "a": i, "b": j - 1,                    # stroke range, inclusive
            "start_i": bis[i]["start_i"], "end_i": bis[j - 1]["end_i"],
            "n": j - i,                            # strokes in the hub
        })
        i = j
    return out


def analyse(ohlcv: list, bi_min: int = None) -> dict:
    """One pass: merged bars, fractals, strokes, hubs. Everything downstream
    reads this rather than recomputing, because four passes over the same bars
    is how two callers end up disagreeing about where a hub is."""
    bars = merge_include(ohlcv)
    fx = fractals(bars)
    bis = strokes(bars, fx, bi_min)
    return {"bars": bars, "fx": fx, "bis": bis, "zs": hubs(bis)}
