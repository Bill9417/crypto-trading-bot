"""The shared evidence language: verdict strip, stat grid, notes, chips, fold.

Four engine panels (thrust / vegas / zones / flips) each hand-rolled a verdict
box and a footer of run-on prose — 1106 / 1418 / 723 / 1179 rendered
characters, all at .68rem and opacity .55, nine block types in four different
shapes with nothing lining up between them. Measured, that wall was 25-29% of
each panel's height.

They now share five renderers. These tests pin the four rules that make the
shared language trustworthy rather than merely tidy:

  1. A MISSING READING RENDERS AS — AND NEVER AS 0. A neutral default asserts
     "it did not move", which is this repo's most-repeated defect.
  2. THE COLOUR COMES FROM THE INTERVAL PRINTED BESIDE IT, so a green number
     can never sit in a red row.
  3. NO VERDICT VOCABULARY LIVES IN THE BROWSER. reality.tag() keys on
     straddles_zero AND an exact basis; a JS re-derivation drifts into
     printing a STRONGER claim than the server makes.
  4. A JUDGEMENT IS NEVER INSIDE A DRAWER. Detail may collapse; the verdict
     may not, because several of these engines measure negative and a verdict
     behind a click is a verdict most readers never see.

Node runs the real functions, so these are behavioural tests rather than
greps: a regex over the template cannot tell 0 from null.
"""
import json
import os
import re
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(HERE)
TPL = os.path.join(APP_DIR, "templates", "index.html")

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="node not available")

PANELS = ("thrust", "vegas", "zones", "flips")


def _source():
    with open(TPL, encoding="utf-8") as f:
        return f.read()


def _run(expr):
    """Evaluate `expr` with the real renderers loaded into a fake window."""
    src = _source()
    start = src.index("window.wolfEsc = function")
    end = src.index("window.wolfBasis = function")
    block = src[start:end]
    # document/localStorage exist only for the fold's listener and store.
    harness = """
var _ls = {};
var localStorage = {getItem: function (k) { return _ls[k] || null; },
                    setItem: function (k, v) { _ls[k] = String(v); }};
var document = {addEventListener: function () {}};
var window = {};
%s
window.localStorage = localStorage;
var out = (function () { return %s; })();
process.stdout.write(JSON.stringify(out === undefined ? null : out));
""" % (block, expr)
    r = subprocess.run([NODE, "-e", harness], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout)


# ── 1. absent is absent, never zero ─────────────────────────────────────────

@pytest.mark.parametrize("v", [None, "", "abc", float("nan"), float("inf")])
def test_a_number_nobody_measured_is_null_not_zero(v):
    js = "null" if v is None else (
        "NaN" if v != v else ("Infinity" if v == float("inf") else json.dumps(v)))
    assert _run(f"window.wolfFig({js})") is None, \
        "an unmeasured reading came back as a number"


def test_a_real_zero_still_renders():
    """0 that was actually measured is a reading and must print. Conflating it
    with 'no reading' is the same bug from the other direction."""
    assert _run("window.wolfFig(0)") == "+0.000"


def test_an_incomplete_interval_is_null():
    for ci in ("null", "[null, 1]", "[0]", "['a','b']", "[NaN, 2]"):
        assert _run(f"window.wolfCI({ci})") is None, f"{ci} produced an interval"
    assert _run("window.wolfCI([-0.3, 0.05])") == "[-0.30, +0.05]"


def test_a_null_cell_renders_a_dash_and_never_a_zero():
    html = _run("window.wolfGrid(['k','n','','',''],"
                " [{k:'r', cells:[null, {v:null}, '']}])")
    assert "—" in html
    assert ">0<" not in html and "0.000" not in html


def test_a_chip_with_no_value_is_dropped_entirely():
    """A chip reading '沒空位略過 0' when the number is unknown is a claim."""
    assert _run("window.wolfChips([['a', null], ['b', '']])") == ""
    assert "7" in _run("window.wolfChips([['a', null], ['b', 7]])")


def test_a_grid_with_no_rows_renders_nothing():
    """An empty table with headers reads as 'measured, and empty'."""
    assert _run("window.wolfGrid(['a','b','c','d','e'], [])") == ""
    assert _run("window.wolfGrid(['a','b','c','d','e'], [null, null])") == ""


# ── 2. the colour comes from the interval ───────────────────────────────────

