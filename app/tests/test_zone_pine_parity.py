"""📐 zones.py is a mirror of the owner's TradingView indicator.

The .pine is the specification and this test READS IT. Nothing is hand-carried
into a Python constant, because that is exactly how strategy2_meter drifted
from its own .pine — wrong weights and a missing factor, discovered only when
somebody compared the two by eye.

The first version of zones.py said, at the top of the file, that its rules had
been "read off a picture". That produced a detector sharing the indicator's
name and almost none of its rules: 3-bar pivots instead of 15, percentage boxes
instead of ATR ones, a plain anchor instead of a volume-weighted one, no role
flipping, no strength score, and a bounce that fired on a close INSIDE the zone
where the indicator fires on a close back outside it.
"""
import os
import re

import pytest

import zones


def _pine():
    if not os.path.exists(zones.PINE):
        pytest.fail(f"the indicator is missing: {zones.PINE}")
    with open(zones.PINE, encoding="utf-8") as f:
        return f.read()


def _input(src, name):
    """The default of `name = input.<type>(<default>, ...)` in the .pine."""
    m = re.search(rf"^\s*{re.escape(name)}\s*=\s*input\.\w+\(\s*([^,)]+)", src,
                  re.M)
    assert m, f"{name} is no longer an input in the .pine"
    return m.group(1).strip()


def test_the_indicator_is_where_zones_py_says_it_is():
    """Guards every other test here: a path that silently missed would make
    the parse return nothing and the comparisons vacuous."""
    src = _pine()
    assert "反應式支撐壓力區" in src
    assert len(src) > 4000


@pytest.mark.parametrize("pine_name,py_name,cast", [
    ("srLen", "SR_LEN", int),
    ("srHeightMult", "SR_HEIGHT_MULT", float),
    ("srMergeMult", "SR_MERGE_MULT", float),
    ("srMaxZones", "SR_MAX_ZONES", int),
    ("srDecayBars", "SR_DECAY_BARS", int),
    ("srMaxBreaks", "SR_MAX_BREAKS", int),
    ("sigMinStr", "SIG_MIN_STR", int),
    ("sigCooldown", "SIG_COOLDOWN", int),
])
def test_every_numeric_setting_matches_the_indicator(pine_name, py_name, cast):
    got = getattr(zones, py_name)
    want = cast(_input(_pine(), pine_name))
    assert got == want, f"{py_name}={got} but the .pine ships {pine_name}={want}"


@pytest.mark.parametrize("pine_name,py_name", [
    ("useTrend", "USE_TREND"),
    ("useCandle", "USE_CANDLE"),
    ("useVolume", "USE_VOLUME"),
])
def test_every_filter_defaults_the_way_the_indicator_does(pine_name, py_name):
    want = _input(_pine(), pine_name) == "true"
    assert getattr(zones, py_name) is want


def test_the_series_lengths_are_the_ones_the_indicator_hardcodes():
    """ATR50, EMA200, volume SMA20 are not inputs in the .pine — they are
    written into it, so they are written here and checked against it."""
    src = _pine()
    assert "ta.atr(50)" in src and zones.ATR_LEN == 50
    assert "ta.ema(close, 200)" in src and zones.EMA_TREND == 200
    assert "ta.sma(volume, 20)" in src and zones.VOL_SMA_LEN == 20


def test_strength_is_scored_the_way_the_indicator_scores_it():
    src = _pine()
    assert "z.pivots * 2 + z.touches" in src
    z = {"pivots": 3, "touches": 4}
    assert zones.strength(z) == 3 * 2 + 4


def test_the_trend_filter_is_on_bounces_only_as_in_the_indicator():
    """breakUpSig carries no useTrend term. Applying it to breakouts too would
    be a stricter detector than the chart draws — and a difference invisible
    from the card, which is the kind that survives for months."""
    src = _pine()
    bounce = re.search(r"^longBounce\s*=.*$", src, re.M).group(0)
    brk = re.search(r"^breakUpSig\s*=.*$", src, re.M).group(0)
    assert "useTrend" in bounce and "useTrend" not in brk


def test_the_break_and_touch_conditions_are_the_indicator_s():
    """The two events the whole engine turns on. A touch requires the close to
    land back OUTSIDE the zone — the level HELD. The old detector fired on a
    close INSIDE it, which is the opposite bar."""
    src = _pine()
    assert "currSide != prevSide and closedOutside" in src
    assert ("high >= zBot and low <= zTop and currSide == prevSide "
            "and closedOutside") in src


def test_the_anchor_is_volume_weighted_in_both():
    src = _pine()
    assert "(z.anchor * z.volSum + price * vol) / (z.volSum + vol)" in src
    zs = [{"anchor": 100.0, "half_h": 1.0, "vol_sum": 10.0, "pivots": 1,
           "touches": 0, "breaks": 0, "last_active": 0, "born": 0}]
    assert zones._absorb(zs, 110.0, 30.0, atr=50.0, bar=1) is True
    # a plain mean would be 105; volume weighting pulls it to the heavier side
    assert zs[0]["anchor"] == pytest.approx((100 * 10 + 110 * 30) / 40)
    assert zs[0]["anchor"] > 105.0


def test_the_trading_layer_is_not_claimed_to_be_in_the_indicator():
    """The .pine draws a triangle. It says nothing about stops, targets or how
    often one symbol may fire, and a future "sync these to the .pine" must not
    find them sitting among the mirrored settings."""
    src = _pine()
    for absent in ("ZONE_TP_R", "STOP_BUFFER", "COOLDOWN_SEC"):
        assert absent not in src
    for name in ("TP_R", "STOP_BUFFER", "MIN_STOP_PCT", "MAX_STOP_PCT",
                 "COOLDOWN_SEC", "CONFIRM_TF"):
        assert hasattr(zones, name)
