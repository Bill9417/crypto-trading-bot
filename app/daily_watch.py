"""
👀 每日觀察清單 — the five coins that kept showing up today.

DIFFERENT FROM 綜合前三名, and the difference is the point. That board is a
LIVE snapshot: it changes every sweep, so a coin can be on it at 09:00 and
gone by 09:20 without anything having happened. This one ACCUMULATES over a
台北 day and is stable: a coin earns its place by being flagged repeatedly, by
different engines, across hours — which is what "worth watching today" means.

RANKED BY BREADTH, NOT BY SCORE. The unit is "how many INDEPENDENT engines
flagged this, on how many separate occasions". No weighting, no composite
number: this repo has measured every one of these engines individually and
found them somewhere between negative and indistinguishable from zero, so a
weighted blend of them would be a made-up number with a decimal point.
Agreement between things that disagree often is the only signal here.

AN OBSERVE LIST, NOT A TRADE LIST. Nothing here has an entry, a stop or a
target attached, on purpose — the engines that produce those have their own
boards with their own measured records beside them.

THE ANCHOR IS THE MOMENT THE HEADLINE BECAME TRUE. Each row says "N 個引擎"
and reports what the price has done since — and "since" used to mean the
coin's FIRST sighting of the day, when one engine had spoken and the headline
did not yet exist. A coin that ran 6% on one engine's word and then picked up a
second was crediting 「2 個引擎」 with a move that happened before the second
engine arrived. Every tier now keeps its own anchor (`marks`) and the row reads
the one matching the count it is displaying, or says which fallback it used.

AND THE CROSSING IS RECORDED. `KEEP_DAYS` is three, so every anchor was deleted
before anyone could ask the one question this list makes that is its own rather
than borrowed from an engine: does a coin SEVERAL independent engines named do
better than a coin one named? Each crossing at or above MARK_MIN engines now
goes to `followthrough` as kind "watch" with its breadth attached, measured
against the same rotation null as every other alert there. Note what that is
NOT: it is not a second record of zones or flips firing — those own their books
— it is the compound claim, which no engine book contains.
"""
import atomic_io
import json
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo(os.getenv("TZ_DISPLAY", "Asia/Taipei"))
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "daily_watch.json")
# FIVE, and the objection to five is now answered rather than ignored.
#
# This was ten, and the comment here argued that five "hid most of a tier and
# made the boundary look meaningful when it was just where the list stopped".
# That was true of the card as it stood: a bare 1…10 down the side with nothing
# saying how deep the tie ran. It is no longer true of the card as it stands —
# every group now carries its own depth ("3 個引擎 · 共 26 檔，只列出 3") and
# the footer names the cut explicitly. The boundary cannot be misread as a
# qualification when the row above it says how many it left behind.
#
# And the ranking was never a precision ordering to begin with, which is the
# other half of why the depth matters more than the length. Measured on this
# list's OWN follow-through ledger (678 crossings, 424 settled) breadth does
# not predict: the 3-engine tier does WORSE than the 2-engine tier at every
# horizon, and at +4h it is the only slice here that fails the rotation null
# outright. So a longer list is not a more accurate list, it is the same
# undifferentiated tie shown further down. `record` puts those numbers on the
# card, beside the ranking they judge.
TOP_N = int(os.getenv("WATCH_TOP_N", "5"))
# Keep a couple of days so a morning look still shows yesterday's list while
# today's is still thin.
KEEP_DAYS = int(os.getenv("WATCH_KEEP_DAYS", "3"))

# S4 RETIRED 2026-09-04. The engine was deleted on 2026-08-26 and three of its
# four modules went with it, but strategy4_signals.json stayed on disk holding
# its last sighting — and the reader below had no freshness guard, so that one
# nine-day-old signal (UNI short) was re-noted as a CURRENT engine vote every
# day since. This list's headline is "N 個引擎" and a reader takes it as
# confluence, so a phantom vote from a deleted engine inflates exactly the
# number the page exists to report.
#
# Removing it from here is the whole retirement: the render filters on READ,
# so it disappears from history too rather than lingering until the day rolls.
SRC_ZH = {"s2": "S2 訊號", "flip": "壓力翻支撐", "zone": "供需區",
          "oi": "OI 異常"}

