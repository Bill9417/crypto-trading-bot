"""📐 中樞 — 缠論 structure on crypto perps, daily.

WHAT THIS BOARD IS FOR, stated before anything else, because the honest answer
is not the flattering one.

MEASURED, re-run 2026-09-14 in labs/czsc_lab.py: 710 三買/三賣 signals over 111
USDT perps, net of fees, slippage and daily funding, on the 600-bar trailing
window this board reads. The rule does not merely fail to beat a random day in
the same coin — it LOSES to one:

    horizon   三買/三賣   random day   coin-flip side   +control
       5       -1.08       -0.10         -0.46          -0.56
      10       -1.49       +0.23         -0.76          -0.47
      20       -1.35       +2.29         +0.06          +0.87
      40       +1.02       +3.89         -0.02          +3.45

    edge over the null, paired per signal, day-clustered:
       5d  -1.01%  [-2.70, +0.64]      20d  -3.66%  [-7.01, -0.09]  clear of 0
      10d  -1.76%  [-3.89, +0.36]      40d  -2.78%  [-7.47, +2.10]

Negative at every horizon, and at 20 days the interval excludes zero. Even the
+1.02% at 40 days is worse than simply holding the same coin from a nearby
random day (+3.89%). n is small and the intervals are wide — what is NOT in
doubt is the sign.

⚠️ EARLIER RUNS ARE SUPERSEDED, AND ONE OF THEM WAS ON THIS CARD.

The run before this one read n=8,401 and printed -0.21/-0.61/-1.03/-1.26. It
was measuring a population this board never showed. The lab had its OWN notion
of "a new signal" — a 中樞 whose float band had not been seen before — while
signal() asks whether a structure overlaps anything in the same window minus
its newest bar. A trailing window re-cuts its strokes when the leading bar
drops out of 包含處理, so the band shifts by a hair every bar and the lab
booked the same hub again and again: 25 events on one fixture where the board
fires 2, with 13 of 24 consecutive events being one structure. n was never a
count of setups. It was a count of the BARS a setup survived, which also
weighted the book toward the breakouts that happened to hold.

There is no second implementation now — walk() calls signal(). Three other
things were fixed on the way here, each of which also moved the number:

  · the study walked an EXPANDING view from bar 0 while the board read a
    trailing window (a hub at 62422-70937 for the study, 64936-76054 for the
    card — two different objects).
  · fwd() clamped a horizon that ran off the end, so 2.1% of real signals were
    scored over a shorter hold than the null, which was never clipped.
  · the random-day null drew from the WHOLE history, so a signal in a strong
    year was scored against an average of every year. On 台股 that alone
    produced -2.47%/trade in 2019 and +9.63% in 2026 for one unchanged rule.
  · the "edge over the null" line subtracted two independently filtered means,
    called itself paired, and shipped with no interval at all.

台股 was tested too (TW50, 10y, back-adjusted, 0.585% round trip): every
interval straddles zero, and nothing survives dropping three names of 49.

SO WHY SHIP A PANEL AT ALL. Because the ENTRY failing does not make the
STRUCTURE useless, and the two are different claims. Every other engine on this
dashboard reads price through an indicator (RSI, EMA, ATR, funding, OI) or off
a swing high somebody picked a lookback for. 中樞 is the one region on the
chart defined by the market's own overlap — where price actually spent time —
and no panel here can currently say whether a coin is inside its range, above
it, or below it. That is a FACT about the tape, it is new information on this
page, and it is not a trade recommendation.

So the board leads with the reading (每個幣現在在哪) and marks 三買/三賣 as
events, with the measurement above in the drawer. It never says "buy".
"""
import atomic_io
import os
import time

import czsc_core as Z

TIMEFRAME = "1d"
# ⚠️ MEASURED, not guessed — the first version said "160 closed days is ~25
# strokes and a handful of hubs" and that was wrong by 4x. On real daily bars:
#
#     160 bars ->  6 strokes, 1 hub
#     200 bars ->  9 strokes, 1 hub
#     600 bars -> 33 strokes, 6 hubs
#
# One hub is not a structure, it is an accident of where the window started:
# the SAME series read over its full history put the last hub at 62422-70937
# and over a trailing 199 bars at 64936-76054. A board drawing the second while
# quoting a study run on the first is describing two different objects.
# 300 is the floor at which a symbol has more than one completed hub;
# WINDOW is what both the live sweep and labs/czsc_lab.py actually read.
MIN_BARS = int(os.getenv("CZSC_MIN_BARS", "300"))
# THE WINDOW IS PART OF THE MEASUREMENT. Change it here and the lab changes
# with it, because the lab imports this constant rather than choosing its own.
WINDOW = int(os.getenv("CZSC_WINDOW", "600"))

STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "czsc_state.json")
# A daily engine: a 三買 stays interesting for days, not hours.
RETAIN_HOURS = float(os.getenv("CZSC_RETAIN_HOURS", "120"))
MAX_KEEP = 120
TOP_N = int(os.getenv("CZSC_TOP_N", "8"))

# Straight from labs/czsc_lab.py. NOT retyped prose — the numbers the card
# shows are these, so the card cannot drift from the study.
MEASURED = {
    # labs/czsc_lab.py, re-run 2026-09-14. The lab REPLAYS signal() bar by bar,
    # so these are exactly the events this board fires — see the note below.
    "n": 710, "symbols": 111, "bars": 175552, "years": 3.4,
    "window": 600,
    "cost_note": "已扣手續費 0.055%/邊 + 滑價 10bp/邊 + 資金費 0.03%/天",
    # horizon -> real, random-day null, coin-flip side, positive control
    "rows": [
        {"h": 5, "real": -1.08, "null": -0.10, "coin": -0.46, "ctrl": -0.56},
        {"h": 10, "real": -1.49, "null": +0.23, "coin": -0.76, "ctrl": -0.47},
        {"h": 20, "real": -1.35, "null": +2.29, "coin": +0.06, "ctrl": +0.87},
        {"h": 40, "real": +1.02, "null": +3.89, "coin": -0.02, "ctrl": +3.45},
    ],
    # THE DECISIVE NUMBER, paired per signal and day-clustered: the rule minus
    # the same coin on a nearby random day. Negative at every horizon.
    "edge": [
        {"h": 5, "d": -1.01, "lo": -2.70, "hi": +0.64},
        {"h": 10, "d": -1.76, "lo": -3.89, "hi": +0.36},
        {"h": 20, "d": -3.66, "lo": -7.01, "hi": -0.09},
        {"h": 40, "d": -2.78, "lo": -7.47, "hi": +2.10},
    ],
    "verdict_zh": "進場訊號實測沒有優勢：贏不過同一檔隨機挑一天，也跟擲硬幣選邊一樣。",
    "verdict_en": ("The entry measured no edge: it does not beat a random day "
                   "in the same coin, and matches a coin-flip on side."),
    "short_zh": "只做觀察", "short_en": "observation only",
}


def structures(rows: list) -> list:
    """Every 三買/三賣 visible in `rows` as of its last bar.

    三買: a 中樞 exists, the next stroke sits ENTIRELY ABOVE it, and the
    pullback after that never gets back inside. 三賣 is the mirror.

    ⚠️ THE SIDE IS WHICH SIDE OF THE HUB THE STROKE SITS ON, never the
    stroke's own up/down. An UP stroke can sit entirely BELOW the hub — price
    fell out of the range and then bounced without getting back in. Testing
    `dir` instead rejected 930 of 961 cases in the lab and left 56 signals in
    a 175k-bar corpus, 47 of them short; the skew was the bug announcing
    itself.
    """
    a = Z.analyse(rows)
    bis, zs = a["bis"], a["zs"]
    out = []
    for h in zs:
        b = h["b"]
        if b + 2 >= len(bis):
            continue
        leave, back = bis[b + 1], bis[b + 2]
        if leave["lo"] >= h["zg"] and back["lo"] > h["zg"]:
            side = "long"
        elif leave["hi"] <= h["zd"] and back["hi"] < h["zd"]:
            side = "short"
        else:
            continue
        out.append({
            "side": side, "zg": h["zg"], "zd": h["zd"], "hub_n": h["n"],
            "push": ((leave["hi"] - h["zg"]) if side == "long"
                     else (h["zd"] - leave["lo"])) / max(1e-12, h["zg"] - h["zd"]),
        })
    return out


def _key(s) -> tuple:
    return (s["side"], round(s["zg"], 12), round(s["zd"], 12))


