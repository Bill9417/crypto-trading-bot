"""The OI card has to say whether you are early — so the store has to remember.

The radar's own complaint from the owner: "OI suddenly and price already fly
so high". The card could not answer it, because dedupe_recent() kept the
NEWEST alert per symbol and discarded the rest — and the rest is the part that
says when the run started and what it cost then.

episodes() keeps the same one-row-per-symbol shape and carries three more
fields off the discarded history: first_ts, first_px, hits.

The two things that make it honest rather than merely present:

  · a GAP ends an episode. Alerts re-fire every couple of hours while a coin
    keeps building, so without a break rule "first alert" walks back to the
    first time the coin ever appeared and the card ages into days — telling
    you a move started yesterday when it started twenty minutes ago.

  · a missing px stays missing. Rows written before detection prices existed
    have no anchor, and back-filling one from the current price would print
    "+0.00% since alert" — an assertion that it has not moved, on exactly the
    rows that cannot know. That is the fabricated-zero shape this repo has
    already shipped four times.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import crowd_radar as CR  # noqa: E402

HOUR = 3600.0


def _row(sym, ts, px=None, state="longs_opening", **kw):
    r = {"symbol": sym, "ts": ts, "state": state, "oi_pct": 20.0,
         "px_pct": 3.0, "pctile": 99.0, "notional": 1e6}
    if px is not None:
        r["px"] = px
    r.update(kw)
    return r


def test_one_row_per_symbol_newest_first():
    rows = [_row("AAA", 300), _row("AAA", 100), _row("BBB", 200)]
    out = CR.episodes(rows)
    assert [r["symbol"] for r in out] == ["AAA", "BBB"]
    assert out[0]["ts"] == 300


def test_hits_counts_the_run():
    rows = [_row("AAA", 5 * HOUR), _row("AAA", 3 * HOUR), _row("AAA", 1 * HOUR)]
    out = CR.episodes(rows, gap=6 * HOUR)
    assert out[0]["hits"] == 3


def test_first_ts_and_px_come_from_the_oldest_alert_in_the_run():
    rows = [_row("AAA", 5 * HOUR, px=2.0), _row("AAA", 1 * HOUR, px=1.0)]
    out = CR.episodes(rows, gap=6 * HOUR)
    assert out[0]["first_ts"] == 1 * HOUR
    assert out[0]["first_px"] == 1.0
    assert out[0]["px"] == 2.0, "the newest row's own fields must survive"


def test_a_long_quiet_gap_starts_a_new_episode():
    """The regression this rule exists for: an alert today must not report a
    first-alert time from a run that ended a week ago."""
    rows = [_row("AAA", 100 * HOUR, px=9.0),      # today
            _row("AAA", 20 * HOUR, px=1.0),       # a week back
            _row("AAA", 19 * HOUR, px=1.1)]
    out = CR.episodes(rows, gap=6 * HOUR)
    assert out[0]["hits"] == 1
    assert out[0]["first_ts"] == 100 * HOUR
    assert out[0]["first_px"] == 9.0


def test_alerts_inside_the_gap_stay_one_episode():
    rows = [_row("AAA", 10 * HOUR, px=3.0),
            _row("AAA", 6 * HOUR, px=2.0),
            _row("AAA", 2 * HOUR, px=1.0)]
    out = CR.episodes(rows, gap=6 * HOUR)
    assert out[0]["hits"] == 3 and out[0]["first_px"] == 1.0


def test_a_missing_price_is_not_back_filled():
    """A row with no px must report None, never the newest price — that would
    assert a 0% move on a row that cannot know."""
    rows = [_row("AAA", 3 * HOUR, px=5.0), _row("AAA", 1 * HOUR)]
    out = CR.episodes(rows, gap=6 * HOUR)
    assert out[0]["first_px"] is None


def test_symbols_do_not_leak_into_each_other():
    rows = [_row("AAA", 3 * HOUR, px=1.0), _row("BBB", 2 * HOUR, px=9.0)]
    out = CR.episodes(rows, gap=6 * HOUR)
    got = {r["symbol"]: r["first_px"] for r in out}
    assert got == {"AAA": 1.0, "BBB": 9.0}


def test_empty_and_malformed_rows_do_not_raise():
    assert CR.episodes([]) == []
    assert CR.episodes(None) == []
    assert CR.episodes([{"ts": 1}]) == [], "a row with no symbol is dropped"


def test_assess_records_the_detection_price():
    """Without this the card has no anchor and can never say how much of the
    move already happened."""
    oi = [100.0] * 30 + [140.0]
    px = [10.0] * 30 + [12.0]
    out = CR.assess(oi, px, span=8, min_oi_pct=1.0, pctile_gate=50.0)
    assert out.get("px") == pytest.approx(12.0)


def test_web_view_rows_carry_the_episode_fields():
    store = {"recent": [_row("AAA", 3 * HOUR, px=2.0), _row("AAA", 1 * HOUR, px=1.0)],
             "ran_ts": 3 * HOUR}
    row = CR.web_view(store)["recent"][0]
    for k in ("hits", "first_ts", "first_px"):
        assert k in row, f"web_view dropped {k}"
