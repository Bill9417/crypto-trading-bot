"""
📒 The trade log — every signal, uncapped, and the variants replayed over it.

Asked for 2026-08-22: a page listing every trade, in two versions —
  TYPE 1  exactly what is recorded now: take them as they come
  TYPE 2  the same, except SKIP a setup with resistance overhead (上方有壓)
and keep a full log for both.

WHY TYPE 2 IS NOT A FILTER ON TYPE 1'S LOG, which is the whole design problem:

A book that holds 8 positions at once DECLINES what fires while it is full.
The flip book has declined 824 signals against 82 taken — 91% of everything it
saw. So dropping the 上方有壓 rows from that log does not give you Type 2. It
gives you Type 1 minus some trades, which is a different and much worse thing:
in reality, skipping a ceiling setup FREES A SLOT, and a later setup that
Type 1 had to decline gets taken instead. The two variants hold genuinely
different portfolios, and neither is a subset of the other.

The only way to compute both honestly is to record EVERY signal's outcome with
no cap, and apply each variant's filter and capacity at READ time. That is what
this module is: an uncapped log, plus a replay that walks it in fire order and
decides what each rule-set would actually have held.

WHAT THIS CANNOT RECOVER. The 824 already declined were never settled, so their
outcomes do not exist and no amount of arithmetic invents them. The log starts
from the moment it is switched on, and every variant computed here is honest
only about signals recorded after that point. `since` is reported on the page
for exactly this reason.
"""
import json
import os
import time

import btc_context as BTC

STORE_FILE = os.path.join(os.path.dirname(__file__), "trade_log.json")

# The uncapped log is the point, so it is only pruned when it would grow
# unreasonably — and it prunes the OLDEST settled rows, never the open ones.
KEEP = int(os.getenv("TRADELOG_KEEP", "4000"))
# Sized to the OPEN BOOK, not to a habit. Uncapping the log took the book from
# 8 open rows to 237 and this stayed at 14, so a full pass needed 17 ticks —
# about 90 minutes — and the page showed 持倉 for trades that had closed. The
# same shape as the threshold that outgrew a fetch literal and cost three days
# of silent zero signals.
MAX_EVAL_PER_TICK = int(os.getenv("TRADELOG_EVAL_PER_TICK", "60"))
PACE_SEC = float(os.getenv("TRADELOG_PACE_SEC", "0.2"))
TRACK_HOURS = float(os.getenv("TRADELOG_TRACK_HOURS", "48"))
TIMEFRAME = "15m"

# Default capacity for a replay. Same 8 the live books use — the number a 25
# USDT account could plausibly carry — and overridable per variant.
# NO CAP by default (0 disables it), changed 2026-08-23. "全部進場" that
# declined 10 signals for want of a slot was not taking everything, which is
# the one thing its name promises.
#
# The deeper reason is that a cap made the four rule-sets differ in TWO ways
# at once — the filter AND which trades the book happened to have room for —
# so a difference between two cards could not be attributed to the rule. What
# is measured here is the rule's per-trade expectancy; how many you can hold
# at once is a separate question, and it is reported below rather than baked
# into the answer.
MAX_CONCURRENT = int(os.getenv("TRADELOG_MAX_CONCURRENT", "0"))
# Not a filter — a yardstick. Every variant also reports how many of its own
# trades a book this size would have had to decline, so removing the cap does
# not quietly remove the fact that capacity is real.
REFERENCE_CAP = int(os.getenv("TRADELOG_REFERENCE_CAP", "8"))
# The stop-distance band Type 3 keeps. Deliberately read from strategy4's
# long-standing gate rather than re-derived here, so it cannot be quietly
# retuned to whatever this log's winners happen to have.
STOP_MIN_PCT = float(os.getenv("TRADELOG_STOP_MIN_PCT", "1.0"))
STOP_MAX_PCT = float(os.getenv("TRADELOG_STOP_MAX_PCT", "4.0"))


def _blank() -> dict:
    return {"rows": [], "since": None}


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
    tmp = f"{p}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(store, f, ensure_ascii=False)
        os.replace(tmp, p)
    except Exception as exc:  # noqa: BLE001 — a log must not break the sweep
        print(f"[tradelog] save failed: {exc}")
        try:
            os.remove(tmp)
        except OSError:
            pass


def key_of(sig: dict, source: str = "") -> str:
    """bar_ts, not wall-clock: re-reading the same closed bar must not create a
    second copy of the same signal.

    THE SOURCE IS PART OF THE KEY, and leaving it out cost a real trade. The
    Binance sweep and the Bybit sweep both watch GRASS, and on 2026-08-24 both
    fired on the bar at 16:00. The Binance one recorded first, so the Bybit
    one collided and note() returned False — while the EXECUTOR, which does
    not consult the log, went ahead and opened the position. It stopped out
    for -1.46 USDT and the book had no row for it at all.

    Two detectors on two exchanges reading the same bar are two observations,
    not a duplicate. Only a re-read of the SAME sweep is.
    """
    base = f"{sig.get('symbol')}:{int(sig.get('ts') or sig.get('bar_ts') or 0)}"
    return f"{base}:{source}" if source else base


