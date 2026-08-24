"""Trend + pullback, measured end to end with cost, a null and a walk-forward.

The scan said the same thing seven different ways: short-term extension mean-
reverts (mom, rsi, range position, distance from the 20 EMA all predict
NEGATIVE forward returns) while long-term trend persists (distance from the
200 EMA and the 20/50 tunnel predict POSITIVE). Buy a dip inside an uptrend.

Everything here is in ATR units, which is also where the cost lives:

    cost_ATR = 2 x (taker + slip) x price / ATR

On a 15m bar whose ATR is 0.6% of price that is 0.52 ATR a round trip, which
is why this is tested at longer holds rather than at the bar that fired it.
A COOLDOWN is enforced per symbol: entering on every qualifying bar would
count one afternoon forty times.
"""
import os, json, glob, collections, random
import numpy as np
# Lazy: the indicators here are pure and are imported by the parity test in
# tests/test_strategy5.py, which has no data directory and needs none.
SP = os.environ.get("SP")
random.seed(20260824)
TAKER, SLIP = 0.00055, 0.0010
MAKER, LSLIP = 0.0002, 0.0002


def ema(x, n):
    a = 2 / (n + 1); o = np.empty_like(x); o[0] = x[0]
    for i in range(1, len(x)):
        o[i] = a * x[i] + (1 - a) * o[i - 1]
    return o


def rma(x, n):
    a = 1 / n; o = np.empty_like(x); o[0] = x[0]
    for i in range(1, len(x)):
        o[i] = a * x[i] + (1 - a) * o[i - 1]
    return o


def rsi(c, n=14):
    d = np.diff(c, prepend=c[0])
    up, dn = rma(np.clip(d, 0, None), n), rma(np.clip(-d, 0, None), n)
    return 100 - 100 / (1 + up / np.where(dn == 0, 1e-12, dn))


def prep():
    if not SP:
        raise RuntimeError("set SP to the directory holding hist/")
    out = {}
    for fn in sorted(glob.glob(f"{SP}/hist/*.json")):
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) < 5000:
            continue
        ts, o, h, l, c, v = (a[:, i] for i in range(6))
        tr = np.maximum(h - l, np.maximum(abs(h - np.roll(c, 1)), abs(l - np.roll(c, 1))))
        tr[0] = h[0] - l[0]
        atr = np.where(rma(tr, 14) <= 0, np.nan, rma(tr, 14))
        out[os.path.basename(fn)[:-5]] = {
            "ts": ts, "h": h, "l": l, "c": c, "atr": atr,
            "e200": ema(c, 200), "e50": ema(c, 50), "e20": ema(c, 20),
            "rsi": rsi(c)}
    return out


def trades(D, rsi_lo, hold, cool, side="long", maker=False, trend=True):
    """One trade per qualifying bar, at most one per `cool` bars per symbol."""
    out = []
    for sym, d in D.items():
        c, atr, ts = d["c"], d["atr"], d["ts"]
        n = len(c)
        last = -10**9
        for i in range(300, n - hold - 1):
            if i - last < cool or not np.isfinite(atr[i]):
                continue
            up = c[i] > d["e200"][i]
            if trend and (up != (side == "long")):
                continue
            r = d["rsi"][i]
            if side == "long" and not (r < rsi_lo):
                continue
            if side == "short" and not (r > 100 - rsi_lo):
                continue
            entry, exitp = c[i], c[i + hold]
            g = (exitp - entry) if side == "long" else (entry - exitp)
            g_atr = g / atr[i]
            fee = ((MAKER + LSLIP) + (TAKER + SLIP)) if maker else 2 * (TAKER + SLIP)
            cost_atr = fee * entry / atr[i]
            out.append((int(ts[i]) // 86400000, g_atr - cost_atr, g_atr, sym))
            last = i
    return out


def boot(vals, dd, iters=1500):
    by = collections.defaultdict(list)
    for d, r in zip(dd, vals, strict=True):
        by[d].append(r)
    bl = list(by.values())
    if len(bl) < 10:
        return None, None
    ms = []
    for _ in range(iters):
        fl = [r for b in (random.choice(bl) for _ in range(len(bl))) for r in b]
        ms.append(sum(fl) / len(fl))
    ms.sort()
    return ms[int(.025 * len(ms))], ms[int(.975 * len(ms))]


def rep(tr, label):
    if len(tr) < 20:
        print(f"  {label:<44} n={len(tr)}"); return None
    net = [t[1] for t in tr]; gross = [t[2] for t in tr]; dd = [t[0] for t in tr]
    lo, hi = boot(net, dd)
    w = sum(1 for x in net if x > 0)
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<44} n={len(tr):<5} net {np.mean(net):+.3f}  "
          f"gross {np.mean(gross):+.3f} ATR  wr {w/len(net)*100:3.0f}%  "
          f"CI [{lo:+.3f},{hi:+.3f}]{star}")
    return np.mean(net)
