"""
⚠️ THE NAME IS HISTORICAL. S4 was deleted 2026-08-26; this module stayed
because settle() is the SHARED outcome engine — flip_outcomes,
vegas_outcomes, zone_outcomes, vegas_reclaim, breakout_flip and
trade_log all settle through it. Renaming it would touch eight modules
for no behaviour change, so it keeps the name and carries this note.
Did the S4 setup work? — outcome tracking for the alert-only radar.

S4 fires alerts and never places an order, which makes it the one strategy here
whose record has to be kept deliberately: there are no exchange fills to
reconcile against later. Until now nothing was kept at all — strategy4_signals
.json is OVERWRITTEN by every scan, so the moment a setup stopped qualifying,
the fact that it ever fired was gone. The module docstring in strategy4.py
promises "the scan records every signal it fires so that test has data to work
with when the time comes". It did not. This is that record.

WHAT IS TRACKED
Only signals that were ALERTED, not every signal every scan produced. A setup
that stays valid for two hours reappears in eight consecutive scans; counting
it eight times would inflate n eightfold and make every statistic meaningless.
strategy4.due_signals already applies the alert cooldown, so it is the honest
unit: one entry per thing you were actually told about.

THE SAME-CANDLE TIE GOES TO THE STOP
A 15m candle whose range spans both the stop and the target says nothing about
which was touched first. Assuming the target would be flattering and unfalsifi-
able — the reading that makes the strategy look best is exactly the one the
data cannot support. So the stop wins every tie, the same convention
signal_outcomes._step already uses. Real results can only be better than what
this reports, never worse, which is the direction an honest bias should point.

EXPIRED TRADES ARE MARKED TO MARKET, NOT SCORED ZERO
A setup that neither stopped out nor hit target inside the window is closed at
the last close and scored in R. Calling it 0R would quietly flatter anything
that dawdles, and dropping it would be worse still: it would delete precisely
the trades that went nowhere, which is survivorship bias applied to your own
record.

EXACT CONFIDENCE INTERVALS, UNLIKE THE S2 TALLY
/reality has to fall back on a lower-bound interval because signal_outcomes'
lifetime totals never stored a sum of squares and the per-trade R values are
long pruned. This starts clean, so it stores sumsq from the first trade and
reality.ci() can compute the real thing. Same reader, better data.
"""
import atomic_io
import json
import os
import time

TZ_NAME = os.getenv("TZ_DISPLAY", "Asia/Taipei")
STORE_FILE = os.path.join(os.path.dirname(__file__), "strategy4_outcomes.json")

# How long a setup gets to resolve before it is marked to market. 48h at 15m is
# 192 bars — the same window signal_outcomes uses, so the two records are
# comparable rather than accidentally different.
TRACK_HOURS = float(os.getenv("S4_TRACK_HOURS", "48"))
# Read from strategy4 rather than restated, so the page can never advertise a
# floor the scanner is not using.
MIN_STOP_PCT_DISPLAY = float(os.getenv("S4_MIN_STOP_PCT", "1.0"))
# Raised 6→12 on 2026-08-12. The scan that calls this already fetches candles
# for ~140 symbols on the same tick, so a dozen more is not what threatens the
# rate limit — but a cap of 6 was small enough to be smaller than the open book,
# which is what broke the record (see evaluate_open).
# The bar size every book here settles on. Was strategy4.TIMEFRAME;
# owned locally now that the engine outlives that strategy.
TIMEFRAME = os.getenv("OUTCOMES_TIMEFRAME", "15m")
MAX_EVAL_PER_TICK = int(os.getenv("S4_EVAL_PER_TICK", "12"))
KEEP_CLOSED = int(os.getenv("S4_KEEP_CLOSED", "400"))
PACE_SEC = float(os.getenv("S4_PACE_SEC", "0.25"))

OUTCOMES = ("tp", "sl", "expired")

