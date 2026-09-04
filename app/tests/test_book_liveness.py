"""A book that never closes a row is worse than no book at all.

thrust_outcomes is a THIN WRAPPER over vegas_outcomes, which is the right
design — one settle rule, not two. But vegas runs on 1h bars and thrust on 15m,
and settle() identifies the signal bar by EXACT timestamp match:

    if len(rows) < 2 or int(rows[0][0]) != bar:
        return None

A 15m bar_ts such as 11:35 is never equal to a 1h candle open, so every thrust
row returned None forever. Eight slots filled on 2026-08-25 and the book then
declined 2,804 signals for want of a slot, with ZERO rows ever settled — while
the card displayed an open count and a skip count that both looked plausible.

Sharing settle logic across engines means sharing the TIMEFRAME as a parameter,
not assuming it.
"""
import json
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import thrust_outcomes as TO  # noqa: E402
import vegas_outcomes as V  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ── the settle rule must know what an hour is ──────────────────────────────

@pytest.mark.parametrize("tf,expect", [("1h", 1), ("15m", 4), ("5m", 12),
                                       ("1m", 60), ("4h", 1), ("", 1)])
def test_candles_per_hour(tf, expect):
    assert V._per_hour(tf) == expect


def test_a_sub_hourly_book_settles_at_its_own_timeframe():
    """The regression, on synthetic candles so it needs no network.

    Horizons are in HOURS; the candles are 15m. Walking them one index per
    hour would read +1h off the candle 15 minutes later.
    """
    bar = 1_787_627_700_000                      # 11:35 — not an hour boundary
    step = 15 * 60_000
    # 197 candles: 48h × 4 + 5, price rising 1 per candle from 100
    candles = [[bar + i * step, 100.0 + i, 100.0 + i, 100.0 + i, 100.0 + i, 1]
               for i in range(197)]
    row = {"bar_ts": bar, "symbol": "X/USDT:USDT", "side": "long"}

    got = V.settle(row, candles, time.time(), (1, 6, 24, 48), per_hour=4)
    assert got, "a 15m book still cannot settle"
    # entry is the OPEN of the next candle = 101. +1h is 4 candles after entry.
    assert got["fwd_1h"] == pytest.approx((105 - 101) / 101 * 100, abs=1e-3)
    assert got["fwd_6h"] == pytest.approx((125 - 101) / 101 * 100, abs=1e-3)


def test_walking_hourly_over_15m_candles_reads_the_wrong_bar():
    """Proves the default is genuinely wrong for a 15m book rather than merely
    different — per_hour=1 reports the move 15 minutes later as the 1h move."""
    bar = 1_787_627_700_000
    step = 15 * 60_000
    candles = [[bar + i * step, 100.0 + i, 100.0 + i, 100.0 + i, 100.0 + i, 1]
               for i in range(197)]
    row = {"bar_ts": bar, "symbol": "X/USDT:USDT", "side": "long"}
    wrong = V.settle(row, candles, time.time(), (1,), per_hour=1)
    right = V.settle(row, candles, time.time(), (1,), per_hour=4)
    assert wrong["fwd_1h"] != right["fwd_1h"]


def test_the_thrust_book_passes_its_own_timeframe():
    import inspect
    src = inspect.getsource(TO.tick)
    assert "timeframe=" in src, \
        "thrust settles on vegas's timeframe again — its rows will never close"
    assert TO.TIMEFRAME == __import__("vol_thrust").TIMEFRAME, \
        "the book and the detector disagree about the timeframe"


# ── no shipped book may be stuck ───────────────────────────────────────────

BOOKS = [
    ("thrust_outcomes.json", 48),
    ("vegas_outcomes.json", 48),
    ("flip_outcomes.json", 48),
    ("zone_outcomes.json", 48),
]


@pytest.mark.parametrize("name,longest_h", BOOKS)
def test_no_book_is_stuck_with_every_slot_expired(name, longest_h):
    """The symptom this file exists for, checked on the DATA.

    A row older than the longest horizon plus a wide margin should have
    settled. Every open row being that old means the settle path is broken for
    this book, and because the slots are capped it also means every new signal
    is being declined. Both facts are invisible from the card.
    """
    path = os.path.join(ROOT, name)
    if not os.path.exists(path):
        pytest.skip(f"{name} not present")
    with open(path, encoding="utf-8") as f:
        store = json.load(f)
    open_rows = list((store.get("open") or {}).values())
    if not open_rows:
        return
    now = time.time()
    cutoff = (longest_h + 24) * 3600          # a full day of slack
    stale = [r for r in open_rows
             if now - (r.get("bar_ts") or 0) / 1000.0 > cutoff]
    assert len(stale) < len(open_rows), (
        f"{name}: all {len(open_rows)} open rows are past {longest_h}h+24h — "
        f"the book cannot settle, and every new signal is being declined "
        f"({store.get('skipped_no_slot', 0)} so far)")


