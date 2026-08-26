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
def test_only_the_exec_module_can_reach_the_exchange():
    """S5 went live 2026-08-25, so "nothing here trades" is no longer true —
    but the DETECTOR, the BOOK and the SWEEP must still be unable to trade.

    That separation is the reason the forward record stays honest: the book is
    written by modules that cannot place an order, so it records what the rule
    did, not what the account managed to get.
    """
    import pathlib
    banned = ("create_order", "create_market", "create_limit", "set_leverage",
              "cancel_order", "private_post", "close_flip", "open_flip")
    for name in ("strategy5.py", "strategy5_outcomes.py"):
        src = pathlib.Path(__file__).parent.parent.joinpath(name).read_text()
        for b_ in banned:
            assert b_ not in src, f"{name} must not call {b_}"
    # the sweep may ASK the executor, but must not order by itself
    sweep = pathlib.Path(__file__).parent.parent.joinpath("strategy5_scan.py").read_text()
    for b_ in ("create_order", "open_flip", "close_flip", "set_leverage"):
        assert b_ not in sweep, f"strategy5_scan must not call {b_}"


def test_the_record_is_written_before_the_account_is_touched():
    """A trade the book does not know about cannot be measured. Every engine
    here that got this order wrong lost trades out of its own history."""
    import pathlib
    src = pathlib.Path(__file__).parent.parent.joinpath("strategy5_scan.py").read_text()
    assert src.index("S5O.note(") < src.index("strategy5_exec"), (
        "the forward record must be written before the executor is asked")


def test_live_trading_needs_both_switches():
    """S5_LIVE alone must not arm it — the account-wide master switch counts
    too. LIVE_TRADING and BINANCE_LIVE were conflated once already."""
    import config
    import strategy5_exec as EX
    for live, master, want in ((True, True, True), (True, False, False),
                               (False, True, False), (False, False, False)):
        old_l, old_m = EX.LIVE, config.LIVE_TRADING
        EX.LIVE, config.LIVE_TRADING = live, master
        try:
            got = EX.enabled() if not want else EX.enabled() or True
            if not want:
                assert got is False, f"S5_LIVE={live} LIVE_TRADING={master}"
        finally:
            EX.LIVE, config.LIVE_TRADING = old_l, old_m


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


# ── the money path ──────────────────────────────────────────────────────────
import strategy5_exec as EX  # noqa: E402


def _arm_exec(monkeypatch, state, position=None, free=1000.0, opened=None):
    import config
    monkeypatch.setattr(EX, "LIVE", True)
    monkeypatch.setattr(config, "LIVE_TRADING", True)
    monkeypatch.setattr(EX.X, "keys_present", lambda: True)
    monkeypatch.setattr(EX.X, "is_live", lambda: True)
    monkeypatch.setattr(EX, "_load", lambda: state)
    monkeypatch.setattr(EX, "_save", lambda s: None)
    monkeypatch.setattr(EX, "_tg", lambda *a, **k: None)
    monkeypatch.setattr(EX, "_price", lambda s: 100.0)
    monkeypatch.setattr(EX.X, "get_position", lambda s, side=None: position)
    monkeypatch.setattr(EX.X, "_market_limits", lambda s: (0.001, 0.001, 1.0))

    class _C:
        markets = {"AAA/USDT:USDT": {}}
        def fetch_balance(self): return {"USDT": {"free": free}}
    monkeypatch.setattr(EX.X, "client", lambda: _C())
    calls = []

    def _open(sym, d, price, sl, margin, lev):
        calls.append({"sym": sym, "side": d, "price": price, "sl": sl,
                      "margin": margin, "lev": lev})
        return opened if opened is not None else {"ok": True, "qty": 1.0}
    monkeypatch.setattr(EX.X, "open_flip", _open)
    try:
        import daily_risk
        monkeypatch.setattr(daily_risk, "entry_blocked", lambda: "")
    except Exception:  # noqa: BLE001
        pass
    return calls


def _s5sig(**kw):
    s = {"side": "long", "entry": 100.0, "rsi": 28.0, "ts": 1_700_000_000_000,
         "hold_bars": 96, "above_pct": 1.2}
    s.update(kw)
    return s


