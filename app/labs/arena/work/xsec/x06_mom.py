"""Momentum plateau map (rank-weighted) and blend with carry at each lookback."""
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
f = {lb: lib.roll_mean(P.fund, lb, lb // 2 + 1) for lb in (3, 7, 14)}
ens = np.nanmean(np.stack([lib.xrank(-f[lb], P.mem) for lb in (3, 7, 14)]), 0)
Wc = lib.rank_weight(P, ens)
for L in (7, 10, 14, 21, 28, 42):
    Wm = lib.rank_weight(P, lib.mom(P, L))
    ev(f"mom{L} rw", Wm)
    ev(f"  blend carry+mom{L}", 0.5 * Wc + 0.5 * Wm)
mens = np.nanmean(np.stack([lib.xrank(lib.mom(P, L), P.mem) for L in (7, 14, 28)]), 0)
Wm = lib.rank_weight(P, mens)
ev("mom ens(7,14,28) rw", Wm)
ev("  blend carry+mom ens", 0.5 * Wc + 0.5 * Wm)
print("variants", N)
