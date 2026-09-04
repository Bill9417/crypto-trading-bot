"""S6 美股回檔 — the detector, the venue guard, and the money path.

The parity test is the point of the file: the +0.413% on the card was produced
by labs/us_lab.py's numpy indicators, and the trades come from strategy6.py's
list ones. This repo has shipped a "mirror" that was not one twice.
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "labs"))
import strategy6 as S6
import strategy6_exec as S6X
import strategy6_outcomes as S6O
import strategy6_scan as S6S

DAY = 86400


def bars(closes, start=1_600_000_000):
    return [(start + i * DAY, c, c * 1.01, c * 0.99, c, 1e6)
            for i, c in enumerate(closes)]


# ── the detector ────────────────────────────────────────────────────────────
def test_fires_on_an_oversold_dip_inside_an_uptrend():
    up = [100 + i * 0.4 for i in range(260)]
    dip = [up[-1] * (1 - 0.02 * i) for i in range(1, 4)]
    sig = S6.signal(bars(up + dip))
    assert sig, "a sharp dip in a clean uptrend must fire"
    assert sig["rsi"] < S6.RSI_MAX and sig["close"] > sig["sma200"]


def test_does_not_fire_below_the_200_day():
    """The trend half is load-bearing: it is what separates a dip that
    recovers from a decline that continues."""
    down = [200 - i * 0.4 for i in range(260)]
    dip = [down[-1] * (1 - 0.02 * i) for i in range(1, 4)]
    assert S6.signal(bars(down + dip)) == {}


def test_does_not_fire_without_the_dip():
    up = [100 + i * 0.4 for i in range(264)]
    assert S6.signal(bars(up)) == {}


def test_refuses_a_short_history():
    """Fewer bars than the 200-day SMA needs is missing data, not a signal."""
    up = [100 + i * 0.4 for i in range(S6.MIN_BARS - 20)]
    assert S6.signal(bars(up)) == {}


def test_indicators_match_the_lab_that_measured_them():
    """If these drift, the card's +0.413% describes a rule nobody is running."""
    np = pytest.importorskip("numpy")
    import us_lab as LAB
    rng = np.random.default_rng(60)
    closes = list(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.015, 400))))
    arr = np.array(closes, dtype=float)
    assert S6.rsi(closes, 2) == pytest.approx(float(LAB.rsi(arr, 2)[-1]), rel=1e-9)
    assert S6.sma(closes, 200) == pytest.approx(float(LAB.sma(arr, 200)[-1]), rel=1e-9)


def test_the_shipped_rule_is_the_measured_one():
    assert (S6.RSI_LEN, S6.RSI_MAX, S6.SMA_TREND, S6.SMA_EXIT) == (2, 10, 200, 5)


# ── the exit ────────────────────────────────────────────────────────────────
def test_it_exits_when_price_closes_above_the_5_day():
    up = [100 + i * 0.4 for i in range(260)]
    assert S6.should_exit(bars(up), held_days=1)


def test_it_holds_while_still_below_the_5_day():
    falling = [100 - i * 0.5 for i in range(260)]
    assert S6.should_exit(bars(falling), held_days=1) == ""


def test_the_hard_cap_ends_it_regardless():
    falling = [100 - i * 0.5 for i in range(260)]
    assert S6.should_exit(bars(falling), held_days=S6.MAX_HOLD_DAYS)


# ── the venue guard ─────────────────────────────────────────────────────────
def test_a_signal_the_perp_disagrees_with_is_refused(monkeypatch):
    """A TICKER IS NOT AN ASSET ID. Bybit lists SKHYNIX, SAMSUNG, DRAM —
    names whose Yahoo ticker is absent or a different company. Sizing off the
    wrong one once asked for 344x the intended notional."""
    monkeypatch.setattr(S6X, "LIVE", True)
    import config
    monkeypatch.setattr(config, "LIVE_TRADING", True)
    monkeypatch.setattr(S6X.X, "keys_present", lambda: True)

    class C:
        markets = {"AAA/USDT:USDT": {}}
    monkeypatch.setattr(S6X.X, "client", lambda: C())
    monkeypatch.setattr(S6X, "_load", lambda: {})
    monkeypatch.setattr(S6X, "_tg", lambda *a, **k: None)
    monkeypatch.setattr(S6X.X, "get_position", lambda s, side=None: None)
    monkeypatch.setattr(S6X, "_price", lambda s: 500.0)      # perp
    sig = {"close": 100.0, "rsi": 5.0, "ts": 1}              # US close
    assert S6X.consider(sig, "AAA", "AAA/USDT:USDT")["reason"] == "price divergence"