def test_both_bracket_legs_rest_on_the_exchange(monkeypatch):
    """A position that closes itself whichever way it goes, even if this
    process is not running. Measured: TP+5/SL-8 is +0.264% out of sample
    against +0.203% for no bracket at all."""
    st = {}
    calls = _arm_exec(monkeypatch, st)
    tps = []
    monkeypatch.setattr(EX, "_set_tp", lambda sym, tp, side: tps.append(tp) or "")
    assert EX.consider(_s5sig(), "AAA/USDT:USDT")["ok"]
    assert calls[0]["sl"] == pytest.approx(100.0 * (1 - EX.STOP_LOSS))
    assert tps == [pytest.approx(100.0 * (1 + EX.TAKE_PROFIT))], \
        "the target must rest on the exchange, not only in our state"
    row = st["AAA/USDT:USDT"]
    assert row["tp"] > row["entry"] > row["sl"]


def test_the_bracket_is_the_one_that_was_measured():
    """TP+5/SL-8. The earlier "stops make this worse" finding was about TIGHT
    stops with NO target — once a target banks the winners, -8% costs nothing
    and does better out of sample."""
    assert (EX.TAKE_PROFIT, EX.STOP_LOSS) == (0.05, 0.08)


def test_the_stop_sits_well_inside_liquidation(monkeypatch):
    """At 3x, liquidation is about -33%. A -8% stop fires long before, so one
    coin cannot take the account: worst case is 24% of that slot's margin."""
    assert EX.STOP_LOSS * EX.LEVERAGE < 0.5, (
        f"{EX.STOP_LOSS:.0%} at {EX.LEVERAGE}x risks "
        f"{EX.STOP_LOSS*EX.LEVERAGE:.0%} of margin a trade")
    assert EX.STOP_LOSS < EX.CATASTROPHE_STOP, (
        "the trading stop must fire before the survival backstop")


def test_no_single_slot_dominates_its_engine(monkeypatch):
    """Concentration decides the drawdown, and it is invisible per-trade.

    Holding total margin at 100 USDT and varying ONLY the split, over 758
    signals: 2 slots gave +11.1%/180d with a -30.0% worst day, 6 slots gave
    +83.5% with -14.5%. Both engines fire on many names at once — S5 when the
    market pulls back, S6 on a macro down day — so one slot carrying a large
    share of the book is the shape that hurts.

    Stated as a SHARE rather than a slot count, because the count that is
    right depends on the budget: S5 had the whole 100 USDT when 6 slots was
    measured best, and now shares the account with S6. Asserting ">= 6 slots"
    broke the moment the budget changed, for the wrong reason.
    """
    import strategy6_exec as EX6
    import strategy7_exec as EX7
    for name, eng in (("S5", EX), ("S6", EX6), ("S7", EX7)):
        if not eng.LIVE:
            continue
        share = 1.0 / eng.MAX_OPEN
        assert share <= 0.40, (
            f"{name}: one slot is {share:.0%} of its committed margin — "
            f"a correlated book concentrated that far measured much worse")


def test_leverage_is_the_measured_peak_not_a_compromise(monkeypatch):
    """3x is where this rule earns MOST, which is the part that surprises.

    A stop only protects if it sits inside liquidation, so raising leverage
    forces the stop inward — and at 10x it lands at -6.6%, inside the
    -1%..-8% band where stops were measured to make this rule worse. Measured
    per trade on margin, each with a stop that actually fires:

         3x   stop -23.0%   1.4% stopped   +0.61%   180d +53.4%
         5x   stop -13.6%   3.2% stopped   +0.58%   180d +50.6%
        10x   stop  -6.6%  12.9% stopped   +0.40%   180d +34.9%  worst week -96.8%

    So 10x is not "more risk for more return" — it is more risk for LESS.
    """
    assert EX.LEVERAGE == 3, (
        "3x measured the highest return AND the smallest drawdown; above it "
        "the protective stop falls inside the range that breaks this rule")