def same_structure(a: dict, b: dict, overlap: float = 0.8) -> bool:
    """Is this the SAME 中樞 as that one, seen through a window that moved?

    ⚠️ THE BUG THIS EXISTS FOR, and it reached the shipped card. A hub is
    identified by its band, and both this module and the lab read a TRAILING
    window — so when the window advances one bar the leading bar drops out of
    包含處理, the strokes re-cut, and ZG/ZD shift by a hair. Compared by exact
    float, that is a brand-new structure every bar for a hub the market never
    changed.

    Measured on tests/fixtures/czsc_btc.json: the lab dated 25 "events" where
    signal() fired 2 over the identical bars, and 13 of 24 consecutive lab
    events were the same band. So MEASURED's n was never a count of setups —
    it was a count of the bars a setup survived, which also weighted the book
    toward the breakouts that held.

    Same side, and bands overlapping by most of their height, is one object.
    LIVES HERE so the lab imports it rather than keeping a second copy: the
    two must agree about what a signal IS, or the card prints a study of a
    different population than the board shows.
    """
    if a["side"] != b["side"]:
        return False
    alo, ahi = min(a["zd"], a["zg"]), max(a["zd"], a["zg"])
    blo, bhi = min(b["zd"], b["zg"]), max(b["zd"], b["zg"])
    lo, hi = max(alo, blo), min(ahi, bhi)
    if hi <= lo:
        return False
    span = min(ahi - alo, bhi - blo)
    return span > 0 and (hi - lo) / span >= overlap


def reading(daily: list) -> dict:
    """Where this coin sits relative to its CURRENT 中樞 — the board's point.

    Returned for every symbol scanned, not only the ones that fire, because
    "inside the range" is as much of an answer as "broke out of it".

    None for `zs`/`pos` when there is no completed hub yet. NOT zero, and not
    "inside": a coin whose structure has not formed has not told us anything,
    and rendering that as a neutral reading is the fabricated-zero shape this
    repo has now paid for four times.
    """
    # ⚠️ NEVER {} FOR A SCANNED SYMBOL. Returning nothing made the coin
    # disappear from every bucket — not in 掃描, not in 上方/區間內/下方, not in
    # 尚無中樞 — so a sweep of 60 reported 58 and the two missing coins were
    # invisible rather than explained. A reason is a reading.
    if not daily:
        return {"pos": None, "why": "no bars"}
    if len(daily) < MIN_BARS:
        return {"pos": None, "why": "short", "bars": len(daily)}
    daily = daily[-WINDOW:]
    a = Z.analyse(daily)
    px = float(daily[-1][4])
    zs = a["zs"]
    if not zs:
        return {"px": px, "zs": None, "pos": None, "why": "no hub",
                "bis": len(a["bis"])}
    h = zs[-1]
    zg, zd = h["zg"], h["zd"]
    height = zg - zd
    if px > zg:
        pos, dist = "above", (px - zg) / max(1e-12, height)
    elif px < zd:
        pos, dist = "below", (zd - px) / max(1e-12, height)
    else:
        pos, dist = "inside", 0.0
    return {
        "px": px, "pos": pos, "dist": round(dist, 3),
        "zg": zg, "zd": zd, "hub_n": h["n"],
        # How wide the accepted range is, as a % of its own midpoint — a
        # 0.4%-wide hub on a major and a 40%-wide hub on a meme coin are not
        # the same object and should not sort together.
        "width_pct": round(100.0 * height / max(1e-12, (zg + zd) / 2), 2),
        "bis": len(a["bis"]),
        "end_ts": int(daily[-1][0]),
    }


def signal(daily: list) -> dict:
    """A 三買/三賣 that became visible ON THE LAST CLOSED BAR, or {}.

    The comparison against `daily[:-1]` is what makes this a NEW event rather
    than a restatement. Without it every sweep would re-fire every structure
    still standing in the window, which on a daily engine means the same coin
    every day until the hub rolls off — the shape of a board that looks busy
    and says nothing.
    """
    if not daily or len(daily) < MIN_BARS:
        return {}
    # Same trailing window as reading() and as the lab. Comparing a 600-bar
    # view against a 599-bar view keeps the "is this new" question honest;
    # comparing an expanding view against a trailing one would report a
    # structure as new every time the window slid off its left edge.
    daily = daily[-WINDOW:]
    now = structures(daily)
    if not now:
        return {}
    # Compared by STRUCTURE, not by exact band — see same_structure().
    was = structures(daily[:-1])
    fresh = [s for s in now if not any(same_structure(s, p) for p in was)]
    if not fresh:
        return {}
    # If two hubs resolve on one bar, take the one that pushed furthest — the
    # card shows one row per coin and the alternative is picking arbitrarily.
    s = max(fresh, key=lambda x: x["push"])
    return {**s, "ts": int(daily[-1][0]), "price": float(daily[-1][4]),
            "kind": "三買" if s["side"] == "long" else "三賣"}


# ── state ───────────────────────────────────────────────────────────────────

def load_state() -> dict:
    try:
        import json
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:  # noqa: BLE001 — missing/corrupt = start clean
        return {}


