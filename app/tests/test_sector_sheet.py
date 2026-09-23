"""🧩 板塊 → which coins → that coin's analysis, in two taps.

The card used to unfold its members INSIDE the dashboard row. Twenty-nine coins
opening inline pushed every panel below off the screen, and a list that long
has nowhere to put a price — which is the next thing a reader wants after
"which ones?". It opens a sheet now.

The handoff matters as much as the sheet: the last tap goes to
wolfCoinPopout, the same modal every other board on this page opens a coin
with, so there is ONE coin view and not a second one that drifts from it.
"""
import json
import os
import shutil
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PORT = 5404

SECTORS_FIXTURE = {
    "sectors": [
        {"sector": "L1 公鏈", "sector_en": "L1 Chains", "n": 4, "up": 3,
         "median": 1.27, "mean": -2.35,
         "best": {"base": "ONG", "change_pct": 6.10},
         "worst": {"base": "AKE", "change_pct": -21.52},
         "volume_usdt": 1234567890,
         "members": [
             {"base": "ONG", "change_pct": 6.10, "price": 0.2341, "volume_usdt": 12300000},
             {"base": "ACE", "change_pct": 5.09, "price": 1.4502, "volume_usdt": 8900000},
             {"base": "WLFI", "change_pct": -0.90, "price": 0.1876, "volume_usdt": 4500000},
             {"base": "AKE", "change_pct": -21.52, "price": 0.0092, "volume_usdt": 990000}]},
        {"sector": "迷因", "sector_en": "Memes", "n": 3, "up": 0,
         "median": -3.40, "mean": -3.80,
         "best": {"base": "WIF", "change_pct": -1.20},
         "worst": {"base": "BONK", "change_pct": -6.40},
         "volume_usdt": 456789000,
         "members": [
             {"base": "WIF", "change_pct": -1.20, "price": 0.7712, "volume_usdt": 3300000},
             {"base": "BONK", "change_pct": -6.40, "price": 0.00002, "volume_usdt": 2100000},
             {"base": "PEPE", "change_pct": -3.40, "price": 0.0000087, "volume_usdt": 1800000}]},
    ],
    "universe": 120, "unmapped": 39, "coverage_pct": 68, "excluded_tradfi": 39,
}
pytestmark = pytest.mark.skipif(shutil.which("node") is None,
                                reason="browser tests need a JS runtime")


@pytest.fixture(scope="module")
def page():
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
        pg = br.new_page(viewport={"width": 390, "height": 844},
                         is_mobile=True, has_touch=True)
        for (_d, _p, name), ck in client._cookies.items():
            pg.context.add_cookies([{"name": name, "value": ck.value,
                                     "domain": "127.0.0.1", "path": "/"}])
        # The liquidation routes start a REAL collector; see test_fab_sheet.
        for path in ("**/api/bybit", "**/api/account", "**/api/account/**",
                     "**/api/liq_levels*", "**/api/liq_heatmap*", "**/api/liquidations*"):
            pg.route(path, lambda route: route.abort())

        # ⚠️ /api/sectors IS STUBBED, and that is the point of this file.
        #
        # It fetches 300 tickers from a live exchange. Run beside the other
        # browser suites that fetch reaches a rate limit, the route returns an
        # error, the card renders its empty state and every assertion here
        # fails on a missing row — a red suite that says nothing about the
        # sheet. These tests are about what the sheet DOES with a sector, so
        # the sector is fixed here: deterministic, offline, and strong enough
        # to assert exact contents against.
        pg.route("**/api/sectors*", lambda route: route.fulfill(
            status=200, content_type="application/json",
            body=json.dumps(SECTORS_FIXTURE, ensure_ascii=False)))
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"http://127.0.0.1:{PORT}/", wait_until="domcontentloaded")
        # ⚠️ WAIT FOR THE ROW, NOT THE CLOCK. /api/sectors fetches 300 tickers,
        # and a fixed sleep is a bet on how busy the machine is: running this
        # file beside the other two browser suites made the card paint after
        # the timeout and every test here failed on a null row. Waiting for the
        # thing under test is both faster when it is ready and correct when it
        # is not.
        pg.wait_for_selector("#sector-body .sect-row", timeout=45000)
        pg.errors = errs
        yield pg
        br.close()


def _open(page):
    page.wait_for_selector("#sector-body .sect-row", timeout=45000)
    page.evaluate("document.querySelector('#sector-body .sect-row').click()")
    page.wait_for_selector("#ssheet .ss-r", timeout=15000)


