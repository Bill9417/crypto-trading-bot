"""「現在到價」must price the trade from where you would actually buy.

The 立即可進場 card is headed 現在到價 — "it is at its price now" — and it
printed the setup's DESIGNED risk and reward ratio, both computed from the
PLANNED entry. Those are not what a reader gets by acting on the badge.

The buy-zone band is a quarter of the stop distance wide, so at its far edge a
designed 1:1.7 is really (1.7 − 0.25) / 1.25 = 1:1.16. Measured on the live
list, 2026-09-05:

    台積電  shown 6.4% / 1:1.7    real 6.8% / 1:1.50
    台泥    shown 6.5% / 1:1.7    real 7.8% / 1:1.18
    華碩    shown 11.7% / 1:1.7   real 14.2% / 1:1.13
    中鋼    shown 5.4% / 1:1.7    real 4.2% / 1:2.50

It cuts both ways — 中鋼 and 統一 are BETTER than advertised — which is why the
fix states the live figure rather than adding a warning. This page is opened
from a LINE link by someone who is not going to recompute it.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import stock_picks as SP  # noqa: E402


def _row(price, ref, sl, tp, **extra):
    base = {"code": "0000", "name": "T", "price": price, "ref": ref,
            "sl": sl, "tp": tp, "dist_pct": (price - ref) / ref * 100,
            "buy_zone": True, "status": "new", "risk_pct": (ref - sl) / ref * 100,
            "rr": round((tp - ref) / (ref - sl), 1)}
    base.update(extra)
    return SP._row(base, "tw")


def test_buying_above_the_entry_is_priced_as_worse_not_as_planned():
    """華碩's case: 2.9% above the entry, so more risk and less reward."""
    r = _row(1025.0, 996.0, 879.9, 1189.5)
    assert r["risk_now"] == pytest.approx((1025 - 879.9) / 1025 * 100, abs=0.05)
    assert r["risk_now"] > r["risk_plan"], "buying higher was priced as cheaper"
    assert r["rr_now"] < r["rr_plan"], "the reward ratio was not reduced"
    assert "14.2" in r["why"], f"the card still shows the plan: {r['why']}"


def test_buying_below_the_entry_is_priced_as_better():
    """中鋼's case. The fix must not be a one-way pessimism — that would be a
    different lie."""
    r = _row(19.10, 19.35, 18.30, 21.09)
    assert r["risk_now"] < r["risk_plan"]
    assert r["rr_now"] > r["rr_plan"]


def test_the_reason_line_quotes_the_live_figure_not_the_plan():
    r = _row(1025.0, 996.0, 879.9, 1189.5)
    assert "現在買風險" in r["why"], "the label does not say which price it is from"
    assert f"1:{r['rr_now']:.1f}" in r["why"]
    assert "1:1.7" not in r["why"], "the designed ratio is still being shown"


def test_a_missing_price_falls_back_to_the_plan_rather_than_inventing_one():
    r = _row(0.0, 996.0, 879.9, 1189.5)
    r["price"] = None
    r2 = SP._row({"code": "0", "name": "T", "price": None, "ref": 996.0,
                  "sl": 879.9, "tp": 1189.5, "risk_pct": 11.7, "rr": 1.7,
                  "buy_zone": True, "status": "new"}, "tw")
    assert r2["risk_now"] is None and r2["rr_now"] is None
    assert "風險 11.7%" in r2["why"], "no price should mean the plan, not silence"


def test_a_price_already_through_the_stop_states_no_ratio():
    """Past the stop the trade is not a trade. A negative or infinite ratio
    printed as a number would be worse than saying nothing."""
    r = SP._row({"code": "0", "name": "T", "price": 870.0, "ref": 996.0,
                 "sl": 879.9, "tp": 1189.5, "risk_pct": 11.7, "rr": 1.7,
                 "buy_zone": True, "status": "new"}, "tw")
    assert r["rr_now"] is None and r["risk_now"] is None


def test_a_short_setup_is_priced_the_right_way_round():
    """tp below sl means short. Risk is price->stop upward."""
    r = SP._row({"code": "0", "name": "T", "price": 100.0, "ref": 101.0,
                 "sl": 110.0, "tp": 85.0, "buy_zone": True, "status": "new"}, "tw")
    assert r["risk_now"] == pytest.approx((110 - 100) / 100 * 100, abs=0.05)
    assert r["rr_now"] == pytest.approx((100 - 85) / (110 - 100), abs=0.02)


def test_the_live_list_never_advertises_a_ratio_it_cannot_deliver():
    """On the REAL data: every ready pick's printed ratio must be the one you
    would get at the current price."""
    tw = (SP.picks() or {}).get("tw") or {}
    for r in tw.get("ready") or []:
        if r.get("rr_now") is None:
            continue
        assert f"1:{r['rr_now']:.1f}" in r["why"], (
            f"{r['name']}: card says {r['why']!r} but entering now is "
            f"1:{r['rr_now']:.1f}")