# ── a moving universe must not orphan a recorded row ───────────────────────

@pytest.mark.parametrize("mod", ["strategy7_outcomes", "strategy8_outcomes"])
def test_a_row_settles_from_its_own_symbol_not_todays_universe(mod, monkeypatch):
    """The universe is the top ~40 by turnover and it MOVES. Resolving a row's
    symbol through TODAY's universe meant a coin that fired while it qualified
    and then dropped out could never be settled: bars() returned [] and the row
    sat open forever. Measured on S8 — 22 of 32 rows unsettleable, oldest 4.9
    days, and every one of them still counted as "waiting".

    The symbol recorded at fire time is the asset ID that was actually resolved
    on the day, which is strictly better than re-resolving it now. Building one
    from the base name is still refused: a base name is not an asset ID, and
    this project already paid 344x for assuming otherwise.
    """
    import importlib
    m = importlib.import_module(mod)
    scan = importlib.import_module(mod.replace("_outcomes", "_scan"))

    # today's universe knows nothing about our coin
    monkeypatch.setattr(scan, "universe", lambda c=None: ["OTHER/USDT:USDT"])
    monkeypatch.setattr(scan, "closed_daily",
                        lambda c, sym, n: [["bar", sym]] if sym else [])
    monkeypatch.setattr(m, "load",
                        lambda *a, **k: {"rows": [
                            {"ticker": "GONE", "symbol": "GONE/USDT:USDT"}]})

    bars = m._bars_for(0.0, client=object())
    got = bars("GONE")
    assert got, "a delisted-from-universe row still cannot be settled"
    assert got[0][1] == "GONE/USDT:USDT", \
        "settled against the wrong symbol — that is the 344x mistake"


@pytest.mark.parametrize("mod", ["strategy7_outcomes", "strategy8_outcomes"])
def test_a_base_name_is_never_string_built_into_a_symbol(mod, monkeypatch):
    """A row with no recorded symbol and no universe entry must return NOTHING,
    not a guess. GONE -> "GONE/USDT:USDT" would settle against whatever that
    string happens to name on the venue."""
    import importlib
    m = importlib.import_module(mod)
    scan = importlib.import_module(mod.replace("_outcomes", "_scan"))
    monkeypatch.setattr(scan, "universe", lambda c=None: [])
    monkeypatch.setattr(scan, "closed_daily", lambda c, sym, n: [["bar", sym]])
    monkeypatch.setattr(m, "load", lambda *a, **k: {"rows": [{"ticker": "GONE"}]})

    assert m._bars_for(0.0, client=object())("GONE") == [], \
        "a symbol was invented from a base name"


# ── the same check for the rows-style books ────────────────────────────────

ROW_BOOKS = [("s5_outcomes.json", 2), ("s6_outcomes.json", 15),
             ("s7_outcomes.json", 25), ("s8_outcomes.json", 15)]


@pytest.mark.parametrize("name,max_hold_days", ROW_BOOKS)
def test_no_rows_book_is_wholly_unsettleable(name, max_hold_days):
    """Rows far past the rule's own max hold that still have no exit mean the
    settle path is broken for that book.

    Rows with NO symbol recorded are excluded: those predate the field and
    genuinely cannot be resolved to an asset, which is a different (and
    honest) state from a settle path that does not work. S8 carries four of
    them — UNI, NIL, COTI, ICP — and they are left in place rather than
    deleted, because deleting real signals to make a count look tidy is how a
    record stops meaning anything.
    """
    path = os.path.join(ROOT, name)
    if not os.path.exists(path):
        pytest.skip(f"{name} not present")
    with open(path, encoding="utf-8") as f:
        rows = (json.load(f).get("rows") or [])
    resolvable = [r for r in rows
                  if r.get("exit_price") is None and r.get("symbol") is not None]
    if not resolvable:
        return
    now = time.time()
    cutoff = (max_hold_days + 5) * 86400
    stale = [r for r in resolvable
             if now - float(r.get("fired_ts") or now) > cutoff]
    assert len(stale) < len(resolvable), (
        f"{name}: every settleable open row is more than {max_hold_days}+5 "
        f"days old — the settle path is not working for this book")
