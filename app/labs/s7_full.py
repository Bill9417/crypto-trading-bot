"""Re-measure S7's entire evidence block on the full daily history.

S7 ships a headline of +4.910% per trade. Reproducing its own numbers showed
that figure — and EVERY control quoted beside it — came from a ~654-usable-day
window, roughly the most recent 1.8 years. The rule's older configuration
(exit SMA5 / cap 10) reproduces exactly on the full span (+2.416% here vs
+2.320% published), so the harness agrees; it is the window that differs.

The walk-forward quoted as validation ("1st +5.133%, 2nd +4.685%, both up")
was a split of that same window, so it compared two halves of one regime. On
the full span the first half is +1.271% with an interval straddling zero.

Everything below is the same rule, the same cost, the same controls — over
every daily bar available instead of the last 854.

Funding is charged from real Bybit prints: S7 is a long-only PERP rule and
pays funding every 8h for as long as it holds, which its cost model omitted.
"""
import os, sys, json, glob, random
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import boot
from crypto_rsi2 import rsi_np, sma_np

SP = os.environ["SP"]
MAKER = 0.08
RSI_MAX, SMA_TREND, EXIT_SMA, MAX_HOLD = 5, 200, 20, 20
DAY = 86400000
random.seed(20260906)
rng = np.random.default_rng(20260906)


def load():
    out = {}
    for fn in sorted(glob.glob(f"{SP}/cd/*.json")):
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) < SMA_TREND + 60:
            continue
        sym = os.path.basename(fn)[:-5]
        ffn = f"{SP}/fund/{os.path.basename(fn)}"
        f = np.array(json.load(open(ffn)), dtype=float) if os.path.exists(ffn) else None
        out[sym] = (a[:, 0], a[:, 4], f)
    return out


def trades(D, exit_sma=EXIT_SMA, max_hold=MAX_HOLD):
    out = []
    for sym, (ts, c, f) in D.items():
        r = rsi_np(c, 2)
        s_t, s_x = sma_np(c, SMA_TREND), sma_np(c, exit_sma)
        i = SMA_TREND + 10
        while i < len(c) - max_hold - 1:
            if not (c[i] > s_t[i] and r[i] < RSI_MAX):
                i += 1
                continue
            e = i + 1
            held = None
            for k in range(i + 2, min(i + 2 + max_hold, len(c))):
                if c[k] > s_x[k]:
                    held = k
                    break
            if held is None:
                held = min(i + 1 + max_hold, len(c) - 1)
            fund = 0.0
            if f is not None:
                m = (f[:, 0] >= ts[e]) & (f[:, 0] < ts[held])
                fund = float(f[m, 1].sum()) * 100.0
            out.append({"day": int(ts[i]) // DAY, "sym": sym,
                        "gross": (c[held] - c[e]) / c[e] * 100.0,
                        "hold": held - e, "fund": fund, "i": i})
            i = held + 1
    return out


def net(t):
    return t["gross"] - MAKER - t["fund"]


def line(rows, label, val=net):
    if len(rows) < 20:
        print(f"  {label:<40} n={len(rows)}")
        return None
    v = [val(t) for t in rows]
    lo, hi = boot(v, [t["day"] for t in rows])
    wr = sum(1 for x in v if x > 0) / len(v) * 100
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<40} n={len(v):<5} {np.mean(v):+.3f}%  中位 {np.median(v):+.3f}%"
          f"  勝率 {wr:3.0f}%  持有 {np.mean([t['hold'] for t in rows]):.1f}d"
          f"  CI [{lo:+.3f},{hi:+.3f}]{star}")
    return np.mean(v)


def null_same_holds(D, T, reps=20):
    """Random entry on the SAME coin with the SAME hold length.

    Not a shuffle: the control has to answer "what would any entry on this coin
    over this many days have paid", because a long-only rule through a rising
    market collects drift whatever it does.
    """
    by = {s: (ts, c) for s, (ts, c, _) in D.items()}
    vals = []
    for t in T:
        ts, c = by[t["sym"]]
        lo_i, hi_i = SMA_TREND + 11, len(c) - t["hold"] - 2
        if hi_i <= lo_i:
            continue
        for _ in range(reps):
            j = int(rng.integers(lo_i, hi_i))
            vals.append((t["day"], (c[j + t["hold"]] - c[j]) / c[j] * 100.0 - MAKER))
    lo, hi = boot([v for _, v in vals], [d for d, _ in vals])
    return float(np.mean([v for _, v in vals])), lo, hi


def matched_fixed_hold(D, T):
    """Same entries, NO exit rule — a fixed hold of the rule's own mean length.

    This is the control that decides whether the exit is doing work or the rule
    is simply holding longer and collecting more drift.
    """
    h = int(round(np.mean([t["hold"] for t in T])))
    by = {s: (ts, c) for s, (ts, c, _) in D.items()}
    out = []
    for t in T:
        ts, c = by[t["sym"]]
        e = t["i"] + 1
        k = min(e + h, len(c) - 1)
        out.append({"day": t["day"], "sym": t["sym"], "hold": k - e, "fund": t["fund"],
                    "gross": (c[k] - c[e]) / c[e] * 100.0})
    return h, out


if __name__ == "__main__":
    D = load()
    T = trades(D)
    span = max(len(json.load(open(f))) for f in glob.glob(f"{SP}/cd/*.json"))
    print(f"{len(D)} 大幣 · 每檔最多 {span} 根日線 · {len(T)} 筆交易 · "
          f"掛單 {MAKER}% 來回 + 真實資金費率\n")

    print("── S7 現行規則，全部歷史")
    line(T, "毛（未扣成本）", lambda t: t["gross"])
    line(T, "扣掛單手續費（S7 目前宣稱的算法）", lambda t: t["gross"] - MAKER)
    line(T, "再扣真實資金費率  ← 實際到手")

    print("\n── 對照組")
    nm, nlo, nhi = null_same_holds(D, T)
    print(f"  {'隨機進場、同一檔、同樣持有天數':<40} "
          f"{nm:+.3f}%  CI [{nlo:+.3f},{nhi:+.3f}]")
    real = float(np.mean([net(t) for t in T]))
    print(f"  {'→ 勝過對照組':<40} {real - nm:+.3f}%")

    h, fixed = matched_fixed_hold(D, T)
    line(fixed, f"同樣進場、固定持有 {h} 天、沒有出場規則")

    print("\n── 分割檢定（依訊號日期切一半）")
    days = sorted(t["day"] for t in T)
    mid = days[len(days) // 2]
    for lab, sub in (("前半", [t for t in T if t["day"] < mid]),
                     ("後半", [t for t in T if t["day"] >= mid])):
        line(sub, lab)

    print("\n── 去掉最強的 3 檔幣")
    per = {}
    for t in T:
        per.setdefault(t["sym"], []).append(net(t))
    rank = sorted(per, key=lambda s: -float(np.mean(per[s])))
    line([t for t in T if t["sym"] not in rank[:3]], "去掉表現最好的 3 檔")
    pos = sum(1 for s, v in per.items() if np.mean(v) > 0)
    print(f"  {len(per)} 檔中 {pos} 檔為正")

    print("\n── 逐年")
    import time
    for y in sorted({time.gmtime(t["day"] * 86400).tm_year for t in T}):
        line([t for t in T if time.gmtime(t["day"] * 86400).tm_year == y], str(y))
