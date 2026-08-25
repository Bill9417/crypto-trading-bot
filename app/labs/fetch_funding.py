"""Funding-rate history for every coin already cached, 180 days.

Funding is the cleanest crowded-positioning read there is: it is literally the
price longs pay shorts to stay in. When it is high, longs are crowded — and
shorting a high-funding coin EARNS that carry rather than paying it, so this
is the one version of 反指標 with a mechanism behind it rather than just a
sign flip.
"""
import os, sys, json, glob, time
sys.path.insert(0, "/Users/wolfman/wolfscanner/app")
os.chdir("/Users/wolfman/wolfscanner/app")
import strategy3_exec as X
SP = os.environ["SP"]
OUT = f"{SP}/funding"; os.makedirs(OUT, exist_ok=True)
DAYS = 180
c = X.client()
syms = []
for d in ("hist", "oos"):
    for fn in sorted(glob.glob(f"{SP}/{d}/*.json")):
        syms.append(os.path.basename(fn)[:-5].replace("_", "/").replace("-", ":"))
start = int((time.time() - DAYS * 86400) * 1000)
for n, sym in enumerate(syms, 1):
    fn = f"{OUT}/{sym.replace('/','_').replace(':','-')}.json"
    if os.path.exists(fn):
        continue
    rows, since = [], start
    while True:
        try:
            r = c.fetch_funding_rate_history(sym, since=since, limit=200)
        except Exception as e:
            print(f"  {sym}: {e}", flush=True); break
        if not r:
            break
        rows.extend(r)
        nxt = int(r[-1]["timestamp"]) + 1
        if nxt <= since or len(r) < 200:
            break
        since = nxt
        time.sleep(0.12)
    seen, clean = set(), []
    for x in rows:
        t = int(x["timestamp"])
        if t in seen:
            continue
        seen.add(t)
        clean.append([t, float(x["fundingRate"])])
    clean.sort()
    json.dump(clean, open(fn, "w"))
    if n % 20 == 0:
        print(f"  {n}/{len(syms)} …{sym} {len(clean)} points", flush=True)
print(f"done — {len(syms)} symbols")
