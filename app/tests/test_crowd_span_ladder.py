"""🐋 Crowd radar — can it see a build that took a day?

Reported 2026-09-07: "my OI is supposed to also catch some big short, like
APRUSDT". APRUSDT fell 21% in 24 hours while its open interest rose 9.4%, and
the board never showed it as a short build.

The radar was not blind to shorts as a category — it had fired on that very
coin 23 hours earlier, on the first 12% leg. It was blind to DURATION. Every
window it looked through was two hours long, and no two-hour slice of a
day-long build is large enough to rank. Then the one row it did produce was
pushed off a 60-row board by long builds, which outnumber short ones 5.4 to 1
even after the fix.

So there are two failures here and they need separate guards: a detector that
cannot see slow builds, and a board that cannot keep the rare ones visible.
"""
import math

import crowd_radar as C


def flat(n, v=1000.0):
    return [v] * n


def slow_build(bars=400, per_bar=0.09, dump=-0.06):
    """The APRUSDT shape: open interest creeping up all day while price falls.

    Per-bar OI growth is deliberately small — 0.09% over 15 minutes is 0.72%
    over two hours, far under the 5% floor — so NOTHING here can be caught by a
    two-hour window. Only the wide end of the ladder can see it.
    """
    noise = [1000 * (1 + 0.0004 * (i % 5 - 2)) for i in range(bars)]
    oi = list(noise)
    px = flat(bars)
    v, p = oi[-1], px[-1]
    for _ in range(96):                      # 96 bars = 24h
        v *= (1 + per_bar / 100.0)
        p *= (1 + dump / 100.0)
        oi.append(v)
        px.append(p)
    return oi, px


# ── the detector ────────────────────────────────────────────────────────────
def test_a_build_too_slow_for_two_hours_is_still_caught():
    """The whole report, as one test."""
    oi, px = slow_build()
    two_hour = C.assess(oi, px, span=8)
    assert not two_hour["massive"], \
        "fixture is wrong: this must be invisible to a 2h window"
    assert abs(two_hour["oi_pct"]) < C.MIN_OI_PCT

    a = C.assess_multi(oi, px)
    assert a["massive"], "a day-long build must be caught by SOME window"
    assert a["state"] == C.SHORTS_OPENING, "OI up while price falls is a short build"
    assert a["span_h"] > 2, "it cannot have been the two-hour window that saw it"


def test_the_window_that_fired_is_the_narrowest_one_that_could():
    """A 2h spike also shows up inside the 24h reading that contains it.

    Reporting the widest window that cleared would relabel every spike as a
    day-long build — the same number, a different event.
    """
    oi = [1000 * (1 + 0.0008 * (i % 7 - 3)) for i in range(400)]
    oi += [oi[-1] * 1.09, oi[-1] * 1.09 * 1.09]     # all of it in two bars
    px = flat(len(oi))
    px[-1] = px[-9] * 1.04
    a = C.assess_multi(oi, px)
    assert a["massive"]
    assert a["span_h"] == 2, "a spike reported as a day-long build is a lie"


def test_the_row_carries_the_window_it_fired_on_not_a_constant():
    """span_h used to be `SPAN_BARS * 15 / 60` written into every row, so every
    alert said "(2h)" whatever had actually cleared."""
    oi, px = slow_build()
    a = C.assess_multi(oi, px)
    assert a["span_h"] == a["span_bars"] * 15 / 60
    assert a["span_h"] != C.SPAN_BARS * 15 / 60, \
        "the row is reporting the module's default window, not the one that fired"


def test_the_alert_names_the_window_it_measured():
    oi, px = slow_build()
    a = C.assess_multi(oi, px)
    row = {**a, "symbol": "SLOWUSDT", "turnover": 5e6, "tier": "小型",
           "notional": 1e6, "ts": 0}
    msg = C.build_alert(row)
    assert f"({a['span_h']:g}h)" in msg
    assert "2 小時變化比" not in msg, \
        "the footer must not claim a 2h ranking for a 24h reading"


