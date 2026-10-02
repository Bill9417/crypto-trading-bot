"""
📮 What happened AFTER we said something — the alert follow-through ledger.

THE GAP THIS FILLS. Every scored engine here (zones, flips, S2, S5–S8) has an
outcome book. The ALERT-ONLY detectors never had one: crowd_radar's own
docstring says "NOT a signal. Never scored against forward returns here", and
the whale tracker deliberately ships no win rate. They fire into Telegram and
onto the dashboard, and nothing has ever asked whether the price went the way
the alert implied. crowd_radar_state.json has stored `px` and `ts` on its last
200 alerts for months and nothing has ever read them back.

WHY IT MATTERS MORE THAN ANOTHER DETECTOR. The rival product this was written
beside (數據獵手) puts "方向確認後 ▲3.85%" on individual alert cards — the
follow-through of ONE call, shown while it is still open, with no aggregate
anywhere in the product. That is the numerator without the denominator: the
cards that went the right way are self-selecting advertisements. This module
keeps the denominator. Same number on the card, plus the distribution behind
it, plus a null.

────────────────────────────────────────────────────────────────────────────
THE NULL IS A ROTATION, NOT A SHUFFLE, and that is the whole statistical
content of this file.

Alerts CLUSTER: one market-wide dump fires forty `longs_closing` rows inside a
minute. Forty rows that all observe the same hour of the same market are not
forty independent observations, and a null that draws forty INDEPENDENT random
hours has far less variance than the real sample does. Compared against it,
ordinary market noise looks like significance. This project has already been
burned by treating overlapping windows as independent (see crowd_radar's "a
rank is NOT a p-value").

So the null asks a different question: **what if every alert had fired N hours
earlier?** Each row stores the same-duration return at a fixed ladder of lags
behind its own timestamp. Rotation r is "sample r from every row" — the whole
alert schedule slid back r×LAG hours, spacing and clustering intact. The
spread ACROSS rotations is then an honest error bar, because each rotation is
one draw of a correlated world rather than n independent draws.

WHAT IS AND IS NOT CLAIMED
  · A settled row is a fact: this price, that price, this many hours apart.
  · `edge` (real minus null) is a comparison against the same coins over the
    same span in the same direction, and it is the only number here worth
    reading. A raw +2% mean during a week the whole market rose +2% is not an
    edge and this file will not print it as one.
  · Direction 0 means the detector made NO directional claim. Those rows are
    RECORDED and never scored — scoring them as 0.0% would assert the price
    did not move, which is this repo's most-repeated bug.
  · Nothing here is a p-value.
"""
import paths
import atomic_io
import contextlib
import fcntl
import json
import os
import statistics as _st
import threading
import time

_DIR = os.path.dirname(os.path.abspath(__file__))
STORE_FILE = paths.data("followthrough.json")

# The record IS the deliverable, so this is generous and prunes SETTLED rows
# first — an unsettled row still owes an answer and is never dropped for age.
KEEP = int(os.getenv("FT_KEEP", "12000"))

# Horizons, hours. 1h is what an intraday alert implicitly promises; 24h is
# long enough that a single wick cannot carry it.
HORIZONS = tuple(float(x) for x in os.getenv("FT_HORIZONS", "1,4,24").split(","))
MAX_H = max(HORIZONS)

# The rotation ladder: LAG_H apart, ROTATIONS deep. 12 × 6h = three days back.
LAG_H = float(os.getenv("FT_LAG_H", "6"))
ROTATIONS = int(os.getenv("FT_ROTATIONS", "12"))

TIMEFRAME = os.getenv("FT_TF", "15m")
TF_SEC = 900.0
# ts − ROTATIONS×LAG_H … ts + MAX_H, plus slack.
BARS = int(((ROTATIONS * LAG_H + MAX_H + 6) * 3600.0) / TF_SEC) + 20

# One symbol may not fire the same kind twice inside this. Without it a coin
# that sits over the gate for an hour books twelve rows for one event and its
# outcome is counted twelve times.
COOLDOWN_S = float(os.getenv("FT_COOLDOWN_S", "3600"))

