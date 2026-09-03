"""Signal cadence must be the signal's own, not whatever loop it was parked in.

🐋 OI 異常 ran at the end of each 15m sweep. That made its cadence the SWEEP's
cadence: measured from the logs, ticks landed 317s to 709s apart with a mean
near 500s, against a configured CROWD_RUN_EVERY_SEC of 240. A pile-up could sit
undetected for twelve minutes, and the variance came from however long the
300-symbol scan happened to take that round — nothing to do with open interest.

The radar runs on its own timer now. This file pins the three properties that
make "as soon as possible" true, so none of them can quietly regress:

  · the tick is NOT called from inside the sweep body;
  · a dedicated thread starts it;
  · the binned 15m history is not the floor — near-gate symbols are upgraded
    with a LIVE openInterest read, which is what lets a build that starts at
    :01 be reported before :15.
"""
import inspect
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import crowd_radar as CR  # noqa: E402
import live_feed as LF  # noqa: E402
import strategy2_scanner as S2  # noqa: E402


def test_the_radar_is_not_gated_by_the_sweep():
    src = inspect.getsource(S2.main)
    assert "crowd_radar.tick()" not in src, (
        "the OI tick is back inside the sweep — its cadence becomes the "
        "sweep's cadence, which measured 317-709s against a configured 240s")


def test_a_dedicated_thread_runs_it():
    src = inspect.getsource(S2.main)
    assert "_crowd_loop" in src and "daemon=True" in src, \
        "nothing starts the radar on its own clock"
    assert callable(S2._crowd_loop)


def test_the_loop_wakes_faster_than_the_cadence_it_enforces():
    """tick() self-paces, so the loop only has to wake often enough not to
    ADD latency on top. A sleep longer than RUN_EVERY_SEC would silently make
    the real cadence the sleep."""
    src = inspect.getsource(S2._crowd_loop)
    import re
    m = re.search(r"time\.sleep\((\d+)\)", src)
    assert m, "the radar loop has no sleep — it would spin"
    assert int(m.group(1)) < CR.RUN_EVERY_SEC, (
        f"the loop sleeps {m.group(1)}s, which is not shorter than the "
        f"{CR.RUN_EVERY_SEC}s cadence it is supposed to let tick() enforce")


def test_the_binned_history_is_not_the_latency_floor():
    """openInterestHist is 15m-binned, so a build starting at :01 is invisible
    until :15 unless a live reading is taken. That upgrade must stay wired."""
    assert callable(CR.live_oi)
    src = inspect.getsource(CR.scan)
    assert "live_oi(" in src, (
        "the scan no longer takes a live OI reading — detection is capped at "
        "the 15m bin again")
    assert "_worth_a_live_call" in src, \
        "the live call is ungated; at ~300 symbols that is half the budget"


def test_the_dashboard_is_pushed_not_polled_for_oi():
    """The card must update when the state file is written, not on its slow
    fallback poll — otherwise the decoupling above buys nothing at the glass."""
    watched = LF.FEEDS
    assert any("crowd_radar_state" in str(v) for v in watched.values()), \
        "no live feed watches crowd_radar_state.json, so the OI card only " \
        "refreshes on its fallback poll"


# ── the sweep reads a candle that just closed, not one that closed 5m ago ────

def _at(hhmmss):
    import datetime
    h, m, s = map(int, hhmmss.split(":"))
    return datetime.datetime(2026, 9, 3, h, m, s,
                             tzinfo=datetime.timezone.utc).timestamp()


def test_every_15m_close_is_picked_up_on_the_next_slot():
    """15m candles close on the quarter hour. INTERVAL_SEC must divide 900 or
    the sweep drifts across closes and the age of a signal depends on how long
    unrelated work took that round."""
    assert 900 % S2.INTERVAL_SEC == 0, (
        f"INTERVAL_SEC={S2.INTERVAL_SEC} does not divide the 15m candle, so "
        "sweeps drift relative to the closes they are reading")


def test_a_sweep_lands_just_after_the_close_not_wherever_it_finished():
    for finish in ("00:03:10", "00:04:59", "00:14:00"):
        wait = S2._sleep_until_next_slot(_at(finish))
        start = (_at(finish) + wait) % S2.INTERVAL_SEC
        assert abs(start - S2.SETTLE_SEC) < 1.0, \
            f"a sweep finishing at {finish} starts off-slot"


def test_the_settle_offset_is_not_zero():
    """Asking at :00.000 can return the previous bar or a partial one, which
    reads the market one candle late — the opposite of the intent."""
    assert S2.SETTLE_SEC > 0


def test_an_overrunning_sweep_restarts_promptly_and_cannot_spin():
    late = S2._sleep_until_next_slot(_at("00:05:19"))
    assert late == 15.0, "an overrun should not idle to the following slot"
    assert S2._sleep_until_next_slot(_at("00:05:20")) >= 15.0, \
        "the floor is gone — the loop can spin"
