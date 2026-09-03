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
         "/funnel", "/performance", "/reality", "/trades", "/stocks",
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


pytestmark = pytest.mark.skipif(
    not _server_up(), reason="dev server not running on :4000")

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
