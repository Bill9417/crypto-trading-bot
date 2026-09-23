"""Yahoo rewrites its whole history on a split. Stored levels must follow.

The levels for a setup are stored on the signal day. The moment a split or a
stock dividend takes effect, Yahoo re-scales EVERY bar it serves — including
bars from before the event — so those stored levels are suddenly in a price
scale the series no longer uses, and every comparison against them is
meaningless.

MEASURED, 2026-09-05, both real:

  6669 緯穎 — split 2982.7947:1000 effective 2026-09-02. Stored ref 6435,
    sl 5449, tp 8079 against a series that had become ~2200-2600. The settle
    read that as a crash through the stop and booked -1.0R. On the adjusted
    scale the stop was 1827 and was never touched (low 2112), while the target
    2708 was HIT on 2026-09-02 (high 2875). The book's biggest winner was
    recorded as its worst loser, and it moved the headline from +1.07R to
    +0.78R per trade.

  2890 永豐金 — 1020:1000 配股. Its stop and target sat 2% off the scale the
    stock trades on, LIVE on a page a non-technical reader acts from.

The anchor is the signal bar's own close, because `ref` was taken from it. If
those two disagree now, what happened in between was an adjustment.
"""
import os
import sys
from datetime import datetime, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tw_stocks as T  # noqa: E402


def _bars(closes, start="2026-08-14", lows=None, highs=None):
    """[(ts, o, h, l, c, v)] on consecutive days from `start`."""
    d0 = datetime.strptime(start, "%Y-%m-%d").replace(tzinfo=T.TZ)
    out = []
    for i, c in enumerate(closes):
        lo = (lows or closes)[i]
        hi = (highs or closes)[i]
        out.append(((d0 + timedelta(days=i)).timestamp(), c, hi, lo, c, 1000))
    return out


def test_a_split_rescales_the_stored_levels():
    """6669's exact numbers."""
    ratio = 2982.7947 / 1000.0
    rec = {"code": "6669", "date": "2026-08-14", "ref": 6435.0,
           "sl": 5448.834385744004, "tp": 8078.609357093326,
           "peak": 7000.0, "trail": 6000.0}
    bars = _bars([6435.0 / ratio, 2200.0, 2300.0])
    applied = T.adjust_for_corporate_action(rec, bars)
    assert applied == pytest.approx(ratio, rel=1e-4)
    assert rec["ref"] == pytest.approx(6435.0 / ratio, rel=1e-6)
    assert rec["sl"] == pytest.approx(5448.834385744004 / ratio, rel=1e-6)
    assert rec["tp"] == pytest.approx(8078.609357093326 / ratio, rel=1e-6)
    for k in ("peak", "trail"):
        assert rec[k] < 6435.0, f"{k} was left on the old scale"
    assert rec["adj_ratio"] == pytest.approx(ratio, rel=1e-4)


def test_the_split_trade_settles_as_a_target_not_a_stop():
    """The whole point. Same bars, through the real settle path."""
    ratio = 2982.7947 / 1000.0
    rec = {"code": "6669", "date": "2026-08-14", "ref": 6435.0,
           "sl": 5448.834385744004, "tp": 8078.609357093326}
    # signal bar, then a run up to the adjusted target (2708) with the
    # adjusted stop (1827) never touched
    closes = [6435.0 / ratio, 2274.7, 2284.8, 2413.8, 2378.6, 2615.0, 2610.0]
    highs = [c for c in closes[:-1]] + [2875.0]
    lows = [c * 0.98 for c in closes]
    out = T.reconcile_setup(dict(rec), _bars(closes, lows=lows, highs=highs))
    assert out.get("hit"), "nothing settled at all"
    assert out["hit"]["kind"] == "tp", (
        f"settled as {out['hit']['kind']} — the split still reads as a crash")


