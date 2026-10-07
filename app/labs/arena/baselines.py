"""🏟 The strategies already here, as arena weights — what a new design must beat."""
import numpy as np

from . import data, ind

DAY = data.DAY


def s9(D):
    """BTC + ETH spot, Donchian 55/20, half each (the live S9 / 👑 crypto leg)."""
    return {k: 0.5 * ind.donchian_state(D[k]["c"]) for k in ("spot:BTC", "spot:ETH") if k in D}


def hold_majors(D):
    return {k: np.full(len(D[k]["t"]), 0.5) for k in ("spot:BTC", "spot:ETH") if k in D}


def hold(D, key):
    return {key: np.ones(len(D[key]["t"]))} if key in D else {}


def s6(D, slots=10, rsi_max=10.0, max_hold=10):
    """US stocks: close > SMA200 and RSI(2) < rsi_max → hold until a close above
    the SMA5 or max_hold sessions; `slots` equal slots, first come, ties by name."""
    names = sorted(k for k in D if k.startswith("us:"))
    pre = {}
    for k in names:
        c = D[k]["c"]
        pre[k] = {"c": c, "s200": ind.sma(c, 200), "s5": ind.sma(c, 5), "r": ind.rsi(c, 2),
                  "pos": {int(t): i for i, t in enumerate(D[k]["t"])}}
    W = {k: np.zeros(len(D[k]["t"])) for k in names}
    days = sorted({int(t) for k in names for t in D[k]["t"]})
    held = {}                                         # key -> bars held
    for d in days:
        for k in list(held):                          # exits at this close
            i = pre[k]["pos"].get(d)
            if i is None:
                continue
            held[k] += 1
            p = pre[k]
            if p["c"][i] > p["s5"][i] or held[k] >= max_hold:
                del held[k]
            else:
                W[k][i] = 1.0 / slots
        for k in names:                               # entries at this close
            if len(held) >= slots:
                break
            if k in held:
                continue
            i = pre[k]["pos"].get(d)
            if i is None or i < 210:
                continue
            p = pre[k]
            if p["c"][i] > p["s200"][i] and p["r"][i] < rsi_max:
                held[k] = 0
                W[k][i] = 1.0 / slots
    return W


def crown(D):
    """👑: half S9, half S6."""
    W = {k: 0.5 * w for k, w in s9(D).items()}
    W.update({k: 0.5 * w for k, w in s6(D).items()})
    return W


def crypto_basket(D, n=40, every=7):
    """Equal weight in the point-in-time top-n perps, rebalanced weekly — 'the
    crypto market' a coin-picking rule has to beat."""
    btc = D.get("perp:BTC")
    if btc is None:
        return {}
    pos = {k: {int(t): i for i, t in enumerate(D[k]["t"])} for k in D if k.startswith("perp:")}
    W = {k: np.zeros(len(D[k]["t"])) for k in pos}
    members = set()
    for j, t in enumerate(btc["t"]):
        t = int(t)
        if j % every == 0:
            members = data.pit_members(D, t + DAY, n=n)
        for k in members:
            i = pos[k].get(t)
            if i is not None:
                W[k][i] = 1.0 / n
    return W


ALL = {
    "S9 (BTC/ETH trend)": s9,
    "BTC+ETH held": hold_majors,
    "S6 (US dips, 10 slots)": s6,
    "👑 S9 + S6": crown,
    "SPY held": lambda D: hold(D, "us:SPY"),
    "crypto top-40 basket": crypto_basket,
}
