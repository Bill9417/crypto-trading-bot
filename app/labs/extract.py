"""Every zone signal in 180d, with the forward path, so any exit rule can be
settled offline without another API call.

The path is stored, not an outcome: an outcome is one rule's answer, and the
whole question here is which rule to use.
"""
import sys, os, json, glob
sys.path.insert(0,"/Users/wolfman/wolfscanner/app"); os.chdir("/Users/wolfman/wolfscanner/app")
import zones
SP = os.environ["SP"]
zones.SWING_MIN_RR = 0.0        # collect every structural bracket; filter later
HORIZON = 384                    # 4 days of 15m

out = []
files = sorted(glob.glob(f"{SP}/hist/*.json"))
for n, fn in enumerate(files, 1):
    sym = os.path.basename(fn)[:-5].replace("_","/").replace("-",":")
    bars = json.load(open(fn))
    if len(bars) < zones.MIN_CANDLES + 100:
        continue
    try:
        ev = zones.replay(bars[:-1], collect=True).get("all_events") or []
    except Exception as e:
        print(f"  {sym} replay failed: {e}", flush=True); continue
    for i, evs in ev:
        if i < zones.MIN_CANDLES or i + 20 >= len(bars):
            continue
        f = evs[0]
        px = float(bars[i][4])
        lp = zones.plan(px, {"top": f["top"], "bottom": f["bottom"]}, f["side"])
        if not lp:
            continue
        sp = zones.swing_plan(px, f["side"], zones.zones_at(bars[:i+1]))
        path = [[float(b[2]), float(b[3]), float(b[4])]
                for b in bars[i+1:i+1+HORIZON]]
        if len(path) < 20:
            continue
        out.append({
            "sym": sym, "ts": int(bars[i][0]), "side": f["side"], "entry": px,
            "live_sl": lp["sl"], "live_tp": lp["tp"], "live_stop": lp["stop_pct"],
            "sw_sl": sp.get("sl") if sp else None,
            "sw_tp": sp.get("tp") if sp else None,
            "sw_stop": sp.get("stop_pct") if sp else None,
            "sw_rr": sp.get("rr") if sp else None,
            "sw_src": sp.get("target_from") if sp else None,
            "path": path})
    print(f"  {n:>2}/{len(files)} {sym:<20} {len(out):>6} signals", flush=True)

json.dump(out, open(f"{SP}/signals.json","w"))
print(f"\n{len(out)} signals with paths → signals.json")
