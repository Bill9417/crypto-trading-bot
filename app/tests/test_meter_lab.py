"""labs/meter_lab.py must compute the SAME meter strategy2_meter.py serves.

The lab exists to re-weight the confidence score from data. If its factors
disagree with the live ones by even one bar, the weights it recommends belong
to a different indicator — and this repo has shipped that exact drift twice,
in strategy2_meter's own weights and in zones.py.

compute_meter() is called on a rolling window ending at each bar, which is
precisely what the live scanner does; the lab computes the whole series at
once. Same inputs, same answers, or the lab is not measuring S2.
"""
import numpy as np
import pytest

import strategy2_meter as M

lab = pytest.importorskip("labs.meter_lab")

FACTORS = ("ema_stack", "price_ema200", "smc", "vegas", "tunnel", "volume",
           "trendline")


def _series(n=900, seed=11):
    """A random walk long enough for the outer tunnel (676) plus room."""
    rng = np.random.default_rng(seed)
    c = 100 * np.cumprod(1 + rng.normal(0.0002, 0.01, n))
    h = c * (1 + abs(rng.normal(0, 0.004, n)))
    lo = c * (1 - abs(rng.normal(0, 0.004, n)))
    o = np.concatenate([[c[0]], c[:-1]])
    v = rng.lognormal(10, 0.6, n)
    return o, h, lo, c, v


def _ohlcv(o, h, lo, c, v, upto):
    return [[i * 900000, o[i], h[i], lo[i], c[i], v[i]] for i in range(upto + 1)]


@pytest.mark.parametrize("seed", [11, 29])
def test_every_factor_matches_the_live_meter(seed):
    o, h, lo, c, v = _series(seed=seed)
    states, speaks = lab.factors(o, h, lo, c, v)
    checked = 0
    # sample bars across the tail — compute_meter is O(n) per call
    for i in range(750, len(c), 25):
        live = M.compute_meter(_ohlcv(o, h, lo, c, v, i))
        by = {f["key"]: f for f in live["factors"]}
        for k in FACTORS:
            assert bool(speaks[k][i]) == (not by[k]["abstain"]), \
                f"seed {seed} bar {i}: {k} abstain differs"
            if speaks[k][i]:
                assert int(states[k][i]) == by[k]["state"], \
                    f"seed {seed} bar {i}: {k} state differs"
        checked += 1
    assert checked >= 5


@pytest.mark.parametrize("seed", [11, 29])
def test_the_score_matches_the_live_meter(seed):
    o, h, lo, c, v = _series(seed=seed)
    states, speaks = lab.factors(o, h, lo, c, v)
    mine = lab.score_series(states, speaks)
    for i in range(750, len(c), 25):
        live = M.compute_meter(_ohlcv(o, h, lo, c, v, i))
        assert abs(mine[i] - live["score"]) <= 1, \
            f"seed {seed} bar {i}: lab {mine[i]} vs live {live['score']}"


def test_a_test_where_nothing_votes_would_prove_nothing():
    """A random walk on which every factor abstained would pass the parity
    tests above while checking nothing."""
    o, h, lo, c, v = _series()
    states, speaks = lab.factors(o, h, lo, c, v)
    tail = slice(750, None)
    for k in ("ema_stack", "price_ema200", "smc", "vegas", "tunnel", "volume"):
        assert speaks[k][tail].any(), f"{k} never speaks"
        assert (states[k][tail] != 0).any(), f"{k} never takes a side"


def test_trendline_always_abstains():
    """Its weight must leave the denominator, or the score can never reach
    0 or 100 — the bug strategy2_meter fixed in 2026-07."""
    o, h, lo, c, v = _series()
    _states, speaks = lab.factors(o, h, lo, c, v)
    assert not speaks["trendline"].any()


def test_smc_pivots_are_confirmed_not_peeked():
    """A pivot at i-size is confirmed AT i. If the lab used the pivot before
    its confirming bar it would be reading the future, and every measurement
    built on it would be worthless."""
    o, h, lo, c, v = _series(n=600, seed=5)
    full = lab.smc_trend_series(h, lo)
    for cut in (300, 420, 555):
        part = lab.smc_trend_series(h[:cut], lo[:cut])
        assert list(part) == list(full[:cut]), \
            f"SMC at bar {cut-1} changed once later bars were added"
