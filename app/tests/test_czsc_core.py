"""缠论 structure: the rules, and the one property that makes them usable.

THE PROPERTY IS NO LOOK-AHEAD. This repo has already paid for that lesson in
cash — `scanner-latency-phantom-fills`: 22 phantom losses, 99% of the negative
R, because a settle read a bar the trade could not have traded. A structure
library is a much easier place to make the same mistake, because a fractal is
by construction confirmed by the bar AFTER it and it is very natural to write
code that peeks.

So the central test here re-runs the whole analysis on TRUNCATED input and
demands that every structure the short run found is identical to what the long
run found at the same index. If any rule reaches forward, that test fails.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import czsc_core as Z  # noqa: E402


def _bars(rows):
    """rows of (hi, lo) -> ohlcv, with ts = index so it is easy to read."""
    return [[i, lo, hi, lo, hi, 1.0] for i, (hi, lo) in enumerate(rows)]


# ── 1. 包含處理 ─────────────────────────────────────────────────────────────

def test_an_inside_bar_is_absorbed_not_kept():
    # third bar sits entirely inside the second
    out = Z.merge_include(_bars([(10, 5), (12, 6), (11, 7)]))
    assert len(out) == 2, [(b.hi, b.lo) for b in out]


def test_an_uptrend_absorbs_upward():
    """Direction decides WHICH range survives. Going up, the pair keeps the
    higher high and the higher low — the opposite choice silently walks the
    structure down through a rally."""
    out = Z.merge_include(_bars([(10, 5), (12, 6), (11, 7)]))
    assert (out[-1].hi, out[-1].lo) == (12, 7)


def test_a_downtrend_absorbs_downward():
    out = Z.merge_include(_bars([(12, 6), (10, 4), (9, 5)]))
    assert (out[-1].hi, out[-1].lo) == (9, 4)


def test_an_engulfing_bar_is_a_containment_too():
    """The second bar swallowing the first is the same relationship seen from
    the other side, and treating only the inside case leaves half the merges
    undone."""
    out = Z.merge_include(_bars([(10, 5), (9, 6), (12, 4)]))
    assert len(out) == 2


def test_a_merged_bar_carries_the_index_of_the_last_raw_bar_in_it():
    """Structure has to map back to a timestamp a trade could use. If the
    merged bar kept the FIRST index, every signal would be dated earlier than
    the moment it became knowable."""
    out = Z.merge_include(_bars([(10, 5), (12, 6), (11, 7)]))
    assert out[-1].i == 2


# ── 2. 分型 ─────────────────────────────────────────────────────────────────

def test_a_top_needs_a_strictly_higher_middle_bar():
    bars = Z.merge_include(_bars([(10, 5), (14, 9), (11, 4)]))
    assert Z.fractals(bars) == [{"k": "top", "m": 1}]


def test_an_equal_high_is_not_a_top():
    """A double top is one event. Counting it twice puts a stroke end at a
    price the market did not actually reject."""
    bars = [Z.Bar(0, 10, 5, 0), Z.Bar(1, 14, 9, 1), Z.Bar(2, 14, 4, 2)]
    assert Z.fractals(bars) == []


def test_a_bottom_is_the_mirror():
    bars = [Z.Bar(0, 10, 5, 0), Z.Bar(1, 9, 2, 1), Z.Bar(2, 11, 6, 2)]
    assert Z.fractals(bars) == [{"k": "bottom", "m": 1}]


# ── 3. 筆 ───────────────────────────────────────────────────────────────────

def _zig(n_leg, legs):
    """A clean zig-zag: `legs` alternating moves of `n_leg` bars each."""
    rows, price, up = [], 100.0, True
    for _ in range(legs):
        for _k in range(n_leg):
            price = price * (1.03 if up else 0.97)
            rows.append((price * 1.005, price * 0.995))
        up = not up
    return _bars(rows)


def test_strokes_alternate_direction():
    a = Z.analyse(_zig(8, 6))
    dirs = [b["dir"] for b in a["bis"]]
    assert dirs, "no strokes at all on a clean zig-zag"
    assert all(dirs[i] != dirs[i + 1] for i in range(len(dirs) - 1)), dirs


def test_a_wobble_shorter_than_bi_min_is_not_a_stroke():
    """Two bars up and two down is noise. Without the length floor every
    fractal pair becomes a stroke and the hub test fires constantly."""
    few = Z.analyse(_zig(2, 8))
    many = Z.analyse(_zig(9, 8))
    assert len(few["bis"]) < len(many["bis"])


def test_a_stroke_spans_the_extremes_between_its_ends():
    a = Z.analyse(_zig(8, 6))
    bars = a["bars"]
    for b in a["bis"]:
        lo = min(bars[k].lo for k in range(b["a"], b["b"] + 1))
        hi = max(bars[k].hi for k in range(b["a"], b["b"] + 1))
        assert abs(b["lo"] - lo) < 1e-9 and abs(b["hi"] - hi) < 1e-9


# ── 4. 中樞 ─────────────────────────────────────────────────────────────────

def test_a_hub_requires_all_three_strokes_to_overlap():
    """ZG > ZD IS the definition. A trio that does not overlap has no hub, and
    inventing one is how a 'breakout from consolidation' gets drawn on a
    straight trend."""
    assert Z.hubs([{"hi": 10, "lo": 8, "start_i": 0, "end_i": 1},
                   {"hi": 7, "lo": 5, "start_i": 1, "end_i": 2},
                   {"hi": 4, "lo": 2, "start_i": 2, "end_i": 3}]) == []


def test_a_hub_is_the_overlap_of_the_three():
    z = Z.hubs([{"hi": 12, "lo": 6, "start_i": 0, "end_i": 1},
                {"hi": 11, "lo": 5, "start_i": 1, "end_i": 2},
                {"hi": 13, "lo": 7, "start_i": 2, "end_i": 3}])
    assert len(z) == 1
    assert z[0]["zg"] == 11 and z[0]["zd"] == 7


def test_a_fourth_overlapping_stroke_extends_the_hub_rather_than_starting_one():
    """中樞延伸. Without it a long range reads as a run of adjacent hubs, and
    every 'price left the hub' test fires over and over inside one range."""
    bis = [{"hi": 12, "lo": 6, "start_i": i, "end_i": i + 1} for i in range(5)]
    z = Z.hubs(bis)
    assert len(z) == 1 and z[0]["n"] == 5


def test_hubs_do_not_overlap_each_other():
    import glob
    import json
    files = sorted(glob.glob(os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "tests", "fixtures", "czsc_*.json")))
    if not files:
        pytest.skip("no captured series fixture")
    for f in files:
        a = Z.analyse(json.load(open(f)))
        zs = a["zs"]
        for x, y in zip(zs, zs[1:], strict=False):
            assert x["b"] < y["a"], f"{f}: hubs share strokes"


# ── 5. the property that matters ────────────────────────────────────────────
#
# ⚠️ HOW THIS COMPARISON IS MADE, AND WHY IT IS NOT `[:-1]`.
#
# The obvious way to write this is "zip the truncated list against the full
# list, skipping the last entry because it may still be unfinished". That
# version was written first and it is VACUOUS against exactly the mutations it
# exists to catch: any bug that collapses 33 strokes to 1, or 6 hubs to 1,
# leaves `list[:-1]` empty, and an empty comparison passes.
#
# So the comparison is by KEY over the structures that are provably settled at
# the truncation point — everything that finished at least `MARGIN` bars before
# the data ran out. A structure the short run reports must exist in the long
# run with identical prices, and the number of them must match too. A mutation
# that deletes structures now fails on the count instead of hiding in it.

MARGIN = 30


def _settled(items, k):
    return {(x["start_i"], x["end_i"]): x for x in items if x["end_i"] < k - MARGIN}


def _assert_stable(rows, label, start=120, step=23):
    assert len(rows) > start + MARGIN, (
        f"{label}: only {len(rows)} bars — the sweep below would not run and "
        "the test would pass without comparing anything")
    full = Z.analyse(rows)
    checked = 0
    for k in range(start, len(rows), step):
        part = Z.analyse(rows[:k])
        for name in ("bis", "zs"):
            got, want = _settled(part[name], k), _settled(full[name], k)
            assert set(got) == set(want), (
                f"{label} k={k}: the settled {name} differ once later bars "
                f"arrive — only in truncated: {sorted(set(got) - set(want))[:3]}, "
                f"only in full: {sorted(set(want) - set(got))[:3]}")
            for key, g in got.items():
                w = want[key]
                for field in ("hi", "lo") if name == "bis" else ("zd", "zg"):
                    assert g[field] == w[field], \
                        f"{label} k={k}: {name}{key} {field} moved"
                checked += 1
    return checked


@pytest.mark.parametrize("legs", [18, 24])
def test_nothing_reaches_forward(legs):
    """THE TEST. Analyse the full series, then analyse only the first K bars,
    for many K. Every structure the truncated run has already SETTLED must be
    identical to the full run's — same count, same ends, same prices.

    If any rule peeks at a later bar, a structure computed with the future
    available differs from the same structure computed without it, and this
    fails. It is the offline version of "could this trade actually have been
    taken at that moment".
    """
    # 18 legs of 8 bars = 144, comfortably past `start` + MARGIN. A shorter
    # series makes the sweep below empty, which the guard in _assert_stable now
    # refuses rather than reporting as a pass.
    assert _assert_stable(_zig(8, legs), f"zig{legs}", start=60) > 0


def _series(name):
    import json
    f = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "fixtures", f"czsc_{name}.json")
    if not os.path.exists(f):
        pytest.skip(f"no {name} fixture")
    return json.load(open(f))


@pytest.mark.parametrize("name", ["btc", "alt"])
def test_nothing_reaches_forward_on_real_bars(name):
    """The same property against 600 REAL daily bars, which have the gaps,
    doji, limit moves and inside-bar runs a generated zig-zag does not."""
    rows = _series(name)
    assert Z.analyse(rows)["zs"], f"{name}: no hubs at all — nothing is tested"
    assert _assert_stable(rows, name) > 0, "nothing was compared"


@pytest.mark.parametrize("what", ["stroke_prices", "global_fractal", "peek_one"])
def test_the_no_lookahead_test_can_actually_fail(what):
    """A guard that cannot fail is decoration, so three different bug shapes
    are injected and the guard must reject at least the two that ARE
    look-ahead:

      stroke_prices  — a stroke's high/low hoisted from the whole series.
                       What happens the moment somebody lifts `max(highs)` out
                       of the loop. Leaves the stroke count intact, poisons
                       every hub built on it.
      global_fractal — a fractal only where the bar is the series extreme.
                       Collapsed 196 fractals to 2 in testing; the guard must
                       fail it on the COUNT, which is the case the old
                       `list[:-1]` comparison could not see.
      peek_one       — confirm a fractal two bars later instead of one. This is
                       NOT look-ahead, only delay, and the guard is expected to
                       ACCEPT it. Listed so the distinction is recorded rather
                       than rediscovered.
    """
    rows = _series("btc")
    real_s, real_f = Z.strokes, Z.fractals

    def stroke_prices(bars, fx=None, bi_min=None):
        out = real_s(bars, fx, bi_min)
        hi, lo = max(b.hi for b in bars), min(b.lo for b in bars)
        for b in out:
            b["hi"], b["lo"] = hi, lo
        return out

    def global_fractal(bars):
        hi, lo = max(b.hi for b in bars), min(b.lo for b in bars)
        return [{"k": "top" if bars[j].hi >= hi else "bottom", "m": j}
                for j in range(1, len(bars) - 1)
                if bars[j].hi >= hi or bars[j].lo <= lo]

    def peek_one(bars):
        out = []
        for j in range(1, len(bars) - 2):
            a, b, c, d = bars[j - 1], bars[j], bars[j + 1], bars[j + 2]
            if b.hi > a.hi and b.hi > c.hi and b.hi > d.hi:
                out.append({"k": "top", "m": j})
            elif b.lo < a.lo and b.lo < c.lo and b.lo < d.lo:
                out.append({"k": "bottom", "m": j})
        return out

    if what == "stroke_prices":
        Z.strokes = stroke_prices
    elif what == "global_fractal":
        Z.fractals = global_fractal
    else:
        Z.fractals = peek_one
    try:
        try:
            _assert_stable(rows, what)
            caught = False
        except AssertionError:
            caught = True
    finally:
        Z.strokes, Z.fractals = real_s, real_f

    if what == "peek_one":
        assert not caught, "delay was reported as look-ahead"
    else:
        assert caught, f"the guard did not notice {what}"


def test_empty_and_tiny_input_do_not_raise():
    """A new symbol has four bars. The scanner must get an empty structure, not
    an exception that stops the sweep for every symbol behind it."""
    for n in range(0, 6):
        a = Z.analyse(_bars([(10 + i, 5 + i) for i in range(n)]))
        assert a["bis"] == [] or isinstance(a["bis"], list)
        assert a["zs"] == []