def test_the_alert_says_whether_a_slow_build_is_still_arriving():
    """A day-long build whose last two hours are also over the floor is still
    being added to. One whose short windows are quiet has stopped.

    Only the SHORTER windows can answer that. A 24h reading contains the 2h
    spike inside it, so listing the longer ones would be arithmetic dressed up
    as confirmation.
    """
    oi, px = slow_build()                     # creeps in, never spikes
    a = C.assess_multi(oi, px)
    row = {**a, "symbol": "SLOWUSDT", "turnover": 5e6, "tier": "小型",
           "notional": 1e6, "ts": 0}
    assert a["span_h"] > 2
    assert "短線已停" in C.build_alert(row), \
        "a build with no fast leg must not be described as accelerating"

    # ...and one whose short leg is ALSO over the floor reads the other way.
    #
    # Built deliberately, because the two conditions fight each other: the 2h
    # window must clear the 5% floor without clearing its own p98, so the coin
    # needs history where a 6% two-hour move is ordinary. A sine wobble supplies
    # that; the ramp on top of it is what the 24h window sees.
    oi2 = [1000.0 * (1 + 0.03 * math.sin(i / 2.1)) for i in range(500)]
    px2 = [10.0] * 500
    for k in range(97):
        oi2.append(1000.0 * (1 + 0.03 * math.sin((500 + k) / 2.1))
                   * (1 + 0.0014) ** (k + 1))
        px2.append(px2[-1] * 0.9988)
    a2 = C.assess_multi(oi2, px2)
    assert a2["span_h"] == 24 and not C.assess(oi2, px2, span=8)["massive"], \
        "fixture: the day must fire and the two hours must not"
    assert a2["spans"]["2h"]["oi"] >= C.MIN_OI_PCT, \
        "fixture: the short leg must still be over the floor"
    row2 = {**a2, "symbol": "SLOWUSDT", "turnover": 5e6, "tier": "小型",
            "notional": 1e6, "ts": 0}
    assert "仍在加速" in C.build_alert(row2)


def test_a_two_hour_spike_is_not_told_it_is_confirmed_by_longer_windows():
    """The narrowest window firing means every longer one contains it. Saying
    so would read as agreement between independent measurements."""
    oi = [1000 * (1 + 0.0008 * (i % 7 - 3)) for i in range(400)]
    oi += [oi[-1] * 1.09, oi[-1] * 1.09 * 1.09]
    px = flat(len(oi))
    px[-1] = px[-9] * 1.04
    a = C.assess_multi(oi, px)
    assert a["span_h"] == 2
    msg = C.build_alert({**a, "symbol": "SPIKEUSDT", "turnover": 5e6,
                         "tier": "小型", "notional": 1e6, "ts": 0})
    assert "進行中" not in msg and "仍在加速" not in msg


def test_each_window_has_its_own_reference_distribution():
    """A 5% move over 2h and a 5% move over 24h are ranked against moves of
    their OWN duration. Sharing one distribution would rank a day's drift as
    extreme against two-hour noise."""
    oi = [1000 * (1 + 0.02 * (i % 11 - 5)) for i in range(400)]
    px = flat(400)
    per_window = {}
    for label, span in C.SPAN_LABELS:
        per_window[label] = C.assess(oi, px, span=span)["samples"]
    assert len(set(per_window.values())) > 1, \
        "every window drew the same sample count — they share a distribution"


# ── history depth ───────────────────────────────────────────────────────────
def test_the_history_is_deep_enough_for_the_widest_window():
    """A 24h window over 5 days of bars has ~5 independent samples behind its
    percentile, which is not a distribution."""
    widest = max(C.SPAN_LADDER)
    assert C.HIST >= widest * 8, (
        f"{C.HIST} bars leaves {C.HIST // widest} non-overlapping samples for "
        f"the {widest * 15 / 60:g}h window")


# ── cooldowns are per window ────────────────────────────────────────────────
def test_a_spike_and_a_day_long_build_do_not_suppress_each_other():
    """Their percentages are not the same quantity. Sharing a cooldown let the
    wider window's naturally larger number raise the bar for the narrower one."""
    store = C._blank()
    now = 1_000_000.0
    assert C.should_alert(store, "XUSDT", C.SHORTS_OPENING, 12.0, now, span_bars=96)
    store["last"][C.cool_key("XUSDT", C.SHORTS_OPENING, 96)] = {
        "ts": now, "oi_pct": 12.0}
    assert C.should_alert(store, "XUSDT", C.SHORTS_OPENING, 6.0, now + 1,
                          span_bars=8), \
        "a fresh 2h spike was silenced by a 24h build's bigger number"
    assert not C.should_alert(store, "XUSDT", C.SHORTS_OPENING, 12.0, now + 1,
                              span_bars=96), "same window, still in cooldown"


def test_a_cooldown_written_before_the_ladder_is_still_honoured():
    """The first sweep after the upgrade must not re-alert every pile-up it had
    already reported under the old two-part key."""
    store = C._blank()
    now = 1_000_000.0
    store["last"]["XUSDT:longs_opening"] = {"ts": now, "oi_pct": 20.0}
    assert not C.should_alert(store, "XUSDT", C.LONGS_OPENING, 20.0, now + 1,
                              span_bars=8)


