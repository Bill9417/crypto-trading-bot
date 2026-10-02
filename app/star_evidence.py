"""
⭐ by evidence — has each board's ⭐ cut actually done well GOING FORWARD?

Owner, 2026-10-02: 「the high quality on the web is actually not that precise,
also needs to be modified」. Measured that day on every signal recorded after
it fired (alert-time price, net of a taker round trip):

    壓力翻支撐 ⭐ full setup        249 trades  −0.31R  95% [−0.48, −0.14]   losing
    供需區 ⭐ long + clear overhead   50 trades  −0.23R  95% [−0.73, +0.26]   unproven
    隧道翻多 ⭐ volume ≥ 6×           53 trades  −0.47R  95% [−0.80, −0.14]   losing
    隧道上方爆量 ⭐ volume ≥ 6×       23 trades  −0.25R  95% [−0.82, +0.32]   unproven
    OI 異常 ⭐ top tier (4h, signed)  92 events  −2.33%  95% [−3.91, −0.76]   losing

Every ⭐ was a cut chosen on a replay; forward, none is positive, and three do
WORSE than their own board's average. A search for a more precise cut on the
same data (1,910 single/pair/triple conditions, discovery on the first two
thirds of the record, validation on the last third) found 17 that passed
discovery — about what chance alone produces at that many tests — and all 17
turned clearly negative in validation (−0.68R to −0.88R): short zones that
worked while the market fell. So no cut is promoted; the label changes.

This module is the ONE place that answers "is this ⭐ any good", for the
dashboard's ⭐ rows, the phone's ⭐ switches (a board is on by default only
when its ⭐ is proven), and the message under every ⭐ push. Verdicts:

    proven     n ≥ 30 and the 95% lower bound above zero
    losing     the 95% upper bound below zero
    unproven   anything else

The numbers are recomputed from the records (cached ten minutes), never typed
into this file: the table above is the day it was written, not what any page
prints.
"""
import paths
import json
import math
import os
import statistics
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MIN_N = 30
CACHE_SEC = 600
_cache = {"at": 0.0, "v": None}

UNIT = {"flip": "R", "zone": "R", "vegas": "R", "thrust": "R", "oi": "%"}


def _stats(v: list):
    v = [float(x) for x in v if isinstance(x, (int, float))]
    if len(v) < 2:
        return {"n": len(v), "mean": (v[0] if v else None), "ci": None}
    m = statistics.mean(v)
    se = statistics.stdev(v) / math.sqrt(len(v))
    return {"n": len(v), "mean": round(m, 4), "ci": [round(m - 1.96 * se, 4), round(m + 1.96 * se, 4)]}


def verdict(s: dict) -> str:
    ci = s.get("ci")
    if not ci:
        return "unproven"
    if s.get("n", 0) >= MIN_N and ci[0] > 0:
        return "proven"
    if ci[1] < 0:
        return "losing"
    return "unproven"


def _load(name: str):
    try:
        with open(paths.data(name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# ── each board's ⭐ cut, and everything it fired, from its own record ───────
def _trade_log(source: str, is_star) -> tuple:
    d = _load("trade_log.json")
    rows = (d.get("rows") if isinstance(d, dict) else d) or []
    rs = [r for r in rows if r.get("source") == source and r.get("r") is not None]
    return [r["r"] for r in rs if is_star(r)], [r["r"] for r in rs]


def _volume_book(board: str) -> tuple:
    import star_push
    d = _load("vegas_outcomes.json" if board == "vegas" else "thrust_outcomes.json") or {}
    rows = [r for r in (d.get("closed") or []) if isinstance(r.get("r"), (int, float))]
    rung = star_push.best_rung(star_push._dose(board))
    star = [r["r"] for r in rows if rung and (r.get("vol_mult") or 0) >= rung[0]]
    return star, [r["r"] for r in rows]


def _oi(h: str = "4") -> tuple:
    import crowd_outcomes as CO
    import crowd_radar as CR
    d = _load(os.path.basename(CR.STATE_FILE)) or {}
    closed = CO.book_of(d).get("closed") or []
    up = ("longs_opening", "shorts_closing")          # the read implies a rise

    def signed(e):
        r = (e.get("ret") or {}).get(h) if isinstance(e.get("ret"), dict) else None
        return None if r is None else (1 if e.get("state") in up else -1) * float(r)
    star = [signed(e) for e in closed if str(e.get("quality")) == "top"]
    return [x for x in star if x is not None], [x for x in (signed(e) for e in closed) if x is not None]


def _measure(board: str) -> tuple:
    if board == "flip":
        return _trade_log("flip", lambda r: bool(r.get("full_setup")))
    if board == "zone":
        return _trade_log("zone", lambda r: r.get("side") != "short" and r.get("blue_sky") is True)
    if board in ("vegas", "thrust"):
        return _volume_book(board)
    if board == "oi":
        return _oi("4")
    return [], []


def _num(v, unit: str) -> str:
    if not isinstance(v, (int, float)):
        return "—"
    return f"{v:+.2f}R" if unit == "R" else f"{v:+.2f}%"


def _words(board: str, s: dict, allv: dict, vd: str) -> tuple:
    u = UNIT[board]
    per_zh = "每筆" if u == "R" else "4 小時後"
    per_en = "per trade" if u == "R" else "4h after"
    if not s.get("n"):
        return "還沒有前瞻紀錄", "no forward record yet"
    base_zh = f"{s['n']} 筆，{per_zh} {_num(s['mean'], u)}"
    base_en = f"{s['n']} {'trades' if u == 'R' else 'events'}, {_num(s['mean'], u)} {per_en}"
    ci = s.get("ci")
    if ci:
        base_zh += f"（95% {_num(ci[0], u)}～{_num(ci[1], u)}）"
        base_en += f" (95% {_num(ci[0], u)} to {_num(ci[1], u)})"
    lead = {"proven": ("實測有效", "measured positive"), "losing": ("實測虧損", "measured losing"),
            "unproven": ("未證明", "unproven")}[vd]
    tail_zh = tail_en = ""
    if allv.get("n") and isinstance(allv.get("mean"), (int, float)) and isinstance(s.get("mean"), (int, float)) \
            and s["mean"] < allv["mean"]:
        tail_zh = f"；比看板全部（{_num(allv['mean'], u)}）還差"
        tail_en = f"; worse than the board overall ({_num(allv['mean'], u)})"
    return f"{lead[0]}：{base_zh}{tail_zh}", f"{lead[1]}: {base_en}{tail_en}"


def board(name: str) -> dict:
    try:
        star, allv = _measure(name)
    except Exception as exc:  # noqa: BLE001 — unknown is unproven, never a crash
        print(f"[star-evidence] {name}: {exc}")
        star, allv = [], []
    s, a = _stats(star), _stats(allv)
    vd = verdict(s)
    zh, en = _words(name, s, a, vd)
    return {"board": name, "unit": UNIT.get(name, "R"), "n": s["n"], "mean": s["mean"], "ci": s["ci"],
            "verdict": vd, "all": a, "zh": zh, "en": en}


def all_boards(now: float = None) -> dict:
    now = now if now is not None else time.time()
    if _cache["v"] is not None and now - _cache["at"] < CACHE_SEC:
        return _cache["v"]
    v = {b: board(b) for b in UNIT}
    _cache.update(at=now, v=v)
    return v


def ok(name: str) -> bool:
    """Is this board's ⭐ proven — the default for its phone switch."""
    return (all_boards().get(name) or {}).get("verdict") == "proven"
