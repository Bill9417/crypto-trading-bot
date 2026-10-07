"""⚡ 一頁重點 — the floating button and the sheet it opens.

The dashboard is ~6,700px of panels. This answers "what is worth knowing right
now" without scrolling any of it, and it OWNS no data: every number in the
sheet is fetched from the same endpoints the panels use, on open only, so it
cannot drift from the board behind it.

What these tests actually guard is the DIALOG CONTRACT, which is the part that
breaks silently and strands a user:

  · it must close — a sheet that eats Escape and the backdrop is a trap
  · body scroll must come back — leaving overflow:hidden locks the whole page
    behind an invisible element, and nothing on screen says why
  · focus must go back where it came from — a dialog that drops focus onto
    <body> loses a keyboard user their place entirely
"""
import os
import shutil
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PORT = None      # set by the page fixture from conftest's live_port
pytestmark = pytest.mark.skipif(shutil.which("node") is None,
                                reason="browser tests need a JS runtime")


@pytest.fixture(scope="module")
def page(live_port):
    pw = pytest.importorskip("playwright.sync_api")
    import app as APP
    APP.app.config["TESTING"] = True
    global PORT
    PORT = live_port
    client = APP.app.test_client()
    with client.session_transaction() as s:
        s["_user_id"] = "1"
        s["_fresh"] = True
    with pw.sync_playwright() as p:
        br = p.chromium.launch()
        ctx = br.new_context(viewport={"width": 390, "height": 844},
                             is_mobile=True, has_touch=True)
        pg = ctx.new_page()
        # ⚠️ REAL TOUCH EVENTS, via CDP. Playwright's mouse API on a touch
        # viewport produces pointerdown → ONE pointermove → pointercancel: the
        # browser reclaims the gesture, so a mouse-driven "drag" here moves the
        # button a few pixels and stops. That is an artefact of driving a touch
        # device with a mouse, and testing through it would have measured the
        # harness rather than the page.
        pg.cdp = ctx.new_cdp_session(pg)
        for (_d, _p, name), ck in client._cookies.items():
            pg.context.add_cookies([{"name": name, "value": ck.value,
                                     "domain": "127.0.0.1", "path": "/"}])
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
        pg.wait_for_timeout(5000)
        pg.errors = errs
        yield pg
        br.close()


def test_the_sheet_starts_closed(page):
    assert page.evaluate("document.getElementById('fab-sheet').hidden") is True
    assert page.evaluate("document.getElementById('fab').getAttribute('aria-expanded')") == "false"


def test_the_button_clears_the_touch_floor(page):
    h = page.evaluate("document.getElementById('fab').getBoundingClientRect().height")
    w = page.evaluate("document.getElementById('fab').getBoundingClientRect().width")
    assert h >= 44 and w >= 44, f"{w}x{h} — a primary action below the thumb floor"


def test_it_opens_and_the_sheet_is_fully_on_screen(page):
    page.click("#fab")
    page.wait_for_timeout(2200)
    try:
        assert page.evaluate("document.getElementById('fab-sheet').hidden") is False
        assert page.evaluate("""(() => {
            const r = document.querySelector('.fs-win').getBoundingClientRect();
            return r.top >= -1 && r.bottom <= window.innerHeight + 1
                   && r.left >= -1 && r.right <= window.innerWidth + 1; })()"""), \
            "the sheet hangs off the viewport"
        # It has to actually contain the three readings, not just open.
        txt = page.evaluate("document.getElementById('fs-body').innerText")
        assert len(txt.strip()) > 40, f"the sheet opened empty: {txt!r}"
        assert page.evaluate(
            "document.querySelectorAll('#fs-body .fs-sec').length") == 3
    finally:
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)


