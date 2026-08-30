"""The S8 lab's conclusion rests on the null, so the null gets pinned.

The headline finding — that the notebook's KD/RSI/MACD rules LOSE to doing
nothing on US equities — is only worth anything if `baseline()` really does
disable every gate. If one gate leaked through, the "null" would be a strategy
and the comparison would be meaningless in a way no output would reveal: it
would still print a plausible number.

The indicators are pinned too. A KD that disagrees with the chart the notebook
was written against is a different rule, and this repo has twice shipped an
indicator that had drifted from the source it was mirroring
([[pine-python-mirror-drift]]).
"""
import numpy as np
import pytest

s8 = pytest.importorskip("labs.s8_lab")


def _series(closes, highs=None, lows=None, vols=None):
    c = np.array(closes, dtype=float)
    return {
        "c": c,
        "h": np.array(highs if highs is not None else closes, dtype=float),
        "l": np.array(lows if lows is not None else closes, dtype=float),
        "v": np.array(vols if vols is not None else [1.0] * len(c), dtype=float),
        "ts": np.arange(len(c), dtype=float) * 86400000,
    }


# ── the null ────────────────────────────────────────────────────────────────
def test_the_null_really_has_no_gates():
    """Every gate off. If one leaks the whole comparison is void."""
    d = _series(list(np.linspace(100, 200, 400)))
    d = s8.prep({"X": d}, s8.DEFAULT)["X"]
    flat = {**s8.DEFAULT, "use_rsi": False, "use_macd": False,
            "use_kd": False, "use_trend": False, "use_flow": False}
    mask = s8.entries(d, flat)
    assert mask[250:].all(), "the null must accept every bar past warm-up"
    assert not mask[:250].any(), "warm-up must still be excluded"


def test_each_gate_actually_removes_bars():
    """A gate wired to a field that is always true is indistinguishable from a
    gate that works, and prints the same number."""
    rng = np.random.default_rng(7)
    c = 100 * np.cumprod(1 + rng.normal(0, 0.02, 600))
    d = s8.prep({"X": _series(c, c * 1.01, c * 0.99)}, s8.DEFAULT)["X"]
    flat = {**s8.DEFAULT, "use_rsi": False, "use_macd": False,
            "use_kd": False, "use_trend": False, "use_flow": False}
    n_all = s8.entries(d, flat).sum()
    for gate in ("use_rsi", "use_macd", "use_kd", "use_trend", "use_flow"):
        n = s8.entries(d, {**flat, gate: True}).sum()
        assert n < n_all, f"{gate} removed nothing"


# ── 鈍化 ────────────────────────────────────────────────────────────────────
def test_sustained_needs_consecutive_bars_not_just_any():
    """鈍化 is a RUN past the threshold. One bar poking over 80 is not 高檔
    鈍化, and counting it as one is the whole difference between the
    notebook's rule and 'KD is high today'."""
    arr = np.array([90, 50, 90, 90, 90, 50], dtype=float)
    out = s8.sustained(arr, 80, 3, True)
    assert list(out) == [False, False, False, False, True, False]


def test_sustained_low_side():
    arr = np.array([10, 10, 10, 50], dtype=float)
    assert list(s8.sustained(arr, 20, 3, False)) == [False, False, True, False]


def test_sustained_never_reads_before_the_start():
    arr = np.array([90, 90], dtype=float)
    assert not s8.sustained(arr, 80, 3, True).any()


# ── indicators ──────────────────────────────────────────────────────────────
def test_kd_is_bounded_and_tracks_position_in_range():
    c = np.array([10.0] * 5 + [20.0] * 15)
    k, dd = s8.kd(c + 0.0, c - 1, c, 9, 3, 3)
    assert (k >= -1e-9).all() and (k <= 100 + 1e-9).all()
    assert k[-1] > 60, "closing at the top of the range must read high"
    assert len(dd) == len(k)


def test_kd_survives_a_flat_range():
    """A dead-flat window is a zero divisor; a NaN here silently drops every
    signal on that symbol rather than raising."""
    c = np.full(30, 50.0)
    k, _d = s8.kd(c, c, c, 9, 3, 3)
    assert np.isfinite(k).all()


def test_chaikin_signs_follow_where_the_close_lands():
    n = 40
    h = np.full(n, 110.0); lo = np.full(n, 90.0); v = np.full(n, 1000.0)
    assert s8.chaikin(h, lo, np.full(n, 109.0), v, 21)[-1] > 0.8   # closes high
    assert s8.chaikin(h, lo, np.full(n, 91.0), v, 21)[-1] < -0.8   # closes low
    assert abs(s8.chaikin(h, lo, np.full(n, 100.0), v, 21)[-1]) < 0.05  # doji


def test_macd_hist_is_the_line_minus_its_signal():
    c = np.linspace(100, 140, 120)
    line = s8.ema(c, 12) - s8.ema(c, 26)
    assert np.allclose(s8.macd_hist(c), line - s8.ema(line, 9))


def test_rsi_pins_at_the_extremes():
    assert s8.rsi(np.linspace(100, 200, 60), 14)[-1] > 95
    assert s8.rsi(np.linspace(200, 100, 60), 14)[-1] < 5


# ── statistics ──────────────────────────────────────────────────────────────
def test_the_bootstrap_clusters_by_day():
    """Thirty names firing on ONE bad afternoon is one observation, not thirty.
    Counting them separately reports an interval several times too tight and
    turns a coin flip into a finding."""
    one_day = [(1, 5.0)] * 30 + [(2, -5.0)] * 30
    _m, lo, hi = s8.day_boot(one_day, iters=400)
    assert hi - lo > 4.0, "two days of data cannot yield a tight interval"

    many = [(d, 5.0 if d % 2 else -5.0) for d in range(600)]
    _m2, lo2, hi2 = s8.day_boot(many, iters=400)
    assert hi2 - lo2 < hi - lo, "more distinct days must tighten the interval"


def test_walk_forward_splits_by_time_not_at_random():
    """A random split leaks tomorrow into the training set through the same
    market day — the failure that made S1 look profitable in-sample."""
    pairs = [(d, float(d)) for d in range(100)]
    folds = s8.split_time(pairs, folds=4)
    assert len(folds) == 4
    assert max(d for d, _ in folds[0]) < min(d for d, _ in folds[1])
    assert max(d for d, _ in folds[2]) < min(d for d, _ in folds[3])


def test_entry_fills_on_the_next_close_never_the_signal_bar():
    """Filling on the bar that produced the signal is lookahead, and it is
    worth about half of everything this repo has ever measured wrong."""
    c = np.array([100.0] * 300 + [110.0, 121.0, 133.0])
    d = s8.prep({"X": _series(c, c * 1.001, c * 0.999)}, s8.DEFAULT)["X"]
    flat = {**s8.DEFAULT, "use_rsi": False, "use_macd": False, "use_kd": False,
            "use_trend": False, "use_flow": False, "cooldown": 1,
            "max_hold": 1, "shrink_bars": 99}
    rows = s8.run({"X": d}, flat, cost=0.0)
    assert rows, "the harness produced no trades at all"
    # entry at c[i+1], exit at c[i+2]: the 110→121 pair is +10%, never +21%
    assert any(abs(r - 10.0) < 0.001 for _day, r in rows)
    assert not any(r > 20.0 for _day, r in rows)