# Tally keys. Segments partition the universe, sides partition the direction,
# and the two are tallied independently rather than crossed — a 2×2 grid of
# n≈7 buckets would be four numbers none of which can say anything.
#
# The side split exists because strategy4's own docstring says the short side
# has NOTHING measured behind it, and it was switched on 2026-08-11. Pooling
# both sides into one expectancy is precisely how an unmeasured half hides
# inside a measured one. Prefixed so a side can never collide with a segment.
SIDE_KEYS = ("side:long", "side:short")


def _side_key(side: str) -> str:
    return "side:short" if side == "short" else "side:long"


# ── store ────────────────────────────────────────────────────────────────────
def _blank() -> dict:
    return {"open": {}, "closed": [], "tally": {}}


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
    """One tracked trade. bar_ts (not wall-clock) so a re-run of the same bar
    cannot create a second copy of the same signal."""
    return f"{sig.get('symbol')}:{int(sig.get('bar_ts') or 0)}"


# ── recording ────────────────────────────────────────────────────────────────
def record(signals: list, store: dict = None, now_ts: float = None) -> int:
    """Add alerted signals to the open book. Returns how many were new."""
    store = load() if store is None else store
    now_ts = now_ts if now_ts is not None else time.time()
    added = 0
    for s in signals or []:
        plan = s.get("plan") or {}
        entry, sl, tp = plan.get("entry"), plan.get("sl"), plan.get("tp")
        side = s.get("side") or plan.get("side") or "long"
        if not entry or not sl or not tp:
            continue                       # unusable plan — nothing to score
        # The geometry test has to follow the side. Left as the long-only form
        # (sl < entry < tp) every short would have been silently dropped here
        # and the book would have shown shorts firing but never being scored.
        ok = (sl < entry < tp) if side == "long" else (tp < entry < sl)
        if not ok:
            continue
        k = key_of(s)
        if k in store["open"] or any(c.get("key") == k for c in store["closed"]):
            continue
        store["open"][k] = {
            "key": k, "symbol": s.get("symbol"), "base": s.get("base"),
            "segment": s.get("segment"), "entry": entry, "sl": sl, "tp": tp,
            "side": side,
            "rr": plan.get("rr"), "stop_pct": plan.get("stop_pct"),
            "quality": s.get("quality"), "score": s.get("score"),
            "div_sources": s.get("div_sources") or [],
            # Recorded, never acted on — see strategy4.cvd_flow(). {} means the
            # series was too short to read, which is not the same as flat.
            "cvd": s.get("cvd") or {},
            "bar_ts": s.get("bar_ts"), "fired_ts": now_ts,
            # Qualified on every gate, then declined by the fee floor. Scored
            # exactly like a live trade and tallied apart, so raising
            # S4_MIN_STOP_PCT stays answerable instead of becoming folklore.
            "shadow": bool(s.get("shadow")),
        }
        added += 1
    return added


# ── the follower's plan ──────────────────────────────────────────────────────
# From this date the flip and zone books enter at the alert-time price. Older
# rows keep the candle-close entry they were recorded with (entry_basis None),
# so the lifetime tally mixes the two until they age out — the page says so.
FIRE_SINCE = "2026-09-28"
FIRE_ENTRY_ZH = (f"發出警報那一刻的價格（{FIRE_SINCE} 起；之前的紀錄用訊號那根 K 的收盤價，"
                 "平均樂觀約 0.1R）。發出時已失效的訊號（已過停損／停利，或停損距離不符規則）"
                 "不發警報、不計分，只計數")


