"""📱 Phone layout — the things that only fail at 390px, in a real browser.

Every defect this file pins was invisible in the source and obvious in the
rendered page:

  · a CSS rule that loses on specificity or source order is indistinguishable
    from a rule nobody wrote. `.smc-zone-pill` lost to `.cell-smc .smc-zone-pill`
    and 211 pills stayed at 9.3px; `.sect-row` lost to a SECOND `.sect-row`
    defined 1,500 lines later for /market, so two separate attempts to widen
    the sector columns changed nothing at all.
  · enlarging text without enlarging the box it sits in moves the problem
    rather than fixing it — the watchlist badge overflowed its column and the
    description ran underneath it; every sector value overflowed its cell.

So these assertions are made against computed styles and measured geometry,
never against the stylesheet text. Reading the CSS is what missed all of it.
"""
import shutil
import time

import pytest

import os

_IDX = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "templates", "index.html")

PHONE = {"width": 390, "height": 844}
pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="browser tests need a JS runtime")


def _setups_payload():
    """A deterministic 🎯 每日觀察清單 payload, built by the REAL board.

    ⚠️ Without a seed the card depends on this morning's market and on a live
    Bybit call, so every assertion about it is either vacuous or flaky. The
    readings come from strategy7.reading() on synthetic closes and the payload
    from watch_setups.board() — the shapes are the server's, never hand-typed.
    Rows are chosen for WIDTH: a long base (1000PEPE), a sub-cent price, a row
    in every tier including one inside the fire band.
    """
    import json
    import math
    import tempfile

    import strategy7 as S7
    import watch_setups as WS

    def closes(seed, drift, amp):
        return [100 * (1 + drift) ** i * (1 + amp * math.sin(i * 0.7 + seed))
                for i in range(260)]

    reads, prices = [], {}
    specs = [("BTC", 1, .003, .01, "fire"), ("1000PEPE", 2, .004, .02, 0.985),
             ("ETH", 3, .003, .015, 0.97), ("HYPE", 4, .005, .03, 0.9),
             ("DOGE", 5, .006, .08, None), ("ADA", 6, -.002, .02, None)]
    for base, seed, drift, amp, where in specs:
        cl = closes(seed, drift, amp)
        scale = 0.0000123456 if base == "1000PEPE" else 1.0
        cl = [c * scale for c in cl]
        r = S7.reading([[i, c, c, c, c, 1] for i, c in enumerate(cl)])
        r["base"], r["sym"] = base, f"{base}/USDT:USDT"
        reads.append(r)
        if where == "fire" and r.get("reachable"):
            prices[r["sym"]] = (r["fire_below"] + r["floor"]) / 2
        elif isinstance(where, float) and r.get("fire_below"):
            prices[r["sym"]] = r["fire_below"] / where
        else:
            prices[r["sym"]] = cl[-1]
    d = tempfile.mkdtemp()
    # 📈 S9: one coin holding (with an exit level) and one flat (with an entry
    # level) — the two tile shapes, built by the real detector.
    import strategy9 as S9
    s9r = []
    for base, drift in (("BTC", .004), ("ETH", -.002)):
        cl = closes(3, drift, .01)
        r = S9.reading([[1_700_000_000_000 + i * 86_400_000, c, c, c, c, 1]
                        for i, c in enumerate(cl)])
        r["base"], r["sym"] = base, f"{base}/USDT:USDT"
        s9r.append(r)
        # no price set: BTC's S7 row above is priced INSIDE its fire band on
        # purpose, and S9's tile falls back to its own reading's close
    old, old9 = WS.STATE, WS.S9_STATE
    try:
        WS.STATE = d + "/s7.json"
        WS.S9_STATE = d + "/s9.json"
        with open(WS.STATE, "w") as f:
            json.dump({"readings": reads, "readings_ts": time.time()}, f)
        with open(WS.S9_STATE, "w") as f:
            json.dump({"readings": s9r, "readings_ts": time.time()}, f)
        return json.dumps(WS.board(prices=prices), ensure_ascii=False)
    finally:
        WS.STATE, WS.S9_STATE = old, old9


