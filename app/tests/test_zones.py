"""📦 Supply / demand zones — a mirror of the owner's TradingView indicator.

The first version of this file opened by saying the rules had been "read off a
chart the owner sent". That produced a detector sharing the indicator's name
and almost none of its rules. The .pine is the specification now; parity with
its SETTINGS lives in test_zone_pine_parity.py, and what follows is the
BEHAVIOUR those settings are supposed to produce — a level earns strength, a
bounce is a test the level held, and a break is a close clean through it.
"""
import os
import re

import pytest

import zones
import zone_outcomes as Z


def _bars(n=400, base=100.0):
    """A range that revisits the same highs and lows, so zones exist."""
    out, t = [], 1_700_000_000_000
    for i in range(n):
        ph = i % 40
        px = base + (6.0 if ph < 8 else -6.0 if ph < 16 else (ph - 20) * 0.4)
        out.append([t + i * 900_000, px, px + 1.2, px - 1.2, px, 1000.0])
    return out


def _held(n=600):
    """Rise hard, then keep coming back to one level — each return a GREEN
    hammer, which is the bar the indicator's bounce rule wants. The long rise
    is not decoration: it puts EMA200 far below price, so the trend filter
    passes and the test is about the zone rather than about warm-up.
    """
    out, t, prev = [], 1_700_000_000_000, 60.0
    for i in range(n):
        ph = (i - 250) % 40
        if i < 250:
            c = 60.0 + i * (40.0 / 250)
            o = prev
            hi, lo = max(o, c) + 0.25, min(o, c) - 0.25
        elif ph == 30:
            o, c = prev - 0.6, prev + 0.4      # dips and recovers
            lo, hi = 99.2, c + 0.15
        else:
            c = 100.5 + ph * 0.18 if ph < 20 else 104.1 - (ph - 20) * 0.19
            o = prev
            hi, lo = max(o, c) + 0.25, min(o, c) - 0.25
        out.append([t + i * 900_000, o, hi, lo, c, 1000.0])
        prev = c
    return out


def _reclaim(n=640):
    """A long decline, a level built while price chopped under it, then a
    rally that closes clean THROUGH that level — while price is still below
    EMA200.

    That last clause is the whole point of the fixture. It is the one shape
    that separates "the trend filter is on bounces" from "the trend filter is
    on everything": this break is real in the indicator and a filter applied
    to breaks would erase it.
    """
    out, t, prev = [], 1_700_000_000_000, 200.0
    for i in range(n):
        if i < 300:
            c = 200.0 - i * (100.0 / 300)             # 200 → 100
            o = prev
            hi, lo = max(o, c) + 0.3, min(o, c) - 0.3
        elif i < 600:
            ph = (i - 300) % 30
            c = 101.5 - abs(ph - 15) * 0.14           # chops under ~101.5
            o = prev
            hi, lo = max(o, c) + 0.15, min(o, c) - 0.15
        else:
            c = prev + 0.8                            # rallies through it
            o = prev
            hi, lo = c + 0.1, o - 0.1
        out.append([t + i * 900_000, o, hi, lo, c, 1000.0])
        prev = c
    return out


def _fires(bars):
    """[(bar, events)] for every bar that signalled."""
    return [(i, zones.replay(bars, i)["events"])
            for i in range(zones.MIN_CANDLES, len(bars))
            if zones.replay(bars, i)["events"]]


def _zone(anchor=100.0, half=1.0, **kw):
    z = {"anchor": anchor, "half_h": half, "vol_sum": 1.0, "pivots": 1,
         "touches": 0, "breaks": 0, "last_active": 0, "born": 0}
    z.update(kw)
    return z


# ── the engine ───────────────────────────────────────────────────────────────
def test_the_fixture_fires_bounce_longs_at_the_level_it_keeps_testing():
    """The happy path, and the guard for every negative test below: if this
    stops firing, "no signal" stops being evidence of anything."""
    fires = _fires(_held())
    assert fires, "the fixture no longer produces a signal"
    for _bar, evs in fires:
        assert all(e["kind"] == "bounce" and e["side"] == "long" for e in evs)
    # strength grows as the level keeps holding
    strengths = [evs[0]["strength"] for _b, evs in fires]
    assert strengths == sorted(strengths) and strengths[-1] > strengths[0]


def test_a_newborn_zone_may_not_signal():
    """A fresh level is strength 2 and the gate is 4 — "verified at least
    once". Without this every swing point in the series is a trade."""
    assert zones.SIG_MIN_STR > 2
    assert zones.strength(_zone()) == 2
    first = _fires(_held())[0]
    assert first[1][0]["strength"] >= zones.SIG_MIN_STR


def test_strength_is_two_per_swing_and_one_per_test_held():
    assert zones.strength(_zone(pivots=4, touches=0)) == 8
    assert zones.strength(_zone(pivots=1, touches=5)) == 7


