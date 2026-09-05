"""/strategies must READ the ledgers it quotes, not restate them.

The page's job is to say what each engine is and what it has actually done. A
figure typed into the template is true on the day it is typed and drifts
silently afterwards — and this page's whole claim to be worth reading is that
its numbers are the real ones.

Third occurrence of that drift in this project. The other two are guarded in
tests/test_flip_context.py (the Telegram alert) and tests/test_daily_watch_honesty.py
(the watchlist verdicts).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ── a page quoting a live ledger must read it ──────────────────────────────

def test_the_s2_tier_record_comes_from_the_ledger():
    """The template stated "⭐ 那層 −0.254R、勝率 25%，其他 −0.006R" as literals.
    By 2026-09-05 the ledger said −0.101R / 30% and −0.030R — the conclusion
    held (the ⭐ layer is still the worse one) but the digits were 2.5x out.

    Third time in this project that a number copied out of a live ledger went
    stale in place; see breakout_flip.live_line() and daily_watch.src_edge().
    """
    import os
    import re

    import app as APP

    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "strategies.html"),
              encoding="utf-8") as f:
        tpl = f.read()

    i = tpl.index("實際紀錄也同意")
    seg = tpl[i:i + 900]
    # strip Jinja comments — prose explaining the old literals is not the
    # literals. Matching prose instead of code has bitten this repo four times.
    code = re.sub(r"\{#.*?#\}", "", seg, flags=re.S)
    assert not re.search(r"[+-−]0\.\d{3}R", code), \
        "a measured R figure is hardcoded in the strategies template"
    assert "params.s2rec" in code, "the claim does not read the ledger"

    with APP.app.app_context():
        rec = APP._strategies_params().get("s2rec") or {}
    if rec:
        assert rec["star"]["n"] > 0 and rec["all"]["n"] > 0
        # the claim the sentence makes must still be the one the data supports
        assert rec["star"]["exp"] < rec["all"]["exp"], (
            "the page says the ⭐ tier is the worse one; the ledger no longer "
            f"agrees ({rec['star']['exp']:+.3f} vs {rec['all']['exp']:+.3f})")


def test_a_missing_ledger_states_nothing_rather_than_zero():
    """0 筆、+0.000R would be a claim about signals nobody has scored."""
    import inspect
    import re

    import app as APP

    with APP.app.app_context():
        rec = APP._strategies_params().get("s2rec")
    assert rec == {} or all(v.get("n") for v in rec.values()), \
        "a cohort with no rows is being rendered as a measured zero"

    # The behavioural check above cannot see the guard being removed: without
    # it a zero-row cohort divides by zero, the builder's own except catches
    # that, and s2rec comes back {} — which passes. So the guard itself is
    # pinned. Noted rather than dressed up as a behavioural test.
    src = inspect.getsource(APP._strategies_params)
    assert re.search(r"if\s+_n\s*>\s*0\s*:", src), \
        "the zero-row guard is gone; an unscored cohort would be published"


# ── an in-sample number never stands without its validation ────────────────

def test_the_ninety_trade_backtest_carries_the_walk_forward_beside_it():
    """The dashboard said 5+ lights are "clearly profitable (+0.24R)" and that
    raising the floor "tripled the strategy's expectancy" — from a 90-trade
    IN-SAMPLE backtest, on the same page as a strategy whose out-of-sample
    walk-forward measures -0.097R per trade in 2 of 6 folds.

    That is the claim this project has spent months disproving elsewhere: 48
    high-win-rate configs measured, 46 of them losing. The history is kept
    because it IS why the floor is 5; the validation that contradicts it now
    sits beside it instead of in a memory file.
    """
    import os
    import re

    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "index.html"),
              encoding="utf-8") as f:
        html = f.read()
    code = re.sub(r"<!--.*?-->", "", html, flags=re.S)   # prose is not markup

    i = code.find("34.6% win")
    assert i > 0, "the light-threshold history is gone entirely"
    # A window either side: "in-sample" qualifies the sentence and therefore
    # sits BEFORE the figure it qualifies. A forward-only slice missed it and
    # failed a page that was correct.
    seg = code[max(0, i - 400):i + 900]
    assert "0.097" in seg, \
        "the in-sample result is stated without the walk-forward that failed"
    assert "in-sample" in seg or "樣本內" in seg, \
        "the 90-trade figure is not labelled as in-sample"
    for oversold in ("clearly profitable", "proved", "tripled"):
        assert oversold not in seg, \
            f"the page still says {oversold!r} about a rule that failed validation"