MAX_SETTLE_PER_TICK = int(os.getenv("FT_SETTLE_PER_TICK", "40"))
PACE_S = float(os.getenv("FT_PACE_S", "0.12"))

# Display names. A kind missing from here still records — it shows its raw key
# rather than being dropped, the same way trade_log handles a new source.
KINDS = {
    "oi_radar": ("OI 異常", "OI radar"),
    "thrust": ("隧道上方爆量", "Vol thrust"),
    "whale": ("巨鯨動向", "Whale moves"),
    "liq": ("清算瀑布", "Liquidation cascade"),
    "eth_mom": ("ETH 動能", "ETH momentum"),
    "mover": ("急拉急殺", "Pump radar"),
    # 👀 每日觀察清單's own claim, which is NOT any one engine's. The card
    # says "N independent engines flagged this coin"; each of those engines
    # already owns (or is denied) a record of its own, and none of them has
    # ever been asked whether AGREEING with the others pays. That compound
    # claim is what this kind measures — a coin the moment it reached N
    # engines — so it is a new question rather than a second copy of an
    # existing book. `meta.engines` carries N, so the record can be split by
    # breadth and the ranking on the card can be checked against it.
    "watch": ("觀察清單共振", "Watchlist agreement"),
}


def label(kind: str) -> tuple:
    return KINDS.get(kind, (kind, kind))


def _blank() -> dict:
    return {"rows": [], "since": time.time()}


# ── one writer at a time ────────────────────────────────────────────────────
# Four threads of the S2 scanner write this file (the sweep, the OI radar, the
# whale tracker, the watchlist) and each did load → append → save with no lock.
# Two overlapping saves shared one temp name, interleaved inside it, and moved
# the result into place; load() could not parse it, answered "empty", and the
# next save made that permanent. The ledger was wiped that way on 2026-09-21,
# 09-23 and 09-28 (see atomic_io). Hold this across any load → change → save:
# a thread lock for this process, an flock for the others (the restore tool).
_TLOCK = threading.RLock()
_DEPTH = threading.local()


@contextlib.contextmanager
def locked(path: str = None):
    with _TLOCK:
        depth = getattr(_DEPTH, "n", 0)
        fh = None
        if depth == 0:                       # flock is per open file: take it once
            fh = open((path or STORE_FILE) + ".lock", "a+")
            fcntl.flock(fh, fcntl.LOCK_EX)
        _DEPTH.n = depth + 1
        try:
            yield
        finally:
            _DEPTH.n = depth
            if fh is not None:
                fcntl.flock(fh, fcntl.LOCK_UN)
                fh.close()


def load(path: str = None) -> dict:
    p = path or STORE_FILE
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f) or {}
    except FileNotFoundError:
        return _blank()                      # a missing ledger is an empty ledger
    except ValueError as exc:
        # An UNREADABLE ledger is not an empty one. Answering "empty" here is
        # what turned one bad write into three wiped records: the next save
        # wrote the blank over the evidence. Set the file aside for recovery
        # and start clean, loudly.
        bad = f"{p}.corrupt-{int(time.time())}"
        try:
            os.replace(p, bad)
        except OSError:
            pass
        print(f"[followthrough] ledger unreadable ({exc}) — kept as {os.path.basename(bad)}")
        return _blank()
    except OSError as exc:
        # Could not READ it (not "it is bad"): never let a save follow.
        print(f"[followthrough] ledger not readable right now: {exc}")
        d = _blank()
        d["_unreadable"] = True
        return d
    d.setdefault("rows", [])
    d.setdefault("since", time.time())
    return d


