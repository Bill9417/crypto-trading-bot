"""Fresh-window check: the official universe needs 230 bars, so 2021-11 -> 2022-04-20
is unseen by everything above. Rebuild membership with min_history=60 and score the
chosen candidate ONLY there (plus its two neighbours), once."""
import sys
sys.path.insert(0, ".")
import numpy as np
import panel, lib
from arena import data, engine

D = data.load_all()
P = panel.Panel(D, min_history=60)
def smooth_book(P, sig, k=7):
    R = lib.rank_weight(P, sig, every=1)
    W = np.zeros_like(R)
    for i in range(P.T):
        W[i] = R[max(0, i - k + 1):i + 1].mean(0)
    W = np.where(P.mem, W, 0.0)
    for i in range(P.T):
        pos, neg = W[i].clip(min=0), (-W[i]).clip(min=0)
        W[i] = 0.5 * pos / pos.sum() - 0.5 * neg / neg.sum() if pos.sum() > 0 and neg.sum() > 0 else 0
    return W
a, b = panel.ms("2021-11-01"), panel.ms("2022-04-21")
hasf = ~np.isnan(P.fund)
i = (a - P.t[0]) // panel.DAY
print("members", P.mem[i].sum(), "with funding", (P.mem[i] & hasf[i]).sum())
for lb in (5, 7, 10):
    f = lib.roll_mean(P.fund, lb, lb // 2 + 1)
    W = smooth_book(P, -f)
    res = engine.run(P.to_W(W), D)
    print(engine.line(f"PRE lb{lb} avg7", engine.stats(res, a, b)))
# reference: equal-weight basket of the same members, long-only, same window
W = np.where(P.mem & hasf, 1.0, 0.0); W = W / np.maximum(W.sum(1, keepdims=True), 1)
print(engine.line("PRE ref: EW funding-coins long", engine.stats(engine.run(P.to_W(W), D), a, b)))