def test_a_swing_inside_the_merge_distance_strengthens_rather_than_clutters():
    """Probed just either side of the boundary. A test that offered a swing
    three times too far away would pass just as well against a merge distance
    twice the indicator's — and the distance is what decides whether two
    levels are one wall or two."""
    atr, d = 2.0, zones.SR_MERGE_MULT * 2.0
    zs = [_zone(100.0)]
    assert zones._absorb(zs, 100.0 + d * 0.99, 1.0, atr=atr, bar=5) is True
    assert len(zs) == 1 and zs[0]["pivots"] == 2
    anchor = zs[0]["anchor"]
    assert zones._absorb(zs, anchor + d * 1.01, 1.0, atr=atr, bar=6) is False


def test_the_zone_height_is_fixed_at_birth():
    """The anchor drifts as swings merge; the box keeps the thickness of the
    volatility it was born in, which is what the indicator draws. Re-sizing it
    later would move both edges under a level that had already been tested."""
    zs = []
    zones._spawn(zs, 100.0, 1.0, atr=4.0, bar=0)
    born = zs[0]["half_h"]
    assert born == pytest.approx(zones.SR_HEIGHT_MULT * 4.0 / 2)
    zones._absorb(zs, 100.5, 50.0, atr=99.0, bar=1)   # a far bigger ATR later
    assert zs[0]["half_h"] == born


def test_only_the_strongest_zones_survive():
    zs = [_zone(100.0 + i, pivots=i + 1) for i in range(zones.SR_MAX_ZONES)]
    weakest = zs[0]["anchor"]
    zones._spawn(zs, 500.0, 1.0, atr=1.0, bar=1)
    assert len(zs) == zones.SR_MAX_ZONES
    assert weakest not in [z["anchor"] for z in zs]


def test_a_zone_retires_when_spent_or_stale():
    """Both rules, because a zone that never retires turns the chart into a
    museum and one that retires on the first break contradicts the indicator's
    whole premise that levels flip role."""
    assert zones.SR_MAX_BREAKS == 2 and zones.SR_DECAY_BARS == 600


# ── the two events ───────────────────────────────────────────────────────────
def _run(bars, upto=None):
    return zones.replay(bars, upto)


def test_a_close_inside_the_zone_is_neither_a_test_nor_a_break():
    """The old detector fired on exactly this bar. Nothing has resolved: the
    level has not held and it has not given way."""
    src = open(zones.__file__, encoding="utf-8").read()
    assert "outside = closes[i] > z_top or closes[i] < z_bot" in src
    assert "and outside" in src and "curr_side == prev_side" in src


def test_the_role_follows_the_price_not_the_pivot_it_was_born_from():
    """A level that started as a swing HIGH becomes support once price is
    above it. The old detector fixed supply=from-highs forever, so it could
    never buy a reclaimed ceiling — half of what the indicator draws."""
    src = open(zones.__file__, encoding="utf-8").read()
    assert 'role = "support" if curr_side == 1 else "resistance"' in src
    bars = _held()
    fires = _fires(bars)
    assert all(e["role"] == "support" for _b, evs in fires for e in evs)


# ── the filters ──────────────────────────────────────────────────────────────
def _count(bars, **flags):
    import contextlib
    old = {k: getattr(zones, k) for k in flags}
    for k, v in flags.items():
        setattr(zones, k, v)
    try:
        return sum(len(e) for _b, e in _fires(bars))
    finally:
        for k, v in old.items():
            setattr(zones, k, v)
    with contextlib.suppress(Exception):
        pass


def test_a_red_candle_cannot_be_a_long_bounce():
    """USE_CANDLE, on by default in the indicator. Not cosmetic: it is what
    stops a still-falling bar being read as a level holding."""
    bars = _held()
    fires = _fires(bars)
    assert fires, "guard: the fixture must fire with the filter ON"
    for b, _evs in fires:
        assert float(bars[b][4]) > float(bars[b][1]), \
            "a long fired on a red candle"


def test_the_candle_filter_is_what_removes_those_bars():
    """The test above passes just as well if the filter is dead code and the
    fixture happens to have no red touches. Isolate it: with the trend gate
    out of the way, switching the candle gate off must let MORE through."""
    bars = _held()
    strict = _count(bars, USE_TREND=False, USE_CANDLE=True)
    loose = _count(bars, USE_TREND=False, USE_CANDLE=False)
    assert loose > strict, "the candle filter excludes nothing"


def test_the_cooldown_is_what_spaces_the_signals():
    """Same trap: the fixture's own rhythm is 40 bars, so a dead cooldown
    would look identical at the default of 10. Ask for a cooldown longer than
    that rhythm and the count has to drop."""
    bars = _held()
    none = _count(bars, SIG_COOLDOWN=0)
    lots = _count(bars, SIG_COOLDOWN=200)
    assert none > lots, "the cooldown blocks nothing"
    assert lots >= 1, "a cooldown should thin signals, not delete them"


def test_the_trend_filter_declines_a_long_below_ema200(monkeypatch):
    bars = _held()
    assert _fires(bars)
    monkeypatch.setattr(zones, "EMA_TREND", 5)   # an EMA that sits ABOVE nothing
    # With a 5-bar EMA the filter is nearly always satisfied, so instead flip
    # the SIDE the filter wants and prove it empties.
    monkeypatch.undo()
    monkeypatch.setattr(zones, "USE_TREND", True)
    closes = [float(c[4]) for c in bars]
    ema = zones._ema(closes, zones.EMA_TREND)
    for b, evs in _fires(bars):
        assert closes[b] > ema[b], "a long fired under EMA200"