def record(sig: dict, source: str, store: dict = None,
           now_ts: float = None, path: str = None) -> bool:
    """Log one signal. NO capacity check — that is the point.

    Every field a row needs to be replayed later is copied in now: the plan
    (entry/sl/tp), the timestamps, and whatever the variant filters key on
    (`segment` for the ceiling rule). A field not stored here cannot be
    filtered on later, and back-filling it is impossible once the bar is gone.
    """
    store = load(path) if store is None else store
    now_ts = now_ts if now_ts is not None else time.time()
    pl = sig.get("plan") or {}
    entry, sl, tp = pl.get("entry"), pl.get("sl"), pl.get("tp")
    if not entry or not sl or not tp:
        return False
    k = key_of(sig, source)
    if any(r.get("key") == k for r in store["rows"]):
        return False
    store["rows"].append({
        "key": k, "source": source,
        "symbol": sig.get("symbol"), "base": sig.get("base"),
        "side": pl.get("side") or sig.get("side") or "long",
        "entry": entry, "sl": sl, "tp": tp,
        "stop_pct": pl.get("stop_pct"), "rr": pl.get("rr"),
        # What the variants key on. blue_sky is the flip's own reading of
        # whether anything sits overhead; room_pct is how far away it is.
        "blue_sky": sig.get("blue_sky"),
        "room_pct": sig.get("room_pct"),
        # 'above' | 'inside' | 'below' the EMA144/169 band, or None when the
        # detector could not read it. Stored, not filtered on here — a rule
        # cannot be measured against the trades it declines unless those
        # trades carry the field too.
        "tunnel": sig.get("tunnel"),
        # WHICH EXCHANGE THIS WAS MEASURED ON — and it is the whole reason
        # this field exists. GRASS was recorded as a TARGET because Binance's
        # low missed the stop by 0.004%, while Bybit's low reached it and the
        # real position was closed for -4.17 USDT. On a ~1% stop the two
        # venues disagree by enough to flip the outcome, so a record kept on
        # one exchange cannot describe money traded on the other.
        "venue": sig.get("venue") or "binance",
        # What KIND of setup this was. A bounce (the level held) and a break
        # (the close cleared it) are different trades — the indicator draws
        # them as different shapes — and averaging them is an expectancy for
        # neither. Stored here because record() copies a FIXED set of fields:
        # anything consider() returns and this list omits is gone, and the
        # first 217 live rows lost exactly this.
        # 📊 幣種分析's verdict at signal time. Stored so the gate can be
        # scored later instead of only obeyed.
        # 📈 The structural bracket for the same signal. Stored whole so the
        # variant scores the levels that were actually read at the time.
        "swing_plan": sig.get("swing"),
        "ca_lean": sig.get("ca_lean"),
        "ca_long": sig.get("ca_long"),
        "ca_short": sig.get("ca_short"),
        "signal_kind": sig.get("signal_kind"),
        "role": sig.get("role"),
        "strength": sig.get("strength"),
        # Three states. "ceiling" for a signal whose overhead was never read
        # files it under a reading nobody took — which is how 199 live zone
        # trades ended up in that bucket.
        "segment": (None if sig.get("blue_sky") is None
                    else ("blue" if sig["blue_sky"] else "ceiling")),
        "full_setup": sig.get("full_setup"),
        "touches": sig.get("touches"),
        "bar_ts": int(sig.get("ts") or 0), "fired_ts": now_ts,
        # settle() fills these; present as None so a row's shape never changes.
        "outcome": None, "exit_price": None, "exit_ts": None,
        "r": None, "r_gross": None, "cost_r": None,
    })
    if store.get("since") is None:
        store["since"] = now_ts
    return True


def note(sig: dict, source: str, now_ts: float = None) -> bool:
    store = load()
    added = record(sig, source, store, now_ts)
    if added:
        save(store)
    return added


# ── settlement ───────────────────────────────────────────────────────────────
def open_rows(store: dict) -> list:
    return [r for r in store.get("rows") or [] if r.get("outcome") is None]


def _actionable(row: dict):
    """When this signal became real, in ms — the wall clock at RECORD time,
    not the bar it was read from. A bar already in progress then cannot fill
    it. None when unknown, which leaves the old behaviour rather than
    inventing a moment."""
    t = row.get("fired_ts")
    return int(t * 1000) if isinstance(t, (int, float)) and t > 0 else None


class _BybitCandles:
    """Same .call() shape the scanner's Binance client has, so evaluate() does
    not need to know which venue it is talking to."""

    def call(self, method, *a):
        import strategy3_exec as X
        c = X.client()
        if method == "fetch_tickers":
            return c.fetch_tickers()
        symbol, timeframe, since, limit = a
        return c.fetch_ohlcv(symbol, timeframe, since=since, limit=limit)


_BYBIT = _BybitCandles()


def _venue_client(row: dict, default):
    """The exchange this row was measured on. A row with no venue is from
    before the field existed and is Binance by construction."""
    if (row.get("venue") or "binance") == "bybit":
        return _BYBIT
    return default


def _in_check_order(pending: list, client) -> list:
    """Which open rows to look at first.

    Round-robin by age alone cannot keep up. Uncapping the log took the open
    book from 8 rows to 237, and the eval budget was sized for the old number
    — so a full pass took 17 ticks, about an hour and a half, and /trades
    showed 持倉 for trades that had stopped out long before.

    One fetch_tickers (Binance has no multi-symbol endpoint; five symbols cost
    the same as five hundred) puts the rows whose CURRENT price already sits
    beyond a level at the front. It is a PRIORITY, not a filter: a wick can
    cross a level and come back, so nothing is skipped — the rest keep
    rotating oldest-first behind them.
    """
    by_age = sorted(pending,
                    key=lambda r: (r.get("checked_ts") or 0, r.get("bar_ts") or 0))
    # One ticker map PER VENUE, and only for venues actually present. Pricing a
    # Bybit row off Binance's ticker is the same mistake in miniature.
    tk = {}
    for venue in {(r.get("venue") or "binance") for r in by_age}:
        src = _BYBIT if venue == "bybit" else client
        try:
            tk[venue] = src.call("fetch_tickers") or {}
        except Exception:  # noqa: BLE001 — priority is an optimisation
            tk[venue] = {}
    if not any(tk.values()):
        return by_age

    def resolved_on_price(r):
        t = (tk.get(r.get("venue") or "binance") or {}).get(r.get("symbol")) or {}
        px = t.get("last") or t.get("close")
        sl, tp = r.get("sl"), r.get("tp")
        if not px or not sl or not tp:
            return 0
        px = float(px)
        if (r.get("side") or "long") == "long":
            return 1 if (px <= sl or px >= tp) else 0
        return 1 if (px >= sl or px <= tp) else 0

    return sorted(by_age, key=lambda r: -resolved_on_price(r))