def test_escape_closes_it_and_gives_focus_back(page):
    page.click("#fab")
    page.wait_for_timeout(1800)
    assert page.evaluate("document.activeElement.className").startswith("fs-x"), \
        "focus never entered the dialog"
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    assert page.evaluate("document.getElementById('fab-sheet').hidden") is True
    assert page.evaluate("document.activeElement.id") == "fab", \
        "focus was dropped instead of returned"


def test_the_backdrop_closes_it(page):
    page.click("#fab")
    page.wait_for_timeout(1800)
    page.evaluate("document.querySelector('.fs-back').click()")
    page.wait_for_timeout(300)
    assert page.evaluate("document.getElementById('fab-sheet').hidden") is True


def test_closing_gives_the_page_its_scroll_back(page):
    """The failure this catches is invisible: the sheet closes, and the page
    behind it silently refuses to scroll for the rest of the session."""
    page.click("#fab")
    page.wait_for_timeout(1500)
    assert page.evaluate("document.body.style.overflow") == "hidden"
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    assert page.evaluate("document.body.style.overflow") == "", \
        "the page is still scroll-locked behind a closed sheet"


def test_nothing_in_the_sheet_is_clipped_or_below_the_floors(page):
    page.click("#fab")
    page.wait_for_timeout(2200)
    try:
        clipped = page.evaluate("""[...document.querySelectorAll(
            '.fs-tag,.fs-w,.fs-line,.fs-score,.fs-more')]
            .filter(e => e.scrollWidth > e.clientWidth + 1)
            .map(e => e.className + ': ' + e.textContent.trim().slice(0,24))""")
        assert not clipped, clipped
        small = page.evaluate("""Math.min(...[...document.querySelectorAll('.fs-win *')]
            .map(e => parseFloat(getComputedStyle(e).fontSize)).filter(Boolean))""")
        assert small >= 10.8, f"{small}px is under the phone type floor"
        tiny = page.evaluate("""[...document.querySelectorAll('.fs-win a,.fs-win button')]
            .filter(e => { const b = e.getBoundingClientRect();
                           return b.width > 0 && b.height < 32; })
            .map(e => e.className + ' ' + Math.round(e.getBoundingClientRect().height))""")
        assert not tiny, tiny
    finally:
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)


def test_the_page_logged_no_javascript_errors(page):
    assert not page.errors, page.errors


def test_the_button_does_not_share_a_corner_with_the_failure_banner(page):
    """feedhealth.js parks its warning at bottom-right, z-index 9998.

    The FAB was there first and the banner simply covered it — so the moment a
    data source actually broke, the shortcut stopped responding, which is the
    worst possible moment to lose it. Playwright found this as "intercepts
    pointer events"; a person would have found it as a button that does
    nothing.

    Raising the FAB above the banner would have hidden the warning instead, so
    the warning gets its own lane above the phone control. This test keeps
    both actions visible and tappable.
    """
    page.evaluate("""() => {
        const e = document.getElementById('wolf-feed-health');
        if (e) { e.style.display = 'block';
                 e.textContent = '⚠ 3 個資料來源載入失敗 — 點一下看細節'; }
    }""")
    page.wait_for_timeout(250)
    try:
        overlap = page.evaluate("""() => {
            const f = document.getElementById('fab').getBoundingClientRect();
            const b = document.getElementById('wolf-feed-health');
            if (!b || b.style.display === 'none') return false;
            const r = b.getBoundingClientRect();
            if (!r.width) return false;
            return !(f.right < r.left || f.left > r.right ||
                     f.bottom < r.top || f.top > r.bottom);
        }""")
        assert not overlap, "the warning banner is sitting on top of the FAB again"
        lane = page.evaluate("""() => {
            const f = document.getElementById('fab').getBoundingClientRect();
            const b = document.getElementById('wolf-feed-health').getBoundingClientRect();
            return {warningBottom: Math.round(b.bottom), fabTop: Math.round(f.top)};
        }""")
        assert lane["warningBottom"] <= lane["fabTop"] - 8, \
            f"the warning has no visual lane above the FAB: {lane}"
        # The real question is not geometry but whether the tap lands.
        hit = page.evaluate("""() => {
            const f = document.getElementById('fab').getBoundingClientRect();
            const el = document.elementFromPoint(f.left + f.width / 2,
                                                 f.top + f.height / 2);
            return el ? (el.closest('#fab') ? 'fab' : (el.id || el.className)) : null;
        }""")
        assert hit == "fab", f"something else is on top of the FAB: {hit}"
    finally:
        page.evaluate("""() => { const e = document.getElementById('wolf-feed-health');
                                 if (e) e.style.display = 'none'; }""")


