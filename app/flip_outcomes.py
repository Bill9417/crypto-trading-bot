"""
📓 壓力翻支撐 track record — what actually happened to every flip we alerted.

breakout_flip ships with 163 backtested trades whose confidence interval
straddles zero, over ONE ~10-day regime. That is not a verdict, it is a
hypothesis, and the only thing that can settle it is forward data collected the
same way every time. This module collects it.

REUSES strategy4_outcomes' settlement rather than reimplementing it. That
function already encodes the decisions that determine whether a record is
honest, and each one took a bug to learn:
  · same-bar tie → STOP, because a 15m range containing both levels cannot say
    which came first and guessing the target is flattering AND unfalsifiable
  · the signal bar cannot fill its own trade — entry is the next bar
  · both sides scored from the trade's own direction
A second copy of that logic would drift from it, and the drift would be silent
and in the flattering direction.

SEGMENTED BY blue_sky, on purpose. The backtest's most interesting split was
blue sky +0.137R vs ceiling-nearby −0.261R, and that is exactly the claim
forward data needs to confirm or kill. Pooled into one number it cannot do
either.
"""
import atomic_io
import json
import os
import time

import strategy4_outcomes as S4O

STORE_FILE = os.path.join(os.path.dirname(__file__), "flip_outcomes.json")

TRACK_HOURS = float(os.getenv("FLIP_TRACK_HOURS", "48"))
MAX_EVAL_PER_TICK = int(os.getenv("FLIP_EVAL_PER_TICK", "12"))
KEEP_CLOSED = int(os.getenv("FLIP_KEEP_CLOSED", "400"))
PACE_SEC = float(os.getenv("FLIP_PACE_SEC", "0.25"))
TIMEFRAME = "15m"


def _blank() -> dict:
    return {"open": {}, "closed": [], "tally": {}, "recent": []}


def load(path: str = None) -> dict:
    try:
        with open(path or STORE_FILE, encoding="utf-8") as f:
            d = json.load(f) or {}
    except (OSError, ValueError):
        return _blank()
    for k, v in _blank().items():
        d.setdefault(k, v)
    return d


def save(store: dict, path: str = None) -> None:
    p = path or STORE_FILE
    tmp = atomic_io.tmp_path(p)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(store, f)
    os.replace(tmp, p)


def key_of(sig: dict) -> str:
    """bar_ts, not wall-clock: re-running the same bar must not create a second
    copy of the same flip."""
    return f"{sig.get('symbol')}:{int(sig.get('ts') or 0)}"


# How many of these a real account could hold at once. The books used to
# record EVERY alert, but this one settles ~63/day and 48h holds on 8 slots
# allow ~4/day — so the recorded edge was measured on 16x the trades anyone
# could take, and which subset you take is a choice nothing had measured.
# Recording only what a free slot existed for makes the page the answer to
# "what would I have got" rather than "what did the shape do".
MAX_CONCURRENT = int(os.getenv("FLIP_MAX_CONCURRENT", "8"))


