import sys, os, json
SP=os.environ["SP"]; sys.path.insert(0,SP)
from lab import run, rep, day_boot
sigs = json.load(open(f"{SP}/signals.json"))
days = (max(s["ts"] for s in sigs) - min(s["ts"] for s in sigs)) / 86400000
print(f"{len(sigs)} signals · {days:.0f} days · {len(set(s['sym'] for s in sigs))} symbols")
have = [s for s in sigs if s["sw_sl"] and s["sw_tp"]]
print(f"{len(have)} have a structural bracket\n")

print("── the live rule, as it trades today")
rep(run(sigs, {"stop":"live","target":("rmult",2)}), "live stop, 2R target")
print("\n── structural stop, target a FRACTION of the way to the level")
for f in (0.3,0.4,0.5,0.6,0.75,0.9,1.0):
    rep(run(sigs, {"stop":"structural","target":("frac",f)}), f"struct stop, {f:.0%} of the distance")
print("\n── structural stop, target a fixed R multiple")
for k in (0.75,1,1.25,1.5,2,2.5,3,4):
    rep(run(sigs, {"stop":"structural","target":("rmult",k)}), f"struct stop, {k}R target")
print("\n── live (tight) stop, bigger targets")
for k in (2,3,4,5):
    rep(run(sigs, {"stop":"live","target":("rmult",k)}), f"live stop, {k}R target")