def at_fire(plan: dict, fire_px, side: str = None,
            stop_bounds: tuple = None) -> tuple:
    """The trade someone following the alert actually gets: entered at the
    price when the alert was PUBLISHED, with the plan's own stop and target.

    Owner, 2026-09-28: "all data make sure is correct that if I follow the
    signal and will get the same result". A plan's `entry` is the close of the
    candle the detector read, and the S2 sweep publishes a median 222 s later.
    Every tick in that gap was booked as if someone already held the trade —
    measured +0.098R/trade optimistic on 1m candles (2026-08) and left as "a
    different strategy". It is the strategy the owner follows.

    The LEVELS stay where the structure put them. What moves is the entry, so
    the risk, the stop % the cost model charges on, and the R:R are recomputed
    from it. Returns (plan, void):
      void None            the follower's plan (entry_basis "fire_px"), or the
                           plan untouched and labelled "signal_close" when no
                           usable fire price exists. Nothing is guessed.
      void "past_stop"     price was already through a level when the alert
      void "past_target"   went out. There is no trade to follow, so the book
                           COUNTS it and scores nothing.
      void "stop_range"    `stop_bounds` = the detector's own (min %, max %)
                           stop rule, applied to the stop a follower actually
                           has. Measured on the first 25 live zone alerts
                           (2026-09-28): re-priced, 4 fell under zones' 0.5%
                           floor — a rule the plan itself never breaks — and
                           paid 1.21R each in costs. The strategy refuses those
                           trades, so the alert and the book refuse them too.
    """
    plan = dict(plan or {})
    entry, sl, tp = plan.get("entry"), plan.get("sl"), plan.get("tp")
    side = side or plan.get("side") or "long"
    try:
        fp = float(fire_px)
    except (TypeError, ValueError):
        fp = 0.0
    if not (fp > 0 and entry and sl and tp):
        return {**plan, "entry_basis": "signal_close"}, None
    is_long = side != "short"
    if (fp <= sl) if is_long else (fp >= sl):
        return plan, "past_stop"
    if (fp >= tp) if is_long else (fp <= tp):
        return plan, "past_target"
    risk = (fp - sl) if is_long else (sl - fp)
    reward = (tp - fp) if is_long else (fp - tp)
    if stop_bounds:
        lo, hi = stop_bounds
        pct = risk / fp * 100
        if (lo is not None and pct < lo) or (hi is not None and pct > hi):
            return plan, "stop_range"
    return {**plan, "entry": fp, "plan_entry": entry,
            "stop_pct": round(risk / fp * 100, 3),
            "rr": round(reward / risk, 2),
            "entry_basis": "fire_px"}, None