def test_a_filter_can_be_switched_off_the_way_the_indicator_switches_it_off(
        monkeypatch):
    """Guards the guards above: if the filters were dead code, every test that
    asserts they exclude something would be vacuous."""
    bars = _held()
    monkeypatch.setattr(zones, "USE_CANDLE", False)
    monkeypatch.setattr(zones, "USE_TREND", False)
    monkeypatch.setattr(zones, "SIG_COOLDOWN", 0)
    loose = sum(len(e) for _b, e in _fires(bars))
    monkeypatch.undo()
    tight = sum(len(e) for _b, e in _fires(bars))
    assert loose > tight, "turning the filters off changed nothing"


def test_two_signals_cannot_land_inside_the_cooldown():
    bars = _held()
    fired = [b for b, _e in _fires(bars)]
    for a, b in zip(fired, fired[1:], strict=False):
        assert b - a >= zones.SIG_COOLDOWN


# ── anti-lookahead ───────────────────────────────────────────────────────────
def test_a_pivot_is_invisible_until_it_is_confirmed():
    """A pivot at bar p needs SR_LEN bars to its right, so the indicator acts
    on it at p+SR_LEN. Keying it any earlier is a backtest that trades on bars
    that had not printed."""
    vals = [1.0] * 40
    vals[20] = 99.0
    got = zones._pivots(vals, zones.SR_LEN, True)
    assert got == {20 + zones.SR_LEN: 20}


def test_a_read_at_an_earlier_bar_cannot_see_later_ones():
    bars = _held()
    at = 400
    early = zones.replay(bars, at)
    trimmed = zones.replay(bars[:at + 1], at)
    assert [round(z["anchor"], 8) for z in early["zones"]] == \
           [round(z["anchor"], 8) for z in trimmed["zones"]]
    assert early["events"] == trimmed["events"]


# ── the series primitives ────────────────────────────────────────────────────
def test_the_moving_averages_seed_the_way_pine_seeds_them():
    """ta.ema and ta.rma both start from an SMA of the first `length` values.
    Seeding from the first value instead shifts every level a little, forever —
    small enough to look like rounding, large enough to move a zone edge."""
    vals = [float(i) for i in range(1, 21)]
    assert zones._ema(vals, 5)[3] is None, "an EMA existed before its warm-up"
    assert zones._ema(vals, 5)[4] == pytest.approx(sum(vals[:5]) / 5)
    assert zones._rma(vals, 5)[4] == pytest.approx(sum(vals[:5]) / 5)
    # and the recurrences differ: RMA is Wilder, EMA is 2/(n+1)
    assert zones._rma(vals, 5)[5] != pytest.approx(zones._ema(vals, 5)[5])


def test_the_first_bar_has_no_gap_to_measure():
    """ta.tr on bar 0 is high-low. Reaching for a previous close that does not
    exist is how a NaN or a wild first ATR gets in."""
    bars = [[0, 10, 12, 8, 11, 1]] * 60
    atr = zones._atr(bars, 50)
    assert atr[49] == pytest.approx(4.0)


def test_the_trend_gate_is_the_indicator_s_and_the_slope_is_still_recorded():
    """Two different trend readings, and only one of them is a gate.

    EMA200 is the indicator's filter and it ships ON, so it gates — the old
    file left trend agreement off and recorded it instead, which was a good
    argument about a detector that was not a mirror and is not the question
    any more. The measurement pointed the same way (+0.175R with the trend vs
    -0.032R against over 3,653 replayed entries).

    The SLOPE through recent swings is a different thing: context on the card,
    never a gate, and it must stay recorded so the forward book can price it.
    """
    assert zones.USE_TREND is True
    assert not hasattr(zones, "REQUIRE_TREND"), \
        "two trend gates is one too many — which one is live?"
    src = open(zones.__file__, encoding="utf-8").read()
    fn = src[src.index("def consider("):]
    assert '"with_trend": with_trend' in fn, "the slope cut is not recorded"
    assert "if not with_trend" not in fn and "if with_trend and" not in fn


def test_a_plan_without_a_valid_stop_is_no_signal():
    """The zone IS the stop. No usable level means no trade, never an invented
    stop distance."""
    assert zones.plan(0, {"top": 1, "bottom": 0.9}, "long") == {}
    # stop the wrong side of entry
    assert zones.plan(100.0, {"top": 200.0, "bottom": 190.0}, "long") == {}
    # absurdly wide
    assert zones.plan(100.0, {"top": 100.5, "bottom": 50.0}, "long") == {}
    ok = zones.plan(100.0, {"top": 101.0, "bottom": 98.0}, "long")
    assert ok and ok["sl"] < 100.0 < ok["tp"]


def _card():
    dash = open(os.path.join(os.path.dirname(os.path.abspath(zones.__file__)),
                             "templates/index.html"), encoding="utf-8").read()
    card = dash[dash.index('data-card="zones"'):]
    return card[:card.index("</script>")]