# WHAT EACH ENGINE IS ACTUALLY WORTH, because this list's headline is
# "N 個引擎" and a reader takes that as confluence — N independent things
# agreeing. They are not independent evidence unless they have edge.
#
#   "neg"  measured negative AND the interval is clear of zero
#   "flat" measured, but the interval straddles zero — no claim either way
#   "desc" a description, not a rule: it expresses no direction to be right about
#
# READ FROM THE LIVE BOOKS, NOT FROZEN. The first version hard-coded flip as
# "-0.180R, 區間 [-0.350, -0.010]" and called it "neg". Within a day the book
# had settled more trades and moved to -0.163R with ci [-0.332, +0.007] — an
# interval that CONTAINS zero — so the page was asserting a claim the evidence
# no longer supported. A number copied out of a book is stale the moment the
# book moves, and this project has been caught by exactly that before.
#
# s2 stays hard-coded because it comes from a one-off study rather than a live
# ledger, and it carries the date of the study that produced it.
_STUDY = {
    "s2": {"kind": "neg", "note": "毛利 +0.164 ATR，成本 0.772 ATR（2026-08-30 量測）"},
    "oi": {"kind": "desc", "note": "只描述持倉異常，不指方向"},
}
_BOOKS = {"flip": "flip_outcomes", "zone": "zone_outcomes"}


def _edge_from_book(mod_name: str) -> dict:
    """kind + note straight off the book, so the label cannot outlive the data."""
    try:
        import importlib
        st = (importlib.import_module(mod_name).web_view().get("stats") or {})
        st = st.get("all") or st
        exp, ci, n = st.get("exp"), st.get("ci") or [], st.get("n")
        if exp is None or len(ci) != 2:
            return {"kind": "flat", "note": "尚未累積足夠樣本"}
        lo, hi = ci
        # "neg" is a claim about the INTERVAL, not about the point estimate.
        kind = "neg" if hi < 0 else ("flat" if lo <= 0 <= hi else "flat")
        return {"kind": kind,
                "note": f"{exp:+.3f}R，區間 [{lo:+.3f}, {hi:+.3f}]"
                        f"{'（不含 0）' if hi < 0 else '（含 0）'} · n={n}"}
    except Exception:  # noqa: BLE001 — a dead book must not break the list
        return {"kind": "flat", "note": "讀不到紀錄"}


def src_edge() -> dict:
    """Recomputed per call. Cheap: the books are files the page already reads."""
    out = dict(_STUDY)
    for key, mod in _BOOKS.items():
        out[key] = _edge_from_book(mod)
    return out


# Kept as a module attribute for the tests and for anything that only needs the
# KEYS; callers that render a verdict must use src_edge().
SRC_EDGE = {**_STUDY, **{k: {"kind": "flat", "note": "（讀取中）"} for k in _BOOKS}}


def today_str(now=None) -> str:
    return (now or datetime.now(TZ)).strftime("%Y-%m-%d")


def _load() -> dict:
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:  # noqa: BLE001 — missing/corrupt = start today fresh
        return {}


def _save(state: dict) -> None:
    try:
        tmp = atomic_io.tmp_path(STATE_FILE)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
        os.replace(tmp, STATE_FILE)
    except Exception as exc:  # noqa: BLE001 — a watchlist must not break a page
        print(f"[watch] save failed: {exc}")


