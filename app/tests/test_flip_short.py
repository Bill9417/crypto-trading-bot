"""支撐翻壓力 — the breakdown mirror, and the fence that keeps it watch-only.

The owner asked for the short version of 壓力翻支撐 on the reasoning that a
break through support with nothing beneath it tends to fall the same way a
break through resistance tends to fly. It was measured BEFORE it was built,
on 60 symbols × 30d of real 15m candles, against a matched null (random entry,
same symbol, same geometry, same hold, five seeds):

    支撐翻壓力       n=358  gross -0.125R   net -0.305R
    matched null     n=358  gross -0.122R   net -0.304R
    EDGE OVER NULL   -0.003R   (下方無撐 subset: +0.000R)

Zero. Not "small" — the shape carries no information a coin flip in the same
window would not have carried. So the mirror ships as STRUCTURE ON A CHART and
these tests are what stop it from quietly becoming a strategy: no alert, no
book row, and a card that cannot render the shapes without rendering what they
measured.
"""
import inspect
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import breakout_flip as B  # noqa: E402
import strategy2_scanner as S2  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _bars(closes, highs=None, lows=None):
    highs = highs or [c * 1.001 for c in closes]
    lows = lows or [c * 0.999 for c in closes]
    return [[i * 900000, c, h, lo, c, 100.0]
            for i, (c, h, lo) in enumerate(zip(closes, highs, lows, strict=True))]


def _breakdown_series():
    """A support shelf at 100 touched twice, broken down, retested from below.

    Built rather than sampled so the assertion is about the RULE, not about
    whatever a particular coin did last Tuesday.
    """
    c = [130.0 - i * 0.30 for i in range(40)]          # drift down to ~118
    lows = [x * 0.999 for x in c]
    # two touches of the 100 shelf, with a bounce between them
    for leg in (0, 1):
        c += [118.0 - i * 3.0 for i in range(6)]        # down to 100
        lows += [x * 0.999 for x in c[-6:]]
        lows[-1] = 100.0                                 # the touch
        c += [100.0 + i * 3.0 for i in range(6)]         # bounce back to 118
        lows += [x * 0.999 for x in c[-6:]]
    c += [118.0 - i * 4.0 for i in range(6)]             # roll over again
    lows += [x * 0.999 for x in c[-6:]]
    c += [96.0, 95.0]                                    # BREAK: close below 100
    lows += [95.5, 94.5]
    c += [99.0, 98.5, 98.0]                              # retest from below
    lows += [98.0, 97.5, 97.0]
    highs = [x * 1.001 for x in c]
    highs[-3] = 99.9                                     # pokes INTO the zone
    return _bars(c, highs, lows)


# ── the shape is actually detected ──────────────────────────────────────────

def test_it_finds_a_breakdown_and_names_the_anatomy():
    oh = _breakdown_series()
    sig = B.detect_short(oh)
    assert sig, "the constructed support break was not detected"
    assert sig["side"] == "short"
    assert sig["zone_bottom"] > sig["price"], \
        "the flipped zone must sit ABOVE price — that is what makes it a short"
    assert sig["break_idx"] < sig["flip_idx"] <= sig["at"]
    assert sig["touches"] >= B.MIN_TOUCHES


def test_the_long_detector_does_not_fire_on_it():
    """Same bars. If both sides fire on one chart, one of them is not reading
    what it claims to read."""
    assert not B.detect(_breakdown_series())


def test_a_reclaim_inside_the_retest_window_kills_it():
    """Closing back above the zone top means the breakdown failed. That is the
    premise of the stop, so it must also be the premise of the entry.

    The reclaim has to land BETWEEN the break and the retest to test anything:
    moving the last bar instead just lifts price above the zone, and then the
    detector declines for an unrelated reason — which is how the first version
    of this test passed with the reclaim branch deleted.
    """
    oh = _breakdown_series()
    assert B.detect_short(oh), "fixture no longer detects; the mutation is untested"
    sig = B.detect_short(oh)
    i = sig["break_idx"] + 1
    assert i < sig["flip_idx"], "no room between break and retest to reclaim in"
    oh[i][4] = sig["zone_top"] * 1.05        # a close back above the shelf
    oh[i][2] = sig["zone_top"] * 1.06
    assert not B.detect_short(oh), \
        "price reclaimed the zone and the breakdown was still reported"


def test_the_stop_sits_above_the_zone_not_at_a_chosen_percentage():
    sig = B.detect_short(_breakdown_series())
    pl = B.plan_short(sig)
    assert pl["side"] == "short"
    assert pl["sl"] > sig["zone_top"], "the stop is not above the flipped zone"
    assert abs(pl["sl"] - sig["zone_top"] * 1.0015) < 1e-6, (
        "the stop is not DERIVED from the zone — a percentage that happens to "
        "clear it is not a structural stop")
    assert pl["tp"] < pl["entry"] < pl["sl"], "short geometry is inverted"
    assert abs(pl["rr"] - 2.0) < 1e-9


# ── anti-lookahead: the same two levers the long side needs ─────────────────

