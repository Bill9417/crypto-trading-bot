from common import *
m = load()
d = D()
W = m.weights(d)
res = run(W)
print("over_gross", res["over_gross"], "max gross", res["gross"].max())
print(row("multi", res))
cr = run(baselines.crown(d))
print(row("crown", cr))
for name, fn in baselines.ALL.items():
    if "basket" in name: continue
    print(row(name, run(fn(d))))
for k in ("spot:BTC", "us:SPY", "us:QQQ", "us:GLD"):
    x = d[k]; print(k, time.strftime("%Y-%m-%d", time.gmtime(x["t"][0]/1000)), time.strftime("%Y-%m-%d", time.gmtime(x["t"][-1]/1000)), len(x["t"]))