def _sightings() -> dict:
    """{base: {source: note}} from whatever each engine currently holds.

    Every read is a FILE read — no exchange call — so this can run on a page
    load without touching the rate budget. A source that fails contributes
    nothing rather than taking the list down with it.
    """
    out: dict = {}

    def note(base, src, text, side=None):
        """side is 'long' / 'short' / None. None means the engine does not
        express a direction (OI anomalies do not), which is NOT the same as
        agreeing with whatever else flagged the coin."""
        b = (base or "").upper()
        if b:
            out.setdefault(b, {})[src] = {"note": text, "side": side}

    try:
        import json as _j
        d = _j.load(open(os.path.join(os.path.dirname(STATE_FILE),
                                      "strategy2_signals.json"), encoding="utf-8"))
        for s in (d.get("signals") or []):
            side = "long" if s.get("direction") == "long" else "short"
            dirn = "做多" if side == "long" else "做空"
            note(s.get("base"), "s2", f"{dirn}·信心 {s.get('score')}", side)
    except Exception:  # noqa: BLE001
        pass

    for mod, src in (("flip_outcomes", "flip"), ("zone_outcomes", "zone")):
        try:
            m = __import__(mod)
            st = m.load()
            rows = list((st.get("open") or {}).values()) + (st.get("recent") or [])
            for r in rows:
                side = r.get("side") or "long"
                note(r.get("base"), src, "做多" if side == "long" else "做空", side)
        except Exception:  # noqa: BLE001
            pass

    # 🌊 隧道翻多 and ⚡ 隧道上方爆量 WERE COUNTED HERE. Removed 2026-09-03.
    #
    # This list's headline is "N 個引擎", and a reader takes that as
    # confluence — N independent things agreeing. Both of these have now been
    # measured, at size, with an interval that does not touch zero:
    #
    #   隧道翻多      n=1,373   -0.094R per firing hour   CI [-0.179, -0.008]
    #   隧道上方爆量   n=1,551   -0.202R per firing hour   CI [-0.293, -0.112]
    #
    # They are not unproven, they are proven to lose. Adding a losing detector
    # to a count that reads as agreement makes the count worse, not richer:
    # a coin showing "4 個引擎" was partly counting things whose own cards say
    # 只做觀察，不是進場訊號. Neither ships an entry, a stop or a target, so
    # nothing downstream loses a capability by their absence.
    #
    # The engines themselves still run and still have their own pages; what is
    # removed is their vote in a number that implies evidence.

    # ⚠️ THE THRUST COLLECTOR LIVED HERE, and the comment above said it did not.
    # Removed 2026-09-20. 隧道上方爆量 was dropped from SRC_ZH on 2026-09-03 for
    # measuring -0.202R per firing hour with an interval clear of zero, but only
    # the DISPLAY was retired: this block kept calling note(..., "thrust", ...)
    # on every refresh, and `hits` summed every source including it. `hits` is
    # the ranking's second key, so a detector with no chip, no vote in the
    # 「N 個引擎」 badge and a proven negative expectancy was still choosing which
    # coins sat at the top. On the day it was found, 34 of 494 coins carried
    # contaminated counts — RESOLV's 79 "persistence" hits were 70 thrust votes
    # and 9 from the engines actually shown.
    #
    # `top()` now derives the count from the same filtered subset it renders, so
    # history heals on read the way the srcs filter already does; this block is
    # gone so the state file stops accumulating votes nothing may read.

    try:
        import json as _j
        d = _j.load(open(os.path.join(os.path.dirname(STATE_FILE),
                                      "crowd_radar_state.json"), encoding="utf-8"))
        for r in (d.get("recent") or [])[:60]:
            base = (r.get("symbol") or r.get("base") or "").replace("USDT", "")
            oi = r.get("oi_pct")
            # Same fabricated zero as top_picks: "持倉 +0.0%" is a reading,
            # and an absent one must not be rendered as a flat one.
            if isinstance(oi, (int, float)):
                note(base, "oi", f"持倉 {oi:+.1f}%")
    except Exception:  # noqa: BLE001
        pass

    # The S4 reader lived here. It had NO freshness guard — unlike top_picks,
    # which gates the same file through _fresh() — so after the engine was
    # deleted its last sighting kept voting for nine days. A source file that
    # nothing writes any more is not a quiet engine; it is a stopped clock.
    return out


# From how many agreeing engines a crossing is worth ANCHORING and RECORDING.
# One engine flagging a coin is that engine's own alert and that engine's own
# book; two is the first moment this list is claiming anything of its own.
MARK_MIN = int(os.getenv("WATCH_MARK_MIN", "2"))


