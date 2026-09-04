"""🧭 The sidebar footer, in a real browser.

Two defects live here, and neither was visible in the stylesheet:

  · .wsb scrolls (18 nav items against a 900px viewport: scrollHeight 1036),
    and while the footer sat in the scroll flow the regime chips and the
    language/logout buttons were BELOW THE FOLD. You had to scroll the sidebar
    itself to reach them, and the edge you scrolled to had nothing terminating
    it — which is what "the corner looks strange" was.
  · the stylesheet has NO box-sizing reset, so `width: 100%` plus the chip's
    22px of padding and 2px of border came to 228px inside a 204px content
    box; overflow-x:hidden then sheared the pill flat on one side.

Asserted against measured geometry and SAMPLED PIXELS, never against the
stylesheet text — reading the CSS is what missed both, and it is what missed
the third one below: the fade meant to sit above the pinned edge was painting
over the very hairline that terminates it.
"""
import shutil
import threading
import time

import pytest

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="browser tests need a JS runtime")


@pytest.fixture(scope="module")
def page():
    pw = pytest.importorskip("playwright.sync_api")
    pytest.importorskip("PIL")
    import app as APP

    APP.app.config["TESTING"] = True
    port = 5398
    threading.Thread(
        target=lambda: APP.app.run(port=port, threaded=True, use_reloader=False),
        daemon=True).start()
    time.sleep(2.5)
    client = APP.app.test_client()
    with client.session_transaction() as s:
        s["_user_id"] = "1"
        s["_fresh"] = True
    with pw.sync_playwright() as p:
        browser = p.chromium.launch()
        # Deliberately SHORTER than the nav is tall, which is the whole point:
        # at 1200px the footer fits anyway and every assertion here passes on a
        # broken layout.
        pg = browser.new_page(viewport={"width": 1440, "height": 800})
        for (_d, _p, name), ck in client._cookies.items():
            pg.context.add_cookies([{"name": name, "value": ck.value,
                                     "domain": "127.0.0.1", "path": "/"}])
        for path in ("**/api/bybit", "**/api/account", "**/api/account/**"):
            pg.route(path, lambda route: route.abort())
        pg.goto(f"http://127.0.0.1:{port}/trades",
                wait_until="domcontentloaded")
        pg.wait_for_timeout(2500)
        yield pg
        browser.close()


def test_the_sidebar_is_actually_taller_than_the_viewport(page):
    """Guards every other test in this file. If the nav ever fits, a footer
    that is not pinned looks identical to one that is."""
    assert page.evaluate("""(()=>{const s=document.querySelector('.wsb');
        return s.scrollHeight > s.clientHeight;})()""")


def test_the_footer_is_pinned_to_the_bottom(page):
    got = page.evaluate("""(()=>{const f=document.querySelector('.wsb-foot');
        const r=f.getBoundingClientRect();
        return {bottom: r.bottom, vh: innerHeight, pos: getComputedStyle(f).position};})()""")
    assert got["pos"] == "sticky"
    assert abs(got["bottom"] - got["vh"]) < 2, got


def test_the_session_controls_are_reachable_without_scrolling(page):
    """They were off-screen: the footer's bottom sat at 1036 against a 900
    viewport."""
    for el in ("#wolf-lang-toggle", ".wsb-out"):
        r = page.evaluate(
            "(s)=>{const e=document.querySelector(s); const r=e.getBoundingClientRect();"
            "return {top:r.top, bottom:r.bottom, vh:innerHeight};}", el)
        assert 0 <= r["top"] and r["bottom"] <= r["vh"] + 1, (el, r)


def test_no_regime_chip_is_sheared_by_the_sidebar_edge(page):
    """width:100% + padding + border under content-box overflowed by 24px and
    overflow-x:hidden cut the pill's right end off flat."""
    got = page.evaluate("""(()=>{const s=document.querySelector('.wsb');
        const sr=s.getBoundingClientRect();
        return [...document.querySelectorAll('.wsb-foot .nav-regime')].map(e=>{
          const r=e.getBoundingClientRect();
          return {cls:e.className, over: Math.round(r.right - (sr.right - 1)),
                  w: Math.round(r.width)};});})()""")
    assert got, "no regime chips rendered — the fixture proves nothing"
    for chip in got:
        assert chip["over"] <= 0, chip


def test_the_chips_line_up_with_the_buttons_under_them(page):
    """Same left and right edge. A pill that stops short of the buttons reads
    as a different kind of mistake from one that overflows, but it is the same
    box-sizing bug with the padding pointing the other way."""
    got = page.evaluate("""(()=>{
        const q=s=>document.querySelector(s).getBoundingClientRect();
        const chip=q('.wsb-foot .nav-regime'), btn=q('#wolf-lang-toggle');
        const row=document.querySelector('.wsb-actions').getBoundingClientRect();
        return {chipL:Math.round(chip.left), chipR:Math.round(chip.right),
                rowL:Math.round(row.left), rowR:Math.round(row.right),
                btnL:Math.round(btn.left)};})()""")
    assert abs(got["chipL"] - got["rowL"]) <= 1, got
    assert abs(got["chipR"] - got["rowR"]) <= 1, got


