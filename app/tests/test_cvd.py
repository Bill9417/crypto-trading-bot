"""CVD: the aggressor side when it is known, and never two measurements spliced.

The failure this file mostly exists to prevent is not a wrong number — it is a
series that changes DEFINITION halfway along with nothing marking the join.
Real delta (taker-buy volume) and the close-position estimate are different
measurements: on a doji the estimate is ~0 by construction while real delta can
be large either way. Glue them together and any level read across the join is
meaningless, while the line still looks perfectly smooth.

Parity with pine/indicators/CVD_Divergence_PRO.pine is asserted against the
.pine FILE, because this repo has twice shipped a Python mirror that drifted
from the chart it claimed to reproduce.
"""
import inspect
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cvd as C  # noqa: E402

PINE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "pine", "indicators", "CVD_Divergence_PRO.pine")


def _pine():
    with open(PINE, encoding="utf-8") as f:
        return f.read()


# ── the aggressor side is used whenever it is known ─────────────────────────

def _bar(o, h, lo, c, v, taker=None):
    row = [0, o, h, lo, c, v, 0, 0, 0]
    if taker is not None:
        row.append(taker)
    return row


def test_real_delta_is_buy_minus_sell_not_an_inference():
    """75 of 100 lifted the offer -> +50, whatever the bar looked like."""
    assert C.bar_delta(_bar(1, 2, 0, 1, 100, taker=75)) == pytest.approx(50.0)
    assert C.bar_delta(_bar(1, 2, 0, 1, 100, taker=25)) == pytest.approx(-50.0)
    assert C.bar_delta(_bar(1, 2, 0, 1, 100, taker=50)) == pytest.approx(0.0)


def test_a_doji_is_where_the_two_methods_disagree_most():
    """The estimate CANNOT see this and that is the whole argument for real
    delta: same bar, one says flat, the other says heavily bought."""
    doji_real = _bar(1.0, 1.2, 0.8, 1.0, 100, taker=90)      # +80
    doji_est = _bar(1.0, 1.2, 0.8, 1.0, 100)                 # ~0
    assert C.bar_delta(doji_real) == pytest.approx(80.0)
    assert abs(C.bar_delta(doji_est)) < 1e-9


def test_the_estimate_matches_the_formula_the_pine_draws():
    """volume × (2·(c−l)/(h−l) − 1), the old strategy4.cvd_series()."""
    b = _bar(1.0, 4.0, 0.0, 3.0, 100)
    assert C.bar_delta(b) == pytest.approx(100 * (2 * (3.0 - 0.0) / 4.0 - 1))


def test_a_bar_with_no_range_and_no_taker_field_is_zero_not_a_crash():
    assert C.bar_delta(_bar(1, 1, 1, 1, 100)) == 0.0


def test_zero_volume_carries_no_flow():
    assert C.bar_delta(_bar(1, 2, 0, 1, 0, taker=0)) == 0.0


# ── never splice two measurements ───────────────────────────────────────────

def test_one_missing_taker_field_downgrades_the_WHOLE_series():
    """All-or-nothing. A series real for the recent half and estimated for the
    older half is two measurements glued together, and the join is invisible."""
    bars = [_bar(1, 2, 0, 1, 100, taker=75)] * 3 + [_bar(1, 2, 0, 1, 100)] * 2
    _, src = C.series(bars)
    assert src == C.ESTIMATE, "a partly-real series was reported as real"


def test_a_downgraded_series_uses_the_estimate_for_every_bar(): 
    """Not just reported as estimate — actually computed that way throughout,
    or the label lies about the numbers underneath it."""
    bars = [_bar(1, 2, 0, 2, 100, taker=75)] * 3 + [_bar(1, 2, 0, 2, 100)] * 2
    vals, src = C.series(bars)
    assert src == C.ESTIMATE
    # close at the high -> +volume on every bar under the estimate
    assert vals[-1] == pytest.approx(500.0)


