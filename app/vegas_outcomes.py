"""
📓 Vegas 隧道翻多 track record — forward data on the shape, in the units it is
actually sold in.

DELIBERATELY NOT A COPY OF flip_outcomes. That book settles a TRADE: entry,
stop, target, R. This signal ships no entry, stop or target — it is an observe
-list flag, and the claim printed beside it is about forward PRICE:

    mean +0.47% at 6h, +2.05% at 48h … but median -0.21% and -0.23%

So that is what gets recorded. Borrowing the R machinery would have meant
inventing a stop this signal never proposed, and then the live book would be
answering a question the card never asked while the card's own claim stayed
unfalsifiable. This repo has shipped that mistake before — the ⭐ tier was
printed in every alert for weeks and stored nowhere.

MEDIAN IS RECORDED ALONGSIDE MEAN, not instead of it. The backtest's whole
character is that those two disagree in sign: the average is carried by a
minority of large winners while the typical signal drifts down. A book that
kept only the mean would confirm the flattering half of its own claim.
"""
import atomic_io
import json
import os
import statistics
import time

STORE_FILE = os.path.join(os.path.dirname(__file__), "vegas_outcomes.json")

# The horizons the card quotes, in hours. Changing these orphans the stored
# rows against the printed claim, so they are not env-tunable.
HORIZONS = (6, 24, 48)
TIMEFRAME = "1h"


