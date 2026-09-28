"""📦 A closed zone trade must never be drawn as a live one.

THE BUG, measured 2026-09-13 against the running book. The 供需區 board built
its cards from open.concat(recent), and `recent` is a copy of each row AS IT
WAS RECORDED — it never learns how the trade ended. All 20 recent cards were
trades the book had already closed (19 stopped out, 1 at target, up to 26
hours old). Each one still rendered with a live verdict from today's price,
and 已破停損 only shows while price is STILL past the stop, so a trade that hit
its stop at 4am and drifted back read 「仍有空間」.

That is 28 cards for 8 real positions, and the owner's report — "the signal
isn't really precise" — describes it exactly.

Two halves, both RUN rather than grepped:
  · the server joins each recent row to its closed result (`state`)
  · the painter turns only state == 'open' into a live card; everything else
    goes to 剛結束 with the R the book settled
"""
import json
import re
import os
import shutil
import subprocess

import pytest

import flip_outcomes as F

HERE = os.path.dirname(os.path.abspath(__file__))
IDX = os.path.join(os.path.dirname(HERE), "templates", "index.html")


def _row(key, sym, side="long", **kw):
    return {"key": key, "symbol": sym + "/USDT:USDT", "base": sym, "side": side,
            "entry": 1.0, "sl": 0.99, "tp": 1.03, "stop_pct": 1.0, "rr": 3.0,
            "fired_ts": 1_000.0 + len(key), "bar_ts": 1, **kw}


def _store():
    closed = _row("B:1", "BBB", side="short")
    closed.update(outcome="sl", r=-1.23, r_gross=-1.0, exit_ts=5_000.0,
                  exit_price=1.01)
    live = _row("A:1", "AAA", tf5="agree", signal_kind="bounce", strength=6)
    lost = _row("C:1", "CCC")                    # neither open nor in the window
    return {"open": {"A:1": live}, "closed": [closed],
            "recent": [dict(closed, outcome=None, r=None, exit_ts=None),
                       dict(lost)],
            "tally": {}, "skipped_no_slot": 0}


# ── the server half ─────────────────────────────────────────────────────────

def test_a_recent_row_carries_the_result_the_book_settled():
    v = F.web_view(_store())
    by = {r["base"]: r for r in v["recent"]}
    assert by["BBB"]["state"] == "closed"
    assert by["BBB"]["outcome"] == "sl" and by["BBB"]["r"] == -1.23
    assert by["BBB"]["exit_ts"] == 5_000.0


def test_a_row_that_cannot_be_placed_is_not_called_open():
    """Fell out of the pruned closed window. 'open' would draw it as a live
    trade on the strength of nothing."""
    v = F.web_view(_store())
    by = {r["base"]: r for r in v["recent"]}
    assert by["CCC"]["state"] == "unknown"
    assert "outcome" not in by["CCC"] or by["CCC"]["outcome"] is None


def test_open_rows_say_so():
    v = F.web_view(_store())
    assert [r["state"] for r in v["open"]] == ["open"]


def test_the_book_keeps_which_kind_of_zone_trade_it_was():
    """zones.consider() always sent signal_kind/role/strength/tunnel and the
    row dropped them, so no result could be split bounce-vs-break."""
    store = {"open": {}, "closed": [], "recent": [], "tally": {}}
    sig = {"symbol": "Q/USDT:USDT", "base": "Q", "side": "long", "ts": 1,
           "signal_kind": "break", "role": "support", "strength": 7,
           "tunnel": "above",
           "plan": {"entry": 1.0, "sl": 0.99, "tp": 1.03, "side": "long",
                    "stop_pct": 1.0, "rr": 3.0}}
    assert F.record(sig, store, now_ts=10.0)
    row = next(iter(store["open"].values()))
    assert (row["signal_kind"], row["role"], row["strength"], row["tunnel"]) == \
        ("break", "support", 7, "above")


def test_a_flip_without_those_fields_stores_none_not_a_guess():
    store = {"open": {}, "closed": [], "recent": [], "tally": {}}
    sig = {"symbol": "Q/USDT:USDT", "base": "Q", "side": "long", "ts": 1,
           "plan": {"entry": 1.0, "sl": 0.99, "tp": 1.03, "side": "long",
                    "stop_pct": 1.0, "rr": 2.0}}
    assert F.record(sig, store, now_ts=10.0)
    row = next(iter(store["open"].values()))
    assert row["signal_kind"] is None and row["strength"] is None