def test_the_fade_does_not_paint_over_the_hairline_it_sits_above(page):
    """The fade exists to terminate the pinned edge, and `bottom: 100%`
    resolved against the PADDING box — putting its bottom pixel exactly on the
    border-top row, which a positioned pseudo paints over. Measured, the rule
    read (31,32,35) alone and (14,15,18) under the fade.

    Sampled, not read: the stylesheet says `border-top: 1px solid` either way.
    """
    from io import BytesIO

    from PIL import Image

    top = page.evaluate(
        "document.querySelector('.wsb-foot').getBoundingClientRect().top")

    def rule_row():
        """The border row, found by POSITION.

        This sampled an 8px strip from top-3 and took the brightest row, on the
        assumption that nothing brighter than the hairline could be in it. That
        held when the strip was empty above the footer. It is not true any
        more: the sidebar has grown past its scroll height (the docstring above
        says 1036; it is 1195 now), so a .wsb-group label now sits at top-3,
        and the fade dims it — which is the fade's entire job.

        Measured, that is exactly what the old sampling reported:

            row         0             1            2           3 <- hairline
            with fade   (31,35,42)    (23,26,32)   (10,11,15)  (31,32,35)
            without     (91,100,115)  (70,78,90)   (11,12,16)  (31,32,35)

        The hairline is IDENTICAL either way — the rule this test exists to
        protect was never broken. max() was reading the nav label above it and
        reporting the fade doing its job as the fade doing damage.

        A three-pixel window centred on the border keeps the brightest-row
        trick (which is what makes this robust to a half-pixel top) while
        excluding whatever happens to be scrolled above the footer.
        """
        buf = page.screenshot(clip={"x": 40, "y": top - 1, "width": 4,
                                    "height": 3})
        img = Image.open(BytesIO(buf)).convert("RGB")
        rows = [img.getpixel((2, y)) for y in range(img.height)]
        return max(rows, key=sum)

    with_fade = rule_row()
    page.add_style_tag(content=".wsb-foot::before{display:none!important;}")
    page.wait_for_timeout(250)
    without = rule_row()
    assert sum(with_fade) >= sum(without) - 6, (
        f"the fade dims the divider: {with_fade} under it vs {without} alone")
    # and the divider must actually be visible against the footer background
    bg = page.evaluate(
        "getComputedStyle(document.querySelector('.wsb-foot')).backgroundColor")
    assert sum(with_fade) > 60, (with_fade, bg)


def test_the_pinned_footer_is_opaque(page):
    """Nav items now scroll UNDERNEATH it. The old rgba(0,0,0,.18) let them
    read straight through, which is a worse artefact than the one pinning
    fixed — text sliding around behind the session controls.

    Probed by DYEING the nav items and looking for the dye inside the footer.
    Sampling the footer's own left padding proved nothing: no nav item reaches
    that far left, so the strip was identical whether the background was
    opaque, translucent or fully transparent — a test that passed against all
    three of the states it was meant to tell apart.
    """
    from io import BytesIO

    from PIL import Image

    page.add_style_tag(content="""
        .wsb-item, .wsb-group { background: #ff00ff !important;
                                color: #ff00ff !important; }""")
    # scrollTop 0, NOT scrollHeight. At the bottom of the scroll a sticky
    # element rests at its own natural position, so nothing is behind it and
    # the probe passes against a fully transparent footer. The overlap is
    # largest at the top of the scroll.
    page.evaluate("document.querySelector('.wsb').scrollTop = 0")
    page.wait_for_timeout(300)
    behind = page.evaluate("""(()=>{
        const f=document.querySelector('.wsb-foot').getBoundingClientRect();
        return [...document.querySelectorAll('.wsb-item')].filter(e=>{
          const r=e.getBoundingClientRect();
          return r.bottom > f.top + 2 && r.top < f.bottom - 2;}).length;})()""")
    assert behind > 0, (
        "no nav item overlaps the footer, so this proves nothing about opacity")

    box = page.evaluate("""(()=>{const f=document.querySelector('.wsb-foot');
        const r=f.getBoundingClientRect();
        return {x:0, y:Math.round(r.top+1), width:Math.round(r.width),
                height:Math.round(r.height-2)};})()""")
    buf = page.screenshot(clip=box)
    img = Image.open(BytesIO(buf)).convert("RGB")
    # Magenta means red and blue BOTH high and CLOSE TO EACH OTHER, with green
    # well behind. Without the "close to each other" clause this matched the
    # red #f87171 of a BEAR chip that lives inside the footer legitimately, and
    # the test failed on its own fixture.
    def _dye(px):
        r, g, b = px
        return r > 70 and b > 70 and abs(r - b) < 40 and g + 40 < min(r, b)

    bled = sum(1 for y in range(img.height) for x in range(img.width)
               if _dye(img.getpixel((x, y))))
    assert bled == 0, f"{bled} pixels of nav item show through the footer"

    # Guard the guard: the dye must actually be on the page, or "no bleed"
    # means "nothing was rendered". Sampled inside a real nav item that is
    # CLEAR of both the footer and its fade — a fixed offset above the footer
    # landed in the fade, where the dye is deliberately dimmed.
    above = page.evaluate("""(()=>{
        const f=document.querySelector('.wsb-foot').getBoundingClientRect();
        const items=[...document.querySelectorAll('.wsb-item')]
          .map(e=>e.getBoundingClientRect())
          .filter(r=>r.bottom < f.top - 24 && r.top > 0);
        // any item clear of the footer AND its fade will do
        if(!items.length) return null;
        const r=items[items.length-1];
        return Math.round(r.top + r.height/2) - 4;})()""")
    assert above is not None, "no nav item sits clear of the footer"
    buf2 = page.screenshot(clip={"x": 0, "y": above, "width": box["width"],
                                 "height": 8})
    img2 = Image.open(BytesIO(buf2)).convert("RGB")
    dyed = sum(1 for y in range(img2.height) for x in range(img2.width)
               if _dye(img2.getpixel((x, y))))
    assert dyed > 20, "the dye never rendered — the test above proves nothing"