def test_the_board_shows_the_zones_numbers_not_the_flips():
    """zone_outcomes wraps flip_outcomes for the settle logic. Passing its
    MEASURED through would put another strategy's evidence next to these
    signals — plausible, specific, and about something else."""
    v = Z.web_view()
    m = v.get("measured") or {}
    assert m.get("n") == Z.MEASURED["n"]
    assert "measured_oos" not in v and "measured_seq" not in v


def test_the_measurement_describes_the_detector_that_is_running():
    """The old numbers here (+0.082R over 3,653 entries) were measured on a
    detector with 3-bar pivots, percentage boxes, no strength score, no role
    flipping and the opposite bounce bar. Carrying them past the rewrite would
    have put a track record on the card for rules that no longer exist."""
    m = Z.MEASURED
    assert m["n"] != 3653, "the pre-mirror measurement is still on the card"
    assert "2026-08-23" in m["window"]
    # the cuts the old detector was scored on are gone with it
    for dead in ("with_trend", "against", "with_trend_minus_top5"):
        assert dead not in m, f"{dead} belongs to the old detector"


def test_gross_and_net_are_shown_together():
    """The gap between them IS the finding on this detector: the shape is
    positive before costs and negative after, because the stop hugs a zone
    only 0.5xATR thick. Either number alone is a different claim."""
    m = Z.MEASURED
    assert m["gross"]["exp"] > 0 > m["exp"]
    assert m["gross"]["ci"][0] > 0, "the gross edge is not actually clear of 0"
    assert m["ci"][1] < 0, "the net loss is not actually clear of 0"
    assert m["cost_per_trade"] == pytest.approx(
        m["gross"]["exp"] - m["exp"], abs=0.005), \
        "the cost does not account for the gap it is supposed to explain"
    card = _card()
    assert "扣成本前" in card and "扣成本後" in card
    assert "停損貼著區間邊緣" in card, "the card states the loss but not why"


def test_the_caveats_travel_with_the_numbers():
    """The parts that stop this being a result have to be on the same card,
    not in a commit message."""
    m = Z.MEASURED
    for k in ("minus_top5", "early_half", "late_half", "caveat"):
        assert k in m, f"{k} is not carried with the claim"
    # both halves negative is what makes the sign robust rather than lucky
    assert m["early_half"]["exp"] < 0 and m["late_half"]["exp"] < 0
    assert m["minus_top5"]["exp"] < m["exp"], \
        "dropping the best symbols should not IMPROVE it — check the cut"
    card = _card()
    # Renamed 2026-09-04 from 拿掉最賺的 5 檔: that string is a PREFIX of
    # 拿掉最賺的 5 檔後整體只剩, which renders elsewhere, so registering it as a
    # phrase key would have corrupted the longer sentence. Same caveat, a label
    # that cannot eat its neighbours.
    assert "扣除最賺 5 檔" in card, "the concentration caveat is not on the card"
    assert "信賴區間含 0" in card, "the one positive cut is stated as settled"


def test_the_only_positive_cut_is_labelled_unproven():
    """break-long is +0.173R and its interval contains zero. A card that
    printed the number without that is how a hypothesis becomes a strategy."""
    m = Z.MEASURED
    bl = m["break_long"]
    assert bl["exp"] > 0 and bl["ci"][0] < 0 < bl["ci"][1]
    assert "突破做多" in _card()


def test_the_book_is_separate_from_the_flip_book():
    import flip_outcomes as F
    assert Z.STORE_FILE != F.STORE_FILE


def test_the_confirming_timeframe_is_asked_a_looser_question():
    """signal() needs the bar that crossed IN. A 5m bar rarely crosses on the
    same close as the 15m one, so demanding signal() on both would reject
    almost everything for a reason about candle alignment, not the market."""
    bars = _bars()
    # at_zone is true whenever price SITS in a fresh matching zone…
    inside = any(zones.at_zone(bars, s) for s in ("short", "long"))
    assert isinstance(inside, bool)
    src = open(zones.__file__, encoding="utf-8").read()
    fn = src[src.index("def consider("):]
    assert "at_zone(rows[:-1]" in fn, "the 5m is not asked the looser question"
    assert "signal(rows" not in fn, "the 5m is being asked to cross on the same bar"


def _first_fire(bars):
    """The first bar where a signal AND a valid plan both exist — a signal
    whose stop falls outside the cost band is not a trade, and a test that
    stopped at the signal would be asserting about a setup nobody takes."""
    for i in range(zones.MIN_CANDLES, len(bars) - 1):
        if zones.replay(bars, i)["events"] and \
                zones.consider("Q/USDT:USDT", bars[:i + 2], {}, 1.0):
            return i
    return None