def save(store: dict, path: str = None) -> None:
    if store.get("_unreadable"):
        print("[followthrough] not saving: the ledger could not be read, and a "
              "blank written over it would erase it")
        return
    rows = store.get("rows") or []
    if len(rows) > KEEP:
        # Settled rows go first; an unsettled row still owes an answer.
        settled = [r for r in rows if r.get("done")]
        live = [r for r in rows if not r.get("done")]
        settled.sort(key=lambda r: r.get("ts") or 0)
        store["rows"] = (settled[len(rows) - KEEP:] + live) if len(live) < KEEP \
            else live[-KEEP:]
    p = path or STORE_FILE
    tmp = atomic_io.tmp_path(p)
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(store, f)
        os.replace(tmp, p)
    except Exception as exc:  # noqa: BLE001 — bookkeeping never breaks an alert
        print(f"[followthrough] save failed: {exc}")


def key_of(kind: str, symbol: str, ts: float, tag: str = "") -> str:
    """The cooldown key: one row per coin per detector per hour.

    `tag` splits that bucket when two DIFFERENT events of the same kind can
    legitimately land inside one hour. The watchlist is the case: a coin can
    reach two engines at 10:05 and three at 10:40, and those are two distinct
    claims about two different prices. Without the tag the second is silently
    dropped as a repeat of the first, and the breadth the card ranks by would
    never appear in the record. Empty by default, so every existing kind keeps
    exactly the key it had.
    """
    return f"{kind}|{symbol}|{int(ts // COOLDOWN_S)}" + (f"|{tag}" if tag else "")


def note(kind: str, symbol: str, px: float, direction: int,
         ts: float = None, meta: dict = None, store: dict = None,
         tag: str = "") -> bool:
    """Record that we said something about `symbol` at `px`.

    `direction` is +1 if the alert implies up, −1 if down, and **0 if the
    detector makes no directional claim**. Zero is not a third opinion: those
    rows are kept for the count and never scored, because turning "we did not
    say" into a 0.0% return asserts the price stayed still.

    Fail-soft by construction. A ledger line is bookkeeping and losing one must
    never interfere with an alert actually being sent.
    """
    try:
        px = float(px)
    except (TypeError, ValueError):
        return False
    if not px or px <= 0 or not symbol:
        return False           # no anchor price = nothing to measure against
    ts = float(ts if ts is not None else time.time())
    if store is not None:
        return _append(store, kind, symbol, px, direction, ts, meta, tag)
    with locked():
        store = load()
        added = _append(store, kind, symbol, px, direction, ts, meta, tag)
        if added:
            save(store)
        return added


def _append(store, kind, symbol, px, direction, ts, meta, tag) -> bool:
    k = key_of(kind, symbol, ts, tag)
    if any(r.get("key") == k for r in store["rows"]):
        return False           # same coin, same detector, same hour
    store["rows"].append({
        "key": k, "kind": kind, "symbol": symbol, "px": px,
        "dir": int(direction), "ts": ts, "meta": meta or {},
        "done": False, "bars": None,
    })
    return True


def _px_at(bars: list, t: float):
    """Close of the last bar at or before `t`, or None outside the series.

    None, never the nearest available bar. Snapping a 24h horizon to whatever
    the series happens to end on would silently shorten the hold and report it
    at full length.
    """
    if not bars or t < bars[0][0] or t > bars[-1][0] + TF_SEC:
        return None
    lo, hi = 0, len(bars) - 1
    if t >= bars[hi][0]:
        return bars[hi][1]
    while lo < hi:
        m = (lo + hi + 1) // 2
        if bars[m][0] <= t:
            lo = m
        else:
            hi = m - 1
    return bars[lo][1]


def _move(bars: list, t0: float, hours: float):
    """Signed-free percent move over `hours` starting at t0, bar to bar.

    BAR TO BAR ON BOTH ENDS, deliberately — including for the real reading,
    whose exact alert price is stored separately. The null is computed from
    bars, so measuring the real leg from a tick price and the null leg from a
    bar close would compare two different quantities and put the difference
    into `edge`.
    """
    a = _px_at(bars, t0)
    b = _px_at(bars, t0 + hours * 3600.0)
    if a is None or b is None or a <= 0:
        return None
    return (b / a - 1.0) * 100.0