def _side_of(srcs: dict):
    """The one side every directional engine agrees on, or None.

    None covers BOTH "they disagree" and "none of them expressed a side" — the
    two cases the card already refuses to call a direction, and the two cases
    the ledger records with direction 0 so they are counted and never scored.
    """
    sides = {v.get("side") for v in srcs.values() if v.get("side")}
    return next(iter(sides)) if len(sides) == 1 else None


def _mark(rec: dict, base: str, srcs: dict, wall: int, price_of,
          pending: list = None) -> None:
    """Stamp the price at the moment this coin reached N agreeing engines.

    ⚠️ THE ANCHOR HAS TO MATCH THE CLAIM. The card's headline is "3 個引擎",
    and the number beside it used to be measured from `first_px` — the price at
    the coin's FIRST sighting of the day, when one engine had spoken and the
    headline did not yet exist. So a row could say "three engines flagged this
    and it is +6%" while most of the +6% happened before the second engine
    arrived. Each tier now keeps its own anchor and the row reads the one that
    matches the count it is displaying.

    Tiers only ever grow within a day (an engine's vote is never removed from
    `srcs`), so a crossing happens once and the mark is written once.

      at  — when the tier was first OBSERVED, price or no price
      ts  — when the anchor price was actually taken
      px  — that price

    `at` and `ts` differ when the crossing was seen by a caller with no price
    source (the Telegram /watch reply passes none). The row shows `ts`, since
    that is the moment the percentage is measured from; `at` is what stops the
    card implying the two were the same.
    """
    n = len(srcs)
    if n < MARK_MIN or not base:
        return
    marks = rec.setdefault("marks", {})
    m = marks.get(str(n))
    # `w` says the crossing was WITNESSED. A mark without it was written before
    # this rule existed — 36 of them, on coins whose engines had already been
    # agreeing for ten refreshes — and it carries no information: `at` records
    # when the code first looked, not when the coin crossed. Dropped rather
    # than migrated, so the row falls back to the first-sighting anchor and
    # says so. Self-healing: this also cleans a state file restored from a
    # backup taken before the rule.
    if m is not None and not m.get("w"):
        marks.pop(str(n), None)
        m = None
    if m is None:
        # ⚠️ DID WE WITNESS THE CROSSING, or is this the first time we LOOKED?
        # Every engine here carries `n`, the number of refreshes it has been
        # seen for, and it is 1 on the pass an engine joins. So a tier with no
        # engine at n=1 was already true before this pass — which is every coin
        # on the board the first time this code runs, and every coin on the
        # board after a restart mid-day.
        #
        # Stamping those would anchor a card at "now" and record a crossing
        # that actually happened hours ago, with the move it is being asked
        # about already spent. They get no mark at all, so the row falls back
        # to the first-sighting anchor and SAYS so; from the next 台北 midnight
        # every coin starts at zero engines and every crossing is witnessed.
        if not any((v.get("n") or 0) <= 1 for v in srcs.values()):
            return
        m = marks[str(n)] = {"at": wall, "w": 1}
    if m.get("px") or price_of is None:
        return
    try:
        px = price_of(base)
    except Exception:  # noqa: BLE001 — a watchlist never breaks on a price
        px = None
    if not px:
        return
    m["px"], m["ts"] = float(px), wall
    m["side"] = _side_of(srcs)
    if pending is not None:
        pending.append((base, dict(m), n, sorted(srcs)))