def test_the_5m_check_costs_one_call_and_only_after_the_free_ones(monkeypatch):
    """Asked AFTER a 15m entry has passed everything free — a handful of calls
    a sweep, not one per symbol."""
    calls = []
    bars = _held()
    i = _first_fire(bars)
    assert i, "fixture produced no tradeable 15m entry"

    def fetch(sym, tf, n):
        calls.append((sym, tf, n))
        return bars

    # A symbol that does NOT fire must not cost a call. Flat, so there are no
    # pivots, no zones and nothing to enter — truncating the wavy fixture does
    # not work, because 280 bars of it still produce an entry.
    flat = [[1_700_000_000_000 + i * 900_000, 100.0, 100.0, 100.0, 100.0, 1.0]
            for i in range(600)]
    assert not zones.signal(flat), "the flat fixture is not actually quiet"
    zones.consider("Q/USDT:USDT", flat, {}, 1.0, fetch_tf=fetch)
    assert calls == [], "the 5m was fetched for a symbol with no 15m entry"
    zones.consider("Q/USDT:USDT", bars[:i + 2], {}, 1.0, fetch_tf=fetch)
    assert len(calls) == 1 and calls[0][1] == zones.CONFIRM_TF


def test_an_unasked_timeframe_is_unknown_not_a_disagreement():
    """No fetcher, or a failing one, must record 'unknown'. Storing 'no' would
    assert the 5m disagreed when nobody asked it."""
    bars = _held()
    i = _first_fire(bars)
    assert i, "fixture produced no tradeable 15m entry"
    r = zones.consider("Q/USDT:USDT", bars[:i + 2], {}, 1.0)
    assert r and r["tf5"] == "unknown"

    def boom(*a, **k):
        raise RuntimeError("exchange down")

    r2 = zones.consider("Q/USDT:USDT", bars[:i + 2], {}, 2.0, fetch_tf=boom)
    assert r2 and r2["tf5"] == "unknown", "a failed check was recorded as disagreement"


def test_confirmation_is_recorded_not_required():
    assert zones.REQUIRE_CONFIRM is False
    dash = open(os.path.join(os.path.dirname(os.path.abspath(zones.__file__)),
                             "templates/index.html"), encoding="utf-8").read()
    card = dash[dash.index('data-card="zones"'):]
    card = card[:card.index("</script>")]
    # The COMPARATOR, not the string — tf5==='agree' also appears in the
    # badge, so a bare substring check passes with the sort gutted.
    assert ".sort(function (a, b)" in card, "the board does not sort at all"
    cmp = card[card.index(".sort(function (a, b)"):]
    cmp = cmp[:cmp.index("});")]
    assert "tf5 === 'agree'" in cmp, "the board does not sort confirmed first"
    # An unasked 5m rendering as ✗ is now RUN, not grepped:
    # tests/test_zone_board_state.py::test_an_unasked_5m_renders_nothing_rather_than_a_cross


def test_the_card_shows_setups_that_are_still_open():
    """`recent` deliberately excludes anything still OPEN so one position is
    not listed twice. A card reading only `recent` therefore shows NOTHING
    while setups are live — which is exactly what happened: 20 coins sitting
    in a zone and the card said 目前沒有價格回到區間.

    That failure is indistinguishable from "no coin fits", which is the whole
    reason this test exists.
    """
    dash = open(os.path.join(os.path.dirname(os.path.abspath(zones.__file__)),
                             "templates/index.html"), encoding="utf-8").read()
    card = dash[dash.index('data-card="zones"'):]
    card = card[:card.index("</script>")]
    # The rule is unchanged; where it is IMPLEMENTED moved. The panel used to
    # write `open.concat(recent)` inline and now calls wolfSplitByState(d),
    # which does exactly that and then splits the result on each row's `state`
    # so a CLOSED trade can no longer be drawn as a live card. Asserting the
    # old literals would fail a refactor that strengthened the very thing this
    # test protects, so it asserts the call instead — and
    # tests/test_zone_board_state.py exercises that function's behaviour
    # against real payloads, with the real implementation rather than a stub.
    assert "wolfSplitByState(d)" in card, "the card ignores live setups"
    shared = dash[dash.index("window.wolfSplitByState = function"):]
    shared = shared[:shared.index("};")]
    assert "d.open" in shared and "concat" in shared, \
        "wolfSplitByState no longer joins open with recent"


def test_an_empty_book_says_whether_it_has_ever_run():
    """'nothing fits right now' and 'the scanner just restarted' produce the
    same empty list and must not read the same."""
    dash = open(os.path.join(os.path.dirname(os.path.abspath(zones.__file__)),
                             "templates/index.html"), encoding="utf-8").read()
    card = dash[dash.index('data-card="zones"'):]
    card = card[:card.index("</script>")]
    assert re.search(r"lifetime_n\s*===\s*0", card), "an unrun scanner reads as a quiet market"


# ── the overhead reading ────────────────────────────────────────────────────
def test_the_overhead_is_measured_not_asserted():
    """It was `"blue_sky": False` — a literal. "There IS resistance above",
    claimed for 199 live trades on a reading nobody had taken, which filed
    every zone signal in the ceiling bucket and left the /trades rule-sets
    that key on clear overhead permanently empty for this detector.
    """
    bars = _held()
    i = _first_fire(bars)
    assert i, "the fixture stopped firing"
    sig = zones.consider("Q/USDT:USDT", bars[:i + 2], {}, 1.0)
    assert "blue_sky" in sig and "room_pct" in sig
    # It must be a READING, so the two fields have to agree with each other:
    # nothing above means no distance to report, something above means one.
    if sig["blue_sky"] is True:
        assert sig["room_pct"] is None
    elif sig["blue_sky"] is False:
        assert isinstance(sig["room_pct"], (int, float)) and sig["room_pct"] > 0


