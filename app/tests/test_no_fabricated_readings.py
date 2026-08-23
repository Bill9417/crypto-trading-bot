"""🚫 A missing reading must never be written as a neutral default.

This repo has shipped that mistake at least seven times: vol_mult 0.0,
segment "ceiling" for an unmeasured overhead, cost_r 0.0 below its floor,
change_pct float(x or 0), blue_sky False hardcoded for 199 live trades,
avg_rsi 0.0 for an empty scan, and a mover with no 1h reading filed as LONG.

The shape is always the same and always invisible: `0` and `False` are valid
readings, so the fabricated one is indistinguishable from a measured one — and
it is usually the STRONGEST possible reading. An RSI of 0 is maximally
oversold. "Open interest did not move" on a row that exists because open
interest moved. "Not a premium signal" for one nobody graded.

These tests pin the specific sites. The general lesson does not fit in an
assertion; the sites do.
"""
import os
import re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _src(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


def test_an_empty_scan_reports_no_rsi_rather_than_zero():
    """0 is the most oversold reading that exists. Printing it when the scan
    came back empty puts the strongest bearish number on the dashboard at
    exactly the moment there is no information at all."""
    src = _src("app.py")
    assert "if rsi_values else None" in src
    assert "if rsi_values else 0" not in src
    assert 'sig.get("avg_rsi", 0)' not in src, "the API re-defaults it"


def test_the_dashboard_prints_a_dash_for_an_absent_rsi():
    html = _src("templates/index.html")
    assert "a.avg_rsi==null ? '—' : a.avg_rsi" in html
    assert "(a.avg_rsi || 0)" not in html, "0 would render as a reading"


def test_a_mover_with_no_reading_gets_no_direction():
    """`(m.get("chg_1h") or 0) >= 0` made a missing 1h change into LONG. Not a
    cosmetic default — it hands the row a direction nobody measured, on the
    one field that decides which way to trade."""
    src = _src("top_picks.py")
    assert '(m.get("chg_1h") or 0) >= 0' not in src
    assert 'if not isinstance(chg, (int, float)):' in src
    assert "continue" in src[src.index("chg, vm = m.get"):src.index("chg, vm = m.get") + 400]


def test_an_unmeasured_reading_is_dropped_from_the_reason_not_printed_as_zero():
    """"持倉 +0.0%" — open interest did not move — on a row whose entire
    reason for existing is that it moved abnormally."""
    for mod in ("top_picks.py", "daily_watch.py"):
        src = _src(mod)
        assert "'oi_pct', 0" not in src and '"oi_pct", 0' not in src, mod
        assert "isinstance(oi, (int, float))" in src, mod
    tp = _src("top_picks.py")
    assert "'vol_mult', 0" not in tp and '"vol_mult", 0' not in tp


def test_an_ungraded_signal_is_not_recorded_as_not_premium():
    """bool(None) is False, and those rows then land in the plain half of the
    very premium-vs-rest comparison the field exists to enable."""
    src = _src("signal_outcomes.py")
    assert 'bool(sig.get("premium"))' not in src
    assert 'None if sig.get("premium") is None' in src


def test_the_three_state_readings_stayed_three_state():
    """blue_sky, segment and tunnel each carry "not measured" as a distinct
    value. Collapsing any of them to a boolean is what put 199 live trades in
    a bucket nobody had measured them into."""
    import trade_log as L
    import zones

    assert 'None if sig.get("blue_sky") is None' in _src("flip_outcomes.py")
    assert '"blue_sky": None, "room_pct": None' in _src("zones.py")
    assert L.overhead({"blue_sky": None}) == "unmeasured"
    assert zones.tunnel_side([[0, 1, 1, 1, 1, 1]] * 10) is None


def test_the_regression_scan_finds_a_reintroduced_default():
    """Guards the guards: if the patterns above stopped matching anything, the
    whole file would pass against a file full of them."""
    fake = "why = f\"持倉 {r.get('oi_pct', 0):+.1f}%\""
    assert re.search(r"\.get\(\s*['\"]oi_pct['\"]\s*,\s*0", fake), \
        "the pattern these tests rely on no longer matches the bug"
