"""The S6 rule, pointed at crypto large caps instead of US stocks.

S6 measures +0.413% a trade at a 67% win rate on US names, with the interval
clear of zero. The ask is 波段 + 順勢 + 高勝率 on 體量大的幣. If the same rule
works on crypto, that is the answer; if it does not, the difference between
the two venues is the answer.

Costs differ and it matters: a US stock perp round trip is ~0.06% maker /
0.24% taker; a crypto perp is 0.31% taker / 0.08% maker. Both are shown.
"""
import os, sys, json, glob, random
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import boot
sys.path.insert(0, "/Users/wolfman/wolfscanner/app")
# Lazy: rsi_np/sma_np are pure and are imported by the parity test in
# tests/test_strategy7.py, which has no data directory and needs none.
SP = os.environ.get("SP")
random.seed(826)
TAKER, MAKER = 0.31, 0.08


def rsi_np(c, n):
    d = np.diff(c, prepend=c[0])
    up, dn = np.clip(d, 0, None), np.clip(-d, 0, None)
    a = 1.0 / n
    au = np.empty_like(c); ad = np.empty_like(c)
    au[0], ad[0] = up[0], dn[0]
    for i in range(1, len(c)):
        au[i] = a * up[i] + (1 - a) * au[i-1]
        ad[i] = a * dn[i] + (1 - a) * ad[i-1]
    return 100 - 100 / (1 + au / np.where(ad == 0, 1e-12, ad))


def sma_np(c, n):
    out = np.full_like(c, np.nan)
    cs = np.cumsum(np.insert(c, 0, 0))
    out[n-1:] = (cs[n:] - cs[:-n]) / n
    return out


def run(rsi_max, sma_len, exit_sma, max_hold=10):
    out = []
    for fn in sorted(glob.glob(f"{SP}/cd/*.json")):
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) < sma_len + 60:
            continue
        ts, c = a[:, 0], a[:, 4]
        r = rsi_np(c, 2); s_t = sma_np(c, sma_len); s_x = sma_np(c, exit_sma)
        i = sma_len + 10
        while i < len(c) - max_hold - 1:
            if not (c[i] > s_t[i] and r[i] < rsi_max):
                i += 1; continue
            entry = c[i + 1]
            held = None
            for k in range(i + 2, min(i + 2 + max_hold, len(c))):
                if c[k] > s_x[k]:
                    held = k; break
            if held is None:
                held = min(i + 1 + max_hold, len(c) - 1)
            out.append((int(ts[i]) // 86400000,
                        (c[held] - entry) / entry * 100,
                        held - (i + 1), os.path.basename(fn)[:-5]))
            i = held + 1
    return out


def rep(t, label, cost):
    if len(t) < 30:
        print(f"  {label:<40} n={len(t)}"); return
    net = [x[1] - cost for x in t]
    lo, hi = boot(net, [x[0] for x in t])
    wr = sum(1 for x in net if x > 0) / len(net) * 100
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<40} n={len(net):<5} {np.mean(net):+.3f}%  勝率 {wr:3.0f}%  "
          f"持有 {np.mean([x[2] for x in t]):.1f}d  CI [{lo:+.3f},{hi:+.3f}]{star}")


n_files = len(glob.glob(f"{SP}/cd/*.json")) if SP else 0
if __name__ == "__main__":
    print(f"{n_files} 大幣 · 日線 · 吃單 {TAKER}% / 掛單 {MAKER}%\n")
    print("── S6 的規則，原封不動搬到加密貨幣")
    for lim in (5, 10, 15):
        rep(run(lim, 200, 5), f"  RSI2<{lim} 站上 200 日均，收上 5 日均出場（吃單）", TAKER)
    print("\n── 同一批訊號，掛單進出")
    for lim in (5, 10, 15):
        rep(run(lim, 200, 5), f"  RSI2<{lim}（掛單）", MAKER)
    print("\n── 較短的趨勢濾網（加密貨幣的 200 日均很慢）")
    for sma in (50, 100):
        rep(run(10, sma, 5), f"  RSI2<10 站上 {sma} 日均（吃單）", TAKER)
        rep(run(10, sma, 5), f"  RSI2<10 站上 {sma} 日均（掛單）", MAKER)