# ── the painter half, under node ────────────────────────────────────────────

def _zone_script():
    src = open(IDX, encoding="utf-8").read()
    i = src.index('data-card="zones"')
    start = src.index("<script>", i) + len("<script>")
    return src[start:src.index("</script>", start)]


def _shared_fns():
    """The REAL wolfSplitByState / wolfDoneStrip / wolfWhere, pulled out of the
    shared script block.

    They live outside the zones panel, so the harness used to have no
    definition for them at all — and the moment the panel started calling
    wolfSplitByState every test in this file died on `ReferenceError`.
    Stubbing it would be worse than that: the split between open and closed IS
    what these tests exist to check, and a stub that returns nothing would let
    every assertion pass against a board that renders nothing.
    """
    src = open(IDX, encoding="utf-8").read()
    a = src.index("window.wolfSplitByState = function")
    b = src.index("window.wolfSigCard = function")
    return src[a:b]


def _paint(payload):
    """Run the REAL zones panel script under node and return its tiles.

    Since 2026-09-27 the board is one strip of tiles (the owner's other
    copy's design): open trades and recently settled ones side by side, told
    apart by the status pill. A tile is LIVE when it carries data-sym, because
    that is what the 5s price repaint keys on."""
    js = """
    global.window = global;
    global.WOLF = {long: 'LONG', short: 'SHORT', muted: 'MUTED', orange: 'OR'};
    var els = {};
    function el(id) {
      return els[id] || (els[id] = {innerHTML: '', id: id,
        querySelectorAll: function () { return []; }, querySelector: function () { return null; },
        addEventListener: function () {}});
    }
    global.document = { hidden: false, getElementById: el };
    global.wolfCapped = function (l) { return l.join(''); };
    global.wolfAgo = function (t) { return 'ago' + t; };
    global.wolfPx = function (v) { return '$' + v; };
    global.wolfT = function (zh) { return zh; };
    global.wolfLang = function () { return 'zh'; };
    ['wolfFig','wolfCI','wolfGrid','wolfNote','wolfChips',
     'wolfFold','wolfBasis'].forEach(function (k) { global[k] = function () { return ''; }; });
    global.wolfEsc = function (t) {
      return String(t == null ? '' : t).replace(/[&<>"]/g, function (c) {
        return ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]); }); };
    __SHARED__
    global.wolfTone = function () { return 'na'; };
    global.WOLF_TAG_TONE = {}; global.WOLF_BAND = {};
    global.wolfLive = function () {}; global.wolfPoll = true;
    global.setInterval = function () {};
    var PAYLOAD = __PAYLOAD__;
    global.fetch = function () {
      return { then: function (f) {
        var v = f({ok: true, json: function () { return PAYLOAD; }});
        return { then: function (g) { g(v); return { catch: function () {} }; } };
      } };
    };
    __PANEL__
    var row = el('zone-row').innerHTML;
    var tiles = row.split('<a ').slice(1).map(function (h) {
      return {base: (h.match(/<b>([^<]*)<\\/b>/) || [])[1], live: /data-sym=/.test(h), html: h};
    });
    console.log(JSON.stringify({tiles: tiles, meta: el('zone-meta').innerHTML, row: row,
                                top: el('zone-top').innerHTML}));
    """.replace("__SHARED__", _shared_fns()) \
       .replace("__PAYLOAD__", json.dumps(payload)) \
       .replace("__PANEL__", _zone_script())
    p = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=40)
    assert p.returncode == 0, p.stderr[-1200:]
    return json.loads([ln for ln in p.stdout.strip().split("\n") if ln.startswith("{")][-1])


def _tile(out, base):
    return next(t for t in out["tiles"] if t["base"] == base)


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs a JS runtime")


@needs_node
def test_only_open_trades_become_live_cards():
    """The 5s price repaint writes a live move and verdict onto every tile
    that carries data-sym — so only a trade the book says is OPEN may."""
    out = _paint(F.web_view(_store()))
    live = [t["base"] for t in out["tiles"] if t["live"]]
    assert live == ["AAA"], f"a closed or unplaceable trade was drawn live: {live}"