def record(sig: dict, store: dict = None, now_ts: float = None,
           max_concurrent: int = None) -> bool:
    """Add one alerted flip to the open book. False if it was already there,
    or if every slot was full when it fired."""
    store = load() if store is None else store
    cap = MAX_CONCURRENT if max_concurrent is None else max_concurrent
    now_ts = now_ts if now_ts is not None else time.time()
    pl = sig.get("plan") or {}
    entry, sl, tp = pl.get("entry"), pl.get("sl"), pl.get("tp")
    # BOTH SIDES. `sl < entry < tp` is long geometry, and it silently refused
    # every short — which mattered the day zones.py became a mirror of the
    # indicator and started producing them (203 of 493 in the replay). A book
    # that declines 40% of its own signals without saying so looks exactly
    # like a detector that never made them.
    #
    # strategy4_outcomes.settle has scored both sides all along, and the tally
    # has had side:long / side:short buckets all along. Only this guard was
    # long-only.
    side = pl.get("side") or sig.get("side") or "long"
    shape = (sl < entry < tp) if side == "long" else (tp < entry < sl)
    if not entry or not sl or not tp or not shape:
        # Counted, for the same reason the no-slot case is counted.
        store["skipped_bad_plan"] = int(store.get("skipped_bad_plan") or 0) + 1
        return False
    k = key_of(sig)
    if k in store["open"] or any(c.get("key") == k for c in store["closed"]):
        return False
    if sig.get("void"):
        # Price was already through the stop or the target when the alert went
        # out (strategy4_outcomes.at_fire): there was nothing to follow, so
        # nothing is scored — but it is counted, like every other decline.
        store["skipped_at_fire"] = int(store.get("skipped_at_fire") or 0) + 1
        why = store.setdefault("skipped_at_fire_by", {})
        why[sig["void"]] = int(why.get(sig["void"]) or 0) + 1
        return False
    if cap > 0 and len(store["open"]) >= cap:
        # Counted, not silently dropped: a book that quietly ignores 90% of
        # its own signals looks identical to one that never saw them.
        store["skipped_no_slot"] = int(store.get("skipped_no_slot") or 0) + 1
        return False
    row = {
        "key": k, "symbol": sig.get("symbol"), "base": sig.get("base"),
        "entry": entry, "sl": sl, "tp": tp, "side": side,
        # The split the backtest cared about, carried into the live record.
        #
        # Three states, not two — same argument as full_setup twenty lines
        # down. `blue_sky` missing or None means the overhead was never read,
        # and "ceiling" would file that under a reading nobody took. It did:
        # every zone signal arrived with a hardcoded False and 199 live trades
        # landed in the ceiling bucket, where they diluted the one comparison
        # this field exists to make.
        "segment": (None if sig.get("blue_sky") is None
                    else ("blue" if sig["blue_sky"] else "ceiling")),
        "blue_sky": (None if sig.get("blue_sky") is None
                     else bool(sig["blue_sky"])),
        "room_pct": sig.get("room_pct"),
        "zone_top": sig.get("zone_top"), "zone_bottom": sig.get("zone_bottom"),
        "touches": sig.get("touches"), "stop_pct": pl.get("stop_pct"),
        "rr": pl.get("rr"),
        # The ⭐ tier was printed in the log and shown in the alert but never
        # STORED, so the one cut this module claims is its best (MEASURED_SEQ,
        # +0.287R) had no live record at all — unfalsifiable by construction.
        #
        # NOT bool(): record() is a public entry point, so a sig from a
        # backfill or an older caller has no such field, and bool(None) would
        # write "this was NOT a full setup" for something never evaluated.
        # Those rows would then land in the plain half of the very ⭐-vs-rest
        # comparison this field exists to enable.
        "full_setup": sig.get("full_setup"),
        # _s because bar_ts on the line above is MILLISECONDS and this is
        # SECONDS (it comes from time.time() via the scanner's `recent` list).
        # Unmarked, the obvious "how long after the triangle" subtraction is
        # wrong by 1000x and produces a plausible-looking nonsense rather than
        # an error.
        "triangle_ts_s": sig.get("triangle_ts"),
        # MACD/volume at the decision bar. Shown and stored, never required —
        # see breakout_flip.confirm_context().
        "context": sig.get("context") or {},
        # Same argument as full_setup, applied to the reading this commit
        # nearly left behind: oi is computed on every fire and recited in
        # every alert with its own MEASURED_OI claim, and was equally
        # unfalsifiable for want of two lines here.
        "oi": sig.get("oi") or {},
        # Supplied by the zone signals, absent on flips. None means "not
        # applicable / not asked" and must never be read as "the timeframes
        # disagreed" — the distinction this repo has now got wrong five times.
        "tf5": sig.get("tf5"),
        "with_trend": sig.get("with_trend"),
        # WHICH zone trade this was. zones.consider() has always sent these,
        # and this row dropped them — so the book could not say whether a
        # result came from a level that HELD (bounce) or one that BROKE, which
        # the indicator draws as different shapes and which measured 0.27R
        # apart in the replay. The card could not say it either. None on a
        # flip, where none of them apply.
        "signal_kind": sig.get("signal_kind"),
        "role": sig.get("role"),
        "strength": sig.get("strength"),
        "tunnel": sig.get("tunnel"),
        # WHERE THE ENTRY CAME FROM. `entry` above is the price when the alert
        # was published ("fire_px") when the scanner supplied one, so settle()
        # scores what a follower could get; plan_entry keeps the candle close
        # the setup was read at, and the gap between them is on the card.
        # None = recorded before 2026-09-28, entered at the candle close.
        "entry_basis": pl.get("entry_basis"), "plan_entry": pl.get("plan_entry"),
        "fire_px": sig.get("fire_px"), "fire_lag_s": sig.get("fire_lag_s"),
        # settle() measures from the bar AFTER this one.
        "bar_ts": int(sig.get("ts") or 0), "fired_ts": now_ts,
    }
    store["open"][k] = row
    store.setdefault("recent", []).insert(0, row)
    store["recent"] = store["recent"][:40]
    return True