# ── settlement (pure — this is the part worth testing) ──────────────────────
def settle(trade: dict, candles: list, now_ts: float = None,
           track_hours: float = TRACK_HOURS,
           not_before_ms: int = None) -> dict:
    """Walk the candles AFTER the signal bar and decide what happened.

    Returns {} while the trade is still live and undecided, otherwise the
    closing fields. Handles BOTH sides.

    Order inside a candle is deliberate and pessimistic: the stop is checked
    before the target, so a candle spanning both is scored as a loss. A 15m
    range cannot tell you which came first, and the alternative assumption
    flatters the strategy in a way no future data could ever correct.

    Everything directional below is expressed in R FROM THE TRADE'S SIDE, so a
    short that falls to its target scores +2R exactly as a long that rises to
    its own. Scoring shorts on the long formulae would not merely be wrong, it
    would be wrong in the flattering direction on losses and the punishing one
    on wins — the stop sits ABOVE entry on a short, so `low <= sl` would have
    fired on the first candle of every short ever recorded.
    """
    entry, sl, tp = trade.get("entry"), trade.get("sl"), trade.get("tp")
    if not entry or not sl or not tp:
        return {}
    side = trade.get("side") or "long"
    is_long = side == "long"
    risk = (entry - sl) if is_long else (sl - entry)
    if risk <= 0:
        return {}
    bar_ts = int(trade.get("bar_ts") or 0)
    now_ts = now_ts if now_ts is not None else time.time()

    # Strictly AFTER the signal bar: the setup is read at that bar's close, so
    # its own high and low already happened and cannot fill anything.
    #
    # `not_before_ms` is the second half of that idea and it was missing. The
    # scanner does not record a signal at the bar's close — it records it a
    # MEDIAN 222 SECONDS LATER, a quarter of the way into the next bar. That
    # bar was therefore already in progress when the trade came into
    # existence, and scoring a fill inside it credits or debits price action
    # from before there was a position.
    #
    # Live, that was not a rounding error: 22 of 157 settled trades exited on
    # a bar that opened before their own signal was recorded, ALL 22 were
    # losses, and they carried 99% of the book's negative R. Passing the
    # moment the trade became real drops them.
    #
    # Conservative in both directions — a win inside that bar is discarded
    # too. 15m candles cannot say when inside a bar a level was touched, and
    # the alternative is to guess.
    after = [c for c in (candles or []) if int(c[0]) > bar_ts]
    if not_before_ms:
        after = [c for c in after if int(c[0]) >= int(not_before_ms)]

    mae = mfe = 0.0
    for c in after:
        high, low = float(c[2]), float(c[3])
        # Adverse excursion is the move against the trade, favourable the move
        # with it — which extreme of the candle supplies each one flips by side.
        adverse = (low - entry) / risk if is_long else (entry - high) / risk
        favour = (high - entry) / risk if is_long else (entry - low) / risk
        mae = min(mae, adverse)
        mfe = max(mfe, favour)
        hit_sl = low <= sl if is_long else high >= sl
        hit_tp = high >= tp if is_long else low <= tp
        if hit_sl:                                      # stop first, always
            return _close(trade, "sl", -1.0, c[0], mae, mfe, after, sl)
        if hit_tp:
            r = (tp - entry) / risk if is_long else (entry - tp) / risk
            return _close(trade, "tp", r, c[0], mae, mfe, after, tp)

    age_h = (now_ts - (bar_ts / 1000.0)) / 3600.0
    if age_h >= track_hours:
        last = float(after[-1][4]) if after else entry
        r = (last - entry) / risk if is_long else (entry - last) / risk
        return _close(trade, "expired", r,
                      after[-1][0] if after else bar_ts, mae, mfe, after, last)
    return {}                                            # still live


def _close(trade, outcome, r, exit_ms, mae, mfe, after,
           exit_price=None) -> dict:
    """`r` is the NET result — fees and slippage already taken out.

    The headline field carries the number you would actually have, because
    that is the one every page, tally and Telegram card reads. The gross
    figure is kept beside it so the two can always be compared, and because
    "what did the shape do" and "what would you have kept" are different
    questions that were previously answered by the same number.
    """
    import trade_costs
    gross = round(float(r), 4)
    net, cost = trade_costs.net_r(gross, trade.get("stop_pct"))
    return {**trade, "outcome": outcome, "r": net, "r_gross": gross,
            "cost_r": cost,
            # The price the trade is scored as leaving at. Recorded so a row
            # can be RECONSTRUCTED — entry, stop, target, exit and the two
            # timestamps are then everything needed to replay it against the
            # exchange's own candles and check this book is telling the truth.
            #
            # It is the LEVEL, not a fill: a stop is scored at the stop price
            # and a target at the target price. Real money does not get that,
            # which is exactly what cost_r above is charging for — and having
            # both numbers in the row is what makes that assumption auditable
            # rather than buried.
            "exit_price": (round(float(exit_price), 10)
                           if exit_price is not None else None),
            "exit_ts": exit_ms / 1000.0, "bars": len(after),
            "mae": round(mae, 3), "mfe": round(mfe, 3)}


# ── tally ────────────────────────────────────────────────────────────────────
def _bucket() -> dict:
    return {"n": 0, "sum": 0.0, "sumsq": 0.0, "sumsq_n": 0,
            "wins": 0, "gain": 0.0, "loss": 0.0,
            "tp": 0, "sl": 0, "expired": 0}


