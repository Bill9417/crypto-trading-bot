"""Where is there information at all?

Before any strategy: for each candidate feature, does knowing it tell you
anything about the NEXT few hours? Measured as the spread between the top and
bottom quintile of forward return, in ATR units so coins are comparable.

Deliberately BEFORE brackets and costs. A feature with no spread cannot be
rescued by a stop, a target or a filter — that is the lesson the zone
detector cost, and this is the check it never got.
"""
import os, json, glob, collections, random
import numpy as np
SP = os.environ["SP"]
random.seed(20260824)
H = {"1h": 4, "4h": 16, "12h": 48, "24h": 96}


def ema(x, n):
    a = 2 / (n + 1); out = np.empty_like(x); out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def rma(x, n):
    a = 1 / n; out = np.empty_like(x); out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def rsi(c, n=14):
    d = np.diff(c, prepend=c[0])
    up = rma(np.clip(d, 0, None), n); dn = rma(np.clip(-d, 0, None), n)
    return 100 - 100 / (1 + up / np.where(dn == 0, 1e-12, dn))


def roll_max(x, n):
    out = np.full_like(x, np.nan)
    for i in range(n, len(x)):
        out[i] = x[i - n:i].max()
    return out


def roll_min(x, n):
    out = np.full_like(x, np.nan)
    for i in range(n, len(x)):
        out[i] = x[i - n:i].min()
    return out


def load():
    files = sorted(glob.glob(f"{SP}/hist/*.json"))
    data = {}
    for fn in files:
        sym = os.path.basename(fn)[:-5]
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) > 5000:
            data[sym] = a
    return data


def features(a, btc_ret4):
    ts, o, h, l, c, v = (a[:, i] for i in range(6))
    tr = np.maximum(h - l, np.maximum(abs(h - np.roll(c, 1)), abs(l - np.roll(c, 1))))
    tr[0] = h[0] - l[0]
    atr = rma(tr, 14)
    atr = np.where(atr <= 0, np.nan, atr)
    e20, e50, e200 = ema(c, 20), ema(c, 50), ema(c, 200)
    hi96, lo96 = roll_max(h, 96), roll_min(l, 96)
    vsma = np.convolve(v, np.ones(96) / 96, mode="full")[:len(v)]
    f = {
        "mom_1h":    (c - np.roll(c, 4)) / atr,
        "mom_4h":    (c - np.roll(c, 16)) / atr,
        "mom_24h":   (c - np.roll(c, 96)) / atr,
        "rsi14":     rsi(c),
        "ema200_d":  (c - e200) / atr,
        "ema20_d":   (c - e20) / atr,
        "tunnel":    (e20 - e50) / atr,
        "atr_pct":   atr / c * 100,
        "atr_z":     (atr - np.roll(atr, 96)) / atr,
        "vol_ratio": v / np.where(vsma <= 0, np.nan, vsma),
        "range_pos": (c - lo96) / np.where(hi96 - lo96 <= 0, np.nan, hi96 - lo96),
        "dist_hi":   (hi96 - c) / atr,
        "dist_lo":   (c - lo96) / atr,
        "btc_4h":    btc_ret4,
        "rs_btc":    (c - np.roll(c, 16)) / c * 100 - btc_ret4,
        "hour":      ((ts / 3600000) % 24),
    }
    fwd = {k: (np.roll(c, -n) - c) / atr for k, n in H.items()}
    return f, fwd, ts


def main():
    data = load()
    btc = next((k for k in data if k.startswith("BTC")), None)
    bc = data[btc][:, 4]
    bret4 = (bc - np.roll(bc, 16)) / bc * 100
    bts = data[btc][:, 0]
    bmap = dict(zip(bts.astype(np.int64), bret4, strict=True))

    rows = collections.defaultdict(list)
    fwdall = collections.defaultdict(list)
    days = []
    for sym, a in data.items():
        b4 = np.array([bmap.get(int(t), np.nan) for t in a[:, 0]])
        f, fwd, ts = features(a, b4)
        keep = slice(300, len(a) - 100)
        for k, arr in f.items():
            rows[k].append(arr[keep])
        for k, arr in fwd.items():
            fwdall[k].append(arr[keep])
        days.append((ts[keep] // 86400000).astype(np.int64))
    day = np.concatenate(days)
    F = {k: np.concatenate(v) for k, v in rows.items()}
    W = {k: np.concatenate(v) for k, v in fwdall.items()}
    print(f"{len(day):,} bar-observations · {len(data)} symbols\n")

    def boot(vals, dd, iters=600):
        by = collections.defaultdict(list)
        for d, r in zip(dd, vals, strict=True):
            by[d].append(r)
        blocks = list(by.values())
        if len(blocks) < 10:
            return None, None
        ms = []
        for _ in range(iters):
            fl = [r for b in (random.choice(blocks) for _ in range(len(blocks))) for r in b]
            ms.append(sum(fl) / len(fl))
        ms.sort()
        return ms[int(.025 * len(ms))], ms[int(.975 * len(ms))]

    print(f"{'feature':<12}{'horizon':<9}{'top quintile − bottom quintile (ATR)':<40}")
    print("-" * 78)
    hits = []
    for name, arr in F.items():
        for hname in H:
            y = W[hname]
            ok = np.isfinite(arr) & np.isfinite(y)
            x, yy, dd = arr[ok], y[ok], day[ok]
            if len(x) < 5000:
                continue
            qlo, qhi = np.quantile(x, .2), np.quantile(x, .8)
            top, bot = yy[x >= qhi], yy[x <= qlo]
            dtop, dbot = dd[x >= qhi], dd[x <= qlo]
            spread = top.mean() - bot.mean()
            # bootstrap the DIFFERENCE, resampling days on both sides
            lo1, hi1 = boot(top, dtop); lo2, hi2 = boot(bot, dbot)
            if lo1 is None or lo2 is None:
                continue
            sig = (lo1 > hi2) or (hi1 < lo2)
            bar = f"{spread:+.4f}"
            print(f"{name:<12}{hname:<9}{bar:<12}"
                  f"top {top.mean():+.4f}  bottom {bot.mean():+.4f}"
                  f"{'   ← separated' if sig else ''}")
            if sig:
                hits.append((abs(spread), name, hname, spread))
    print("\n── features whose quintiles actually separate, biggest first")
    for a, n, h_, s in sorted(hits, reverse=True):
        print(f"   {n:<12} {h_:<5} spread {s:+.4f} ATR")
    if not hits:
        print("   none")


main()