def test_the_universe_drops_names_yahoo_cannot_price(monkeypatch):
    import us_stocks as US
    monkeypatch.setattr(S6S, "PACE_SEC", 0)
    monkeypatch.setattr(S6S, "MAX_NAMES", 5)
    S6S._UNIVERSE["ts"] = 0

    class C:
        markets = {"GOOD/USDT:USDT": {"swap": True, "active": True,
                                      "linear": True, "info": {"symbolType": "stock"}},
                   "FAKE/USDT:USDT": {"swap": True, "active": True,
                                      "linear": True, "info": {"symbolType": "stock"}}}
        def load_markets(self): return self.markets
        def fetch_tickers(self):
            return {"GOOD/USDT:USDT": {"quoteVolume": 1e6, "last": 100.0},
                    "FAKE/USDT:USDT": {"quoteVolume": 9e6, "last": 100.0}}

    def fake_daily(t, rng="5d"):
        if t == "GOOD":
            return [(1, 0, 0, 0, 101.0, 0)]
        raise RuntimeError("no such ticker")
    monkeypatch.setattr(US, "_yahoo_daily", fake_daily)
    names = [b for b, _s in S6S.universe(C())]
    assert names == ["GOOD"], f"got {names} — a name with no US data must drop"


def test_a_perp_far_from_its_us_close_is_dropped_from_the_universe(monkeypatch):
    import us_stocks as US
    monkeypatch.setattr(S6S, "PACE_SEC", 0)
    S6S._UNIVERSE["ts"] = 0

    class C:
        markets = {"AAA/USDT:USDT": {"swap": True, "active": True,
                                     "linear": True, "info": {"symbolType": "stock"}}}
        def load_markets(self): return self.markets
        def fetch_tickers(self):
            return {"AAA/USDT:USDT": {"quoteVolume": 1e6, "last": 100.0}}
    monkeypatch.setattr(US, "_yahoo_daily",
                        lambda t, rng="5d": [(1, 0, 0, 0, 300.0, 0)])
    assert S6S.universe(C()) == [], "3x apart is not the same asset"


# ── it is a daily rule ──────────────────────────────────────────────────────
def test_it_scans_once_per_us_trading_day_after_the_close():
    import datetime as dt
    from zoneinfo import ZoneInfo
    et = ZoneInfo("America/New_York")
    mid = dt.datetime(2026, 8, 25, 12, 0, tzinfo=et).timestamp()   # Tue midday
    aft = dt.datetime(2026, 8, 25, 18, 0, tzinfo=et).timestamp()   # Tue evening
    sat = dt.datetime(2026, 8, 29, 18, 0, tzinfo=et).timestamp()   # Saturday
    assert S6S.is_due({}, mid) is False, "the session has not closed"
    assert S6S.is_due({}, aft) is True
    assert S6S.is_due({"last_day": "2026-08-25"}, aft) is False
    assert S6S.is_due({}, sat) is False, "no US session at the weekend"


def test_the_forming_session_is_dropped(monkeypatch):
    """Yahoo's last row is TODAY while the market is open. Reading it would
    evaluate a bar that has not closed — the paper tracker's old bug."""
    import datetime as dt
    from zoneinfo import ZoneInfo
    import us_stocks as US
    et = ZoneInfo("America/New_York")
    now = dt.datetime(2026, 8, 25, 12, 0, tzinfo=et).timestamp()
    rows = [(now - DAY, 0, 0, 0, 1.0, 0), (now, 0, 0, 0, 2.0, 0)]
    monkeypatch.setattr(US, "_yahoo_daily", lambda t, rng=None: rows)
    got = S6S._closed_daily("AAA", now)
    assert len(got) == 1, "today's unfinished bar must be dropped"


# ── the book ────────────────────────────────────────────────────────────────
def test_the_signal_close_is_not_stored_as_the_entry():
    """The rule enters at the NEXT session's close, so calling the signal
    price the entry flatters every trade by a day's move."""
    st = {"rows": [], "since": None}
    assert S6O.note({"close": 100.0, "ts": 1, "rsi": 5.0}, "AAA", store=st)
    r = st["rows"][0]
    assert r["signal_close"] == 100.0 and r["entry"] is None


def test_a_trade_settles_only_after_it_opened():
    st = {"rows": [], "since": None}
    S6O.note({"close": 100.0, "ts": 1, "rsi": 5.0}, "AAA", store=st)
    k = st["rows"][0]["key"]
    assert not S6O.close_at(st, k, 110.0, 2.0, "x", 1), "cannot close what never opened"
    assert S6O.open_at(st, k, 101.0, 1.5)
    assert S6O.close_at(st, k, 106.05, 5.0, "5SMA", 3)
    r = st["rows"][0]
    assert r["gross_pct"] == pytest.approx(5.0, abs=0.01)
    assert r["net_pct"] == pytest.approx(5.0 - S6O.COST_PCT, abs=0.01)


