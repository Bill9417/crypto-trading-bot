"""Daily bars, top-N USDT perps, ~4 years — the data both claims need.

Deliberately the SAME universe filter the live scanners use: swap + USDT +
active + linear + no symbolType (that last one is what keeps Bybit's stock and
commodity perps out; a "weekend effect" measured on MSTR-perp would be the US
market's weekend, not crypto's).
"""
import os, sys, json, time
sys.path.insert(0, "/Users/wolfman/wolfscanner/app")
os.chdir("/Users/wolfman/wolfscanner/app")
import strategy3_exec as X

OUT = os.environ["OUT"]; os.makedirs(OUT, exist_ok=True)
N = int(os.environ.get("N", "90"))
c = X.client(); mk = c.markets or c.load_markets(); tk = c.fetch_tickers()
syms = [s for s, m in mk.items()
        if m.get("swap") and m.get("quote") == "USDT" and m.get("active")
        and m.get("linear") and not (m.get("info") or {}).get("symbolType")]
syms.sort(key=lambda s: -(float((tk.get(s) or {}).get("quoteVolume") or 0)))
syms = syms[:N]
json.dump(syms, open(f"{OUT}/_universe.json", "w"))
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
            print(f"  {sym}: {e}", flush=True); break
        if not b: break
        rows.extend(b)
        nxt = int(b[-1][0]) + 86400000
        if nxt <= since or len(b) < 1000: break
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
        print(f"  {n}/{len(syms)} …{sym} {len(clean)} days", flush=True)
print(f"done — {ok} symbols with 300+ daily bars", flush=True)