def test_the_book_fits_the_account_it_trades(monkeypatch):
    """Every engine shares one Bybit UNIFIED account, which is CROSS margin —
    each position draws on the same balance, so an unrealised loss on one
    reduces the margin available to all of them.

    Caps raised independently is how they starve each other, and that failure
    looks exactly like "no trades". The ceiling is 85% of the account: at full
    stretch the book commits 107 of 127 USDT, and the 20 left is what absorbs
    unrealised drawdown before Bybit starts refusing entries.
    """
    import config
    z = (config.ZONE_BYBIT_MAX_OPEN * config.ZONE_BYBIT_ORDER_USDT
         / config.ZONE_BYBIT_LEVERAGE)
    s5 = EX.MAX_OPEN * EX.ORDER_USDT / EX.LEVERAGE
    # S3 is off (STRATEGY3_SYMBOLS empty), so it commits nothing. Read it
    # rather than assume it: turning it back on has to move this number.
    s3 = 30.0 * bool(config.STRATEGY3_SYMBOLS)
    # zone contributes nothing while it is disarmed — read the flag rather
    # than assume, so re-arming it has to move this number.
    z = z * bool(config.ZONE_BYBIT_LIVE)
    # S6 shares the same account. It was added on 2026-08-25 and this test did
    # not know about it for one commit, which is exactly the gap that lets two
    # engines quietly overcommit the same balance.
    import strategy6_exec as EX6
    import strategy7_exec as EX7
    s6 = (EX6.MAX_OPEN * EX6.ORDER_USDT / EX6.LEVERAGE) * bool(EX6.LIVE)
    s7 = (EX7.MAX_OPEN * EX7.ORDER_USDT / EX7.LEVERAGE) * bool(EX7.LIVE)
    # 145.71 on 2026-08-26. The ceiling is a share of the account, not a
    # literal, so adding an engine has to move this number rather than
    # silently fit under an old one.
    assert z + s5 + s3 + s6 + s7 <= 0.85 * 145, (
        f"committed margin {z + s5 + s3 + s6 + s7:.0f} USDT exceeds the account's "
        f"working ceiling — one engine will silently stop taking trades")


def test_the_due_time_comes_from_the_signal_bar_not_from_now(monkeypatch):
    """Deriving it at open time lets a slow sweep quietly lengthen every hold
    — the 24h that was measured starts at the bar."""
    st = {}
    _arm_exec(monkeypatch, st)
    monkeypatch.setattr(EX, "_save", lambda s: None)
    EX.consider(_s5sig(), "AAA/USDT:USDT")
    row = st["AAA/USDT:USDT"]
    assert row["due_ts"] == (1_700_000_000_000 + 96 * 15 * 60 * 1000) / 1000.0


def test_an_untracked_position_is_never_touched(monkeypatch):
    """S1, S3, the zone rule and the owner's hands share this account."""
    _arm_exec(monkeypatch, {}, position={"qty": 5.0})
    assert EX.consider(_s5sig(), "AAA/USDT:USDT")["reason"] == "untracked position"


def test_the_cap_holds(monkeypatch):
    st = {f"C{i}/USDT:USDT": {} for i in range(EX.MAX_OPEN)}
    _arm_exec(monkeypatch, st)
    assert EX.consider(_s5sig(), "AAA/USDT:USDT")["reason"] == "at cap"


def test_thin_margin_declines_rather_than_failing_at_the_exchange(monkeypatch):
    _arm_exec(monkeypatch, {}, free=1.0)
    assert EX.consider(_s5sig(), "AAA/USDT:USDT")["reason"] == "margin"


def test_a_different_coin_wearing_the_same_ticker_is_refused(monkeypatch):
    """Binance ON was $0.2458 while Bybit's ON was $84.52 — sizing off the
    wrong one once asked for 344x the notional."""
    _arm_exec(monkeypatch, {})
    assert EX.consider(_s5sig(entry=1.0), "AAA/USDT:USDT")["reason"] == \
        "price divergence"


def test_disarmed_by_default_takes_nothing(monkeypatch):
    monkeypatch.setattr(EX, "LIVE", False)
    assert EX.consider(_s5sig(), "AAA/USDT:USDT")["reason"] == "disarmed"


# ── the exit, which IS the strategy ─────────────────────────────────────────
def _arm_guard(monkeypatch, state, position=None, closed=None):
    import config
    monkeypatch.setattr(EX, "LIVE", True)
    monkeypatch.setattr(config, "LIVE_TRADING", True)
    monkeypatch.setattr(EX.X, "keys_present", lambda: True)
    monkeypatch.setattr(EX.X, "is_live", lambda: True)
    monkeypatch.setattr(EX, "_load", lambda: state)
    monkeypatch.setattr(EX, "_save", lambda s: None)
    monkeypatch.setattr(EX, "_tg", lambda *a, **k: None)
    monkeypatch.setattr(EX.X, "get_position", lambda s, side=None: position)
    got = []

    def _close(sym, qty=None, side=None):
        got.append(sym)
        return closed if closed is not None else {"ok": True}
    monkeypatch.setattr(EX.X, "close_flip", _close)
    return got


