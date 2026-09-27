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

  · the anchor is the earliest RECORDED price in the run, and it carries its
    own timestamp. Reading it off the oldest ALERT returned None for any run
    that began before detection prices existed, even when a real price sat one
    row newer — live, that blanked 警報後 on most of the board with the data to
    fill it already in the store. Using a price that was actually taken at a
    moment that actually happened is not back-filling; stamping `now`, or the
    newest price, as the start would be, and that is the fabricated-zero shape
    this repo has already shipped four times. When NO row in the run has a
    price, it still reports nothing.

Also covered: the multi-span read (15m/30m/1h/2h off one series), because a
single 2h number says a pile-up happened and cannot say whether it is still
building or already unwinding — opposite trades.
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


def test_the_anchor_is_the_earliest_RECORDED_price_in_the_run():
    """Not necessarily the price of the earliest alert.

    Detection prices only started being written on 2026-09-02, so a run that
    began before that has alerts with no px at its old end. Reading the anchor
    off the oldest row returned None for the whole episode while a perfectly
    good price sat one row newer — live, that blanked 警報後 on most of the
    board with the data to fill it already in the store.

    This is NOT the back-filling this file guards against. The anchor is a
    price that was actually recorded at a moment that actually happened; what
    would be fabrication is stamping `now`, or the newest price, as the start.
    """
    rows = [_row("AAA", 3 * HOUR, px=5.0), _row("AAA", 1 * HOUR)]   # oldest has none
    out = CR.episodes(rows, gap=6 * HOUR)
    assert out[0]["first_px"] == 5.0
    assert out[0]["first_ts"] == 1 * HOUR, "the run still starts when it started"
    assert out[0]["first_px_ts"] == 3 * HOUR, \
        "the anchor's own timestamp must travel with it — a price and the time "\
        "it was taken describe one moment and must not be reported as two"


def test_the_anchor_is_never_invented_when_no_row_has_a_price():
    """The genuine missing case still reports nothing."""
    rows = [_row("AAA", 3 * HOUR), _row("AAA", 1 * HOUR)]
    out = CR.episodes(rows, gap=6 * HOUR)
    assert out[0]["first_px"] is None and out[0]["first_px_ts"] is None


def test_the_anchor_is_never_taken_from_a_newer_row_than_needed():
    """Earliest recorded, not most recent — otherwise every card would read
    close to +0.00% since alert."""
    rows = [_row("AAA", 1 * HOUR, px=1.0), _row("AAA", 2 * HOUR, px=2.0),
            _row("AAA", 3 * HOUR, px=3.0)]
    out = CR.episodes(rows, gap=6 * HOUR)
    assert out[0]["first_px"] == 1.0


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
    # `now` at the fixture's own clock: the view hides pile-ups older than
    # SHOW_MAX_AGE_H, and these rows are stamped in the first hours of 1970.
    row = CR.web_view(store, now=3 * HOUR)["recent"][0]
    for k in ("hits", "first_ts", "first_px"):
        assert k in row, f"web_view dropped {k}"


# ── multi-span read ─────────────────────────────────────────────────────────

def test_spans_are_computed_off_the_series_already_in_hand():
    """Every ladder window, no extra request: oi_history() returns the whole
    series for one call, so this is arithmetic rather than bandwidth."""
    oi = [100.0 + i for i in range(200)]
    px = [10.0 + i * 0.1 for i in range(200)]
    sp = CR.assess(oi, px, span=8, min_oi_pct=1.0, pctile_gate=50.0)["spans"]
    assert set(sp) == {lbl for lbl, _ in CR.SPAN_LABELS}
    # a rising series must read positive and GROW with the window
    reads = [sp[lbl]["oi"] for lbl, _ in CR.SPAN_LABELS]
    assert 0 < reads[0]
    assert reads == sorted(reads), "a longer window must contain a bigger move"


def test_a_window_longer_than_the_data_is_omitted_not_zeroed():
    """A fresh listing genuinely has no 24h read. Printing 0.0% would assert
    its open interest had not moved."""
    oi = [100.0 + i for i in range(30)]        # 30 bars = 7.5h
    px = [10.0 + i * 0.1 for i in range(30)]
    sp = CR.assess(oi, px, span=8, min_oi_pct=0.5, pctile_gate=50.0)["spans"]
    assert "2h" in sp and "6h" in sp
    assert "12h" not in sp and "24h" not in sp, \
        "a window with no data must be absent, not zero"


def test_a_zero_baseline_is_skipped_rather_than_divided_by():
    oi = [0.0, 0.0, 5.0, 9.0, 14.0]
    px = [0.0, 1.0, 1.1, 1.2, 1.3]
    sp = CR.assess(oi, px, span=2, min_oi_pct=0.5, pctile_gate=50.0)["spans"]
    for v in sp.values():
        assert v["oi"] == v["oi"] and v["px"] == v["px"]   # no NaN
