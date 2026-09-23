"""Touch-target and type-size floors, measured in a real browser.

Both of these are invisible on a desktop and painful on a phone, which is how
they accumulated: 353 trade-log symbol links were 14px tall inside 34px cells,
and text ran down to 8.3px on the dashboard. Neither shows up in a screenshot
review at 1440px, and neither throws an error, so only a measurement catches
them.

WHY THESE NUMBERS

  32px touch targets. Apple asks for 44pt and Google for 48dp; this codebase
    is a dense data console and 44px everywhere would double the height of
    every table. 32px is the compromise actually shipped — comfortably hittable
    while keeping the tables dense — and the point of the test is that nothing
    slips BELOW it, not that 32 is ideal.

  10.8px type. The repo's small-label size is 0.68rem (10.88px) and it is used
    ~500 times, so it is the design's own floor; everything that had drifted
    under it was raised to it. .coin is exempt: it is a 26px avatar circle
    holding two-letter ticker initials, a glyph rather than prose, and it
    cannot grow without bursting its circle.

Needs the dev server up; skipped otherwise, so this never blocks the pre-flight
gate on a machine that is not running one.
"""
import os
import socket
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PAGES = ["/", "/market", "/flow", "/coin", "/universe", "/strategies",
         "/funnel", "/performance", "/reality", "/desk", "/receipts", "/stocks",
         "/copy", "/account", "/bybit", "/health", "/tw", "/us", "/markets"]

MIN_TOUCH = 32
MIN_FONT = 10.8
FONT_EXEMPT = ("coin",)   # avatar circles holding ticker initials, not prose


def _server_up():
    with socket.socket() as s:
        s.settimeout(0.4)
        try:
            s.connect(("127.0.0.1", 4000))
            return True
        except OSError:
            return False


# live_site: this drives the RUNNING stack on :4000, not the code under test.
# preflight deselects it — during a restart it would measure the OLD process.
# Run it after a restart instead:  pytest -m live_site
pytestmark = [pytest.mark.live_site, pytest.mark.skipif(
    not _server_up(), reason="dev server not running on :4000")]

TOUCH_JS = """(min) => {
  const o=[];
  document.querySelectorAll('a,button,[role=button],input,select,summary').forEach(el=>{
    const r=el.getBoundingClientRect(); if(!r.width||!r.height) return;
    if(r.height>=min && r.width>=24) return;
    o.push(`${el.tagName.toLowerCase()}.${(el.className||'').toString().slice(0,24)} `
           +`${Math.round(r.width)}x${Math.round(r.height)}px "`
           +`${(el.innerText||'').trim().slice(0,18)}"`);
  });
  return o; }"""

FONT_JS = """(a) => {
  const [min, exempt] = a; const o=[];
  document.querySelectorAll('body *').forEach(el=>{
    let has=false; el.childNodes.forEach(n=>{ if(n.nodeType===3 && n.nodeValue.trim()) has=true; });
    if(!has) return;
    const r=el.getBoundingClientRect(); if(!r.width||!r.height) return;
    const cls=(el.className||'').toString();
    if(exempt.some(x=>cls.split(/\\s+/).includes(x))) return;
    const fs=parseFloat(getComputedStyle(el).fontSize);
    if(fs && fs < min) o.push(`${fs.toFixed(2)}px ${el.tagName.toLowerCase()}.${cls.slice(0,24)}`);
  });
  return o; }"""


@pytest.fixture(scope="module")
def measured():
    import asyncio

    pytest.importorskip("playwright")
    from labs.i18n_coverage import _cookie
    from playwright.async_api import async_playwright

    async def run():
        cookie = _cookie()
        out = {}
        async with async_playwright() as p:
            b = await p.chromium.launch()
            ctx = await b.new_context(viewport={"width": 390, "height": 844},
                                      is_mobile=True)
            await ctx.add_cookies([{"name": "session", "value": cookie,
                                    "domain": "127.0.0.1", "path": "/"}])
            for path in PAGES:
                pg = await ctx.new_page()
                try:
                    await pg.goto("http://127.0.0.1:4000" + path,
                                  wait_until="domcontentloaded", timeout=45000)
                    await pg.wait_for_timeout(3800)
                    out[path] = {
                        "touch": await pg.evaluate(TOUCH_JS, MIN_TOUCH),
                        "font": await pg.evaluate(
                            FONT_JS, [MIN_FONT, list(FONT_EXEMPT)]),
                    }
                except Exception as exc:  # noqa: BLE001
                    out[path] = {"error": str(exc)[:80]}
                await pg.close()
            await b.close()
        return out

    return asyncio.run(run())


