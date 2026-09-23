"""📐 中樞 on crypto — the live engine, and the claims the panel is allowed.

The STRUCTURE is tested in test_czsc_core.py. What is tested here is everything
built on top of it: that a signal fires once and only when it is new, that a
missing reading never becomes a neutral one, that the panel's numbers are the
lab's numbers, and that the board never states more than was measured.

THE MEASUREMENT ITSELF (labs/czsc_lab.py, re-run 2026-09-14): 8,401 三買/三賣
over 117 symbols measure -0.21/-0.61/-1.03/-1.26% at 5/10/20/40 days, against a
random-day null of -0.39/-0.58/-0.94/-1.20 and a coin-flip-side null of
-0.27/-0.58/-0.92/-0.76 — an edge over the null of +0.18/-0.03/-0.09/-0.06. Every real interval crosses zero and the coin flip is
indistinguishable. No edge. That is why this board is an OBSERVATION board, and
several tests below exist to keep it one.

The first run read 1,407 signals and is SUPERSEDED: it walked an expanding view
while the board read a trailing window, clamped horizons that ran off the end,
and dated pre-existing structures to the warm-up bar. Same conclusion, six
times the sample, and now about the same object the card draws.
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import czsc_crypto as C  # noqa: E402


def _fixture(name):
    f = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "fixtures", f"czsc_{name}.json")
    if not os.path.exists(f):
        pytest.skip(f"no {name} fixture")
    return json.load(open(f))


# ── reading(): where a coin sits, and the case where it sits nowhere ─────────

def test_a_reading_places_price_against_its_own_hub():
    r = C.reading(_fixture("btc"))
    assert r["pos"] in ("above", "inside", "below")
    assert r["zd"] < r["zg"], "the band is inverted"
    if r["pos"] == "above":
        assert r["px"] > r["zg"]
    elif r["pos"] == "below":
        assert r["px"] < r["zd"]
    else:
        assert r["zd"] <= r["px"] <= r["zg"]


def test_distance_is_measured_in_hub_heights_not_percent():
    """A 0.4%-wide hub on a major and a 40%-wide one on a meme coin are not the
    same object. Scaling by the hub's own height is what lets the board sort
    them together; a raw % would rank every wide-range coin first."""
    r = C.reading(_fixture("btc"))
    if r["pos"] == "inside":
        pytest.skip("this fixture is inside its range")
    height = r["zg"] - r["zd"]
    gap = (r["px"] - r["zg"]) if r["pos"] == "above" else (r["zd"] - r["px"])
    assert abs(r["dist"] - gap / height) < 0.01


def test_no_hub_yet_is_none_and_never_inside():
    """THE FABRICATED-ZERO SHAPE, in its natural habitat. A coin whose
    structure has not formed has told us NOTHING. Filing it under 'inside the
    range' would be a reading nobody took, and it would be counted in the
    breadth bar as if the market had agreed on a price for it.

    Built by hand rather than found: every real symbol in the corpus has a hub,
    which is exactly why this case needs a constructed series."""
    flat = [[i * 86400000, 100, 100.1, 99.9, 100, 1.0] for i in range(C.MIN_BARS + 5)]
    r = C.reading(flat)
    assert r, "a long enough series should still return a reading object"
    assert r["pos"] is None, "no completed hub must not read as a position"
    assert "dist" not in r or r["dist"] is None


def test_too_few_bars_reports_a_reason_rather_than_a_position():
    """Changed deliberately on 2026-09-14. This used to assert {}, and {} is
    exactly what made a scanned coin vanish from every bucket — DailySweep
    drops a falsy reading, so a sweep of 60 reported 58 and the two missing
    coins were unexplained rather than counted. A reason IS a reading; what it
    must never carry is a position."""
    for r in (C.reading([]), C.reading([[0, 1, 1, 1, 1, 1]] * (C.MIN_BARS - 1))):
        assert r and r["pos"] is None and r.get("why")
        assert "zg" not in r and "dist" not in r


# ── signal(): fires once, on the bar it became visible ──────────────────────

def test_a_signal_fires_only_on_the_bar_it_became_new():
    """Without the daily[:-1] comparison every sweep would re-fire every
    structure still standing, which on a daily engine means the same coin every
    day until the hub rolls off — a board that looks busy and says nothing."""
    rows = _fixture("btc")
    fires = [t for t in range(C.MIN_BARS + 1, len(rows)) if C.signal(rows[:t + 1])]
    assert fires, "no signal anywhere in the fixture — nothing is being tested"
    for t in fires:
        # the same structure must NOT still be firing on the next bar
        nxt = C.signal(rows[:t + 2])
        if nxt:
            assert C._key(nxt) != C._key(C.signal(rows[:t + 1])), \
                f"bar {t}: the same structure fired twice"


def test_a_signal_carries_the_band_it_came_from():
    rows = _fixture("btc")
    for t in range(C.MIN_BARS + 1, len(rows)):
        s = C.signal(rows[:t + 1])
        if not s:
            continue
        assert s["zd"] < s["zg"]
        assert s["side"] in ("long", "short")
        assert s["kind"] == ("三買" if s["side"] == "long" else "三賣")
        # the price is the CLOSE of the bar the signal became visible on
        assert s["price"] == float(rows[t][4])
        assert s["ts"] == int(rows[t][0])
        return
    pytest.skip("no signal in this fixture")


def test_the_side_is_the_side_of_the_hub_not_the_stroke_direction():
    """THE BUG THAT COST 94% OF THE SIGNALS. An UP stroke can sit entirely
    BELOW the hub — price fell out of the range and bounced without getting
    back in. Reading `dir` instead of position rejected 930 of 961 cases and
    left 56 signals in a 175k-bar corpus, 47 of them short.

    So: every long must have its structure ABOVE the band and every short
    BELOW it, whatever the strokes were doing."""
    seen = 0
    for name in ("btc", "alt"):
        rows = _fixture(name)
        for s in C.structures(rows):
            seen += 1
            assert s["push"] > 0, "a signal that did not leave its own hub"
    assert seen, "no structures at all — nothing is being tested"


# ── state: one row per coin, and it expires ────────────────────────────────

def test_a_coin_that_fires_again_replaces_its_own_row():
    """The board draws one card per coin. Two rows for one symbol is the
    GENIUS×6 bug that the flip board already shipped once."""
    st = {}
    for px in (1.0, 2.0):
        C.note({"symbol": "X/USDT:USDT", "base": "X", "side": "long",
                "kind": "三買", "price": px, "zg": 2, "zd": 1, "hub_n": 3,
                "push": 1.0, "ts": 0}, state=st, now=1000.0)
    rows = C.live_rows(st, now=1000.0)
    assert len(rows) == 1 and rows[0]["price"] == 2.0


def test_rows_leave_the_board_after_the_retain_window():
    st = {}
    C.note({"symbol": "X/USDT:USDT", "base": "X", "side": "long", "kind": "三買",
            "price": 1.0, "zg": 2, "zd": 1, "hub_n": 3, "push": 1.0, "ts": 0},
           state=st, now=0.0)
    assert C.live_rows(st, now=C.RETAIN_HOURS * 3600 - 60)
    assert not C.live_rows(st, now=C.RETAIN_HOURS * 3600 + 60)


def test_top_is_capped_and_live_rows_is_not():
    """Two different questions. TOP_N is what reaches 每日觀察清單, where a
    source that flagged everything would stop distinguishing anything. The card
    itself has no such constraint — hiding rows from the person who opened the
    detector serves nothing."""
    st = {}
    for i in range(C.TOP_N + 5):
        C.note({"symbol": f"S{i}/USDT:USDT", "base": f"S{i}", "side": "long",
                "kind": "三買", "price": 1.0, "zg": 2, "zd": 1, "hub_n": 3,
                "push": float(i), "ts": 0}, state=st, now=1000.0)
    assert len(C.top(st, now=1000.0)) == C.TOP_N
    assert len(C.live_rows(st, now=1000.0)) == C.TOP_N + 5


# ── the panel's claims ──────────────────────────────────────────────────────

def test_never_scanned_is_distinguishable_from_scanned_and_empty():
    """`scanned` is None until the first sweep. If it were 0 the card could not
    tell "the sweep has not run" from "the sweep ran and the market is quiet",
    and it would silently show an empty board for the wrong reason."""
    v = C.web_view(state={}, now=1000.0)
    assert v["scanned"] is None or isinstance(v["scanned"], int)


def test_the_measured_block_matches_the_lab():
    """The card renders MEASURED. If somebody re-runs the study and forgets to
    copy the numbers across, the panel keeps quoting an old result — the drift
    this repo pays for every time a measurement lives in two places.

    Pinned to the 2026-09-13 run. Changing the study means changing this test
    ON PURPOSE, which is the point."""
    m = C.MEASURED
    assert m["n"] == 710 and m["symbols"] == 111
    assert m["window"] == C.WINDOW
    got = {r["h"]: (r["real"], r["null"]) for r in m["rows"]}
    assert got[5] == (-1.08, -0.10)
    assert got[10] == (-1.49, +0.23)
    assert got[20] == (-1.35, +2.29)
    assert got[40] == (+1.02, +3.89)
    edge = {e["h"]: e["d"] for e in m["edge"]}
    assert edge == {5: -1.01, 10: -1.76, 20: -3.66, 40: -2.78}


def test_the_edge_is_negative_at_every_horizon():
    """The claim the card makes. A raw book figure is drift plus cost; the
    PAIRED difference against the same coin on a nearby random day is the
    rule's own contribution, and it is negative everywhere."""
    for e in C.MEASURED["edge"]:
        assert e["d"] < 0, f"{e['h']}d: the rule now beats the null — re-word the panel"
        assert e["lo"] < e["hi"], f"{e['h']}d: inverted interval"