def test_an_impossible_taker_value_is_not_trusted():
    """buy > volume is a broken feed, not a huge buy."""
    bars = [_bar(1, 2, 0, 1, 100, taker=500)] * 3
    _, src = C.series(bars)
    assert src == C.ESTIMATE


def test_the_source_travels_with_the_numbers():
    """A caller must not have to guess which measurement it is holding."""
    vals, src = C.series([_bar(1, 2, 0, 1, 100, taker=75)] * 3)
    assert src in (C.REAL, C.ESTIMATE) and len(vals) == 3
    assert C.reading([_bar(1, 2, 0, 1, 100, taker=75)] * 300)["source"] == C.REAL


# ── detrending, because a running sum diverges with itself ──────────────────

def test_detrending_removes_the_drift_that_manufactures_divergences():
    """A steadily-rising CVD prints a higher low at every pivot for free. The
    raw sum climbs without bound; the detrended series must not."""
    bars = [_bar(1, 2, 0, 2, 100)] * 600          # every bar maximally bought
    raw, _ = C.series(bars)
    det = C.detrended(raw, 200)

    # The raw sum climbs without bound, so each pivot low sits above the last
    # one for free — a "higher low" that is arithmetic, not flow.
    assert raw[-1] > raw[-100] > raw[-200], "the raw sum should drift"

    # An EMA detrend of a linear ramp settles to a CONSTANT lag, not to zero.
    # Converged is the property that matters: once it stops growing, a higher
    # low has to be earned. Asserting det[-1] is small would be asserting the
    # wrong thing — the first version of this test did, and failed the code
    # for behaving correctly.
    late_growth = abs(det[-1] - det[-100])
    raw_growth = abs(raw[-1] - raw[-100])
    assert late_growth < raw_growth / 100, (
        f"the detrended series is still climbing ({late_growth:.1f} over 100 "
        f"bars vs {raw_growth:.1f} raw) — divergences are still free")


def test_a_short_history_reads_as_absent_not_as_flat():
    """0 means 'flow is exactly at its own baseline' — a real claim. Returning
    it for a series too short to have a baseline is the fabricated-zero shape
    this repo has shipped five times."""
    assert C.reading([_bar(1, 2, 0, 1, 100)] * 5) == {}
    assert C.reading([]) == {}
    assert C.reading(None) == {}


def test_a_flat_series_reports_no_percentile_rather_than_fifty():
    """With no range there is no position within it. 50 would be an answer."""
    r = C.reading([_bar(1, 1, 1, 1, 100)] * 300)
    assert r == {} or r["pctile"] is None


# ── parity with the chart ───────────────────────────────────────────────────

def test_the_detrend_length_matches_the_pine_default():
    m = re.search(r'detrendLen\s*=\s*input\.int\((\d+)', _pine())
    assert m, "the .pine no longer declares detrendLen — parity cannot be checked"
    assert int(m.group(1)) == C.DETREND_LEN, (
        f"chart detrends over {m.group(1)} bars, Python over {C.DETREND_LEN}")


def test_the_pine_states_the_source_and_refuses_to_splice():
    """The chart must carry the same all-or-nothing rule, or the two disagree
    about what the line even is."""
    p = _pine()
    assert "usingReal" in p and "haveReal" in p
    assert "blank" in p, "the .pine has no blank state when intrabar data ends"
    assert re.search(r"blank\s*=\s*useReal and not haveReal", p), \
        "the .pine falls back to the estimate instead of blanking"


def test_the_pine_measures_divergence_on_the_detrended_series():
    p = _pine()
    assert re.search(r"osc\s*=\s*cvd\s*-\s*cvdBase", p), \
        "the chart is measuring divergence on the raw cumulative sum"


def test_the_negative_measurement_is_stated_on_the_chart():
    """CVD as a directional gate measured -0.171R per trade here. A chart that
    draws the signal without that number invites it to be traded."""
    p = _pine()
    assert "-0.171R" in p or "−0.171R" in p, \
        "the .pine no longer states what CVD measured as a gate"


