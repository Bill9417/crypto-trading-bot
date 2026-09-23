"""Bybit funding history for the S7 universe, over the SAME span as its bars.

S7's measured +4.910% per trade charges maker fees in and out. It does NOT
charge funding, and S7 trades PERPS: a long pays funding every 8 hours for as
long as it is held. The 2026-09-03 exit widening took the average hold from
3.1 days to 8.6 (cap 20), which multiplies that unaccounted cost by ~2.8x
without anyone re-measuring it.

This fetches the real rates rather than assuming 0.01%/8h, because the assumed
number is exactly the kind of neutral default this project keeps getting
burned by. Written next to the daily bars so the two are keyed the same way.
"""
import os, sys, json, glob, time
sys.path.insert(0, "/Users/wolfman/wolfscanner/app")
os.chdir("/Users/wolfman/wolfscanner/app")
import strategy3_exec as X

SP = os.environ["SP"]
OUT = f"{SP}/fund"
os.makedirs(OUT, exist_ok=True)
c = X.client()

syms = [os.path.basename(f)[:-5].replace("_", "/").replace("-", ":")
        for f in sorted(glob.glob(f"{SP}/cd/*.json"))]
print(f"{len(syms)} symbols")

for n, sym in enumerate(syms, 1):
    fn = f"{OUT}/{sym.replace('/','_').replace(':','-')}.json"
    if os.path.exists(fn):
        continue
    bars = json.load(open(f"{SP}/cd/{os.path.basename(fn)}"))
    since = int(bars[0][0])
    rows, guard = [], 0
    while since < int(time.time() * 1000) and guard < 200:
        guard += 1
        try:
            h = c.fetch_funding_rate_history(sym, since=since, limit=200)
        except Exception as e:
            print(f"  {sym}: {e}")
            break
        if not h:
            break
        rows.extend([[int(r["timestamp"]), float(r["fundingRate"])] for r in h])
        nxt = int(h[-1]["timestamp"]) + 1
        if nxt <= since:
            break
        since = nxt
        time.sleep(0.08)
    seen, clean = set(), []
    for ts, rate in sorted(rows):
        if ts in seen:
            continue
        seen.add(ts)
        clean.append([ts, rate])
    if clean:
        json.dump(clean, open(fn, "w"))
    print(f"  [{n}/{len(syms)}] {sym}: {len(clean)} prints "
          f"{time.strftime('%Y-%m-%d', time.gmtime(clean[0][0]/1000)) if clean else '-'}"
          f" → {time.strftime('%Y-%m-%d', time.gmtime(clean[-1][0]/1000)) if clean else '-'}")
print("done")
