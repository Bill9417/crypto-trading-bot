"""The daily sweep must make the executor question unskippable.

strategy8_scan.py was made by copying strategy7_scan.py, and it carried S7's
final line — `strategy7_exec.consider(sig, base, sym)` — verbatim. A paper
strategy's signals would have opened S7's positions on the real Bybit account.
No test could see it, because the call was correct code in the file it came
from and looked correct in the file it landed in.

So `on_fire` has NO DEFAULT. A new sweep either names a callback or passes
None, and there is no third option where the question goes unanswered.
"""
import pytest

import daily_sweep
import strategy7_scan as S7S
import strategy8_scan as S8S


class _Detector:
    TIMEFRAME = "1d"
    MIN_BARS = 100

    @staticmethod
    def signal(_daily):
        return {}


def _sweep(**kw):
    return daily_sweep.DailySweep(
        tag="t", detector=_Detector, book=None, state_file="/tmp/t.json", **kw)


def test_on_fire_has_no_default():
    """The argument the copy got wrong cannot be omitted."""
    with pytest.raises(TypeError):
        _sweep()
    assert _sweep(on_fire=None).on_fire is None


def test_the_paper_sweep_places_nothing():
    assert S8S._SWEEP.on_fire is None, "S8 is paper-only and must stay so"


def test_the_live_sweep_names_its_executor():
    """The mirror: S7 IS live-capable, and a refactor that quietly dropped its
    executor would stop it trading with no error anywhere."""
    assert S7S._SWEEP.on_fire is not None
    import inspect
    assert "strategy7_exec" in inspect.getsource(S7S._on_fire)


def test_the_two_sweeps_do_not_share_state_or_identity():
    assert S7S.STATE_FILE != S8S.STATE_FILE
    assert S7S._SWEEP.tag != S8S._SWEEP.tag
    assert S7S._SWEEP.book is not S8S._SWEEP.book
    assert S7S._SWEEP is not S8S._SWEEP


def test_candles_are_derived_from_each_detector_not_shared():
    """A warm-up raised in the rule and left stale in the fetch is how S2
    fired nothing for three days."""
    import strategy7
    import strategy8
    assert S7S.CANDLES >= strategy7.MIN_BARS
    assert S8S.CANDLES >= strategy8.MIN_BARS
    assert S7S.CANDLES != S8S.CANDLES, "these detectors need different history"


def test_today_is_never_evaluated():
    """Bybit's last daily row is TODAY and still moving. Reading it evaluates
    a bar that has not closed — the bug that booked the paper tracker zero
    trades in a week."""
    day = 86400000
    now = 1_800_000_000
    today = int(now * 1000) // day * day
    rows = [[today - 2 * day, 1, 1, 1, 1, 1],
            [today - day, 1, 1, 1, 1, 1],
            [today, 1, 1, 1, 1, 1]]

    class C:
        @staticmethod
        def fetch_ohlcv(*_a, **_k):
            return rows

    out = _sweep(on_fire=None).closed_daily(C, "X/USDT:USDT", now)
    assert [r[0] for r in out] == [today - 2 * day, today - day]


def test_due_once_per_utc_day_and_not_at_midnight():
    s = _sweep(on_fire=None)
    import datetime as dt
    noon = dt.datetime(2026, 8, 30, 12, tzinfo=dt.timezone.utc).timestamp()
    just_after_midnight = dt.datetime(2026, 8, 30, 0, 5,
                                      tzinfo=dt.timezone.utc).timestamp()
    assert s.is_due({}, noon) is True
    assert s.is_due({"last_day": "2026-08-30"}, noon) is False
    assert s.is_due({}, just_after_midnight) is False, \
        "the daily bar has not settled yet"


def test_the_universe_excludes_every_non_crypto_symbol_type():
    """symbolType must be FALSY, not merely not-stock. Bybit also lists
    commodities and index products, and an allow-by-exclusion list lets
    through every type nobody thought of."""
    mk = {
        "BTC/USDT:USDT": {"swap": 1, "quote": "USDT", "active": 1,
                          "linear": 1, "info": {}},
        "AAPL/USDT:USDT": {"swap": 1, "quote": "USDT", "active": 1,
                           "linear": 1, "info": {"symbolType": "stock"}},
        "XAU/USDT:USDT": {"swap": 1, "quote": "USDT", "active": 1,
                          "linear": 1, "info": {"symbolType": "commodity"}},
    }

    class C:
        markets = mk

        @staticmethod
        def fetch_tickers():
            return {k: {"quoteVolume": 1} for k in mk}

    got = _sweep(on_fire=None).universe(C)
    assert got == ["BTC/USDT:USDT"], got
