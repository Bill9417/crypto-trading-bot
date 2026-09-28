"""🐋 A short OI card must not report the price move as if it were a long.

THE BUG, found from the owner's own screenshot on 2026-09-13. The OI card
handed the shared signal card `side: 'long'` with the comment "OI's move is
already signed by moved()". That is true of the FIRST paint and false five
seconds later: wolfPriceTick re-derives 警報後 from `data-anchor` and
`data-side` on every tick, so a hardcoded 'long' threw the side away and every
BEARISH card reverted to the RAW price move.

What that looked like, from the screenshot (多單平倉 = bearish on all three):

    THE       $0.06804 -> $0.06758   shown 「▼ -0.68%」   should be 「▲ +0.68%」
    ESP       $0.08913 -> $0.08958   shown 「▲ +0.50% · 仍在起點」
                                     should be 「▼ -0.50% · 反向」
    MUBARAK   $0.02997 -> $0.02971   shown 「▼ -0.88%」   should be 「▲ +0.88%」

So a bearish read whose price had just gone AGAINST it rendered green and
「仍在起點」 — the most favourable label on the card — and the travel bar filled
in the wrong direction with it. The sign, the colour, the bar and the verdict
all inverted together, and only on the short half of the board.

RUN, NOT GREPPED. The arithmetic lives in a function this test executes under
node with a stub card, because the failure was arithmetic and a source match
would have passed against the broken version just as happily.
"""
import json
import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(HERE)
IDX = os.path.join(APP_DIR, "templates", "index.html")

pytestmark = pytest.mark.skipif(shutil.which("node") is None,
                                reason="needs a JS runtime")


def _price_block():
    """The inline <script> that defines wolfPaintPrices."""
    src = open(IDX, encoding="utf-8").read()
    i = src.index("window.wolfPaintPrices = function")
    start = src.rindex("<script>", 0, i) + len("<script>")
    return src[start:src.index("</script>", i)]


def _paint(anchor, live, side, trigger, invert=False):
    """Run the real wolfPaintPrices over one stub card and read it back."""
    node = """
    global.window = global;
    global.WOLF = {long: 'LONG', short: 'SHORT', muted: 'MUTED',
                   orange: 'ORANGE', dir: function () { return ''; }};
    global.localStorage = { getItem: () => null, setItem: () => {} };
    global.document = { hidden: true, querySelector: () => null,
                        querySelectorAll: () => [], addEventListener: () => {},
                        createElement: () => ({ style: {} }) };
    global.setInterval = () => {}; global.setTimeout = () => {};
    /* wolfPx and wolfAgoSec live in static/i18n.js now, which this harness does
       not load — it runs ONE inline block on purpose, to keep the arithmetic
       under test and nothing else. Stubbed rather than pulled in. */
    global.wolfPx = v => '$' + v;
    global.wolfAgoSec = s2 => s2 + 's';
    /* 中文, because that is the language these assertions are written in and
       the point under test is the SIGN, not the wording. */
    global.wolfT = (zh, en) => zh;
    global.fetch = () => ({ then: function () { return this; },
                            catch: function () { return this; } });
    """ + _price_block() + """
    var attrs = %s;
    function node(cls) { return {className: cls, style: {}, textContent: '',
                                 classList: {toggle: function(){}, remove: function(){},
                                             add: function(){}},
                                 parentElement: {classList: {remove(){}, add(){}},
                                                 offsetWidth: 1}}; }
    var kids = { '.sig-live': node('sig-live'), '.sig-mv': node('sig-mv'),
                 '.sig-bar > i': node('bar'), '.sig-ch': node('sig-ch'),
                 '.sig-dot': node('sig-dot'), '.sig-prog > i': null };
    var card = {
      getAttribute: function (k) { return attrs[k] === undefined ? null : String(attrs[k]); },
      querySelector: function (q) { return kids[q] === undefined ? null : kids[q]; }
    };
    window.wolfPaintPrices([card], {SYM: %s}, 3);
    console.log(JSON.stringify({
      mv: kids['.sig-mv'].textContent, col: kids['.sig-mv'].style.color,
      bar: kids['.sig-bar > i'].style.width, verdict: kids['.sig-ch'].textContent
    }));
    """ % (json.dumps({k: v for k, v in {
        "data-sym": "SYM", "data-anchor": anchor, "data-side": side,
        "data-trig": trigger, "data-vmode": "oi",
        "data-sinceinv": "1" if invert else None}.items() if v is not None}),
        json.dumps(live))
    p = subprocess.run(["node", "-e", node], capture_output=True, text=True, timeout=40)
    assert p.returncode == 0, p.stderr[-900:]
    return json.loads([ln for ln in p.stdout.strip().split("\n") if ln.startswith("{")][-1])


# ── the three rows from the screenshot ──────────────────────────────────────
#
# ⚠️ THE RULE CHANGED ON 2026-09-13, at the owner's request, and these tests
# changed with it. Until then the NUMBER was signed by the read: on a 偏空
# card a fall printed as 「▲ +8.72%」 because the fall was the read working.
# The owner, looking at a card reading
#
#     首次警報 $0.07348      即時價格 $0.06707
#     警報後  ▲ +8.72%
#
# said: the current price is lower than the first alert, so it should not be
# green and plus. He is right that the card contradicted itself — two prices
# printed three lines above a number that disagreed with them.
#
# THE SPLIT NOW IS: the NUMBER is the price move (it must always reconcile
# with the two prices on the card), and the COLOUR is the read (green means
# it is going the way this card said, whichever way that is). The bar and the
# 反向/走一半 chip are unchanged — they were always about the read.

