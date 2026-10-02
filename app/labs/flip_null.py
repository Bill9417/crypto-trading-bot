"""壓力翻支撐 — does the detector's PICK beat a random coin at the same moment?

Owner, 2026-10-03: 「so much lose — you have enough data to improve and
provide the best signal」. The forward record (trade_log, source=flip) held
952 settled longs 09-24 → 10-03: net -0.48R, gross -0.31R, win 21.6% at a 2R
target (break-even 33%). A target dial moved the win rate 22% → 59% and left
net negative at every setting, and BTC rose 0.6% over the window — so before
any exit or filter, the question is whether the pick carries information.

Every trade here is settled by strategy4_outcomes.settle(), the function the
record itself uses: stop before target inside a candle, nothing scored before
the trade existed, 48h hold, costs from the stop size (trade_costs).

  REAL     each recorded signal re-simulated from candles: entry at the open
           of the first 15m bar after it fired, its own stop % and R:R
  NULL A   same moment, same bracket, a RANDOM coin from the same universe
  NULL B   same coin, same bracket, a RANDOM moment in the window
  CONTROL  NULL A where PEEK of the draws take the coin that rises most over
           the next 4h — proves the harness can see an edge of that size
  FADE     the mirror trade (short, stop at the long's target, target at the
           long's stop), against the same mirror on random coins

Intervals are a day-clustered bootstrap (labs/lab.py): thirty coins firing
into one drop are one observation, not thirty.

    python labs/flip_null.py            # first run fetches ~3 min, then cached
    python labs/flip_null.py book       # out of sample: the book's earlier signals
"""
import bisect
import collections
import json
import os
import random
import statistics as st
import sys
import time

sys.path.insert(0, "/Users/wolfman/wolfscanner/app")
os.chdir("/Users/wolfman/wolfscanner/app")
import requests  # noqa: E402

import paths  # noqa: E402
import strategy4_outcomes as S4O  # noqa: E402

CACHE = os.path.join(os.environ.get("SP") or os.path.join(paths.APP_DIR, "research_cache"), "flip_null")
K = 20                 # null draws per signal
PEEK = 0.15            # positive control
HOLD_H = 48            # the record's TRACK_HOURS
BAR_MS = 15 * 60 * 1000
HOLD_BARS = HOLD_H * 4
random.seed(20261003)


def _id(sym: str) -> str:
    return sym.split(":")[0].replace("/", "")


def fetch(sym: str, start_ms: int, end_ms: int):
    fn = os.path.join(CACHE, f"{_id(sym)}_{start_ms // 3600000}_{end_ms // 3600000}.json")
    if os.path.exists(fn):
        return json.load(open(fn))
    bars, since = [], start_ms
    while since < end_ms:
        for _ in range(5):
            try:
                r = requests.get("https://fapi.binance.com/fapi/v1/klines", timeout=20,
                                 params={"symbol": _id(sym), "interval": "15m", "startTime": since,
                                         "endTime": end_ms, "limit": 1000})
            except requests.RequestException:
                time.sleep(5)
                continue
            if r.status_code in (418, 429):
                time.sleep(65)
                continue
            # The live scanners share this IP's 2400/min — never crowd them.
            if int(r.headers.get("X-MBX-USED-WEIGHT-1M") or 0) > 900:
                time.sleep(30)
            break
        else:
            return None
        if r.status_code != 200:
            return None                                   # delisted since
        b = r.json()
        if not b:
            break
        bars += [[int(x[0]), float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[5])] for x in b]
        nxt = int(b[-1][0]) + BAR_MS
        if nxt <= since:
            break
        since = nxt
        time.sleep(0.5)
    os.makedirs(CACHE, exist_ok=True)
    json.dump(bars, open(fn, "w"))
    return bars


