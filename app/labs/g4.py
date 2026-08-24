import sys, os, json, statistics
SP=os.environ["SP"]; sys.path.insert(0,SP)
sys.path.insert(0,"/Users/wolfman/wolfscanner/app"); os.chdir("/Users/wolfman/wolfscanner/app")
import trade_costs as TC
from lab import settle, rep
sigs=json.load(open(f"{SP}/signals.json"))
R={"stop":"structural","target":("rmult",2)}
def run_g(sl,gross=False):
    old=TC.cost_r
    if gross: TC.cost_r=lambda p:0.0
    try:
        o=[]
        for s in sl:
            r=settle(s,R)
            if r is not None: o.append((s["ts"],r[0]))
        return o
    finally: TC.cost_r=old
have=[s for s in sigs if s["sw_sl"] and s["sw_tp"] and s["sw_stop"]]

print("── cost is arithmetic: 2×(fee+slip)/stop. Wider stop, cheaper trade.")
for lo,hi in ((0,0.5),(0.5,1),(1,2),(2,3),(3,5),(5,100)):
    sel=[s for s in have if lo<=s["sw_stop"]<hi]
    if len(sel)<80: continue
    c=statistics.mean([TC.cost_r(s["sw_stop"]) for s in sel])
    print(f"\n  stop {lo}-{hi}%   n={len(sel)}   cost {c:.3f}R")
    rep(run_g(sel,gross=True), "    gross")
    rep(run_g(sel),            "    net")

print("\n── the gates the live rule uses, on GROSS (is there edge to protect?)")
def overhead_clear(s):
    tgt=abs(s["live_tp"]-s["entry"])/s["entry"]*100
    # reconstructable from the map: is the next band beyond the target?
    return s["sw_src"]=="open" or (s["sw_rr"] or 0)>=2
for lab,sel in (("overhead clear (reconstructed)",[s for s in have if overhead_clear(s)]),
                ("structural RR >= 3",[s for s in have if (s["sw_rr"] or 0)>=3]),
                ("open sky only",[s for s in have if s["sw_src"]=="open"]),
                ("longs",[s for s in have if s["side"]=="long"]),
                ("shorts",[s for s in have if s["side"]=="short"])):
    if len(sel)>200: rep(run_g(sel,gross=True), f"  {lab}")
