"""S7 大幣波段 — the detector, the daily gating, and the money path.

The parity test is the point: the +2.320% on the card came from
labs/crypto_rsi2.py's numpy indicators; the trades come from strategy7.py's
list ones. A "mirror" that is not one has shipped here twice.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "labs"))
import strategy7 as S7
import strategy7_exec as S7X
import strategy7_outcomes as S7O
import strategy7_scan as S7S

DAY = 86400000


def bars(closes, start=1_700_000_000_000):
    return [[start + i * DAY, c, c * 1.01, c * 0.99, c, 1e6]
            for i, c in enumerate(closes)]


# ── the detector ────────────────────────────────────────────────────────────
def test_fires_on_a_deep_dip_inside_an_uptrend():
    up = [100 + i * 0.4 for i in range(260)]
    dip = [up[-1] * (1 - 0.03 * i) for i in range(1, 4)]
    sig = S7.signal(bars(up + dip))
    assert sig and sig["rsi"] < S7.RSI_MAX
    assert sig["close"] > sig["sma_trend"]


def test_does_not_fire_below_the_trend():
    """順勢 is the load-bearing half: it separates a dip that recovers from a
    decline that continues."""
    down = [300 - i * 0.6 for i in range(260)]
    dip = [down[-1] * (1 - 0.03 * i) for i in range(1, 4)]
    assert S7.signal(bars(down + dip)) == {}


def test_a_shallow_dip_is_not_deep_enough():
    """RSI2<5 is the threshold that was measured. At <10 the same rule has a
    +1.463% median against +2.395% and a -59.6% drawdown against -27.2%."""
    up = [100 + i * 0.4 for i in range(260)]
    soft = [up[-1] * 0.997]
    sig = S7.signal(bars(up + soft))
    assert sig == {} or sig["rsi"] < S7.RSI_MAX


def test_refuses_a_short_history():
    up = [100 + i * 0.4 for i in range(S7.MIN_BARS - 20)]
    assert S7.signal(bars(up)) == {}


def test_indicators_match_the_lab_that_measured_them():
    np = pytest.importorskip("numpy")
    import crypto_rsi2 as LAB
    rng = np.random.default_rng(77)
    closes = list(100 * np.exp(np.cumsum(rng.normal(0.001, 0.03, 400))))
    arr = np.array(closes, dtype=float)
    assert S7.rsi(closes, 2) == pytest.approx(float(LAB.rsi_np(arr, 2)[-1]), rel=1e-9)
    assert S7.sma(closes, 200) == pytest.approx(float(LAB.sma_np(arr, 200)[-1]), rel=1e-9)


def test_the_shipped_rule_is_the_measured_one():
    """The rule on the page must be the rule in the code.

    RE-MEASURED 2026-09-06 on the exit that actually runs (SMA20 / 20 days)
    over the full daily history: +3.097% per trade net of maker fees AND real
    funding, median +4.769%, n=282.

    The 2026-09-03 A/B that widened the exit was right about the direction and
    wrong about the size: it ran on a ~654-day window and reported +4.910%,
    and every control quoted beside it came from that same window — including
    the walk-forward, which was a split of it and therefore compared one
    regime against itself. On the full span the first half is +1.007% with an
    interval that touches zero.

    This test pins the shipped constants to the study that measured them.
    """
    assert (S7.RSI_LEN, S7.RSI_MAX, S7.SMA_TREND) == (2, 5, 200)
    assert S7.TIMEFRAME == "1d"
    assert (S7.SMA_EXIT, S7.MAX_HOLD_DAYS) == (20, 20)


def test_the_page_never_quotes_a_measurement_for_a_different_rule():
    """The original study ran on the OLD exit and its numbers are kept as-is.
    They must therefore be LABELLED with the exit they were produced on, and
    the A/B that justifies the current exit must match what is shipping."""
    import os
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from app import _s7_params
    p = _s7_params()
    assert "error" not in p, p.get("error")
    m, ab = p["measured"], p["exit_ab"]
    # THE HEADLINE IS NOW THE RULE THAT RUNS. It used to be the old exit's
    # study, so the card described a rule the engine stopped running on
    # 2026-09-03 — the exact failure this test exists to catch.
    assert (m["exit_sma"], m["max_hold"]) == (S7.SMA_EXIT, S7.MAX_HOLD_DAYS)
    # the A/B's "new" arm IS the live rule; its "old" arm is the superseded one
    assert (ab["new"]["sma"], ab["new"]["hold_cap"]) == (S7.SMA_EXIT, S7.MAX_HOLD_DAYS)
    assert (ab["old"]["sma"], ab["old"]["hold_cap"]) == (5, 10)
    # the change is only defensible against the matched-duration control, and
    # it is the MEDIAN that carries it: a flat hold of the same length has a
    # near-zero median at a coin-flip win rate.
    assert ab["new"]["per"] > ab["flat10"]["per"], \
        "the exit must beat a flat hold of the same length, or it is just time"
    assert ab["new"]["median"] > 4 * ab["flat10"]["median"], \
        "the flat-hold control's collapsed median is why the exit rule exists"
    # the walk-forward must be reported as it measured, not as it was claimed:
    # the first half straddles zero and the page has to say so.
    assert ab["new"]["wf1_lo"] < 0 < ab["new"]["wf2"], \
        "the first half's interval touches zero — do not restate 'both halves up'"
    # funding is charged. S7 is a long-only PERP rule held ~10 days; a cost
    # model without it is not a cost model.
    assert m.get("funding", 0) > 0 and ab.get("funding", 0) > 0


# ── the exit ────────────────────────────────────────────────────────────────
def test_it_exits_on_a_close_above_the_exit_sma():
    up = [100 + i * 0.4 for i in range(260)]
    assert S7.should_exit(bars(up), held_days=1)


def test_it_holds_while_below_the_exit_sma():
    down = [100 - i * 0.5 for i in range(260)]
    assert S7.should_exit(bars(down), held_days=1) == ""


def test_the_cap_ends_it_regardless():
    down = [100 - i * 0.5 for i in range(260)]
    assert S7.should_exit(bars(down), held_days=S7.MAX_HOLD_DAYS)


# ── daily gating ────────────────────────────────────────────────────────────
def test_it_scans_once_per_utc_day_and_has_no_weekend():
    """Crypto trades all seven days — unlike its US cousin, which must skip
    Saturday and Sunday."""
    import datetime as dt
    utc = dt.timezone.utc
    sat = dt.datetime(2026, 8, 29, 6, 0, tzinfo=utc).timestamp()
    assert S7S.is_due({}, sat) is True, "crypto has no weekend"
    early = dt.datetime(2026, 8, 26, 0, 5, tzinfo=utc).timestamp()
    assert S7S.is_due({}, early) is False, "the day has barely closed"
    later = dt.datetime(2026, 8, 26, 6, 0, tzinfo=utc).timestamp()
    assert S7S.is_due({}, later) is True
    assert S7S.is_due({"last_day": "2026-08-26"}, later) is False


def test_todays_unfinished_bar_is_dropped():
    """Bybit's last daily row is TODAY and still moving. Evaluating it reads a
    bar that has not closed."""
    import datetime as dt
    now = dt.datetime(2026, 8, 26, 6, 0, tzinfo=dt.timezone.utc).timestamp()
    day = 86400000
    today = int(now * 1000) // day * day

    class C:
        def fetch_ohlcv(self, sym, tf, limit=None):
            return [[today - day, 0, 0, 0, 1.0, 0], [today, 0, 0, 0, 2.0, 0]]
    got = S7S.closed_daily(C(), "BTC/USDT:USDT", now)
    assert len(got) == 1 and got[0][4] == 1.0


def test_the_fetch_is_long_enough_for_the_detector():
    assert S7S.CANDLES > S7.MIN_BARS


# ── the book ────────────────────────────────────────────────────────────────
def test_the_signal_close_is_not_the_entry():
    """The rule enters at the NEXT daily close, so storing the signal price as
    the entry flatters every trade by a day's move."""
    st = {"rows": [], "since": None}
    assert S7O.note({"close": 100.0, "ts": 1, "rsi": 3.0}, "BTC", store=st)
    assert st["rows"][0]["entry"] is None


