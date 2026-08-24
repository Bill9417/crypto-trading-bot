"""POSITIVE CONTROL. A measurement that reports "no edge" is worthless until
it is shown reporting one. Here an edge is injected on purpose and the lab
must find it; then a known-zero case, which it must not."""
import sys, os, json, random
SP=os.environ["SP"]; sys.path.insert(0,SP)
sys.path.insert(0,"/Users/wolfman/wolfscanner/app"); os.chdir("/Users/wolfman/wolfscanner/app")
import trade_costs as TC
from lab import settle, rep
sigs = json.load(open(f"{SP}/signals.json"))
random.seed(11)
R = {"stop":"structural","target":("rmult",2)}

def run_g(sl, gross=True):
    old = TC.cost_r
    if gross: TC.cost_r = lambda p: 0.0
    try:
        return [(s["ts"], settle(s,R)[0]) for s in sl if settle(s,R) is not None]
    finally: TC.cost_r = old

have=[s for s in sigs if s["sw_sl"] and s["sw_tp"]]

# 1. Peek at the future for a slice of trades and point them the right way.
#    A lab that cannot see THIS cannot be trusted to see a real edge either.
for frac in (0.05, 0.15):
    doped=[]
    for s in have:
        t=dict(s)
        if random.random() < frac:
            fut=[c for _,_,c in s["path"][:96]]
            up = fut and fut[-1] > s["entry"]
            want = "long" if up else "short"
            if want != s["side"]:
                e=s["entry"]; t["side"]=want
                t["sw_sl"]=e+(e-s["sw_sl"]); t["sw_tp"]=e+(e-s["sw_tp"])
        doped.append(t)
    rep(run_g(doped), f"POSITIVE CONTROL: {frac:.0%} of sides peek ahead")

# 2. Known-zero: the real signals, side decided by a coin.
rand=[]
for s in have:
    t=dict(s)
    if random.random()<.5:
        e=s["entry"]; t["side"]="short" if s["side"]=="long" else "long"
        t["sw_sl"]=e+(e-s["sw_sl"]); t["sw_tp"]=e+(e-s["sw_tp"])
    rand.append(t)
n_flip=sum(1 for a,b in zip(have, rand, strict=True) if a["side"]!=b["side"])
print(f"     (sanity: {n_flip}/{len(have)} sides actually flipped)")
rep(run_g(rand), "NEGATIVE CONTROL: coin-flip sides")
rep(run_g(have), "the real detector")
