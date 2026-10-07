"""
🏟 Arena data — one loader for every strategy, SEALED at the design cutoff.

Designers see only data before CUT (2024-01-01 UTC): `load_all()` reads the
truncated copy in research_cache/arena_design/. The judge — and only the
judge — sets ARENA_JUDGE=1 and reads the full set in research_cache/ultimate/,
then scores each final submission ONCE on 2024-01-01 → now.

Every series is a dict of numpy arrays, oldest first:
    t  day open, ms UTC (US bars: the session's date at 00:00 UTC)
    o h l c   prices
    v  volume in QUOTE currency (price × units) — comparable across assets
Keys are namespaced by market, which also sets the cost model in engine.py:
    "spot:BTC", "spot:ETH"             Binance spot daily since 2017-08
    "perp:SOL", …                      Bybit linear perps daily since 2021-09
                                       (every perp listed TODAY — delisted ones
                                       are missing, so long rules read high)
    "us:SPY", "us:AAPL", "us:GLD", …   Yahoo daily since 2011-10 (S&P 100 +
                                       big ETFs + GLD/TLT/IEF/SHY/DBC/SLV/UUP/
                                       EFA/EEM/VNQ; today's members — same caveat)
`load_all()["_funding"]` = {"SOL": {day_ms: summed daily funding rate}} for
the 40 perps with prints (long pays a positive rate).
"""
import glob
import json
import os

import numpy as np

DAY = 86400000
CUT = 1704067200000                     # 2024-01-01 00:00 UTC — the seal
_ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                     "research_cache")
FULL = os.path.join(_ROOT, "ultimate")
DESIGN = os.path.join(_ROOT, "arena_design")


def judging() -> bool:
    return os.environ.get("ARENA_JUDGE") == "1"


def _dir() -> str:
    return FULL if judging() else DESIGN


def _series(rows, ts_seconds=False) -> dict:
    a = np.array(rows, dtype=float)
    t = a[:, 0].astype(np.int64)
    if ts_seconds:
        t = (t * 1000) // DAY * DAY
    return {"t": t, "o": a[:, 1], "h": a[:, 2], "l": a[:, 3], "c": a[:, 4], "v": a[:, 5] * a[:, 4]}


def load_all(min_bars: int = 60) -> dict:
    """Every series the arena has, keyed "market:SYMBOL", plus "_funding"."""
    d = _dir()
    out = {}
    for b in ("BTC", "ETH"):
        fn = os.path.join(d, f"spot_{b}.json")
        if os.path.exists(fn):
            out[f"spot:{b}"] = _series(json.load(open(fn)))
    for sub in ("cd", "cd_all"):
        for fn in glob.glob(os.path.join(d, sub, "*.json")):
            rows = json.load(open(fn))
            if len(rows) >= min_bars:
                out[f"perp:{os.path.basename(fn)[:-5]}"] = _series(rows)
    for fn in glob.glob(os.path.join(d, "us", "*.json")):
        rows = json.load(open(fn))
        if len(rows) >= min_bars:
            out[f"us:{os.path.basename(fn)[:-5]}"] = _series(rows, ts_seconds=True)
    fund = {}
    for fn in glob.glob(os.path.join(d, "fund", "*.json")):
        per = {}
        for ts, r in json.load(open(fn)):
            day = int(ts) // DAY * DAY
            per[day] = per.get(day, 0.0) + float(r or 0.0)
        fund[os.path.basename(fn)[:-5]] = per
    out["_funding"] = fund
    return out


def pit_members(D: dict, day_ms: int, n: int = 40, window: int = 30, min_history: int = 230) -> set:
    """The top-n perps by trailing `window`-day quote turnover AS OF `day_ms`
    (bars strictly before it), among those with `min_history` bars and a bar
    the day before — what a live sweep could have known that morning."""
    scored = []
    for k, x in D.items():
        if not k.startswith("perp:"):
            continue
        i = int(np.searchsorted(x["t"], day_ms))
        if i < min_history or x["t"][i - 1] != day_ms - DAY:
            continue
        scored.append((float(np.sum(x["v"][i - window:i])), k))
    scored.sort(reverse=True)
    return {k for _, k in scored[:n]}


def build_design_copy() -> int:
    """(Re)write the sealed design copy: every file truncated to t < CUT."""
    n = 0
    for root, _dirs, files in os.walk(FULL):
        for f in files:
            if not f.endswith(".json"):
                continue
            src = os.path.join(root, f)
            rel = os.path.relpath(src, FULL)
            top = rel.split(os.sep)[0]
            if top not in ("cd", "cd_all", "us", "fund") and not f.startswith("spot_"):
                continue
            rows = json.load(open(src))
            if not isinstance(rows, list) or not rows:
                continue
            secs = top == "us"
            keep = [r for r in rows if (int(r[0]) * (1000 if secs else 1)) < CUT]
            dst = os.path.join(DESIGN, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            json.dump(keep, open(dst, "w"))
            n += 1
    return n
