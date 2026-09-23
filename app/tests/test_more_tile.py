"""The "+N 未顯示" tile was a dead link next to cards that did not exist.

Two defects in one small component, and the owner found both by trying to tap
it:

  · it rendered `<a href="{href}">` with a `href` parameter that NONE of its
    three call sites passed, so it fell through to `href="#"` — a link that
    scrolls to the top of the page and does nothing else;
  · every call site did `list.slice(0, cap).map(...)` and then appended the
    tile, so the N cards it counted had been thrown away before render. Even a
    working link would have had nothing to show.

It also printed the count twice — once as the big number and once in the line
below it — which read as two different figures.

It is now a button that reveals cards which are actually in the DOM, and the
expanded state lives outside the render because these strips repaint on a
120-180s poll.
"""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TPL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "templates", "index.html")
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="node not available")


def _src():
    with open(TPL, encoding="utf-8") as f:
        return f.read()


def _run(expr):
    src = _src()
    start = src.index("window.WOLF_SHOWN_ALL = {}")
    end = src.index("window.wolfSigCard = function")
    harness = """
var window = {};
var document = {addEventListener: function () {}};
%s
var out = (function () { return %s; })();
process.stdout.write(JSON.stringify(out === undefined ? null : out));
""" % (src[start:end], expr)
    r = subprocess.run([NODE, "-e", harness], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1200:]
    return json.loads(r.stdout)


CARD = '<a href="/x" class="sig-card" data-k="%d">c%d</a>'
# json.dumps so the inner double quotes are escaped — hand-quoting them
# produced a JS syntax error that looked like a code failure.
LIST = json.dumps([CARD % (i, i) for i in range(20)])


# ── the tile is a control, not a link to nowhere ───────────────────────────

def test_the_tile_is_a_button_not_a_dead_link():
    html = _run("window.wolfMoreTile(16, 'flip-row')")
    assert "<button" in html, "the tile is still an anchor"
    assert 'href="#"' not in html, "still a link with no destination"
    assert 'data-more="flip-row"' in html, "the tile does not say which row it opens"


def test_the_count_is_printed_once():
    """It appeared twice — as the big number and again in the caption — which
    read as two separate figures."""
    html = _run("window.wolfMoreTile(16, 'r')")
    assert html.count("16") == 1, f"the count appears {html.count('16')} times"


def test_no_tile_when_nothing_is_hidden():
    assert _run("window.wolfMoreTile(0, 'r')") == ""
    assert _run("window.wolfMoreTile(-3, 'r')") == ""


# ── the cards it counts must actually be rendered ──────────────────────────

def test_the_overflow_is_rendered_and_hidden_not_discarded():
    html = _run(f"window.wolfCapped({LIST}, 12, 'r')")
    assert html.count("sig-card") == 21, \
        "not every card is in the DOM — the tile would reveal nothing"
    assert html.count("sig-hid") == 8, f"expected 8 hidden, got {html.count('sig-hid')}"
    assert "data-k=\"19\"" in html, "the last card was thrown away"
    assert "<button" in html


def test_a_short_list_gets_no_tile_and_nothing_hidden():
    html = _run(f"window.wolfCapped({LIST}.slice(0,5), 12, 'r')")
    assert "sig-hid" not in html and "<button" not in html
    assert html.count("sig-card") == 5


def test_an_expanded_row_stays_expanded_through_a_repaint():
    """These strips rebuild on a 120-180s poll. Without state outside the
    render the row would collapse under the reader's cursor — the same problem
    the evidence drawer had to solve."""
    html = _run("(window.WOLF_SHOWN_ALL['r'] = true, "
                f"window.wolfCapped({LIST}, 12, 'r'))")
    assert "sig-hid" not in html, "the row re-collapsed on repaint"
    assert "<button" not in html, "the tile came back after being used"
    assert html.count("sig-card") == 20


# ── the call sites must stop slicing ───────────────────────────────────────

# 「flip-short-row」 was here until 2026-09-13, when the 支撐翻壓力 mirror was
# removed from the dashboard — it measured -0.003R against its own null, so the
# board had nothing to show that it had earned. The strips that remain are the
# ones this rule is about: 「+N 點開看全部」 can only reveal cards that were
# actually built, and slicing before rendering threw them away.
@pytest.mark.parametrize("row,cap", [("zone-row", 14), ("flip-row", 12),
                                     ("vegas-row", 14), ("radar", 8)])
def test_each_strip_builds_its_full_list(row, cap):
    src = _src()
    assert "wolfCapped(" in src
    assert f"'{row}'" in src, f"{row} does not go through wolfCapped"
    # No CARD STRIP may slice before rendering — that is what threw the
    # overflow away. Checked against the rows that feed wolfCapped, not every
    # slice on the page: a 4-item liquidation cluster list is a different
    # thing and legitimately caps.
    for m in re.finditer(r"row\.innerHTML\s*=\s*([^;]{0,200})", src):
        assert ".slice(0," not in m.group(1) or "wolfCapped" in m.group(1), \
            f"a card strip still slices before render: {m.group(1)[:80]}"


def test_the_tile_is_reachable_by_keyboard_and_touch():
    """A <button> is focusable and has a 32px target; the old <a href="#"> was
    focusable too but did nothing when activated."""
    html = _run("window.wolfMoreTile(5, 'r')")
    assert 'type="button"' in html
    assert "cursor:pointer" in html


def test_the_oi_board_caps_each_side_separately():
    """🐋 OI 異常 splits into a long and a short strip, so its key is built per
    side ('oi-' + sideKey) and cannot be matched as a literal like the others.
    Checked on the construction instead — the property is the same: every card
    is rendered and the overflow is hidden, so the tile has something to open."""
    src = _src()
    assert "wolfCapped(mine.map(chip), OI_CAP" in src, \
        "the OI board no longer caps through wolfCapped"
    assert "'oi-' + sideKey" in src, \
        "both OI sides would share one expand-state, so opening one opens both"