# ── on the page, CVD observes and does not vote ─────────────────────────────

def test_cvd_never_leans_on_the_coin_page():
    """The composite on /coin is a COUNT of factors leaning long or short, so
    any read other than neutral enrols CVD as a vote. It was tested as exactly
    that against the real trade book and measured -0.171R per trade, with the
    split confounded by meter score. It is shown because it is the only reading
    there that is not a function of close — and shown without a vote for the
    same reason."""
    import coin_analysis as CA

    for bars in ([_bar(1, 2, 0, 2, 100, taker=99)] * 400,      # relentless buying
                 [_bar(2, 2, 0, 0, 100, taker=1)] * 400,       # relentless selling
                 [_bar(1, 2, 0, 1, 100)] * 400,                # estimate path
                 [_bar(1, 2, 0, 1, 100)] * 5,                  # too short
                 []):
        r = CA.read_cvd(bars)
        assert r["read"] == CA.NEUTRAL, (
            f"CVD voted {r['read']!r} — it would join the long/short count")


def test_the_coin_page_states_what_cvd_measured():
    """A flow reading with no number beside it invites being traded."""
    import coin_analysis as CA

    r = CA.read_cvd([_bar(1, 2, 0, 2, 100, taker=90)] * 400)
    assert "-0.171R" in r["note"] or "−0.171R" in r["note"]


def test_the_coin_page_says_which_measurement_it_is_showing():
    import coin_analysis as CA

    real = CA.read_cvd([_bar(1, 2, 0, 2, 100, taker=90)] * 400)
    est = CA.read_cvd([_bar(1, 2, 0, 2, 100)] * 400)
    assert real["source"] == C.REAL and est["source"] == C.ESTIMATE
    assert "真實" in real["note"] and "估算" in est["note"], \
        "the page does not distinguish measured delta from an inference"


def test_cvd_costs_no_extra_request():
    """It reads the 15m series coin_analysis already fetches. A second fetch
    for a non-voting panel would be paying for nothing."""
    import inspect

    import coin_analysis as CA

    src = inspect.getsource(CA.analyse) + inspect.getsource(CA.read_cvd)
    assert "read_cvd(k15)" in inspect.getsource(CA) or "read_cvd(k15)" in src, \
        "CVD is not reading the already-fetched 15m series"
    assert "_get(" not in inspect.getsource(CA.read_cvd), \
        "read_cvd makes its own request"


# ── the combined pane: one rule, two sources ────────────────────────────────

COMBO = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "pine", "indicators",
    "RSI_CVD_Divergence_PRO.pine")


def _combo():
    with open(COMBO, encoding="utf-8") as f:
        return f.read()


def test_both_sources_run_the_same_divergence_function():
    """The reason to combine them at all. Two copies of the rule is how the
    two start disagreeing about what a divergence is — the drift this project
    has already been bitten by between a .pine and its Python mirror."""
    c = _combo()
    calls = re.findall(r"f_div\(", c)
    assert len(calls) == 3, (
        f"expected one definition and two call sites, found {len(calls)} "
        "occurrences of f_div(")
    assert "f_div(rsi," in c, "RSI does not go through the shared rule"
    assert "f_div(cvdOsc," in c, "CVD does not go through the shared rule"


def test_divergence_is_detected_on_the_raw_series_not_the_display_scale():
    """CVD is affine-mapped to 0-100 to share the pane. If the DETECTOR saw
    that instead, a rank-style transform would reorder two lows and a "higher
    low" would appear or vanish because of a display choice."""
    c = _combo()
    assert "f_div(cvdOsc," in c, "the detector reads the scaled series"
    assert re.search(r"cvdOsc\s*=\s*cvdRun\s*-\s*cvdBase", c), \
        "CVD divergence is not measured on the detrended series"
    # the scaled value must be built AFTER detection and used only for plotting
    assert c.index("f_div(cvdOsc,") < c.index("cvdPlot ="), \
        "the display scale is computed before detection — it may leak into it"


