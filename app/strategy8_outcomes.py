"""
📓 S8 三線動能 track record — a rule that MEASURED NEGATIVE, recorded anyway.

This book exists to be evidence against its own strategy. labs/s8_lab.py found
the notebook's KD/RSI/MACD rules lose to a no-gate null on US equities
(-0.104% a trade vs doing nothing) and beat it on crypto only on a 35% win
rate with a -1.973% median in one bull regime. Neither is tradeable. Both are
hypotheses, and only a forward record can settle them.

PAPER ONLY, STRUCTURALLY. There is no strategy8_exec — not a flag that is
off, no executor module at all — so no configuration mistake can arm this. The
`skip_keys` machinery the other books need for a live executor is therefore
absent here on purpose rather than left switched off.

WHAT WOULD CHANGE THE VERDICT: a positive MEDIAN over a real sample. Two lucky
trades drag a mean positive; the median is what says whether the typical trade
paid. Reported side by side, always.
"""
import os

import paper_book

import strategy8 as S8

STORE_FILE = os.path.join(os.path.dirname(__file__), "s8_outcomes.json")
# Bybit crypto-perp maker round trip, the same assumption S7's book records
# under, so the two are comparable without a conversion.
COST_PCT = float(os.getenv("S8_COST_PCT", "0.08"))
SETTLE_EVERY_SEC = float(os.getenv("S8_SETTLE_EVERY_SEC", "3600"))



def _bars_for(now_ts, client=None):
    """Bybit daily closes, base→symbol mapped from the live universe."""
    import strategy8_scan as S8S
    if client is None:
        import strategy3_exec as X
        client = X.client()
    try:
        smap = {s.split("/")[0]: s for s in S8S.universe(client)}
    except Exception:  # noqa: BLE001
        smap = {}

    # THE ROW'S OWN SYMBOL WINS. Mapping through the CURRENT universe was the
    # bug: the universe is the top 40 by turnover and it MOVES, so a coin that
    # fired while it qualified and then dropped out could never be settled —
    # bars() returned [] and the row sat open forever, holding a slot. Measured
    # on S8: 22 of 32 rows unsettleable, oldest 4.9 days.
    #
    # The symbol recorded at fire time is the asset ID that was actually
    # resolved from the universe on the day, which is strictly better than
    # re-resolving it today. The universe is still consulted as a fallback for
    # rows written before the symbol was stored — and string-building a symbol
    # from a base name is still refused, because a base name is not an asset ID
    # and this project already paid for assuming otherwise.
    try:
        for _r in (load().get("rows") or []):
            _t, _s = _r.get("ticker"), _r.get("symbol")
            if _t and _s and _t not in smap:
                smap[_t] = _s
    except Exception:  # noqa: BLE001 — a bad store must not stop a settle
        pass

    def bars(ticker):
        sym = smap.get(ticker)
        if not sym:
            return []
        return S8S.closed_daily(client, sym, now_ts)
    return bars


# live_keys is None, not an empty lambda: there is NO strategy8_exec, and None
# records that fact rather than that an executor happens to be idle.
_BOOK = paper_book.Book(
    prefix="s8", store_file=STORE_FILE, cost_pct=COST_PCT,
    should_exit=S8.should_exit, bars_for=_bars_for, live_keys=None,
    settle_every_sec=SETTLE_EVERY_SEC)

load, save, key_of, note = _BOOK.load, _BOOK.save, _BOOK.key_of, _BOOK.note
open_at, close_at = _BOOK.open_at, _BOOK.close_at
settle, tick, stats = _BOOK.settle, _BOOK.tick, _BOOK.stats


def web_view(limit: int = 40) -> dict:
    return _BOOK.web_view(limit, rule={
        "rsi": S8.RSI_LEN, "rsi_floor": S8.RSI_FLOOR, "sma": S8.SMA_TREND,
        "kd": S8.KD_LEN, "dull_bars": S8.DULL_BARS, "shrink": S8.SHRINK_BARS,
        "max_hold": S8.MAX_HOLD_DAYS, "cost": COST_PCT,
    }, extra={
        # Carried in the payload so the page cannot show this book without
        # showing what the backtest said about it. A forward record of a rule
        # that measured negative, shown alone, reads as a recommendation.
        "measured": {
            "verdict": "backtest NEGATIVE — paper only, never traded",
            "us_edge_vs_null": -0.104, "us_n": 17570,
            "crypto_edge_vs_null": 1.864, "crypto_n": 761,
            "crypto_median": -1.973, "crypto_wr": 35,
            "lab": "labs/s8_lab.py"}})
