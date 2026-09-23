"""今日重點 on the dashboard — the compact 資金流向 hero, in a real browser.

The dial is the reason this is a browser test and not a string check: it is an
SVG arc revealed by a dash offset, and "the marker points at the number" is a
geometric claim that reading the template cannot verify.

⚠️ THE ONE THAT MATTERS: a missing sentiment score must draw NOTHING. /flow's
own dial falls back to `?? 50` for its needle, which parks it dead centre — a
reading nobody took, rendered as "the market is balanced". That is the same
fabricated-neutral this project has paid for repeatedly, in gauge form.
"""
import json
import os
import shutil
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PORT = 5402
pytestmark = pytest.mark.skipif(shutil.which("node") is None,
                                reason="browser tests need a JS runtime")

SECTORS = [
    {"sector": "L1 公鏈", "sector_en": "L1 Chains", "flow_5d": 5.0e8, "quadrant": "rising"},
    {"sector": "DeFi", "sector_en": "DeFi", "flow_5d": 9.2e7, "quadrant": "rising"},
    {"sector": "迷因", "sector_en": "Memes", "flow_5d": 4.2e7, "quadrant": "rising"},
    {"sector": "RWA", "sector_en": "RWA", "flow_5d": 8.1e6, "quadrant": "rising"},
    {"sector": "隱私", "sector_en": "Privacy", "flow_5d": -3.1e7, "quadrant": "ebbing"},
    {"sector": "新幣", "sector_en": "New", "flow_5d": -1.6e7, "quadrant": "ebbing"},
]


@pytest.fixture(scope="module")
def browser():
    pw = pytest.importorskip("playwright.sync_api")
    import app as APP
    APP.app.config["TESTING"] = True
    threading.Thread(
        target=lambda: APP.app.run(port=PORT, threaded=True, use_reloader=False),
        daemon=True).start()
    time.sleep(2.5)
    client = APP.app.test_client()
    with client.session_transaction() as s:
        s["_user_id"] = "1"
        s["_fresh"] = True
    with pw.sync_playwright() as p:
        br = p.chromium.launch()
        yield br, client
        br.close()


def _open(browser, payload, width=1440):
    br, client = browser
    pg = br.new_page(viewport={"width": width, "height": 900})
    for (_d, _p, name), ck in client._cookies.items():
        pg.context.add_cookies([{"name": name, "value": ck.value,
                                 "domain": "127.0.0.1", "path": "/"}])
    pg.add_init_script("window.__F=" + json.dumps(payload) + ";" + """
      (function(){var o=window.fetch; window.fetch=function(u,i){
        if(String(u).indexOf('/api/flow')===0)
          return Promise.resolve({ok:true,json:function(){return Promise.resolve(window.__F);}});
        return o.apply(this, arguments);};})();""")
    # A layout test has no business asking for account data.
    # ⚠️ THE LIQUIDATION ROUTES TOO. They call liquidations.start()
    # lazily, which opens REAL exchange websockets and names its
    # threads liq-*. conftest neutralises start() per test, but this
    # server is module-scoped and keeps serving between tests — so a
    # request landing in that gap starts a live collector that
    # test_liquidations then finds running in its own process. Exactly
    # the gap test_phone_layout documents for strategy3_exec.
    for path in ("**/api/bybit", "**/api/account", "**/api/account/**",
                 "**/api/liq_levels*", "**/api/liq_heatmap*", "**/api/liquidations*"):
        pg.route(path, lambda route: route.abort())
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(f"http://127.0.0.1:{PORT}/", wait_until="domcontentloaded")
    pg.wait_for_timeout(4200)
    pg.errors = errs
    return pg


def test_a_missing_score_draws_no_arc_and_no_marker(browser):
    """An absent reading must not be rendered as a balanced market."""
    pg = _open(browser, {"sectors": SECTORS, "review": {}, "whales": [],
                         "sentiment": {"score": None, "label": "", "label_en": ""}})
    try:
        assert not pg.errors, pg.errors
        assert pg.evaluate("!!document.querySelector('.flw-gauge')"), "no dial at all"
        assert not pg.evaluate("!!document.querySelector('.flw-fill')"), \
            "an arc was drawn for a score nobody took"
        assert not pg.evaluate("!!document.querySelector('.flw-pin')"), \
            "the marker was parked somewhere for a missing score"
        assert "—" in pg.evaluate("document.querySelector('.flw-score').innerText")
    finally:
        pg.close()