@pytest.fixture(scope="module")
def page(live_port):
    pw = pytest.importorskip("playwright.sync_api")
    import app as APP

    APP.app.config["TESTING"] = True
    setups = _setups_payload()
    port = live_port

    client = APP.app.test_client()
    with client.session_transaction() as s:
        s["_user_id"] = "1"
        s["_fresh"] = True

    with pw.sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport=PHONE, is_mobile=True, has_touch=True)
        for (_d, _p, name), ck in client._cookies.items():
            pg.context.add_cookies([{"name": name, "value": ck.value,
                                     "domain": "127.0.0.1", "path": "/"}])
        # The page is MODULE-scoped and keeps polling for the whole file. The
        # conftest guard that blocks strategy3_exec.client() is FUNCTION-scoped,
        # so in the gap between two tests it is briefly unpatched — and a poll
        # landing in that gap made a REAL Bybit call with the live keys and
        # cached the result for 5s, which the next test inherited. That is how
        # test_s1_bybit_mirror started failing at random without being touched.
        #
        # A layout test has no business asking for account data at all, so the
        # account endpoints are refused at the browser instead of relying on
        # the timing working out. The cards render their error state, which is
        # a layout worth checking anyway.
        for path in ("**/api/bybit", "**/api/account", "**/api/account/**",
                     "**/api/performance*"):
            pg.route(path, lambda route: route.abort())

        # 🧩 板塊 IS PINNED, for the same reason _setups_payload pins the
        # watchlist: /api/sectors fetches 300 tickers from a live exchange, so
        # on a rate limit the card renders its empty state and every sector
        # assertion below passes by having nothing to measure — or fails for a
        # reason that has nothing to do with the layout. The names here are
        # deliberately among the widest the board can produce, so the clipping
        # checks stay worth making.
        import json as _json
        pg.route("**/api/sectors*", lambda route: route.fulfill(
            status=200, content_type="application/json",
            body=_json.dumps({
                "sectors": [
                    {"sector": "比特幣生態", "sector_en": "Bitcoin Ecosystem",
                     "n": 4, "up": 3, "median": -20.85, "mean": -2.35,
                     "best": {"base": "1000BONK", "change_pct": 6.10},
                     "worst": {"base": "AKE", "change_pct": -21.52},
                     "volume_usdt": 1234567890,
                     "members": [
                         {"base": "1000BONK", "change_pct": 6.10,
                          "price": 0.0000123456, "volume_usdt": 12300000},
                         {"base": "ONG", "change_pct": 5.09, "price": 1.4502,
                          "volume_usdt": 8900000},
                         {"base": "WLFI", "change_pct": -0.90, "price": 0.1876,
                          "volume_usdt": 4500000},
                         {"base": "AKE", "change_pct": -21.52, "price": 0.0092,
                          "volume_usdt": 990000}]},
                    {"sector": "新幣 / 話題", "sector_en": "New / Narrative",
                     "n": 3, "up": 0, "median": -3.40, "mean": -3.80,
                     "best": {"base": "WIF", "change_pct": -1.20},
                     "worst": {"base": "PEPE", "change_pct": -6.40},
                     "volume_usdt": 456789000,
                     "members": [
                         {"base": "WIF", "change_pct": -1.20, "price": 0.7712,
                          "volume_usdt": 3300000},
                         {"base": "PEPE", "change_pct": -6.40, "price": 0.0000087,
                          "volume_usdt": 2100000},
                         {"base": "SUI", "change_pct": -3.40, "price": 1.2345,
                          "volume_usdt": 1800000}]}],
                "universe": 120, "unmapped": 39, "coverage_pct": 68,
                "excluded_tradfi": 39}, ensure_ascii=False)))
        pg.route("**/api/setups*", lambda route: route.fulfill(
            status=200, content_type="application/json", body=setups))
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded")
        pg.wait_for_timeout(5000)
        pg.errors = errors
        yield pg
        browser.close()


def test_the_page_does_not_scroll_sideways(page):
    assert not page.evaluate(
        "document.documentElement.scrollWidth > document.documentElement.clientWidth + 1")


def test_no_javascript_errors(page):
    assert not page.errors, page.errors


def test_nothing_is_clipped_inside_its_cell(page):
    """scrollWidth > clientWidth means the text is wider than the box holding
    it. Every sector value was in that state at 46px, twice, while the rule
    meant to fix it sat in the file doing nothing."""
    clipped = page.evaluate("""() => {
        const out = [];
        document.querySelectorAll(
          '#sector-body .sect-val, #sector-body .sect-name, .ws-nm b, .ws-od b'
        ).forEach(e => {
          if (e.scrollWidth > e.clientWidth + 1)
            out.push((e.className||'') + ': ' + e.textContent.trim().slice(0, 24));
        });
        return out; }""")
    assert not clipped, f"text wider than its cell: {clipped}"