# ── draggable, the way AssistiveTouch is ────────────────────────────────────
def _drag(page, to_x, to_y):
    """One finger, from the middle of the button to (to_x, to_y)."""
    b = page.evaluate("""(() => { const r = document.getElementById('fab')
        .getBoundingClientRect(); return {x: r.left + r.width/2, y: r.top + r.height/2}; })()""")
    page.cdp.send("Input.dispatchTouchEvent",
                  {"type": "touchStart", "touchPoints": [{"x": b["x"], "y": b["y"]}]})
    for k in range(1, 9):
        page.cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [
            {"x": b["x"] + k * (to_x - b["x"]) / 8,
             "y": b["y"] + k * (to_y - b["y"]) / 8}]})
        page.wait_for_timeout(16)
    page.cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    page.wait_for_timeout(350)


def _tap(page):
    r = page.evaluate("""(() => { const r = document.getElementById('fab')
        .getBoundingClientRect(); return {x: r.left + r.width/2, y: r.top + r.height/2}; })()""")
    page.cdp.send("Input.dispatchTouchEvent",
                  {"type": "touchStart", "touchPoints": [{"x": r["x"], "y": r["y"]}]})
    page.cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    page.wait_for_timeout(1500)


def _fab(page):
    return page.evaluate("""(() => { const r = document.getElementById('fab')
        .getBoundingClientRect();
        return {l: Math.round(r.left), t: Math.round(r.top),
                w: Math.round(r.width), h: Math.round(r.height)}; })()""")


@pytest.fixture
def _reset(page):
    """Each drag test starts from the default corner and leaves it there.

    The page fixture is module-scoped, so a test that drags the button and
    walks away changes where every later test finds it.
    """
    yield
    page.evaluate("""() => {
        try { localStorage.removeItem('wolfFabPos'); } catch (e) {}
        const b = document.getElementById('fab');
        b.style.left = b.style.top = b.style.right = b.style.bottom = '';
    }""")
    page.wait_for_timeout(120)


def test_dragging_moves_it_and_does_not_open_the_sheet(page, _reset):
    """A drag is not a tap. Without the threshold and the swallowed click,
    every reposition also opens the sheet on top of the thing being placed."""
    before = _fab(page)
    _drag(page, 300, 380)
    after = _fab(page)
    assert (after["l"], after["t"]) != (before["l"], before["t"]), "it did not move"
    assert page.evaluate("document.getElementById('fab-sheet').hidden") is True,         "the drag opened the sheet"


def test_a_tap_still_opens_it_after_a_drag(page, _reset):
    _drag(page, 300, 380)
    _tap(page)
    try:
        assert page.evaluate("document.getElementById('fab-sheet').hidden") is False
    finally:
        page.keyboard.press("Escape")
        page.wait_for_timeout(250)


def test_it_snaps_to_an_edge(page, _reset):
    """A button parked mid-screen covers content and looks dropped rather
    than placed."""
    _drag(page, page.viewport_size["width"] * 0.62, 380)
    f = _fab(page)
    w = page.viewport_size["width"]
    near_left = f["l"] <= 16
    near_right = abs((f["l"] + f["w"]) - w) <= 16
    assert near_left or near_right, f"left={f['l']} width={f['w']} viewport={w}"


