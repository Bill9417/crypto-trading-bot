"""S8 must be the rule the lab measured — checked, not assumed.

labs/s8_lab.py computes the indicators in numpy over whole arrays;
strategy8.py computes them in plain Python on the last bar, because the live
sweep has no numpy in its path. Two implementations of one rule is exactly the
setup that has drifted twice in this repo — strategy2_meter's weights, then
zones.py "read off a picture" ([[pine-python-mirror-drift]]).

So these compare the two on random walks, bar for bar. A rule that is measured
in one form and traded in another is not the rule that was measured.
"""
import numpy as np
import pytest

import strategy8 as S8

lab = pytest.importorskip("labs.s8_lab")

TOL = 1e-9


def _walk(n=420, seed=3):
    rng = np.random.default_rng(seed)
    c = 100 * np.cumprod(1 + rng.normal(0.0004, 0.02, n))
    h = c * (1 + abs(rng.normal(0, 0.006, n)))
    lo = c * (1 - abs(rng.normal(0, 0.006, n)))
    return h, lo, c


def _bars(h, lo, c):
    return [[i * 86400000, c[i], h[i], lo[i], c[i], 1000.0]
            for i in range(len(c))]


# ── indicator parity ────────────────────────────────────────────────────────
def test_rsi_matches_the_lab():
    _h, _l, c = _walk()
    assert abs(S8.rsi_series(list(c))[-1] - lab.rsi(c, S8.RSI_LEN)[-1]) < TOL


def test_macd_histogram_matches_the_lab():
    _h, _l, c = _walk()
    assert abs(S8.macd_hist_series(list(c))[-1] - lab.macd_hist(c)[-1]) < TOL


def test_kd_matches_the_lab():
    h, lo, c = _walk()
    mine = S8.kd_series(list(h), list(lo), list(c))
    theirs, _d = lab.kd(h, lo, c, S8.KD_LEN, S8.KD_SMOOTH, S8.KD_SMOOTH)
    assert abs(mine[-1] - theirs[-1]) < TOL
    for i in (50, 120, 300, -1):        # not just the last bar
        assert abs(mine[i] - theirs[i]) < TOL


def test_dull_matches_the_labs_sustained():
    h, lo, c = _walk(seed=11)
    k = np.array(S8.kd_series(list(h), list(lo), list(c)))
    for high in (True, False):
        thresh = S8.DULL_HIGH if high else S8.DULL_LOW
        theirs = lab.sustained(k, thresh, S8.DULL_BARS, high)
        for i in range(250, len(k)):
            assert S8.dull(list(k[:i + 1]), high=high) == bool(theirs[i]), i


# ── the rule ────────────────────────────────────────────────────────────────
def test_signal_agrees_with_the_labs_entry_mask():
    """The whole point. Same bars in, same verdict out."""
    h, lo, c = _walk(seed=5, n=520)
    d = lab.prep({"X": {"c": c, "h": h, "l": lo, "v": np.ones(len(c)),
                        "ts": np.arange(len(c)) * 86400000.0}}, lab.DEFAULT)["X"]
    mask = lab.entries(d, {**lab.DEFAULT, "use_flow": False})
    bars = _bars(h, lo, c)
    checked = 0
    for i in range(300, len(c)):
        mine = bool(S8.signal(bars[:i + 1]))
        assert mine == bool(mask[i]), f"bar {i}: mine={mine} lab={mask[i]}"
        checked += 1
    assert checked > 150
    assert mask[300:].any(), "a test where nothing ever fires proves nothing"


def test_signal_refuses_a_short_history():
    assert S8.signal([]) == {}
    assert S8.signal([[0, 1, 1, 1, 1, 1]] * (S8.MIN_BARS - 1)) == {}


def test_no_signal_below_the_200_day():
    """順勢 only. A downtrend must never produce a long, whatever the
    oscillators say."""
    n = S8.MIN_BARS + 40
    c = list(np.linspace(300, 100, n))
    bars = [[i * 86400000, c[i], c[i] * 1.01, c[i] * 0.99, c[i], 1.0]
            for i in range(n)]
    assert S8.signal(bars) == {}


# ── exits ───────────────────────────────────────────────────────────────────
def test_high_dull_overrides_the_momentum_exit():
    """高檔鈍化不急賣 is checked FIRST. Reversing the order sells on exactly
    the bars the notebook is about."""
    c = ([100.0] * 30 + [100 + i * 5 for i in range(1, 26)]
         + [220.0, 219.0, 218.0, 217.0])
    n = len(c)
    bars = [[i * 86400000, c[i], max(c[:i + 1]), min(c[:i + 1]), c[i], 1.0]
            for i in range(n)]
    k = S8.kd_series([b[2] for b in bars], [b[3] for b in bars],
                     [b[4] for b in bars])
    assert S8.dull(k, high=True), "fixture must actually be in 高檔鈍化"
    assert S8.should_exit(bars, held_days=3) == ""


def test_shrinking_histogram_exits():
    n = 80
    c = [100 + i * 3 for i in range(40)] + [220 - i * 6 for i in range(n - 40)]
    bars = [[i * 86400000, c[i], c[i] * 1.001, c[i] * 0.999, c[i], 1.0]
            for i in range(n)]
    assert S8.should_exit(bars, held_days=3) != ""


