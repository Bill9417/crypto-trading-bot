from common import *
m = load()
d = D()
W = m.weights(d)
def const(key, x):
    return {key: np.full(len(d[key]["t"]), x)}
s9 = baselines.s9(d)
HALF = 1514764800000
def show(name, Wx):
    r = run(Wx)
    h1, h2, ho = st(r, None, HALF), st(r, HALF, CUT), st(r, CUT, None)
    print(f"{name:52} H1 {h1['cagr']:+5.1f}% S{h1['sharpe']:.2f} | H2 {h2['cagr']:+5.1f}% {h2['mdd']:6.1f}% S{h2['sharpe']:.2f} | HOLDOUT {ho['cagr']:+5.1f}% {ho['mdd']:6.1f}% S{ho['sharpe']:.2f}")
show("multi", W)
show("crown", baselines.crown(d))
show("R-multi: 0.30 S9 + 0.28 SPY/QQQ + 0.06 DIV (design-fit)", merge(scale(s9, .30), const("us:SPY", .14), const("us:QQQ", .14), *[const(a, .012) for a in m.DIVERS]))
show("R-crown: 0.50 S9 + 0.24 SPY/QQQ (design-fit, = S6 as beta)", merge(scale(s9, .5), const("us:SPY", .12), const("us:QQQ", .12)))
show("R2: 0.40 S9 + 0.40 SPY/QQQ held", merge(scale(s9, .4), const("us:SPY", .2), const("us:QQQ", .2)))
show("S6 alone", baselines.s6(d))
show("SPY/QQQ held", merge(const("us:SPY", .5), const("us:QQQ", .5)))
show("SPY held", const("us:SPY", 1))
