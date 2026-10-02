"""🏅 OI 異常 · 高品質 — which pile-ups to read first, and how that gets earned.

Owner, 2026-09-28: 「there are so many coin but i wanna if it is a high
quality one then it should be special … like high confidence」. The tier is
three facts (rare, big, persistent) and the tile prints them; it becomes a
stronger word only if crowd_outcomes, which now scores each tier apart, says
so. These tests hold both halves: the facts are computed honestly, and the
page never claims the outcome ahead of the record.
"""
import os
import re

import crowd_outcomes as O
import crowd_radar as C

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = 1_800_000_000.0


def _row(**kw):
    r = {"symbol": "XUSDT", "state": "longs_opening", "pctile": 99.8,
         "notional": 20e6, "hits": 3, "ts": NOW - 600}
    r.update(kw)
    return r


# ── the facts ───────────────────────────────────────────────────────────────

def test_all_three_facts_make_the_top_tier():
    q = C.quality(_row(), now=NOW)
    assert q["tier"] == "top" and q["rare"] and q["big"] and q["persistent"] and q["fresh"]


def test_two_of_three_is_the_second_tier():
    assert C.quality(_row(notional=3e6), now=NOW)["tier"] == "good"
    assert C.quality(_row(hits=1), now=NOW)["tier"] == "good"
    assert C.quality(_row(pctile=98.5), now=NOW)["tier"] == "good"


def test_one_fact_is_no_tier():
    assert C.quality(_row(notional=3e6, hits=1), now=NOW)["tier"] is None


def test_a_missing_reading_is_unmeasured_not_a_pass_or_a_fail():
    """A coin whose notional was never recorded is not small — it is
    unmeasured, and must neither earn the fact nor be graded as lacking it."""
    q = C.quality(_row(notional=None), now=NOW)
    assert q["big"] is None
    assert q["tier"] == "good", "a missing reading was counted as a pass"


def test_a_run_that_stopped_firing_gets_no_tier():
    old = _row(ts=NOW - (C.QUALITY_FRESH_H + 1) * 3600)
    q = C.quality(old, now=NOW)
    assert q["fresh"] is False and q["tier"] is None


def test_run_length_chains_alerts_like_episodes_do():
    rows = [{"symbol": "A", "ts": 100_000}, {"symbol": "A", "ts": 100_000 - 3600},
            {"symbol": "A", "ts": 100_000 - 3600 - C.EPISODE_GAP_SEC - 1},
            {"symbol": "B", "ts": 99_999}]
    assert C.run_length(rows, "A") == 2, "a gap longer than an episode did not end the run"
    assert C.run_length(rows, "Z") == 0


def test_persistence_is_counted_in_time_not_in_horizons():
    """「four windows agree」 is one 2h spike seen four times — a 24h window
    contains it. The persistence fact must come from the run of alerts."""
    import inspect
    src = inspect.getsource(C.quality)
    assert "hits" in src and "span_rows" not in src and "spans" not in src


# ── the board and the book ──────────────────────────────────────────────────

def test_the_board_carries_the_tier_and_the_rule():
    store = {"recent": [_row(ts=NOW - 60), _row(symbol="YUSDT", notional=1e6, hits=1, ts=NOW - 60)]}
    v = C.web_view(store, now=NOW)
    tiers = {r["symbol"]: r["quality"]["tier"] for r in v["recent"]}
    assert tiers["YUSDT"] is None
    q = v["quality_rule"]
    assert q["rare_pctile"] == C.QUALITY_RARE_PCTILE and q["min_notional"] == C.QUALITY_MIN_NOTIONAL
    assert q["min_hits"] == C.QUALITY_MIN_HITS and q["fresh_h"] == C.QUALITY_FRESH_H


def test_the_tier_is_stamped_at_alert_time_before_the_book_notes_it():
    import inspect
    src = inspect.getsource(C)
    i = src.index('row["quality"] = quality(')
    j = src.index("crowd_outcomes.note(store, row)")
    assert i < j, "the book records the row before its tier exists"


def test_the_book_keeps_rated_none_apart_from_unrated():
    store = {}
    O.note(store, dict(_row(), quality={"tier": None}))
    O.note(store, dict(_row(symbol="B", ts=NOW - 500), quality={"tier": "top"}))
    O.note(store, _row(symbol="OLD", ts=NOW - 400))          # recorded before tiers
    tiers = {e["symbol"]: e["quality"] for e in store["book"]["open"].values()}
    assert tiers == {"XUSDT": "none", "B": "top", "OLD": None}


def test_the_summary_scores_each_tier_apart():
    store = {}
    for n in range(4):
        O.note(store, dict(_row(symbol=f"T{n}", ts=NOW - 900 - n), quality={"tier": "top"}))
    O.note(store, dict(_row(symbol="N0", ts=NOW - 950), quality={"tier": None}))
    O.note(store, _row(symbol="U0", ts=NOW - 960))           # unrated
    for e in store["book"]["open"].values():
        e["ret"] = {"4": 1.0}
    q = O.summary(store)["quality"]
    assert q["top"]["n"] == 4 and q["none"]["n"] == 1 and q["good"]["n"] == 0
    assert q["top"]["states"]["longs_opening"]["n"] == 4
    assert sum(t["n"] for t in q.values()) == 5, "an unrated row was graded into a tier"


# ── the page ────────────────────────────────────────────────────────────────

def _oi_block():
    src = open(os.path.join(HERE, "templates", "index.html"), encoding="utf-8").read()
    i = src.index('data-card="oi"')
    return src[i:src.index("wolfLive('oi'", i)]


def test_the_tile_names_facts_and_never_claims_confidence():
    b = _oi_block()
    code = "\n".join(line.split("//")[0] for line in b.split("\n"))
    for claim in ("高信心", "High confidence", "high confidence"):
        assert claim not in code, f"the OI tile claims {claim!r} ahead of the record"
    # 2026-10-02: the ⭐ tier is the board's BEST FILTER, and its header says
    # what that filter has done forward (star_evidence) — "高品質" would claim
    # a quality the record contradicts (OI ⭐ measured −2.33% at 4h).
    assert "wolfStarWord()" in b and "wolfStarVerdict('oi')" in b
    assert "T('高品質', 'High quality')" not in b


def test_the_thresholds_come_from_the_server():
    b = _oi_block()
    assert "d.quality_rule" in b and "q.rare_pctile" in b and "q.min_notional" in b
    assert not re.search(r"99\.5|10000000|10e6", b), "a quality threshold is copied into the page"


def test_a_server_without_tiers_draws_no_featured_row():
    """Mid-deploy the template reloads before the web process restarts; an
    empty ⭐ row would then say 「nothing meets all three」, which is false."""
    b = _oi_block()
    assert "if (!q) { box.innerHTML = ''; return; }" in b