def test_the_watchlist_actually_has_rows_to_measure(page):
    """Every other watchlist assertion here is vacuous without this one."""
    n = page.eval_on_selector_all(".ws-row", "e => e.length")
    assert n >= 4, f"the S7 board rendered {n} rows — the checks below measure nothing"
    bases = page.eval_on_selector_all(".ws-nm b", "e => e.map(x => x.textContent)")
    assert "1000PEPE" in bases, f"the panel is not reading the fixture: {bases[:6]}"
    assert page.eval_on_selector_all(".ws-row.fire", "e => e.length") >= 1, \
        "no row inside the fire band — the loudest state on the card is unmeasured"
    assert page.eval_on_selector_all(".ws-map circle", "e => e.length") >= 5


def test_the_s9_strip_renders_both_tile_shapes(page):
    """The strip is the top of the card; a holding coin and a flat coin have
    different lines, and both must fit a phone."""
    # Scoped to the watch card: the 👑 card draws its own BTC/ETH tiles with the
    # same class, and this test is about THIS strip.
    tiles = page.eval_on_selector_all('[data-card="watch"] .s9-c', "e => e.map(x => x.textContent)")
    assert len(tiles) == 2, f"expected BTC and ETH tiles, got {tiles}"
    joined = " ".join(tiles)
    assert ("出場" in joined or "exit" in joined) and ("進場" in joined or "entry" in joined)
    over = page.evaluate("""() => [...document.querySelectorAll('.s9-c, .s9-c *')]
        .filter(e => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflow !== 'visible')
        .map(e => e.className).slice(0, 5)""")
    assert not over, over


def test_the_evidence_panels_come_after_the_list_on_a_phone(page):
    """On a desktop they fill the column under the radar; on a phone they must
    not push the list — the thing you came to read — further down."""
    pos = page.evaluate("""() => {
        const b = document.querySelector('.ws-b');
        const boxes = [...document.querySelectorAll('.ws-colL .ws-box, .ws-colR .ws-box')];
        if (!b || !boxes.length) return null;
        const card = document.querySelector('[data-card="watch"]').getBoundingClientRect();
        return {b: b.getBoundingClientRect().bottom,
                first: Math.min(...boxes.map(x => x.getBoundingClientRect().top)),
                over: boxes.filter(x => x.getBoundingClientRect().right > card.right + 1).length}; }""")
    assert pos, "the evidence panels did not render"
    assert pos["first"] >= pos["b"] - 1, "an evidence panel sits above the list on a phone"
    assert pos["over"] == 0, "an evidence panel overflows the card"


def test_nothing_in_a_watchlist_row_overlaps_anything_else(page):
    """No two cells of a row may occupy the same pixels — checked against every
    pair, because an oversized cell can overflow in either direction."""
    bad = page.evaluate("""() => {
        const out = [];
        [...document.querySelectorAll('.ws-row')].slice(0, 8).forEach((row, ri) => {
          const cells = [...row.children]
            .filter(c => c.getBoundingClientRect().width > 0)
            .map(c => ({n: c.className, r: c.getBoundingClientRect()}));
          for (let i = 0; i < cells.length; i++)
            for (let j = i + 1; j < cells.length; j++) {
              const a = cells[i].r, b = cells[j].r;
              if (a.right > b.left + 1 && a.left < b.right - 1 &&
                  a.bottom > b.top + 1 && a.top < b.bottom - 1)
                out.push(`row ${ri}: ${cells[i].n} over ${cells[j].n}`);
            }
        });
        return out; }""")
    assert not bad, f"cells overlap: {bad[:5]}"


def test_no_watchlist_cell_hangs_off_the_edge_of_its_row(page):
    """Overlap cannot see a cell that overflows into empty space; this can."""
    out = page.evaluate("""() => {
        const bad = [];
        document.querySelectorAll('.ws-row, .ws-hero, .ws-ev').forEach(row => {
          const rr = row.getBoundingClientRect();
          [...row.querySelectorAll('*')].forEach(c => {
            const r = c.getBoundingClientRect();
            if (r.width && (r.left < rr.left - 1 || r.right > rr.right + 1))
              bad.push((c.className || c.tagName) + ' :: ' +
                       c.textContent.trim().slice(0, 18));
          });
        });
        return bad; }""")
    assert not out, f"watchlist cells outside their row: {out[:5]}"