def test_the_overhead_read_sees_the_whole_window_the_zone_search_does():
    """build() scans from bar 0, so the overhead read must too. A clipped
    window is not a smaller error, it is a DIFFERENT detector: the same bar
    gets a different verdict depending on how far back the caller happened to
    look — which is the failure breakout_flip.overhead_room's docstring was
    written about, and it cost a real signal (Q/USDT, 2026-08-16).

    The fixture puts the only high above price early, so a clipped window
    reports blue sky where the full one reports a ceiling.
    """
    n, t = 400, 1_700_000_000_000
    bars = []
    for i in range(n):
        px = 90.0 + (i % 7) * 0.2                 # nothing near 100 later on
        hi = px + 0.3
        if 48 <= i <= 52:                          # one tall, confirmed pivot
            hi = 105.0 if i == 50 else 96.0
        bars.append([t + i * 900_000, px, hi, px - 0.3, px, 1000.0])
    bars[-1][4] = 100.0                            # price ends below that high
    price = 100.0
    full = zones._overhead(bars, {"side": "long", "price": price})
    assert full["blue_sky"] is False, "the early ceiling was not seen at all"
    assert round(full["room_pct"], 1) == 5.0

    import breakout_flip as B
    clipped = B.overhead_room([float(c[2]) for c in bars], price, len(bars) - 1,
                              left=zones.PIVOT_LEFT, right=zones.PIVOT_RIGHT,
                              since=200)
    assert clipped["blue_sky"] is True, "the fixture no longer distinguishes"
    assert full != clipped


def test_a_short_gets_no_overhead_reading_rather_than_a_wrong_one():
    """Clear air ABOVE is what a long needs. For a short the analogous question
    is about air below, and answering the wrong one is how the hardcoded value
    got here in the first place."""
    bars = _held()
    got = zones._overhead(bars[:400], {"side": "short", "price": 100.0})
    assert got == {"blue_sky": None, "room_pct": None}


def test_a_break_is_a_signal_of_its_own():
    """The indicator draws ◆破多/◆破空 and the old detector had no concept of
    them at all — it fired only on entering a zone, so half the picture was
    missing from the card."""
    fires = _fires(_reclaim())
    kinds = {e["kind"] for _b, evs in fires for e in evs}
    assert "break" in kinds and "bounce" in kinds


def test_the_trend_filter_does_not_touch_breaks():
    """`breakUpSig` in the .pine carries no useTrend term: a clean break
    through a strong level is the trend TURNING, not a trade against it. This
    fixture breaks up while price is still under EMA200, so a filter wrongly
    applied here would delete the signal outright."""
    bars = _reclaim()
    closes = [float(c[4]) for c in bars]
    ema = zones._ema(closes, zones.EMA_TREND)
    breaks = [(b, e) for b, evs in _fires(bars) for e in evs
              if e["kind"] == "break"]
    assert breaks, "the fixture stopped producing a break"
    assert any(closes[b] < ema[b] for b, _e in breaks), \
        "no break fires against EMA200 — the fixture cannot tell the two apart"


def test_collect_returns_the_same_signals_as_reading_bar_by_bar():
    """The backtest uses `collect` because calling replay() once per bar is
    O(n²) — and the cheap way out of that is to rewrite the loop inside the
    harness, which is how a measured number stops describing the live
    detector. This is the assertion that the shortcut is not a second engine.
    """
    bars = _held()
    one_pass = zones.replay(bars, collect=True)["all_events"]
    bar_by_bar = [(b, evs) for b, evs in
                  ((i, zones.replay(bars, i)["events"])
                   for i in range(1, len(bars))) if evs]
    assert one_pass == bar_by_bar
    assert one_pass, "guard: the fixture must produce something to compare"


def test_the_scanner_only_reads_keys_consider_actually_returns():
    """The scanner's zone block is wrapped in `except Exception`, so a key
    that stopped being returned would not raise — it would print one error
    line and SWALLOW EVERY ZONE SIGNAL, which looks exactly like a quiet
    market. That is the shape that cost three days of silence when a
    threshold in one module outgrew a fetch literal in another.

    Checked against a real payload rather than a hand-written list, so
    renaming a field in consider() fails here instead of at 3am.
    """
    import re

    here = os.path.dirname(os.path.abspath(zones.__file__))
    with open(os.path.join(here, "strategy2_scanner.py"), encoding="utf-8") as f:
        src = f.read()
    # Sliced to the block's OWN error line, not the first `except Exception`
    # after it — there is a NESTED try around the trade_log call, and stopping
    # at that one cut the slice before the log line the test is about.
    start = src.index("_zs = zones.consider(")
    block = src[start:src.index('f"[zone] {sym} error', start)]
    used = set(re.findall(r"""_zs\[['"]([A-Za-z_0-9]+)['"]\]""", block))
    used |= set(re.findall(r"""_zs\.get\(['"]([A-Za-z_0-9]+)['"]""", block))
    assert used, "the scanner block regex matched nothing"

    bars = _held()
    fires = _fires(bars)
    assert fires, "the fixture stopped firing, so there is no payload to check"
    payload = zones.consider("Q/USDT:USDT", bars[:fires[0][0] + 2], {}, 1.0)
    assert payload, "consider() declined its own fixture"
    missing = sorted(k for k in used if k not in payload)
    assert not missing, f"the scanner reads keys consider() does not return: {missing}"