def _record(pending: list) -> None:
    """Hand this pass's crossings to the follow-through ledger, in ONE write.

    ⚠️ Batched deliberately. `followthrough.note()` loads and rewrites the
    whole ledger per call, and that ledger runs to twelve thousand rows — a
    busy pass crosses twenty coins at once, and twenty full rewrites of a
    multi-megabyte file is a page load's worth of I/O for twenty short rows.
    One load, twenty appends, one save.

    WHY THIS LIST AND NOT ITS ENGINES. Every engine feeding this card either
    owns an outcome book (zones, flips) or is deliberately denied one, and a
    second, differently-computed record of the same firing is the drift this
    repo keeps paying for. What has never been recorded is the CARD'S OWN
    claim: that a coin several independent engines named is worth watching
    more than one they did not. `meta.engines` travels with the row so that
    claim can be split by breadth and checked against the ranking.

    Direction 0 where the engines disagree or none of them named a side —
    recorded for the count, never scored, because turning "we did not say"
    into a 0.0% return asserts the price stayed still.
    """
    if not pending:
        return
    try:
        import followthrough
        # One load → appends → save, under the ledger's lock: three other
        # threads append to the same file (see followthrough.locked).
        with followthrough.locked():
            store = followthrough.load()
            for base, mark, engines, srcs in pending:
                side = mark.get("side")
                followthrough.note(
                    "watch", base, mark.get("px"),
                    1 if side == "long" else -1 if side == "short" else 0,
                    ts=mark.get("ts"),
                    meta={"engines": engines, "srcs": srcs, "side": side},
                    store=store,
                    # Two engines at 10:05 and three at 10:40 are two different
                    # claims about two different prices, and they land in the same
                    # hourly cooldown bucket.
                    tag=f"e{engines}")
            followthrough.save(store)
    except Exception as exc:  # noqa: BLE001 — bookkeeping never breaks the list
        print(f"[watch] ledger note failed: {exc}")


# How often the tally may advance. Without this the count measures PAGE LOADS,
# not time: leaving the dashboard open would inflate every coin on it, and two
# people looking would double it. At a fixed cadence a hit means "still there
# five minutes later", which is the persistence the ranking is claiming.
REFRESH_SEC = float(os.getenv("WATCH_REFRESH_SEC", "300"))


def refresh(now=None, force: bool = False, price_of=None) -> dict:
    """Fold this moment's sightings into today's tally.

    Rate-limited: a call inside the cadence window returns today's tally
    unchanged rather than counting again.
    """
    now = now or datetime.now(TZ)
    day = today_str(now)
    state = _load()
    today = state.get(day) or {"coins": {}, "refreshes": 0}
    wall = int(time.time())
    if not force and wall - int(today.get("updated") or 0) < REFRESH_SEC:
        return today
    crossings: list = []
    for base, srcs in _sightings().items():
        rec = today["coins"].setdefault(base, {"srcs": {}, "hits": 0, "first": wall})
        # THE PRICE WHEN THIS COIN WAS FIRST NAMED TODAY. Without it the list
        # can say four engines flagged a coin and cannot say whether the move
        # they were describing has already happened — which is the only thing
        # a reader wants from a watchlist they are seeing hours later.
        #
        # `price_of` is injected rather than imported: this module reads other
        # engines' STATE FILES and makes no exchange call of its own, and that
        # property is worth more than the convenience of reaching for a client
        # here. The web layer passes one backed by the shared ticker snapshot.
        #
        # Stamped once. A rec that already has an anchor keeps it — restamping
        # on a later refresh would silently move the reference to now and make
        # every row read "+0.00% since". first_px_ts records WHEN the anchor
        # was taken, because a coin already on the list when this shipped gets
        # its anchor late and the card must not imply it was the first price.
        if price_of is not None and rec.get("first_px") is None:
            try:
                px = price_of(base)
            except Exception:  # noqa: BLE001 — a watchlist never breaks on a price
                px = None
            if px:
                rec["first_px"] = float(px)
                rec["first_px_ts"] = wall
        for src, info in srcs.items():
            text, side = info["note"], info.get("side")
            # One count per refresh per engine. That is guaranteed by the
            # SHAPE of _sightings() — a dict keyed by base, then by source, so
            # a pair cannot appear twice in one pass — not by a check here.
            # There used to be a `last != stamp` guard; it could never fire,
            # and an untested branch that implies a protection it does not
            # provide is worse than no branch.
            s = rec["srcs"].setdefault(src, {"n": 0, "note": text, "side": side})
            s["n"] += 1
            s["note"] = text
            s["side"] = side
        rec["hits"] = sum(v["n"] for v in rec["srcs"].values())
        rec["last"] = wall
        # Filtered the same way top() filters on read, so a retired engine
        # cannot mark a tier it no longer has a vote in.
        _mark(rec, base, {k: v for k, v in rec["srcs"].items() if k in SRC_ZH},
              wall, price_of, crossings)
    today["refreshes"] += 1
    today["updated"] = wall
    state[day] = today
    for old in sorted(state)[:-KEEP_DAYS]:
        state.pop(old, None)
    _save(state)
    # After the tally is on disk, never before: a crossing recorded against a
    # tally that then failed to save would be a row in the ledger that this
    # list has no memory of making.
    _record(crossings)
    return today


