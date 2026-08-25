"""🎯 The exchange must trigger on the series the record scores.

GRASS, 2026-08-24. The record read a TARGET, +1.744R. The account was stopped
out for -4.17 USDT. Neither was a bookkeeping error:

    Bybit last-price low   0.353400
    the stop               0.353385     missed by 0.004%

No candle series on either exchange ever showed a stop. Bybit triggers position
TP/SL on MARK PRICE by default, the mark reached the level, and the position
closed. All eleven live trades lost.

A ~1% stop is small enough that the mark/last spread decides the outcome, so
this is not a detail — it is the difference between a record that describes the
account and one that describes a trade nobody had.
"""
import os
import re

import pytest

import strategy3_exec as X

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _src(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


def test_the_trigger_basis_is_the_one_the_books_measure():
    assert X.TRIGGER_BY == "LastPrice"


def test_every_stop_that_is_placed_says_which_price_triggers_it():
    """Bybit's DEFAULT is MarkPrice, so an omitted slTriggerBy is not neutral —
    it silently picks the series the record does not score."""
    src = _src("strategy3_exec.py")
    stops = [m.start() for m in re.finditer(r'"stopLoss":', src)]
    assert stops, "no stop is placed anywhere — has the API moved?"
    for pos in stops:
        window = src[max(0, pos - 400):pos + 200]
        assert "slTriggerBy" in window, (
            f"a stopLoss near offset {pos} is placed without a trigger basis")


def test_every_target_says_which_price_triggers_it():
    src = _src("s1_bybit_mirror.py")
    tps = [m.start() for m in re.finditer(r'"takeProfit":', src)]
    assert tps, "no target is placed anywhere"
    for pos in tps:
        window = src[max(0, pos - 400):pos + 200]
        assert "tpTriggerBy" in window, (
            f"a takeProfit near offset {pos} is placed without a trigger basis")


def test_the_basis_is_one_name_not_a_literal_per_call_site():
    """Three call sites drifting apart is how the stop and the target end up
    triggering on different series."""
    for mod in ("strategy3_exec.py", "s1_bybit_mirror.py"):
        src = _src(mod)
        assert '"MarkPrice"' not in src, f"{mod} hardcodes a basis"
        for m in re.finditer(r'(sl|tp)TriggerBy"\s*:\s*([^,}\n]+)', src):
            val = m.group(2).strip()
            assert "TRIGGER_BY" in val, f"{mod} uses a literal: {val}"


def test_it_can_be_changed_without_editing_code():
    """Mark price is harder to push around on a thin book. If that trade-off
    ever needs reversing it must not need a patch."""
    assert 'os.getenv("BYBIT_TRIGGER_BY"' in _src("strategy3_exec.py")


# The shared openers. Each one attaches the stop to the entry, which is where
# the trigger basis is applied — an executor that calls anything else places a
# stop this file cannot vouch for.
OPENERS = ("open_flip", "open_limit")


@pytest.mark.parametrize("mod", ["zone_bybit_exec.py"])
def test_the_live_executor_places_its_stop_through_that_path(mod):
    """It must not grow its own order call and miss this.

    Named by BEHAVIOUR rather than by one function: this used to assert
    "X.open_flip(" literally, and pinning the name that way means the day the
    entry becomes a resting order the test fails for the wrong reason — it
    cannot tell "routed through a different shared opener" from "started
    placing raw orders", which are opposite outcomes.
    """
    src = _src(mod)
    used = [o for o in OPENERS if f"X.{o}(" in src]
    assert used, f"{mod} uses no shared opener — its stop basis is unchecked"
    assert "create_order" not in src, "the executor places orders directly now"
    # and every opener it uses really does apply the configured basis
    ex = _src("strategy3_exec.py")
    for name in used:
        i = ex.index(f"def {name}(")
        j = min((ex.index(f"\ndef {o}", i) for o in ("close_flip", "order_status")
                 if f"\ndef {o}" in ex[i:]), default=len(ex))
        assert "slTriggerBy" in ex[i:j] and "TRIGGER_BY" in ex[i:j], (
            f"{name} attaches no stop through the configured basis")