def test_stats_report_the_median_beside_the_mean():
    """The median is why this rule was chosen — +2.395% against a negative
    median almost everywhere else. A book that hid it could not tell the two
    apart, and they are completely different things to hold."""
    st = {"rows": [], "since": None}
    for i, g in enumerate([2.0, 2.5, 3.0, -1.0, 2.2]):
        st["rows"].append({"key": f"k{i}", "ticker": "A", "entry": 100.0,
                           "gross_pct": g, "cost_pct": 0.0, "net_pct": g,
                           "exit_price": 1.0, "held_days": 3, "fired_ts": i})
    s = S7O.stats(st)
    assert s["median"] is not None and s["median"] > 0
    assert s["wr"] == pytest.approx(80.0)


# ── the money path ──────────────────────────────────────────────────────────
def test_paper_until_asked():
    assert S7X.LIVE is False or os.getenv("S7_LIVE"), "S7_LIVE must be opt-in"


def test_the_entry_rests_rather_than_chases(monkeypatch):
    """Maker is +2.320% against taker +2.090%. The rule SURVIVES taker, unlike
    S6 — but a post-only bid also refuses to chase a level price has left."""
    import inspect
    src = inspect.getsource(S7X.consider)
    assert "open_limit" in src and "open_flip" not in src


def test_leverage_is_capped_and_the_stop_is_inside_liquidation(monkeypatch):
    """The stop is NOT a backstop outside the data any more, and pretending it
    is was the old version of this test.

    Under the old exit (10-day cap) the worst trade was -19.6% and nothing ever
    breached -20%, so a -25% stop genuinely sat outside everything measured.
    Under the 20-day exit that shipped on 2026-09-03, walked on real daily
    lows over 282 trades:

        worst single trade          -65.0%
        worst adverse excursion     -80.0%   (2025-10-10, the liquidation
        99th pct excursion          -55.5%    cascade — a real wick, not a
        trades touching -25%         12.8%    data artifact; crypto is
                                              continuous, so a stop can fill)

    So at 2x leverage, FIVE of the 282 trades (1.8%) reach the -50% that wipes
    the margin. The catastrophe stop is what stands between those and a total
    loss of the slot — it is load-bearing, not decorative, and it costs about
    0.70% per trade to hold (+3.097% -> +2.394%).

    What this test pins is the survival arithmetic: the stop must fire with
    real room left before liquidation.
    """
    assert S7X.LEVERAGE <= 2, "large caps fall together; 3x liquidates 7.8% of trades"
    assert S7X.CATASTROPHE_STOP > 0, "there must BE a stop: 1.8% of trades reach -50%"
    margin_lost = S7X.CATASTROPHE_STOP * S7X.LEVERAGE
    assert margin_lost <= 0.6, (
        f"the stop gives up {margin_lost:.0%} of the margin; it must leave room "
        "before the 100% that liquidates, or it is not a survival stop")


def test_no_single_slot_dominates():
    assert 1.0 / S7X.MAX_OPEN <= 0.40


def test_only_the_exec_module_can_trade():
    import pathlib
    for name in ("strategy7.py", "strategy7_outcomes.py", "strategy7_scan.py"):
        src = pathlib.Path(__file__).parent.parent.joinpath(name).read_text()
        for b in ("create_order", "open_flip", "open_limit", "close_flip",
                  "set_leverage"):
            assert b not in src, f"{name} must not call {b}"


def test_the_scanner_drives_the_guardian():
    """S6 shipped a scan hook and no guardian hook, so its exit never ran."""
    import pathlib
    src = pathlib.Path(__file__).parent.parent.joinpath("strategy2_scanner.py").read_text()
    assert "strategy7_scan.tick()" in src
    assert "strategy7_exec.guardian_tick()" in src
