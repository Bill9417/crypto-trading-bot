"""S7_LargeCap_Swing.pine must decide exactly what strategy7.py decides.

This project has shipped Pine↔Python indicator drift TWICE — the strategy2
meter weights, and zones.py written from a picture of a chart. Both times the
two files looked right side by side and disagreed on real bars. So the rule
here is that a parity test reads the .pine FILE, not a copy of its numbers.

Two layers:

  1. CONSTANTS are parsed out of the .pine and compared to the module. A
     default edited in one file and not the other is the cheapest possible
     drift and the easiest to catch.

  2. BEHAVIOUR. The .pine's semantics are re-expressed here exactly as the
     file writes them — same warm-up guard, same next-close entry, same exit
     precedence — and run beside the real module over random walks. Pine
     cannot be compiled in this repo, so this is the only thing standing
     between an edit and a chart that quietly trades a different rule.

WHAT LAYER 2 ALREADY CAUGHT, on the first run:

  · the .pine used `bar_index >= smaTrend` where the module uses MIN_BARS
    (SMA_TREND + 30). Nine extra signals over 4,206 bars, every one inside
    bars 200-229, each opening a trade the live book would never open.

  · the .pine tested the SMA exit before the time exit. On a bar that satisfies
    BOTH, the fill is identical, so P&L parity would have passed — but the
    trade was attributed to the wrong rule, and any exit-reason breakdown
    would have disagreed with the live book with nothing to point at.

Neither is visible by reading the two files. Both are obvious the moment they
are run side by side.
"""
import os
import random
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import strategy7 as S7  # noqa: E402

PINE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "pine", "strategies", "S7_LargeCap_Swing.pine")


@pytest.fixture(scope="module")
def src():
    assert os.path.exists(PINE), f"missing {PINE}"
    return open(PINE, encoding="utf-8").read()


def _default(src, name):
    """The default of `name = input.int(<default>, ...)` in the .pine."""
    m = re.search(rf"^{name}\s*=\s*input\.\w+\(\s*([0-9.]+)", src, re.M)
    assert m, f"no input default found for {name}"
    return float(m.group(1))


# ── layer 1: the numbers ────────────────────────────────────────────────────

def test_rule_constants_match_the_module(src):
    assert _default(src, "rsiLen") == S7.RSI_LEN
    assert _default(src, "rsiMax") == S7.RSI_MAX
    assert _default(src, "smaTrend") == S7.SMA_TREND
    assert _default(src, "smaExit") == S7.SMA_EXIT
    assert _default(src, "maxHold") == S7.MAX_HOLD_DAYS


def test_warm_up_mirrors_min_bars(src):
    """MIN_BARS is SMA_TREND + 30. The .pine must not settle for the SMA
    length alone — that fires signals the live book refuses."""
    m = re.search(r"warmUp\s*=\s*smaTrend\s*\+\s*(\d+)", src)
    assert m, "warmUp is no longer written as smaTrend + N"
    assert S7.SMA_TREND + int(m.group(1)) == S7.MIN_BARS


def test_commission_matches_the_book_cost(src):
    """COST_PCT is a ROUND TRIP; Pine's commission_value is per side."""
    import strategy7_outcomes as O
    m = re.search(r"commission_value\s*=\s*([0-9.]+)", src)
    assert m, "no commission_value in the strategy() call"
    assert float(m.group(1)) * 2 == pytest.approx(O.COST_PCT, abs=1e-9)


def test_entry_is_the_next_close_not_the_signal_bar(src):
    """The single most expensive thing to get wrong: filling on the signal
    bar's own close buys the move the rule is measuring."""
    assert "process_orders_on_close=true" in src
    assert re.search(r"enterNow\s*=.*sigRaw\[1\]", src), \
        "entry no longer keys off the PREVIOUS bar's signal"


def test_time_exit_is_tested_before_the_sma_exit(src):
    """should_exit() checks max-hold first; a bar satisfying both must be
    booked the same way in both files."""
    i_time = src.index("if exitTime")
    i_sma = src.index("else if exitSMA")
    assert i_time < i_sma, "SMA exit is tested first — exit attribution will drift"


def test_it_is_long_only(src):
    assert "strategy.short" not in src


def test_the_catastrophe_stop_is_off_by_default(src):
    """It is not part of the measured rule. On by default would mean the
    backtest shown is not the backtest described."""
    m = re.search(r"useStop\s*=\s*input\.bool\(\s*(\w+)", src)
    assert m and m.group(1) == "false"


# ── layer 2: the decisions ──────────────────────────────────────────────────