def test_a_two_percent_stock_dividend_is_caught():
    """2890's case. Small, but it is the difference between a stop that fires
    and one that does not."""
    rec = {"code": "2890", "date": "2026-07-15", "ref": 39.95,
           "sl": 36.4864, "tp": 45.7168}
    applied = T.adjust_for_corporate_action(rec, _bars([39.1667, 39.5], start="2026-07-15"))
    assert applied == pytest.approx(1.02, rel=1e-3)
    assert rec["sl"] == pytest.approx(36.4864 / 1.02, rel=1e-4)


def test_ordinary_float_noise_does_not_rescale_anything():
    """Yahoo's floats wobble at ~1e-7. Rescaling on that would move every
    level on every pass."""
    rec = {"code": "1101", "date": "2026-08-14", "ref": 24.25,
           "sl": 22.67, "tp": 26.88}
    before = dict(rec)
    assert T.adjust_for_corporate_action(rec, _bars([24.250000381, 24.3])) == 1.0
    assert "adj_ratio" not in rec, "float noise triggered a rescale"
    # The anchor IS recorded — "did not rescale" is not the same claim as "did
    # not check". Everything a reader trades off must be untouched.
    assert {k: v for k, v in rec.items() if k != "adj_ref_close"} == before
    assert rec["adj_ref_close"] == 24.250000381


def test_a_missing_signal_bar_changes_nothing():
    """Out of range history is not an adjustment. Guessing here would invent
    levels rather than repair them."""
    rec = {"code": "X", "date": "2026-01-01", "ref": 100.0, "sl": 90.0, "tp": 115.0}
    before = dict(rec)
    assert T.adjust_for_corporate_action(rec, _bars([50.0, 51.0])) == 1.0
    assert rec == before


def test_an_absurd_ratio_is_refused():
    """A ratio outside the bounds is a data fault, not a corporate action."""
    rec = {"code": "X", "date": "2026-08-14", "ref": 100.0, "sl": 90.0, "tp": 115.0}
    before = dict(rec)
    assert T.adjust_for_corporate_action(rec, _bars([0.0001])) == 1.0
    assert rec == before


def test_the_settle_rescales_before_it_compares():
    import inspect
    src = inspect.getsource(T.reconcile_setup)
    assert "adjust_for_corporate_action" in src
    assert src.index("adjust_for_corporate_action") < src.index('rec.get("sl")'), \
        "levels are read before the rescale — the comparison uses the old scale"


def test_no_live_setup_is_off_its_own_price_scale():
    """On the REAL state: every stored ref must still match the close it was
    taken from. This is the check that found 2890."""
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "tw_stocks_state.json")
    if not os.path.exists(path):
        pytest.skip("no state file")
    with open(path, encoding="utf-8") as f:
        setups = (json.load(f) or {}).get("active_setups") or []
    # `adj_ratio` is PROVENANCE — the ratio that WAS applied — and it stays on
    # the row forever. This guard used to read it as "still needs adjusting",
    # so the first genuinely repaired row (2890 永豐金, 2026-09-07) failed it
    # even though its ref matched its signal-bar close to 1.000000. A guard
    # that fires on success blocks every deploy and teaches you to ignore it.
    #
    # The checkable invariant is the ANCHOR: adjust_for_corporate_action stores
    # the close `ref` was taken from, and after a repair the two agree by
    # construction. They disagree only if a repair did not take, or if
    # something moved `ref` without going back through the rescaler.
    bad = []
    for s in setups:
        anchor, ref = s.get("adj_ref_close"), s.get("ref")
        if not isinstance(anchor, (int, float)) or not anchor:
            continue          # written before the anchor existed; next scan fills it
        if not isinstance(ref, (int, float)) or not ref:
            continue
        if abs(ref / anchor - 1.0) > T.ADJ_TOL and not s.get("hit"):
            bad.append((s["code"], ref, anchor))
    assert not bad, f"ref no longer matches the close it was taken from: {bad}"


# ── the digest must carry its baseline ─────────────────────────────────────

