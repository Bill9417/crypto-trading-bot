"""
🧪 Build the rival's score, then measure it.

WHAT THIS IS. 數據獵手 (datahunterx.com) grades every coin with an additive
scorecard and ranks 做多推薦 / 做空推薦 from it. Its own coin page shows the
arithmetic, which is the useful part — from the product's screenshots:

    市場結構   主動做多 (OI 1H +9.8% / CVD 買壓)          +40 分
    價格結構   盤整結構                                    +0 分
    動能 1H    +13.07%                                     +8 分
    動能 24H   +134.79%                                    +4 分
    資金費率   空方過熱 · 嘎空確認                         +8 分
    多空比     散戶多頭 51.6%                              +0 分
    相對強度   vs BTC +134.5%                              (+)

This module reconstructs that, runs it over every liquid USDT perp for the
whole window Binance's derivative endpoints retain, and asks the only question
that matters: **does ranking by this score beat picking coins at random in the
same hour?**

WHY THE NULL IS "THE SAME HOUR, EVERY OTHER COIN". A ranking system's claim is
purely cross-sectional — "these five are better than those two hundred RIGHT
NOW". Comparing its picks to a flat benchmark grades the market instead of the
ranking: in a week everything rose, any long-only ranking looks brilliant. So
each hour's picks are measured against the mean of every coin scored that same
hour. Market direction cancels exactly, and what is left is selection skill.

⚠️ WHAT THIS CANNOT SETTLE. The derivative endpoints
(openInterestHist / globalLongShortAccountRatio / takerlongshortRatio) retain
500 hourly bars — about 21 days. That is ONE regime. A negative result over
21 days is not proof the score never works; it is evidence about this window,
and the per-day breakdown is printed so a single bad day cannot carry it.
The reconstruction is also inferred from screenshots, so the weights are
approximate — which is why `--ablate` re-runs it with each factor alone, and
why a result that survives every weighting is worth more than the headline.

    python labs/rival_score.py [--coins 120] [--ablate]
"""
import json
import os
import statistics as st
import sys
import time

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import market_data  # noqa: E402

BASE = "https://fapi.binance.com"
PACE = 0.10
CACHE = os.path.join("labs", ".rival_cache.json")

# Their weights, read off the product's own 評分依據 panel.
W = {
    "structure": 40.0,   # OI rising AND taker-buy pressure — the dominant term
    "mom_1h": 8.0,
    "mom_24h": 4.0,
    "funding": 8.0,
    "ls_ratio": 4.0,
    "rel_btc": 8.0,
}
TOP_N = 5
HORIZONS = (1, 4, 24)


def _get(path, **params):
    for attempt in range(4):
        try:
            r = requests.get(BASE + path, params=params, timeout=20)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (418, 429):
                time.sleep(2 + 3 * attempt)
                continue
            return None
        except Exception:  # noqa: BLE001
            time.sleep(1 + attempt)
    return None


def universe(n):
    rows = _get("/fapi/v1/ticker/24hr") or []
    info = _get("/fapi/v1/exchangeInfo") or {}
    ok = {}
    for m in (info.get("symbols") or []):
        if m.get("contractType") != "PERPETUAL" or m.get("status") != "TRADING":
            continue
        if m.get("quoteAsset") != "USDT":
            continue
        # Stock and commodity perps step at the US open and flatline all
        # weekend, so the calendar alone ranks them extreme. Same trap the
        # crowd radar hit on its first live sweep.
        if market_data.is_tradfi_market(m):
            continue
        ok[m["symbol"]] = True
    rows = [r for r in rows if r["symbol"] in ok]
    rows.sort(key=lambda r: -float(r.get("quoteVolume") or 0))
    return [r["symbol"] for r in rows[:n]]