# ── the board keeps the rare side visible ───────────────────────────────────
def rows(*states):
    return [{"symbol": f"S{i}USDT", "state": s} for i, s in enumerate(states)]


def test_short_builds_are_not_scrolled_off_by_long_ones():
    """The failure that hid APRUSDT: it fired, and then twenty long builds
    arrived on top of it."""
    board = rows(*([C.LONGS_OPENING] * 30 + [C.SHORTS_OPENING] * 2))
    kept = C.balanced(board, limit=12)
    assert len(kept) == 12
    assert sum(1 for r in kept if r["state"] in C.BEARISH) == 2, \
        "both short builds must survive the cut"


def test_a_held_slot_is_never_filled_with_something_weaker():
    """Holding a third of the board for the short side must not invent one."""
    board = rows(*([C.LONGS_OPENING] * 30))
    kept = C.balanced(board, limit=12)
    assert len(kept) == 12, "an empty short side must not shrink the board"
    assert all(r["state"] == C.LONGS_OPENING for r in kept)


def test_the_board_stays_in_recency_order():
    board = rows(*([C.LONGS_OPENING] * 20 + [C.SHORTS_OPENING] * 5))
    kept = C.balanced(board, limit=10)
    idx = [board.index(r) for r in kept]
    assert idx == sorted(idx), "reordering by side would break newest-first"


def test_the_view_reports_the_TRUE_split_not_the_displayed_one():
    """A balanced-looking strip would imply the market is balanced. It is not:
    long builds outnumber short ones 5.4 to 1. So the real counts travel with
    the view and the panel prints them."""
    store = C._blank()
    store["recent"] = [
        {"symbol": f"S{i}USDT", "state": C.LONGS_OPENING, "ts": 100 + i}
        for i in range(30)]
    store["recent"] += [
        {"symbol": f"B{i}USDT", "state": C.SHORTS_OPENING, "ts": 1 + i}
        for i in range(2)]
    v = C.web_view(store=store, limit=12, now=200)     # the fixture's own clock
    assert v["bull_n"] == 30 and v["bear_n"] == 2
    shown_bear = sum(1 for r in v["recent"] if r["state"] in C.BEARISH)
    assert shown_bear == 2
    assert shown_bear / len(v["recent"]) > v["bear_n"] / (v["bull_n"] + v["bear_n"]), \
        "fixture is pointless unless the display over-weights the short side"


# ── one Telegram slot is held for the short side ────────────────────────────
def loud(*states, pct=99.5):
    return [{"symbol": f"S{i}USDT", "state": s, "pctile": pct - i * 0.01,
             "notional": 1e6} for i, s in enumerate(states)]


def test_a_qualifying_short_build_takes_the_last_slot():
    picks = C._pick_alerts(
        loud(C.LONGS_OPENING, C.LONGS_OPENING, C.LONGS_OPENING,
             C.LONGS_OPENING, C.SHORTS_OPENING), cap=3)
    assert len(picks) == 3
    assert any(p["state"] in C.BEARISH for p in picks), \
        "five long builds outranked the only short one and it was never sent"
    assert [p["state"] for p in picks[:2]] == [C.LONGS_OPENING] * 2, \
        "only the LAST slot is held; rank still decides the rest"


def test_nothing_is_promoted_that_did_not_qualify():
    """`loud` has already been filtered to p99. The held slot picks from that
    list or stays with the ranked pick — it never reaches below the bar."""
    only_bull = loud(*([C.LONGS_OPENING] * 5))
    assert C._pick_alerts(only_bull, cap=3) == only_bull[:3]


def test_the_top_of_the_list_is_left_alone_when_it_already_has_a_short():
    picks = C._pick_alerts(
        loud(C.LONGS_OPENING, C.SHORTS_OPENING, C.LONGS_OPENING,
             C.SHORTS_OPENING), cap=3)
    assert len(picks) == 3
    assert [p["symbol"] for p in picks] == ["S0USDT", "S1USDT", "S2USDT"], \
        "the reservation fired when it was not needed and displaced a hit"


def test_longs_being_flushed_counts_as_the_bearish_side():
    """A dump arrives as shorts opening OR longs being carried out, and which
    one it looks like is a function of how much leverage was already there."""
    assert C.LONGS_CLOSING in C.BEARISH and C.SHORTS_OPENING in C.BEARISH
    assert C.LONGS_OPENING not in C.BEARISH and C.SHORTS_CLOSING not in C.BEARISH