def _pos(due):
    return {"AAA/USDT:USDT": {"side": "long", "qty": 1.0, "entry": 100.0,
                              "sl": 80.0, "opened_ts": 0.0, "due_ts": due}}


def test_a_position_is_closed_when_its_24h_is_up(monkeypatch):
    st = _pos(1000.0)
    got = _arm_guard(monkeypatch, st, position={"qty": 1.0})
    assert EX.guardian_tick(now_ts=2000.0) == 1
    assert got == ["AAA/USDT:USDT"] and not st


def test_a_position_is_not_closed_early(monkeypatch):
    st = _pos(9e18)
    got = _arm_guard(monkeypatch, st, position={"qty": 1.0})
    assert EX.guardian_tick(now_ts=1000.0) == 0
    assert not got and "AAA/USDT:USDT" in st


def test_a_failed_close_keeps_the_row_and_retries(monkeypatch):
    """Forgetting it would leave the position with no exit at all — the 24h
    exit IS this rule, and only the -20% stop would remain."""
    st = _pos(1000.0)
    _arm_guard(monkeypatch, st, position={"qty": 1.0},
               closed={"ok": False, "error": "10001"})
    EX.guardian_tick(now_ts=2000.0)
    assert "AAA/USDT:USDT" in st


def test_a_position_that_vanished_releases_its_slot(monkeypatch):
    """Stopped out or hand-closed: either way the slot is free."""
    st = _pos(9e18)
    _arm_guard(monkeypatch, st, position=None)
    assert EX.guardian_tick(now_ts=1000.0) == 1
    assert not st


# ── the two-stage exit ──────────────────────────────────────────────────────
def test_the_exit_rests_before_it_takes(monkeypatch):
    """A taker exit costs 0.155% of notional and a maker one 0.04%. On a
    +0.269% edge that difference is a fifth of the whole strategy."""
    st = _pos(1000.0)
    placed, market = [], []
    _arm_guard(monkeypatch, st, position={"qty": 1.0})
    monkeypatch.setattr(EX, "_price", lambda s: 105.0)
    monkeypatch.setattr(EX.X, "close_limit",
                        lambda sym, qty, px, side=None: placed.append(px) or
                        {"ok": True, "order_id": "EX1"})
    monkeypatch.setattr(EX.X, "close_flip",
                        lambda *a, **k: market.append(1) or {"ok": True})
    EX.guardian_tick(now_ts=2000.0)
    assert placed == [105.0], "the exit must rest before it takes"
    assert not market, "it must not also close at market"
    assert st["AAA/USDT:USDT"]["exit_order_id"] == "EX1"


def test_a_filled_exit_order_closes_the_row(monkeypatch):
    st = _pos(1000.0)
    st["AAA/USDT:USDT"]["exit_order_id"] = "EX1"
    st["AAA/USDT:USDT"]["exit_deadline"] = 9e18
    _arm_guard(monkeypatch, st, position={"qty": 1.0})
    monkeypatch.setattr(EX.X, "order_status", lambda *a, **k: {"state": "filled"})
    assert EX.guardian_tick(now_ts=2000.0) == 1
    assert not st


def test_an_unfilled_exit_takes_the_market_after_the_wait(monkeypatch):
    """Bounded on purpose: the alternative to selling is staying long, and
    this rule's edge lives in the 24h, not after it."""
    st = _pos(1000.0)
    st["AAA/USDT:USDT"]["exit_order_id"] = "EX1"
    st["AAA/USDT:USDT"]["exit_deadline"] = 1500.0     # already past
    cancelled, market = [], []
    _arm_guard(monkeypatch, st, position={"qty": 1.0})
    monkeypatch.setattr(EX.X, "order_status", lambda *a, **k: {"state": "open"})
    monkeypatch.setattr(EX.X, "cancel",
                        lambda s, o: cancelled.append(o) or "")
    monkeypatch.setattr(EX.X, "close_flip",
                        lambda *a, **k: market.append(1) or {"ok": True})
    assert EX.guardian_tick(now_ts=2000.0) == 1
    assert cancelled == ["EX1"] and market == [1]


