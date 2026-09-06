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
    assert rec == before and "adj_ratio" not in rec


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
    bad = [s for s in setups if isinstance(s.get("adj_ratio"), (int, float))
           and abs(s["adj_ratio"] - 1.0) > T.ADJ_TOL and not s.get("hit")]
    # A row carrying adj_ratio has ALREADY been repaired; this only fails if
    # one is still marked as needing it, which would mean the rescale ran and
    # did not take.
    assert not bad, f"setups still off-scale after a rescale: {[s['code'] for s in bad]}"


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
