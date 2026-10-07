from lab import *
evaluate(baselines.s9(D), "BASE S9 55/20", count=False)
evaluate(baselines.hold_majors(D), "BASE hold", count=False)
# check my donch matches ind
for k in KEYS:
    a = donch(D[k]["c"], 55, 20); b = ind.donchian_state(D[k]["c"])
    print(k, np.abs(a-b).sum())
