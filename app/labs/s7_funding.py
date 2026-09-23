"""Does S7's +4.910% per trade survive the funding it never charged?

S7 is a LONG-ONLY perp swing rule. Its measurement charges maker fees in and
out and nothing else. But a perp long pays funding every 8 hours for as long
as it is held, and the 2026-09-03 exit widening took the average hold from
3.1 days to 8.6 (cap 20) — so whatever that cost is, the change multiplied it
by ~2.8x and nobody re-measured.

Funding is charged from the REAL Bybit prints over each trade's own window,
not from an assumed 0.01%/8h. An assumed rate here would be the same
fabricated-neutral-default shape this project has shipped five times.

Also reported: the same rule with funding charged as a FILTER rather than a
tax — skip an entry when the trailing funding is expensive — because if the
cost is concentrated in a knowable subset that is worth knowing.
"""
import os, sys, json, glob
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import boot
from crypto_rsi2 import rsi_np, sma_np

SP = os.environ["SP"]
MAKER = 0.08          # round-trip maker, the assumption S7 ships with
RSI_MAX, SMA_TREND, EXIT_SMA, MAX_HOLD = 5, 200, 20, 20
DAY = 86400000


def load():
    """{sym: (ts, close, funding_ts, funding_rate)} for coins with both."""
    out = {}
    for fn in sorted(glob.glob(f"{SP}/cd/*.json")):
        key = os.path.basename(fn)
        ffn = f"{SP}/fund/{key}"
        if not os.path.exists(ffn):
            continue
        a = np.array(json.load(open(fn)), dtype=float)
        f = np.array(json.load(open(ffn)), dtype=float)
        if len(a) < SMA_TREND + 60 or len(f) < 100:
            continue
        out[key[:-5]] = (a[:, 0], a[:, 4], f[:, 0], f[:, 1])
    return out


def trades(D):
    """S7's own entries and exits, with the funding actually paid over each."""
    out = []
    for sym, (ts, c, fts, frate) in D.items():
        r = rsi_np(c, 2)
        s_t, s_x = sma_np(c, SMA_TREND), sma_np(c, EXIT_SMA)
        i = SMA_TREND + 10
        while i < len(c) - MAX_HOLD - 1:
            if not (c[i] > s_t[i] and r[i] < RSI_MAX):
                i += 1
                continue
            entry_i = i + 1
            held = None
            for k in range(i + 2, min(i + 2 + MAX_HOLD, len(c))):
                if c[k] > s_x[k]:
                    held = k
                    break
            if held is None:
                held = min(i + 1 + MAX_HOLD, len(c) - 1)
            # Funding paid: every print stamped inside [entry bar, exit bar).
            # A long pays a POSITIVE rate, so the cost is +sum(rate).
            t0, t1 = ts[entry_i], ts[held]
            m = (fts >= t0) & (fts < t1)
            paid = float(frate[m].sum()) * 100.0
            # Trailing funding at the moment of entry — known BEFORE the trade,
            # so it is usable as a filter without lookahead.
            back = (fts < t0) & (fts >= t0 - 7 * DAY)
            trail = float(frate[back].mean()) * 100.0 if back.any() else None
            out.append({
                "day": int(ts[i]) // DAY,
                "gross": (c[held] - c[entry_i]) / c[entry_i] * 100.0,
                "fund": paid,
                "prints": int(m.sum()),
                "hold": held - entry_i,
                "trail": trail,
                "sym": sym,
            })
            i = held + 1
    return out


def rep(rows, label, key):
    if len(rows) < 30:
        print(f"  {label:<44} n={len(rows)}")
        return
    v = [key(t) for t in rows]
    lo, hi = boot(v, [t["day"] for t in rows])
    wr = sum(1 for x in v if x > 0) / len(v) * 100
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<44} n={len(v):<5} {np.mean(v):+.3f}%  "
          f"中位 {np.median(v):+.3f}%  勝率 {wr:3.0f}%  "
          f"CI [{lo:+.3f},{hi:+.3f}]{star}")


if __name__ == "__main__":
    D = load()
    T = trades(D)
    covered = [t for t in T if t["prints"] > 0]
    print(f"{len(D)} 大幣 · {len(T)} 筆交易 · {len(covered)} 筆有資金費率覆蓋 "
          f"({len(covered)/max(1,len(T))*100:.0f}%)\n")
    if not covered:
        sys.exit("no funding coverage — nothing to say")

    holds = np.array([t["hold"] for t in covered])
    fund = np.array([t["fund"] for t in covered])
    print(f"平均持有 {holds.mean():.1f} 天 · 資金費率共 {fund.mean():+.3f}%/筆 "
          f"(中位 {np.median(fund):+.3f}%, p90 {np.percentile(fund,90):+.3f}%)")
    print(f"每天 {fund.mean()/max(holds.mean(),1e-9):+.4f}%\n")

    print("── S7 現行規則 (RSI2<5 · SMA200 · 出場 SMA20 · 上限 20 天)")
    rep(covered, "毛（未扣任何成本）", lambda t: t["gross"])
    rep(covered, f"扣掛單手續費 {MAKER}%（S7 現在宣稱的數字）",
        lambda t: t["gross"] - MAKER)
    rep(covered, "再扣真實資金費率  ← 實際到手",
        lambda t: t["gross"] - MAKER - t["fund"])

    print("\n── 這筆成本是集中的嗎？（進場前 7 天的平均費率分組）")
    with_trail = [t for t in covered if t["trail"] is not None]
    if with_trail:
        qs = np.percentile([t["trail"] for t in with_trail], [33, 67])
        for lo_q, hi_q, name in ((-1e9, qs[0], "低費率 1/3"),
                                 (qs[0], qs[1], "中 1/3"),
                                 (qs[1], 1e9, "高費率 1/3")):
            g = [t for t in with_trail if lo_q <= t["trail"] < hi_q]
            rep(g, f"{name}（進場前費率）", lambda t: t["gross"] - MAKER - t["fund"])

    print("\n── 持有天數分組（成本隨時間累積，所以長單付最多）")
    for lo_h, hi_h, name in ((0, 4, "1-3 天"), (4, 10, "4-9 天"),
                             (10, 99, "10 天以上")):
        g = [t for t in covered if lo_h <= t["hold"] < hi_h]
        rep(g, f"{name}", lambda t: t["gross"] - MAKER - t["fund"])