def _per_hour(tf: str) -> int:
    """Candles per hour for a ccxt timeframe string. Anything unrecognised
    falls back to 1, which is the hourly assumption this module was written
    with — wrong for a sub-hourly caller, but never a crash."""
    tf = (tf or "").strip().lower()
    if tf.endswith("m"):
        try:
            mins = int(tf[:-1])
        except ValueError:
            return 1
        return max(1, 60 // mins) if 0 < mins <= 60 else 1
    if tf.endswith("h"):
        try:
            return 1 if int(tf[:-1]) >= 1 else 1
        except ValueError:
            return 1
    return 1

# ── the bracket the record is scored on ──────────────────────────────────────
# These books were forward-% only: they recorded which coin fired and where
# price was N hours later, and NOT a trade. That is enough to test the card's
# own claim and nothing else — you cannot check it against a real account,
# because there is no entry, no stop and no exit to compare.
#
# So every row now ALSO carries the bracket its own MEASURED figure was
# computed with — 1.5x ATR stop, 2R target, 48h cap — with the actual prices
# and both timestamps written down. Same numbers as the backtest, so the live
# record and the claim it is testing are finally in the same units, and any
# row can be replayed against the exchange's own candles.
#
# ENTRY IS THE NEXT BAR'S OPEN. The signal is read at a bar's close, so that
# bar cannot fill its own trade.
# How many of these a real account could hold at once. WITHOUT this the book
# records every signal, which for 隧道上方爆量 means ~54 a day held for 48h —
# a record that assumes ~108 simultaneous positions. Nobody has that, so the
# number it produced could not be reproduced with real money however correct
# the arithmetic was. flip_outcomes hit exactly this and fixed it the same way.
#
# Recording only what a free slot existed for makes the page the answer to
# "what would I have got", not "what did the shape do" — and the skips are
# COUNTED, because a book that quietly declines 90% of its own signals looks
# identical to one that never saw them.
MAX_CONCURRENT = int(os.getenv("FWD_MAX_CONCURRENT", "8"))

SL_ATR_MULT = float(os.getenv("FWD_SL_ATR_MULT", "1.5"))
TP_R = float(os.getenv("FWD_TP_R", "2.0"))
TRACK_HOURS = float(os.getenv("FWD_TRACK_HOURS", "48"))
MAX_EVAL_PER_TICK = int(os.getenv("VEGAS_EVAL_PER_TICK", "8"))
PACE_SEC = float(os.getenv("VEGAS_PACE_SEC", "0.25"))
KEEP_CLOSED = int(os.getenv("VEGAS_KEEP_CLOSED", "400"))
KEEP_RECENT = 60


def _blank() -> dict:
    return {"open": {}, "closed": [], "recent": []}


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
        json.dump(store, f, ensure_ascii=False)
    os.replace(tmp, p)


def key_of(sig: dict) -> str:
    """bar_ts, not wall-clock — re-reading the same closed bar must not create
    a second copy of the same signal."""
    return f"{sig.get('symbol')}:{int(sig.get('ts') or 0)}"


def record(sig: dict, store: dict = None, now_ts: float = None,
           max_concurrent: int = None) -> bool:
    store = load() if store is None else store
    now_ts = now_ts if now_ts is not None else time.time()
    k = key_of(sig)
    if k in store["open"] or any(c.get("key") == k for c in store["closed"]):
        return False
    cap = MAX_CONCURRENT if max_concurrent is None else max_concurrent
    if cap > 0 and len(store["open"]) >= cap:
        store["skipped_no_slot"] = int(store.get("skipped_no_slot") or 0) + 1
        return False
    row = {
        "key": k, "symbol": sig.get("symbol"), "base": sig.get("base"),
        "bar_ts": int(sig.get("ts") or 0), "fired_ts": now_ts,
        "close": sig.get("close"),
        # Stored so the live book can answer what the backtest could not be
        # asked without re-fitting it: whether the size of the surge matters.
        "vol_mult": sig.get("vol_mult"),
        "atr_pct": sig.get("atr_pct"),
        "slope": sig.get("slope"),
        "tunnel_top": sig.get("tunnel_top"),
        "tunnel_bottom": sig.get("tunnel_bottom"),
        "ema200": sig.get("ema200"),
        "loud": sig.get("loud"),
        "side": "long",
        # The price and delay when the alert was PUBLISHED — settle() enters
        # here, so the record is what someone following the alert could get.
        # (Without these two lines the entry fix would silently do nothing:
        # this row is built from a fixed list, not from the whole signal.)
        "fire_px": sig.get("fire_px"),
        "fire_lag_s": sig.get("fire_lag_s"),
    }
    store["open"][k] = row
    store.setdefault("recent", []).insert(0, row)
    store["recent"] = store["recent"][:KEEP_RECENT]
    return True


def note(sig: dict, now_ts: float = None, path: str = None) -> bool:
    """Persists when the SKIP COUNTER moves too, not only when a row is added
    — saving only on `added` throws the skip count away every time, which is
    the bug flip_outcomes.note had and which made its card read
    "沒空位而略過 0 筆" while the book was refusing everything."""
    store = load(path)
    before = int(store.get("skipped_no_slot") or 0)
    added = record(sig, store, now_ts)
    if added or int(store.get("skipped_no_slot") or 0) != before:
        save(store, path)
    if added:
        _ledger("alert", path, store["open"].get(key_of(sig)) or {},
                LEDGER_ALERT_FIELDS)
    return added


def settle(row: dict, candles: list, now_ts: float,
           horizons: tuple = None, per_hour: int = 1) -> dict:
    """Forward % at each horizon, or None while the longest one is unreached.

    Entry is the price when the alert went out (`fire_px`), and each horizon
    is the first candle to close at least that long after it. Rows recorded
    before strategy4_outcomes.FIRE_SINCE carry no fire price and enter at the
    OPEN OF THE NEXT BAR as they always did: the signal is read at a bar's
    close, so that bar cannot fill its own trade.

    `per_hour` is how many candles make an hour, because HORIZONS are in HOURS
    and the candles need not be hourly. It defaults to 1 so the vegas book is
    unchanged.

    THIS FUNCTION SILENTLY FROZE THE THRUST BOOK FOR TEN DAYS. thrust_outcomes
    is a thin wrapper over this module, which is right — one settle rule, not
    two — but vegas runs on 1h bars and thrust on 15m. A 15m bar_ts such as
    11:35 is never equal to a 1h candle open, so the exact-match test below
    returned None on every row, forever. Eight slots filled on the first day
    and 2,804 later signals were declined for want of one. Sharing settle logic
    across engines means sharing the TIMEFRAME as a parameter, not assuming it.
    """
    bar = int(row.get("bar_ts") or 0)
    rows = sorted([c for c in (candles or []) if int(c[0]) >= bar],
                  key=lambda c: c[0])
    if len(rows) < 2 or int(rows[0][0]) != bar:
        return None
    # THE PRICE WHEN THE ALERT EXISTED. The open of the candle after the signal
    # is the price at the signal's CLOSE — up to an hour before the alert was
    # published (median 41 min until 2026-09-28), so it booked moves nobody
    # could trade. A row that recorded fire_px enters there; older rows keep
    # the old entry and say so in entry_basis.
    fire_px = row.get("fire_px")
    ft = row.get("fired_ts")
    from_fire = (isinstance(fire_px, (int, float)) and fire_px > 0
                 and isinstance(ft, (int, float)) and ft > 0)
    entry = fire_px if from_fire else rows[1][1]
    if not entry:
        return None
    step = max(1, int(per_hour))
    bar_ms = 3_600_000 // step
    out = {}
    for h in (horizons or HORIZONS):
        if from_fire:
            # The first candle that has CLOSED at least h hours after the
            # alert, so "6h" is never less than six hours of holding and never
            # a still-forming candle's price.
            due = ft * 1000 + h * 3_600_000
            idx = next((i for i in range(1, len(rows))
                        if rows[i][0] + bar_ms >= due), None)
            if idx is None or rows[idx][0] + bar_ms > now_ts * 1000:
                return None
        else:
            # Rows from before the alert-time entry: rows[0] is the signal
            # bar, and this index is the one they were always settled on.
            idx = h * step + 1
            if len(rows) <= idx:
                return None
        out[f"fwd_{h}h"] = round((rows[idx][4] - entry) / entry * 100, 4)

    # …and the same trade as a BRACKET, so the row is a trade and not just a
    # pair of prices. atr_pct is the reading taken at the signal bar; without
    # it there is no risk to size the stop from and the bracket is skipped
    # rather than invented from a default.
    bracket = {}
    atr_pct = row.get("atr_pct")
    if isinstance(atr_pct, (int, float)) and atr_pct > 0:
        risk = entry * (atr_pct / 100.0) * SL_ATR_MULT
        long_ = (row.get("side") or "long") == "long"
        sl = entry - risk if long_ else entry + risk
        tp = entry + TP_R * risk if long_ else entry - TP_R * risk
        trade = {"symbol": row.get("symbol"), "side": "long" if long_ else "short",
                 "entry": entry, "sl": sl, "tp": tp,
                 "stop_pct": round(risk / entry * 100, 4),
                 "bar_ts": bar}
        import strategy4_outcomes as S4O
        # The scanner records a signal a median 222s after its bar closes, so
        # the bar right after it was already running when the trade came into
        # existence and cannot fill it. Without this the flip book has the
        # same phantom exits the trade log had: 22 of 157 there, all losses,
        # carrying 99% of the negative R.
        done = S4O.settle(
            trade, rows, now_ts, track_hours=TRACK_HOURS,
            not_before_ms=(int(ft * 1000)
                           if isinstance(ft, (int, float)) and ft > 0 else None))
        if done:
            bracket = {k: done[k] for k in
                       ("sl", "tp", "stop_pct", "outcome", "exit_price",
                        "exit_ts", "r", "r_gross", "cost_r", "mae", "mfe")
                       if k in done}
        else:
            # Still running at the cap — record the PLAN so the row is
            # complete and auditable even before it resolves.
            bracket = {"sl": sl, "tp": tp, "stop_pct": trade["stop_pct"],
                       "outcome": "open"}
    return {**row, "entry": entry,
            "entry_ts": ft if from_fire else rows[1][0] / 1000.0,
            "entry_basis": "fire_px" if from_fire else "next_open",
            "settled_ts": now_ts, **bracket, **out}


def _book_of(path: str = None) -> str:
    """Which book a path is, for the ledger: thrust_outcomes shares this
    module and passes its own file."""
    return "thrust" if path and "thrust" in os.path.basename(path) else "vegas"


def _ledger(kind: str, path: str, row: dict, fields: tuple) -> None:
    import alert_ledger
    extra = {k: v for k, v in row.items() if k.startswith("fwd_")} \
        if kind == "outcome" else {}
    alert_ledger.append(kind, book=_book_of(path),
                        **{k: row.get(k) for k in fields}, **extra)


LEDGER_ALERT_FIELDS = ("key", "symbol", "side", "close", "fire_px", "fire_lag_s",
                       "bar_ts", "fired_ts", "atr_pct", "vol_mult", "loud")
LEDGER_OUTCOME_FIELDS = ("key", "entry", "entry_basis", "outcome", "r", "r_gross",
                         "cost_r", "exit_price", "exit_ts")


def evaluate_open(client=None, store: dict = None, now_ts: float = None,
                  max_eval: int = None, horizons: tuple = None,
                  path: str = None, timeframe: str = None,
                  per_hour: int = None) -> dict:
    store = load(path) if store is None else store
    now_ts = now_ts if now_ts is not None else time.time()
    max_eval = MAX_EVAL_PER_TICK if max_eval is None else max_eval
    hz = horizons or HORIZONS
    tf = timeframe or TIMEFRAME
    # Derived from the timeframe rather than passed separately, so the two can
    # never disagree about what an hour is.
    ph = per_hour if per_hour is not None else _per_hour(tf)
    done = {"settled": 0, "still_open": 0, "errors": 0}
    if client is None:
        return done
    longest = max(hz) * 3600
    # Least-recently-checked first. Sorted by age with a per-tick cap, the same
    # rows get looked at every tick and everything behind them starves — the
    # bug strategy4_outcomes had to learn twice.
    pending = sorted(store["open"].values(),
                     key=lambda t: (t.get("checked_ts") or 0, t.get("bar_ts") or 0))
    for row in pending[:max_eval]:
        # Nothing to learn until the longest horizon has actually elapsed.
        if now_ts - (row.get("bar_ts") or 0) / 1000.0 < longest + 3600:
            done["still_open"] += 1
            continue
        row["checked_ts"] = now_ts          # stamped before the call can fail
        try:
            candles = client.call("fetch_ohlcv", row["symbol"], tf,
                                  int(row["bar_ts"]), max(hz) * ph + 5)
        except Exception:  # noqa: BLE001 — a dead symbol must not stall the book
            done["errors"] += 1
            continue
        finally:
            time.sleep(PACE_SEC)
        closed = settle(row, candles, now_ts, hz, per_hour=ph)
        if not closed:
            done["still_open"] += 1
            continue
        store["open"].pop(row["key"], None)
        store["closed"].append(closed)
        _ledger("outcome", path, closed, LEDGER_OUTCOME_FIELDS)
        done["settled"] += 1
    if len(store["closed"]) > KEEP_CLOSED:
        store["closed"] = store["closed"][-KEEP_CLOSED:]
    return done


def tick(client=None, now_ts: float = None, horizons: tuple = None,
         path: str = None, timeframe: str = None) -> dict:
    store = load(path)
    done = evaluate_open(client, store, now_ts, horizons=horizons, path=path,
                         timeframe=timeframe)
    save(store, path)
    return {**done, "open": len(store["open"]), "closed": len(store["closed"])}


# ── the read ─────────────────────────────────────────────────────────────────
def stats(store: dict = None, horizons: tuple = None) -> dict:
    """Mean AND median forward % per horizon, from every settled row."""
    store = load() if store is None else store
    closed = store.get("closed") or []
    out = {"n": len(closed), "horizons": {}}
    for h in (horizons or HORIZONS):
        vals = [c.get(f"fwd_{h}h") for c in closed
                if isinstance(c.get(f"fwd_{h}h"), (int, float))]
        if not vals:
            # No rows yet is NOT "0.0%". A neutral default here would assert
            # the signal went nowhere, which is a claim about the market made
            # by an empty book.
            out["horizons"][h] = {"n": 0, "mean": None, "median": None,
                                  "up_pct": None}
            continue
        out["horizons"][h] = {
            "n": len(vals),
            "mean": round(statistics.fmean(vals), 3),
            "median": round(statistics.median(vals), 3),
            "up_pct": round(sum(1 for v in vals if v > 0) / len(vals) * 100, 1),
        }
    return out



def _tagged(m: dict) -> dict:
    """MEASURED plus `tag` / `short` / `short_en`, from its own CI."""
    import reality
    m = dict(m or {})
    t = reality.tag_from_ci(m.get("mean_r"), m.get("lo"), m.get("hi"),
                            m.get("n") or 0)
    zh, en = reality.short_words(t)
    m["tag"], m["short"], m["short_en"] = t, zh, en
    return m


def web_view(store: dict = None, limit: int = 20) -> dict:
    import vegas_reclaim as V
    store = load() if store is None else store

    def _one_per_symbol(rows):
        seen, out = set(), []
        for r in sorted(rows or [], key=lambda x: -(x.get("fired_ts") or 0)):
            s = r.get("symbol")
            if s and s not in seen:
                seen.add(s)
                out.append(r)
        return out

    open_rows = _one_per_symbol((store.get("open") or {}).values())
    open_syms = {r.get("symbol") for r in open_rows}
    recent = [r for r in _one_per_symbol(store.get("recent"))
              if r.get("symbol") not in open_syms]
    return {
        "recent": recent[:limit],
        "open": open_rows[:limit],
        "live": stats(store),
        # ONE VERDICT VOCABULARY across the four engine panels. zones and
        # flips carry a reality tag; these two carried only a 32-character
        # sentence, so the compact header chip would have said a different
        # KIND of thing here than there. Derived from this engine's own
        # interval, so it cannot drift from the numbers beside it.
        "measured": _tagged(V.MEASURED),
        "params": {
            "timeframe": V.TIMEFRAME, "vol_mult": V.VOL_MULT,
            "vol_loud": V.VOL_LOUD, "flip_window": V.FLIP_WINDOW,
            "min_atr_pct": V.MIN_ATR_PCT,
            "fast": V.FAST_EMA, "slow": V.SLOW_EMA, "trend": V.TREND_EMA,
        },
        "horizons": list(HORIZONS),
        "max_concurrent": MAX_CONCURRENT,
        "skipped_no_slot": int(store.get("skipped_no_slot") or 0),
        # Everything standing between this record and a live account, stated
        # on the page rather than left in a docstring. A number without its
        # assumptions cannot be checked against a real fill.
        "basis": {
            "entry": ("發出警報那一刻的價格（" + __import__("strategy4_outcomes").FIRE_SINCE +
                      " 起；之前的紀錄用下一根 K 的開盤價）。N 小時 = 警報後至少 N 小時收盤的那根 K"),
            "sl": f"進場價 − {SL_ATR_MULT}×ATR",
            "tp": f"停損距離 × {TP_R}",
            "cap": f"最多同時 {MAX_CONCURRENT} 筆（滿了就跳過並計數）",
            "tie": "同一根 K 同時碰到停損和停利 → 算停損",
            "hold": f"{TRACK_HOURS:.0f} 小時內沒觸發就用最後收盤價結算",
            "costs": __import__("trade_costs").describe(),
            "not_modelled": __import__("trade_costs").funding_note("vegas"),
        },
    }