@pytest.mark.parametrize("name,anchor,live", [
    ("THE", 0.06804, 0.06758),        # price FELL — good for a bearish read
    ("MUBARAK", 0.02997, 0.02971),    # price FELL
])
def test_a_bearish_card_prints_the_fall_but_colours_it_as_working(name, anchor, live):
    out = _paint(anchor, live, "short", 1.0)
    assert out["mv"].startswith("▼ "), (
        f"{name}: price FELL and the card printed {out['mv']} — the number has "
        "to agree with the two prices above it")
    assert out["col"] == "LONG", (
        f"{name}: a bearish read whose price fell is WORKING, so the colour "
        f"stays green — got {out['col']}")
    assert out["verdict"] != "反向", f"{name}: a favourable move labelled 反向"


def test_a_bearish_card_prints_the_rise_and_colours_it_as_contradicted():
    """ESP on the original screenshot: 多單平倉, price rose. The number says
    the price rose; the colour and the chip both say the read did not."""
    out = _paint(0.08913, 0.08958, "short", 1.0)
    assert out["mv"].startswith("▲ +"), f"a rising price printed as a fall: {out}"
    assert out["col"] == "SHORT", out
    assert out["verdict"] == "反向", out


def test_the_number_is_the_same_on_both_sides_and_only_the_colour_turns():
    """The control, and the whole point of the 2026-09-13 change. One price
    move has ONE arithmetic value — what the side changes is what that move
    MEANS, which is the colour and the verdict, never the digits."""
    for anchor, live in ((0.06804, 0.06758), (0.08913, 0.08958)):
        lo = _paint(anchor, live, "long", 1.0)
        sh = _paint(anchor, live, "short", 1.0)
        assert lo["mv"] == sh["mv"], (
            f"the same {anchor}->{live} move prints as {lo['mv']} on a long "
            f"card and {sh['mv']} on a short one")
        assert lo["col"] != sh["col"], "the side stopped changing the colour"
        assert (lo["verdict"] == "反向") != (sh["verdict"] == "反向"), \
            "the side stopped changing the verdict"


@pytest.mark.parametrize("side", ["long", "short"])
@pytest.mark.parametrize("anchor,live", [(1.0, 0.9), (1.0, 1.1), (0.07348, 0.06707)])
def test_the_printed_sign_always_agrees_with_the_two_prices(side, anchor, live):
    """The invariant the owner actually asked for, stated once for every
    combination: a card showing a LOWER live price can never print a plus."""
    out = _paint(anchor, live, side, 1.0)
    want = "▼ " if live < anchor else "▲ +"
    assert out["mv"].startswith(want), (
        f"{side}: {anchor} -> {live} printed {out['mv']}")


# ── the bar travels with the side, not with the price ───────────────────────

def test_the_bar_fills_on_the_move_the_alert_described():
    """The bar is "how far toward the move that raised the alert", so on a
    SHORT card it fills as price FALLS. It filled on a rise before."""
    fell = _paint(100.0, 98.0, "short", 4.0)       # -2% of a 4% trigger = half
    assert fell["bar"] == "50%", fell
    rose = _paint(100.0, 102.0, "short", 4.0)      # against the read
    assert rose["bar"] == "0%", ("the bar filled while the price moved against "
                                 f"the alert: {rose}")


def test_the_card_passes_its_real_side_rather_than_a_constant():
    """Source-level, because this is the seam the bug came through: the card
    builder handed a literal 'long' for every row on a board that is half
    short."""
    src = open(IDX, encoding="utf-8").read()
    i = src.index('data-card="oi"')
    block = src[i:src.index("wolfLive('oi'", i)]
    assert "data-side=\"' + (m.bull ? 'long' : 'short')" in block, \
        "the OI tile is not passing its own side to the live repaint"
    assert 'data-side="long"' not in block and 'data-side="short"' not in block, \
        "a hardcoded side is back on the OI tile"


# ── the same shape, one board over ──────────────────────────────────────────

def test_a_downside_shape_keeps_its_colour_through_a_repaint():
    """支撐翻壓力's short board passes `sinceInvert` — a FALL is the thing
    working — and passed no side at all. The first paint coloured a rise red;
    wolfPaintPrices knew nothing about it and recoloured the same rise green
    five seconds later. The text convention on that board is deliberately the
    RAW move, so only the colour is at stake, and only the colour is changed.
    """
    rose = _paint(100.0, 102.0, None, 0, invert=True)
    assert rose["mv"].startswith("▲ +"), "the text convention changed"
    assert rose["col"] == "SHORT", (
        f"a rise on a breakdown shape was coloured as follow-through: {rose}")
    fell = _paint(100.0, 98.0, None, 0, invert=True)
    assert fell["mv"].startswith("▼ ") and fell["col"] == "LONG", fell


def test_an_ordinary_card_is_untouched_by_that():
    plain = _paint(100.0, 102.0, "long", 0)
    assert plain["mv"].startswith("▲ +") and plain["col"] == "LONG", plain