def test_the_digest_states_the_null_not_just_the_raw_return():
    """BACKTEST_NOTE was a frozen string advertising "近一年 勝率58% ·
    每筆+5.0% · PF 2.78" with no baseline — appended to EVERY digest, so it is
    the number the family receives on LINE. The page that digest links to says
    the opposite: against a random-day entry matched on stock, hold and regime,
    the picking is worth -0.393% and -0.209%.

    A raw per-trade figure on a long-only rule through a rising TAIEX is drift
    wearing a rule's name.
    """
    note = T.backtest_note()
    ns = T.NULL_STUDY
    assert f"{ns['pullback']['edge']:+.2f}" in note, "the pullback null is absent"
    assert f"{ns['breakout']['edge']:+.2f}" in note, "the breakout null is absent"
    assert f"{ns['regime_worth']:+.2f}" in note, "the one measured edge is absent"
    assert "隨機" in note, "no baseline is named at all"
    # The OLD PHRASES, not bare numbers. A first version asserted "58%" was
    # absent and tripped on the legitimate 濾網關 +0.58% — the same
    # substring-without-context mistake this repo keeps making in guards.
    for gone in ("勝率58%", "每筆+5.0%", "PF 2.78"):
        assert gone not in note, f"the unbaselined claim {gone!r} is back"


def test_the_digest_note_is_derived_not_frozen(monkeypatch):
    """Change the study, and the message must change with it."""
    ns = dict(T.NULL_STUDY)
    ns["regime_worth"] = 9.99
    monkeypatch.setattr(T, "NULL_STUDY", ns)
    assert "+9.99" in T.backtest_note(), "the digest quotes a frozen copy"


def test_the_digest_leads_with_the_thing_that_measured_positive():
    note = T.backtest_note()
    assert note.index("大盤紅綠燈") < note.index("回檔選股"), \
        "the picking is listed above the only part with evidence"


# ── a total needs its span ─────────────────────────────────────────────────

def test_the_record_carries_when_not_just_how_much():
    """"累計成績" reads as months of evidence. It was nine rows over eight
    days with five exiting on one date, and no date appeared anywhere."""
    rows = [{"kind": "tp", "r": 1.667, "date": "2026-08-14", "exit_date": "2026-09-03"},
            {"kind": "tp", "r": 1.667, "date": "2026-08-18", "exit_date": "2026-09-03"},
            {"kind": "sl", "r": -1.0, "date": "2026-08-20", "exit_date": "2026-08-27"}]
    st = T.record_stats(rows)
    assert st["first_exit"] == "2026-08-27" and st["last_exit"] == "2026-09-03"
    assert st["span_days"] == 8
    assert st["busiest_exit_n"] == 2, "exit concentration is not reported"


def test_an_empty_ledger_reports_no_span_rather_than_zero_days():
    st = T.record_stats([])
    assert st["first_exit"] is None and st["span_days"] is None


def test_the_page_shows_the_span():
    import os
    import re
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "tw.html"), encoding="utf-8") as f:
        tpl = f.read()
    seg = tpl[tpl.index("累計成績"):tpl.index("累計成績") + 1200]
    code = re.sub(r"\{#.*?#\}", "", seg, flags=re.S)
    assert "record.first_exit" in code and "record.last_exit" in code, \
        "the total is rendered with no date range beside it"


# ── scored from the price the reader was told to use ───────────────────────

def test_entry_is_the_next_sessions_open_not_the_signal_close():
    """`ref` is the signal bar's CLOSE and anchors sl/tp — that is the rule's
    design. But the page says 進場＝下一交易日開盤, and R was measured from
    `ref` anyway.

    Measured over the nine settled rows: +9.67R scored against +9.20R actually
    enterable, so the record was optimistic by 0.052R per trade. All of it came
    from names that gapped up overnight — 6669 opened 2.33% above its close and
    its 1.667R was really 1.315R.
    """
    rec = {"code": "X", "date": "2026-08-14", "ref": 100.0, "sl": 90.0, "tp": 120.0}
    # next session opens 5% above the close, then runs to the target
    out = T.reconcile_setup(dict(rec), _bars([100.0, 105.0, 125.0],
                                             highs=[100.0, 106.0, 125.0],
                                             lows=[100.0, 104.0, 120.0]))
    assert out["entry"] == pytest.approx(105.0), "the entry was not captured"
    row = T.outcome_row(out)
    assert row["scored_from"] == "open"
    # from 105 with the stop at 90: risk 15, reward 15 -> 1.0R, not (120-100)/10 = 2.0R
    assert row["r"] == pytest.approx(1.0, abs=0.01), \
        f"scored {row['r']} — still measuring from the signal close"


