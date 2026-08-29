"""📒 Filling in a daily signal book from candles alone — no exchange, no fills.

WHY THIS EXISTS. S6 美股回檔 and S7 大幣波段 recorded signals and could never
settle them. Their open_at()/close_at() were reachable from exactly one place,
guardian_tick(), which opens:

    if not enabled() or not X.is_live():
        return 0

— so the entry and exit of a *paper* trade were being sourced from a real Bybit
order that dry-run never places. On 2026-08-29, with every engine disarmed at
the owner's request ("just dry run but record the correct data"), that left both
books appending rows forever with entry=None: 9 S6 signals over 3 days, none
settled, none settleable, and S7 with no book file at all. The same shape as
供需區's 76 open / 0 settled — a record that looks healthy from outside, keeps
producing new rows, and can never be checked against the backtest it exists to
check.

It is the sharper version of the usual trap, because the book only breaks in the
posture nobody was watching: while an engine is ARMED the executor fills the
book in, so the wiring looks complete precisely until you stop trading.

S5 never had this problem — its settle() prices the exit from candles. This is
that idea for the two daily rules, written ONCE rather than twice: S6's own
guardian docstring records that its missing-exit bug happened "because S6 was
written as a new module rather than by copying one".

THE CONVENTION IS THE BACKTEST'S, because the whole point of the record is to
be comparable with it. From labs/us_lab.py, which produced the +0.413%/trade
that justified arming S6:

    entry = c[i + 1]                      the NEXT session's close
    exit  = first k in i+2 … i+1+H whose close is above the 5-day SMA,
            else the bar at max hold
    held  = k - (i + 1)                   SESSIONS since entry

That last line is not pedantry. The live guardian counts
int((now_ts - opened_ts) // 86400), which calls one session three days across a
weekend. A paper record built that way would not be comparable with the number
that justified the rule — so this counts sessions, and the divergence in the
live path is written down in the guardian's own docstring rather than silently
mirrored here.
"""
import time


def _norm_ms(ts) -> int:
    """Bar stamps to milliseconds.

    S6's come from Yahoo in SECONDS and S7's from ccxt in MILLISECONDS, while
    the two books are otherwise identical row-for-row. Comparing a signal's
    bar_ts against a candle's stamp without this silently matches nothing, and
    "matched nothing" is indistinguishable from "no history yet" — the row just
    stays open forever, which is the exact failure this module is fixing.
    """
    ts = int(ts)
    return ts * 1000 if ts < 10_000_000_000 else ts


def settle_daily(store: dict, bars_for, should_exit, *, skip_keys=frozenset(),
                 now_ts: float = None) -> int:
    """Fill in entry and exit for every unsettled row. Returns rows changed.

    bars_for(ticker)  -> completed daily bars, ascending, [ts, o, h, l, c, v]
    should_exit(bars, held_days) -> '' to hold, else the reason (the rule's own)
    skip_keys         -> row keys the LIVE executor owns; see below.

    Ownership is exclusive on purpose. A row the executor is managing gets its
    entry from the real fill and its exit from the real close, and if this
    function also priced it from candles the two would race: whichever ran
    first would win, and close_at() would then silently no-op because
    exit_price was already set. One row, one owner — the exchange while a
    position is open, the candles for everything else.
    """
    now_ts = now_ts if now_ts is not None else time.time()
    changed = 0
    by_ticker: dict = {}
    for r in store.get("rows", []):
        if r.get("exit_price") is not None or r.get("key") in skip_keys:
            continue
        by_ticker.setdefault(r.get("ticker"), []).append(r)

    for ticker, rows in by_ticker.items():
        try:
            bars = bars_for(ticker) or []
        except Exception:  # noqa: BLE001 — one dead ticker must not stop a settle
            continue
        if len(bars) < 2:
            continue
        idx = {_norm_ms(b[0]): i for i, b in enumerate(bars)}
        for r in rows:
            i = idx.get(_norm_ms(r.get("bar_ts") or 0))
            if i is None:
                continue          # history no longer reaches the signal bar
            if r.get("entry") is None:
                if i + 1 >= len(bars):
                    continue      # the entry session has not closed yet
                r["entry"] = float(bars[i + 1][4])
                r["entry_ts"] = _norm_ms(bars[i + 1][0]) / 1000
                changed += 1
            entry = float(r["entry"] or 0)
            if entry <= 0:
                continue
            for k in range(i + 2, len(bars)):
                reason = should_exit(bars[:k + 1], k - (i + 1))
                if not reason:
                    continue
                px = float(bars[k][4])
                g = (px - entry) / entry * 100
                r.update(exit_price=px, exit_ts=_norm_ms(bars[k][0]) / 1000,
                         exit_reason=reason, held_days=k - (i + 1),
                         gross_pct=round(g, 4),
                         net_pct=round(g - r["cost_pct"], 4))
                changed += 1
                break
    return changed