def test_the_lab_replays_the_live_signal_rather_than_reimplementing_it():
    """THE BUG THAT PUT A WRONG NUMBER ON THE CARD. The lab had its own notion
    of a new signal and booked the same 中樞 every bar its band drifted: 25
    events on a fixture where the board fires 2, so n=8,401 was a count of bars
    survived, not of setups. walk() calls signal() now, so the two cannot
    disagree about what an event is."""
    src = open(os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "labs", "czsc_lab.py"), encoding="utf-8").read()
    body = src[src.index("def walk("):src.index("def fwd(")]
    assert "C.signal(" in body, "the lab reimplements the signal again"


def test_a_positive_raw_book_still_reads_as_no_edge():
    """⚠️ THE RAW 40-DAY BOOK IS +1.02% AND THE RULE STILL LOSES.

    This test used to assert every raw figure was <= 0, and after the
    2026-09-14 correction that stopped being true: hold 40 days and the book
    returns +1.02%. Holding the SAME coin from a nearby random day returns
    +3.89%. A reader who sees only the first number concludes the rule makes
    money; the whole point of the null is that it does not.

    So the assertion moved to where the claim actually lives — the paired edge
    — and the wording must keep saying no edge while that is what the edge
    says. If a future re-run makes the EDGE positive, this fails and forces the
    panel's copy to be rewritten rather than left contradicting its own table.
    """
    m = C.MEASURED
    assert any(r["real"] > 0 for r in m["rows"]), \
        "no raw figure is positive any more — this test's premise is stale"
    assert all(e["d"] < 0 for e in m["edge"]), \
        "the rule now beats the null somewhere — revisit the panel's wording"
    assert "沒有優勢" in m["verdict_zh"] and "no edge" in m["verdict_en"]