def test_stats_report_the_median_beside_the_mean():
    st = {"rows": [], "since": None}
    for i, g in enumerate([1.0, 1.2, 0.8, 1.1, -6.0]):
        st["rows"].append({"key": f"k{i}", "ticker": "A", "entry": 100.0,
                           "gross_pct": g, "cost_pct": 0.0, "net_pct": g,
                           "exit_price": 1.0, "held_days": 3, "fired_ts": i})
    s = S6O.stats(st)
    assert s["n"] == 5 and s["median"] > 0 > s["mean"]


def test_an_empty_book_reports_nothing_not_zero():
    s = S6O.stats({"rows": [], "since": None})
    assert s["n"] == 0 and s["mean"] is None


# ── the money path ──────────────────────────────────────────────────────────
def test_paper_until_asked():
    assert S6X.LIVE is False or os.getenv("S6_LIVE"), "S6_LIVE must be opt-in"


def test_the_entry_is_a_resting_limit(monkeypatch):
    """The binding constraint: at taker fees plus thin-book slippage the edge
    is GONE (-0.067%). This is a limit-order rule or it is not a rule."""
    import inspect
    src = inspect.getsource(S6X.consider)
    assert "open_limit" in src and "open_flip" not in src


def test_only_the_exec_module_can_trade():
    import pathlib
    for name in ("strategy6.py", "strategy6_outcomes.py", "strategy6_scan.py"):
        src = pathlib.Path(__file__).parent.parent.joinpath(name).read_text()
        for b in ("create_order", "open_flip", "open_limit", "close_flip",
                  "set_leverage"):
            assert b not in src, f"{name} must not call {b}"


# ── the guardian: S6 shipped without one for a day ──────────────────────────
def _g_arm(monkeypatch, state, position=None, status="open", closed=None):
    import config
    monkeypatch.setattr(S6X, "LIVE", True)
    monkeypatch.setattr(config, "LIVE_TRADING", True)
    monkeypatch.setattr(S6X.X, "keys_present", lambda: True)
    monkeypatch.setattr(S6X.X, "is_live", lambda: True)
    monkeypatch.setattr(S6X, "_load", lambda: state)
    monkeypatch.setattr(S6X, "_save", lambda s: None)
    monkeypatch.setattr(S6X, "_tg", lambda *a, **k: None)
    monkeypatch.setattr(S6X.X, "order_status", lambda *a, **k: {"state": status})
    monkeypatch.setattr(S6X.X, "get_position", lambda s, side=None: position)
    got = []
    monkeypatch.setattr(S6X.X, "close_flip",
                        lambda sym, qty=None, side=None: got.append(sym) or
                        (closed if closed is not None else {"ok": True}))
    import strategy6_outcomes as S6O
    monkeypatch.setattr(S6O, "load", lambda: {"rows": [], "since": None})
    monkeypatch.setattr(S6O, "save", lambda s: None)
    return got


def _pend(**kw):
    r = {"status": "pending", "order_id": "O1", "ticker": "AAA", "side": "long",
         "qty": 1.0, "entry": 100.0, "sl": 88.0, "expires_ts": 9e18, "key": "k1"}
    r.update(kw)
    return {"AAA/USDT:USDT": r}


def test_a_filled_order_is_promoted_not_left_pending(monkeypatch):
    """THE BUG THAT SHIPPED. consider() opened positions and nothing ever
    promoted them, so the 5-day-SMA exit — which IS the rule — never ran on a
    single trade. SNDK and AMAT sat filled and marked 'pending'."""
    st = _pend()
    _g_arm(monkeypatch, st, position={"qty": 1.0, "entry": 101.0}, status="filled")
    assert S6X.guardian_tick(now_ts=1000.0) == 1
    row = st["AAA/USDT:USDT"]
    assert row["status"] == "open" and row["entry"] == 101.0


def test_a_dead_order_releases_its_slot(monkeypatch):
    """INTC's order was gone while its row still held a slot."""
    st = _pend()
    _g_arm(monkeypatch, st, status="gone")
    assert S6X.guardian_tick(now_ts=1000.0) == 1
    assert not st


def test_an_unknown_order_is_never_guessed_at(monkeypatch):
    st = _pend()
    _g_arm(monkeypatch, st, status="unknown")
    assert S6X.guardian_tick(now_ts=1000.0) == 0
    assert "AAA/USDT:USDT" in st