def accumulate(store: dict, closed: dict) -> None:
    """Roll one settled trade into the lifetime tally.

    Separate from the `closed` list on purpose: that list is pruned to
    KEEP_CLOSED, and a strategy whose long-run expectancy vanishes with its
    oldest records has no long-run expectancy. sumsq is recorded from the very
    first trade so the intervals can be exact — the hole /reality had to work
    around for S2.
    """
    r = closed.get("r")
    if not isinstance(r, (int, float)):
        return
    seg = closed.get("segment") or "?"
    # Missing side means a row recorded before the short side existed, which
    # settle() scored on the long formulae — so long is what it actually is,
    # not a guess. Both must default identically or the record would disagree
    # with the maths that produced it.
    side = _side_key(closed.get("side") or "long")
    # A shadow trade was never alerted and never taken, so it must NOT enter
    # "all" — that is the live track record and mixing declined trades into it
    # would describe a strategy nobody ran. It gets its own buckets, which is
    # the whole point: shadow_all vs all is the verdict on the fee floor.
    if closed.get("shadow"):
        names = ("shadow_all", f"shadow_{seg}", f"shadow_{side}")
    else:
        names = ("all", seg, side)
    # The ⭐ cut, in the UNPRUNED tally. Recording full_setup on the row was
    # only half the fix: `closed` is trimmed to KEEP_CLOSED, so at the flip
    # book's own rate that record covers about a month and then rolls over —
    # the question it was stored to answer would go unanswerable again, just
    # more slowly. None means "never evaluated" and deliberately buckets to
    # neither side; a row that was never asked is not a plain row.
    star = closed.get("full_setup")
    if star is not None:
        names = (*names, "star" if star else "plain")
    # The zone book's two cuts. Its replay said with-trend +0.175R against
    # -0.032R and the 5m agreement was recorded on every row precisely so
    # the forward record could price it — but a row-level flag in a list
    # pruned to KEEP_CLOSED is a record that expires. Bucketed here, in the
    # lifetime tally, so the live split can actually answer the replay.
    # None means the question was never asked (every flip row) and buckets
    # to neither side.
    wt = closed.get("with_trend")
    if wt is not None:
        names = (*names, "trend:with" if wt else "trend:against")
    tf5 = closed.get("tf5")
    if tf5 in ("agree", "no"):
        names = (*names, f"tf5:{tf5}")
    for name in names:
        b = store.setdefault("tally", {}).setdefault(name, _bucket())
        for k, v in _bucket().items():                 # heal older shapes
            b.setdefault(k, v)
        b["n"] += 1
        b["sum"] = round(b["sum"] + r, 4)
        b["sumsq"] = round(b["sumsq"] + r * r, 4)
        b["sumsq_n"] += 1
        if r > 0:
            b["wins"] += 1
            b["gain"] = round(b["gain"] + r, 4)
        else:
            b["loss"] = round(b["loss"] - r, 4)
        oc = closed.get("outcome")
        if oc in OUTCOMES:
            b[oc] = b.get(oc, 0) + 1


# ── the network step ─────────────────────────────────────────────────────────
def _candles(client, symbol, since_ms, timeframe, need):
    return client.fetch_ohlcv(symbol, timeframe, since_ms, need)