def _actionable(row: dict):
    """When this signal became real, in ms — the wall clock at RECORD time,
    not the bar it was read from. A bar already in progress then cannot fill
    it. None when unknown, which leaves the old behaviour rather than
    inventing a moment."""
    t = row.get("fired_ts")
    return int(t * 1000) if isinstance(t, (int, float)) and t > 0 else None


# What an "alert" line in the tamper-evident ledger carries for these books.
LEDGER_ALERT_FIELDS = ("key", "symbol", "side", "entry", "sl", "tp", "plan_entry",
                       "entry_basis", "fire_px", "fire_lag_s", "stop_pct", "rr",
                       "bar_ts", "fired_ts", "segment", "full_setup")
LEDGER_OUTCOME_FIELDS = ("key", "outcome", "r", "r_gross", "cost_r",
                         "exit_price", "exit_ts")


def _ledger(kind: str, book: str, row: dict, fields: tuple) -> None:
    import alert_ledger
    alert_ledger.append(kind, book=book, **{k: row.get(k) for k in fields})


def evaluate_open(client=None, store: dict = None, now_ts: float = None,
                  max_eval: int = None, book: str = "flip") -> dict:
    """Settle what has resolved, least-recently-checked first.

    The ordering is the same lesson strategy4_outcomes learned the hard way:
    sorted by age with a per-tick cap, the first `max_eval` trades are the SAME
    trades every tick and everything behind them is never looked at. Rotating
    on checked_ts bounds every row's staleness instead.
    """
    store = load() if store is None else store
    now_ts = now_ts if now_ts is not None else time.time()
    max_eval = MAX_EVAL_PER_TICK if max_eval is None else max_eval
    done = {"settled": 0, "still_open": 0, "errors": 0}
    if client is None:
        return done

    pending = sorted(store["open"].values(),
                     key=lambda t: (t.get("checked_ts") or 0, t.get("bar_ts") or 0))
    need = int(TRACK_HOURS * 60 / 15) + 5
    for trade in pending[:max_eval]:
        trade["checked_ts"] = now_ts          # stamped before the call can fail
        try:
            candles = client.call("fetch_ohlcv", trade["symbol"], TIMEFRAME,
                                  int(trade["bar_ts"]), need)
        except Exception:  # noqa: BLE001 — a dead symbol must not stall the book
            done["errors"] += 1
            continue
        finally:
            time.sleep(PACE_SEC)
        closed = S4O.settle(trade, candles, now_ts, track_hours=TRACK_HOURS,
                            not_before_ms=_actionable(trade))
        if not closed:
            done["still_open"] += 1
            continue
        store["open"].pop(trade["key"], None)
        store["closed"].append(closed)
        S4O.accumulate(store, closed)
        _ledger("outcome", book, closed, LEDGER_OUTCOME_FIELDS)
        done["settled"] += 1

    if len(store["closed"]) > KEEP_CLOSED:
        store["closed"] = store["closed"][-KEEP_CLOSED:]
    return done


