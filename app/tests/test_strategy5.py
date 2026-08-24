"""S5 順勢回檔 — the detector, the book, and the two claims that must not drift.

The parity test is the point of this file. The number on the card was produced
by labs/strat.py's numpy indicators; the number the account would get comes
from strategy5.py's list ones. This repo has shipped a "mirror" that was not a
mirror twice — strategy2_meter's weights, then zones.py read off a picture —
so the test reads BOTH implementations and compares them rather than trusting
a comment that says they agree.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "labs"))
import strategy5 as S5
import strategy5_outcomes as S5O
import strategy5_scan as S5S

BAR = 15 * 60 * 1000


def bars(closes, start=1_700_000_000_000):
    """[ts,o,h,l,c,v] — highs/lows a hair outside the close."""
    return [[start + i * BAR, c, c * 1.001, c * 0.999, c, 100.0]
            for i, c in enumerate(closes)]


# ── the detector ────────────────────────────────────────────────────────────
def test_fires_on_a_pullback_inside_an_uptrend():
    """A long climb, then a sharp dip that is still above the 200 EMA."""
    up = [100 + i * 0.5 for i in range(400)]          # trend well above EMA200
    dip = [up[-1] * (1 - 0.004 * i) for i in range(1, 26)]
    b = bars(up + dip) + [[0, 0, 0, 0, 0, 0]]          # + forming bar
    sig = S5.signal(b)
    assert sig, "a deep pullback in a clean uptrend must fire"
    assert sig["side"] == "long"
    assert sig["rsi"] < S5.RSI_MAX
    assert sig["entry"] == pytest.approx(dip[-1])
    # the bar it read is the last CLOSED one, not the forming one
    assert sig["ts"] == bars(up + dip)[-1][0]


def test_does_not_fire_below_the_trend():
    """Same dip, but the whole thing is under the 200 EMA — a downtrend.

    This is the half of the rule the feature scan says is load-bearing: dips
    alone measured -0.404%; dips above the 200 EMA measured +0.110%.
    """
    down = [100 - i * 0.2 for i in range(400)]
    dip = [down[-1] * (1 - 0.004 * i) for i in range(1, 26)]
    assert S5.signal(bars(down + dip) + [[0, 0, 0, 0, 0, 0]]) == {}


def test_does_not_fire_without_the_pullback():
    """Uptrend with no dip: RSI is high, so there is nothing to buy."""
    up = [100 + i * 0.5 for i in range(430)]
    assert S5.signal(bars(up) + [[0, 0, 0, 0, 0, 0]]) == {}


def test_refuses_to_read_a_short_history():
    """Fewer bars than the 200 EMA needs is missing data, not a quiet market."""
    up = [100 + i * 0.5 for i in range(S5.MIN_CANDLES - 50)]
    assert S5.signal(bars(up) + [[0, 0, 0, 0, 0, 0]]) == {}


def test_ignores_the_forming_bar():
    """The forming bar is dropped. Evaluating it is how the paper tracker
    booked zero trades in five days."""
    up = [100 + i * 0.5 for i in range(400)]
    dip = [up[-1] * (1 - 0.004 * i) for i in range(1, 26)]
    closed = bars(up + dip)
    # a wild forming bar must change nothing about the reading
    a = S5.signal(closed + [[closed[-1][0] + BAR, 1, 1, 1, 1, 0]])
    b = S5.signal(closed + [[closed[-1][0] + BAR, 9e9, 9e9, 9e9, 9e9, 0]])
    assert a == b and a


# ── the number on the card is the number the code computes ──────────────────
def test_indicators_match_the_lab_that_measured_them():
    """strategy5.ema/rsi must equal labs/strat.py's numpy versions.

    If these drift, the card's +0.268% describes a rule the scanner is not
    running, and nothing on the page would say so.
    """
    np = pytest.importorskip("numpy")
    import strat as LAB
    rng = np.random.default_rng(20260824)
    closes = list(100 * np.exp(np.cumsum(rng.normal(0, 0.004, 900))))
    arr = np.array(closes, dtype=float)
    assert S5.ema(closes, S5.EMA_TREND)[-1] == pytest.approx(
        float(LAB.ema(arr, S5.EMA_TREND)[-1]), rel=1e-9)
    assert S5.rsi(closes, S5.RSI_LEN)[-1] == pytest.approx(
        float(LAB.rsi(arr, S5.RSI_LEN)[-1]), rel=1e-9)


def test_the_shipped_thresholds_are_the_measured_ones():
    """The backtest that produced the card used RSI<30, EMA200, 96 bars."""
    assert (S5.RSI_MAX, S5.EMA_TREND, S5.HOLD_BARS) == (30, 200, 96)
    assert S5.TIMEFRAME == "15m"


# ── the book ────────────────────────────────────────────────────────────────
def _store():
    return {"rows": [], "since": None}


def test_note_writes_the_due_time_at_entry():
    """Derived at settle time it would follow a later HOLD_BARS change and
    silently re-date trades taken under the old rule."""
    st = _store()
    sig = {"entry": 100.0, "ts": 1_700_000_000_000, "rsi": 28.0,
           "hold_bars": 96, "above_pct": 1.0}
    assert S5O.note(sig, "AAA/USDT:USDT", "AAA", store=st, now_ts=1000.0)
    r = st["rows"][0]
    assert r["due_ts"] == (1_700_000_000_000 + 96 * BAR) / 1000.0
    assert r["exit_price"] is None and r["net_pct"] is None


def test_the_same_bar_is_booked_once():
    st = _store()
    sig = {"entry": 100.0, "ts": 1_700_000_000_000, "hold_bars": 96}
    assert S5O.note(sig, "AAA/USDT:USDT", "AAA", store=st, now_ts=1.0)
    assert not S5O.note(sig, "AAA/USDT:USDT", "AAA", store=st, now_ts=2.0)
    assert len(st["rows"]) == 1


class _Client:
    def __init__(self, price): self.price = price; self.calls = 0
    def fetch_ohlcv(self, sym, tf, since=None, limit=None):
        self.calls += 1
        return [[since + i * BAR, 0, 0, 0, self.price, 0] for i in range(6)]


def test_settle_subtracts_the_same_cost_the_backtest_charged():
    st = _store()
    S5O.note({"entry": 100.0, "ts": 1_700_000_000_000, "hold_bars": 96},
             "AAA/USDT:USDT", "AAA", store=st, now_ts=1.0)
    due = st["rows"][0]["due_ts"]
    assert S5O.settle(st, _Client(102.0), now_ts=due + 60) == 1
    r = st["rows"][0]
    assert r["gross_pct"] == pytest.approx(2.0, abs=1e-6)
    assert r["net_pct"] == pytest.approx(2.0 - S5O.COST_PCT, abs=1e-6)
    # and the cost is the taker round trip the measurement used
    import trade_costs as TC
    assert S5O.COST_PCT == pytest.approx(2 * (TC.TAKER_FEE + TC.SLIPPAGE) * 100)


def test_a_trade_is_not_settled_before_its_hold_is_up():
    st = _store()
    S5O.note({"entry": 100.0, "ts": 1_700_000_000_000, "hold_bars": 96},
             "AAA/USDT:USDT", "AAA", store=st, now_ts=1.0)
    c = _Client(150.0)
    assert S5O.settle(st, c, now_ts=st["rows"][0]["due_ts"] - 3600) == 0
    assert c.calls == 0, "it must not even ask the exchange"
    assert st["rows"][0]["net_pct"] is None


def test_an_unreadable_exit_stays_open_rather_than_scoring_zero():
    """A missing reading written as a flat trade asserts the price did not
    move. That has been shipped here several times; not again."""
    class Dead:
        def fetch_ohlcv(self, *a, **k): raise RuntimeError("exchange down")
    st = _store()
    S5O.note({"entry": 100.0, "ts": 1_700_000_000_000, "hold_bars": 96},
             "AAA/USDT:USDT", "AAA", store=st, now_ts=1.0)
    assert S5O.settle(st, Dead(), now_ts=st["rows"][0]["due_ts"] + 60) == 0
    assert st["rows"][0]["net_pct"] is None
    assert S5O.stats(st)["n"] == 0


def test_stats_report_the_median_beside_the_mean():
    """They disagree in sign for this rule by design — one big winner and a
    row of small losers. Printing only one of them tells half the truth."""
    st = _store()
    for i, g in enumerate([-0.2, -0.3, -0.1, -0.25, 12.0]):
        st["rows"].append({"key": f"k{i}", "symbol": "A", "base": "A",
                           "entry": 100.0, "gross_pct": g, "cost_pct": 0.0,
                           "net_pct": g, "exit_price": 1.0, "fired_ts": i})
    s = S5O.stats(st)
    assert s["n"] == 5
    assert s["mean"] > 0 and s["median"] < 0
    assert s["wr"] == pytest.approx(20.0)


def test_an_empty_book_reports_no_expectancy_rather_than_zero():
    s = S5O.stats(_store())
    assert s["n"] == 0 and s["mean"] is None and s["median"] is None


# ── it cannot trade ─────────────────────────────────────────────────────────
def test_s5_places_no_orders_anywhere():
    """Paper by construction. Grep the modules rather than trust the docstring:
    an order call added later must fail this."""
    import pathlib
    banned = ("create_order", "create_market", "create_limit", "set_leverage",
              "cancel_order", "private_post")
    for name in ("strategy5.py", "strategy5_outcomes.py", "strategy5_scan.py"):
        src = pathlib.Path(__file__).parent.parent.joinpath(name).read_text()
        for b in banned:
            assert b not in src, f"{name} must not call {b} — S5 is paper"


def test_the_sweep_holds_one_position_per_coin():
    """A coin under RSI 30 for six hours would otherwise book 24 overlapping
    trades off one dip, and the record would count that afternoon 24 times."""
    st = {"rows": [{"symbol": "AAA/USDT:USDT", "exit_price": None},
                   {"symbol": "BBB/USDT:USDT", "exit_price": 1.0}],
          "since": None}
    held = S5S._open_symbols(st)
    assert held == {"AAA/USDT:USDT"}, "a settled row must not block the coin"


def test_the_fetch_is_long_enough_for_the_detector():
    """A warm-up raised in strategy5 and left stale here is how S2 fired
    nothing for three days."""
    assert S5S.CANDLES > S5.MIN_CANDLES
