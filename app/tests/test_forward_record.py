"""📒 實盤紀錄 — the forward record, and the three ways it could lie.

BUILT 2026-09-13 because /performance was measuring the wrong thing. It was
built around 84 rows in signals.db whose P&L took exactly three values —
-4.0% (34 rows), +2.0% (20), +6.0% (14) — the bracket levels. The "record" was
the bracket replayed against itself, for a rule that has failed every
walk-forward this project has run. The owner wiped it and asked for the page to
be rebuilt on the record the dry-run engines actually kept.

What this file holds is the three ways that record could be made to say
something it does not:

  1. ADDING UP THINGS THAT ARE NOT THE SAME. Three families live here — trades
     settled in PERCENT (S5–S8, fixed-time exit, no stop), trades settled in R
     (zones/flips, which carry a stop), and OBSERVATIONS (vegas/thrust, which
     take no position at all and are measured as a forward move at a horizon).
     A -0.31R zone trade, a -0.31% S5 trade and a -0.31% 24h reading are three
     different events.

  2. INVENTING A VERDICT. The page lists engines side by side, so a
     manufactured grade is the worst bug available to it. A verdict exists only
     where the book publishes an interval, and the word comes from reality's
     vocabulary.

  3. HIDING THE CUT. zones has 820 settled trades and retains 400 rows. The
     per-trade figure covers 820; the log can only show 400.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import forward_record as FR  # noqa: E402

TPL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "templates", "performance.html")


def _tpl():
    with open(TPL, encoding="utf-8") as f:
        return f.read()


# ── 1. three families, never one number ─────────────────────────────────────

def test_every_engine_declares_its_unit():
    board = FR.board()
    assert board["engines"], "no engines at all"
    for e in board["engines"]:
        assert e["unit"] in ("pct", "R", "horizon"), e


def test_an_observation_engine_contributes_no_trades():
    """vegas and thrust ship no entry, stop or target — their own cards say
    只做觀察. Listing a reading as a trade invents a position nobody took."""
    board = FR.board()
    obs = {e["key"] for e in board["engines"] if e["unit"] == "horizon"}
    assert obs, "the observation family disappeared"
    assert not [t for t in board["trades"] if t["engine"] in obs], \
        "an engine that takes no position contributed rows to the trade log"


def test_the_settled_count_excludes_observations():
    """Adding readings to trades reports a number of trades that were never
    taken."""
    b = FR.board()
    trades = sum(e.get("n") or 0 for e in b["engines"] if e["unit"] != "horizon")
    obs = sum(e.get("n") or 0 for e in b["engines"] if e["unit"] == "horizon")
    assert b["settled"] == trades
    assert b["observed"] == obs
    assert obs > 0, "nothing is being counted as an observation — check the split"


def test_an_observation_reports_up_rate_not_win_rate():
    """Nothing was bought, so nothing won. `up_pct` is how often price was
    higher at the horizon, which is a different claim."""
    for e in FR.board()["engines"]:
        if e["unit"] == "horizon":
            assert e.get("wr") is None, f"{e['key']} claims a win rate"
            assert "up_pct" in e, f"{e['key']} reports no up-rate either"


def test_the_page_groups_by_unit_and_says_they_do_not_add():
    t = _tpl()
    assert "Settled trades — in %" in t and "Settled trades — in R" in t
    assert "Observations — no position taken" in t
    assert "not addable" in t or "不能相加" in t, \
        "nothing on the page says R and % cannot be added"


# ── 2. no invented verdict ──────────────────────────────────────────────────

def test_a_book_without_an_interval_gets_no_verdict():
    for e in FR.board()["engines"]:
        if not e.get("ci"):
            assert e["verdict"]["tag"] is None, \
                f"{e['key']} has no interval but carries a verdict"


def test_a_verdict_comes_from_the_shared_vocabulary():
    import reality
    words = set()
    for tag in ("positive", "probably positive", "no edge",
                "probably negative", "negative", "too few"):
        words.update(w for w in reality.short_words(tag) if w)
    for e in FR.board()["engines"]:
        v = e["verdict"]
        if v["tag"]:
            assert v["zh"] in words and v["en"] in words, v


def test_the_verdict_reads_the_engines_own_expectancy():
    """tag_from_ci(exp, lo, hi) takes the point estimate first. Passing None
    for it returns "too few" for everything — which it did, and made a book
    with 820 settled trades and an interval entirely below zero read as
    'not enough data'."""
    import inspect
    src = inspect.getsource(FR.board)
    assert 'row.get("per_trade")' in src, \
        "the verdict is not being given the engine's own expectancy"


def test_the_browser_writes_no_verdict_of_its_own():
    t = _tpl()
    for word in ("偏正", "偏負", "無優勢", "樣本太少", "正期望值", "負期望值"):
        assert word not in t, f"the page writes the verdict {word!r} itself"
    assert "v.zh" in t and "v.en" in t, "the page no longer reads the server's word"


# ── 3. the cut is disclosed ─────────────────────────────────────────────────

def test_a_book_that_retains_fewer_rows_than_it_counts_says_so():
    board = FR.board()
    capped = [e for e in board["engines"]
              if e.get("kept") is not None and e.get("n") and e["kept"] < e["n"]]
    assert capped, ("no book is currently retaining fewer rows than it counts — "
                    "if that is now true everywhere, this test has nothing to "
                    "guard and should be removed deliberately")
    assert "keeps " in _tpl() or "保留 " in _tpl(), \
        "the page does not disclose that the log holds fewer rows than the count"


def test_the_trade_log_states_when_it_is_truncated():
    assert re.search(r"latest \$\{shown\} of|最近 \$\{shown\} 筆", _tpl()), \
        "a truncated log does not say so, which reads as 'that is all of them'"


# ── the old record is gone, and stays gone ──────────────────────────────────

def test_the_retired_strategy_1_record_is_not_rendered_any_more():
    t = _tpl()
    for gone in ("perf-cards-body", "symbol-search", "pnl-modal", "tier-modal",
                 "convictionWinRateChart", "hourChart"):
        assert f'id="{gone}"' not in t, f"{gone} is back"
    assert "stats." not in t, "the page reads the retired record's stats again"


def test_strategy_1_no_longer_writes_the_record():
    """Wiping a DB that something still writes just restarts the same record."""
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "bot.py"), encoding="utf-8").read()
    assert "S1_KEEPS_RECORD" in src
    assert re.search(r"if not S1_KEEPS_RECORD:\s*\n\s*return False", src), \
        "the writer is not actually gated"


def test_a_missing_book_is_reported_not_zeroed():
    """"this book could not be read" and "this book has no trades" are
    different facts, and a zero would state the second one."""
    import inspect
    src = inspect.getsource(FR.board)
    assert 'row["error"]' in src and 'row["n"] = None' in src, \
        "a dead book would render as an engine with zero trades"


# ── 3. the percent books carry a day-clustered interval ─────────────────────

def test_clustered_ci_is_wider_when_trades_share_a_day():
    """Twelve trades on three days is three pieces of evidence, not twelve.
    The same values spread one per day must give a NARROWER interval."""
    import reality
    vals = [1.0, 1.2, 0.8, 1.1] + [-1.0, -0.9, -1.1, -1.2] + [0.3, 0.2, 0.4, 0.1]
    bunched = ["d1"] * 4 + ["d2"] * 4 + ["d3"] * 4
    spread = [f"d{i}" for i in range(12)]
    wide = reality.clustered_ci(vals, bunched, min_clusters=2)
    narrow = reality.clustered_ci(vals, spread, min_clusters=2)
    assert (wide[1] - wide[0]) > (narrow[1] - narrow[0])


def test_too_few_days_means_no_interval():
    import reality
    assert reality.clustered_ci([1.0, -1.0, 2.0], ["a", "a", "b"]) is None


def test_a_percent_book_gets_its_interval_from_its_own_rows(monkeypatch):
    """Book.stats() has no interval; forward_record now derives one from the
    book's settled rows, clustered by fire day, and the verdict follows."""
    import forward_record as FR
    import strategy5_outcomes as S5O
    day = 86400
    rows = [{"net_pct": -1.0 + (i % 3) * 0.1, "gross_pct": 0.0,
             "fired_ts": 1_790_000_000 + (i % 40) * day, "entry": 1.0}
            for i in range(80)]
    S5O.save({"rows": rows})
    e = FR._pct_engine(S5O)
    assert e["days"] == 40
    assert e["ci"] and e["ci"][1] < 0
    v = FR._verdict(e["per_trade"], e["ci"], e["n"])
    assert v["tag"] in ("negative", "probably negative")