def _pine_warmup():
    """Read the warm-up OUT OF THE FILE. Hardcoding `SMA_TREND + 30` here
    would make layer 2 test semantics the .pine may no longer have: edit the
    file and this layer would keep happily comparing the old rule to itself."""
    src = open(PINE, encoding="utf-8").read()
    m = re.search(r"warmUp\s*=\s*smaTrend\s*\+\s*(\d+)", src)
    assert m, "warmUp is no longer written as smaTrend + N"
    return S7.SMA_TREND + int(m.group(1))


def _pine(closes):
    """The .pine transcribed: warm-up, next-close entry, time-exit-first."""
    n = len(closes)

    def sma(i, k):
        return sum(closes[i - k + 1:i + 1]) / k if i + 1 >= k else None

    rsi = [None] * n
    ups, dns, au, ad = [], [], 0.0, 0.0
    for i in range(1, n):
        d = closes[i] - closes[i - 1]
        ups.append(max(d, 0.0))
        dns.append(max(-d, 0.0))
        if len(ups) < S7.RSI_LEN:
            continue
        if len(ups) == S7.RSI_LEN:
            au, ad = sum(ups) / S7.RSI_LEN, sum(dns) / S7.RSI_LEN
        else:
            au = (ups[-1] + (S7.RSI_LEN - 1) * au) / S7.RSI_LEN
            ad = (dns[-1] + (S7.RSI_LEN - 1) * ad) / S7.RSI_LEN
        rsi[i] = 100.0 - 100.0 / (1.0 + au / (ad if ad else 1e-12))

    warm = _pine_warmup()
    sig = []
    for i in range(n):
        t = sma(i, S7.SMA_TREND)
        ok = t is not None and rsi[i] is not None and i >= warm
        sig.append(bool(ok and closes[i] > t and rsi[i] < S7.RSI_MAX))

    trades, entry = [], None
    for i in range(1, n):
        if entry is None:
            if sig[i - 1]:
                entry = i
            continue
        held = i - entry
        if held >= S7.MAX_HOLD_DAYS:
            trades.append((entry, i, "time"))
            entry = None
        else:
            e = sma(i, S7.SMA_EXIT)
            if e is not None and closes[i] > e:
                trades.append((entry, i, "sma"))
                entry = None
    return sig, trades


def _bars(closes):
    return [[0, 0, 0, 0, c, 0] for c in closes]


def _module(closes):
    """strategy7.signal()/should_exit() driven the way the live book drives
    them: read the last COMPLETED bar, enter at the next close."""
    n = len(closes)
    sig = [bool(S7.signal(_bars(closes[:i + 1]))) for i in range(n)]
    trades, entry = [], None
    for i in range(1, n):
        if entry is None:
            if sig[i - 1]:
                entry = i
            continue
        why = S7.should_exit(_bars(closes[:i + 1]), i - entry)
        if why:
            # Classify on the REASON's own wording, not by looking for the
            # parameter's number in it. The number is not a discriminator:
            # SMA_EXIT and MAX_HOLD_DAYS are both 20 since the exit was
            # widened, so "20" appears in BOTH messages and every SMA exit was
            # being labelled a time exit. The trades were identical — only the
            # attribution was wrong, which is the one failure a P&L-only check
            # cannot see.
            trades.append((entry, i, "time" if why.startswith("滿") else "sma"))
            entry = None
    return sig, trades


def _walk(seed, n=700):
    rnd = random.Random(seed)
    px = [100.0]
    for _ in range(n):
        px.append(max(0.5, px[-1] * (1 + rnd.gauss(0.0006, 0.028))))
    return px


@pytest.mark.parametrize("seed", [11, 12, 13, 14, 15, 16])
def test_signals_agree_bar_for_bar(seed):
    px = _walk(seed)
    ps, _ = _pine(px)
    ms, _ = _module(px)
    bad = [i for i, (a, b) in enumerate(zip(ps, ms, strict=True)) if a != b]
    assert not bad, (
        f"{len(bad)} bars disagree, first at {bad[:5]} — the .pine fires "
        "signals the live rule does not take (or misses ones it does)")


@pytest.mark.parametrize("seed", [11, 12, 13, 14, 15, 16])
def test_trades_agree_including_the_exit_reason(seed):
    px = _walk(seed)
    _, pt = _pine(px)
    _, mt = _module(px)
    assert pt == mt, (
        "trade lists differ (entry, exit, reason)\n"
        f"  pine  : {pt[:6]}\n  module: {mt[:6]}")


def test_the_harness_can_actually_fail():
    """A comparison of two empty lists passes forever. This proves the walks
    generate real trades for the assertions above to compare."""
    total = sum(len(_pine(_walk(s))[1]) for s in (11, 12, 13, 14, 15, 16))
    assert total >= 15, f"only {total} trades across six walks — too few to test"
