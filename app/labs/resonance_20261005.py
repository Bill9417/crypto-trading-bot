"""
🔗 2026-10-05 — 共振: do the strategies agree their way into a precise signal?

Owner: 「我覺得 I can merge the strategy into 共振, and have a test if it will
get the better result or no … the most important is to get the most precise
and perfect one」.

The engine-count watchlist (daily, four engines) already lost to a random coin
(-1.48% at 24h over 803 picks). This is the full test: every engine that keeps
a timestamped, directional record, on one timeline, measured the same way.

PRE-REGISTERED — written before the run; results appended under RESULTS,
never edited in:

  Events  (engine, coin, direction, time), 2026-09-24 → 2026-10-04 12:00 Taipei:
          zone (Binance + Bybit) and 壓力翻支撐 from trade_log (every signal,
          uncapped); OI 異常, whale, mover from the follow-through ledger;
          隧道翻多 and 隧道上方爆量 from their books; S2 from signal_outcomes
          (it keeps ~2 days, so it can only join the end of the window); S5,
          S7, S8 from their books.
  Level   共振 level of an event = how many DIFFERENT engines named the same
          coin in the same direction in the 24h up to it, itself included.
  Measure from the open of the next 1h bar, the move over 4h and 24h in the
          event's direction, MINUS the same hour's equal-weight move of every
          coin in the set (what a random coin did), MINUS a 0.31% taker round
          trip (trade_costs).
  Primary 共振 EPISODES — the first moment a coin + direction reaches >= 2
          engines (then a 24h cooldown for that coin + direction) — at 24h.
  PASS    day-clustered 95% lower bound > 0, mean above single-engine events,
          both halves > 0. The same rule is reported for >= 3 engines.

Usage: python labs/resonance_20261005.py      (fetches 1h candles once, ~4 min)

RESULTS (appended after the run; the hypotheses above were not edited)
  10,523 events · 11 engines · 593 coins; 9,691 measured (market-adjusted, net)
                     4h                        24h                       win@24h
    1 engine        -0.46% [-0.52, -0.38]     -0.49% [-0.62, -0.35]     42.6%
    2 engines       -0.50% [-0.67, -0.31]     -0.89% [-1.72, -0.08]     38.9%
    >=3 engines     -0.65% [-1.11, -0.11]     -1.32% [-2.78, +0.69]     29.9%
  EPISODES  >=2: n=1,305, 24h -0.89% [-1.68, -0.20], halves -0.95 / -0.84 → FAILS
            >=3: n=383,   24h -0.99% [-1.94, +0.14], win 30.5%          → FAILS
  The MORE engines agree, the WORSE: every engine here fires after a move
  (breakouts, OI build-ups, movers, momentum), so agreement marks a coin that
  has already run — 共振 is lateness, not confirmation. Same sign as the
  engine-count watchlist (-1.48%) and the flip board's bursts.
  Each engine alone at 24h is negative too (zone -0.44% and S2 -0.99% with
  intervals below zero). Most common pairs: mover+oi, s2+zone, oi+zone.
"""
import bisect
import collections
import json
import os
import random
import sys
import time

sys.path.insert(0, "/Users/wolfman/wolfscanner/app")
os.chdir("/Users/wolfman/wolfscanner/app")
import requests  # noqa: E402

import followthrough as FT  # noqa: E402
import paths  # noqa: E402
import trade_costs as TC  # noqa: E402

CACHE = os.path.join(paths.APP_DIR, "research_cache", "resonance")
COST = 2 * (TC.TAKER_FEE + TC.SLIPPAGE) * 100           # % round trip
T0 = time.mktime((2026, 9, 24, 0, 0, 0, 0, 0, -1))      # Taipei local
T1 = time.mktime((2026, 10, 4, 12, 0, 0, 0, 0, -1))
WINDOW = 24 * 3600
HOUR = 3600


def base_of(sym: str) -> str:
    s = str(sym or "").split("/")[0].split(":")[0]
    return s[:-4] if s.endswith("USDT") and "/" not in str(sym) else s


