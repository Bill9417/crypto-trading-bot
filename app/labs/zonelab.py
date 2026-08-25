"""Sweep the ZONE ENGINE'S OWN settings, under the owner's rule:
只做上方無壓的多單 — longs only, clear overhead, blocked ones skipped.

Everything measured before this held the zone parameters at the .pine values
and varied the EXITS. This varies the detector itself: pivot length, zone
height, minimum strength, target, and the bar size it reads.

The coin-flip null runs at every setting. A grid this size will produce
positive cells by luck, and the only thing that separates a setting from a
lucky cell is whether its DIRECTION beats its own coin.
"""
import os, sys, json, glob, collections, random
import numpy as np
sys.path.insert(0, "/Users/wolfman/wolfscanner/app")
os.chdir("/Users/wolfman/wolfscanner/app")
import zones, trade_costs as TC
SP = os.environ["SP"]
random.seed(20260825)


def resample(bars, k):
    """k 15m bars → one. Bybit shape in, Bybit shape out."""
    if k == 1:
        return bars
    out = []
    for i in range(0, len(bars) - k + 1, k):
        w = bars[i:i + k]
        out.append([w[0][0], w[0][1], max(x[2] for x in w),
                    min(x[3] for x in w), w[-1][4], sum(x[5] for x in w)])
    return out


def apply(p):
    """Set the engine's globals and keep the derived ones consistent."""
    zones.SR_LEN = p.get("sr_len", 15)
    zones.SR_HEIGHT_MULT = p.get("height", 0.5)
    zones.SR_MERGE_MULT = p.get("merge", 1.0)
    zones.SIG_MIN_STR = p.get("min_str", 4)
    zones.SR_MAX_BREAKS = p.get("max_breaks", 2)
    zones.TP_R = p.get("tp_r", 2.0)
    zones.MIN_CANDLES = zones.EMA_TREND + zones.SR_LEN * 2 + 30


def clear_overhead(entry, tp, oh):
    """The same arithmetic trade_log.overhead() uses, so the sweep and the
    live gate can never mean different things by 上方無壓."""
    if oh.get("blue_sky"):
        return True
    room = oh.get("room_pct")
    if not isinstance(room, (int, float)):
        return False                       # unread is not a pass
    return room >= abs(tp - entry) / entry * 100.0


def trades(bars, p, flip=False):
    """→ [(day, r_net, r_gross, stop_pct)] for one symbol at one setting."""
    apply(p)
    closed = bars[:-1]
    if len(closed) < zones.MIN_CANDLES + 50:
        return []
    try:
        ev = zones.replay(closed, collect=True).get("all_events") or []
    except Exception:  # noqa: BLE001
        return []
    out = []
    for i, evs in ev:
        if i < zones.MIN_CANDLES or i + 20 >= len(closed):
            continue
        f = evs[0]
        if f["side"] != "long":            # 上方無壓 is only defined for longs
            continue
        px = float(closed[i][4])
        pl = zones.plan(px, {"top": f["top"], "bottom": f["bottom"]}, "long")
        if not pl:
            continue
        oh = zones._overhead(closed[:i + 1], {"side": "long", "price": px})
        if not clear_overhead(px, pl["tp"], oh):
            continue                        # 有壓力的直接跳過
        side = "long"
        sl, tp = pl["sl"], pl["tp"]
        if flip:                            # same bars, same distances, other way
            sl, tp = px + (px - sl), px - (tp - px)
            side = "short"
        risk = abs(px - sl)
        exitp = None
        for j in range(i + 1, min(i + 1 + 384, len(closed))):
            hi, lo = float(closed[j][2]), float(closed[j][3])
            if (lo <= sl) if side == "long" else (hi >= sl):
                exitp = sl; break
            if (hi >= tp) if side == "long" else (lo <= tp):
                exitp = tp; break
        if exitp is None:
            continue
        g = ((exitp - px) if side == "long" else (px - exitp)) / risk
        out.append((int(closed[i][0]) // 86400000,
                    g - TC.cost_r(pl["stop_pct"]), g, pl["stop_pct"]))
    return out


def load(d, limit=None):
    files = sorted(glob.glob(f"{d}/*.json"))
    if limit:
        files = files[:limit]
    return {os.path.basename(f)[:-5]: json.load(open(f)) for f in files}


def boot(vals, dd, iters=1200):
    by = collections.defaultdict(list)
    for d, r in zip(dd, vals, strict=True):
        by[d].append(r)
    bl = list(by.values())
    if len(bl) < 8:
        return None, None
    ms = []
    for _ in range(iters):
        fl = [r for b in (random.choice(bl) for _ in range(len(bl))) for r in b]
        ms.append(sum(fl) / len(fl))
    ms.sort()
    return ms[int(.025 * len(ms))], ms[int(.975 * len(ms))]


def run(data, p, tf=1, flip=False):
    all_t = []
    for bars in data.values():
        all_t += trades(resample(bars, tf), p, flip=flip)
    return all_t


def rep(t, label):
    if len(t) < 20:
        print(f"  {label:<44} n={len(t)}")
        return None
    net = [x[1] for x in t]; gr = [x[2] for x in t]; dd = [x[0] for x in t]
    lo, hi = boot(net, dd)
    w = sum(1 for x in net if x > 0)
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<44} n={len(net):<5} net {np.mean(net):+.3f}R  "
          f"gross {np.mean(gr):+.3f}R  wr {w/len(net)*100:3.0f}%"
          f"  stop {np.median([x[3] for x in t]):.2f}%  CI [{lo:+.2f},{hi:+.2f}]{star}")
    return np.mean(net)