def test_the_exit_runs_on_a_close_above_the_5_day(monkeypatch):
    """This is the whole rule. Without it a position has only its -12%
    catastrophe stop."""
    import datetime as dt
    from zoneinfo import ZoneInfo
    now = dt.datetime(2026, 8, 26, 18, 0,
                      tzinfo=ZoneInfo("America/New_York")).timestamp()
    st = {"AAA/USDT:USDT": {"status": "open", "ticker": "AAA", "qty": 1.0,
                            "entry": 100.0, "opened_ts": now - 3 * 86400,
                            "key": "k1"}}
    got = _g_arm(monkeypatch, st, position={"qty": 1.0})
    import strategy6_scan as S6S
    rising = [(now - (30 - i) * 86400, 0, 0, 0, 100 + i, 0) for i in range(30)]
    monkeypatch.setattr(S6S, "_closed_daily", lambda t, n: rising)
    assert S6X.guardian_tick(now_ts=now) == 1
    assert got == ["AAA/USDT:USDT"] and not st


def test_the_guardian_holds_while_still_below_the_5_day(monkeypatch):
    import datetime as dt
    from zoneinfo import ZoneInfo
    now = dt.datetime(2026, 8, 26, 18, 0,
                      tzinfo=ZoneInfo("America/New_York")).timestamp()
    st = {"AAA/USDT:USDT": {"status": "open", "ticker": "AAA", "qty": 1.0,
                            "entry": 100.0, "opened_ts": now - 86400, "key": "k1"}}
    got = _g_arm(monkeypatch, st, position={"qty": 1.0})
    import strategy6_scan as S6S
    falling = [(now - (30 - i) * 86400, 0, 0, 0, 100 - i, 0) for i in range(30)]
    monkeypatch.setattr(S6S, "_closed_daily", lambda t, n: falling)
    assert S6X.guardian_tick(now_ts=now) == 0
    assert not got and "AAA/USDT:USDT" in st


def test_the_exit_is_checked_once_a_session_not_every_sweep(monkeypatch):
    """A close can only be read after the session closes, and checking every
    15 minutes would also spend a Yahoo call per position per sweep."""
    import datetime as dt
    from zoneinfo import ZoneInfo
    et = ZoneInfo("America/New_York")
    mid = dt.datetime(2026, 8, 26, 12, 0, tzinfo=et).timestamp()
    aft = dt.datetime(2026, 8, 26, 18, 0, tzinfo=et).timestamp()
    sat = dt.datetime(2026, 8, 29, 18, 0, tzinfo=et).timestamp()
    assert S6X._exit_due({}, mid) is False
    assert S6X._exit_due({}, aft) is True
    assert S6X._exit_due({"last_check": "2026-08-26"}, aft) is False
    assert S6X._exit_due({}, sat) is False


def test_a_failed_close_keeps_the_row(monkeypatch):
    import datetime as dt
    from zoneinfo import ZoneInfo
    now = dt.datetime(2026, 8, 26, 18, 0,
                      tzinfo=ZoneInfo("America/New_York")).timestamp()
    st = {"AAA/USDT:USDT": {"status": "open", "ticker": "AAA", "qty": 1.0,
                            "entry": 100.0, "opened_ts": now - 3 * 86400,
                            "key": "k1"}}
    _g_arm(monkeypatch, st, position={"qty": 1.0},
           closed={"ok": False, "error": "10001"})
    import strategy6_scan as S6S
    rising = [(now - (30 - i) * 86400, 0, 0, 0, 100 + i, 0) for i in range(30)]
    monkeypatch.setattr(S6S, "_closed_daily", lambda t, n: rising)
    S6X.guardian_tick(now_ts=now)
    assert "AAA/USDT:USDT" in st, "a close that failed must be retried"


def test_a_vanished_position_releases_its_slot(monkeypatch):
    st = {"AAA/USDT:USDT": {"status": "open", "ticker": "AAA", "qty": 1.0,
                            "entry": 100.0, "opened_ts": 0, "key": "k1"}}
    _g_arm(monkeypatch, st, position=None)
    assert S6X.guardian_tick(now_ts=1000.0) == 1
    assert not st


def test_the_scanner_actually_calls_the_guardian():
    """The exit existing is not enough — it has to be driven. S6 had a scan
    hook and no guardian hook for a day."""
    import pathlib
    src = pathlib.Path(__file__).parent.parent.joinpath("strategy2_scanner.py").read_text()
    assert "strategy6_exec.guardian_tick()" in src