def tick(client=None, now_ts: float = None) -> dict:
    store = load()
    done = evaluate_open(client, store, now_ts)
    save(store)
    return {**done, "open": len(store["open"]), "closed": len(store["closed"])}


def note(sig: dict, now_ts: float = None, path: str = None,
         book: str = "flip") -> bool:
    """Record one flip and persist immediately — called from the sweep.

    Persists when the SKIP COUNTER moves too, not only when a row is added.
    record() increments skipped_no_slot precisely so a book that declines 90%
    of its own signals cannot look like one that never saw them — and saving
    only on `added` threw that number away every time, so the card read
    "沒空位而略過 0 筆" while the book was refusing everything. A count that is
    never written is a count that does not exist.
    """
    store = load(path)
    counters = ("skipped_no_slot", "skipped_at_fire", "skipped_bad_plan")

    def _counts():
        return [int(store.get(c) or 0) for c in counters]
    before = _counts()
    added = record(sig, store, now_ts)
    if added or _counts() != before:
        save(store, path)
    if added:
        _ledger("alert", book, store["open"].get(key_of(sig)) or {},
                LEDGER_ALERT_FIELDS)
    return added


# ── the read ─────────────────────────────────────────────────────────────────
SEGMENT_ZH = {"all": "全部", "blue": "上方無壓", "ceiling": "上方有壓"}


def stats(store: dict = None, segment: str = "all") -> dict:
    """The RECORD — from the unpruned tally, not the trimmed `closed` list."""
    return S4O.stats(store if store is not None else load(), segment)


def lifetime_n(store: dict = None) -> int:
    """How many trades the record actually rests on. The card shows this next
    to the recent feed so a 400-row window is never read as the sample."""
    store = load() if store is None else store
    return int(((store.get("tally") or {}).get("all") or {}).get("n") or 0)


def basis(plan_desc: dict = None) -> dict:
    """Everything standing between this record and a live account.

    Published on the card, not left in a docstring: the owner's question is
    "will real money give me this number", and a number without its
    assumptions cannot answer it. Each book states its OWN rules — the flip's
    stop is structural (below the zone that defines the setup), which is a
    different thing from the ATR bracket the observe-only books use, and
    copying that text here would be a lie that looked like documentation.
    """
    import trade_costs
    out = {
        # The price a follower could get: the market when the alert went out
        # (strategy4_outcomes.at_fire). It used to be the signal bar's close,
        # a median 222 s before anyone was told — ~0.1R/trade optimistic.
        "entry": S4O.FIRE_ENTRY_ZH,
        "sl": "翻轉區下緣再往下 0.15%（結構性停損，不是固定百分比）",
        "tp": "訊號價 + 停損距離 × 2（價位固定；R 從發出價重算，所以不一定是 2）",
        "cap": f"最多同時 {MAX_CONCURRENT} 筆（滿了就跳過並計數）",
        "tie": "同一根 K 同時碰到停損和停利 → 算停損",
        "hold": f"{TRACK_HOURS:.0f} 小時內沒觸發就用最後收盤價結算",
        "costs": trade_costs.describe(),
        "not_modelled": trade_costs.funding_note("flip"),
    }
    out.update(plan_desc or {})
    return out


