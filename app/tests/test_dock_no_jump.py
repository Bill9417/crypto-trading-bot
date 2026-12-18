"""The sticky navigator must never make the page jump.

Owner, 2026-09-29: 「the web is keeping jump abnormal」, with a screenshot of
the dock's rows drawn over the page. Measured in a real browser: stuck, the
dock is ~80px instead of ~200px, so the document shrank ~120px; the browser's
scroll anchoring moved the page, the sentinel reappeared, the dock un-stuck
and grew again — 8-19 flips a second, the scroll bouncing 123px, at 1440,
2000 and phone widths. After the height was held constant, a second cause
remained: measuring the dock between the class change and the margin forced
a layout at which Chrome applied its anchoring correction, snapping every
wheel tick past the sentinel back to the top. Re-measured after both fixes:
0 flips, 0 reversals, wheel scroll passes through the switch once each way.
"""
import os

# Read inside `with`: this runs at COLLECTION, before conftest's per-test
# ResourceWarning filter applies, so a bare open().read() left a file object
# for the garbage collector to report under -W error during whichever test
# happened to be running when it was reclaimed.
with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "templates", "index.html"), encoding="utf-8") as _f:
    SRC = _f.read()


def _dock_script():
    i = SRC.index("var dock = document.getElementById('zn-dock');")
    return SRC[i:SRC.index("</script>", i)]


def test_the_dock_holds_the_page_height_constant_when_it_sticks():
    js = _dock_script()
    assert "function reserveDock()" in js
    assert "DOCK_H0 - dock.offsetHeight" in js and "marginBottom" in js


def test_anchoring_is_paused_only_for_the_switch_and_restored():
    js = _dock_script()
    i = js.index("function switchDock(fn)")
    body = js[i:js.index("\n    }\n", i)]
    assert "overflowAnchor = 'none'" in body and "overflowAnchor = ''" in body
    assert "requestAnimationFrame" in body


def test_every_dock_state_change_goes_through_the_switch():
    js = _dock_script()
    assert "switchDock(function () {\n                if (!es[0].isIntersecting" in js
    assert "switchDock(function () { open = dock.classList.toggle('open'); });" in js
    css = SRC[SRC.index(".zn-dock { position: sticky"):][:200]
    assert "overflow-anchor: none" in css
