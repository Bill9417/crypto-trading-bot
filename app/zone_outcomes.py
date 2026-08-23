"""
📓 Outcome book for the zone (SELL/LONG at the box) signals.

A THIN WRAPPER, not a copy. flip_outcomes already owns the settle/tally logic
— which itself delegates to strategy4_outcomes.settle — and every function
there already accepts an explicit store. So this file supplies a different
FILE and reuses the rest. A second implementation of "walk the candles and
decide what happened" is how two books start disagreeing about what a win is.

The book exists before the signal is trusted, on purpose: the zone shape
measured +0.175R with-trend over 3,653 replayed entries, but the plain cut
died when the best five symbols were removed and the early half of the window
straddled zero. That is promising, not proven, and the only thing that settles
it is a forward record nobody can tune.
"""
import os

import flip_outcomes as F

STORE_FILE = os.path.join(os.path.dirname(__file__), "zone_outcomes.json")


def load() -> dict:
    return F.load(STORE_FILE)


def save(store: dict) -> None:
    F.save(store, STORE_FILE)


def note(sig: dict, now_ts: float = None) -> bool:
    """Record one alerted zone entry. False if it was already there, or if
    every slot was full when it fired — and the skip is PERSISTED either way
    (see flip_outcomes.note)."""
    return F.note(sig, now_ts, path=STORE_FILE)


def tick(client=None, now_ts: float = None) -> dict:
    """Settle whatever is due. Same cadence and caps as the flip book."""
    store = load()
    done = F.evaluate_open(client, store, now_ts)
    save(store)
    return {**done, "open": len(store["open"]), "closed": len(store["closed"])}


def stats(segment: str = "all") -> dict:
    return F.stats(load(), segment)


# The zone shape's OWN measurement, RE-RUN 2026-08-23 after zones.py was made
# a faithful mirror of the .pine. The previous numbers here (+0.082R over 3,653
# entries) described a different detector — 3-bar pivots, percentage boxes, no
# strength score, no role flipping, and a bounce that fired on the opposite bar
# — so they were deleted rather than kept for comparison. A measurement of the
# wrong machine is not a baseline.
#
# Method unchanged: replayed bar by bar over the most liquid Binance USDT
# perps, 1,000×15m each, same bracket and the same pessimistic intra-candle
# rule as every other book here (a bar touching both levels is scored as the
# stop). 324 signals had no stop inside 0.5-6% and were declined, not counted.
#
# THE RESULT, and it is not the one the shape deserves: gross of costs the
# edge is real at +0.168R with an interval clear of zero. Net of costs it is
# -0.171R, also clear of zero, because the stop sits just beyond a zone that
# is only 0.50 × ATR50 thick — a MEDIAN STOP OF 0.94%, on which a round trip
# of 0.055%/side plus 10bp/side slippage costs 0.339R. The indicator is right
# about where price turns; this repo's stop rule is what loses the money.
MEASURED = {
    "n": 493, "exp": -0.171, "ci": [-0.300, -0.042], "wr": 38.9, "pf": 0.79,
    # The whole story in two lines.
    "gross": {"n": 493, "exp": 0.168, "ci": [0.039, 0.298]},
    "cost_per_trade": 0.339, "median_stop_pct": 0.94,
    # The indicator's two signal types, which are different trades.
    "bounce": {"n": 193, "exp": -0.333, "ci": [-0.533, -0.133]},
    "break": {"n": 300, "exp": -0.067, "ci": [-0.235, 0.101]},
    "long": {"n": 290, "exp": 0.001, "ci": [-0.170, 0.173]},
    "short": {"n": 203, "exp": -0.417, "ci": [-0.608, -0.227]},
    # The parts that stop this being an accident of one window: it is negative
    # in BOTH halves and gets worse without the best symbols, so the sign is
    # not resting on a lucky few. The one positive cut, break-long at +0.173R,
    # has an interval containing zero and is a hypothesis, not a finding.
    "minus_top5": {"n": 445, "exp": -0.255, "ci": [-0.389, -0.122]},
    "early_half": {"n": 246, "exp": -0.230, "ci": [-0.414, -0.047]},
    "late_half": {"n": 247, "exp": -0.112, "ci": [-0.293, 0.069]},
    "break_long": {"n": 171, "exp": 0.173, "ci": [-0.053, 0.399]},
    "window": "2026-08-23, 52 symbols × ~10 days of 15m",
    # One window, one regime. The short side being far worse than the long
    # side is exactly what a bull window produces whether or not the rule is
    # bad, so it is reported and not acted on.
    "caveat": "one window, one regime",
}


def basis() -> dict:
    """The zone book's own terms. It shares flip's settle logic and its
    concurrency cap, but NOT its stop rule: the stop sits beyond the far side
    of the zone that produced the signal, and a stop distance outside
    MIN/MAX_STOP_PCT means no trade at all rather than an invented one."""
    import zones
    return F.basis({
        "entry": "訊號那根 K 的收盤價（實際成交會有價差，已用滑價估算）",
        "sl": "區間另一側再加緩衝（結構性停損；距離不在 "
              f"{zones.MIN_STOP_PCT * 100:.1f}%–{zones.MAX_STOP_PCT * 100:.1f}% "
              "之間就不進場）",
        "tp": f"停損距離 × {zones.TP_R:g}",
    })


def web_view(limit: int = 20) -> dict:
    """The board, with the ZONE's numbers on it.

    flip_outcomes.web_view() attaches MEASURED / MEASURED_OOS / MEASURED_SEQ —
    the FLIP's track record. Passing those through would have put another
    strategy's evidence next to these signals, which is the worst kind of
    wrong: plausible, specific, and about something else.
    """
    v = F.web_view(load(), limit)
    for k in ("measured", "measured_oos", "measured_seq"):
        v.pop(k, None)
    v["measured"] = MEASURED
    # Same reason as the MEASURED swap above: flip's basis describes flip's
    # stop rule, and these signals do not use it.
    v["basis"] = basis()
    return v