@pytest.mark.parametrize("score,offset,rot", [(0, 1.0, -90.0), (50, 0.5, 0.0),
                                              (69, 0.31, 34.2), (100, 0.0, 90.0)])
def test_the_marker_points_at_the_number(browser, score, offset, rot):
    """The arc and the marker are driven from ONE scale, so the colour under
    the marker can never disagree with the marker."""
    import math
    pg = _open(browser, {"sectors": SECTORS, "review": {}, "whales": [],
                         "sentiment": {"score": score, "label": "x", "label_en": "x"}})
    try:
        assert not pg.errors, pg.errors
        got_off = float(pg.evaluate(
            "document.querySelector('.flw-fill').style.strokeDashoffset"))
        assert abs(got_off - math.pi * 54 * offset) < 0.5, (score, got_off)
        got_rot = pg.evaluate("document.querySelector('.flw-pin').style.transform")
        assert abs(float(got_rot.split("(")[1].rstrip("deg)")) - rot) < 0.2, got_rot
    finally:
        pg.close()


def test_the_rails_are_the_three_biggest_each_way(browser):
    """Sorted in the card, never assumed from the payload's row order — the
    rails claim to be "the three biggest", and that has to stay true when
    somebody reorders the API."""
    shuffled = [SECTORS[i] for i in (3, 5, 0, 4, 2, 1)]
    pg = _open(browser, {"sectors": shuffled, "review": {}, "whales": [],
                         "sentiment": {"score": 60, "label": "x", "label_en": "x"}})
    try:
        assert not pg.errors, pg.errors
        rails = pg.evaluate(
            "[...document.querySelectorAll('.flw-rail')]"
            ".map(r => [...r.querySelectorAll('.flw-tag')].map(t => t.textContent))")
        assert len(rails) == 2
        assert [t.split("+")[0].strip() for t in rails[0]] == \
            ["L1 Chains", "DeFi", "Memes"], rails[0]
        # Biggest outflow first, so both rails read "most extreme leftmost".
        assert [t.split("−")[0].strip() for t in rails[1]] == \
            ["Privacy", "New"], rails[1]
    finally:
        pg.close()


def test_a_side_with_nothing_on_it_says_so(browser):
    """An empty rail must read as "no sector did this", not as a blank row."""
    pg = _open(browser, {"sectors": [SECTORS[4]], "review": {}, "whales": [],
                         "sentiment": {"score": 20, "label": "x", "label_en": "x"}})
    try:
        assert not pg.errors, pg.errors
        txt = pg.evaluate("document.querySelector('.flw-hero').innerText")
        assert "no sector had net inflow" in txt or "沒有板塊淨流入" in txt
    finally:
        pg.close()


def test_the_hero_fits_a_phone(browser):
    pg = _open(browser, {"sectors": SECTORS, "review": {}, "whales": [],
                         "sentiment": {"score": 69, "label": "偏多", "label_en": "Leaning long"}},
               width=390)
    try:
        assert not pg.errors, pg.errors
        assert not pg.evaluate(
            "document.documentElement.scrollWidth > document.documentElement.clientWidth + 1")
        clipped = pg.evaluate("""[...document.querySelectorAll(
            '.flw-tag,.flw-score,.flw-rail,.flw-sub')]
            .filter(e => e.scrollWidth > e.clientWidth + 1)
            .map(e => e.className + ': ' + e.textContent.trim().slice(0,24))""")
        assert not clipped, clipped
        small = pg.evaluate("""Math.min(...[...document.querySelectorAll(
            '.flw-hero *, .flw-sub *')]
            .map(e => parseFloat(getComputedStyle(e).fontSize)).filter(Boolean))""")
        assert small >= 10.8, f"{small}px is under the phone floor"
    finally:
        pg.close()