def test_the_hold_cap_always_wins():
    bars = [[i * 86400000, 100, 101, 99, 100, 1.0] for i in range(300)]
    assert S8.should_exit(bars, held_days=S8.MAX_HOLD_DAYS) != ""


def test_dull_needs_a_run_not_one_bar():
    assert not S8.dull([90.0, 50.0, 90.0], high=True)
    assert S8.dull([90.0, 90.0, 90.0], high=True)
    assert not S8.dull([90.0, 90.0], high=True)     # shorter than DULL_BARS


# ── the paper-only guarantee ────────────────────────────────────────────────
def test_s8_can_never_reach_an_executor():
    """S8's sweep was derived from S7's, whose last act is
    strategy7_exec.consider(). Carried over verbatim — and it WAS, until this
    test's subject was written — S8's signals would have opened S7's positions
    on a real Bybit account.

    A paper strategy must not be one edited line away from live. So: no module
    named strategy8_exec exists, and nothing in S8's own files calls any
    executor's consider().
    """
    import os
    import re
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    assert not os.path.exists(os.path.join(here, "strategy8_exec.py")), \
        "S8 is paper-only; an executor module must not exist"
    for mod in ("strategy8.py", "strategy8_scan.py", "strategy8_outcomes.py"):
        src = open(os.path.join(here, mod), encoding="utf-8").read()
        code = "\n".join(ln for ln in src.split("\n")
                         if not ln.lstrip().startswith("#"))
        code = re.sub(r'""".*?"""', "", code, flags=re.S)
        assert ".consider(" not in code, f"{mod} calls an executor"
        assert not re.search(r"strategy[0-9]_exec\.(?!client)", code), \
            f"{mod} touches an executor beyond fetching a read-only client"


def test_the_book_carries_its_own_backtest_verdict():
    """The page must not be able to show this record without showing that the
    rule measured negative."""
    import strategy8_outcomes as S8O
    m = S8O.web_view().get("measured") or {}
    assert "NEGATIVE" in m.get("verdict", "")
    assert m.get("us_edge_vs_null", 0) < 0
    assert m.get("lab") == "labs/s8_lab.py"


def test_book_keys_are_unique_per_strategy():
    """S7's key_of said 's6|' — a copy-paste. The shared settler skips rows
    whose key belongs to a live executor, so two books minting the same key for
    one ticker on one bar makes a book skip a row it owns."""
    import strategy5_outcomes as S5O
    import strategy6_outcomes as S6O
    import strategy7_outcomes as S7O
    import strategy8_outcomes as S8O
    sig = {"ts": 123, "close": 1.0}
    keys = [m.key_of(sig, "BTC") for m in (S6O, S7O, S8O)]
    keys.append(S5O.key_of(sig, "BTC"))
    assert len(set(keys)) == len(keys), f"key prefixes collide: {keys}"


# ── the settle path ─────────────────────────────────────────────────────────
def test_an_s8_row_settles_from_candles_with_no_executor():
    """The failure that silently emptied S6 and S7's books: entry and exit were
    reachable only from a live guardian, so going dry-run stopped the record
    without stopping the signals ([[paper-books-settled-only-when-live]]).

    S8 has no guardian at all, so this path is the ONLY one it has. It is
    driven here end to end over synthetic candles.
    """
    import paper_settle
    import strategy8_outcomes as S8O

    n = 300
    # a clean uptrend, then a roll-over that shrinks the histogram
    closes = [100 + i * 0.9 for i in range(n)] + [370 - i * 9 for i in range(12)]
    bars = [[i * 86400000, closes[i], closes[i] * 1.01, closes[i] * 0.99,
             closes[i], 1000.0] for i in range(len(closes))]
    sig_i = n - 1
    store = {"rows": [{
        "key": "s8|TEST|1", "ticker": "TEST", "side": "long",
        "signal_close": closes[sig_i], "bar_ts": bars[sig_i][0],
        "entry": None, "entry_ts": None, "exit_price": None, "exit_ts": None,
        "held_days": None, "exit_reason": None, "gross_pct": None,
        "net_pct": None, "cost_pct": S8O.COST_PCT,
    }]}
    changed = paper_settle.settle_daily(store, lambda _t: bars, S8.should_exit)
    r = store["rows"][0]
    assert changed >= 1
    assert r["entry"] == closes[sig_i + 1], "entry is the NEXT close"
    assert r["exit_price"] is not None, "the row never closed"
    assert r["held_days"] >= 1
    assert r["net_pct"] == round(r["gross_pct"] - S8O.COST_PCT, 4), \
        "cost must be charged, or the book flatters every trade"


def test_stats_report_median_beside_mean():
    """Two lucky trades drag a mean positive; the median is what says whether
    the TYPICAL trade paid. This rule measured a negative median, so a book
    that showed only the mean could not confirm or refute it."""
    import strategy8_outcomes as S8O
    st = S8O.stats({"rows": [
        {"net_pct": -1.0, "gross_pct": -0.9, "held_days": 2, "entry": 1,
         "exit_price": 1},
        {"net_pct": -1.0, "gross_pct": -0.9, "held_days": 2, "entry": 1,
         "exit_price": 1},
        {"net_pct": 30.0, "gross_pct": 30.1, "held_days": 2, "entry": 1,
         "exit_price": 1},
    ]})
    assert st["mean"] > 0 and st["median"] < 0, "the shape this book watches for"
    assert st["n"] == 3 and st["wr"] == pytest.approx(33.3, abs=0.1)