def evaluate_open(client=None, store: dict = None, now_ts: float = None,
                  max_eval: int = None) -> dict:
    """Fetch candles for open trades and settle what has resolved.

    LEAST-RECENTLY-CHECKED FIRST, not oldest-first. That ordering is the whole
    point of this function's correctness, and getting it wrong is not a delay,
    it is a wrong record. Sorted by signal age with a per-tick cap, the first
    `max_eval` trades are the SAME trades on every tick: nothing after position
    `max_eval` is ever looked at until something ahead of it closes. On
    2026-08-12 that left 0G showing as live on /s4 five hours after it had
    stopped out, queued behind six older trades, and it would have stayed there
    until the oldest of them expired 31 hours later.

    Rotating on `checked_ts` bounds the staleness of every row instead: with n
    open and a cap of k, each trade is re-checked at least every ceil(n/k)
    ticks, whatever else is in the book. Trades that error out are stamped too
    — a delisted symbol that can never be fetched must lose its turn like any
    other, or it re-acquires the head of the queue forever and starves the book
    exactly the way the old ordering did.
    """
    store = load() if store is None else store
    now_ts = now_ts if now_ts is not None else time.time()
    max_eval = MAX_EVAL_PER_TICK if max_eval is None else max_eval
    if client is None:
        # was strategy4._client() until S4 was deleted 2026-08-26. This engine
        # is shared by six books; borrowing the exchange handle from one
        # strategy is what tied it to that strategy's lifetime.
        import strategy3_exec as _X
        client = _X.client()
    ex = client

    pending = sorted(store["open"].values(),
                     key=lambda t: (t.get("checked_ts") or 0, t.get("bar_ts") or 0))
    done = {"settled": 0, "still_open": 0, "errors": 0}
    for trade in pending[:max_eval]:
        bar_ms = int(trade.get("bar_ts") or 0)
        need = int(TRACK_HOURS * 60 / 15) + 5
        trade["checked_ts"] = now_ts       # stamped before the call can fail
        try:
            candles = _candles(ex, trade["symbol"], bar_ms, TIMEFRAME, need)
        except Exception:  # noqa: BLE001 — a dead symbol must not stall the book
            done["errors"] += 1
            continue
        finally:
            # Pacing belongs to the FETCH, not to the settlement: the request is
            # what costs rate limit, and it was charged whether or not the trade
            # happened to resolve. Behind the old placement a book of live
            # trades made every one of its calls back to back.
            time.sleep(PACE_SEC)
        closed = settle(trade, candles, now_ts)
        if not closed:
            done["still_open"] += 1
            continue
        store["open"].pop(trade["key"], None)
        store["closed"].append(closed)
        accumulate(store, closed)
        done["settled"] += 1

    if len(store["closed"]) > KEEP_CLOSED:
        store["closed"] = store["closed"][-KEEP_CLOSED:]
    return done


def backfill_sides(store: dict) -> bool:
    """One-time: build the side buckets from trades settled before they existed.

    Only safe while the `closed` list is still the COMPLETE history, which is
    what the length check tests. `closed` is pruned to KEEP_CLOSED and the
    tally deliberately is not, so once anything has been dropped the list can
    no longer reproduce the totals — replaying it then would silently invent a
    record shorter than the real one. In that case the split simply starts
    from today and says so by being smaller than `all`, which is honest;
    a fabricated backfill would not be.
    """
    tally = store.setdefault("tally", {})
    if any(k in tally for k in SIDE_KEYS) or store.get("side_backfill"):
        return False
    closed = store.get("closed") or []
    total = (tally.get("all") or {}).get("n", 0)
    if total and len(closed) != total:
        store["side_backfill"] = "skipped: closed list is already pruned"
        return False
    for c in closed:
        r = c.get("r")
        if not isinstance(r, (int, float)):
            continue
        b = tally.setdefault(_side_key(c.get("side") or "long"), _bucket())
        b["n"] += 1
        b["sum"] = round(b["sum"] + r, 4)
        b["sumsq"] = round(b["sumsq"] + r * r, 4)
        b["sumsq_n"] += 1
        if r > 0:
            b["wins"] += 1
            b["gain"] = round(b["gain"] + r, 4)
        else:
            b["loss"] = round(b["loss"] - r, 4)
        if c.get("outcome") in OUTCOMES:
            b[c["outcome"]] += 1
    store["side_backfill"] = f"rebuilt from {len(closed)} settled trades"
    return True


def tick(client=None, signals: list = None, now_ts: float = None) -> dict:
    """One maintenance pass: record what just fired, settle what has resolved."""
    store = load()
    backfill_sides(store)
    added = record(signals or [], store, now_ts)
    done = evaluate_open(client, store, now_ts)
    save(store)
    return {"recorded": added, **done, "open": len(store["open"]),
            "closed": len(store["closed"])}