def _close(page):
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)


def test_the_page_has_no_javascript_errors(page):
    """The sheet's markup sits at the bottom of the page and this card's script
    runs long before it exists — looking the node up eagerly returned null and
    threw on the first addEventListener, taking the whole sectors card with
    it. That failure is silent except for this."""
    assert not page.errors, page.errors


def test_a_sector_row_opens_the_sheet_and_not_an_inline_list(page):
    assert page.evaluate("document.getElementById('ssheet').hidden") is True
    _open(page)
    try:
        assert page.evaluate("document.getElementById('ssheet').hidden") is False
        assert page.evaluate("document.getElementById('ss-title').textContent").strip()
        assert page.evaluate("document.querySelectorAll('.ss-r').length") >= 2
        # the inline grid is gone, not merely hidden
        assert page.evaluate("document.querySelectorAll('.sect-mem').length") == 0
    finally:
        _close(page)


def test_the_sheet_fits_the_phone_and_clears_the_floors(page):
    _open(page)
    try:
        assert page.evaluate("""(() => {
            const w = document.querySelector('.ss-win').getBoundingClientRect();
            return w.top >= -1 && w.bottom <= window.innerHeight + 1
                && w.left >= -1 && w.right <= window.innerWidth + 1; })()""")
        clipped = page.evaluate("""[...document.querySelectorAll('.ss-r,.ss-l,.ss-head')]
            .filter(e => e.scrollWidth > e.clientWidth + 1)
            .map(e => e.className + ': ' + e.textContent.trim().slice(0,24))""")
        assert not clipped, clipped
        small = page.evaluate("""Math.min(...[...document.querySelectorAll('.ss-win *')]
            .map(e => parseFloat(getComputedStyle(e).fontSize)).filter(Boolean))""")
        assert small >= 10.8, f"{small}px is under the phone type floor"
        tiny = page.evaluate("""[...document.querySelectorAll('.ss-r,.ss-x')]
            .filter(e => e.getBoundingClientRect().height < 32).length""")
        assert tiny == 0, f"{tiny} tap targets under 32px"
    finally:
        _close(page)


def test_every_coin_row_carries_a_price_and_a_move(page):
    """"Which coins" without "at what price" is half an answer, and the ticker
    rows already carried both — they were being dropped in sectors.board."""
    _open(page)
    try:
        rows = page.evaluate("""[...document.querySelectorAll('.ss-r')].map(r => ({
            base: r.querySelector('.ss-b').textContent.trim(),
            px:   r.querySelector('.ss-px').textContent.trim(),
            ch:   r.querySelector('.ss-ch').textContent.trim()}))""")
        assert rows
        for r in rows:
            assert r["base"], r
            assert r["px"] and r["px"] != "—", f"no price for {r['base']}"
            assert "%" in r["ch"], r
    finally:
        _close(page)


def test_tapping_a_coin_opens_the_shared_analysis_modal(page):
    """Not a second coin view — the same one every other board opens."""
    _open(page)
    page.evaluate("document.querySelector('.ss-r').click()")
    page.wait_for_timeout(900)
    try:
        assert page.evaluate("document.getElementById('coin-modal').classList.contains('on')")
        assert page.evaluate("document.getElementById('ssheet').hidden") is True, \
            "the sector sheet stayed open underneath the coin"
    finally:
        page.evaluate("""() => { const m = document.getElementById('coin-modal');
            const b = m.querySelector('[data-close]'); if (b) b.click(); }""")
        page.wait_for_timeout(300)


def test_the_tag_describes_this_table_and_not_the_flow_board(page):
    """漲潮 belongs to 資金流向, which measures money. This sheet measures the
    median 24h MOVE, and a borrowed badge would label one with the other."""
    _open(page)
    try:
        tag = page.evaluate("document.getElementById('ss-tag').textContent").strip()
        assert tag in ("普漲", "普跌", "分歧", "broad rally", "broad selloff", "mixed"), tag
        body = page.evaluate("document.getElementById('ss-body').innerText")
        assert ("not money flowing in" in body) or ("不是資金流入" in body), \
            "the sheet no longer says what it is NOT measuring"
    finally:
        _close(page)


def test_escape_closes_it_and_restores_scrolling(page):
    _open(page)
    assert page.evaluate("document.body.style.overflow") == "hidden"
    _close(page)
    assert page.evaluate("document.getElementById('ssheet').hidden") is True
    assert page.evaluate("document.body.style.overflow") == "", \
        "the page is scroll-locked behind a closed sheet"
