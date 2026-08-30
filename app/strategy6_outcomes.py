"""
📓 S6 美股回檔 track record — percent per trade, the unit the claim is in.

The card says +0.413% a trade over a ~3 day hold, so that is what is recorded.
Borrowing the R machinery would mean inventing a stop this rule does not have,
and the live book would answer a question the card never asked.

MEDIAN BESIDE THE MEAN, always. This rule wins 67% of the time with small
wins and occasional larger losses, so the two disagree in character and either
alone tells half the story.
"""
import os
import time

import paper_book

import strategy6 as S6

STORE_FILE = os.path.join(os.path.dirname(__file__), "s6_outcomes.json")
# Bybit stock-perp maker is 0.010%; a maker round trip plus modest slippage is
# what the cost study said the rule needs to survive. Imported from the shared
# module where possible so the card, the book and the measurement cannot drift.
COST_PCT = float(os.getenv("S6_COST_PCT", "0.06"))
# How often the paper book may re-price itself. See tick().
SETTLE_EVERY_SEC = float(os.getenv("S6_SETTLE_EVERY_SEC", "3600"))
MAX_SETTLE_PER_TICK = int(os.getenv("S6_MAX_SETTLE", "40"))



def _live_keys() -> set:
    """Row keys the live executor is managing. Empty in dry-run, which is when
    the candle settler matters — see paper_settle.settle_daily."""
    try:
        import strategy6_exec as X6
        if not X6.enabled():
            return set()
        return {r.get("key") for r in X6._load().values() if r.get("key")}
    except Exception:  # noqa: BLE001 — never let this stop a settle
        return set()


def _bars_for(now_ts, _client=None):
    """Yahoo daily closes, PACED. The scan's own loop sleeps between calls;
    this one is separate and hits a name per held row, so without the sleep a
    book with a dozen open rows bursts a dozen requests at once."""
    import strategy6_scan as S6S

    def bars(ticker):
        try:
            return S6S._closed_daily(ticker, now_ts)
        finally:
            time.sleep(S6S.PACE_SEC)
    return bars


_BOOK = paper_book.Book(
    prefix="s6", store_file=STORE_FILE, cost_pct=COST_PCT,
    should_exit=S6.should_exit, bars_for=_bars_for, live_keys=_live_keys,
    settle_every_sec=SETTLE_EVERY_SEC)

load, save, key_of, note = _BOOK.load, _BOOK.save, _BOOK.key_of, _BOOK.note
open_at, close_at = _BOOK.open_at, _BOOK.close_at
settle, tick, stats = _BOOK.settle, _BOOK.tick, _BOOK.stats


def web_view(limit: int = 40) -> dict:
    return _BOOK.web_view(limit, rule={
        "rsi": S6.RSI_LEN, "rsi_max": S6.RSI_MAX, "sma": S6.SMA_TREND,
        "exit_sma": S6.SMA_EXIT, "max_hold": S6.MAX_HOLD_DAYS,
        "cost": COST_PCT})