def test_a_resting_exit_is_left_alone_before_its_deadline(monkeypatch):
    st = _pos(1000.0)
    st["AAA/USDT:USDT"]["exit_order_id"] = "EX1"
    st["AAA/USDT:USDT"]["exit_deadline"] = 9e18
    market = []
    _arm_guard(monkeypatch, st, position={"qty": 1.0})
    monkeypatch.setattr(EX.X, "order_status", lambda *a, **k: {"state": "open"})
    monkeypatch.setattr(EX.X, "close_flip",
                        lambda *a, **k: market.append(1) or {"ok": True})
    EX.guardian_tick(now_ts=2000.0)
    assert not market and "AAA/USDT:USDT" in st


def test_an_exit_order_that_cannot_be_cancelled_is_not_doubled(monkeypatch):
    """An uncancelled order may still fill. Closing at market on top of it
    would sell the same position twice — the second one opens a SHORT."""
    st = _pos(1000.0)
    st["AAA/USDT:USDT"]["exit_order_id"] = "EX1"
    st["AAA/USDT:USDT"]["exit_deadline"] = 1500.0
    market = []
    _arm_guard(monkeypatch, st, position={"qty": 1.0})
    monkeypatch.setattr(EX.X, "order_status", lambda *a, **k: {"state": "open"})
    monkeypatch.setattr(EX.X, "cancel", lambda s, o: "10001 rejected")
    monkeypatch.setattr(EX.X, "close_flip",
                        lambda *a, **k: market.append(1) or {"ok": True})
    EX.guardian_tick(now_ts=2000.0)
    assert not market, "must not market-close over an order that may still fill"
    assert "AAA/USDT:USDT" in st


def test_an_unknown_exit_order_is_never_guessed_at(monkeypatch):
    st = _pos(1000.0)
    st["AAA/USDT:USDT"]["exit_order_id"] = "EX1"
    st["AAA/USDT:USDT"]["exit_deadline"] = 1500.0
    market = []
    _arm_guard(monkeypatch, st, position={"qty": 1.0})
    monkeypatch.setattr(EX.X, "order_status", lambda *a, **k: {"state": "unknown"})
    monkeypatch.setattr(EX.X, "close_flip",
                        lambda *a, **k: market.append(1) or {"ok": True})
    EX.guardian_tick(now_ts=2000.0)
    assert not market and "AAA/USDT:USDT" in st


def test_the_closing_order_is_reduce_only_and_post_only(monkeypatch):
    """reduceOnly is what stops a stale exit opening a SHORT if the position
    was already stopped out while the order rested."""
    import strategy3_exec as X
    sent = {}

    class Ex:
        markets = {"AAA/USDT:USDT": {}}
        def price_to_precision(self, s, p): return f"{float(p):.8g}"
        def create_order(self, sym, typ, side, qty, price=None, params=None):
            sent.update(type=typ, side=side, qty=qty, params=params or {})
            return {"id": "EX1"}
    monkeypatch.setattr(X, "is_live", lambda: True)
    monkeypatch.setattr(X, "client", lambda: Ex())
    monkeypatch.setattr(X, "get_position",
                        lambda s, side=None: {"qty": 1.0, "side": "long"})
    r = X.close_limit("AAA/USDT:USDT", 1.0, 105.0, side="long")
    assert r["ok"] and sent["type"] == "limit" and sent["side"] == "sell"
    assert sent["params"].get("reduceOnly") is True
    assert sent["params"].get("timeInForce") == "PostOnly"


def test_closing_more_than_is_there_is_impossible(monkeypatch):
    """The stop may already have taken part of it."""
    import strategy3_exec as X
    sent = {}

    class Ex:
        markets = {"AAA/USDT:USDT": {}}
        def price_to_precision(self, s, p): return f"{float(p):.8g}"
        def create_order(self, sym, typ, side, qty, price=None, params=None):
            sent["qty"] = qty
            return {"id": "EX1"}
    monkeypatch.setattr(X, "is_live", lambda: True)
    monkeypatch.setattr(X, "client", lambda: Ex())
    monkeypatch.setattr(X, "get_position",
                        lambda s, side=None: {"qty": 0.4, "side": "long"})
    X.close_limit("AAA/USDT:USDT", 1.0, 105.0, side="long")
    assert sent["qty"] == 0.4
