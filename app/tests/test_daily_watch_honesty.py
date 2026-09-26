"""每日觀察清單's headline is "N 個引擎", and that reads as confluence.

A reader takes "5 個引擎 多" as five independent things agreeing. They are only
evidence if they have edge — and every engine feeding this list has now been
measured, at size, and none of them does:

    S2 信心量表     gross +0.164 ATR against a 0.772 ATR round trip
    壓力翻支撐       -0.180R   CI [-0.350, -0.010]   interval excludes zero
    供需區          -0.418R   CI [-0.577, -0.258]   interval excludes zero
    S4 掃描         +0.052R ±0.165                  interval contains zero
    OI 異常         a description; expresses no direction to be right about

隧道翻多 (-0.094R/hour, CI [-0.179, -0.008]) and 隧道上方爆量 (-0.202R/hour,
CI [-0.293, -0.112]) were REMOVED from the count on 2026-09-03. They are not
unproven, they are proven to lose, and neither ships an entry, a stop or a
target — so nothing downstream lost a capability, only a vote in a number that
implied evidence.

Adding losing detectors together does not produce an edge. This file makes
sure the page can never show the count without showing that.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import re

import daily_watch as W  # noqa: E402

TPL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "templates", "index.html")


def test_the_two_proven_losers_are_not_counted():
    """Both measured negative with intervals clear of zero, and both ship no
    entry/stop/target — their own cards say 只做觀察."""
    assert "vegas" not in W.SRC_ZH
    assert "thrust" not in W.SRC_ZH


def test_every_counted_engine_declares_what_it_measured():
    """A chip must never reach the page without its verdict attached."""
    missing = [s for s in W.SRC_ZH if s not in W.SRC_EDGE]
    assert not missing, f"engines counted with no measured verdict: {missing}"


def test_no_engine_claims_an_edge_it_does_not_have():
    """If one ever does earn a positive measurement, this test is the place to
    change — deliberately, with the number that justifies it."""
    for src, e in W.SRC_EDGE.items():
        assert e["kind"] in ("neg", "flat", "desc", "pos"), (src, e)
        assert e.get("note"), f"{src} has a verdict with no number behind it"
    assert not [s for s, e in W.SRC_EDGE.items() if e["kind"] == "pos"], (
        "an engine is marked positive — if that is real, cite the measurement "
        "here and in the card; if it is not, this is the claim the page makes "
        "to a reader deciding whether to act")


def test_rows_report_how_many_engines_actually_have_edge(monkeypatch):
    """Through the REAL function, not a hand-rolled copy of its arithmetic —
    a test that reimplements the logic it is checking passes when the shipped
    code is deleted.

    Reads TODAY'S REAL tally on purpose, which is why it opts back out of the
    conftest redirect: the point is that whatever is actually on the page
    carries its verdicts, and a fixture list would only prove that a fixture
    does. `do_refresh=False` is what makes that safe — it opens the file and
    never writes it.
    """
    import os as _os
    monkeypatch.setattr(W, "STATE_FILE", _os.path.join(
        _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
        "daily_watch.json"))
    rows = (W.top(do_refresh=False) or {}).get("top") or []
    if not rows:
        import pytest
        pytest.skip("no coins on today's list yet")
    for r in rows:
        assert "engines_with_edge" in r, "the row does not carry the edge count"
        want = sum(1 for w in r["why"]
                   if W.SRC_EDGE.get(w["src"], {}).get("kind") == "pos")
        assert r["engines_with_edge"] == want
        assert r["engines_with_edge"] <= r["engines"]
        for w in r["why"]:
            assert w.get("edge"), f"{w['src']} chip carries no verdict"


def test_the_card_says_what_its_odds_are_not():
    """The engine-count card is gone (2026-09-26 — its own record lost 1.48%
    to a random coin at +24h). Its successor prints a rate, and a rate beside
    a coin reads as a promise unless the card says which question it answers."""
    src = open(TPL, encoding="utf-8").read()
    assert "不是「會不會賺」" in src and "not profit" in src
    assert "rt.edge" in src, "the card no longer states why the old list went"


# ── a deleted engine must stop voting ──────────────────────────────────────

def test_no_watchlist_source_reads_a_file_nothing_writes():
    """S4 was deleted 2026-08-26. strategy4_signals.json stayed on disk holding
    its last sighting, and the reader had NO freshness guard — unlike
    top_picks, which gates the same file through _fresh() — so one nine-day-old
    signal (UNI short) was re-noted as a CURRENT engine vote every day since.

    This list's headline is "N 個引擎" and a reader takes that as confluence, so
    a phantom vote from a deleted engine inflates the exact number the page
    exists to report.
    """
    import inspect
    import re

    import daily_watch as W

    # Comments stripped: this file explains the retirement in prose, and prose
    # naming the file is not the same as code opening it. Matching prose is a
    # mistake this project has made three times.
    code = "\n".join(re.sub(r"#.*$", "", ln) for ln in
                     inspect.getsource(W).split("\n"))
    assert "strategy4_signals" not in code, \
        "daily_watch still reads strategy4_signals.json, which nothing writes"
    assert "s4" not in W.SRC_ZH, "S4 is still a listed engine"
    assert "s4" not in W._STUDY, "S4 still carries an edge verdict"


def test_every_listed_source_has_an_edge_verdict():
    """A chip with no verdict beside it reads as evidence. Retiring an engine
    from SRC_ZH without removing its verdict, or vice versa, leaves one of
    those two states."""
    import daily_watch as W

    edges = W.src_edge()
    missing = [k for k in W.SRC_ZH if k not in edges]
    assert not missing, f"listed engines with no verdict: {missing}"
    extra = [k for k in edges if k not in W.SRC_ZH]
    assert not extra, f"verdicts for engines no longer listed: {extra}"


def test_the_suite_cannot_write_the_production_record():
    """run_all.sh runs this suite as its pre-flight gate, so whatever the tests
    write is written on EVERY restart. That is exactly how the S6 book was
    destroyed and left a settled_ts in 2033.

    Both of this list's stores are written by an ordinary page load — the
    dashboard calls /api/daily_watch, which folds today's sightings into the
    tally and, since the list started recording its crossings, appends rows to
    the follow-through ledger. Neither was redirected until this was found.
    """
    import followthrough as F

    app_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for label, path in (("daily_watch", W.STATE_FILE),
                        ("followthrough", F.STORE_FILE)):
        assert not os.path.abspath(path).startswith(app_dir + os.sep), \
            f"{label} writes the production file during tests: {path}"

def test_the_ranking_counts_only_the_engines_the_card_shows(monkeypatch):
    """A retired engine must not pick which coins sit at the top.

    隧道上方爆量 was dropped from SRC_ZH on 2026-09-03 for measuring -0.202R with
    an interval clear of zero, but the retirement was only applied to the
    DISPLAY: `_sightings()` kept recording thrust votes and `hits` summed every
    source, while `hits` is the ranking's second sort key. So a detector with no
    chip, no vote in the 「N 個引擎」 badge and a proven negative expectancy still
    chose the order — 34 of 494 coins carried contaminated counts the day it was
    found, one of them 70 thrust votes against 9 real ones.

    The fix is the module's own stated discipline, FILTER ON READ: the count is
    derived from the same subset the card renders, so a future retirement heals
    the ordering the way it already heals the chips.
    """
    import daily_watch as W
    from test_daily_watch import _fake
    both = {
        # QUIET wins on engines the card shows; LOUD only looks busier because
        # of a source that is not in SRC_ZH.
        "QUIET": {"s2": {"note": "做多", "side": "long"},
                  "zone": {"note": "做多", "side": "long"}},
        "LOUD": {"s2": {"note": "做多", "side": "long"},
                 "zone": {"note": "做多", "side": "long"}},
    }
    monkeypatch.setattr(W, "_sightings", _fake(both))
    for _ in range(3):
        W.refresh(force=True)
    # Now hand LOUD a pile of votes from a source SRC_ZH does not contain.
    louder = dict(both)
    louder["LOUD"] = {**both["LOUD"], "thrust": {"note": "隧道上方", "side": "long"}}
    monkeypatch.setattr(W, "_sightings", _fake(louder))
    for _ in range(9):
        W.refresh(force=True)

    rows = {r["base"]: r for r in W.top(do_refresh=False)["top"]}
    assert set(rows) == {"QUIET", "LOUD"}
    assert "thrust" not in {w["src"] for w in rows["LOUD"]["why"]}, \
        "a retired engine is being rendered"
    assert rows["LOUD"]["hits"] == rows["QUIET"]["hits"], (
        "the ranking key counted a retired engine: "
        f'LOUD={rows["LOUD"]["hits"]} QUIET={rows["QUIET"]["hits"]}')


def test_nothing_records_votes_for_an_engine_the_card_filters_out():
    """The collector and the display must agree about which engines exist.

    Filtering on read is what heals history; still COLLECTING a retired engine
    grows the state file with votes nothing may ever read, and it is how the
    contamination above survived a retirement that looked complete.
    """
    import inspect

    import daily_watch as W
    # COMMENTS ARE SOURCE. The retirement note in _sightings() quotes the very
    # call it says was deleted, and scanning the raw text matched that quote —
    # the same trap a literal data-card="…" inside a comment sprang on the
    # layout registry. Strip comments before looking for calls.
    src = "\n".join(ln.split("#", 1)[0] for ln
                    in inspect.getsource(W._sightings).splitlines())
    recorded = set(re.findall(r'note\([^,]+,\s*"([a-z0-9_]+)"', src))
    unknown = recorded - set(W.SRC_ZH)
    assert not unknown, f"collected but never shown: {sorted(unknown)}"


def test_the_direction_belongs_to_the_engines_that_named_one():
    """「4 個引擎 多」 was true of the count and false of the word.

    OI 異常 reports that open interest moved abnormally and deliberately
    expresses NO side — it is the one note() call in _sightings with
    side=None. But the badge printed `engines` (which includes it) and then
    appended 多, so every row on the board claimed one more engine agreeing on
    direction than had actually said anything. On a row whose OI reading was
    持倉 -7.0% — open interest FALLING — the silent fourth was padding a long
    headline.

    `engines` stays the number flagged, because that is what the card's header
    promises and what the tiers rank by. `n_side` is what the direction may
    claim, and the two are now rendered as separate facts.
    """
    import daily_watch as W
    from test_daily_watch import _fake
    import pytest
    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setattr(W, "_sightings", _fake({
            "AAA": {"s2": {"note": "做多", "side": "long"},
                    "zone": {"note": "做多", "side": "long"},
                    "flip": {"note": "做多", "side": "long"},
                    # the engine that names no side
                    "oi": {"note": "持倉 -7.0%", "side": None}},
        }))
        r = W.top()["top"][0]
    finally:
        monkeypatch.undo()
    assert r["engines"] == 4, "the flag count should still count every engine"
    assert r["n_side"] == 3, "only three of them named a side"
    assert r["n_nodir"] == 1
    assert r["side"] == "long", "the three that spoke all said long"
    assert r["n_side"] < r["engines"], (
        "this is the case the badge has to render differently — if they are "
        "ever equal here the test has stopped covering the bug")


def test_an_undirected_engine_cannot_create_a_side_on_its_own():
    """A coin flagged ONLY by OI has no direction to report, and the row must
    not borrow one. Turning "we did not say" into a side is the same class of
    fabrication as turning a missing reading into a zero."""
    import daily_watch as W
    from test_daily_watch import _fake
    import pytest
    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setattr(W, "_sightings", _fake({
            "BBB": {"oi": {"note": "持倉 +31.8%", "side": None}},
        }))
        r = W.top()["top"][0]
    finally:
        monkeypatch.undo()
    assert r["side"] is None and r["n_side"] == 0 and r["engines"] == 1
