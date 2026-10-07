"""Stress: costs x2/x3, +1/+2 day execution delay, neighbour parameters, per year —
each beside the dumb twin (vt-SPY alone, and 'dips replaced by SPY')."""
import numpy as np
from common import CUT, cost_mult, data, delay, engine, fmt, load_sub, years

D = data.load_all()
spy = D["us:SPY"]
n = len(spy["t"])


def rv(c, nn):
    c = np.asarray(c, float)
    lr = np.full(len(c), np.nan)
    lr[1:] = np.diff(np.log(c))
    out = np.full(len(c), np.nan)
    for i in range(nn, len(c)):
        out[i] = np.std(lr[i - nn + 1:i + 1], ddof=1)
    return out * np.sqrt(252)


def vt_spy(tv=0.15, nn=20):
    v = rv(spy["c"], nn)
    return {"us:SPY": np.where(np.isfinite(v), np.minimum(1.0, tv / v), 0.0)}


def both(Wx):
    res = engine.run(Wx, D)
    return engine.stats(res, None, CUT), engine.stats(res, CUT, None)


def row(name, Wx):
    sd, sh = both(Wx)
    print(f"{name:40} D {fmt(sd):42} | H {fmt(sh)}")
    return sd, sh


W = load_sub().weights(D)
A = vt_spy()
print("== baseline")
row("FINAL", W)
row("A vt-SPY", A)

print("\n== costs")
for m in (2.0, 3.0, 10 / 3):
    with cost_mult(m):
        row(f"FINAL costs x{m:.2f} ({0.03 * m:.2f}%/side)", W)
        row(f"A vt-SPY costs x{m:.2f}", A)

print("\n== execution delay (weights shifted later by k bars, per asset)")
for k in (1, 2):
    sd, sh = row(f"FINAL +{k}d", delay(W, k))
    print(f"{'':40} years D {years(sd)} | H {years(sh)}")
    row(f"A vt-SPY +{k}d", delay(A, k))
Wd = {kk: (w if kk == "us:SPY" else delay({kk: w}, 1)[kk]) for kk, w in W.items()}
row("FINAL dips-only +1d (core on time)", Wd)
with cost_mult(2.0):
    row("FINAL +1d AND costs x2", delay(W, 1))

print("\n== neighbours (one parameter moved)")
grid = [("RSI_MAX", 3.0), ("RSI_MAX", 7.0), ("RSI_MAX", 10.0), ("RSI_MAX", 15.0),
        ("VOL_TARGET", 0.12), ("VOL_TARGET", 0.20), ("VOL_N", 10), ("VOL_N", 40),
        ("SLOTS", 5), ("SLOTS", 15), ("MAX_HOLD", 5), ("MAX_HOLD", 15),
        ("TREND", 150), ("TREND", 250)]
for p, v in grid:
    row(f"{p}={v}", load_sub(**{p: v}).weights(D))
print("  twin A neighbours:")
for tv, nn in ((0.12, 20), (0.20, 20), (0.15, 10), (0.15, 40)):
    row(f"A vt-SPY tv{tv} rv{nn}", vt_spy(tv, nn))

print("\n== per year (FINAL vs A vt-SPY vs SPY held), %")
res_f, res_a = engine.run(W, D), engine.run(A, D)
res_s = engine.run({"us:SPY": np.ones(n)}, D)
yf = engine.stats(res_f)["years"]
ya = engine.stats(res_a)["years"]
ys = engine.stats(res_s)["years"]
beat_a = beat_s = 0
for y in yf:
    print(f"  {y}: FINAL {yf[y]:+6.1f}  vtSPY {ya[y]:+6.1f}  SPY {ys[y]:+6.1f}   FINAL-vtSPY {yf[y] - ya[y]:+6.1f}")
    beat_a += yf[y] > ya[y]
    beat_s += yf[y] > ys[y]
print(f"  FINAL beat vtSPY in {beat_a}/{len(yf)} years, SPY held in {beat_s}/{len(yf)} (2011 and 2026 partial)")