def _score_row(row: dict, bars: list, now_ts: float) -> bool:
    """Fill whatever horizons the data can support. True when nothing is left.

    Partial settlement is deliberate: the 1h reading is useful hours before the
    24h one exists, and a row that reports 1h while 24h is still None says
    exactly that.
    """
    d, t0 = row.get("dir") or 0, row["ts"]
    done = True
    for h in HORIZONS:
        rk, nk = f"r_{h:g}h", f"n_{h:g}h"
        if _answered(row, h):
            continue
        if now_ts < t0 + h * 3600.0:
            done = False                      # not old enough yet
            continue
        raw = _move(bars, t0, h)
        if raw is None:
            # Old enough but unmeasurable — mark it so the settler stops
            # retrying forever, and so the count of what could NOT be scored
            # stays visible rather than looking like it was never due.
            row[rk + "_x"] = True
            continue
        row[rk] = round(raw * (d if d else 1), 4) if d else None
        row[rk + "_raw"] = round(raw, 4)
        if d:
            # THE ROTATION NULL: the same alert, r×LAG_H hours earlier, with
            # every other alert moved by the same amount. Stored per row; the
            # rotation is reassembled at stats() time by taking sample r from
            # every row, which is what keeps the clustering intact.
            samples = []
            for j in range(1, ROTATIONS + 1):
                m = _move(bars, t0 - j * LAG_H * 3600.0, h)
                samples.append(round(m * d, 4) if m is not None else None)
            row[nk] = samples
    return done


def _ohlcv(client, sym: str, limit: int):
    """Bars, through whichever client shape was handed in.

    market_data.SafeBinanceClient rate-limits and retries behind .call(); a
    bare ccxt exchange exposes the method directly. Supporting both means the
    settler can be driven from the scanner loop (which owns a paced client)
    and from a lab script, without a second copy of the pacing logic.
    """
    if hasattr(client, "call"):
        return client.call("fetch_ohlcv", sym, TIMEFRAME, None, limit)
    return client.fetch_ohlcv(sym, TIMEFRAME, limit=limit)


def _markets(client):
    ex = getattr(client, "exchange", client)
    if not getattr(ex, "markets", None):
        try:
            ex.load_markets()
        except Exception:  # noqa: BLE001
            return {}, {}
    return (getattr(ex, "markets", None) or {},
            getattr(ex, "markets_by_id", None) or {})


def market_symbol(client, sym: str):
    """The venue symbol for a row, or None if this venue does not list it.

    Rows arrive in three shapes: a unified ccxt symbol from some scanners
    ("SOL/USDT:USDT"), a RAW EXCHANGE ID from crowd_radar, which talks to
    fapi.binance.com directly and stores "SOLUSDT", and a bare base from the
    whale feed, which follows Hyperliquid and names coins this venue may not
    list at all.

    ⚠️ RESOLVED THROUGH THE EXCHANGE'S OWN ID MAP, not by string surgery.
    `markets_by_id` is what ccxt itself uses to turn "SOLUSDT" into
    "SOL/USDT:USDT"; splitting the string by hand gets "SOLUSD" + "T" wrong on
    the first coin-margined pair it meets, and guessing "<base>/USDT:USDT" for
    a name this venue does not carry is the move that once sized a live order
    344x wrong. A base that does not resolve returns None and its row is
    marked unmeasurable rather than scored against whatever else answers to
    that string.
    """
    if not sym:
        return None
    markets, by_id = _markets(client)
    if "/" in sym:
        # A unified symbol still has to be LISTED on this venue. Returning it
        # unchecked made every Binance-only coin (SPELL, DOGS, …) fail its
        # price fetch on every pass and stay open forever — and since the
        # settler takes the OLDEST open rows first, 301 of them sat at the
        # head of the queue on 2026-10-01 while new alerts waited behind them.
        # Unknown markets (they failed to load) still get the old benefit of
        # the doubt.
        return sym if (not markets or sym in markets) else None
    hit = by_id.get(sym)
    if hit:
        # ccxt maps an id to a LIST when several markets share it (spot and
        # a dated future). Prefer the perpetual swap, which is what every
        # detector here is reading.
        cands = hit if isinstance(hit, list) else [hit]
        for m in cands:
            if isinstance(m, dict) and m.get("swap") and m.get("symbol"):
                return m["symbol"]
        for m in cands:
            if isinstance(m, dict) and m.get("symbol"):
                return m["symbol"]
    for cand in (f"{sym}/USDT:USDT", f"{sym}USDT"):
        if cand in markets:
            return cand
    return None


