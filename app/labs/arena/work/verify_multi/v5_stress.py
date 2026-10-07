from common import *
m = load()
d = D()
W = m.weights(d)
crown = baselines.crown(d)
print("=== costs and delay ===")
for name, Wx in (("multi", W), ("crown", crown)):
    print(row(f"{name} base", run(Wx)))
    print(row(f"{name} costs x2", run(Wx, 2.0)))
    print(row(f"{name} costs x3", run(Wx, 3.0)))
    print(row(f"{name} +1 bar delay", run(shift(Wx, 1))))
    print(row(f"{name} +1 bar delay, costs x2", run(shift(Wx, 1), 2.0)))
# turnover & cost drag
def turnover(Wx, a, b):
    tot = {}
    for k, w in Wx.items():
        w = np.nan_to_num(np.asarray(w, float)); t = d[k]["t"]
        dw = np.abs(np.diff(np.concatenate([[0.0], w])))
        sel = (t >= (a or 0)) & (t < (b or 1 << 62))
        mk = k.split(":")[0]
        tot.setdefault(mk, [0.0, 0.0])
        tot[mk][0] += dw[sel].sum(); tot[mk][1] += (dw[sel] * engine.COST[mk]).sum()
    return tot
for name, Wx in (("multi", W), ("crown", crown)):
    for lab, a, b, yrs in (("design", None, CUT, (CUT - d["us:SPY"]["t"][0]) / DAY / 365), ("holdout", CUT, None, (d["us:SPY"]["t"][-1] - CUT) / DAY / 365)):
        tv = turnover(Wx, a, b)
        print(f"  {name} {lab}: " + ", ".join(f"{mk} turnover {v[0]/yrs:.2f}x/yr cost {v[1]/yrs*100:.2f}%/yr" for mk, v in tv.items()))
print("\n=== per year: multi vs crown vs twins ===")
B2 = merge(scale(baselines.s9(d), 0.4), {"us:SPY": np.full(len(d["us:SPY"]["t"]), .225)}, {"us:QQQ": np.full(len(d["us:QQQ"]["t"]), .225)})
rs = {"multi": run(W), "crown": run(crown), "B2 twin": run(B2), "SPY": run({"us:SPY": np.ones(len(d["us:SPY"]["t"]))}), "S6": run(baselines.s6(d))}
ys = {n: st(r)["years"] for n, r in rs.items()}
for y in sorted(ys["multi"]):
    print(f"  {y}: " + "  ".join(f"{n} {ys[n].get(y, float('nan')):+6.1f}%" for n in rs))
