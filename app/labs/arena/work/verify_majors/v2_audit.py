"""Audit: dense truncation lookahead test + data checks that could flatter the rule."""
from common import *
from arena import judge
import time

W = MF.weights(D)
t = D["spot:BTC"]["t"]
# 1. dense lookahead: 40 cut dates spread over BOTH periods, compare the whole truncated vector, not only the last bar
rng = np.random.default_rng(1)
idx = sorted(rng.choice(np.arange(30, len(t) - 1), 40, replace=False))
bad = 0
for i in idx:
    T = int(t[i])
    Wt = MF.weights(judge.truncate(D, T))
    for k in KEYS:
        n = len(Wt[k])
        d = np.abs(np.nan_to_num(Wt[k]) - np.nan_to_num(W[k][:n])).max()
        if d > 1e-9:
            bad += 1
            print("CHANGED", k, time.strftime("%Y-%m-%d", time.gmtime(T / 1000)), d)
print("dense lookahead: 40 cut dates x 2 coins, whole-vector compare ->", "CLEAN" if not bad else f"{bad} changed")

# 2. data integrity: open(i+1) vs close(i) — the engine trades open->open; a mismatch would mean the fill price is not the signal price
for k in KEYS:
    o, c, h, l = D[k]["o"], D[k]["c"], D[k]["h"], D[k]["l"]
    gap = o[1:] / c[:-1] - 1
    j = np.argsort(-np.abs(gap))[:5]
    print(k, "open(i+1)/close(i)-1: max |gap| %.4f%%, mean |gap| %.5f%%" % (np.abs(gap).max() * 100, np.abs(gap).mean() * 100),
          "worst:", [(time.strftime('%Y-%m-%d', time.gmtime(D[k]['t'][x + 1] / 1000)), round(gap[x] * 100, 3)) for x in j])
    badbar = ((h < np.maximum(o, c) - 1e-9) | (l > np.minimum(o, c) + 1e-9)).sum()
    r = np.abs(np.diff(np.log(c)))
    print("   bars with h/l inconsistent:", int(badbar), " |daily log ret| > 30%:", int((r > 0.3).sum()),
          [time.strftime('%Y-%m-%d', time.gmtime(D[k]['t'][x + 1] / 1000)) for x in np.where(r > 0.3)[0]])

# 3. what the weights look like: changes per year, how many days the gross cap binds, size distribution
for nm, (a, b) in WIN.items():
    sel = np.ones(len(t), bool)
    if a: sel &= t >= a
    if b: sel &= t < b
    wb, we = W["spot:BTC"][sel], W["spot:ETH"][sel]
    tot = wb + we
    yrs = sel.sum() / 365
    turn = (np.abs(np.diff(W["spot:BTC"]))[sel[1:]].sum() + np.abs(np.diff(W["spot:ETH"]))[sel[1:]].sum()) / yrs
    s9 = baselines.s9(D)
    turn9 = (np.abs(np.diff(s9["spot:BTC"]))[sel[1:]].sum() + np.abs(np.diff(s9["spot:ETH"]))[sel[1:]].sum()) / yrs
    print(f"{nm}: mean BTC w {wb.mean():.3f} ETH w {we.mean():.3f} | BTC share of gross {wb.sum() / tot.sum():.2f} | "
          f"days gross>=0.999 {np.mean(tot > 0.999) * 100:.0f}% | days >0 {np.mean(tot > 1e-9) * 100:.0f}% | "
          f"turnover/yr {turn:.1f}x (cost {turn * 0.15:.2f}%/yr) vs S9 {turn9:.1f}x ({turn9 * 0.15:.2f}%/yr)")
    v = {k: MF.ewma_vol(D[k]["c"])[sel] for k in KEYS}
    print("   median EWMA vol BTC %.0f%% ETH %.0f%% -> uncapped size BTC %.2f ETH %.2f" % (
        np.nanmedian(v['spot:BTC']) * 100, np.nanmedian(v['spot:ETH']) * 100,
        np.nanmedian(np.minimum(1, .4 / v['spot:BTC'])), np.nanmedian(np.minimum(1, .4 / v['spot:ETH']))))
