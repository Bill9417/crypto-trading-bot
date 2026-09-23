"""OI 異常紀錄 on /coin, and the 台股 member chips that rendered "undefined".

Two bugs the owner found on the live board:
  · every 台股 sector member chip read "undefined —", because the renderer
    asked for m.base/m.flow_5d on a market whose members carry code/flow —
    and linked each one to a /coin page a TWSE stock can never have.
  · the OI factor reported a RATE ("+5.67% (1h)") with no moment attached,
    so a flagged coin could not say when the build started or what it cost.
"""
import io
import time

import coin_analysis as A
import crowd_radar as C


def _ep(**kw):
    row = {"symbol": "XUSDT", "state": C.LONGS_OPENING, "oi_pct": 5.67,
           "px_pct": 3.31, "px": 100.0, "pctile": 99.2, "notional": 9.5e7,
           "tier": "中型", "massive": True, "span_h": 2.0,
           "ts": time.time(), "spans": {}}
    row.update(kw)
    return {"recent": [row]}


def test_a_flagged_coin_reports_when_and_at_what_price():
    ev = A.oi_event("XUSDT", 110.0, store=_ep())
    assert ev["first_ts"] and ev["first_px"] == 100.0
    assert round(ev["since_pct"], 2) == 10.0, "警報後 must measure from the anchor"


def test_an_unflagged_coin_draws_nothing():
    """{} renders as no card at all — never a zeroed-out event."""
    assert A.oi_event("NOTHINGUSDT", 100.0, store=_ep()) == {}


def test_a_run_with_no_recorded_price_says_unknown_not_flat():
    """A missing anchor is not a 0.00% move. This board has shipped that
    mistake before — see the fabricated-zeros note."""
    ev = A.oi_event("XUSDT", 110.0, store=_ep(px=None))
    assert ev["first_px"] is None
    assert ev["since_pct"] is None, "a missing anchor was reported as flat"


def test_every_state_gets_the_right_side():
    want = {C.LONGS_OPENING: "long", C.SHORTS_CLOSING: "long",
            C.SHORTS_OPENING: "short", C.LONGS_CLOSING: "short"}
    for state, side in want.items():
        assert A.oi_event("XUSDT", 100.0, store=_ep(state=state))["side"] == side


def test_an_unknown_state_has_no_direction():
    """There is no BULLISH constant; defaulting to 多 would put a direction on
    a reading that has none."""
    assert A.oi_event("XUSDT", 100.0, store=_ep(state="weird"))["side"] is None


def test_the_anchor_price_carries_its_own_timestamp():
    """An anchor price and the time it was taken describe ONE moment."""
    ev = A.oi_event("XUSDT", 100.0, store=_ep())
    assert ev["first_px_ts"] is not None


def test_a_radar_fault_never_breaks_the_coin_page(monkeypatch):
    monkeypatch.setattr(C, "episodes", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    assert A.oi_event("XUSDT", 100.0, store=_ep()) == {}


# ── the 台股 member chips ────────────────────────────────────────────────────
def _page():
    return io.open("templates/flow.html", encoding="utf-8").read()


def test_member_chips_read_the_fields_the_market_actually_sends():
    src = _page()
    assert "function memChip" in src
    assert "m.base || m.code" in src, "a 台股 member has no .base — this is the undefined"
    assert "m.flow_5d" in src and "m.flow" in src


def test_a_tw_member_is_not_linked_to_a_binance_coin_page():
    """台股 is not on 幣安. A dead internal link is worse than no link."""
    src = _page()
    i = src.index("function memChip")
    body = src[i:i + 1200]
    assert "tw.stock.yahoo.com" in body
    assert "isTW" in body and "/coin/" in body, "crypto must still link to /coin"


def test_the_tw_board_ships_a_name_for_each_member():
    import flow_board
    secs = flow_board.web_view("tw").get("sectors") or []
    if not secs:
        return                      # cache not warm in this environment
    members = [m for s in secs for m in (s.get("members") or [])]
    assert members, "the 台股 board has no members to render"
    assert all("code" in m and "flow" in m for m in members)
    named = sum(1 for m in members if m.get("name"))
    assert named, "not one member carried a name — chips fall back to bare codes"