def test_the_watchlist_odds_stay_on_the_first_line(page):
    """The odds are the reason to look at the row, and a row that pushes them
    under the track is a different card."""
    off = page.evaluate("""() => {
        const bad = [];
        [...document.querySelectorAll('.ws-row')].slice(0, 6).forEach((row, i) => {
          const nm = row.querySelector('.ws-nm b'), od = row.querySelector('.ws-od');
          if (!nm || !od) return;
          const b = nm.getBoundingClientRect(), m = od.getBoundingClientRect();
          if (m.top >= b.bottom + 4) bad.push('row ' + i + ' dropped the odds');
        });
        return bad; }""")
    assert not off, off


def test_the_sector_rows_open_to_show_their_coins(page):
    """A median over N coins is a summary of a bucket you cannot open. Asked
    for 2026-08-21, and still the property being held here — what changed on
    2026-09-21 is WHERE the coins appear.

    They used to unfold inline. Twenty-nine of them opening inside a dashboard
    row pushed every panel below it off the screen, and a list that long has
    nowhere to put a price. A sector row now opens a sheet, which has room for
    the price and the turnover as well as the name.
    """
    page.eval_on_selector('[data-card="sectors"]', "e => e.scrollIntoView()")
    # The row, not a sleep: /api/sectors fetches 300 tickers and how long that
    # takes is a property of the machine, not of the page being correct.
    page.wait_for_selector("#sector-body .sect-row", timeout=45000)
    assert page.evaluate("document.getElementById('ssheet').hidden") is True, \
        "the sheet was open before anything was tapped"

    page.eval_on_selector_all("#sector-body .sect-row", "e => e[0].click()")
    page.wait_for_selector("#ssheet .ss-r", timeout=15000)
    try:
        assert page.evaluate("document.getElementById('ssheet').hidden") is False, \
            "tapping a sector opened nothing"
        coins = page.eval_on_selector_all(
            ".ss-r", "e => e.map(x => x.getAttribute('data-base'))")
        assert coins, "the sheet listed no coins"
        assert all(c for c in coins), coins
    finally:
        page.keyboard.press("Escape")
        page.wait_for_timeout(250)


def test_tapping_a_coin_reaches_that_coin(page):
    """The old inline list had to survive a tap on one of its links; the sheet
    deliberately closes and hands the coin to wolfCoinPopout — the same modal
    every other board on this page opens a coin with, so there is one coin
    view rather than a second that drifts from it."""
    page.wait_for_selector("#sector-body .sect-row", timeout=45000)
    page.eval_on_selector_all("#sector-body .sect-row", "e => e[0].click()")
    page.wait_for_selector("#ssheet .ss-r", timeout=15000)
    page.eval_on_selector(".ss-r", "e => e.click()")
    page.wait_for_timeout(800)
    try:
        assert page.evaluate(
            "document.getElementById('coin-modal').classList.contains('on')"), \
            "tapping a coin did not open its analysis"
    finally:
        page.evaluate("""() => { const m = document.getElementById('coin-modal');
            const b = m.querySelector('[data-close]'); if (b) b.click(); }""")
        page.wait_for_timeout(300)


def test_the_navigator_is_one_scrollable_strip(page):
    """It used to wrap into three labelled rows and cost 183px before any
    data. One strip that scrolls sideways is 54px.

    SCROLLED TO TOP FIRST, and that is not incidental. `page` is module-scoped,
    so whichever test ran before this one leaves the viewport where it stopped
    — and since 2026-09-14 the navigator DOCKS: once it leaves its natural
    place it collapses to a one-line bar. Measuring it mid-page therefore
    measured a hidden element (scrollWidth and clientWidth both 0), which read
    as "the strip no longer scrolls". The strip is what this test is about, so
    it is measured where the strip lives.
    """
    # `behavior: 'instant'`, because this page sets `html { scroll-behavior:
    # smooth }`. A plain scrollTo ANIMATES, and measuring 400ms later caught it
    # mid-flight at y=626 — still docked, navigator still collapsed, and the
    # failure looked like a layout bug rather than a test racing an animation.
    page.evaluate("() => window.scrollTo({top: 0, behavior: 'instant'})")
    page.wait_for_timeout(500)
    nav = page.evaluate("""() => {
        const n = document.getElementById('zones-nav');
        if (!n) return null;
        return {h: Math.round(n.getBoundingClientRect().height),
                scrolls: n.scrollWidth > n.clientWidth + 1,
                y: Math.round(window.scrollY)}; }""")
    assert nav, "the 專區 navigator is gone"
    assert nav["h"] <= 80, f"navigator is {nav['h']}px — it is wrapping again"
    assert nav["y"] == 0, f"the page did not settle at the top: {nav}"
    assert nav["scrolls"], "the strip no longer scrolls, so tabs are unreachable"