def trade(series, t_ms: int, stop_pct: float, rr: float, side: str = "long"):
    """Settle one bracket entered at the first bar opening at/after t_ms.
    None when the data cannot cover a full hold (never a guess)."""
    bars, starts = series
    i = bisect.bisect_left(starts, t_ms)
    if i + HOLD_BARS >= len(bars):
        return None
    entry = bars[i][1]
    move = stop_pct / 100.0
    if side == "long":
        sl, tp = entry * (1 - move), entry * (1 + rr * move)
    else:
        sl, tp = entry * (1 + move), entry * (1 - rr * move)
    t = {"entry": entry, "sl": sl, "tp": tp, "side": side, "stop_pct": stop_pct,
         "bar_ts": bars[i][0] - 1}
    res = S4O.settle(t, bars[i:i + HOLD_BARS + 1], now_ts=bars[i][0] / 1000 + HOLD_H * 3600,
                     track_hours=HOLD_H, not_before_ms=bars[i][0])
    return (res["r_gross"], res["r"], res["outcome"]) if res else None


def ret_4h(series, t_ms: int):
    bars, starts = series
    i = bisect.bisect_left(starts, t_ms)
    if i + 16 >= len(bars):
        return None
    return bars[i + 16][4] / bars[i][1] - 1


def day_boot(per_signal: list, iters: int = 2000):
    """per_signal: [(day, value)] → (mean, lo, hi), resampling whole days."""
    days = collections.defaultdict(list)
    for d, v in per_signal:
        days[d].append(v)
    keys = list(days)
    rng = random.Random(7)
    means = []
    for _ in range(iters):
        pick = [days[rng.choice(keys)] for _ in keys]
        flat = [v for g in pick for v in g]
        means.append(sum(flat) / len(flat))
    means.sort()
    m = sum(v for _, v in per_signal) / len(per_signal)
    return m, means[int(0.025 * iters)], means[int(0.975 * iters)]


def fmt(t):
    return f"{t[0]:+.3f}R [{t[1]:+.3f}, {t[2]:+.3f}]"


