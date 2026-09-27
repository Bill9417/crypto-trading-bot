"""📈 S9 趨勢突破 — the rule, its record, and the things it must never do."""
import importlib
import inspect
import math
import os
import random
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import strategy9 as S9  # noqa: E402


def _bars(closes, t0=1_700_000_000_000):
    return [[t0 + i * 86_400_000, c, c * 1.01, c * 0.99, c, 1.0] for i, c in enumerate(closes)]


def _walk(seed, n=600, drift=0.001, vol=0.035):
    random.seed(seed)
    px, out = 100.0, []
    for _ in range(n):
        px *= math.exp(random.gauss(drift, vol))
        out.append(px)
    return out


def _lab_states(c, n_in=55, n_out=20):
    """The backtest's state machine (labs/search_20260927_perp.py, mode L)."""
    s, st = [0] * len(c), 0
    for i in range(n_in, len(c)):
        if st == 1 and c[i] < min(c[i - n_out:i]):
            st = 0
        if st == 0 and c[i] > max(c[i - n_in:i]):
            st = 1
        s[i] = st
    return s


# ── the rule is the backtest's rule ─────────────────────────────────────────

def test_signal_and_exit_reproduce_the_backtest_state_machine():
    """Walking signal()/should_exit() day by day must give the SAME holdings
    as the lab — otherwise the forward record checks a different rule."""
    for seed in range(12):
        c = _walk(seed)
        daily = _bars(c)
        lab = _lab_states(c)
        on, got = False, []
        for i in range(len(c)):
            d = daily[:i + 1]
            if on and S9.should_exit(d, 0):
                on = False
            if not on and S9.signal(d):
                on = True
            got.append(1 if on else 0)
        assert got[S9.MIN_BARS:] == lab[S9.MIN_BARS:], f"seed {seed} diverged"


def test_replay_agrees_with_the_walk():
    for seed in range(8):
        c = _walk(seed)
        daily = _bars(c)
        lab = _lab_states(c)
        assert S9.replay(daily)["long"] == bool(lab[-1])


def test_a_new_high_inside_a_held_trend_is_not_a_new_trade():
    """The backtest enters once per trend; the book must too."""
    c = [100.0] * 60 + [101.0, 102.0, 103.0]          # breakout, then higher highs
    assert S9.signal(_bars(c[:61]))                   # the breakout bar fires
    assert S9.signal(_bars(c[:62])) == {}             # already long: no new row
    assert S9.signal(_bars(c)) == {}


def test_the_exit_has_no_time_cap():
    """A trend is held while it lasts — a cap would cut exactly the 3 trades
    that carried 60% of the gains."""
    c = [100 + i for i in range(400)]                 # a trend that never breaks
    assert S9.should_exit(_bars(c), 350) == ""


def test_signal_needs_a_close_strictly_above_the_prior_high():
    c = [100.0] * 60 + [100.0]
    assert S9.signal(_bars(c)) == {}
    c[-1] = 100.01
    sig = S9.signal(_bars(c))
    assert sig and sig["side"] == "long" and sig["high_in"] == 100.0


# ── sizing ───────────────────────────────────────────────────────────────────

def test_size_is_the_vol_target_over_realised_vol_clipped():
    calm = [100 * (1.0002 ** i) for i in range(80)]             # ~0 vol → cap
    assert S9.size_for(calm) == S9.MAX_LEV
    wild = _walk(3, n=80, vol=0.25)                             # huge vol → floor
    assert S9.size_for(wild) == S9.MIN_LEV
    mid = _walk(5, n=80, vol=0.04)
    v = S9.realised_vol(mid)
    assert S9.size_for(mid) == round(min(S9.MAX_LEV, max(S9.MIN_LEV, S9.VOL_TARGET / v)), 2)


def test_unknown_vol_is_one_x_not_a_guess():
    assert S9.size_for([100.0, 101.0]) == 1.0


# ── universe: two coins, never a ranking ────────────────────────────────────

def test_the_universe_is_btc_and_eth_confirmed_on_the_venue():
    import strategy9_scan as S9S

    class C:
        markets = {"BTC/USDT:USDT": {"swap": True, "active": True},
                   "ETH/USDT:USDT": {"swap": True, "active": True},
                   "PEPE/USDT:USDT": {"swap": True, "active": True}}

    S9S._SWEEP._universe = {"ts": 0.0, "syms": []}
    assert S9S._SWEEP.universe(C()) == ["BTC/USDT:USDT", "ETH/USDT:USDT"]
    S9S._SWEEP._universe = {"ts": 0.0, "syms": []}