@needs_node
def test_a_closed_trade_shows_the_books_result_not_a_live_verdict():
    t = _tile(_paint(F.web_view(_store())), "BBB")
    assert "zn-status sl" in t["html"] and "-1.23R" in t["html"] and 'title="停損"' in t["html"], t["html"]
    assert not t["live"] and "sig-mv" not in t["html"], (
        "a settled tile carries a live line, so the price tick would repaint "
        "a verdict onto a finished trade")


@needs_node
def test_an_unplaceable_trade_says_unknown_rather_than_a_result():
    t = _tile(_paint(F.web_view(_store())), "CCC")
    assert "結果未知" in t["html"] and not t["live"], t["html"]


@needs_node
def test_the_tile_names_the_5m_state():
    """Only 反彈守住 is recorded now (the header says so, and breakouts are
    off), so the tile carries the 5m reading, not the kind."""
    t = _tile(_paint(F.web_view(_store())), "AAA")
    assert "5m✓" in t["html"], t["html"]


@needs_node
def test_an_unasked_5m_renders_nothing_rather_than_a_cross():
    st = _store()
    st["open"]["A:1"]["tf5"] = None
    assert "5m" not in _tile(_paint(F.web_view(st)), "AAA")["html"]
    st["open"]["A:1"]["tf5"] = "unknown"
    assert "5m" not in _tile(_paint(F.web_view(st)), "AAA")["html"], \
        "a failed 5m fetch rendered as a disagreement"


@needs_node
def test_the_summary_counts_what_is_actually_open():
    out = _paint(F.web_view(_store()))
    assert "進行中 <b>1</b>" in out["meta"], out["meta"]


@needs_node
def test_open_trades_come_before_settled_ones():
    bases = [t["base"] for t in _paint(F.web_view(_store()))["tiles"]]
    assert bases.index("AAA") < bases.index("BBB") and bases.index("AAA") < bases.index("CCC"), bases


@needs_node
def test_confirmed_setups_sort_first():
    st = _store()
    st["open"] = {
        "N:1": _row("N:1", "NEW", tf5="no"),
        "Y:1": _row("Y:1", "YES", tf5="agree"),
    }
    st["open"]["N:1"]["fired_ts"] = 9_999.0         # newer, but not confirmed
    out = _paint(F.web_view(st))
    assert out["tiles"][0]["base"] == "YES", [t["base"] for t in out["tiles"]]


# ── ⭐ 高品質 = 做多 + 上方無壓 (2026-09-28) ─────────────────────────────────

def _starred_store():
    st = _store()
    st["open"]["S:1"] = _row("S:1", "STAR", blue_sky=True)                # long, clear overhead
    st["open"]["H:1"] = _row("H:1", "HEAVY", blue_sky=False)              # long, resistance above
    st["open"]["D:1"] = _row("D:1", "DOWN", side="short", blue_sky=True)  # a short is never ⭐
    return st


@needs_node
def test_an_open_long_with_clear_overhead_is_featured_not_listed():
    out = _paint(F.web_view(_starred_store()))
    assert "STAR" in out["top"] and "q-top" in out["top"], out["top"]
    assert "STAR" not in [t["base"] for t in out["tiles"]], "a featured trade is listed twice"
    assert "HEAVY" not in out["top"] and "DOWN" not in out["top"], out["top"]


@needs_node
def test_the_star_row_states_the_books_own_record_for_the_cut():
    v = F.web_view(_starred_store())
    v["stats"] = {"all": {"n": 1415, "exp": -0.349}, "blue": {"n": 47, "exp": -0.067, "ci": [-0.594, 0.46]}}
    top = _paint(v)["top"]
    assert "47" in top and "-0.07R" in top and "-0.35R" in top, top
    assert "區間含 0" in top, "a cut whose interval includes 0 is drawn without saying so"


def test_the_star_cut_is_measured_not_hardcoded():
    card = open(IDX, encoding="utf-8").read()
    card = card[card.index('data-card="zones"'):]
    card = card[:card.index("</script>")]
    assert "z.blue_sky === true" in card and "z.side !== 'short'" in card
    assert "sg.blue" in card and "sg.all" in card, "the ⭐ header does not read the book"
    code = re.sub(r"/\*.*?\*/", "", card, flags=re.S)
    code = "\n".join(line.split("//")[0] for line in code.split("\n"))
    assert "0.170" not in code and "-0.067" not in code, "a measured number is copied into the page"
    assert "data-f=\"best\"" not in card, "the 順勢 + 5m✓ filter is back — the live book put it at its worst"