def test_the_position_survives_a_reload(page, _reset):
    _drag(page, 300, 300)
    want = _fab(page)
    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(3500)
    got = _fab(page)
    assert abs(got["t"] - want["t"]) <= 4 and abs(got["l"] - want["l"]) <= 4, (want, got)


def test_it_cannot_be_left_off_screen(page, _reset):
    """Dragged to the bottom of a tall window, then the window shrinks — a
    button that stays where it was is simply gone."""
    _drag(page, 300, 780)
    page.set_viewport_size({"width": 420, "height": 460})
    page.wait_for_timeout(500)
    f = _fab(page)
    try:
        assert f["l"] >= 0 and f["t"] >= 0
        assert f["l"] + f["w"] <= 420 and f["t"] + f["h"] <= 460, f
    finally:
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(300)


@pytest.mark.parametrize("y", [40, 300, 520, 760])
def test_the_sheet_fits_wherever_the_button_is(page, _reset, y):
    """Anchoring the sheet above the button unconditionally put it off the top
    of the screen the moment the button could be dragged up."""
    page.set_viewport_size({"width": 1200, "height": 860})
    page.wait_for_timeout(300)
    try:
        _drag(page, 1100, y)
        _tap(page)
        fits = page.evaluate("""(() => {
            const s = document.getElementById('fab-sheet');
            if (s.hidden) return null;
            const w = document.querySelector('.fs-win').getBoundingClientRect();
            return w.top >= -1 && w.bottom <= window.innerHeight + 1
                && w.left >= -1 && w.right <= window.innerWidth + 1; })()""")
        assert fits is True, f"sheet does not fit with the button at y≈{y}"
    finally:
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(300)


def test_it_can_never_be_dragged_behind_the_navigation(page, _reset):
    """The owner's bug: drag it onto the sidebar and it is gone for good.

    The rail is position:fixed at z-index 900 and this button sits at 870 —
    deliberately, so the nav backdrop dims it — which means anything dropped
    under the rail is not merely overlapped, it is unreachable. A left-snap
    landed at x=12, so the FIRST drag to the left edge on a wide screen posted
    the button behind the sidebar with no way to get it back.

    The bounds are measured from the live chrome rather than from --wsb-w, so
    a collapsed rail or a different width still gives the right answer.
    """
    page.set_viewport_size({"width": 1280, "height": 820})
    page.wait_for_timeout(400)
    try:
        _drag(page, 4, 320)                    # hard into the rail
        f = _fab(page)
        rail = page.evaluate("""(() => { const e = document.querySelector('.wsb');
            if (!e) return 0; const r = e.getBoundingClientRect();
            return (r.width && r.right > 0) ? r.right : 0; })()""")
        assert f["l"] >= rail, f"the button is behind the sidebar: {f} vs rail {rail}"
        assert page.evaluate("""(() => {
            const r = document.getElementById('fab').getBoundingClientRect();
            const e = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2);
            return !!(e && e.closest('#fab')); })()"""), "it is covered — nothing can grab it"
    finally:
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(300)


def test_a_position_saved_under_the_sidebar_heals_itself(page):
    """Anyone who already lost their button must get it back on next load,
    not be stuck with a dead preference."""
    page.set_viewport_size({"width": 1280, "height": 820})
    page.evaluate("""() => { try { localStorage.setItem('wolfFabPos',
        JSON.stringify({x: 2, y: 300})); } catch (e) {} }""")
    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(3500)
    try:
        f = _fab(page)
        rail = page.evaluate("""(() => { const e = document.querySelector('.wsb');
            if (!e) return 0; const r = e.getBoundingClientRect();
            return (r.width && r.right > 0) ? r.right : 0; })()""")
        assert f["l"] >= rail, f"still stranded at {f}"
    finally:
        page.evaluate("""() => { try { localStorage.removeItem('wolfFabPos'); } catch (e) {} }""")
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(300)