# ── paper only, structurally ─────────────────────────────────────────────────

def test_there_is_no_executor_to_reach():
    with pytest.raises(ImportError):
        importlib.import_module("strategy9_exec")
    for mod in ("strategy9.py", "strategy9_scan.py", "strategy9_outcomes.py"):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), mod),
                   encoding="utf-8").read()
        # nothing that places an order, and no executor import of any kind
        # (strategy3_exec is imported for its read-only client() alone)
        for bad in ("create_order", "create_market", "place_order", "consider(",
                    "import strategy9_exec", "from strategy9_exec"):
            assert bad not in src, f"{mod} contains {bad!r}"
        for imp in re.findall(r"import (\w+_exec)", src):
            assert imp == "strategy3_exec", f"{mod} imports executor {imp}"


def test_the_callback_only_sends_a_message(monkeypatch):
    import strategy9_scan as S9S
    import telegram_utils
    sent = []
    monkeypatch.setattr(telegram_utils, "send_message",
                        lambda msg, **kw: sent.append((msg, kw)) or True)
    sig = {"close": 90.0, "high_in": 88.0, "low_out": 80.0, "size": 1.5, "ts": 1}
    S9S._alert_only(sig, "BTC", "BTC/USDT:USDT")
    assert len(sent) == 1 and sent[0][1].get("channel") == "trades"
    assert "紙上" in sent[0][0] and "20 日低點" in sent[0][0]
    assert inspect.getsource(S9S._alert_only).count("send_message") == 1


# ── the record: funding is charged, exits alert once ────────────────────────

class _FundingClient:
    def __init__(self, rate=0.0001, fail=False):
        self.rate, self.fail = rate, fail

    def fetch_funding_rate_history(self, sym, limit=200, params=None):
        if self.fail:
            raise RuntimeError("down")
        until = params["endTime"]
        return [{"timestamp": until - k * 8 * 3600 * 1000, "fundingRate": self.rate}
                for k in range(limit)]


def _closed_row():
    t0 = 1_780_000_000.0
    return {"key": "s9|BTC|1", "ticker": "BTC", "symbol": "BTC/USDT:USDT",
            "entry": 100.0, "entry_ts": t0, "exit_price": 110.0,
            "exit_ts": t0 + 10 * 86400, "gross_pct": 10.0, "cost_pct": 0.21,
            "net_pct": 9.79, "held_days": 10, "size": 1.5,
            "exit_reason": "收盤跌破 20 日低點"}


def test_funding_is_charged_on_closed_rows():
    import strategy9_outcomes as S9O
    store = {"rows": [_closed_row()]}
    assert S9O.apply_funding(store, _FundingClient(rate=0.0001)) == 1
    r = store["rows"][0]
    assert r["funding_pct"] == pytest.approx(30 * 0.01, abs=1e-6)      # 30 prints × 0.01%
    assert r["net_pct"] == pytest.approx(10.0 - 0.21 - 0.30, abs=1e-6)


def test_a_failed_funding_fetch_is_retried_not_zeroed():
    import strategy9_outcomes as S9O
    store = {"rows": [_closed_row()]}
    assert S9O.apply_funding(store, _FundingClient(fail=True)) == 0
    assert store["rows"][0].get("funding_pct") is None
    assert store["rows"][0]["net_pct"] == 9.79                     # untouched, not a guess
    assert S9O.apply_funding(store, _FundingClient()) == 1


def test_an_exit_alerts_exactly_once(monkeypatch):
    import strategy9_outcomes as S9O
    import telegram_utils
    sent = []
    monkeypatch.setattr(telegram_utils, "send_message",
                        lambda msg, **kw: sent.append(msg) or True)
    S9O.save({"rows": [_closed_row()], "settled_ts": 9e12})
    monkeypatch.setattr(S9O._BOOK, "tick", lambda c=None, n=None: {"settled": 0, "open": 0})
    fc = _FundingClient()
    S9O.tick(fc)
    S9O.tick(fc)
    assert len(sent) == 1 and "出場" in sent[0]
    assert S9O.load()["rows"][0]["alerted"] is True


def test_the_forward_record_lists_s9_first():
    import forward_record
    assert forward_record.ENGINES[0][0] == "s9"
    assert forward_record.ENGINES[0][3] == "strategy9_outcomes"


def test_the_scanner_ticks_both_halves():
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "strategy2_scanner.py"), encoding="utf-8").read()
    assert "strategy9_scan.tick()" in src and "strategy9_outcomes.tick()" in src