def test_the_ledger_knows_the_engines_that_trade():
    """S5 and S6 opened real positions while strategy_ledger only knew
    ("S1","S3","S4","ZONE"), so every one of their trades was logged as an
    unknown strategy and the per-strategy report could not see them."""
    import strategy_ledger as L
    assert "S5" in L.STRATEGIES and "S6" in L.STRATEGIES


def test_s6_records_who_opened_the_position():
    import inspect
    assert 'record_open("S6"' in inspect.getsource(S6X.consider)


# ── the day is only "done" once the data for it exists ──────────────────────

def _et(y, m, d, h):
    import datetime
    from zoneinfo import ZoneInfo
    return datetime.datetime(y, m, d, h, tzinfo=ZoneInfo("America/New_York")).timestamp()


def test_a_late_yahoo_bar_does_not_close_the_day_out(monkeypatch, tmp_path):
    """Yahoo publishes the settled daily bar well after the 16:00 bell — for
    2026-09-03 it was still absent at 17:04 ET and present by 22:50. tick()
    used to stamp last_day unconditionally and is_due() then refuses to run
    again that ET day, so a late publish made S6 score YESTERDAY's close and
    decline to look again. A daily rule silently one session behind, with
    nothing in the log to say so.
    """
    import strategy6_scan as SC

    monkeypatch.setattr(SC, "STATE_FILE", str(tmp_path / "s6_state.json"))
    monkeypatch.setattr(SC, "sweep",
                        lambda c, n: {"scanned": 5, "fired": 0, "errors": 0,
                                      "held": 0, "bar_day": "2026-09-02"})
    out = SC.tick(now_ts=_et(2026, 9, 3, 18))
    assert out.get("retry") is True, "a stale session was accepted as today's"
    assert not os.path.exists(SC.STATE_FILE) or \
        json.load(open(SC.STATE_FILE))["last_day"] != "2026-09-03", \
        "the day was closed out on yesterday's bar"


def test_the_day_closes_once_todays_bar_arrives(monkeypatch, tmp_path):
    import strategy6_scan as SC

    monkeypatch.setattr(SC, "STATE_FILE", str(tmp_path / "s6_state.json"))
    monkeypatch.setattr(SC, "sweep",
                        lambda c, n: {"scanned": 5, "fired": 1, "errors": 0,
                                      "held": 0, "bar_day": "2026-09-03"})
    out = SC.tick(now_ts=_et(2026, 9, 3, 18))
    assert not out.get("retry")
    assert json.load(open(SC.STATE_FILE))["last_day"] == "2026-09-03"


def test_a_holiday_does_not_retry_all_night(monkeypatch, tmp_path):
    """A US holiday never produces today's bar. Without a cutoff the sweep
    would re-scan 60 names every hour until midnight for nothing."""
    import strategy6_scan as SC

    monkeypatch.setattr(SC, "STATE_FILE", str(tmp_path / "s6_state.json"))
    monkeypatch.setattr(SC, "sweep",
                        lambda c, n: {"scanned": 5, "fired": 0, "errors": 0,
                                      "held": 0, "bar_day": "2026-09-02"})
    out = SC.tick(now_ts=_et(2026, 9, 3, SC.LATE_CUTOFF_ET))
    assert not out.get("retry"), "still retrying past the cutoff"
    assert json.load(open(SC.STATE_FILE))["last_day"] == "2026-09-03"


def test_the_sweep_reports_which_session_it_read(monkeypatch):
    """tick() cannot tell fresh from stale unless sweep() says which session
    the bars came from — and it must READ that from the bars, not merely
    declare the key. Grepping for the key name passes with the assignment
    deleted, because the initialiser still mentions it.
    """
    import strategy6_scan as SC

    # a bar dated 2026-09-02 in ET, whatever the machine's timezone is
    ts = _et(2026, 9, 2, 16)
    bars = [(ts, 1.0, 1.0, 1.0, 1.0, 1)] * 3

    monkeypatch.setattr(SC, "universe", lambda c=None: [("AAA", "AAA/USDT:USDT")])
    monkeypatch.setattr(SC, "_closed_daily", lambda t, n: bars)
    monkeypatch.setattr(SC, "PACE_SEC", 0)
    monkeypatch.setattr(S6, "signal", lambda d: {})
    monkeypatch.setattr(S6O, "load", lambda: {"rows": [], "since": None})

    out = SC.sweep(now_ts=_et(2026, 9, 3, 18))
    assert out["bar_day"] == "2026-09-02", (
        f"sweep reported {out.get('bar_day')!r} — it is not reading the "
        "session date off the bars it scored")