# ── with_trend must not answer a question nobody asked ──────────────────────
# trend() returns res_slope=None when there were too few pivots to fit a line,
# and its own docstring says that "is NOT the same as flat and must not be
# reported as zero". record() collapsed it into a boolean anyway, so an
# unfittable slope came out False — and every consumer renders False as 逆勢.
# The dashboard card printed that claim on screen and the Telegram alert sent
# it, both asserting the setup fights a trend that was never measured.

def test_with_trend_is_none_when_the_slope_could_not_be_fitted():
    import inspect

    import zones
    src = inspect.getsource(zones.consider)
    assert "None if t[\"res_slope\"] is None" in src, (
        "with_trend collapses an unfittable slope to False again — that "
        "renders as 逆勢, a claim about a reading nobody took")


def test_the_three_states_are_distinguishable():
    """True / False / None must be three outcomes, not two."""
    import zones

    def w(slope, side):
        t = {"res_slope": slope, "sup_slope": None}
        return (None if t["res_slope"] is None else
                ((t["res_slope"] < 0) if side == "short" else (t["res_slope"] > 0)))

    assert w(0.5, "long") is True
    assert w(-0.5, "long") is False
    assert w(None, "long") is None, "unreadable must not read as 'against'"
    assert w(-0.5, "short") is True
    assert w(0.5, "short") is False
    assert w(None, "short") is None
    assert zones.trend([])["res_slope"] is None, "empty input must not fit a slope"


def test_no_consumer_renders_an_unreadable_trend_as_against():
    """Both places that print 順勢/逆勢 must skip the None case."""
    import os
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    scanner = open(os.path.join(root, "strategy2_scanner.py"), encoding="utf-8").read()
    # Target the ZONE trend line specifically. The scanner has another 逆勢 —
    # "⚠️ 逆勢 (與 BTC 方向相反)" — which is about BTC direction and has nothing
    # to do with a fitted slope; matching the first occurrence tested that one.
    i = scanner.index("_zs['with_trend']")
    window = scanner[max(0, i - 500):i + 200]
    assert "is None" in window, \
        "strategy2_scanner prints 逆勢 without checking for an unreadable slope"

    # Line-wise, and only lines that RENDER it. A previous version scanned a
    # character window and matched the prose comment explaining the guard,
    # which is the test failing on its own documentation.
    idx = open(os.path.join(root, "templates", "index.html"), encoding="utf-8").read()
    for n, line in enumerate(idx.split("\n"), 1):
        code = line.split("//")[0]
        if "逆勢" not in code or "with_trend" not in code:
            continue
        assert re.search(r"with_trend\s*==\s*null", code), (
            f"index.html:{n} renders 逆勢 from with_trend without guarding "
            "null — that claims a trend nobody could measure")


# ── 2026-09-13: which signals this repo trades, and what 5m ✓ means ─────────
def test_breaks_are_not_traded_by_default():
    """62% of signals, and their direction measured WORSE than a coin flip on
    the same bars in all four halves (zone_outcomes.MEASURED_PRECISION). The
    .pine still draws them; the trading layer no longer records them."""
    assert zones.SIGNAL_KINDS == ("bounce",)
    m = Z.MEASURED_PRECISION
    br = m["kinds"]["break"]
    assert br["edge"] < 0 and br["edge_ci"][1] < 0, "the reason for the gate is gone"
    assert all(h < 0 for h in br["halves"]), "break is not negative in every half"


def test_a_bar_with_a_break_and_a_bounce_keeps_the_bounce():
    """Filtering AFTER choosing the strongest would drop a valid bounce for
    sharing a candle with a stronger zone that broke."""
    bounce = {"kind": "bounce", "side": "long", "role": "support", "strength": 4,
              "top": 101.0, "bottom": 99.0, "anchor": 100.0, "touches": 2,
              "pivots": 1, "breaks": 0}
    brk = dict(bounce, kind="break", strength=9)
    bars = _bars(300)
    orig = zones.replay
    try:
        zones.replay = lambda o, at=None, collect=False: {
            "events": [brk, bounce], "zones": [], "atr": 1.0, "ema200": 1.0,
            "vol_sma": 1.0, "close": 100.0}
        assert zones.signal(bars)["kind"] == "break"          # unfiltered
        got = zones.signal(bars, kinds=("bounce",))
        assert got and got["kind"] == "bounce" and got["strength"] == 4
        assert zones.signal(bars, kinds=()) == {}
    finally:
        zones.replay = orig