def test_the_navigator_is_still_reachable_once_it_is_scrolled_past(page):
    """The other half of the same decision, and the reason the dock exists.

    The board is twenty-one panels in one scroll and the navigator sat only at
    the very top: the moment you were deep enough to need it, it was gone. So
    it sticks, collapsed, and opens in place. Without this test the dock could
    silently stop docking and the only symptom would be the old problem coming
    back.
    """
    page.evaluate("() => window.scrollTo({top: 2600, behavior: 'instant'})")
    page.wait_for_timeout(600)
    st = page.evaluate("""() => {
        const d = document.getElementById('zn-dock');
        if (!d) return null;
        const bar = document.getElementById('zn-now');
        const r = d.getBoundingClientRect();
        return {stuck: d.classList.contains('stuck'),
                top: Math.round(r.top),
                barH: bar ? Math.round(bar.getBoundingClientRect().height) : 0,
                label: (document.getElementById('zn-now-txt') || {}).textContent || ''}; }""")
    assert st, "the dock is gone"
    assert st["stuck"], "the navigator did not dock when scrolled past"
    # Below the fixed 52px top bar on a phone, never behind it.
    assert st["top"] >= 40, f"the dock sits at {st['top']}px, under the fixed bar"
    assert st["barH"] >= 32, f"the dock button is {st['barH']}px, under the touch floor"
    assert st["label"].strip(), "the dock does not say where you are"

    # ...and one tap brings the whole navigator back, in place.
    page.evaluate("() => document.getElementById('zn-now').click()")
    page.wait_for_timeout(400)
    assert page.evaluate("""() => {
        const n = document.getElementById('zones-nav');
        return getComputedStyle(n).display !== 'none' &&
               n.getBoundingClientRect().height > 0; }"""), \
        "tapping the dock did not reopen the navigator"
    # Leave the page where the next test expects to find it.
    page.evaluate("() => { document.getElementById('zn-dock').classList.remove('open');"
                  "        window.scrollTo({top: 0, behavior: 'instant'}); }")
    page.wait_for_timeout(400)


def test_searching_a_coin_shows_only_the_boards_that_name_it(page):
    """🔎 The board names one coin on up to ten panels and there was no way to
    ask where. Indexed on a[href^="/coin/"], which every panel already emits.

    The count has to match what is on SCREEN. Two ways it did not, both fixed
    here and both worth a guard:
      · the layout editor hides a panel with an injected display:none and no
        class to test for, so hidden panels were counted — the bar promised
        「6 個看板」 over four.
      · 板塊 keeps its coins inside collapsed rows, so matches were counted
        where nobody could see them.
    """
    page.evaluate("() => window.scrollTo({top: 0, behavior: 'instant'})")
    page.wait_for_timeout(300)
    base = page.evaluate("""() => {
        const a = [...document.querySelectorAll('a[href^="/coin/"]')]
            .filter(x => x.offsetParent !== null);
        return a.length ? decodeURIComponent(a[0].getAttribute('href').slice(6)) : null; }""")
    if not base:
        pytest.skip("no coin links on the board in this fixture")
    page.fill("#zn-q", base)
    page.wait_for_timeout(500)
    r = page.evaluate("""() => {
        const shown = [...document.querySelectorAll('.page-wrap > [data-card]')]
            .filter(p => getComputedStyle(p).display !== 'none');
        const hits = [...document.querySelectorAll('.zn-hit')]
            .filter(a => a.offsetParent !== null);
        const n = document.getElementById('zn-qn').textContent;
        return {panels: shown.length, hits: hits.length,
                label: n, num: parseInt(n, 10)}; }""")
    assert r["panels"] > 0, f"searching {base} hid every board"
    assert r["hits"] > 0, "nothing was highlighted"
    assert r["num"] == r["panels"], (
        f"the bar says {r['label']!r} but {r['panels']} boards are on screen")

    # a miss says so rather than showing an empty board with no explanation
    page.fill("#zn-q", "ZZQQNOPE")
    page.wait_for_timeout(400)
    assert page.evaluate(
        "() => document.getElementById('zn-qn').textContent").strip(), \
        "a search with no match says nothing at all"

    # clearing restores the board exactly
    before = page.evaluate(
        "() => document.querySelectorAll('.page-wrap > [data-card]').length")
    page.evaluate("() => document.getElementById('zn-qx').click()")
    page.wait_for_timeout(400)
    after = page.evaluate("""() => ({
        searching: document.body.classList.contains('coin-searching'),
        hits: document.querySelectorAll('.zn-hit').length,
        total: document.querySelectorAll('.page-wrap > [data-card]').length })""")
    assert not after["searching"] and after["hits"] == 0
    assert after["total"] == before, "clearing the search lost a panel"