# ── the read ─────────────────────────────────────────────────────────────────
# /s4 is a Chinese page; reality.verdict() writes English for /reality. Keyed on
# the short tag rather than the sentence, so a reworded verdict cannot silently
# fall back to English here.
VERDICT_ZH = {
    "too few": "樣本太少，還不能下任何結論",
    "no edge": "沒有可測量的優勢 —— 信賴區間仍然包含 0",
    "negative": "負期望值，而且區間不含 0",
    "probably negative": "目前為止是賠錢的，但樣本還不足以確定",
    "positive": "正期望值，而且區間不含 0",
    "probably positive": "目前為止是賺錢的，但還沒得到證實",
}


def stats(store: dict = None, segment: str = "all") -> dict:
    """Scoreboard for one segment, using /reality's interval maths so the two
    pages hedge their claims identically.

    One real difference: this tally has recorded sumsq since its first trade,
    so reality.ci() returns an EXACT interval here rather than the lower bound
    it must fall back to for S2's older totals.
    """
    import reality
    store = load() if store is None else store
    b = (store.get("tally") or {}).get(segment) or {}
    row = reality.row(b, segment, {segment: (segment, segment)})
    row.update({k: b.get(k, 0) for k in OUTCOMES})
    tp, sl = b.get("tp", 0), b.get("sl", 0)
    # Expired trades are excluded on purpose: they never hit either level, so
    # counting them as misses would answer a different question than "when it
    # resolved, which way did it resolve".
    row["hit_rate"] = 100.0 * tp / (tp + sl) if (tp + sl) else None
    row["verdict_zh"] = VERDICT_ZH.get(row.get("tag"), row.get("verdict") or "")
    # The same verdict in two words, both languages, attached HERE so every
    # consumer of a row gets the sentence and its short form together and
    # cannot end up showing one without the other. See reality.short_words —
    # the compact header chip on the engine panels reads these.
    row["short_zh"], row["short_en"] = reality.short_words(row.get("tag"))
    return row


def web_view(store: dict = None) -> dict:
    """Everything /s4 needs to show the record."""
    store = load() if store is None else store
    closed = sorted(store.get("closed") or [],
                    key=lambda c: c.get("exit_ts") or 0, reverse=True)
    segs = [s for s in ("all", "crypto", "tradfi") + SIDE_KEYS
            if (store.get("tally") or {}).get(s)]
    # SHADOWS ARE NOT SETUPS. They are trades the fee floor DECLINED — never
    # alerted, never ordered — and they were rendering on /s4 beside real ones
    # with nothing to tell them apart. TRUMP showed there with entry/SL/TP and
    # a "8 分鐘前" stamp while Telegram stayed silent and Bybit did nothing,
    # which reads as three broken systems instead of one working rule.
    # Split out, so the page can show the record without pretending it is a
    # list of things you could have taken.
    all_open = list((store.get("open") or {}).values())
    live_open = [t for t in all_open if not t.get("shadow")]
    shadow_open = [t for t in all_open if t.get("shadow")]
    by_ts = lambda rows: sorted(rows, key=lambda t: t.get("fired_ts") or 0,
                                reverse=True)
    return {
        "tracked": len(live_open) + len([c for c in closed if not c.get("shadow")]),
        "open": by_ts(live_open),
        "shadow_open": by_ts(shadow_open),
        "shadow_note": (f"低於 {MIN_STOP_PCT_DISPLAY:.1f}% 手續費地板，"
                        f"只記錄不通知、不下單 —— 用來驗證這條地板是不是對的"),
        "closed": [c for c in closed if not c.get("shadow")][:60],
        "shadow_closed": [c for c in closed if c.get("shadow")][:30],
        "stats": {s: stats(store, s) for s in segs},
        "track_hours": TRACK_HOURS,
        "tie_rule": "a candle spanning both stop and target is scored as a stop",
    }
