import sys, os, json
SP=os.environ["SP"]; sys.path.insert(0,SP)
sys.path.insert(0,"/Users/wolfman/wolfscanner/app"); os.chdir("/Users/wolfman/wolfscanner/app")
from lab import run, rep
sigs=json.load(open(f"{SP}/signals.json"))
mx=max(s["ts"] for s in sigs)
last10=[s for s in sigs if s["ts"]>mx-10*86400000]
print(f"── cross-check: the last 10 days only ({len(last10)} signals)")
print("   the earlier run, on its own 45-symbol fetch, said live 2R = -0.271R")
rep(run(last10,{"stop":"live","target":("rmult",2)}), "   live 2R, last 10d")
rep(run(last10,{"stop":"structural","target":("rmult",2)}), "   structural, last 10d")
print("\n── and over time: is any 30-day window positive?")
lo=min(s["ts"] for s in sigs)
for w in range(6):
    a,b=lo+w*30*86400000, lo+(w+1)*30*86400000
    sel=[s for s in sigs if a<=s["ts"]<b]
    if len(sel)>100:
        rep(run(sel,{"stop":"structural","target":("rmult",2)}), f"   days {w*30}-{(w+1)*30}")
