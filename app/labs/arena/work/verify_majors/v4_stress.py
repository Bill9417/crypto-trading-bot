"""Stress: costs x2/x3, +1/+2 day delay, per-year, drawdown windows — final vs S9, and crown vs crown' (majors in place of S9)."""
from common import *
import time

W = MF.weights(D)
S9 = baselines.s9(D)
S6 = baselines.s6(D)
C0 = lambda cr: merge(scale(cr, 0.5), scale(S6, 0.5))
CANDS = {"FINAL": W, "S9": S9, "crown S9+S6": C0(S9), "crown' FINAL+S6": C0(W)}

print("== base / cost x2 / cost x3 ==")
for mult in (1, 2, 3):
    print(f"-- cost x{mult}")
    for k, WW in CANDS.items():
        with_cost(mult, lambda: row(k, WW))

print("\n== execution delay (crypto leg shifted; S6 leg untouched in the crowns) ==")
for dl in (1, 2, 3):
    print(f"-- +{dl} day")
    Wd, S9d = shift(W, dl), shift(S9, dl)
    for k, WW in {"FINAL": Wd, "S9": S9d, "crown S9+S6": C0(S9d), "crown' FINAL+S6": C0(Wd)}.items():
        row(k, WW)

print("\n== cost x2 AND +1 day ==")
Wd, S9d = shift(W, 1), shift(S9, 1)
for k, WW in {"FINAL": Wd, "S9": S9d, "crown S9+S6": C0(S9d), "crown' FINAL+S6": C0(Wd)}.items():
    with_cost(2, lambda: row(k, WW))

print("\n== per calendar year (%) ==")
res = {k: engine.run(WW, D) for k, WW in CANDS.items()}
yrs = engine.stats(res["FINAL"])["years"]
print("year   " + "".join(f"{k:>18}" for k in CANDS))
for y in yrs:
    print(f"{y}   " + "".join(f"{engine.stats(res[k])['years'].get(y, float('nan')):+17.1f}%" for k in CANDS))
print("per-year Sharpe:")
for y in yrs:
    a, b = ms(int(y), 1, 1), ms(int(y) + 1, 1, 1)
    print(f"{y}   " + "".join(f"{engine.stats(res[k], a, b)['sharpe']:18.2f}" for k in CANDS))


def dd_window(r, a, b):
    d = r["days"]; m = np.ones(len(d), bool)
    if a: m &= d >= a
    if b: m &= d < b
    eq = np.cumprod(1 + r["ret"][m]); dd = eq / np.maximum.accumulate(eq) - 1
    j = int(dd.argmin()); i = int(np.argmax(eq[:j + 1]))
    f = lambda x: time.strftime("%Y-%m-%d", time.gmtime(d[m][x] / 1000))
    rec = np.where(eq[j:] >= eq[i])[0]
    return f"{dd[j] * 100:6.1f}% peak {f(i)} trough {f(j)} " + (f"recovered {f(j + rec[0])}" if len(rec) else "NOT recovered")

print("\n== max drawdown windows ==")
for nm, (a, b) in WIN.items():
    for k in CANDS:
        print(f"  {nm:8} {k:18} {dd_window(res[k], a, b)}")
# what each held through the final's holdout drawdown
d = res["FINAL"]["days"]
for k in CANDS:
    r = res[k]
    for (p, q) in (("2024-03-13", "2024-09-06"), ("2025-01-20", "2025-04-08"), ("2025-10-01", "2026-10-03")):
        a = ms(*map(int, p.split("-"))); b = ms(*map(int, q.split("-")))
        m = (r["days"] >= a) & (r["days"] < b)
        print(f"  {k:18} {p}..{q}: return {(np.prod(1 + r['ret'][m]) - 1) * 100:+6.1f}%  mean gross {r['gross'][m].mean() * 100:3.0f}%")
