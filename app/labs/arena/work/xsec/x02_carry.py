"""Funding carry: lookback x q x rebalance; legs; decomposition."""
import sys
sys.path.insert(0, ".")
import numpy as np
import panel, lib
from arena import data

D = data.load_all()
P = panel.Panel(D)
N = 0
def ev(lbl, Wp):
    global N; N += 1
    return panel.evaluate(P, Wp, label=lbl)

for lb in (1, 3, 7, 14, 30):
    f = lib.roll_mean(P.fund, lb, max(1, lb // 2 + 1))
    for q in (2, 3, 4, 5):
        ev(f"carry lb{lb} q{q} wk", lib.rank_ls(P, -f, q=q))
print("--- rebalance")
f7 = lib.roll_mean(P.fund, 7, 4)
for every in (1, 3, 14):
    ev(f"carry lb7 q3 every{every}", lib.rank_ls(P, -f7, q=3, every=every))
print("--- legs (q3 lb7, leg at full 1.0 gross)")
ev("carry long-only low-funding q3", lib.rank_ls(P, -f7, q=3, long_only=True, lw=1.0))
ev("carry short-only high-funding q3", lib.rank_ls(P, -f7, q=3, short_only=True, sw=1.0))
print("variants", N)