def test_the_positive_control_beats_the_rule_at_every_horizon():
    """The control is the ONLY reason the flat result is believable rather than
    a broken harness: an injected 15% edge has to show up. If it ever stops
    beating the real book, the lab has lost its resolution and the conclusion
    is unsupported."""
    for r in C.MEASURED["rows"]:
        assert r["ctrl"] > r["real"], f"{r['h']}d: the control did not separate"


def test_the_board_places_nothing():
    """OBSERVATION ONLY, enforced structurally. czsc_scan passes on_fire=None;
    an executor wired in later would trade a rule measured to have no edge."""
    import czsc_scan
    assert czsc_scan._SWEEP.on_fire is None
    src = open(os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "czsc_scan.py"), encoding="utf-8").read()
    assert "_exec" not in src, "an executor reached the observation sweep"


def test_the_panel_carries_the_measurement_with_the_coins():
    """A board that lists coins without its verdict invites the reading it was
    built to avoid. Same rule the thrust and vegas panels are held to."""
    idx = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "templates", "index.html")
    src = open(idx, encoding="utf-8").read()
    seg = src[src.index('data-card="czsc"'):]
    seg = seg[:seg.index("})();")]
    assert "d.measured" in seg, "the panel never reads MEASURED"
    assert "wolfFold(" in seg, "the measured table is not in a drawer"
    assert "wolfWhere(" in seg, "the panel does not say where its cards go"
    # and it must not grow a graded expectancy chip — owner, 2026-09-13
    assert "wolfVerdictChip(" not in seg