def _answered(row: dict, h: float) -> bool:
    """Has this horizon been resolved, either way?

    Keyed on the RAW move, not the signed one. A direction-0 row (the detector
    made no directional claim) never receives a signed `r_*` value, so testing
    that field left those rows permanently due — the same livelock as `_due`,
    one branch over.
    """
    rk = f"r_{h:g}h"
    return (rk + "_raw") in row or (rk + "_x") in row


def _due(row: dict, now_ts: float) -> bool:
    """Is there anything about this row we could learn RIGHT NOW?

    ⚠️ Not "is it older than the shortest horizon". That was the first version
    and it made the settler livelock: every row past 1h answered yes forever,
    so the oldest MAX_SETTLE_PER_TICK rows were re-fetched every pass, none of
    them could finish (their 24h horizon was still hours away), and rows 41+
    never got their 1h reading at all. `pending` sat at 140 through thirty
    passes while the same forty symbols were re-downloaded.

    A row is due only when some horizon has ARRIVED and is still unanswered.
    """
    if row.get("done"):
        return False
    for h in HORIZONS:
        if not _answered(row, h) and now_ts >= row["ts"] + h * 3600.0:
            return True
    return False


def settle(client=None, store: dict = None, now_ts: float = None) -> dict:
    """Fill in what the price did. Batched one request per SYMBOL, not per row.

    A busy hour books forty rows across twelve coins; scoring them row by row
    would be forty requests for twelve series.
    """
    now_ts = now_ts if now_ts is not None else time.time()
    own = store is None
    store = load() if own else store
    pending = [r for r in store["rows"] if _due(r, now_ts)]
    pending.sort(key=lambda r: r["ts"])
    out = {"checked": 0, "settled": 0, "errors": 0, "unlisted": 0, "pending": len(pending)}
    if not pending:
        return out
    if client is None:
        import strategy3_exec as X
        client = X.client()

    by_sym: dict = {}
    touched: list = []
    for r in pending[:MAX_SETTLE_PER_TICK]:
        m = market_symbol(client, r.get("symbol"))
        if not m:
            # Not listed here. Mark every horizon unmeasurable so the settler
            # stops retrying it forever, and so the row still shows up in the
            # count of what could not be scored.
            for hh in HORIZONS:
                r[f"r_{hh:g}h_x"] = True
            r["done"] = True
            r["unlisted"] = True
            # Counted apart from errors: a coin this venue does not list is a
            # known, final answer, and lumping it in made every pass read
            # "errors 1" while nothing was wrong.
            out["unlisted"] += 1
            touched.append(r)
            continue
        r["msym"] = m          # resolved once, so a card can show COTI not COTIUSDT
        by_sym.setdefault(m, []).append(r)

    for sym, rows in by_sym.items():
        try:
            k = _ohlcv(client, sym, BARS)
            bars = [(int(b[0]) / 1000.0, float(b[4])) for b in k]
        except Exception as exc:  # noqa: BLE001 — one dead symbol never stops a settle
            print(f"[followthrough] {sym}: price fetch failed: {str(exc)[:120]}")
            out["errors"] += 1
            continue
        finally:
            time.sleep(PACE_S)
        for r in rows:
            out["checked"] += 1
            touched.append(r)
            try:
                if _score_row(r, bars, now_ts):
                    r["done"] = True
                    out["settled"] += 1
            except Exception as exc:  # noqa: BLE001
                print(f"[followthrough] {sym}: {exc}")
                out["errors"] += 1
    if own and touched:
        # The fetches above take seconds and ran on a SNAPSHOT, off the lock,
        # so an alert being recorded never waits on them. The answers are
        # merged into a fresh load: saving the snapshot itself would erase
        # every row appended while the prices were being fetched.
        with locked():
            fresh = load()
            by_key = {r.get("key"): r for r in fresh["rows"]}
            for r in touched:
                cur = by_key.get(r.get("key"))
                if cur is not None:
                    cur.update(r)            # the settler only ever ADDS fields
            save(fresh)
    return out


