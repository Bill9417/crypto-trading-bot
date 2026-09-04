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
"""
import json
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo(os.getenv("TZ_DISPLAY", "Asia/Taipei"))
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "daily_watch.json")
# Ten, not five. Five was the reference's shape; this list ranks by how many
# engines agree, and on a normal day the 2-engine tier is a dozen coins deep —
# cutting at five hid most of a tier and made the boundary look meaningful when
# it was just where the list stopped.
TOP_N = int(os.getenv("WATCH_TOP_N", "10"))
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
        tmp = f"{STATE_FILE}.{os.getpid()}.tmp"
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

    try:
        import vol_thrust as _vt
        for r in _vt.top():
            m = r.get("vol_mult")
            vol = f"量 {m:.1f}x" if isinstance(m, (int, float)) else "量能不明"
            note(r.get("base"), "thrust", f"隧道上方·{vol}", "long")
    except Exception:  # noqa: BLE001
        pass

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
    today["refreshes"] += 1
    today["updated"] = wall
    state[day] = today
    for old in sorted(state)[:-KEEP_DAYS]:
        state.pop(old, None)
    _save(state)
    return today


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
            "hits": rec.get("hits", 0),
            "last": rec.get("last", 0),
            "first": rec.get("first", 0),
            "first_px": rec.get("first_px"),
            "first_px_ts": rec.get("first_px_ts"),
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
    return {"date": day, "refreshes": today.get("refreshes", 0),
            "updated": today.get("updated"),
            "tracked": len(today.get("coins") or {}),
            "tier_engines": cut,
            "tier_hidden": max(0, tied_total - tied_shown),
            "top": shown}
