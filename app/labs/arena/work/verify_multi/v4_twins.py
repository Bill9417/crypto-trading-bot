from common import *
from arena import final
m = load()
d = D()
W = m.weights(d)
CR, EQ, DV = m.CRYPTO, m.EQUITY, m.DIVERS
def const(key, x):
    return {key: np.full(len(d[key]["t"]), x)}
res = {}
def show(name, Wx):
    r = run(Wx); res[name] = r; print(row(name, r)); return r
show("multi FINAL", W)
crown = baselines.crown(d)
show("crown S9+S6", crown)
s9 = baselines.s9(d); s6 = baselines.s6(d)
show("  crown's S9 half (0.5*S9)", scale(s9, 0.5))
show("  crown's S6 half (0.5*S6)", scale(s6, 0.5))
print("--- dumb twins ---")
# A: everything static at the design-average weight of each asset
avgD = {a: mean_w(W, a, None, CUT) if not a.startswith("spot") else mean_w(W, a, 1501545600000, CUT) for a in list(CR)+list(EQ)+list(DV)}
A = merge(*[const(a, x) for a, x in avgD.items()])
show("A static @ design-avg weights (no timing)", A)
# A2: static same weights but crypto = BTC/ETH held at sleeve avg
# B: drop vol-cap and trend score: plain S9 20/20 + SPY/QQQ 22.5 held + divers 3% held
B = merge(scale(s9, 0.4), const("us:SPY", .225), const("us:QQQ", .225), *[const(a, .03) for a in DV])
show("B plain S9 40% + SPY/QQQ 45% held + divers 15% held", B)
B2 = merge(scale(s9, 0.4), const("us:SPY", .225), const("us:QQQ", .225))
show("B2 plain S9 40% + SPY/QQQ 45% held + 15% cash", B2)
B3 = merge(sub(W, CR), const("us:SPY", .225), const("us:QQQ", .225))
show("B3 multi crypto + SPY/QQQ 45% held, no divers", B3)
B4 = merge(sub(W, CR), const("us:SPY", .2), const("us:QQQ", .19), *[const(a, .015) for a in DV])
show("B4 multi crypto + equity/divers static @avg", B4)
# C: crown with S6 replaced by SPY/QQQ held
C = merge(scale(s9, 0.5), const("us:SPY", .25), const("us:QQQ", .25))
show("C 50% S9 + 25 SPY + 25 QQQ held", C)
C2 = merge(scale(s9, 0.5), const("us:SPY", .5))
show("C2 50% S9 + 50% SPY held", C2)
C3 = merge(scale(s9, 0.4), const("us:SPY", .45))
show("C3 40% S9 + 45% SPY held", C3)
# D: multi with S6 in place of the equity sleeve (at 45%) -> how much is the equity choice
Dd = merge(sub(W, CR), scale(s6, 0.45), sub(W, DV))
show("D multi with equity sleeve := 0.45*S6", Dd)
# E: multi with SPY-only equity (QQQ hindsight)
E = dict(W); E.pop("us:QQQ")
E["us:SPY"] = 0.45 * m._vol_scale(d["us:SPY"]["c"], m.TV_EQUITY, 252)
show("E multi, equity = SPY only (45%)", E)
# F: multi divers -> cash ; divers static
show("F multi, divers := cash", merge(sub(W, CR), sub(W, EQ)))
show("F2 multi, divers := static 3% each", merge(sub(W, CR), sub(W, EQ), *[const(a, .03) for a in DV]))
# G: multi crypto without vol cap (plain S9 40%)
show("G multi, crypto := plain S9 40% (no vol cap)", merge(scale(s9, 0.4), sub(W, EQ), sub(W, DV)))
# H: SPY held, scaled to multi's realised vol in DESIGN 2017-08+ (constant scale, causal-ish)
def vol(r, a, b):
    dd = r["days"]; sel = np.ones(len(dd), bool)
    if a is not None: sel &= dd >= a
    if b is not None: sel &= dd < b
    return r["ret"][sel].std()
spy = run(const("us:SPY", 1.0))
k = vol(res["multi FINAL"], None, CUT) / vol(spy, None, CUT)
print(f"  SPY scale to match multi design vol: {k:.2f}")
show(f"H SPY held x{k:.2f} (vol-matched, design)", const("us:SPY", min(1.0, k)))
show("H2 SPY held 1.0", const("us:SPY", 1.0))
show("H3 SPY/QQQ 50/50 held 1.0", merge(const("us:SPY", .5), const("us:QQQ", .5)))
show("H4 SPY/QQQ vol-capped sleeve alone x(1/0.45)", scale(sub(W, EQ), 1/0.45))
show("H5 S6 alone", s6)
# monthly correlation with crown, holdout & design
def mcorr(a, b, start, end=None):
    ma, mb = final.monthly(a, start), final.monthly(b, start)
    ks = sorted(k for k in set(ma) & set(mb) if end is None or k < end)
    return float(np.corrcoef([ma[k] for k in ks], [mb[k] for k in ks])[0, 1])
print("\nmonthly corr with crown: holdout | design(2017-08..2023)")
for n, r in res.items():
    print(f"  {n:50} {mcorr(r, res['crown S9+S6'], CUT):+.2f} | {mcorr(r, res['crown S9+S6'], 1501545600000, '2024-01'):+.2f}")
sl = {"multi crypto sleeve": run(sub(W, CR)), "multi equity sleeve": run(sub(W, EQ))}
for n, r in sl.items():
    print(f"  {n:50} {mcorr(r, res['crown S9+S6'], CUT):+.2f} | {mcorr(r, res['crown S9+S6'], 1501545600000, '2024-01'):+.2f}")
import pickle
pickle.dump({n: (r["days"], r["ret"]) for n, r in res.items()}, open("/private/tmp/claude-501/-Users-wolfman-wolfscanner/827c6762-9d9f-4749-a164-90b4bca2167b/scratchpad/twins.pkl", "wb"))
