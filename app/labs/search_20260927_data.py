"""
Data for the 2026-09-27 strategy search (labs/search_20260927_pit.py and
labs/search_20260927_trend.py). Everything is cached under $SP:

  $SP/cd/<BASE>.json      Bybit daily bars, TODAY's top-40 perps (since 2021-09)
  $SP/cd_all/<BASE>.json  Bybit daily bars, EVERY listed linear USDT perp —
                           so a backtest can pick its universe point-in-time
  $SP/fund/<BASE>.json    Bybit funding prints for the top-40, paged BACKWARDS
                           from now (a startTime before listing returns nothing)
  $SP/spot_BTC.json, spot_ETH.json   Binance spot daily since 2017-08-17

Usage:  SP=/some/cache/dir python labs/search_20260927_data.py
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.chdir(os.path.dirname(HERE))
SP = os.environ["SP"]


def main():
    import ccxt
    import strategy7_scan as SC
    c = SC._SWEEP.client()
    today = int(time.time() * 1000) // 86400000 * 86400000
    since0 = c.parse8601("2021-09-01T00:00:00Z")

    def daily(sym):
        rows, since = [], since0
        while True:
            r = c.fetch_ohlcv(sym, "1d", since=since, limit=1000)
            if not r:
                break
            rows += [x for x in r if not rows or x[0] > rows[-1][0]]
            if len(r) < 1000:
                break
            since = r[-1][0] + 1
            time.sleep(0.15)
        return [x for x in rows if x[0] < today]

    os.makedirs(f"{SP}/cd", exist_ok=True)
    top = SC.universe(c)
    for sym in top:
        fn = f"{SP}/cd/{sym.split('/')[0]}.json"
        if not os.path.exists(fn):
            json.dump(daily(sym), open(fn, "w"))
    os.makedirs(f"{SP}/cd_all", exist_ok=True)
    mk = c.markets or c.load_markets()
    for sym, m in sorted(mk.items()):
        if not (m.get("swap") and m.get("quote") == "USDT" and m.get("linear")
                and m.get("active") and not (m.get("info") or {}).get("symbolType")):
            continue
        b = sym.split("/")[0]
        if os.path.exists(f"{SP}/cd/{b}.json") or os.path.exists(f"{SP}/cd_all/{b}.json"):
            continue
        try:
            json.dump(daily(sym), open(f"{SP}/cd_all/{b}.json", "w"))
        except Exception as e:  # noqa: BLE001
            print(b, "ERR", str(e)[:80])
        time.sleep(0.12)
    os.makedirs(f"{SP}/fund", exist_ok=True)
    for sym in top:
        b = sym.split("/")[0]
        rows, until = {}, int(time.time() * 1000)
        while until > since0:
            r = c.fetch_funding_rate_history(sym, limit=200, params={"endTime": until})
            if not r:
                break
            for x in r:
                rows[x["timestamp"]] = x["fundingRate"]
            first = min(x["timestamp"] for x in r)
            if first >= until:
                break
            until = first - 1
            time.sleep(0.12)
        json.dump(sorted((t, v) for t, v in rows.items() if t >= since0),
                  open(f"{SP}/fund/{b}.json", "w"))
    ex = ccxt.binance({"enableRateLimit": True})
    for sym in ("BTC/USDT", "ETH/USDT"):
        rows, since = [], ex.parse8601("2017-08-17T00:00:00Z")
        while True:
            r = ex.fetch_ohlcv(sym, "1d", since=since, limit=1000)
            if not r:
                break
            rows += [x for x in r if not rows or x[0] > rows[-1][0]]
            if len(r) < 1000:
                break
            since = r[-1][0] + 1
            time.sleep(0.3)
        json.dump([x for x in rows if x[0] < today], open(f"{SP}/spot_{sym[:3]}.json", "w"))


if __name__ == "__main__":
    main()
