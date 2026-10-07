"""Survey: the classic cross-sectional factors, dollar-neutral L/S, weekly."""
import sys
sys.path.insert(0, ".")
import numpy as np
import panel, lib
from arena import data

D = data.load_all()
P = panel.Panel(D)
r = lib.logret(P)
N = 0
def ev(lbl, Wp):
    global N; N += 1
    return panel.evaluate(P, Wp, label=lbl)

print("== momentum L/S (high mom long, low short)")
for L in (7, 14, 28, 56, 90):
    for skip in (0, 7):
        if skip >= L: continue
        ev(f"mom L{L} skip{skip} q8", lib.rank_ls(P, lib.mom(P, L, skip), q=8))
print("== low-vol L/S (long LOW vol: sig = -vol)")
for n in (14, 30, 60, 90):
    ev(f"lowvol n{n} q8", lib.rank_ls(P, -lib.roll_std(r, n), q=8))
print("== low-beta L/S (long LOW beta)")
for n in (30, 60, 90):
    ev(f"lowbeta n{n} q8", lib.rank_ls(P, -lib.beta_btc(P, r, n), q=8))
print("== short-term reversal (long losers)")
for k in (1, 3, 7):
    for ev_ in (1, 3, 7):
        if ev_ > k: continue
        ev(f"rev k{k} every{ev_} q8", lib.rank_ls(P, -lib.mom(P, k), q=8, every=ev_))
print("== size/liquidity (long HIGH turnover)")
for n in (30,):
    ev(f"liq n{n} q8", lib.rank_ls(P, lib.roll_mean(np.log(P.v), n), q=8))
print("== funding carry (long LOW funding) among coins with prints")
f7 = lib.roll_mean(P.fund, 7, 4)
for q in (3, 5):
    ev(f"carry f7 q{q}", lib.rank_ls(P, -f7, q=q))
print("variants", N)