def test_the_slash_shortcut_is_not_claimed_twice(page):
    """#pgs-q (分析幣種, which NAVIGATES to a coin page) has owned "/" since
    before the board filter existed. A second handler was added for the filter
    box and lost — registered earlier, so the other one ran last and stole the
    focus, leaving a shortcut that looked broken. One key, one owner."""
    src = open(_IDX, encoding="utf-8").read()
    assert src.count("if (e.key !== '/'") == 1, \
        "two handlers claim the / shortcut again"


def test_text_is_readable(page):
    """Roughly 1,000 elements sat under 11px before this pass — 212 at 8.6px,
    207 at 8.8px. 57 remain under 10px: a scattered tail of one-off labels,
    each 2-14 elements, in cards this pass did not restyle.

    So the bound is a REGRESSION bound, not a claim of perfection. It sits
    above what is there today and far below what was there before, which
    makes it fail if the phone rules stop applying — the failure that
    actually happened three times while writing them, because a rule that
    loses on specificity is invisible in the source."""
    tiny = page.evaluate("""() => {
        let n = 0;
        document.querySelectorAll('*').forEach(e => {
          if (!e.children.length && (e.textContent || '').trim()) {
            const fs = parseFloat(getComputedStyle(e).fontSize);
            if (fs > 0 && fs < 10) n++;
          }});
        return n; }""")
    # 83 → 39 on 2026-08-24, when a 10px floor was added for phones. The
    # ceiling tracks the real number rather than sitting far above it: the
    # last one drifted to 83 without failing, which is the whole failure mode
    # a slack threshold has.
    assert tiny <= 45, f"{tiny} elements under 10px — the phone pass has regressed"


def test_controls_are_thumb_sized(page):
    """44px is the documented target; 32 is the floor this asserts, because a
    handful of inline links legitimately sit below it."""
    small = page.evaluate("""() => {
        let n = 0;
        document.querySelectorAll('.zn-tab, .zn-all, .sect-coin').forEach(e => {
          const r = e.getBoundingClientRect();
          if (r.width > 0 && r.height > 0 && r.height < 32) n++;
        });
        return n; }""")
    assert small == 0, f"{small} navigation/coin controls under 32px tall"


def test_no_signal_card_value_overflows_its_column(page):
    """The constraint that pins .sig-card's width, measured rather than assumed.

    .sig-rows is a two-column grid of stacked label/value pairs, and the values
    are prices. On 2026-09-08 the widest rendered value was
    「$0.0045212 (−7.43%)」 at 138px against a 140px column — two pixels of
    headroom — so the card could not be narrowed at all without the stop price
    printing over the word 目標, which is the defect .sig-r's own comment
    records from the previous time.

    The percentage then moved into the LABEL, the widest value dropped to 77px
    and the card went 318 -> 282. This is the guard that says whether that is
    still true, on the live board, at the size a phone actually renders. It
    measures TEXT width with a Range, not the element box, because a value that
    overflows still reports its column's width.
    """
    over = page.evaluate("""() => {
        const bad = [];
        document.querySelectorAll('.sig-card .sig-r').forEach(r => {
            const col = r.getBoundingClientRect().width;
            r.querySelectorAll('b, span').forEach(el => {
                const rg = document.createRange();
                rg.selectNodeContents(el);
                const w = rg.getBoundingClientRect().width;
                if (w > col + 1) bad.push({
                    text: el.textContent.trim().slice(0, 28),
                    text_w: Math.round(w), col_w: Math.round(col)});
            });
        });
        return bad.slice(0, 8);
    }""")
    assert not over, (
        "a card value is wider than the column holding it — the card was "
        f"narrowed past what its content allows: {over}")