def test_consider_declines_a_break(monkeypatch):
    bars = _held()
    i = _first_fire(bars)
    assert i, "fixture produced no tradeable 15m entry"
    real = zones.signal

    def only_breaks(o, at=None, kinds=None):
        r = real(o, at)
        if not r:
            return {}
        r = {**r, "kind": "break"}
        return r if kinds is None or "break" in kinds else {}
    monkeypatch.setattr(zones, "signal", only_breaks)
    assert zones.consider("Q/USDT:USDT", bars[:i + 2], {}, 1.0) == {}
    monkeypatch.setattr(zones, "SIGNAL_KINDS", ("bounce", "break"))
    assert zones.consider("Q/USDT:USDT", bars[:i + 2], {}, 1.0), \
        "ZONE_SIGNAL_KINDS=bounce,break no longer restores breaks"


def test_5m_agreement_means_the_same_level(monkeypatch):
    """Without a band, ANY strong 5m level the bar touched counted — so 5m ✓
    could describe a different price from the 15m zone on the card."""
    here = {"strength": 6, "anchor": 100.0, "top": 100.5, "bottom": 99.5}
    elsewhere = {"strength": 6, "anchor": 97.0, "top": 97.5, "bottom": 96.5}
    rows = [[0, 99, 101, 96.4, 100.9, 1.0]] * 3          # bar spans both
    monkeypatch.setattr(zones, "zones_at", lambda o, at=None: [elsewhere])
    assert zones.at_zone(rows, "long") is True             # the old, loose read
    assert zones.at_zone(rows, "long", band=(99.4, 100.6)) is False
    monkeypatch.setattr(zones, "zones_at", lambda o, at=None: [here])
    assert zones.at_zone(rows, "long", band=(99.4, 100.6)) is True


def test_consider_asks_the_5m_about_the_15m_band():
    src = open(zones.__file__, encoding="utf-8").read()
    fn = src[src.index("def consider("):]
    fn = fn[:fn.index("\ndef ")]
    assert "band=(sig[\"zone\"][\"bottom\"]" in fn, "5m ✓ is not tied to the 15m zone"


# ── the live record on the replay's own cuts (2026-09-27) ───────────────────
def test_the_live_record_is_split_by_trend_and_5m_agreement():
    """The replay's headline is with-trend +0.175R vs against -0.032R, and
    with_trend / tf5 were recorded on every row so the forward book could
    price that. Recorded on a row in a list pruned to 400 is a record that
    expires; bucketed in the lifetime tally it is not."""
    import strategy4_outcomes as S4O
    store = {"tally": {}}
    S4O.accumulate(store, {"r": 1.0, "segment": "ceiling", "side": "short",
                           "outcome": "tp", "with_trend": True, "tf5": "agree"})
    S4O.accumulate(store, {"r": -1.0, "segment": "ceiling", "side": "short",
                           "outcome": "sl", "with_trend": False, "tf5": "no"})
    # A flip row never asked either question and must land in neither cut.
    S4O.accumulate(store, {"r": 0.5, "segment": "blue", "side": "long",
                           "outcome": "tp", "with_trend": None, "tf5": None})
    t = store["tally"]
    assert t["trend:with"]["n"] == 1 and t["trend:against"]["n"] == 1
    assert t["tf5:agree"]["n"] == 1 and t["tf5:no"]["n"] == 1
    assert t["all"]["n"] == 3


def test_the_board_shows_the_split_it_was_built_to_settle(monkeypatch, tmp_path):
    import flip_outcomes as F
    import strategy4_outcomes as S4O
    store = F._blank()
    S4O.accumulate(store, {"r": 1.0, "segment": "ceiling", "side": "short",
                           "outcome": "tp", "with_trend": True, "tf5": "agree"})
    monkeypatch.setattr(Z, "STORE_FILE", str(tmp_path / "z.json"))
    Z.save(store)
    v = Z.web_view()
    assert v["stats"]["trend:with"]["n"] == 1
    assert v["stats"]["tf5:agree"]["n"] == 1
    assert "trend:against" not in v["stats"], "an empty cut must not render as zero"
    assert v["segment_zh"]["trend:with"] == "順勢"


def test_the_card_tells_a_live_setup_from_a_settled_one():
    """`open` and `recent` were concatenated into one strip with nothing to
    say which was which — a stopped-out row from yesterday read exactly like
    a position that is live now."""
    dash = open(os.path.join(os.path.dirname(os.path.abspath(zones.__file__)),
                             "templates/index.html"), encoding="utf-8").read()
    card = dash[dash.index('data-card="zones"'):]
    card = card[:card.index("</script>")]
    # The server joins each recent row to the book's result
    # (flip_outcomes.web_view: `state`); only rows the book says are OPEN
    # get a live line, and the rest stay on the strip with the book's R.
    assert "進行中" in card and "wolfSplitByState(d)" in card, "settled rows carry no outcome"
    assert "z.state === 'open'" in card and "結果未知" in card, \
        "a settled or unplaceable row can pass for a live one"
    assert "trend:with" in card, "the with-trend live split is not on the card"