def _partial_window(row: dict, client, now_ts: float):
    """Settle inside the bar that was already running when the signal fired.

    `not_before_ms` drops that bar because part of it happened before the
    trade existed — which is right, and throws away the part that happened
    AFTER. Measured, 14% of trades resolved in exactly that window, so
    excluding it is not conservative, it is wrong 14% of the time: the trade
    rides on and can settle at the opposite outcome.

    So the window is read at 1-MINUTE resolution instead of guessed at. One
    extra call per row, ONCE in its life (only on the first look), covering
    from the moment the signal was recorded to the close of that bar.
    """
    fired = row.get("fired_ts")
    bar_ts = row.get("bar_ts")
    if not fired or not bar_ts:
        return None
    tf_sec = 15 * 60
    entry_bar_close = int(bar_ts) // 1000 + tf_sec
    partial_close = entry_bar_close + tf_sec     # end of the bar in progress
    if fired >= partial_close or now_ts < partial_close:
        # Either nothing was in progress, or that bar has not finished yet —
        # in which case there is nothing settled to find and the next tick
        # will look again.
        return None
    try:
        mins = client.call("fetch_ohlcv", row["symbol"], "1m",
                           int(fired // 60 * 60) * 1000, 20)
    except Exception:  # noqa: BLE001
        return None
    finally:
        time.sleep(PACE_SEC)
    usable = [c for c in (mins or [])
              if int(c[0]) // 1000 >= int(fired) and int(c[0]) // 1000 < partial_close]
    if not usable:
        return None
    import strategy4_outcomes as S4O
    # bar_ts is moved to just before the window so settle() does not discard
    # it as the signal's own bar; the rows themselves are untouched.
    probe = {**row, "bar_ts": (int(fired) - 60) * 1000}
    return S4O.settle(probe, usable, now_ts, track_hours=TRACK_HOURS)


def evaluate(client=None, store: dict = None, now_ts: float = None,
             max_eval: int = None, path: str = None) -> dict:
    """Settle what has resolved, least-recently-checked first.

    Same rotation as the other books: sorted by age with a per-tick cap, the
    first `max_eval` rows are the SAME rows every tick and everything behind
    them starves.
    """
    import strategy4_outcomes as S4O
    store = load(path) if store is None else store
    now_ts = now_ts if now_ts is not None else time.time()
    max_eval = MAX_EVAL_PER_TICK if max_eval is None else max_eval
    done = {"settled": 0, "still_open": 0, "errors": 0}
    if client is None:
        return done
    pending = _in_check_order(open_rows(store), client)
    need = int(TRACK_HOURS * 60 / 15) + 5
    for row in pending[:max_eval]:
        first_look = not row.get("checked_ts")
        row["checked_ts"] = now_ts          # stamped before the call can fail
        src = _venue_client(row, client)
        if src is None:
            done["errors"] += 1
            continue
        try:
            candles = src.call("fetch_ohlcv", row["symbol"], TIMEFRAME,
                               int(row["bar_ts"]), need)
        except Exception:  # noqa: BLE001 — a dead symbol must not stall the log
            done["errors"] += 1
            continue
        finally:
            time.sleep(PACE_SEC)
        closed = S4O.settle(row, candles, now_ts, track_hours=TRACK_HOURS,
                            not_before_ms=_actionable(row))
        if not closed and first_look:
            # The window `not_before_ms` throws away — see _partial_window().
            closed = _partial_window(row, src, now_ts)
        if not closed:
            done["still_open"] += 1
            continue
        row.update({k: closed.get(k) for k in
                    ("outcome", "exit_price", "exit_ts", "r", "r_gross",
                     "cost_r", "mae", "mfe", "bars")})
        # The same candles answer a second question: what a RESTING entry at
        # the signal price would have done. Computed here so it costs no extra
        # fetch, and stored so the variant does not re-derive it.
        row["limit"] = limit_result(row, candles, now_ts)
        row["swing"] = swing_result(row, candles, now_ts)
        done["settled"] += 1
    rows = store.get("rows") or []
    if len(rows) > KEEP:
        # Oldest SETTLED first; an open row is still needed and is never cut.
        settled = [r for r in rows if r.get("outcome") is not None]
        keep_open = [r for r in rows if r.get("outcome") is None]
        settled.sort(key=lambda r: r.get("exit_ts") or 0)
        store["rows"] = settled[-(KEEP - len(keep_open)):] + keep_open
    return done


def tick(client=None, now_ts: float = None) -> dict:
    store = load()
    done = evaluate(client, store, now_ts)
    save(store)
    return {**done, "rows": len(store.get("rows") or []),
            "open": len(open_rows(store))}


# ── the resting-limit entry ─────────────────────────────────────────────────
# Asked for 2026-08-24, and it is the one lever the factor analysis found. The
# strategy is +0.076R GROSS and -0.256R NET over 608 Bybit trades: cost is 4.4x
# the edge, because the median stop is ~1% and a taker round trip on a 1% stop
# is 0.31R. A resting entry pays maker instead, roughly a third of that.
#
# THE HONEST PART, and the reason this is MODELLED rather than assumed: an
# order that never fills is disproportionately a WINNER — price left without
# you. So no-fills are counted, not discarded, and the fill rate is on the
# card. If the edge survives only because the losers filled and the winners
# did not, that shows up here as a low fill rate on a good-looking number.
#
# The order rests at the signal price. It fills when a later bar trades THROUGH
# it, and it is cancelled if the setup dies first — a close beyond the stop
# means the level broke and the reason for the trade is gone.
LIMIT_GOOD_FOR_BARS = int(os.getenv("TRADELOG_LIMIT_BARS", "8"))


def swing_result(row: dict, candles: list, now_ts: float = None):
    """Settle the STRUCTURAL bracket on the same candles as the live one.

    None when the structure offered nothing at signal time — 43 of 415 in the
    replay had no band to lean a stop on. That is an absence of a setup, not a
    flat trade, and it must not be scored as one.
    """
    import strategy4_outcomes as S4O
    sp = row.get("swing_plan")
    if not isinstance(sp, dict) or not sp.get("sl") or not sp.get("tp"):
        return None
    probe = {**row, "entry": sp["entry"], "sl": sp["sl"], "tp": sp["tp"],
             "stop_pct": sp["stop_pct"]}
    done = S4O.settle(probe, candles, now_ts, track_hours=TRACK_HOURS,
                      not_before_ms=_actionable(row))
    out = {"rr": sp.get("rr"), "target_from": sp.get("target_from"),
           "entry": sp["entry"], "sl": sp["sl"], "tp": sp["tp"],
           "stop_pct": sp.get("stop_pct"), "outcome": None, "r": None,
           "r_gross": None, "cost_r": None,
           "exit_price": None, "exit_ts": None}
    if done:
        out.update(outcome=done.get("outcome"), r_gross=done.get("r_gross"),
                   cost_r=done.get("cost_r"), r=done.get("r"),
                   exit_price=done.get("exit_price"),
                   exit_ts=done.get("exit_ts"))
    return out


def limit_result(row: dict, candles: list, now_ts: float = None) -> dict:
    """What a RESTING entry at the signal price would have done.

    {filled, why, fill_ts, outcome, r, r_gross, cost_r, waited_bars}
    `why` is 'filled' | 'no_fill' | 'invalidated', and the last two are
    outcomes in their own right rather than missing data.
    """
    import strategy4_outcomes as S4O
    out = {"filled": False, "why": "no_fill", "fill_ts": None, "outcome": None,
           "r": None, "r_gross": None, "cost_r": None, "waited_bars": None}
    entry, sl, tp = row.get("entry"), row.get("sl"), row.get("tp")
    if not entry or not sl or not tp:
        return out
    long_ = (row.get("side") or "long") == "long"
    bar_ts = int(row.get("bar_ts") or 0)
    nb = _actionable(row) or 0
    after = [c for c in (candles or [])
             if int(c[0]) > bar_ts and int(c[0]) >= nb]
    if not after:
        return out
    for k, c in enumerate(after[:LIMIT_GOOD_FOR_BARS]):
        high, low, close = float(c[2]), float(c[3]), float(c[4])
        # Dead before it filled: price closed beyond the stop, so the level
        # this trade was leaning on has broken. Cancel rather than wait.
        if (close <= sl) if long_ else (close >= sl):
            return {**out, "why": "invalidated", "waited_bars": k + 1}
        touched = (low <= entry) if long_ else (high >= entry)
        if not touched:
            continue
        # Filled AT the resting price — that is what a limit order is for.
        rest = after[k:]
        probe = {**row, "bar_ts": int(c[0]) - 1}
        done = S4O.settle(probe, rest, now_ts, track_hours=TRACK_HOURS)
        res = {**out, "filled": True, "why": "filled",
               "fill_ts": int(c[0]) / 1000, "waited_bars": k}
        if not done:
            return res                      # filled and still running
        import trade_costs as TC
        cost = TC.limit_cost_r(row.get("stop_pct"))
        res.update(outcome=done.get("outcome"), r_gross=done.get("r_gross"),
                   cost_r=cost,
                   r=(None if done.get("r_gross") is None
                      else round(done["r_gross"] - cost, 4)))
        return res
    return {**out, "waited_bars": min(len(after), LIMIT_GOOD_FOR_BARS)}


# ── is there resistance in the way? ─────────────────────────────────────────
# One function, used by the filters, the factor table AND the pill on the page,
# so those three can never disagree about what "上方有壓" means.
#
# Not a bare blue_sky flag. That reads "is there ANY swing high above", and at a
# demand zone the answer is yes essentially always — price is near a low, so
# something is overhead by construction. Live: 10/10 majors came back False.
# Using it as the filter would leave the clear-overhead rule-sets permanently
# empty for the detector that fires most, while looking like a measured result.
#
# What actually matters is arithmetic, and it is the same arithmetic that sank
# the wide stops: the target sits a fixed distance away, so a ceiling NEARER
# than the target blocks it and a ceiling further away does not. No threshold
# to tune — the trade's own target is the yardstick.
def overhead(row: dict) -> str:
    """'clear' | 'blocked' | 'unmeasured'."""
    blue = row.get("blue_sky")
    if blue is None:
        return "unmeasured"
    if blue:
        return "clear"                      # measured: nothing above at all
    room = row.get("room_pct")
    entry, tp = row.get("entry"), row.get("tp")
    if not isinstance(room, (int, float)) or not entry or not tp:
        # "There is a ceiling" without how far away is not an answer to this
        # question, and guessing which side of the target it falls on is the
        # fabricated reading this function exists to stop.
        return "unmeasured"
    target_pct = abs(float(tp) - float(entry)) / float(entry) * 100.0
    return "clear" if room >= target_pct else "blocked"


# ── does 幣種分析 agree with the trade? ──────────────────────────────────────
def analysis_read(row: dict) -> str:
    """'agrees' | 'neutral' | 'disagrees' | 'unmeasured'.

    Three states rather than a boolean, because a TIE is not a disagreement
    and the owner wanted those traded — but marked, so that later the two can
    be told apart. Folding neutral into either side would make that question
    unanswerable after the fact, and there is no way to reconstruct the
    verdict: coin_analysis reads the CURRENT funding, OI and long/short ratio.
    """
    lc, sc = row.get("ca_long"), row.get("ca_short")
    if not isinstance(lc, int) or not isinstance(sc, int):
        return "unmeasured"
    if lc == sc:
        return "neutral"
    leans_long = lc > sc
    return "agrees" if leans_long == ((row.get("side") or "long") == "long") \
        else "disagrees"


def analysis_agrees(row: dict) -> bool:
    """What the GATE asks: does the analysis actively argue against this trade?

    A tie passes — the owner's call, 2026-08-24: "if it is 中性 still trade but
    need to have a flag". An ABSENT reading does not, and that is a different
    thing from a tie: 22 of the 250 swept Bybit perps are not listed on
    Binance, so there is no verdict to be neutral about.
    """
    return analysis_read(row) in ("agrees", "neutral")


# ── the variants ─────────────────────────────────────────────────────────────
# A variant is a NAME, a filter, and a capacity. Nothing else — the point is
# that two rule-sets see identical data and differ only in what they decline.
VARIANTS = {
    "all": {
        "label": "全部進場",
        "label_en": "Take every setup",
        "desc": "每一筆訊號都進，不設同時持有上限 —— 其他版本的比較基準",
        "desc_en": "Every signal, with no cap on how many run at once — "
                   "the baseline the other versions are measured against.",
        "keep": lambda r: True,
    },
    "blue_only": {
        "label": "跳過上方有壓",
        "label_en": "Skip setups with resistance overhead",
        "desc": "只做上方無壓的；有壓力的直接跳過，空出來的位子留給後面的訊號",
        "desc_en": "Only setups with clear overhead. One with resistance "
                   "above is skipped, and its slot goes to a later signal.",
        "keep": lambda r: overhead(r) == "clear",
    },
    # Asked for 2026-08-23 after the owner noticed the log was full of zone
    # longs taken under the tunnel. Measured on 52 perps x ~10 days, LONGS:
    #   above the band   +0.112R  n=248
    #   inside the band  -0.757R  n=13
    #   below the band   -0.341R  n=29   (CI [-0.864, +0.181] — includes zero)
    # "Below" alone cannot be called at n=29. Below OR INSIDE is -0.470R over
    # 42 with CI [-0.877, -0.063], which can — so the rule is "must be ABOVE",
    # not "must not be below". Excluding only `below` leaves the inside-band
    # trades, and those are the worst bucket of the three.
    #
    # Re-measured 2026-08-24 on Bybit's own candles, n=324: +0.060R net and
    # +0.389R GROSS with an interval clear of zero. The shape works there; the
    # taker round trip is what eats it — which is what limit_entry tests.
    "long_above_tunnel": {
        "label": "只做多＋站上隧道",
        "label_en": "Longs above the tunnel only",
        "desc": "只做多單，而且進場時價格要在 EMA144/169 隧道上方；"
                "在隧道裡或隧道下方的一律不做",
        "desc_en": "Longs only, and only with price above the EMA144/169 "
                   "band. Inside the band or below it is declined.",
        "keep": lambda r: (r.get("side") == "long"
                           and r.get("tunnel") == "above"),
    },
    # RETIRED 2026-08-24. "tight_blue" skipped stops outside 1-4% on the
    # theory that a tight stop is eaten by fees and a wide one cannot reach 2R.
    # The first half was right and the conclusion was backwards: measured over
    # 608 Bybit trades the EDGE LIVES IN THE TIGHT STOPS —
    #
    #     stop     n     GROSS      cost     NET
    #     <1%     312   +0.163R    0.453R   -0.289R
    #     2-3%     41   -0.415R    0.128R   -0.543R
    #
    # — so excluding them threw away the only place the shape works. Widening
    # the stop lowers the cost and loses the edge with it. No stop band fixes
    # this, which is why the rule is gone rather than retuned.
    #
    # Type 4, its replacement: pay MAKER instead of TAKER. Same trades, same
    # levels, entry rests at the signal price instead of crossing the spread.
    #
    # BACKTESTED BEFORE SHIPPING, and it did NOT work — the estimate that
    # justified building it was wrong, and by more than its own error bar:
    #
    #     MARKET entry   n=608   -0.256R  CI [-0.370,-0.142]
    #     LIMIT  entry   n=476   -0.325R  CI [-0.448,-0.201]   79% filled
    #
    # The arithmetic said cost falls 0.33R -> 0.19R, so net should have gone
    # +0.060R -> +0.304R on the long+above subset. It went the other way,
    # because ADVERSE SELECTION is bigger than the fee saving: the 21% that
    # never fill are the trades where price left without coming back, and
    # those are the winners. Same total loss on 132 fewer trades.
    #
    # It ships anyway, DRY, for two reasons: nine days is a short backtest,
    # and a rule whose failure mode is known is worth watching forward. The
    # card carries the fill rate next to the expectancy so the mechanism stays
    # visible rather than being re-argued.
    # Type 5, asked for 2026-08-24 after a long was taken on a coin the
    # analysis called 偏空. The rule the ACCOUNT now runs: clear overhead, plus
    # 幣種分析 leaning the same way as the trade.
    #
    # IT CANNOT BE BACKTESTED, and that makes it different from every other
    # rule on this page. coin_analysis reads the CURRENT ticker, funding, open
    # interest and long/short ratio — there is no `at` index and no way to
    # reconstruct what it would have said on a past bar. So this variant
    # starts at n=0 and can only ever be measured FORWARD.
    #
    # Every other rule here arrived with a number attached. This one arrives
    # with a reason, which is weaker evidence, and the card should not let
    # that difference disappear.
    "blue_agree": {
        "label": "跳過上方有壓＋幣種分析同向",
        "label_en": "Clear overhead + coin analysis agrees",
        "desc": "在「跳過上方有壓」之上，只擋掉幣種分析<b>反向</b>的 —— "
                "做多而分析偏空就不做。中性（票數相同）照做，但會標記起來；"
                "分析讀不到的（幣安沒上市）不做",
        "desc_en": "Clear overhead, and the coin analysis must not argue "
                   "AGAINST the trade — a long is declined when the analysis "
                   "leans short. A tie still trades and is flagged. No "
                   "reading at all means no trade, including coins Binance "
                   "does not list.",
        "keep": lambda r: overhead(r) == "clear" and analysis_agrees(r),
        "flagged": lambda r: analysis_read(r) == "neutral",
    },
    # Type 6, asked for 2026-08-24: 波段. Same signals, same 幣種分析 gate,
    # but exits read off the MAP — stop under the next support, target the
    # first structure worth reaching — so the R:R is whatever the structure is
    # offering rather than a flat 2.
    #
    # BACKTESTED, then re-measured properly on 2026-08-24 when the owner
    # asked to "enlarge the target and make the expectancy positive". The
    # answer is that no target can, and the measurement says why.
    #
    # 10,411 zone signals, 180 days, 40 Bybit perps, day-clustered intervals:
    #
    #     GROSS (before any fee or slippage)
    #       the real detector, 2R          -0.010R   wr 34%
    #       SAME BARS, side by COIN FLIP   -0.010R   wr 34%   ← identical
    #
    #     target 0.75R -> 4R, gross:  -0.022 .. -0.007R, win rate 56% -> 23%
    #
    # The direction this detector picks carries no information. Stretching the
    # target only slides along a fair coin's frontier — the win rate moves and
    # the expectancy does not. What subtracts is cost, 0.32R on the median
    # 0.95% stop, and that is arithmetic rather than an edge that went missing.
    #
    # The lab was verified BOTH ways before this was believed: an injected
    # edge (15% of sides peeking at the future) reads +0.070R with the
    # interval clear of zero, and a 5% one is under its resolution. So it can
    # see an edge of that size, and there is none here to see.
    #
    # Wide stops cut the LOSS, because cost is 2x(fee+slip)/stop:
    #     stop <1%    cost 0.458R    net -0.463R
    #     stop 3-5%   cost 0.082R    net -0.065R
    # That is paying less rent, not an edge. Every 30-day window of the 180 is
    # negative, and every subset tried - overhead clear, RR>=3, open sky,
    # longs, shorts - is flat gross with the interval across zero.
    #
    # It ships DRY because that is what was asked for, and stays dry.
    "swing": {
        "label": "波段（結構停利停損）",
        "label_en": "Swing (structural exits)",
        "desc": "一樣的訊號和幣種分析，但停損放在下一個支撐下面、停利放在"
                "上一個值得走的壓力 —— 盈虧比由結構決定，不是固定 2R。"
                "結構給不出來的就不做",
        "desc_en": "Same signals and the same coin-analysis gate, but the stop "
                   "sits under the next support and the target at the first "
                   "structure worth reaching, so the R:R is whatever the map "
                   "offers rather than a flat 2. No structure, no trade.",
        "keep": lambda r: (overhead(r) == "clear" and analysis_agrees(r)
                           and bool(r.get("swing"))),
        "score": "swing",
    },
    "limit_entry": {
        "label": "掛單進場（不追價）",
        "label_en": "Resting limit entry",
        "desc": "價格回到訊號價才成交；沒回來就不做，區間破了就撤單。"
                "手續費便宜，但回測 608 筆的結果是 −0.325R，比市價單的 "
                "−0.256R 還差 —— 沒成交的那 21% 正是會賺的那些",
        "desc_en": "Fills only if price comes back to the signal price; no "
                   "fill means no trade, and a broken level cancels it. "
                   "Cheaper fees, but backtested at -0.325R against the "
                   "market entry's -0.256R: the 21% that never fill are the "
                   "winners.",
        # Only orders that actually FILLED are trades. A no-fill is not a
        # zero-return trade, it is an absence of one.
        "keep": lambda r: bool((r.get("limit") or {}).get("filled")),
        "score": "limit",
    },
}


def replay(rows: list, keep=None, max_concurrent: int = None) -> dict:
    """What a rule-set would ACTUALLY have held, walking signals in fire order.

    The slot accounting is the whole reason this exists. A filtered-out setup
    does not merely vanish from the results — it never occupies a slot, so a
    later setup the unfiltered run had to decline gets taken instead. Two
    variants over the same signals hold different portfolios, and neither is a
    subset of the other.

    A row still open occupies its slot to the end of the walk, because it does
    in reality: capacity you have not got back is capacity you have not got.
    """
    cap = MAX_CONCURRENT if max_concurrent is None else max_concurrent
    ordered = sorted([r for r in rows or [] if r.get("fired_ts") is not None],
                     key=lambda r: r["fired_ts"])
    busy_until = []          # exit_ts of positions still held
    taken, skipped = [], []
    for r in ordered:
        t = r["fired_ts"]
        busy_until = [x for x in busy_until if x > t]
        if keep is not None and not keep(r):
            skipped.append({**r, "skipped_because": "filter"})
            continue
        if cap > 0 and len(busy_until) >= cap:
            skipped.append({**r, "skipped_because": "no_slot"})
            continue
        taken.append(r)
        # An unsettled row is still held; float("inf") keeps its slot busy for
        # the rest of the walk rather than silently freeing it.
        busy_until.append(r.get("exit_ts") or float("inf"))
    return {"taken": taken, "skipped": skipped}


def _score_of(row: dict, score: str) -> tuple:
    """(outcome, r) under a given fill model. 'limit' reads what a RESTING
    entry did; anything else reads the market entry the row was settled on."""
    if score in ("limit", "swing"):
        sub = row.get(score) or {}
        return sub.get("outcome"), sub.get("r")
    return row.get("outcome"), row.get("r")


def _projected(row: dict, score: str) -> dict:
    """The row AS THE CARD SCORED IT.

    The table used to print the market bracket whatever the variant scored,
    so 掛單進場 showed a card built on resting-entry fills above a table of
    market fills — same symbols, different trades, no way to reconcile them.
    A variant that exits somewhere else has to show the levels it exited at.
    """
    if score == "market":
        return dict(row)
    sub = row.get(score)
    if not isinstance(sub, dict):
        return dict(row)
    out = dict(row)
    for k in ("entry", "sl", "tp", "stop_pct", "outcome", "r", "r_gross",
              "cost_r", "exit_price", "exit_ts"):
        if k in sub:
            out[k] = sub[k]
    return out


def stats(taken: list, score: str = "market") -> dict:
    """Only SETTLED rows score. An open trade has no result yet, and counting
    it as a zero would be a fabricated outcome."""
    done = [r for r in taken
            if _score_of(r, score)[0] is not None
            and isinstance(_score_of(r, score)[1], (int, float))]
    n = len(done)
    out = {"n": n, "open": len(taken) - n, "wins": 0, "losses": 0,
           "exp": None, "net": None, "wr": None, "ci": None, "gross_exp": None,
           "distinct_hours": 0, "span_hours": 0.0, "busiest_hour": 0,
           "distinct_symbols": 0, "max_loss_rate": None, "max_win_rate": None}
    if not n:
        return out
    rs = [float(_score_of(r, score)[1]) for r in done]
    out["wins"] = sum(1 for x in rs if x > 0)
    out["losses"] = n - out["wins"]
    out["net"] = round(sum(rs), 3)
    out["exp"] = round(sum(rs) / n, 4)
    out["wr"] = round(out["wins"] / n * 100, 1)
    def _g(r):
        if score in ("limit", "swing"):
            return (r.get(score) or {}).get("r_gross")
        return r.get("r_gross")
    gross = [float(_g(r)) for r in done if isinstance(_g(r), (int, float))]
    out["gross_exp"] = round(sum(gross) / len(gross), 4) if gross else None
    # ── how concentrated is this sample? ────────────────────────────────
    # n is not the number of INDEPENDENT observations. Ten longs taken inside
    # one rising hour are approximately one observation of "the market went
    # up", and this book showed exactly that: 10 wins / 0 losses, of which 7
    # fired in a single hour — the one hour BTC rose 0.61%.
    ts = [r["fired_ts"] for r in done if r.get("fired_ts")]
    if ts:
        buckets = {}
        for t in ts:
            k = int(t // 3600)
            buckets[k] = buckets.get(k, 0) + 1
        out["distinct_hours"] = len(buckets)
        out["span_hours"] = round((max(ts) - min(ts)) / 3600.0, 1)
        out["busiest_hour"] = max(buckets.values())
    out["distinct_symbols"] = len({r.get("base") or r.get("symbol")
                                   for r in done})

    # ── the interval ────────────────────────────────────────────────────
    # A normal interval over the R values needs the sample to contain BOTH
    # outcomes. Over ten wins that all pay about 2R it collapses to something
    # like [1.55, 1.72] — the spread of the PAYOUT, printed next to "100% win
    # rate" where it reads as confidence about the strategy. It is the
    # opposite: nothing has been learned about losing yet.
    if n > 1 and out["wins"] and out["losses"]:
        mean = out["exp"]
        var = sum((x - mean) ** 2 for x in rs) / (n - 1)
        se = (var ** 0.5) / (n ** 0.5)
        out["ci"] = [round(mean - 1.96 * se, 4), round(mean + 1.96 * se, 4)]
    # Rule of three: zero losses in n trials still allows a true loss rate up
    # to about 3/n at 95%. Ten straight wins is consistent with losing a
    # quarter of the time.
    if n and not out["losses"]:
        out["max_loss_rate"] = round(min(1.0, 3.0 / n) * 100, 1)
    if n and not out["wins"]:
        out["max_win_rate"] = round(min(1.0, 3.0 / n) * 100, 1)
    return out


# ── where the money goes ─────────────────────────────────────────────────────
# The bands the log is cut into. Fixed here rather than derived from the data:
# a bucket edge chosen to sit between this book's winners and losers would make
# any split look decisive, including a split of pure noise.
REAL_TTL_SEC = float(os.getenv("TRADELOG_REAL_TTL_SEC", "120"))
_REAL_CACHE: dict = {"data": None, "ts": 0.0}

STOP_BANDS = ((0.0, 1.0), (1.0, 2.0), (2.0, 3.0), (3.0, 4.0),
              (4.0, 6.0), (6.0, 1e9))


# The one source whose signals reach the exchange. None when nothing is armed.
# Named here rather than on the page so there is a single answer, and it is the
# executor's own switch that decides it rather than a hardcoded string.
LIVE_SOURCE = "zone_bybit"


def live_source():
    try:
        import strategy3_exec as X
        import zone_bybit_exec as Z
        return LIVE_SOURCE if (Z.enabled() and X.is_live()) else None
    except Exception:  # noqa: BLE001 — the page must still render
        return None


def real_account(hours: float = 72.0, now_ts: float = None) -> dict:
    """What the BYBIT ACCOUNT actually did — read from the exchange, not from
    this book.

    TWO THINGS IT IS CAREFUL ABOUT, both learned the hard way:

    · BYBIT RETURNS ONE ROW PER CLOSING FILL, not per position. A position
      closed in three chunks is three rows with the same entry price, and
      counting them as three trades is what once read a single chunk-closed
      trade as four losses and halted S3. STORJ came back as three separate
      "wins" here for the same reason. Fills are grouped back into positions.

    · IT IS THE WHOLE ACCOUNT. S1, S3 and the owner's own manual trades share
      these keys, and the strategy_ledger can only attribute what it recorded
      at open. So this is labelled as the account rather than as the
      strategy's result — a total that silently includes hand trades is how
      /winrate once showed 80% that was ~90% manual.

    Fails to {"n": None} rather than to zero: "no trades" and "could not ask"
    are different facts.
    """
    now_ts = now_ts if now_ts is not None else time.time()
    cached = _REAL_CACHE.get("data")
    if cached is not None and now_ts - _REAL_CACHE["ts"] < REAL_TTL_SEC:
        return cached
    out = {"n": None, "net": None, "wins": None, "losses": None,
           "hours": hours, "venue": "bybit", "trades": [], "fills": None}
    try:
        import strategy3_exec as X
        if not X.keys_present():
            return out
        res = X.client().private_get_v5_position_closed_pnl(
            {"category": "linear", "limit": 100})
        rows = ((res or {}).get("result") or {}).get("list") or []
        cut = now_ts - hours * 3600
        mine = [r for r in rows
                if int(r.get("updatedTime") or 0) / 1000 >= cut]
        # group the fills back into the positions they closed
        pos = {}
        for r in mine:
            key = (r.get("symbol"), str(r.get("avgEntryPrice")))
            p = pos.setdefault(key, {"symbol": r.get("symbol"), "pnl": 0.0,
                                     "fills": 0, "closed_ts": 0.0,
                                     "entry": r.get("avgEntryPrice")})
            p["pnl"] += float(r.get("closedPnl") or 0)
            p["fills"] += 1
            p["closed_ts"] = max(p["closed_ts"],
                                 int(r.get("updatedTime") or 0) / 1000)
        trades = sorted(pos.values(), key=lambda p: -p["closed_ts"])
        for t in trades:
            t["pnl"] = round(t["pnl"], 4)
        out.update(n=len(trades), net=round(sum(t["pnl"] for t in trades), 2),
                   wins=sum(1 for t in trades if t["pnl"] > 0),
                   losses=sum(1 for t in trades if t["pnl"] < 0),
                   fills=len(mine), trades=trades[:12])
    except Exception as exc:  # noqa: BLE001 — the page must still render
        print(f"[tradelog] real account read failed: {exc}")
        return out
    _REAL_CACHE.update({"data": out, "ts": now_ts})
    return out


def factors(rows: list) -> dict:
    """Expectancy cut by the things a rule could actually key on.

    This is DESCRIPTIVE, and read in-sample: the same book chose the Type 3
    gate, so a band that looks good here is not yet evidence that it works.
    The variants running forward are what tests it. Every cut carries its n and
    its interval so a two-trade bucket cannot be mistaken for a finding.
    """
    done = [r for r in rows if r.get("outcome") is not None
            and isinstance(r.get("r"), (int, float))]

    def cut(label, label_en, hint, hint_en, members):
        st = stats(members)
        return {"label": label, "label_en": label_en,
                "hint": hint, "hint_en": hint_en,
                "n": st["n"], "exp": st["exp"], "wr": st["wr"], "ci": st["ci"]}

    over = []
    for state, label, label_en, hint, hint_en in (
            ("clear", "上方無壓", "clear overhead",
             "最近的壓力比停利還遠", "nearest resistance is past the target"),
            ("blocked", "上方有壓", "resistance in the way",
             "壓力在停利之前", "resistance sits before the target"),
            ("unmeasured", "沒量到", "not measured",
             "這批沒讀到上方壓力", "overhead was never read")):
        members = [r for r in done if overhead(r) == state]
        # An empty "not measured" bucket is a row nobody needs to see; the
        # other two are printed even at n=0 so the comparison stays visible.
        if members or state != "unmeasured":
            over.append(cut(label, label_en, hint, hint_en, members))

    stop = []
    for lo, hi in STOP_BANDS:
        members = [r for r in done
                   if isinstance(r.get("stop_pct"), (int, float))
                   and lo <= abs(r["stop_pct"]) < hi]
        label = f"{lo:g}–{hi:g}%" if hi < 1e8 else f"{lo:g}%+"
        # Why a wide stop struggles is arithmetic, not opinion: the target sits
        # TP_R stops away, so it needs that multiple of the stop distance.
        need = (lo + min(hi, lo + 2)) / 2 * 2.0
        stop.append(cut(label, label,
                        f"2R 需要約 +{need:.1f}%",
                        f"2R needs about +{need:.1f}%", members))
    return {"n": len(done), "overhead": over, "stop": stop}


def sources(store: dict = None) -> dict:
    """{source: count} — which detectors are in the log."""
    store = load() if store is None else store
    out = {}
    for r in store.get("rows") or []:
        s = r.get("source") or "?"
        out[s] = out.get(s, 0) + 1
    return out


def _flag_split(variant: dict, taken: list, score: str):
    """{n, exp, ...} for the flagged trades and the rest, or None when the
    variant flags nothing."""
    fn = variant.get("flagged")
    if not fn:
        return None
    flagged = [r for r in taken if fn(r)]
    clean = [r for r in taken if not fn(r)]
    return {"label": "中性放行", "label_en": "allowed on a tie",
            "on": {k: stats(flagged, score)[k] for k in ("n", "exp", "wr", "open")},
            "off": {k: stats(clean, score)[k] for k in ("n", "exp", "wr", "open")}}


def board(store: dict = None, limit: int = 500, source: str = None) -> dict:
    """Every variant, computed from the same rows, with the full trade list.

    `source` scopes it to one detector. Mixing two detectors into one variant
    would answer a question nobody asked — they have different setups, different
    stops and different hit rates, and a combined expectancy is an average over
    two populations rather than a result for either.
    """
    store = load() if store is None else store
    rows = store.get("rows") or []
    if source:
        rows = [r for r in rows if (r.get("source") or "?") == source]
    out = {"since": store.get("since"), "logged": len(rows),
           "source": source, "sources": sources(store),
           "open": sum(1 for r in rows if r.get("outcome") is None),
           "max_concurrent": MAX_CONCURRENT, "reference_cap": REFERENCE_CAP,
           "variants": {}}
    # Read once. change_at() would otherwise re-open the cache file for every
    # row of every variant.
    _btc_store = BTC.load()

    def _btc_at(row):
        return BTC.change_at(row.get("fired_ts"), _btc_store)

    taken = {}
    for name, v in VARIANTS.items():
        score = v.get("score", "market")
        res = replay(rows, keep=v["keep"])
        st = stats(res["taken"], score)
        by_reason = {}
        for r in res["skipped"]:
            by_reason[r["skipped_because"]] = by_reason.get(
                r["skipped_because"], 0) + 1
        taken[name] = {r["key"] for r in res["taken"]}
        # Split by what BTC was doing that hour. The one positive hour in the
        # first live book was the hour BTC rose 0.61% — a rule-set that only
        # earns while the market rises is beta, not an edge, and with a few
        # days of data it always looks like whichever way the market went.
        btc = {}
        for bkt in BTC.BUCKETS + ("unknown",):
            members = [r for r in res["taken"]
                       if BTC.bucket(_btc_at(r)) == bkt]
            st_b = stats(members, score)
            if st_b["n"] or bkt != "unknown":
                btc[bkt] = {"n": st_b["n"], "exp": st_b["exp"],
                            "wr": st_b["wr"], "open": st_b["open"],
                            # The cell showed an average and a count, so
                            # "BTC 下跌 -1.41R 2" read as "the losses" — while
                            # 7 of the 9 losses were in RISING hours. Wins and
                            # losses per bucket, so the split cannot be
                            # mistaken for an outcome split.
                            "wins": st_b["wins"], "losses": st_b["losses"]}
        # What a REFERENCE_CAP-sized book would have cost this rule-set. The
        # replay above is uncapped, so this is context on the same trades
        # rather than a different result.
        # HOW OFTEN THE ORDER ACTUALLY FILLED. A resting entry that only
        # fills on the losers would show a fine expectancy on a tiny fill
        # rate, so the two numbers have to be read together.
        if score == "limit":
            offered = [r for r in rows if r.get("limit")]
            why = {}
            for r in offered:
                w = (r.get("limit") or {}).get("why") or "no_fill"
                why[w] = why.get(w, 0) + 1
            fills = {"offered": len(offered), "why": why,
                     "rate": (round(why.get("filled", 0) / len(offered) * 100, 1)
                              if offered else None)}
        else:
            fills = None
        # WHAT THE STRUCTURE ACTUALLY OFFERED. The reason for this variant was
        # "so the R:R will be larger", and on the replay that is not what the
        # map gives: the next resistance is usually CLOSER than the next
        # support, so the median R:R came out below 1. The card has to carry
        # the distribution, or the name promises something the trades do not.
        if score == "swing":
            rrs = sorted(x for x in
                         ((r.get("swing") or {}).get("rr") for r in res["taken"])
                         if isinstance(x, (int, float)))
            by_src = {}
            for src in ("resistance", "open"):
                mem = [r for r in res["taken"]
                       if (r.get("swing") or {}).get("target_from") == src]
                sb = stats(mem, score)
                if sb["n"] or mem:
                    by_src[src] = {"n": sb["n"], "held": len(mem),
                                   "exp": sb["exp"], "wr": sb["wr"]}
            swing = {"n_rr": len(rrs),
                     "median_rr": rrs[len(rrs) // 2] if rrs else None,
                     "below_1": sum(1 for x in rrs if x < 1),
                     "by_source": by_src}
        else:
            swing = None
        capped = replay(rows, keep=v["keep"], max_concurrent=REFERENCE_CAP)
        would_miss = sum(1 for r in capped["skipped"]
                         if r["skipped_because"] == "no_slot")
        out["variants"][name] = {
            "label": v["label"], "label_en": v["label_en"],
            "desc": v["desc"], "desc_en": v["desc_en"],
            "stats": st,
            "skipped": by_reason,
            "would_miss_at_cap": would_miss,
            "score": score, "fills": fills, "swing": swing,
            # WHICH of the taken trades carry a flag, and how they did. A
            # trade allowed through on a tie is still a trade the rule chose;
            # counting it separately is the only way to find out later whether
            # the ties were the losing half.
            "flagged": _flag_split(v, res["taken"], score),
            "btc": btc,
            # Newest first — the list is read, not scrolled from the start.
            # Stamped here, not re-derived in JS: the pill on the page and
            # the rule that skipped a trade must be the same reading.
            "trades": [{**_projected(r, score), "overhead": overhead(r),
                        "ca_read": analysis_read(r)} for r in
                       sorted(res["taken"],
                              key=lambda r: -(r.get("fired_ts") or 0))[:limit]],
        }
    # What each rule-set did that NO other one did, which is the only reason to
    # run several: a coin one took and the rest never saw. Deliberately "no
    # other" rather than a pairwise diff — with three rule-sets, a trade two of
    # them both took is unique to neither. Built from the full taken sets, not
    # the `trades` list, which is truncated for display.
    # What the ACCOUNT did, beside what the replay says it would have. The
    # page showed +0.605R while the real balance lost 33.87 USDT over eleven
    # straight losses, and nothing on it said so. A simulated number without
    # the realised one next to it is the shape of that failure.
    out["real"] = real_account()
    # WHICH source can reach the account. The page listed 供需區 (Binance) and
    # 供需區·Bybit side by side with no way to tell that only one of them can
    # place an order — so a signal the owner watched go the right way, on a tab
    # that never trades, read as a missed trade.
    out["live_source"] = live_source()
    out["factors"] = factors(rows)
    out["differences"] = [
        {"variant": k, "label": out["variants"][k]["label"],
         "label_en": out["variants"][k]["label_en"],
         "only": len(taken[k].difference(
             *[t for j, t in taken.items() if j != k]))}
        for k in taken
    ]
    return out
