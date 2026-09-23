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
    js = """
    global.window = global;
    global.WOLF = {long: 'LONG', short: 'SHORT', muted: 'MUTED', orange: 'OR'};
    var els = {};
    function el(id) { return els[id] || (els[id] = {innerHTML: '', id: id}); }
    global.document = { hidden: false, getElementById: el };
    var cards = [];
    global.wolfSigCard = function (c) { cards.push(c); return '<a class="sig-card">' + c.base + '</a>'; };
    global.wolfCapped = function (l) { return l.join(''); };
    global.wolfAgo = function (t) { return 'ago' + t; };
    global.wolfPx = function (v) { return '$' + v; };
    global.wolfT = function (zh) { return zh; };
    global.wolfLang = function () { return 'zh'; };
    ['wolfVerdictChip','wolfFig','wolfCI','wolfGrid','wolfNote','wolfChips',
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
    console.log(JSON.stringify({cards: cards.map(function (c) { return c.base; }),
                                meta: cards.map(function (c) { return c.meta; }),
                                done: el('zone-done').innerHTML,
                                sum: el('zone-sum').innerHTML,
                                row: el('zone-row').innerHTML}));
    """.replace("__SHARED__", _shared_fns()) \
       .replace("__PAYLOAD__", json.dumps(payload)) \
       .replace("__PANEL__", _zone_script())
    p = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=40)
    assert p.returncode == 0, p.stderr[-1200:]
    return json.loads([ln for ln in p.stdout.strip().split("\n") if ln.startswith("{")][-1])


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs a JS runtime")


@needs_node
def test_only_open_trades_become_live_cards():
    out = _paint(F.web_view(_store()))
    assert out["cards"] == ["AAA"], (
        f"a closed or unplaceable trade was drawn as a live card: {out['cards']}")


@needs_node
def test_a_closed_trade_shows_the_books_result_not_a_live_verdict():
    out = _paint(F.web_view(_store()))
    assert "BBB" in out["done"] and "停損 -1.23R" in out["done"], out["done"]
    assert "sig-card" not in out["done"], (
        "a closed tile carries .sig-card, so the 5s price tick would repaint "
        "a live verdict onto it")


@needs_node
def test_an_unplaceable_trade_says_unknown_rather_than_a_result():
    out = _paint(F.web_view(_store()))
    assert "CCC" in out["done"] and "結果未知" in out["done"]


@needs_node
def test_the_card_names_the_kind_and_the_5m_state():
    out = _paint(F.web_view(_store()))
    meta = out["meta"][0]
    assert "反彈守住" in meta and "5m ✓" in meta and "強度 6" in meta, meta


@needs_node
def test_an_unasked_5m_renders_nothing_rather_than_a_cross():
    st = _store()
    st["open"]["A:1"]["tf5"] = None
    out = _paint(F.web_view(st))
    assert "5m" not in out["meta"][0], out["meta"][0]
    st["open"]["A:1"]["tf5"] = "unknown"
    out = _paint(F.web_view(st))
    assert "5m" not in out["meta"][0], "a failed 5m fetch rendered as a disagreement"


@needs_node
def test_the_summary_counts_what_is_actually_open():
    out = _paint(F.web_view(_store()))
    assert "進行中 1" in out["sum"] and "5m ✓ 1 / 1" in out["sum"], out["sum"]


@needs_node
def test_confirmed_setups_sort_first():
    st = _store()
    st["open"] = {
        "N:1": _row("N:1", "NEW", tf5="no"),
        "Y:1": _row("Y:1", "YES", tf5="agree"),
    }
    st["open"]["N:1"]["fired_ts"] = 9_999.0         # newer, but not confirmed
    out = _paint(F.web_view(st))
    assert out["cards"][0] == "YES", out["cards"]