def fetch(sym):
    """Everything the scorecard needs for one coin, aligned to the hour."""
    k = _get("/fapi/v1/klines", symbol=sym, interval="1h", limit=500)
    time.sleep(PACE)
    oi = _get("/futures/data/openInterestHist", symbol=sym, period="1h", limit=500)
    time.sleep(PACE)
    tk = _get("/futures/data/takerlongshortRatio", symbol=sym, period="1h", limit=500)
    time.sleep(PACE)
    ls = _get("/futures/data/globalLongShortAccountRatio", symbol=sym,
              period="1h", limit=500)
    time.sleep(PACE)
    if not k or not oi or not tk or not ls:
        return None
    # Key everything by the bar's CLOSE hour so nothing borrows a later bar.
    # Kline index 6 is close time; the derivative feeds stamp bar start, so
    # they are advanced by one hour to line up with the close that ends them.
    bars = {}
    for r in k:
        h = int(r[6]) // 3_600_000
        bars[h] = {"close": float(r[4]), "vol": float(r[5]),
                   "buy": float(r[9]), "quote": float(r[7])}
    for r in oi:
        h = int(r["timestamp"]) // 3_600_000 + 1
        if h in bars:
            bars[h]["oi"] = float(r["sumOpenInterest"])
    for r in tk:
        h = int(r["timestamp"]) // 3_600_000 + 1
        if h in bars:
            bars[h]["taker"] = float(r["buySellRatio"])
    for r in ls:
        h = int(r["timestamp"]) // 3_600_000 + 1
        if h in bars:
            bars[h]["ls"] = float(r["longShortRatio"])
    return bars


def load_all(syms, refresh=False):
    if os.path.exists(CACHE) and not refresh:
        with open(CACHE, encoding="utf-8") as f:
            d = json.load(f)
        if set(d.get("syms") or ()) >= set(syms):
            print(f"cache hit — {len(d['data'])} coins")
            return {s: {int(h): v for h, v in b.items()}
                    for s, b in d["data"].items()}
    data = {}
    for i, s in enumerate(syms, 1):
        b = fetch(s)
        if b:
            data[s] = b
        if i % 20 == 0:
            print(f"  fetched {i}/{len(syms)}")
    with open(CACHE, "w", encoding="utf-8") as f:
        json.dump({"syms": syms, "data": data}, f)
    print(f"fetched {len(data)} coins")
    return data


def score_at(bars, h, btc_mom):
    """Their scorecard for one coin at hour h, or None if unreadable.

    Every term needs BOTH a current and a prior reading, and a missing one
    drops the coin from that hour rather than contributing zero — a factor
    scored 0 for want of data is a vote, and this project has shipped that
    mistake five times.
    """
    cur, prev, p24 = bars.get(h), bars.get(h - 1), bars.get(h - 24)
    if not cur or not prev or not p24:
        return None
    for k in ("oi", "taker", "ls"):
        if cur.get(k) is None or prev.get(k) is None:
            return None
    if not prev["oi"] or not prev["close"] or not p24["close"]:
        return None

    oi_pct = (cur["oi"] / prev["oi"] - 1.0) * 100.0
    mom_1h = (cur["close"] / prev["close"] - 1.0) * 100.0
    mom_24h = (cur["close"] / p24["close"] - 1.0) * 100.0
    # CVD proxy on the AGGRESSOR side: kline field 9 is taker BUY quote volume,
    # so buy-share above half is real buy pressure, not a spliced series.
    buy_share = (cur["buy"] / cur["quote"]) if cur.get("quote") else 0.5

    s = 0.0
    # 市場結構 — the dominant term, and the one their card describes as
    # "主動做多 (OI 1H +9.8% / CVD 買壓)": open interest building WITH taker
    # buyers leaning in. Scored as a signed product so a build against the
    # buyers reads negative rather than merely unscored.
    struct = 1.0 if (oi_pct > 0 and buy_share > 0.5) else \
             -1.0 if (oi_pct > 0 and buy_share < 0.5) else 0.0
    s += W["structure"] * struct
    s += W["mom_1h"] * max(-1.0, min(1.0, mom_1h / 5.0))
    s += W["mom_24h"] * max(-1.0, min(1.0, mom_24h / 20.0))
    # 資金費率 · 空方過熱 → 嘎空: the crowded side pays, and their card treats
    # the SHORTS paying as bullish confirmation.
    s += W["funding"] * max(-1.0, min(1.0, (cur["taker"] - 1.0)))
    # 多空比 contrarian, as their card reads it (散戶多頭 = mild negative).
    s += W["ls_ratio"] * max(-1.0, min(1.0, (1.0 - cur["ls"])))
    if btc_mom is not None:
        s += W["rel_btc"] * max(-1.0, min(1.0, (mom_24h - btc_mom) / 20.0))
    return {"score": s, "oi_pct": oi_pct, "mom_1h": mom_1h,
            "mom_24h": mom_24h, "buy_share": buy_share,
            "taker": cur["taker"], "ls": cur["ls"], "close": cur["close"]}