def test_a_pivot_confirmed_after_the_decision_cannot_veto_it():
    """swing_lows must respect known_by. Without it, a low printed AFTER the
    bar being judged becomes floor that was 'in the way' at decision time."""
    lows = [10, 9, 8, 7, 6, 5, 6, 7, 8, 9, 10, 11, 12]
    early = B.swing_lows(lows, known_by=6)
    late = B.swing_lows(lows)
    assert late, "the pivot exists in the full series"
    assert all(i + B.PIVOT_RIGHT <= 6 for i, _ in early), \
        "a pivot invisible at bar 6 was returned as if it were known"


def test_the_breakdowns_own_spike_low_is_not_counted_as_the_floor():
    """A breakdown prints a new local low; three bars later that is a
    confirmed pivot BELOW price. Without `before`, the move's own spike reads
    as support holding it up and every genuine flip disqualifies itself."""
    lows = [100.0] * 30 + [90.0] + [95.0] * 10
    with_spike = B.underfoot_room(lows, 96.0, len(lows) - 1, since=0)
    without = B.underfoot_room(lows, 96.0, len(lows) - 1, before=30, since=0)
    assert with_spike["blue_sky"] is False
    assert without["blue_sky"] is True, \
        "`before` does not exclude the break's own low"


def test_the_room_window_matches_the_zone_window():
    """`since` must be honoured, or how many candles the caller happened to
    pass in decides the verdict — the Q/USDT bug, mirrored."""
    lows = [100.0] * 5 + [50.0] + [100.0] * 40
    assert B.underfoot_room(lows, 96.0, 45, since=0)["blue_sky"] is False, \
        "the old low is inside the window and must be seen"
    assert B.underfoot_room(lows, 96.0, 45, since=10)["blue_sky"] is True, \
        "a pivot from outside the caller's lookback still vetoed the setup"


# ── the fence: it must stay watch-only ──────────────────────────────────────

def _short_block():
    src = inspect.getsource(S2)
    i = src.index("consider_short")
    return src[max(0, i - 900):i + 900]


def test_the_mirror_never_alerts():
    blk = _short_block()
    assert "send_message" not in blk, \
        "the breakdown mirror is wired to Telegram — it has NO measured edge"


def test_the_mirror_never_opens_a_book_row():
    blk = _short_block()
    for book in ("flip_outcomes", "trade_log"):
        assert book not in blk, (
            f"the mirror writes to {book}; a zero-edge shape must not be "
            "recorded as if it were a trade taken")


def test_consider_short_asks_for_no_extra_api_call():
    """oi_context() costs a call per hit. Enriching something that will never
    be traded is the definition of paying for nothing."""
    src = inspect.getsource(B.consider_short)
    src = src.replace(B.consider_short.__doc__ or "", "")   # prose is not code
    assert "oi_context" not in src


def test_the_forming_candle_is_dropped():
    """The scanner patches a live price onto the last row, so a flip confirmed
    on it can un-confirm two minutes later."""
    assert "ohlcv[:-1]" in inspect.getsource(B.consider_short)


# ── the verdict travels with the rows ───────────────────────────────────────

def test_the_measured_verdict_says_no_edge_and_is_not_rounded_away():
    m = B.MEASURED_SHORT
    assert m["verdict"] == "no edge"
    assert abs(m["edge_vs_null"]) < 0.05, \
        "MEASURED_SHORT claims an edge this side was measured not to have"
    assert m["net"] < 0
    assert m["n"] > 0 and m["window"] and m["measured"]


def test_the_endpoint_ships_the_verdict_with_the_rows():
    src = open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()
    i = src.index('view["shorts"]')
    blk = src[i:i + 400]
    assert "short_measured" in blk, \
        "the rows can be rendered without the verdict that qualifies them"


def test_the_dashboard_no_longer_draws_the_mirror():
    """Removed 2026-09-13 at the owner's request, pointing at its own verdict
    card: 「I don't need this on the web」.

    The removal agrees with the measurement two tests above — 358 backtested
    trades at -0.003R against its own null. Not "unproven": measured, and found
    to be nothing. A shape with no edge, no entry, no stop and no target was
    taking room on the board it could not earn.

    What is pinned here is that it STAYS gone as a board, and that the detector
    underneath did not go with it.
    """
    html = open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8").read()
    code = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    code = re.sub(r"/\*.*?\*/", " ", code, flags=re.S)
    code = "\n".join(re.sub(r"//.*$", "", ln) for ln in code.split("\n"))
    for gone in ("flip-short-wrap", "flip-short-row", "flip-short-note",
                 "paintShorts"):
        assert gone not in code, f"the breakdown mirror is back on the dashboard ({gone})"


def test_the_detector_and_its_payload_survived_the_removal():
    """Only the BOARD went. breakout_flip still finds the shape and /api/flips
    still ships it with its verdict, so /coin or any future surface can render
    it — and if one ever does, test_the_endpoint_ships_the_verdict_with_the_rows
    still forces the verdict to travel with the rows."""
    import breakout_flip
    assert breakout_flip.MEASURED_SHORT["n"] == 358
    src = open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()
    assert 'view["shorts"]' in src and "short_measured" in src, \
        "the payload lost the mirror when the board went"