def _rows(fn: str) -> list:
    try:
        d = json.load(open(paths.data(fn), encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if isinstance(d, list):
        return d
    out = []
    for k in ("rows", "closed", "open"):
        v = d.get(k)
        if isinstance(v, list):
            out += v
    return out


def events() -> list:
    ev = []
    for r in _rows("trade_log.json"):
        src = r.get("source")
        if src in ("zone", "zone_bybit", "flip") and r.get("fired_ts"):
            ev.append(("zone" if src.startswith("zone") else "flip", base_of(r.get("symbol")),
                       1 if r.get("side") == "long" else -1, float(r["fired_ts"])))
    for r in FT.load()["rows"]:
        eng = {"oi_radar": "oi", "whale": "whale", "mover": "mover"}.get(r.get("kind"))
        if eng and r.get("dir") in (1, -1) and r.get("ts"):
            ev.append((eng, base_of(r.get("msym") or r.get("symbol")), int(r["dir"]), float(r["ts"])))
    for eng, fn in (("vegas", "vegas_outcomes.json"), ("thrust", "thrust_outcomes.json")):
        for r in _rows(fn):
            if r.get("fired_ts"):
                ev.append((eng, base_of(r.get("symbol")), -1 if r.get("side") == "short" else 1, float(r["fired_ts"])))
    s2 = json.load(open(paths.data("signal_outcomes.json"), encoding="utf-8")).get("signals") or {}
    for r in (s2.values() if isinstance(s2, dict) else s2):
        if isinstance(r, dict) and r.get("ts"):
            ev.append(("s2", base_of(r.get("symbol")), 1 if r.get("direction") == "long" else -1, float(r["ts"])))
    for eng, fn in (("s5", "s5_outcomes.json"), ("s7", "s7_outcomes.json"), ("s8", "s8_outcomes.json")):
        for r in _rows(fn):
            if r.get("fired_ts"):
                ev.append((eng, r.get("ticker") or base_of(r.get("symbol")),
                           -1 if r.get("side") == "short" else 1, float(r["fired_ts"])))
    seen, out = set(), []
    for e in sorted(ev, key=lambda e: e[3]):
        k = (e[0], e[1], e[2], int(e[3] // 60))           # one engine, one minute: one event
        if e[1] and k not in seen and T0 - WINDOW <= e[3] <= T1:
            seen.add(k)
            out.append(e)
    return out


def fetch(base: str, start_ms: int, end_ms: int):
    fn = os.path.join(CACHE, f"{base}_{start_ms // 3600000}_{end_ms // 86400000}.json")
    if os.path.exists(fn):
        return json.load(open(fn))
    bars, since = [], start_ms
    while since < end_ms:
        for _ in range(5):
            try:
                r = requests.get("https://fapi.binance.com/fapi/v1/klines", timeout=20,
                                 params={"symbol": f"{base}USDT", "interval": "1h", "startTime": since,
                                         "endTime": end_ms, "limit": 1000})
            except requests.RequestException:
                time.sleep(5)
                continue
            if r.status_code in (418, 429):
                time.sleep(65)
                continue
            if int(r.headers.get("X-MBX-USED-WEIGHT-1M") or 0) > 900:   # leave the scanners their share
                time.sleep(30)
            break
        else:
            return None
        if r.status_code != 200:
            return None
        b = r.json()
        if not b:
            break
        bars += [[int(x[0]), float(x[1]), float(x[4])] for x in b]
        if len(b) < 1000:
            break
        since = int(b[-1][0]) + HOUR * 1000
        time.sleep(0.5)
    os.makedirs(CACHE, exist_ok=True)
    json.dump(bars, open(fn, "w"))
    return bars


def boot(vals_days, iters=2000, seed=11):
    days = collections.defaultdict(list)
    for d, v in vals_days:
        days[d].append(v)
    keys = list(days)
    rng = random.Random(seed)
    ms = []
    for _ in range(iters):
        pick = [x for _ in keys for x in days[rng.choice(keys)]]
        ms.append(sum(pick) / len(pick))
    ms.sort()
    m = sum(v for _, v in vals_days) / len(vals_days)
    return m, ms[int(.025 * iters)], ms[int(.975 * iters)]


def line(name, rows, h):
    v = [(time.strftime("%m-%d", time.localtime(r["t"])), r[h]) for r in rows if r.get(h) is not None]
    if len(v) < 10:
        return f"{name:44} n={len(v)}", None
    m, lo, hi = boot(v)
    win = 100 * sum(1 for _, x in v if x > 0) / len(v)
    return f"{name:44} n={len(v):<5} {m:+.2f}%  [{lo:+.2f}, {hi:+.2f}]  win {win:4.1f}%", (m, lo, hi)


def main():
    ev = events()
    bases = sorted({e[1] for e in ev})
    print(f"{len(ev)} events from {len(bases)} coins, {len({e[0] for e in ev})} engines: "
          f"{dict(collections.Counter(e[0] for e in ev))}")
    start_ms = int((T0 - 2 * WINDOW) * 1000)
    end_ms = int(time.time() * 1000)
    data = {}
    for n, b in enumerate(bases, 1):
        bars = fetch(b, start_ms, end_ms)
        if bars and len(bars) > 48:
            data[b] = {"t": [x[0] for x in bars], "o": [x[1] for x in bars], "c": [x[2] for x in bars]}
        if n % 100 == 0:
            print(f"  candles {n}/{len(bases)}", flush=True)
    print(f"candles for {len(data)} of {len(bases)} coins")

    market = {}                     # (bar open ms, h) → equal-weight move of every coin

    def mkt(t_ms, h):
        k = (t_ms, h)
        if k not in market:
            moves = []
            for x in data.values():
                i = bisect.bisect_left(x["t"], t_ms)
                if i < len(x["t"]) and x["t"][i] == t_ms and i + h - 1 < len(x["c"]):
                    moves.append(x["c"][i + h - 1] / x["o"][i] - 1)
            market[k] = sum(moves) / len(moves) if len(moves) >= 20 else None
        return market[k]

    rows = []
    hist = collections.defaultdict(list)          # (coin, dir) → [(t, engine)]
    for eng, b, d, t in ev:
        past = [(tt, ee) for tt, ee in hist[(b, d)] if t - tt <= WINDOW]
        hist[(b, d)] = past + [(t, eng)]
        level = len({ee for _, ee in past} | {eng})
        if t < T0 or b not in data:
            continue
        x = data[b]
        t_ms = (int(t) // HOUR + 1) * HOUR * 1000              # the next hourly open
        i = bisect.bisect_left(x["t"], t_ms)
        row = {"eng": eng, "b": b, "d": d, "t": t, "level": level,
               "with": sorted({ee for _, ee in past} - {eng})}
        for h in (4, 24):
            m = mkt(t_ms, h)
            if i < len(x["t"]) and x["t"][i] == t_ms and i + h - 1 < len(x["c"]) and m is not None:
                r = x["c"][i + h - 1] / x["o"][i] - 1
                row[f"r{h}"] = (d * (r - m)) * 100 - COST
        rows.append(row)

    print(f"\n{len(rows)} events measured · cost {COST:.2f}% · market = equal-weight move of {len(data)} coins")
    print("\n── every event, by 共振 level (market-adjusted, net) ──")
    for h in ("r4", "r24"):
        for lvl, name in ((1, "1 engine"), (2, "2 engines"), (3, ">=3 engines")):
            sel = [r for r in rows if (r["level"] >= 3 if lvl == 3 else r["level"] == lvl)]
            print(" ", h, line(name, sel, h)[0])

    def episodes(k):
        last, out = {}, []
        for r in rows:
            key = (r["b"], r["d"])
            if r["level"] >= k and r["t"] - last.get(key, -1e18) > WINDOW:
                last[key] = r["t"]
                out.append(r)
        return out

    print("\n── 共振 EPISODES: the first moment a coin + direction reaches k engines ──")
    single = [r for r in rows if r["level"] == 1]
    mid = sorted(r["t"] for r in rows)[len(rows) // 2]
    verdict = {}
    for k in (2, 3):
        ep = episodes(k)
        for h in ("r4", "r24"):
            print(" ", h, line(f">= {k} engines", ep, h)[0])
        txt, st = line(f">= {k} engines @24h", ep, "r24")
        _, st1 = line("single", single, "r24")
        a = [r["r24"] for r in ep if r.get("r24") is not None and r["t"] < mid]
        b2 = [r["r24"] for r in ep if r.get("r24") is not None and r["t"] >= mid]
        halves = (sum(a) / len(a) if a else None, sum(b2) / len(b2) if b2 else None)
        ok = bool(st and st1 and st[1] > 0 and st[0] > st1[0] and a and b2 and halves[0] > 0 and halves[1] > 0)
        verdict[k] = ok
        print(f"    halves {halves[0] if halves[0] is None else round(halves[0], 2)}% / "
              f"{halves[1] if halves[1] is None else round(halves[1], 2)}% · single-engine mean "
              f"{st1[0]:+.2f}% → {'PASSES' if ok else 'FAILS'}")
        pairs = collections.Counter(tuple(sorted(set(r["with"]) | {r["eng"]})) for r in ep)
        print("    most common combinations:", ", ".join(f"{'+'.join(p)} ×{n}" for p, n in pairs.most_common(5)))
    print("\n── each engine alone (single-engine events, 24h) ──")
    for eng in sorted({r["eng"] for r in rows}):
        print(" ", line(eng, [r for r in single if r["eng"] == eng], "r24")[0])
    json.dump({"rows": rows, "verdict": verdict}, open(os.path.join(CACHE, "result.json"), "w"))


if __name__ == "__main__":
    main()