def save_state(state: dict) -> None:
    """Temp file + rename. open(path, "w") truncates before it writes, so a
    crash mid-dump leaves a half-file that no longer parses — which already
    happened to a candle cache in this repo when two writers raced."""
    import json
    tmp = atomic_io.tmp_path(STATE_FILE)
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
        os.replace(tmp, STATE_FILE)
    except Exception as exc:  # noqa: BLE001 — a scanner must not break the loop
        print(f"[czsc] save failed: {exc}")
        try:
            os.remove(tmp)
        except OSError:
            pass


def note(sig: dict, state: dict = None, now: float = None) -> dict:
    """Record one fire. Returns the state so a sweep can batch its save."""
    state = load_state() if state is None else state
    now = now if now is not None else time.time()
    rows = [r for r in (state.get("recent") or [])
            if now - (r.get("fired_ts") or 0) <= RETAIN_HOURS * 3600]
    row = {k: sig.get(k) for k in ("symbol", "base", "side", "kind", "ts",
                                   "price", "zg", "zd", "hub_n", "push",
                                   "fire_px")}
    row["fired_ts"] = now
    # One row per symbol: a coin that fires again replaces its own row rather
    # than appearing twice on a board that shows one card per coin.
    rows = [r for r in rows if r.get("symbol") != row.get("symbol")]
    rows.insert(0, row)
    state["recent"] = rows[:MAX_KEEP]
    state["fires_total"] = int(state.get("fires_total") or 0) + 1
    return state


def live_rows(state: dict = None, now: float = None) -> list:
    """Every fire still inside the retain window, most decisive first."""
    state = load_state() if state is None else state
    now = now if now is not None else time.time()
    live = [r for r in (state.get("recent") or [])
            if now - (r.get("fired_ts") or 0) <= RETAIN_HOURS * 3600]
    return sorted(live, key=lambda r: -(r.get("push") or 0))


def top(state: dict = None, n: int = None, now: float = None) -> list:
    """What reaches 每日觀察清單 — the strongest N, and the cap is printed
    beside the list so "the strongest 8" is never read as "all of them"."""
    return live_rows(state, now)[:TOP_N if n is None else n]


def web_view(state: dict = None, now: float = None) -> dict:
    """Everything the 📐 中樞 card needs.

    Reads BOTH files: the fires from this module's own store, the universe
    readings and the run clock from the sweep's. They are separate owners on
    purpose — see czsc_scan's docstring — so the card is the one place they are
    joined, and it degrades to the half it can read rather than to nothing.
    """
    state = load_state() if state is None else state
    now = now if now is not None else time.time()
    try:
        import czsc_scan
        scan = czsc_scan.scan_state()
    except Exception as exc:  # noqa: BLE001 — a card must still render
        print(f"[czsc] scan state unreadable: {exc}")
        scan = {}
    rows = live_rows(state, now)
    reads = [r for r in (scan.get("readings") or []) if r.get("pos")]
    # A coin whose structure has not formed is counted SEPARATELY, never as
    # "inside". It has not told us anything, and filing it under a reading
    # nobody took is the fabricated-zero shape this repo has paid for four times.
    allr = scan.get("readings") or []
    no_hub = sum(1 for r in allr if r.get("why") == "no hub")
    too_short = sum(1 for r in allr if r.get("why") == "short")
    tally = {"above": 0, "inside": 0, "below": 0}
    for r in reads:
        if r.get("pos") in tally:
            tally[r["pos"]] += 1
    # 警報後 starts when the alert existed: the price the sweep saw as it
    # published (fire_px), not the daily close ~25+ min earlier. Rows from
    # before fire_px fall back to that close, and anchor_basis says which.
    rows = [dict(r, anchor_px=r.get("fire_px") or r.get("price"),
                 anchor_basis="fire" if r.get("fire_px") else "close")
            for r in rows]
    return {
        "rows": rows,
        "readings": sorted(reads, key=lambda r: -(r.get("dist") or 0)),
        "tally": tally,
        "no_hub": no_hub,
        "too_short": too_short,
        # None, not 0: "never scanned" and "scanned, found nothing" are
        # different states and the card says which.
        # EVERY symbol the sweep looked at, including the ones that could not
        # produce a position. None until the first sweep — "never scanned" and
        # "scanned and quiet" are different states and the card says which.
        "scanned": (len(allr) if scan.get("readings") is not None else None),
        "fires_total": int(state.get("fires_total") or 0),
        "ran_ts": scan.get("readings_ts"),
        "last_day": scan.get("last_day"),
        "retain_hours": RETAIN_HOURS,
        "top_n": TOP_N,
        "max_names": int(os.getenv("CZSC_MAX_NAMES", "60")),
        "timeframe": TIMEFRAME,
        "min_bars": MIN_BARS,
        "window": WINDOW,
        "measured": MEASURED,
    }