def _anchor(rec: dict, engines: int) -> dict:
    """The price this row's percentage should be measured from.

    Exact tier first; then the highest LOWER tier that has a price, because a
    coin that reached three engines at 10:40 while the market was closed to us
    still has an honest 2-engine anchor and reporting nothing there would hide
    a real move; then the first sighting of the day, which is what the card
    used to use for everything. Every one of those says which it is, so the
    footer can label the column truthfully instead of averaging three
    different meanings into one number.
    """
    marks = rec.get("marks") or {}
    lower = sorted((int(x) for x in marks if x.isdigit() and int(x) < engines),
                   reverse=True)
    for k in [engines] + lower:
        m = marks.get(str(k))
        if m and m.get("px"):
            return {"px": m["px"], "ts": m.get("ts"), "at": m.get("at"),
                    "engines": k,
                    "kind": "tier" if k == engines else "lower"}
    if rec.get("first_px"):
        return {"px": rec["first_px"], "ts": rec.get("first_px_ts"),
                "at": rec.get("first"), "engines": None, "kind": "first"}
    # No price anywhere yet, but the crossing itself is still a fact and the
    # card is better for saying when it happened than for saying nothing.
    m = marks.get(str(engines))
    if m:
        return {"px": None, "ts": None, "at": m.get("at"),
                "engines": engines, "kind": "pending"}
    return {}


