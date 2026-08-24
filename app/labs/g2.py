import sys, os, json, random, statistics
SP=os.environ["SP"]; sys.path.insert(0,SP)
sys.path.insert(0,"/Users/wolfman/wolfscanner/app"); os.chdir("/Users/wolfman/wolfscanner/app")
import trade_costs as TC
from lab import settle, rep, day_boot
sigs = json.load(open(f"{SP}/signals.json"))
random.seed(7)

def run_g(sl, rule, gross=False):
    """gross=True zeroes the cost term, to see the edge on its own."""
    old = TC.cost_r
    if gross: TC.cost_r = lambda p: 0.0
    try:
        out=[]
        for s in sl:
            r = settle(s, rule)
            if r is not None: out.append((s["ts"], r[0]))
        return out
    finally:
        TC.cost_r = old

R = {"stop":"structural","target":("rmult",2)}
print("── is there ANY edge before cost?")
rep(run_g(sigs, R, gross=True),  "struct 2R  GROSS (no fees/slip)")
rep(run_g(sigs, R),              "struct 2R  net")
cost = statistics.mean([TC.cost_r(s["sw_stop"]) for s in sigs if s["sw_stop"]])
med  = statistics.median([s["sw_stop"] for s in sigs if s["sw_stop"]])
print(f"     mean cost {cost:.3f}R on a median {med:.2f}% structural stop")

print("\n── gross, across targets: does the DETECTOR beat a coin anywhere?")
for k in (0.75,1,1.5,2,3,4):
    rep(run_g(sigs, {"stop":"structural","target":("rmult",k)}, gross=True),
        f"struct {k}R  GROSS")

print("\n── THE NULL: same bars, same brackets, side flipped at random")
# A detector with an edge must beat its own coin-flip. Sides are randomised
# per signal; everything else — timing, levels, stop distance — is identical.
flip = []
for s in sigs:
    if not s["sw_sl"]: continue
    t = dict(s)
    if random.random() < .5:
        e = s["entry"]
        t["side"] = "short" if s["side"]=="long" else "long"
        t["sw_sl"] = e + (e - s["sw_sl"]); t["sw_tp"] = e + (e - s["sw_tp"])
        t["live_sl"] = e + (e - s["live_sl"]); t["live_tp"] = e + (e - s["live_tp"])
    flip.append(t)
rep(run_g(flip, R, gross=True), "random side  GROSS")
rep(run_g(flip, R),             "random side  net")

print("\n── where the real signals point, gross")
for lab, sel in (("longs",  [s for s in sigs if s["side"]=="long"]),
                 ("shorts", [s for s in sigs if s["side"]=="short"])):
    rep(run_g(sel, R, gross=True), f"{lab}  GROSS")