def test_every_page_actually_loaded(measured):
    """A run where every page failed reports no violations and passes both
    checks below — the vacuous-green shape this repo has shipped twice."""
    broken = {p: v["error"] for p, v in measured.items() if "error" in v}
    assert not broken, f"pages failed to load: {broken}"


def test_the_probe_can_see_anything_at_all(measured):
    """If the selectors matched nothing, the page dictionaries would be empty
    lists for a reason that has nothing to do with the page being correct."""
    assert any("touch" in v for v in measured.values())


@pytest.mark.parametrize("page", PAGES)
def test_no_touch_target_below_the_floor(measured, page):
    bad = measured[page]["touch"]
    assert not bad, (
        f"{page}: {len(bad)} interactive elements under {MIN_TOUCH}px on a "
        f"390px viewport.\n  " + "\n  ".join(sorted(set(bad))[:10]))


@pytest.mark.parametrize("page", PAGES)
def test_no_text_below_the_type_floor(measured, page):
    bad = measured[page]["font"]
    assert not bad, (
        f"{page}: {len(bad)} elements render text under {MIN_FONT}px.\n  "
        + "\n  ".join(sorted(set(bad))[:10]))


# ── panel headers ───────────────────────────────────────────────────────────
# .analytics-head is `justify-content: space-between` and was written for TWO
# children: a title block, and one thing on the right. live.js appends a THIRD
# — the .wolf-age freshness chip — once a feed reports, and space-between then
# lays three items out as left / CENTRE / right. The "Market →" link ended up
# marooned in the middle of the OI panel's header with white space on both
# sides, which is what it looked like: a link floating in the interesting part
# of the bar for no reason.
#
# The fix is an auto margin on the link (auto margins eat free space before
# justify-content distributes any), and this pins it so the next injected chip
# cannot strand anything again.

HEAD_JS = """() => {
  // A middle child is STRANDED when it has a wide gap on BOTH sides. Measured
  // against its NEIGHBOURS, not the container edge — edge distance legitimately
  // includes the width of whatever follows it, and a check written that way
  // reports a correctly right-pinned link as broken.
  const bad = [];
  document.querySelectorAll('.analytics-head').forEach(h => {
    const kids = [...h.children];
    if (kids.length < 3) return;
    for (let i = 1; i < kids.length - 1; i++) {
      const r = kids[i].getBoundingClientRect();
      const before = r.left - kids[i - 1].getBoundingClientRect().right;
      const after = kids[i + 1].getBoundingClientRect().left - r.right;
      if (before > 40 && after > 40) {
        const card = h.closest('[data-card]');
        bad.push((card ? card.getAttribute('data-card') : '?') + ': "'
                 + (kids[i].innerText || '').trim().slice(0, 20) + '" '
                 + Math.round(before) + 'px before, ' + Math.round(after) + 'px after');
      }
    }
  });
  return bad; }"""


@pytest.fixture(scope="module")
def stranded():
    import asyncio

    pytest.importorskip("playwright")
    from labs.i18n_coverage import _cookie
    from playwright.async_api import async_playwright

    async def run():
        cookie = _cookie()
        out = {}
        async with async_playwright() as p:
            b = await p.chromium.launch()
            for w, h, tag in ((1300, 900, "desktop"), (390, 844, "phone")):
                ctx = await b.new_context(viewport={"width": w, "height": h},
                                          is_mobile=(w < 600))
                await ctx.add_cookies([{"name": "session", "value": cookie,
                                        "domain": "127.0.0.1", "path": "/"}])
                pg = await ctx.new_page()
                await pg.goto("http://127.0.0.1:4000/",
                              wait_until="domcontentloaded", timeout=45000)
                await pg.wait_for_timeout(8000)
                out[tag] = await pg.evaluate(HEAD_JS)
                await ctx.close()
            await b.close()
        return out

    return asyncio.run(run())


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_no_panel_header_child_is_marooned_in_the_middle(stranded, width):
    bad = stranded[width]
    assert not bad, (
        f"{width}: a panel header has a child with wide gaps on BOTH sides — "
        "space-between is distributing three children as left/centre/right.\n  "
        + "\n  ".join(bad))


