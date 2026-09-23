"""The market benchmark on 每日觀察 — and why the number needed one.

A row reading -0.55% is not a bad call if BTC fell 1.41% over the same window.
A row reading -7.39% while BTC did not move is exactly as bad as it looks. The
card printed the first number and never the second, so a red board on a falling
day and a red board on a flat day were indistinguishable while meaning opposite
things about the engines.

Measured on this project's own follow-through ledger, +24h horizon:

    as printed        mean +2.74%   median +1.80%   win 60.3%
    with BTC removed  mean +1.27%   median -0.03%   win 49.9%

so roughly three quarters of what the card reported was the market.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import btc_context as B  # noqa: E402


def test_the_anchor_price_is_the_hour_open_not_the_close():
    """An anchor at 12:33 sits inside the 12:00 candle, and that candle's OPEN
    is the nearest price certainly BEFORE it. Using the close would measure BTC
    from 13:00 while measuring the coin from 12:33 — two different windows
    subtracted from each other, which is worse than no benchmark."""
    store = {"hours": {"3600": 1.0}, "closes": {"3600": 100.0}}
    assert B.price_at(3600, store) == 100.0
    assert B.price_at(3600 + 1980, store) == 100.0     # 33 minutes in
    assert B.price_at(7200, store) is None             # a different hour


def test_a_missing_hour_is_none_and_never_a_nearby_one():
    """Snapping to the nearest hour we happen to hold would silently change the
    window being measured, and the caller could not tell.

    price_at stays strict. move_since may fall back to compounding `hours`
    (see below) — but only over hours it actually has, so an anchor after the
    end of BOTH series still answers None rather than guessing.
    """
    store = {"hours": {"3600": 1.0}, "closes": {"3600": 100.0}}
    assert B.price_at(99999999, store) is None
    assert B.move_since(99999999 * 3600, 120.0, store) is None, \
        "an anchor past the end of the series was answered anyway"
    assert B.move_since(None, 120.0, store) is None, "no anchor, no answer"
    # A MISSING LIVE PRICE IS NOT A MISSING ANSWER any more: the exact path
    # needs one, the fallback does not, so the benchmark survives a quote feed
    # hiccup by getting slightly coarser instead of disappearing.
    assert B.move_since(3600, None, store) is not None


def test_move_since_is_a_plain_percentage():
    store = {"hours": {"3600": 1.0}, "closes": {"3600": 100.0}}
    assert round(B.move_since(3600, 110.0, store), 6) == 10.0
    assert round(B.move_since(3600, 90.0, store), 6) == -10.0


def test_the_price_map_cannot_outgrow_the_change_map():
    """Two unbounded maps in one state file is how the largest file on disk
    gets created by accident."""
    closes = {"3600": 1.0, "7200": 2.0, "10800": 3.0}
    hours = {"7200": 0.1, "10800": 0.2}
    assert set(B._trim(closes, hours)) == {"7200", "10800"}


def test_the_watch_rows_carry_the_benchmark_and_never_a_fabricated_zero():
    """A row the benchmark cannot cover reports None, not 0.00%. "BTC did not
    move" is a claim about the market, and it must not be made by absence."""
    import app as APP
    APP.app.config["TESTING"] = True
    c = APP.app.test_client()
    with c.session_transaction() as s:
        s["_user_id"] = "1"
        s["_fresh"] = True
    d = c.get("/api/daily_watch").get_json() or {}
    rows = d.get("top") or []
    if not rows:
        return                     # nothing accumulated yet; nothing to check
    for r in rows:
        assert "btc_pct" in r and "vs_btc" in r, "the benchmark fields vanished"
        if r.get("btc_pct") is None:
            assert r.get("vs_btc") is None, (
                "vs_btc was computed without a benchmark — that is a "
                "fabricated market move")
        elif r.get("raw_pct") is not None:
            # It has to reconcile: the two printed prices, the raw move, the
            # benchmark and the difference are one arithmetic statement.
            d_ = -1 if r.get("side") == "short" else 1
            want = round((r["raw_pct"] - r["btc_pct"]) * d_, 2)
            assert abs(r["vs_btc"] - want) < 0.011, (
                f'{r["base"]}: vs_btc {r["vs_btc"]} does not reconcile with '
                f'raw {r["raw_pct"]} minus BTC {r["btc_pct"]}')


def test_it_still_answers_when_only_the_old_series_is_current():
    """A NEW KEY WRITTEN BY A NEW WRITER IS NOT AVAILABLE YET.

    `closes` shipped with this feature; `hours` has been written for months.
    A scanner still running the previous code keeps `hours` current and cannot
    write `closes` at all — so between shipping and the next restart every
    anchor fell outside the price map, move_since returned None for all of
    them, and the benchmark rendered as nothing. Nothing WRONG was shown, which
    is why it was invisible: the card correctly refused to invent a number and
    the whole column just never appeared.

    The fallback compounds the hourly moves instead. Coarser by design — whole
    hours only, so the elapsed part of the current hour is not in it.
    """
    now = 100000 * 3600
    store = {
        # the price map stops well before the anchor, as it did in production
        "closes": {str(now - 50 * 3600): 100.0},
        "hours": {str(now - 3 * 3600): 1.0,
                  str(now - 2 * 3600): 1.0,
                  str(now - 1 * 3600): -0.5},
    }
    got = B.move_since(now - 3 * 3600, 999.0, store)
    assert got is not None, "no benchmark at all — the failure this pins"
    want = (1.01 * 1.01 * 0.995 - 1) * 100
    assert abs(got - want) < 1e-6, (got, want)


def test_the_price_map_is_preferred_when_it_covers_the_anchor():
    """The exact path uses the LIVE price, so it includes the current partial
    hour; the fallback cannot. When both are available the exact one wins."""
    now = 100000 * 3600
    store = {"closes": {str(now - 2 * 3600): 100.0},
             "hours": {str(now - 2 * 3600): 99.0, str(now - 1 * 3600): 99.0}}
    assert round(B.move_since(now - 2 * 3600, 110.0, store), 6) == 10.0


def test_a_future_ran_ts_cannot_park_the_refresh():
    """⚠️ SELF-INFLICTED, 2026-09-21. Forcing a refresh past its own gate with
    `tick(now_ts=time.time() + 99999)` wrote that fake time into `ran_ts`, so
    is_due() answered False for the next 27 hours and the live scanner quietly
    stopped refreshing BTC context altogether.

    A stamp from the future is never a real one, and treating it as "we just
    ran" is what turned one careless call into hours of a stopped clock.
    """
    import time
    now = time.time()
    assert B.is_due({"ran_ts": now + 86400}, now) is True, \
        "a ran_ts in the future still blocks the refresh"
    assert B.is_due({"ran_ts": now}, now) is False
    assert B.is_due({}, now) is True