def test_a_gap_through_the_stop_is_worse_than_minus_one_r():
    """A name that opens below its stop lost more than one risk unit. Recording
    a flat -1.0R understates exactly the trades that hurt most."""
    rec = {"code": "X", "date": "2026-08-14", "ref": 100.0, "sl": 90.0, "tp": 120.0}
    out = T.reconcile_setup(dict(rec), _bars([100.0, 80.0, 82.0],
                                             lows=[100.0, 79.0, 81.0]))
    assert out["hit"]["kind"] == "sl"
    assert out["hit"].get("gap_through"), "the gap was not flagged"
    assert out["hit"]["price"] == pytest.approx(80.0), "scored at the stop, not the open"


def test_an_old_row_without_an_entry_falls_back_and_says_so():
    """Never invent an entry. A row with none is scored from ref and labelled."""
    row = T.outcome_row({"code": "X", "date": "2026-08-14", "ref": 100.0,
                         "sl": 90.0, "tp": 120.0,
                         "hit": {"kind": "tp", "date": "2026-08-20", "price": 120.0}})
    assert row["scored_from"] == "close"
    assert row["r"] == pytest.approx(2.0, abs=0.01)


def test_the_shipped_ledger_is_all_scored_the_same_way():
    """Two scoring definitions in one ledger makes the total meaningless."""
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "tw_outcomes.json")
    if not os.path.exists(path):
        pytest.skip("no ledger")
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    kinds = {r.get("scored_from") for r in rows if r.get("r") is not None}
    assert len(kinds) <= 1, f"the ledger mixes scoring bases: {kinds}"


# ── the cliff records instead of vanishing ─────────────────────────────────

def test_a_setup_at_the_age_cliff_is_recorded_not_dropped():
    """The `continue` ran before the reconcile AND before _append_outcome, so a
    setup that reached MAX_HOLD*2 without a hit vanished — no ledger row, no
    trace. The reachable path is a symbol whose fetch keeps failing.

    This module's own comment says the track record must never be prunable, and
    a silent drop is the purest form of pruning: it removes exactly the trades
    that went wrong enough to stop resolving.
    """
    import inspect
    src = inspect.getsource(T.daily_scan) if hasattr(T, "daily_scan") else ""
    if not src:
        for name in dir(T):
            fn = getattr(T, name)
            if callable(fn) and "MAX_HOLD * 2" in (inspect.getsource(fn)
                                                   if hasattr(fn, "__code__") else ""):
                src = inspect.getsource(fn)
                break
    assert "MAX_HOLD * 2" in src, "the cliff moved — find it and re-pin this"
    cliff = src.index("MAX_HOLD * 2")
    tail = src[cliff:cliff + 1400]
    assert "_append_outcome" in tail, \
        "the age cliff still drops a setup without writing a ledger row"
    assert "unresolved" in tail, \
        "the dropped row is not marked as unresolved"


def test_unresolved_is_counted_but_never_scored():
    """"we lost track of it" is not an outcome. Folding it into timeouts would
    claim the clock ran out when what ran out was the data."""
    st = T.record_stats([
        {"kind": "tp", "r": 1.6, "date": "2026-08-01", "exit_date": "2026-08-10"},
        {"kind": "unresolved", "r": None, "date": "2026-05-01",
         "exit_date": "2026-09-06"},
    ])
    assert st["total"] == 2 and st["unresolved"] == 1
    assert st["scored"] == 1, "an unresolved row was scored"
    assert st["timeouts"] == 0, "unresolved was folded into timeouts"
    assert st["avg_r"] == pytest.approx(1.6), "the average was diluted by an unscored row"