def tick(client=None, now_ts: float = None) -> dict:
    return settle(client=client, now_ts=now_ts)



def _mean(v):
    return _st.mean(v) if v else None


# Rank → verdict. Deliberately coarser than reality.py's interval vocabulary,
# because a 12-rotation rank cannot support a finer claim: beating every
# rotation is roughly 1-in-13, which is "probably", never "is".
def _verdict(beat: int, n_rot: int, n: int) -> str:
    if n < 30 or n_rot < 4:
        return "too few"
    if beat >= n_rot:
        return "probably positive"
    if beat <= 0:
        return "probably negative"
    return "no edge"


def stats(kind: str = None, hours: float = None, store: dict = None,
          since: float = None, where=None) -> dict:
    """The distribution behind the cards, and the null it has to beat.

    THE VERDICT IS A RANK, NOT A p-VALUE. With ROTATIONS rotations the finest
    statement available is "the real schedule beat k of ROTATIONS alternative
    schedules"; at 12 that is a resolution of 1/13 ≈ 7.7%. Printing a
    t-interval instead would be arithmetic on overlapping, clustered
    observations — the mistake this module's docstring exists to avoid.
    """
    store = store if store is not None else load()
    h = hours if hours is not None else max(HORIZONS)
    rk, nk = f"r_{h:g}h", f"n_{h:g}h"
    rows = [r for r in store["rows"]
            if (kind is None or r.get("kind") == kind)
            and (since is None or r.get("ts", 0) >= since)
            # `where` cuts the SAME ledger into sub-populations — the
            # watchlist's 2-engine rows against its 3-engine rows, say. It
            # filters and never computes, so a slice cannot arrive at a number
            # by a different route than the whole: same rows, same rotations,
            # same verdict function, fewer of them.
            and (where is None or where(r))]

    scored = [r for r in rows if r.get(rk) is not None]
    real = [r[rk] for r in scored]
    # Rotation j is sample j from EVERY row — the whole alert schedule slid
    # back j×LAG_H hours. Rows missing that sample drop out of that rotation
    # only; a row short of history must not silently shrink every rotation.
    rot = []
    for j in range(ROTATIONS):
        vals = [r[nk][j] for r in scored
                if isinstance(r.get(nk), list) and j < len(r[nk])
                and r[nk][j] is not None]
        if len(vals) >= max(10, 0.5 * len(scored)):
            rot.append(_st.mean(vals))

    rmean = _mean(real)
    nmean = _mean(rot)
    beat = sum(1 for x in rot if rmean is not None and rmean > x)
    tag = _verdict(beat, len(rot), len(real))
    zh, en = None, None
    try:
        import reality
        zh, en = reality.short_words(tag)
    except Exception:  # noqa: BLE001 — a missing vocabulary loses the word, not the number
        pass

    return {
        "kind": kind, "hours": h,
        "n_alerts": len(rows),
        "n": len(real),
        # Recorded but deliberately unscored: the detector made no directional
        # claim. Reported so the gap between "we said 40 things" and "we can
        # score 12 of them" is on the page rather than implied.
        "n_no_direction": sum(1 for r in rows if not r.get("dir")),
        "n_unmeasurable": sum(1 for r in rows if r.get(rk + "_x")),
        "n_waiting": sum(1 for r in rows
                         if not r.get("done") and r.get(rk) is None
                         and not r.get(rk + "_x")),
        "mean": round(rmean, 4) if rmean is not None else None,
        "median": round(_st.median(real), 4) if real else None,
        "win": round(100.0 * sum(1 for x in real if x > 0) / len(real), 1)
               if real else None,
        "null_mean": round(nmean, 4) if nmean is not None else None,
        "null_lo": round(min(rot), 4) if rot else None,
        "null_hi": round(max(rot), 4) if rot else None,
        "rotations": len(rot),
        "beat": beat,
        "edge": round(rmean - nmean, 4)
                if (rmean is not None and nmean is not None) else None,
        "tag": tag, "zh": zh, "en": en,
    }


