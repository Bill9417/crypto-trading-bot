"""~180 days of 15m per symbol, cached to disk so the grid can re-run free."""
import sys, os, json, time
sys.path.insert(0,"/Users/wolfman/wolfscanner/app"); os.chdir("/Users/wolfman/wolfscanner/app")
import strategy3_exec as X
SP = os.environ["SP"]; OUT = f"{SP}/hist"
DAYS = 180
c = X.client(); mk = c.markets or c.load_markets(); tk = c.fetch_tickers()
syms = [s for s,m in mk.items() if m.get("swap") and m.get("quote")=="USDT"
        and m.get("active") and m.get("linear")
        and not m.get("info",{}).get("symbolType")]   # no TradFi perps
syms.sort(key=lambda s: -(float((tk.get(s) or {}).get("quoteVolume") or 0)))
syms = syms[:40]
now_ms = int(time.time()*1000)
start0 = now_ms - DAYS*86400*1000
for n, sym in enumerate(syms, 1):
    fn = f"{OUT}/{sym.replace('/','_').replace(':','-')}.json"
    if os.path.exists(fn):
        print(f"  {n:>2}/40 {sym:<20} cached", flush=True); continue
    bars, since = [], start0
    while since < now_ms:
        try:
            b = c.fetch_ohlcv(sym, "15m", since=since, limit=1000)
        except Exception as e:
            print(f"     {sym} {e}"); break
        if not b: break
        bars.extend(b)
        nxt = int(b[-1][0]) + 15*60*1000
        if nxt <= since: break
        since = nxt
        time.sleep(0.12)
    seen, clean = set(), []
    for r in bars:                       # dedupe, keep order
        if int(r[0]) in seen: continue
        seen.add(int(r[0])); clean.append(r)
    clean.sort(key=lambda r: r[0])
    json.dump(clean, open(fn,"w"))
    span = (clean[-1][0]-clean[0][0])/86400000 if clean else 0
    print(f"  {n:>2}/40 {sym:<20} {len(clean):>6} bars  {span:.0f}d", flush=True)
print("done")
