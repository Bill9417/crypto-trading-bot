"""attach_live() must only ever touch rows the caller named.

Five signal boards share this overlay: it hangs a live price and a signed
since-alert move on each row so a signal found two minutes ago and one found
six hours ago, with the whole move already spent, stop rendering identically.

THE BUG THIS FILE EXISTS FOR. The first version accepted a dict for a named key
and walked its values as rows. That looked tolerant and was destructive:
vol_thrust's `live` key is not a map of rows, it is a nested sub-board whose
values are `basis`, `measured`, `horizons`, `open` … so the overlay wrote
live_px and since_pct INTO the basis block, and the API returned prices
attached to objects that are not signals. A sibling key, `confirmed`, is the
integer 40 — iterating that raised and took the entire board's overlay down
with it.

Guessing the container shape is what broke it, so nothing is guessed: a key
that does not hold a list is skipped, and choosing the right keys is the
caller's job because only the caller knows which of them hold signals.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture
def attach(monkeypatch):
    import app as A
    monkeypatch.setattr(A, "live_prices_for",
                        lambda syms: ({"AAA/USDT:USDT": 110.0,
                                       "BBB/USDT:USDT": 90.0}, 3.0))
    return A.attach_live


def _row(sym, entry, side="long"):
    return {"symbol": sym, "entry": entry, "side": side}


def test_it_attaches_price_and_signed_move(attach):
    view = {"open": [_row("AAA/USDT:USDT", 100.0)]}
    r = attach(view, ("open",))["open"][0]
    assert r["live_px"] == 110.0
    assert r["since_pct"] == 10.0


def test_a_short_that_pays_reads_positive(attach):
    """Price falling IS the short working. Printing that as -10% next to a
    bearish read makes the reader do sign arithmetic on every card."""
    view = {"open": [_row("BBB/USDT:USDT", 100.0, side="short")]}
    assert attach(view, ("open",))["open"][0]["since_pct"] == 10.0


def test_a_long_going_the_wrong_way_reads_negative(attach):
    view = {"open": [_row("BBB/USDT:USDT", 100.0, side="long")]}
    assert attach(view, ("open",))["open"][0]["since_pct"] == -10.0


def test_a_missing_anchor_is_none_never_zero(attach):
    """A zero here asserts 'it has not moved' on exactly the rows that cannot
    know — the fabricated-zero shape this repo has shipped four times."""
    view = {"open": [{"symbol": "AAA/USDT:USDT", "side": "long"}]}
    assert attach(view, ("open",))["open"][0]["since_pct"] is None


def test_a_missing_live_price_is_none_never_zero(attach):
    view = {"open": [_row("ZZZ/USDT:USDT", 100.0)]}
    r = attach(view, ("open",))["open"][0]
    assert r["live_px"] is None and r["since_pct"] is None


def test_a_nested_sub_board_is_never_walked_as_rows(attach):
    """THE REGRESSION. `live` here is a board, not a list of signals — its
    values must not be mistaken for rows and stamped with prices."""
    view = {
        "top": [_row("AAA/USDT:USDT", 100.0)],
        "live": {"basis": {"entry": "next bar open"}, "measured": {"n": 12},
                 "open": [_row("BBB/USDT:USDT", 100.0)]},
    }
    out = attach(view, ("top", "live"))
    assert "live_px" not in out["live"]["basis"], \
        "the overlay wrote a price into a prose block"
    assert "live_px" not in out["live"]["measured"]
    assert out["top"][0]["live_px"] == 110.0


def test_an_integer_under_a_collection_sounding_key_does_not_raise(attach):
    """`confirmed` is the count 40. Iterating it took the whole board down."""
    view = {"top": [_row("AAA/USDT:USDT", 100.0)], "confirmed": 40}
    out = attach(view, ("top", "confirmed"))
    assert out["top"][0]["live_px"] == 110.0


def test_a_custom_anchor_field_is_honoured(attach):
    """vegas anchors on `close`, thrust on `price` — neither has an `entry`."""
    view = {"open": [{"symbol": "AAA/USDT:USDT", "close": 100.0, "side": "long"}]}
    assert attach(view, ("open",), anchor="close")["open"][0]["since_pct"] == 10.0


def test_no_rows_leaves_the_view_alone(attach):
    view = {"open": [], "stats": {"n": 3}}
    out = attach(view, ("open",))
    assert out["stats"] == {"n": 3} and "px_age" not in out


def test_px_age_is_reported_not_hidden(attach):
    """A cache that cannot say how old it is turns a stale reading into a
    current one."""
    view = {"open": [_row("AAA/USDT:USDT", 100.0)]}
    assert attach(view, ("open",))["px_age"] == 3.0


def test_every_wired_endpoint_names_only_list_keys():
    """The callers pick the keys, so the callers are what must be right. This
    walks the real payloads and asserts each named key really is a list."""
    import app as A
    wired = {
        "/api/zones": ("zone_outcomes", ("open", "recent")),
        "/api/flips": ("flip_outcomes", ("open", "recent")),
        "/api/vegas": ("vegas_scan", ("open", "recent")),
        "/api/thrust": ("vol_thrust", ("top", "rest")),
    }
    for route, (mod_name, keys) in wired.items():
        mod = pytest.importorskip(mod_name)
        try:
            view = mod.web_view()
        except Exception as exc:  # noqa: BLE001 — a dead feed is not this test's business
            pytest.skip(f"{mod_name}.web_view() unavailable: {str(exc)[:60]}")
        for k in keys:
            v = view.get(k)
            assert v is None or isinstance(v, list), (
                f"{route} names '{k}', which is a {type(v).__name__} — "
                "attach_live skips it, so those rows silently get no live price")
    assert A.attach_live  # the helper the routes actually call
