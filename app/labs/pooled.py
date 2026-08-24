"""All 120 coins pooled, plus the bias that would manufacture this result.

SURVIVORSHIP: the universe is today's top 120 by turnover. A coin that dipped
and never came back is not in it — it fell out of the ranking or was delisted.
That bias points in exactly the direction of "buy the dip", so it has to be
sized rather than mentioned. The proxy here: the rule's edge on coins that
FELL over the sample against those that rose. If the edge only exists in the
risers, it is the bias talking.
"""
import os, sys, json, glob, collections, random
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import ema, rsi, boot
from s2run import COST, COST_MAKER
SP = os.environ["SP"]
random.seed(99)
RSI_LO, HOLD = 30, 96


def load(*dirs):
    out = {}
    for d in dirs:
        for fn in sorted(glob.glob(f"{d}/*.json")):
            a = np.array(json.load(open(fn)), dtype=float)
            if len(a) < 5000:
                continue
            c = a[:, 4]
            out[os.path.basename(fn)[:-5]] = {
                "ts": a[:, 0], "c": c, "e200": ema(c, 200), "rsi": rsi(c)}
    return out


def pick(D):
    out = []
    for sym, d in D.items():
        c, ts, n = d["c"], d["ts"], len(d["c"])
        last = -10**9
        for i in range(300, n - HOLD - 1):
            if i - last < HOLD or c[i] <= d["e200"][i] or not d["rsi"][i] < RSI_LO:
                continue
            last = i
            out.append((int(ts[i]) // 86400000, (c[i+HOLD]-c[i])/c[i]*100, sym))
    return out


def rep(v, dd, label):
    lo, hi = boot(v, dd)
    w = sum(1 for x in v if x > 0)
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<42} n={len(v):<5} {np.mean(v):+.3f}%  wr {w/len(v)*100:3.0f}%"
          f"  CI [{lo:+.3f},{hi:+.3f}]{star}")


D = load(f"{SP}/hist", f"{SP}/oos")
real = pick(D)
dd = [t[0] for t in real]
print(f"POOLED: {len(D)} coins, 180 days\n")
rep([g - COST for _d, g, _s in real], dd, "  taker in and out")
rep([g - COST_MAKER for _d, g, _s in real], dd, "  maker entry, taker exit")

print("\n── the survivorship check: split coins by their own 180-day return")
sym_ret = {s: (d["c"][-1] - d["c"][300]) / d["c"][300] * 100 for s, d in D.items()}
fell = {s for s, r in sym_ret.items() if r < 0}
print(f"   {len(fell)}/{len(D)} coins FELL over the sample "
      f"(median coin {np.median(list(sym_ret.values())):+.0f}%)")
for lab, sel in (("coins that fell", [t for t in real if t[2] in fell]),
                 ("coins that rose", [t for t in real if t[2] not in fell])):
    rep([g - COST for _d, g, _s in sel], [t[0] for t in sel], f"   {lab}")

print("\n── and by market regime: BTC's own 24h move at entry")
btc = next(d for s, d in D.items() if s.startswith("BTC"))
bm = {int(t) // 86400000: None for t in btc["ts"]}
bd = collections.defaultdict(list)
for t, c in zip(btc["ts"], btc["c"], strict=True):
    bd[int(t) // 86400000].append(c)
bchg = {d: (v[-1] - v[0]) / v[0] * 100 for d, v in bd.items() if len(v) > 4}
for lab, f in (("BTC down that day", lambda d: bchg.get(d, 0) < 0),
               ("BTC up that day", lambda d: bchg.get(d, 0) >= 0)):
    sel = [t for t in real if f(t[0])]
    if sel:
        rep([g - COST for _d, g, _s in sel], [t[0] for t in sel], f"   {lab}")
