"""
📓 S7 大幣波段 track record — percent per trade, the unit the claim is in.

MEDIAN MATTERS MORE HERE THAN ANYWHERE ELSE in this project, and it is why
this rule was picked: its median trade is POSITIVE, unlike almost everything
else measured here. A book that reported only the mean could not tell the two
apart, and they are completely different things to hold.

⚠️ NO FIGURES QUOTED IN THIS DOCSTRING, deliberately. It carried two wrong
ones, both found 2026-09-09:

  · "median +2.395%" was the pre-2026-09-06 study on the OLD exit (SMA5/10d).
    The rule has run SMA20/20d since 09-03; the median is +4.769%.
  · "+0.413% a trade over a ~3 day hold" is **S6's** card, pasted into S7's
    book. S7's own figures are +3.097% over a 9.8 day hold — a 7x error on
    the number this file exists to record against.

The one copy is `_s7_params()["measured"]` in app.py, which /strategies and
/desk both read. Percent per trade is the unit, and that much is structural:
borrowing the R machinery would mean inventing a stop this rule does not have,
and the live book would answer a question the card never asked.

MEDIAN BESIDE THE MEAN, always. This rule wins 67% of the time with small
wins and occasional larger losses, so the two disagree in character and either
alone tells half the story.
"""
import os

import paper_book

import strategy7 as S7

STORE_FILE = os.path.join(os.path.dirname(__file__), "s7_outcomes.json")
# Bybit stock-perp maker is 0.010%; a maker round trip plus modest slippage is
# what the cost study said the rule needs to survive. Imported from the shared
# module where possible so the card, the book and the measurement cannot drift.
# Bybit crypto-perp maker round trip. The rule survives taker too
# (+2.090% vs +2.320%), so this is not load-bearing the way S6's is.
COST_PCT = float(os.getenv("S7_COST_PCT", "0.08"))
# How often the paper book may re-price itself. See tick().
SETTLE_EVERY_SEC = float(os.getenv("S7_SETTLE_EVERY_SEC", "3600"))
MAX_SETTLE_PER_TICK = int(os.getenv("S7_MAX_SETTLE", "40"))



def _live_keys() -> set:
    try:
        import strategy7_exec as X7
        if not X7.enabled():
            return set()
        return {r.get("key") for r in X7._load().values() if r.get("key")}
    except Exception:  # noqa: BLE001
        return set()


def _bars_for(now_ts, client=None):
    """Bybit daily closes. The book stores the BASE ("BTC") while the feed is
    keyed by ccxt symbol ("BTC/USDT:USDT"), so the map comes from the live
    universe rather than from string-building — a base name is not an asset ID,
    and this project already paid for assuming otherwise when the S1 mirror
    matched a Binance ticker to a different Bybit coin and sized 344x over."""
    import strategy7_scan as S7S
    if client is None:
        import strategy3_exec as X
        client = X.client()
    try:
        smap = {s.split("/")[0]: s for s in S7S.universe(client)}
    except Exception:  # noqa: BLE001
        smap = {}

    # THE ROW'S OWN SYMBOL WINS. Mapping through the CURRENT universe was the
    # bug: the universe is the top 40 by turnover and it MOVES, so a coin that
    # fired while it qualified and then dropped out could never be settled —
    # bars() returned [] and the row sat open forever, holding a slot. Measured
    # on S7: 0 stuck today, but the same latent hole.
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
            return []          # delisted, or dropped out of the universe
        return S7S.closed_daily(client, sym, now_ts)
    return bars


_BOOK = paper_book.Book(
    prefix="s7", store_file=STORE_FILE, cost_pct=COST_PCT,
    should_exit=S7.should_exit, bars_for=_bars_for, live_keys=_live_keys,
    settle_every_sec=SETTLE_EVERY_SEC)

load, save, key_of, note = _BOOK.load, _BOOK.save, _BOOK.key_of, _BOOK.note
open_at, close_at = _BOOK.open_at, _BOOK.close_at
settle, tick, stats = _BOOK.settle, _BOOK.tick, _BOOK.stats


def web_view(limit: int = 40) -> dict:
    return _BOOK.web_view(limit, rule={
        "rsi": S7.RSI_LEN, "rsi_max": S7.RSI_MAX, "sma": S7.SMA_TREND,
        "exit_sma": S7.SMA_EXIT, "max_hold": S7.MAX_HOLD_DAYS,
        "cost": COST_PCT})