# ── the record must be measured the way the backtest beside it is ──────────

def test_the_record_is_net_of_costs():
    """The record block sits DIRECTLY under a backtest headed "5 年真實回測，
    扣掉台股手續費與證交稅". The record was gross, so the two numbers a reader
    compares side by side were measured differently — and the record was the
    flattering one.

    Measured on the nine settled rows: +9.20R gross, +8.66R net, so 0.060R per
    trade. Small here only because TW stops are wide (5.9% to 17.3%); on a
    tight stop the same 0.585% is a much bigger slice of R.
    """
    rows = [{"kind": "tp", "r": 2.0, "entry": 100.0, "sl": 90.0,
             "date": "2026-08-01", "exit_date": "2026-08-10"}]
    st = T.record_stats(rows)
    # The stop is 10% of price, so 0.585% of price is 0.0585R. The stats
    # ROUND their aggregates to 2dp, so the exact value is asserted on
    # cost_r_of() and the aggregate only has to be consistent with it.
    assert T.cost_r_of(rows[0]) == pytest.approx(0.0585, abs=1e-6)
    assert st["gross_r"] == pytest.approx(2.0)
    assert st["cost_r"] > 0, "no cost was charged at all"
    assert st["total_r"] == pytest.approx(st["gross_r"] - st["cost_r"], abs=0.01)
    assert st["avg_r"] < st["avg_gross_r"]


def test_a_tight_stop_pays_more_of_its_own_R():
    """R is (entry - stop), so a fixed percentage cost is a bigger fraction of
    R on a tight stop. Charging a flat R everywhere would understate exactly
    the trades where cost matters most."""
    wide = T.cost_r_of({"entry": 100.0, "sl": 80.0})     # 20% stop
    tight = T.cost_r_of({"entry": 100.0, "sl": 97.0})    # 3% stop
    assert tight > wide * 5, f"tight {tight:.3f} vs wide {wide:.3f}"


def test_the_cost_rate_is_the_one_the_page_quotes():
    """Three places state this number — the page, the digest and the ledger.
    They read one source so they cannot drift."""
    import inspect
    assert "NULL_STUDY" in inspect.getsource(T.cost_r_of)
    assert T.cost_r_of({"entry": 100.0, "sl": 90.0}) == pytest.approx(
        T.NULL_STUDY["cost_pct"] / 10.0, abs=1e-6)


def test_an_unmeasurable_stop_costs_nothing_rather_than_a_guess():
    """No entry or an inverted stop means the cost is unknown. Inventing one
    would be a fabricated reading in the other direction."""
    for bad in ({}, {"entry": None, "sl": 90.0}, {"entry": 100.0, "sl": None},
                {"entry": 90.0, "sl": 100.0}, {"entry": 0.0, "sl": 0.0}):
        assert T.cost_r_of(bad) == 0.0


def test_the_cost_is_derived_at_read_time_not_frozen_into_rows():
    """Every row already carries the entry and the stop, so old rows are costed
    correctly without rewriting the ledger, and a rate change re-costs the
    whole history rather than only what came after it."""
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "tw_outcomes.json")
    if not os.path.exists(path):
        pytest.skip("no ledger")
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    assert not any("net_r" in r for r in rows), \
        "a net figure was frozen into the rows; a rate change would then " \
        "leave the history costed at the old rate"
    st = T.record_stats(rows)
    assert st["cost_r"] > 0, "the shipped ledger is not being costed at all"


def test_the_page_says_the_record_is_net():
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "templates", "tw.html"), encoding="utf-8") as f:
        tpl = f.read()
    seg = tpl[tpl.index('class="rtitle"'):]
    seg = seg[:seg.index("{% endif %}", seg.index("avg_r"))]
    code = re.sub(r"\{#.*?#\}", "", seg, flags=re.S)
    assert "record.gross_r" in code and "record.cost_r" in code, \
        "the page shows a net total with no sign that a cost was taken"
    assert "已扣" in code, "the average is not labelled as net"