def test_the_intrabar_delta_matches_the_other_charts():
    """Same f_delta as Divergence_Radar_PRO.pine, or the two panes disagree
    about what a delta is while both calling it CVD."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    with open(os.path.join(root, "pine", "indicators",
                           "Divergence_Radar_PRO.pine"), encoding="utf-8") as f:
        ancestor = f.read()

    def body(src):
        m = re.search(r"f_delta\(\) =>\s*\n\s*(.+)", src)
        return m.group(1).strip() if m else None

    ref = body(ancestor)
    assert ref, "the ancestor no longer defines f_delta"
    for name, src in (("combined", _combo()), ("cvd", _pine())):
        assert body(src) == ref, \
            f"{name} computes delta differently from Divergence_Radar_PRO"


def test_the_chart_does_not_claim_bid_ask_data():
    """TradingView does not publish which side lifted. Signing an intrabar by
    its own close-vs-open is a finer-grained INFERENCE, and app/cvd.py — which
    reads Binance's taker-buy volume — is the one with real aggressor data.
    Claiming otherwise on the chart would overstate the better half."""
    for src in (_combo(), _pine()):
        assert "close-vs-open" in src, \
            "the chart does not say how its delta is actually classified"
        assert "taker-buy" in src, \
            "the chart does not say that the Python side is better measured"


def test_agreement_is_never_presented_as_edge():
    """Neither source has a demonstrated edge here, so two of them agreeing is
    two detectors agreeing — which this project's own watchlist note already
    says is not evidence."""
    c = _combo()
    assert "0.171" in c, "the overlap number behind the pairing is missing"
    assert re.search(r"NOT EDGE|not edge|不等於有優勢", c), \
        "the chart marks agreement without saying what it is not"
    assert "-0.171R" in c or "−0.171R" in c, \
        "the measured CVD gate result is not stated"


def test_agreement_is_the_same_pair_of_pivots():
    """Both sources are tested on the SAME price pivots, so ⭐ must mean both
    judged the same two swings. A bar window paired RSI's verdict on one swing
    with CVD's on another at any setting above the pivot lookback."""
    c = _combo()
    assert re.search(r"bothBull\s*=\s*rsiBull and cvdBull\s*$", c, re.M)
    assert re.search(r"bothBear\s*=\s*rsiBear and cvdBear\s*$", c, re.M)
    assert "conBars" not in c


def test_nothing_is_decided_on_the_forming_bar():
    """A pivot on the live bar can vanish on its next tick; both sides of
    f_div must wait for the close."""
    c = _combo()
    assert c.count("gate and barstate.isconfirmed") == 2
    assert re.search(r"squeezeStart\s*=\s*squeeze and not squeeze\[1\] and "
                     r"barstate\.isconfirmed", c)
    assert "alertcondition(squeezeStart," in c
    assert "alertcondition(squeeze," not in c, "squeeze alert repeats every bar"


def test_cvd_is_silent_until_the_detrend_has_warmed_up():
    """Mirrors the max(n // 4, 20) floor in cvd.reading(): before it, the
    'detrended' series is still mostly the raw drifting sum."""
    c = _combo()
    assert "math.max(math.floor(detrendLen / 4), 20)" in c
    assert "f_div(cvdOsc, cvdLive," in c
    assert "showCvd and cvdLive" in c
    src = inspect.getsource(C.reading)
    assert "max(n // 4, 20)" in src, "cvd.py's warm-up floor moved; re-mirror it"


def test_intrabar_timeframe_never_exceeds_the_chart():
    """security_lower_tf errors on a timeframe above the chart's, and a fixed
    1m under a daily chart runs out of intrabar history almost at once."""
    c = _combo()
    assert 'ltf == "" ? "1"' not in c, "Auto is hardcoded to 1m again"
    assert "timeframe.in_seconds(ltfMode) > tfSec ? timeframe.period" in c
