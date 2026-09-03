"""The setup map: where every liquid coin sits against the one rule that pays.

REPLACED THE 3D STAR MAP on 2026-09-03, and the old tests with it. That page
plotted 203 coins on RSI / confluence score / lights-passed — all S1 metrics,
and S1 is switched off after failing its walk-forward at -0.097R per trade. It
drew them in a hand-rolled 3D projection where no value can be read off an
axis, dots occlude each other and the labels collided. Its tests were careful
and thorough about a payload that described a dead strategy.

What matters now:

  · the axes are the LIVE rule's, so the gate drawn on screen is the gate the
    scanner actually applies — a map of a rule nobody runs is what was just
    deleted, and it must not come back by the constants drifting apart;

  · a symbol with too little history is OMITTED, never placed at zero. Zero on
    this chart means "exactly at its 200-day average", a real and specific
    claim, and the fabricated-zero shape this repo has shipped four times;

  · the endpoint reads what the daily sweep already computed. It must never
    reach for the exchange: it would be 40 symbols of load on every poll, and
    the whole reason the readings are stored is that the sweep has them free.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as APP  # noqa: E402
import strategy7 as S7  # noqa: E402

STATE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "s7_scan_state.json")


def _call(monkeypatch, readings, ts=1788400000.0):
    """Drive the real endpoint, THROUGH the login decorator.

    Calling api_universe() directly inside a test_request_context runs
    @login_required, which returns a redirect — whose get_json() is None. Every
    assertion then failed on 'NoneType is not subscriptable' rather than on
    anything about the payload.
    """
    payload = {"last_day": "2026-09-03", "readings": readings, "readings_ts": ts}
    monkeypatch.setattr(APP, "_s7_scan_state", lambda: payload)
    monkeypatch.setattr(APP, "live_prices_for", lambda syms: ({}, None))
    with APP.app.test_client() as c:
        with APP.app.app_context():
            u = APP.User.query.first()
        with c.session_transaction() as sess:
            sess["_user_id"] = str(u.id)
            sess["_fresh"] = True
        return c.get("/api/universe").get_json()


def _r(base, rsi, above, qualifies=None):
    px = 100.0 * (1 + above / 100.0)
    return {"base": base, "sym": f"{base}/USDT:USDT", "close": px, "sma": 100.0,
            "above_pct": above, "rsi": rsi,
            "qualifies": (rsi < S7.RSI_MAX and above > 0)
            if qualifies is None else qualifies}


# ── the axes must be the live rule's ────────────────────────────────────────

def test_the_gate_drawn_is_the_gate_the_scanner_applies(monkeypatch):
    d = _call(monkeypatch, [_r("AAA", 3.0, 12.0)])
    assert d["rsi_max"] == S7.RSI_MAX
    assert d["sma"] == S7.SMA_TREND
    assert d["exit_sma"] == S7.SMA_EXIT
    assert d["max_hold"] == S7.MAX_HOLD_DAYS


def test_reading_agrees_with_the_shipped_signal():
    """reading() and signal() must not disagree about what qualifies — the map
    would then show a setup the scanner declines, or hide one it takes."""
    up = [100 + i * 0.4 for i in range(260)]
    bars = [[0, 0, 0, 0, c, 0] for c in up]
    rd = S7.reading(bars)
    assert rd["qualifies"] == bool(S7.signal(bars))

    dip = up[:-1] + [up[-1] * 0.90]          # a sharp drop -> RSI(2) collapses
    bars2 = [[0, 0, 0, 0, c, 0] for c in dip]
    rd2 = S7.reading(bars2)
    assert rd2["qualifies"] == bool(S7.signal(bars2))


# ── missing data is missing, never zero ─────────────────────────────────────

def test_a_short_history_is_omitted_not_placed_at_zero():
    """Zero on this chart means 'exactly at its 200-day average'. A coin with
    no 200-day average has not been measured and must not be drawn as if it
    had been measured and found flat."""
    assert S7.reading([[0, 0, 0, 0, 100.0, 0]] * 50) == {}
    assert S7.reading([]) == {}
    assert S7.reading(None) == {}


def test_an_unread_sweep_says_so_rather_than_showing_an_empty_market(monkeypatch):
    d = _call(monkeypatch, [])
    assert d["ok"] is False
    assert d.get("why_empty"), "an unrun sweep is not the same as an empty market"
    assert d["points"] == []


def test_nothing_qualifying_is_a_normal_state(monkeypatch):
    """The rule fires ~44 times a year. A day with no setup is the norm and
    must not read as a broken page."""
    d = _call(monkeypatch, [_r("AAA", 40.0, 12.0), _r("BBB", 80.0, -5.0)])
    assert d["ok"] is True
    assert [p for p in d["points"] if p["qualifies"]] == []


# ── cost ────────────────────────────────────────────────────────────────────

def test_never_reaches_the_exchange(monkeypatch):
    """It reshapes what the sweep already computed. Fetching here would be 40
    symbols of load on every poll of the page."""
    def boom(*a, **k):
        raise AssertionError("the setup map must not hit the exchange")

    monkeypatch.setattr(APP.rest_client, "call", boom)
    monkeypatch.setattr(APP, "fetch_live_tickers", boom)
    d = _call(monkeypatch, [_r("AAA", 3.0, 12.0), _r("BBB", 70.0, -20.0)])
    assert d["ok"] is True and len(d["points"]) == 2


def test_a_dead_price_snapshot_does_not_empty_the_map(monkeypatch):
    """The live overlay is a bonus. Losing it must cost the since% column, not
    the map."""
    monkeypatch.setattr(APP, "live_prices_for",
                        lambda syms: (_ for _ in ()).throw(RuntimeError("down")))
    try:
        d = _call(monkeypatch, [_r("AAA", 3.0, 12.0)])
    except RuntimeError:
        pytest.fail("a failed price snapshot took the whole map down")
    assert len(d["points"]) == 1


def test_page_is_login_gated():
    resp = APP.app.test_client().get("/universe")
    assert resp.status_code in (301, 302, 401)
    assert "/login" in resp.headers.get("Location", "")


def test_the_dead_3d_endpoints_are_gone():
    """/api/liq_terrain duplicated the /market liquidation heatmap and
    /api/risk_bodies duplicated /account. Both existed only to feed 3D tabs on
    this page; nothing else ever called them."""
    rules = {str(r) for r in APP.app.url_map.iter_rules()}
    assert "/api/liq_terrain" not in rules
    assert "/api/risk_bodies" not in rules
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    assert not os.path.exists(os.path.join(root, "static", "wolf3d.js")), \
        "the 3D projection library outlived the only page that used it"
