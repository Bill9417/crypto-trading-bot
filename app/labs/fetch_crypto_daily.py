"""Daily bars for the large caps, 4 years — enough for a 200-day SMA.

The 180-day 15m cache cannot answer a daily-timeframe question: a 200-day SMA
needs 200 daily bars and 180 days does not have them. This is the data the S6
rule would need if it were pointed at crypto instead of US stocks.
"""
import os, sys, json, time
sys.path.insert(0, "/Users/wolfman/wolfscanner/app")
os.chdir("/Users/wolfman/wolfscanner/app")
import strategy3_exec as X
SP = os.environ["SP"]; OUT = f"{SP}/cd"; os.makedirs(OUT, exist_ok=True)
c = X.client(); mk = c.markets or c.load_markets(); tk = c.fetch_tickers()
syms = [s for s, m in mk.items()
        if m.get("swap") and m.get("quote") == "USDT" and m.get("active")
        and m.get("linear") and not (m.get("info") or {}).get("symbolType")]
syms.sort(key=lambda s: -(float((tk.get(s) or {}).get("quoteVolume") or 0)))
syms = syms[:40]
start = int((time.time() - 4 * 365 * 86400) * 1000)
ok = 0
for n, sym in enumerate(syms, 1):
    fn = f"{OUT}/{sym.replace('/','_').replace(':','-')}.json"
    if os.path.exists(fn):
        ok += 1; continue
    rows, since = [], start
    while since < int(time.time() * 1000):
        try:
            b = c.fetch_ohlcv(sym, "1d", since=since, limit=1000)
        except Exception as e:
            print(f"  {sym}: {e}"); break
        if not b:
            break
        rows.extend(b)
        nxt = int(b[-1][0]) + 86400000
        if nxt <= since or len(b) < 1000:
            break
        since = nxt
        time.sleep(0.12)
    seen, clean = set(), []
    for r in rows:
        if int(r[0]) in seen: continue
        seen.add(int(r[0])); clean.append(r)
    clean.sort()
    if len(clean) >= 300:
        json.dump(clean, open(fn, "w")); ok += 1
    if n % 10 == 0:
        print(f"  {n}/40 …{sym} {len(clean)} days", flush=True)
print(f"done — {ok} with 300+ daily bars")