def fwd(bars, h, hours):
    a, b = bars.get(h), bars.get(h + hours)
    if not a or not b or not a["close"]:
        return None
    return (b["close"] / a["close"] - 1.0) * 100.0


def ci(v):
    """A naive interval, kept only so the two can be printed side by side.

    ⚠️ IT IS TOO NARROW AND THE CODE SAYS SO. Consecutive hours hold largely
    the SAME top five — a coin that scores highest at 14:00 usually still does
    at 15:00 — so 452 hourly readings are nowhere near 452 independent
    observations. `day_ci` below is the one to read.
    """
    if len(v) < 2:
        return (None, None)
    se = st.stdev(v) / len(v) ** 0.5
    m = st.mean(v)
    return (m - 1.96 * se, m + 1.96 * se)


def day_ci(per_day):
    """The honest error bar: one observation per DAY.

    The overlap that makes the hourly interval a fiction stops at the day
    boundary for a 24h horizon — two different days' picks are close to
    independent draws, while two adjacent hours' picks are nearly the same
    trade counted twice.
    """
    days = [st.mean(v) for v in per_day.values() if v]
    if len(days) < 3:
        return (None, None, len(days))
    se = st.stdev(days) / len(days) ** 0.5
    m = st.mean(days)
    return (m - 1.96 * se, m + 1.96 * se, len(days))


def trimmed(v, k):
    """The mean after dropping the k best readings.

    A mean nine times its own median is carried by a tail, and the question
    that settles is how short that tail is. If dropping five hours out of four
    hundred flattens it, the edge was those five hours.
    """
    if len(v) <= k:
        return None
    return st.mean(sorted(v)[:-k]) if k else st.mean(v)


