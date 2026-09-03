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


def test_rows_report_how_many_engines_actually_have_edge():
    """Through the REAL function, not a hand-rolled copy of its arithmetic —
    a test that reimplements the logic it is checking passes when the shipped
    code is deleted."""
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


def test_the_card_shows_the_caveat_next_to_the_count():
    src = open(TPL, encoding="utf-8").read()
    assert "engines_with_edge" in src, \
        "the card renders the engine count without reading the edge count"
    assert "不等於幾個證據" in src, \
        "the card states the count without saying what it is not"