def best_horizon(store: dict = None, kind: str = None) -> float:
    """The horizon with the most settled rows, optionally for ONE kind.

    The page opened on the LONGEST horizon and showed an empty board while the
    ledger held 140 scored rows — every alert was younger than 24h. A default
    that shows nothing reads as "this does not work yet", which is a different
    claim from "not enough time has passed".

    `kind` matters wherever a single detector's record is shown on its own: the
    ledger-wide answer is dominated by whichever kind fires most, so a young
    kind gets handed a horizon none of its own rows has reached and reports
    "nothing has settled" beside a heading that names an hour it never used.
    """
    store = store if store is not None else load()
    rows = [r for r in store["rows"] if kind is None or r.get("kind") == kind]
    best, n_best = max(HORIZONS), -1
    for h in HORIZONS:
        rk = f"r_{h:g}h"
        n = sum(1 for r in rows if r.get(rk) is not None)
        if n > n_best:
            best, n_best = h, n
    return best


def board(store: dict = None, hours: float = None) -> dict:
    """Every kind that has ever fired, each with its own record."""
    store = store if store is not None else load()
    if hours is None:
        hours = best_horizon(store)
    kinds = []
    for k in sorted({r.get("kind") for r in store["rows"] if r.get("kind")}):
        s = stats(k, hours=hours, store=store)
        zh, en = label(k)
        s.update({"zh": zh, "en": en, "key": k,
                  "verdict_zh": s.pop("zh", None), "verdict_en": s.pop("en", None)})
        kinds.append(s)
    kinds.sort(key=lambda s: (-(s["n"] or 0), s["key"]))
    return {
        "since": store.get("since"),
        # Spans the record does NOT cover, and why (labs/restore_followthrough):
        # a restored record that hid its holes would claim a completeness it
        # does not have.
        "gaps": store.get("gaps") or [],
        "total": len(store["rows"]),
        "horizons": list(HORIZONS),
        "hours": hours if hours is not None else max(HORIZONS),
        "lag_h": LAG_H, "rotations": ROTATIONS,
        "kinds": kinds,
    }


def recent(kind: str = None, limit: int = 40, store: dict = None) -> list:
    """The cards themselves, newest first — what we said and what happened."""
    store = store if store is not None else load()
    rows = [r for r in store["rows"]
            if kind is None or r.get("kind") == kind]
    rows.sort(key=lambda r: r.get("ts") or 0, reverse=True)
    out = []
    for r in rows[:limit]:
        zh, en = label(r.get("kind"))
        out.append({
            "key": r.get("key"), "kind": r.get("kind"), "zh": zh, "en": en,
            "symbol": r.get("symbol"),
            # From the RESOLVED ccxt symbol where we have one. Chopping a
            # known quote off the raw id ("COTIUSDT" → "COTI") is the string
            # surgery market_symbol() exists to avoid, and it gets the first
            # coin-margined pair wrong.
            "base": ((r.get("msym") or r.get("symbol") or "").split("/")[0]),
            "px": r.get("px"), "dir": r.get("dir"), "ts": r.get("ts"),
            "meta": r.get("meta") or {},
            "done": bool(r.get("done")),
            **{f"r_{h:g}h": r.get(f"r_{h:g}h") for h in HORIZONS},
        })
    return out


def live_move(row: dict, price: float):
    """"Since we flagged this" for a card, from the exact alert price.

    NOT the same quantity as r_1h/r_24h and never averaged with them: those
    are bar-to-bar so they can be compared against a bar-to-bar null, while
    this is one tick against one tick and has no null at all. It is a fact
    about one card, which is exactly what the rival product shows and all it
    shows.
    """
    a, d = row.get("px"), row.get("dir") or 0
    if not a or not price or not d:
        return None
    return round((float(price) / float(a) - 1.0) * 100.0 * d, 2)