def web_view(store: dict = None, limit: int = 20) -> dict:
    """Everything the dashboard card needs."""
    import breakout_flip as B
    store = load() if store is None else store
    # NAMED for what it is. `closed` is pruned to KEEP_CLOSED, which at this
    # book's fire rate (~140/day) is a rolling FOUR DAYS — and a four-day
    # window of this strategy has read -0.180R and +0.686R within two days of
    # each other, each with an interval excluding zero. Anyone who computes an
    # expectancy from this list is measuring a week's weather. `stats` reads
    # the unpruned tally and is the record; this is a recent-activity feed.
    closed = sorted(store.get("closed") or [],
                    key=lambda c: c.get("exit_ts") or 0, reverse=True)
    segs = [s for s in ("all", "blue", "ceiling")
            if (store.get("tally") or {}).get(s)]
    # One row per SYMBOL. The previous client-side dedupe keyed on
    # `symbol:bar_ts`, which is unique per flip — so the same coin flipping
    # again produced a second key and rendered twice. Live it was GENIUS×6,
    # BLESS×6, AWE×5. Keying on the symbol is the only thing that fixes it,
    # and doing it here means /market and the dashboard cannot disagree.
    def _one_per_symbol(rows):
        seen, out = set(), []
        for r in sorted(rows or [], key=lambda x: -(x.get("fired_ts") or 0)):
            sym = r.get("symbol")
            if sym and sym not in seen:
                seen.add(sym)
                out.append(r)
        return out

    open_rows = _one_per_symbol((store.get("open") or {}).values())
    open_syms = {r.get("symbol") for r in open_rows}
    # A symbol that is still OPEN must not also appear from `recent` — it is
    # one position, not two.
    recent_rows = [r for r in _one_per_symbol(store.get("recent"))
                   if r.get("symbol") not in open_syms]
    # `recent` is a copy of each row AS IT WAS RECORDED. It never learns how
    # the trade ended, so every card built from it was drawn as a live setup:
    # measured 2026-09-13, all 20 recent zone cards were trades the book had
    # already closed — 19 stopped out, one at target, up to 26 hours old —
    # and each carried a verdict computed from TODAY's price (「仍有空間」 on a
    # trade that hit its stop at 4am). The outcome is joined here, from the
    # same book, so a card can only call a trade live if the book does.
    by_key = {c.get("key"): c for c in (store.get("closed") or [])}
    open_keys = set((store.get("open") or {}).keys())
    joined = []
    for r in recent_rows:
        c = by_key.get(r.get("key"))
        if c is not None:
            r = {**r, "state": "closed",
                 **{k: c.get(k) for k in ("outcome", "r", "r_gross", "exit_ts",
                                          "exit_price", "mfe", "mae", "bars")}}
        elif r.get("key") in open_keys:
            r = {**r, "state": "open"}
        else:
            # Neither open nor in the (pruned) closed window. NOT "open": a
            # row we cannot place must not be drawn as a live trade.
            r = {**r, "state": "unknown"}
        joined.append(r)
    recent_rows = joined
    open_rows = [{**r, "state": "open"} for r in open_rows]
    return {
        "recent": recent_rows[:limit],
        "open": open_rows,
        # Recent activity, NOT the sample the stats rest on. Both counts are
        # shipped so a card cannot show "30 closed" beside an expectancy built
        # from 766 and let the reader join them.
        "closed": closed[:30],
        "closed_is_window": True,
        "window_n": len(store.get("closed") or []),
        "lifetime_n": lifetime_n(store),
        # What the numbers above already have taken out of them, and what they
        # had to decline. Both stated so the page cannot be read as a
        # frictionless, unlimited-capital result.
        "costs": __import__("trade_costs").describe(),
        "basis": basis(),
        "max_concurrent": MAX_CONCURRENT,
        "skipped_no_slot": int(store.get("skipped_no_slot") or 0),
        # Already through the stop or the target when the alert went out — a
        # signal nobody could follow. Counted since FIRE_SINCE only.
        "skipped_at_fire": int(store.get("skipped_at_fire") or 0),
        "skipped_at_fire_by": store.get("skipped_at_fire_by") or {},
        "fire_since": S4O.FIRE_SINCE,
        "stats": {s: stats(store, s) for s in segs},
        "segment_zh": SEGMENT_ZH,
        "track_hours": TRACK_HOURS,
        # The backtest is shown next to the live record on purpose: it is the
        # claim being tested, and a live sample of 12 next to a hidden 163
        # invites reading the small number as the answer.
        "measured": B.MEASURED,
        # The Telegram alert carries the out-of-sample re-measurement and the
        # ⭐ tier; the page carried only the original 163-trade backtest, so the
        # two disagreed about what has been measured. Same module, same numbers,
        # both surfaces.
        "measured_oos": B.MEASURED_OOS,
        "measured_seq": B.MEASURED_SEQ,
    }