# ── column alignment ────────────────────────────────────────────────────────
# "sometimes the right widget and left aren't same long" — a two-column layout
# whose columns end hundreds of pixels apart reads as broken even when every
# panel in it is fine. /market ran one column 4,115px past the other because a
# feed inside it had no ceiling (Recent Big Events alone measured 3,780px).
#
# MEASURED AT THE COLUMN BOTTOM, not by comparing sibling heights. Siblings are
# allowed to differ: /strategies deliberately spans one card across two rows so
# the shorter pair stacks beside it, and 451 + 387 + gap = 852 against 851 is
# correct even though the two cards differ by 400px. Where the columns END is
# the thing the eye actually reads.

ALIGN_JS = """(tol) => {
  // WHERE THE CONTENT ENDS, not where the wrapper ends. `align-items: stretch`
  // makes column wrappers equal height whatever is inside them, so measuring
  // the wrapper made this check unable to fail — the mutation test (uncap the
  // events feed and expect a failure) passed, which is how that was caught.
  // The eye reads the last CARD in each column, so that is what is measured.
  const CARD = '.analytics-panel, .panel, .card, .tl-card';
  const bad = [];
  document.querySelectorAll('body *').forEach(p => {
    const cs = getComputedStyle(p);
    if (cs.display !== 'grid') return;
    if (cs.gridTemplateColumns.split(' ').filter(Boolean).length < 2) return;
    const cards = [...p.querySelectorAll(CARD)].filter(c => {
      const r = c.getBoundingClientRect();
      return r.width > 80 && r.height > 60 && !c.querySelector(CARD);   // leaves only
    });
    if (cards.length < 2) return;
    const byCol = {};
    cards.forEach(c => {
      const r = c.getBoundingClientRect();
      (byCol[Math.round(r.left / 12)] ||= []).push(r.bottom);
    });
    const ends = Object.values(byCol).map(v => Math.max(...v));
    if (ends.length < 2) return;
    const d = Math.max(...ends) - Math.min(...ends);
    // A grid whose last row is incomplete leaves one column exactly one card
    // short — ordinary layout (/trades puts 5 cards in 3 columns). More than a
    // whole card past its neighbour means something inside has no ceiling,
    // which is how /market ended up 4,115px ragged.
    const tallest = Math.max(...cards.map(c => c.getBoundingClientRect().height));
    if (d > Math.max(tol, tallest + 16))
      bad.push((p.className || p.tagName).toString().slice(0, 30) +
               ': content ends ' + Math.round(d) + 'px apart, tallest card ' +
               Math.round(tallest) + 'px');
  });
  return bad; }"""


@pytest.fixture(scope="module")
def misaligned():
    import asyncio

    pytest.importorskip("playwright")
    from labs.i18n_coverage import _cookie
    from playwright.async_api import async_playwright

    async def run():
        cookie = _cookie()
        out = {}
        async with async_playwright() as p:
            b = await p.chromium.launch()
            ctx = await b.new_context(viewport={"width": 1440, "height": 1000})
            await ctx.add_cookies([{"name": "session", "value": cookie,
                                    "domain": "127.0.0.1", "path": "/"}])
            for path in PAGES:
                pg = await ctx.new_page()
                try:
                    await pg.goto("http://127.0.0.1:4000" + path,
                                  wait_until="domcontentloaded", timeout=45000)
                    await pg.wait_for_timeout(4200)
                    out[path] = await pg.evaluate(ALIGN_JS, 60)
                except Exception as exc:  # noqa: BLE001
                    out[path] = [f"FAILED TO LOAD: {str(exc)[:60]}"]
                await pg.close()
            await b.close()
        return out

    return asyncio.run(run())


@pytest.mark.parametrize("page", PAGES)
def test_multi_column_layouts_end_together(misaligned, page):
    bad = misaligned[page]
    assert not bad, (
        f"{page}: a multi-column grid's columns end far apart — usually an "
        "unbounded list inside one of them.\n  " + "\n  ".join(bad[:5]))
