"""Symbols 41-120 by turnover — the out-of-sample universe.

The rule was chosen while looking at the top 40. Re-running it on coins that
were never in the room is the one test a grid search cannot fake.
"""
import os, sys, json, time
sys.path.insert(0, "/Users/wolfman/wolfscanner/app")
os.chdir("/Users/wolfman/wolfscanner/app")
import strategy3_exec as X
SP = os.environ["SP"]; OUT = f"{SP}/oos"; os.makedirs(OUT, exist_ok=True)
c = X.client(); mk = c.markets or c.load_markets(); tk = c.fetch_tickers()
syms = [s for s, m in mk.items() if m.get("swap") and m.get("quote") == "USDT"
        and m.get("active") and m.get("linear")
        and not m.get("info", {}).get("symbolType")]
syms.sort(key=lambda s: -(float((tk.get(s) or {}).get("quoteVolume") or 0)))
syms = syms[40:120]
now = int(time.time() * 1000); start0 = now - 180 * 86400 * 1000
for n, sym in enumerate(syms, 1):
    fn = f"{OUT}/{sym.replace('/','_').replace(':','-')}.json"
    if os.path.exists(fn):
        continue
    bars, since = [], start0
    while since < now:
        try:
            b = c.fetch_ohlcv(sym, "15m", since=since, limit=1000)
        except Exception as e:
            print(f"  {sym} {e}", flush=True); break
        if not b:
            break
        bars.extend(b)
        nxt = int(b[-1][0]) + 900000
        if nxt <= since:
            break
        since = nxt
        time.sleep(0.12)
    seen, clean = set(), []
    for r in bars:
        if int(r[0]) in seen:
            continue
        seen.add(int(r[0])); clean.append(r)
    clean.sort(key=lambda r: r[0])
    json.dump(clean, open(fn, "w"))
    if n % 10 == 0:
        print(f"  {n}/80 …{sym} {len(clean)} bars", flush=True)
print("done")
