"""🧩 A card the user has hidden must cost nothing.

Until 2026-09-27 the layout editor hid a card with `display:none` and nothing
more: it still fetched, polled and built its DOM. The site default layout hides
11 of 23 cards, and those 11 cost 13 requests per load (the slowest one, 6.2 s,
among them), ~400 KB of embedded signals and ~14,000 DOM nodes nobody could
see. Now every card script asks `wolfCardOff(id)` before doing anything.
"""
import os
import re

import pytest

import app as APP
import dashboard_layout as DL

_TPL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "templates", "index.html")


def _client():
    APP.app.config["TESTING"] = True
    c = APP.app.test_client()
    with c.session_transaction() as s:
        s["_user_id"] = "1"
        s["_fresh"] = True
    return c


def _dash(monkeypatch, hidden):
    lay = {"order": list(DL.CARD_IDS), "hidden": list(hidden)}
    monkeypatch.setattr(DL, "load", lambda uid: DL.normalise(lay))
    r = _client().get("/")
    assert r.status_code == 200
    return r.get_data(as_text=True)


def test_every_card_asks_before_it_loads():
    """A card added without the guard is a card that polls while hidden —
    the exact failure this file exists for, and it looks fine on screen."""
    src = open(_TPL, encoding="utf-8").read()
    # the main script routes through its tolerant local `cardOff`
    guarded = set(re.findall(r"(?:wolfCardOff|cardOff)\('([a-z0-9]+)'\)", src))
    missing = [c for c in DL.CARD_IDS if c not in guarded]
    assert not missing, f"cards with no wolfCardOff guard: {missing}"


def test_every_guard_tolerates_a_missing_gate():
    """Card scripts are also run OUTSIDE the page — test harnesses extract a
    panel's <script> into node with a minimal window. A bare
    window.wolfCardOff('x') throws there; the guard must degrade to loading."""
    bare = []
    for n, line in enumerate(open(_TPL, encoding="utf-8"), 1):
        i = line.find("window.wolfCardOff(")
        if i >= 0 and "window.wolfCardOff &&" not in line[:i]:
            bare.append(n)
    assert not bare, f"window.wolfCardOff called unguarded on lines {bare}"


def test_the_page_tells_its_scripts_which_cards_are_hidden(monkeypatch):
    h = _dash(monkeypatch, ["news", "hunting"])
    m = re.search(r"window\.WOLF_HIDDEN = (\[.*?\]);", h)
    assert m and '"hunting"' in m.group(1) and '"news"' in m.group(1)
    # defined before the first card script can ask
    assert h.index("window.wolfCardOff = ") < h.index('data-card="picks"')


def test_a_hidden_signal_list_ships_no_signals(monkeypatch):
    h = _dash(monkeypatch, ["hunting"])
    body = re.search(r'<script id="initial-signals" type="application/json">(.*?)</script>',
                     h, re.S).group(1)
    assert body.strip() == "[]"


def test_a_visible_signal_list_still_gets_its_signals(monkeypatch):
    h = _dash(monkeypatch, [])
    body = re.search(r'<script id="initial-signals" type="application/json">(.*?)</script>',
                     h, re.S).group(1)
    assert body.strip().startswith("[")


def test_buttons_that_act_on_a_hidden_list_are_not_rendered(monkeypatch):
    """規則 and ↻ act on 搜尋訊號 and nothing else."""
    head = lambda h: h[h.index('class="pg-head-r"'):h.index("</header>", h.index('class="pg-head-r"'))]
    assert "openStrategyModal()" not in head(_dash(monkeypatch, ["hunting"]))
    assert "openStrategyModal()" in head(_dash(monkeypatch, []))


def test_the_status_poll_can_ask_for_status_only():
    """The header's freshness pill still polls /api/scan_data; with the list
    hidden it must not download the signal payload a new scan carries."""
    d = _client().get("/api/scan_data?since=never&lite=1").get_json()
    assert "signals" not in d and "age_sec" in d


# ── in a real browser: hidden cards make no requests ────────────────────────
HIDDEN_ENDPOINTS = {
    "news": "/api/news", "liqmap": "/api/liq_heatmap", "picks": "/api/top_picks",
    "whale": "/api/whale_3d", "radar": "/api/strategy2_signals",
    "entries": "/api/top_entries", "signals": "/api/dashboard_summary",
    "hunting": "/api/live_prices",
}


def test_hidden_cards_make_no_requests(live_port, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    import shutil
    if shutil.which("node") is None:
        pytest.skip("browser tests need a JS runtime")
    hidden = sorted(HIDDEN_ENDPOINTS) + ["pulse", "breadth", "briefing"]
    lay = {"order": list(DL.CARD_IDS), "hidden": hidden}
    monkeypatch.setattr(DL, "load", lambda uid: DL.normalise(lay))
    c = _client()
    seen = []
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        for (_d, _p, name), ck in c._cookies.items():
            pg.context.add_cookies([{"name": name, "value": ck.value,
                                     "domain": "127.0.0.1", "path": "/"}])
        # account endpoints are refused, as in the other browser tests
        for path in ("**/api/bybit", "**/api/account", "**/api/account/**"):
            pg.route(path, lambda route: route.abort())
        pg.on("request", lambda r: seen.append(r.url))
        pg.goto(f"http://127.0.0.1:{live_port}/", wait_until="domcontentloaded")
        pg.wait_for_timeout(4000)
        b.close()
    # the sidebar's own regime chip polls dashboard_summary on EVERY page —
    # it is not the 訊號脈動 card, so it is not counted against it
    offenders = [u for card, ep in HIDDEN_ENDPOINTS.items() for u in seen
                 if ep in u and not (card == "signals")]
    assert not offenders, f"hidden cards still fetched: {offenders}"
    for extra in ("/api/pulse", "/api/market_intel", "/api/briefing"):
        assert not [u for u in seen if extra in u], f"hidden card fetched {extra}"