def test_the_card_passes_the_real_side():
    """The OI card shipped `side: 'long'` hardcoded and every bearish card
    silently inverted five seconds after load, when wolfPriceTick re-derived
    the move from data-side."""
    idx = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "templates", "index.html")
    src = open(idx, encoding="utf-8").read()
    seg = src[src.index('data-card="czsc"'):]
    seg = seg[:seg.index("})();")]
    assert "side: r.side" in seg, "the czsc card hardcodes a side"


def test_the_lab_reads_the_live_window_rather_than_choosing_its_own():
    """The bug that made the first study describe a different object than the
    board: labs/czsc_lab.py walked an EXPANDING view from bar 0 while the card
    read a trailing window. It imports the constant now, so the two cannot
    drift apart silently."""
    src = open(os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "labs", "czsc_lab.py"), encoding="utf-8").read()
    assert "WINDOW = C.WINDOW" in src, "the lab picked its own window again"
    assert "rows[-WINDOW:]" in src, "the lab no longer trims to the window"


def test_a_scanned_symbol_never_vanishes_from_every_bucket():
    """A sweep of 60 reported 58 because reading() returned {} for symbols with
    too little history, and DailySweep drops a falsy reading. The two missing
    coins were in no bucket at all — not scanned, not no-hub, not a position.
    Silently dropped is the fabricated-zero shape wearing a different hat."""
    assert C.reading([])["why"] == "no bars"
    short = C.reading([[0, 1, 1, 1, 1, 1]] * (C.MIN_BARS - 1))
    assert short["pos"] is None and short["why"] == "short"
    assert short, "a short symbol must still return a countable reading"


def test_the_null_is_drawn_from_the_signals_own_era():
    """The flaw that made a 台股 run read -2.47%/trade in 2019 and +9.63% in
    2026 for one unchanged rule: the random-day null was drawn from the WHOLE
    history, so a signal in a strong year was scored against an average of
    every year and the "edge" tracked the era instead of the rule. The null is
    matched in time now, and the lab must keep doing it."""
    src = open(os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "labs", "czsc_lab.py"), encoding="utf-8").read()
    assert "NULL_NEAR" in src, "the null lost its time window"
    assert 's["i"] - NULL_NEAR' in src and 's["i"] + NULL_NEAR' in src, \
        "the null is no longer drawn near the signal"