def run(data, weights=None, tag="full", quiet=False):
    global W
    keep, W = W, (weights or W)
    try:
        btc = data.get("BTCUSDT") or {}
        hours = sorted({h for b in data.values() for h in b})
        picks = {n: [] for n in HORIZONS}     # top-N minus the same hour's mean
        market = {n: [] for n in HORIZONS}
        deciles = {n: [[] for _ in range(10)] for n in HORIZONS}
        per_day = {}
        n_hours = 0

        for h in hours:
            bm = None
            if btc.get(h) and btc.get(h - 24) and btc[h - 24]["close"]:
                bm = (btc[h]["close"] / btc[h - 24]["close"] - 1.0) * 100.0
            scored = []
            for sym, bars in data.items():
                r = score_at(bars, h, bm)
                if r:
                    scored.append((sym, r["score"], bars))
            if len(scored) < 30:
                continue
            n_hours += 1
            scored.sort(key=lambda x: -x[1])
            day = time.strftime("%m-%d", time.localtime(h * 3600))
            for n in HORIZONS:
                rets = [(s, fwd(b, h, n)) for s, _sc, b in scored]
                rets = [(s, r) for s, r in rets if r is not None]
                if len(rets) < 30:
                    continue
                by = {s: r for s, r in rets}
                allr = [r for _s, r in rets]
                mkt = st.mean(allr)
                top = [by[s] for s, _sc, _b in scored[:TOP_N] if s in by]
                if top:
                    # THE EDGE IS PICK MINUS MARKET, in the same hour. A raw
                    # return would grade the market, not the ranking.
                    picks[n].append(st.mean(top) - mkt)
                    market[n].append(mkt)
                    if n == 24:
                        per_day.setdefault(day, []).append(st.mean(top) - mkt)
                ranked = [s for s, _sc, _b in scored if s in by]
                for i, s in enumerate(ranked):
                    d = min(9, i * 10 // len(ranked))
                    deciles[n][d].append(by[s] - mkt)

        if not quiet:
            print(f"\n══ {tag} ══  {n_hours} hours scored, "
                  f"{len(data)} coins, top-{TOP_N} each hour")
            for n in HORIZONS:
                v = picks[n]
                if not v:
                    print(f"  {n:2d}h: no data")
                    continue
                lo, hi = ci(v)
                mk = st.mean(market[n]) if market[n] else 0.0
                print(f"  {n:2d}h  edge {st.mean(v):+.3f}%  "
                      f"median {st.median(v):+.3f}%  "
                      f"naive CI [{lo:+.3f}, {hi:+.3f}]  "
                      f"n={len(v)}  (market that hour {mk:+.3f}%)")
            if per_day:
                dlo, dhi, nd = day_ci(per_day)
                if dlo is not None:
                    print(f"  24h  DAY-CLUSTERED CI [{dlo:+.3f}, {dhi:+.3f}] "
                          f"over {nd} days  <- the honest one")
            v24 = picks[24]
            if v24:
                bits = []
                for k in (0, 1, 5, 10):
                    t = trimmed(v24, k)
                    if t is not None:
                        bits.append(f"drop {k}: {t:+.3f}%")
                print(f"  24h tail sensitivity — {' · '.join(bits)}")
            d = deciles[24]
            if any(d):
                cells = " ".join(f"{st.mean(x):+.2f}" if x else "  —  " for x in d)
                print(f"  24h by score decile (best→worst): {cells}")
            if per_day:
                pos = sum(1 for v in per_day.values() if st.mean(v) > 0)
                print(f"  24h positive on {pos}/{len(per_day)} days")
        dlo, dhi, nd = day_ci(per_day) if per_day else (None, None, 0)
        return {
            "tag": tag, "hours": n_hours, "coins": len(data), "top_n": TOP_N,
            "edge": {str(n): (st.mean(picks[n]) if picks[n] else None)
                     for n in HORIZONS},
            "median": {str(n): (st.median(picks[n]) if picks[n] else None)
                       for n in HORIZONS},
            "n": {str(n): len(picks[n]) for n in HORIZONS},
            "naive_ci": {str(n): list(ci(picks[n])) for n in HORIZONS},
            "day_ci": [dlo, dhi], "days": nd,
            "days_positive": sum(1 for v in per_day.values() if st.mean(v) > 0),
            "deciles": [st.mean(x) if x else None for x in deciles[24]],
            "market_24h": st.mean(market[24]) if market[24] else None,
            "trim": {str(k): trimmed(picks[24], k) for k in (0, 1, 5, 10)},
        }
    finally:
        W = keep


def main():
    n = 120
    if "--coins" in sys.argv:
        n = int(sys.argv[sys.argv.index("--coins") + 1])
    syms = universe(n)
    print(f"universe: {len(syms)} liquid USDT perps")
    data = load_all(syms, refresh="--refresh" in sys.argv)
    if len(data) < 30:
        print("not enough data")
        return
    out = {"ran_ts": time.time(), "window_days": 21,
           "variants": [run(data, tag="composite (their weights)")]}

    if "--ablate" in sys.argv:
        # ONE FACTOR AT A TIME. The weights are inferred from screenshots, so
        # a headline that only holds at one weighting is not a finding. If
        # every single-factor version is also flat, the composite's result is
        # about the factors and not about how they were mixed.
        for k in W:
            out["variants"].append(run(
                data, weights={j: (W[j] if j == k else 0.0) for j in W},
                tag=f"only {k}"))
        out["variants"].append(run(data, weights={k: 1.0 for k in W},
                                   tag="equal weights"))
    dst = "composite_score_study.json"
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    print(f"\nwrote {dst} — {len(out['variants'])} variants")


if __name__ == "__main__":
    main()