@pytest.mark.parametrize("lo,hi,tone", [
    (-0.3, -0.1, "neg"), (0.1, 0.3, "pos"), (-0.1, 0.2, "flat"),
    (None, None, "na"), (-0.3, None, "na"),
])
def test_the_tone_restates_the_interval(lo, hi, tone):
    a = "null" if lo is None else lo
    b = "null" if hi is None else hi
    assert _run(f"window.wolfTone({a}, {b})") == tone


def test_an_interval_containing_zero_is_never_coloured_as_an_edge():
    assert _run("window.wolfTone(-0.29, 0.05)") == "flat"
    assert _run("window.wolfTone(-0.001, 0.001)") == "flat"


def test_an_absent_figure_does_not_borrow_the_stance_colour():
    """Otherwise 'not measured' looks exactly like 'measured, and this is the
    verdict' — the stance colour would be asserting a result."""
    html = _run("window.wolfVerdict({tone:'neg', figs:[{k:'x', v:null}],"
                " says:['s']})")
    assert "wv-x" in html, "the absent figure is styled as a measured one"


# ── 3. no verdict vocabulary in the browser ─────────────────────────────────

def test_the_band_only_restates_arithmetic():
    """區間含 0 is a fact about two numbers. It is allowed here. A TAG such as
    'probably negative' is a judgement and is not."""
    band = _run("window.WOLF_BAND")
    for v in band.values():
        assert "0" in v or "量" in v, f"{v!r} reads as a judgement, not arithmetic"


def test_the_tag_map_maps_to_colours_only():
    """Every value must be a tone, never a word a reader sees."""
    assert set(_run("window.WOLF_TAG_TONE").values()) <= {"neg", "pos", "flat", "na"}


def test_the_server_sentence_is_printed_verbatim():
    html = _run("window.wolfVerdict({tone:'neg', figs:[],"
                " says:['SERVER SAYS THIS']})")
    assert "SERVER SAYS THIS" in html


def test_a_strip_with_no_sentence_renders_nothing():
    """A coloured band with no claim on it reads as 'nothing to report', which
    is the opposite of what these four engines have to say."""
    assert _run("window.wolfVerdict({tone:'neg', figs:[{k:'a',v:'1'}], says:[]})") == ""
    assert _run("window.wolfVerdict(null)") == ""


def test_html_in_a_payload_string_cannot_reach_the_page():
    html = _run("window.wolfVerdict({tone:'na', figs:[], says:['<img src=x>']})")
    assert "<img" not in html and "&lt;img" in html


# ── 4. a judgement is never inside a drawer ─────────────────────────────────

def test_every_engine_panel_states_its_verdict_outside_the_fold():
    src = _source()
    for card in PANELS:
        seg = src[src.index(f'data-card="{card}"'):]
        seg = seg[:seg.index("})();")]
        assert "wolfVerdict(" in seg, f"{card} has no verdict strip"
        # the strip must not be built inside the fold's html argument
        for m in re.finditer(r"wolfFold\(", seg):
            tail = seg[m.start():m.start() + 1200]
            assert "wolfVerdict(" not in tail, \
                f"{card} builds its verdict inside a collapsible drawer"


def test_every_engine_panel_uses_the_shared_renderers():
    """Four panels drifting into four dialects is what this replaced."""
    src = _source()
    for card in PANELS:
        seg = src[src.index(f'data-card="{card}"'):]
        seg = seg[:seg.index("})();")]
        for fn in ("wolfVerdict(", "wolfChips(", "wolfFold("):
            assert fn in seg, f"{card} does not use {fn}"


def test_the_fold_key_is_stable_and_not_a_rotating_token():
    """Keyed on a rotating id, the drawer forgets its state every session —
    the mistake the layout editor already made once."""
    src = _source()
    keys = re.findall(r"wolfFold\('([a-z]+)'", src)
    assert sorted(keys) == sorted(set(keys)), f"duplicate fold keys: {keys}"
    assert set(keys) == {"thrust", "vegas", "zone", "flip"}, keys


def test_a_fold_with_no_body_is_not_rendered():
    """An empty drawer promises detail that is not there."""
    assert _run("window.wolfFold('k', 'label', '')") == ""


def test_private_browsing_cannot_throw_out_of_the_fold():
    """localStorage throws outright in some contexts. A footer must not take
    the panel down because a preference could not be read."""
    src = _source()
    start = src.index("window.wolfFold = function")
    body = src[start:src.index("</script>", start)]
    assert "catch" in body, "the stored open state is read without a guard"