def main():
    d = json.load(open(paths.data("trade_log.json")))
    rows = d.get("rows") if isinstance(d, dict) else d
    sig = [r for r in rows if r.get("source") == "flip" and r.get("r") is not None
           and r.get("stop_pct") and r.get("rr") and r.get("side") == "long"]
    if "book" in sys.argv[1:]:
        # OUT OF SAMPLE: the board's own book (a slot-capped subset of the same
        # detector), only what fired BEFORE the trade log's window begins.
        first = min(r["fired_ts"] for r in sig)
        book = json.load(open(paths.data("flip_outcomes.json")))
        sig = [r for r in book.get("closed") or [] if r.get("fired_ts") and r["fired_ts"] < first
               and r.get("stop_pct") and r.get("rr") and r.get("side") == "long"]
    t0 = int(min(r["fired_ts"] for r in sig) * 1000) - 2 * 3600 * 1000
    end = int(time.time() * 1000)
    universe = sorted({r["symbol"] for r in sig})
    print(f"{len(sig)} recorded longs on {len(universe)} coins; fetching 15m candles…", flush=True)
    data = {}
    for n, sym in enumerate(universe, 1):
        b = fetch(sym, t0, end)
        if b and len(b) > HOLD_BARS:
            data[sym] = (b, [x[0] for x in b])
        if n % 50 == 0:
            print(f"  {n}/{len(universe)}", flush=True)
    coins = sorted(data)
    cutoff = end - HOLD_H * 3600 * 1000 - BAR_MS
    use = [r for r in sig if r["symbol"] in data and r["fired_ts"] * 1000 < cutoff]
    print(f"{len(coins)} coins with candles · {len(use)} signals with a full {HOLD_H}h hold behind them\n")

    out = collections.defaultdict(list)       # name -> [(day, gross, net, win)]
    diffs = collections.defaultdict(list)     # name -> [(day, real - null)]
    agree = []
    lo_t, hi_t = min(r["fired_ts"] for r in use), max(r["fired_ts"] for r in use)
    for r in use:
        t_ms = int(r["fired_ts"] * 1000)
        day = time.strftime("%Y-%m-%d", time.localtime(r["fired_ts"]))
        s, k = float(r["stop_pct"]), float(r["rr"])
        real = trade(data[r["symbol"]], t_ms, s, k)
        if not real:
            continue
        agree.append(real[2] == r["outcome"])
        tags = ["all"] + (["full_setup"] if r.get("full_setup") else ["partial"]) \
            + (["blue_sky"] if r.get("blue_sky") else ["ceiling"])
        others = [c for c in coins if c != r["symbol"]]
        na, nb, ctl, fade_null = [], [], [], []
        fut = None
        for _ in range(K):
            c = random.choice(others)
            a = trade(data[c], t_ms, s, k)
            if a:
                na.append(a)
            tb = random.randint(int(lo_t * 1000), int(hi_t * 1000))
            b = trade(data[r["symbol"]], tb, s, k)
            if b:
                nb.append(b)
            if random.random() < PEEK:
                if fut is None:
                    rets = [(ret_4h(data[x], t_ms), x) for x in others]
                    fut = max((v, x) for v, x in rets if v is not None)[1]
                c = fut
            p = trade(data[c], t_ms, s, k)
            if p:
                ctl.append(p)
            f = trade(data[random.choice(others)], t_ms, k * s, 1.0 / k, side="short")
            if f:
                fade_null.append(f)
        fade = trade(data[r["symbol"]], t_ms, k * s, 1.0 / k, side="short")
        if not (na and nb and ctl and fade_null and fade):
            continue
        for tag in tags:
            out[f"REAL {tag}"].append((day, real[0], real[1], real[2] == "tp"))
            diffs[f"REAL - NULL A  {tag}"].append((day, real[0] - st.mean(x[0] for x in na)))
            diffs[f"REAL - NULL B  {tag}"].append((day, real[0] - st.mean(x[0] for x in nb)))
        out["NULL A"] += [(day, st.mean(x[0] for x in na), st.mean(x[1] for x in na),
                           st.mean(x[2] == "tp" for x in na))]
        out["NULL B"] += [(day, st.mean(x[0] for x in nb), st.mean(x[1] for x in nb),
                           st.mean(x[2] == "tp" for x in nb))]
        out["CONTROL"] += [(day, st.mean(x[0] for x in ctl), st.mean(x[1] for x in ctl),
                            st.mean(x[2] == "tp" for x in ctl))]
        diffs["CONTROL - NULL A"].append((day, st.mean(x[0] for x in ctl) - st.mean(x[0] for x in na)))
        out["FADE"].append((day, fade[0], fade[1], fade[2] == "tp"))
        out["FADE NULL"] += [(day, st.mean(x[0] for x in fade_null), st.mean(x[1] for x in fade_null),
                              st.mean(x[2] == "tp" for x in fade_null))]
        diffs["FADE - FADE NULL"].append((day, fade[0] - st.mean(x[0] for x in fade_null)))

    print(f"re-simulated outcome matches the recorded one: {100 * sum(agree) / len(agree):.0f}% of {len(agree)}")
    print(f"window {time.strftime('%m-%d', time.localtime(lo_t))} → {time.strftime('%m-%d %H:%M', time.localtime(hi_t))} · "
          f"{len({x[0] for x in out['REAL all']})} days · K={K} draws per signal\n")
    print(f"{'':22}{'n':>5} {'win':>6}   {'gross (day-clustered 95%)':28} {'net':28}")
    for name in ("REAL all", "REAL full_setup", "REAL partial", "REAL blue_sky", "REAL ceiling",
                 "NULL A", "NULL B", "CONTROL", "FADE", "FADE NULL"):
        v = out.get(name) or []
        if len(v) < 10:
            continue
        g = day_boot([(x[0], x[1]) for x in v])
        n_ = day_boot([(x[0], x[2]) for x in v])
        print(f"{name:22}{len(v):>5} {100 * st.mean(x[3] for x in v):5.1f}%   {fmt(g):28} {fmt(n_)}")
    print("\nEDGE = the pick minus its null, gross R, same bracket and moment:")
    for name in sorted(diffs):
        v = diffs[name]
        if len(v) >= 10:
            print(f"  {name:26} n={len(v):>4}  {fmt(day_boot(v))}")
    res = {k: day_boot([(x[0], x[1]) for x in v]) for k, v in out.items() if len(v) >= 10}
    res.update({k: day_boot(v) for k, v in diffs.items() if len(v) >= 10})
    name = "result_book.json" if "book" in sys.argv[1:] else "result.json"
    json.dump({"measured": time.strftime("%Y-%m-%d %H:%M"), "n_signals": len(out["REAL all"]),
               "results": res}, open(os.path.join(CACHE, name), "w"), indent=1)


if __name__ == "__main__":
    main()