def top(n: int = None, now=None, do_refresh: bool = True, price_of=None) -> dict:
    n = TOP_N if n is None else n
    now = now or datetime.now(TZ)
    day = today_str(now)
    today = refresh(now, price_of=price_of) if do_refresh else ((_load().get(day)) or
                                             {"coins": {}, "refreshes": 0})
    rows = []
    _edges = src_edge()          # one read of the books per render
    for base, rec in (today.get("coins") or {}).items():
        # FILTER ON READ, not only on write. Dropping an engine from
        # _sightings() stops it recording NEW votes, but today's state already
        # holds the ones it cast before the change — so a retired engine kept
        # voting until the day rolled over, and its chips rendered with no
        # verdict attached because it no longer has one. An engine removed
        # from SRC_ZH is removed now, including from history.
        srcs = {k: v for k, v in (rec.get("srcs") or {}).items()
                if k in SRC_ZH}
        if not srcs:
            continue
        sides = {v.get("side") for v in srcs.values() if v.get("side")}
        anc = _anchor(rec, len(srcs))
        rows.append({
            "base": base,
            # Two engines pointing OPPOSITE ways is not two engines agreeing.
            # Presenting it as "2 個引擎" was a confluence claim the data does
            # not support, and it is exactly the row a reader would act on.
            "conflict": len(sides) > 1,
            "side": (next(iter(sides)) if len(sides) == 1 else None),
            # Breadth first, then persistence. A coin three engines flagged
            # once beats one engine that flagged the same coin thirty times.
            "engines": len(srcs),
            # ⚠️ HOW MANY OF THEM ACTUALLY NAME A SIDE.
            #
            # The badge read "4 個引擎 多" on every row, and on every row only
            # three of the four had said anything about direction: OI 異常
            # reports that open interest moved abnormally and deliberately
            # expresses NO side (see _sightings, where it is the one note()
            # call with side=None). The count and the word were computed from
            # different populations and then printed as one phrase, so a
            # reader saw four engines agreeing on long when three did — and on
            # a row whose OI reading was 持倉 -7.0%, open interest FALLING, the
            # silent fourth was padding a long headline.
            #
            # `engines` stays the number that were flagged, because that is
            # what the card's own header promises (「幾個獨立引擎點名」) and
            # what the tiers rank by. This is the number the DIRECTION is
            # entitled to claim.
            "n_side": sum(1 for v in srcs.values() if v.get("side")),
            "n_nodir": sum(1 for v in srcs.values() if not v.get("side")),
            # FROM THE FILTERED SUBSET, never the stored total. `hits` is the
            # ranking's second key and the stored field sums EVERY source that
            # ever wrote — including engines since retired from SRC_ZH for
            # measuring negative. Deriving it here means a retirement heals the
            # ordering retroactively, exactly as it already heals the chips and
            # the 「N 個引擎」 badge one line above.
            "hits": sum(v.get("n", 0) for v in srcs.values()),
            "last": rec.get("last", 0),
            "first": rec.get("first", 0),
            "first_px": rec.get("first_px"),
            "first_px_ts": rec.get("first_px_ts"),
            # The anchor the row's OWN headline is measured from. Falls back
            # down the tiers and finally to the first sighting, and always
            # says which of those it is — a percentage whose starting point is
            # a guess must not look like one whose starting point is the claim.
            "anchor_px": anc.get("px"),
            "anchor_ts": anc.get("ts"),
            "anchor_at": anc.get("at"),
            "anchor_engines": anc.get("engines"),
            "anchor_kind": anc.get("kind"),
            "why": [{"src": s, "label": SRC_ZH.get(s, s),
                     "note": v.get("note"), "n": v.get("n", 0),
                     # travels with every chip so the card can never show an
                     # engine without showing what it measured
                     "edge": _edges.get(s, {}).get("kind"),
                     "edge_note": _edges.get(s, {}).get("note")}
                    for s, v in sorted(srcs.items(), key=lambda kv: -kv[1]["n"])],
            # How many of this row's engines have a POSITIVE measured edge.
            # It is currently zero for every row, and that is the point: the
            # headline count is a count of detectors, not of evidence.
            "engines_with_edge": sum(
                1 for s in srcs if _edges.get(s, {}).get("kind") == "pos"),
        })
    # Breadth, then persistence, then RECENCY. Alphabetical was the original
    # last resort and it put 0G and A at the top of a five-way tie on the
    # first refresh of a day — an ordering that means nothing and looks like
    # one that does.
    # Agreeing coins first: a conflicted pair ranks below a clean single.
    rows.sort(key=lambda r: (r["conflict"], -r["engines"], -r["hits"],
                             -r["last"], r["base"]))
    shown = rows[:n]
    # How many coins are tied with the LAST one shown. Without this the cut
    # reads as a boundary: on a normal day the 2-engine tier is 22 coins deep
    # and only 9 of them fit, so rank 10 is not "the tenth best", it is where
    # the list stopped.
    cut = shown[-1]["engines"] if shown else 0
    tied_total = sum(1 for r in rows if r["engines"] == cut)
    tied_shown = sum(1 for r in shown if r["engines"] == cut)
    # Per tier, how many coins are in it at all. The list is ranked by breadth
    # and rows within a tier are tied, so "3 個引擎 · 28 檔中列出 10" is the
    # honest heading for a group; a bare 1…10 down the side reads as a ranking
    # of ten distinguishable things when it is one tie and part of another.
    counts: dict = {}
    for r in rows:
        counts[str(r["engines"])] = counts.get(str(r["engines"]), 0) + 1
    return {"date": day, "refreshes": today.get("refreshes", 0),
            "updated": today.get("updated"),
            "tracked": len(today.get("coins") or {}),
            "tier_engines": cut,
            "tier_hidden": max(0, tied_total - tied_shown),
            "tier_counts": counts,
            "top": shown}
