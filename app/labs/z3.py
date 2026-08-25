"""The maker entry, with the caveat measured instead of mentioned.

A resting limit at a support level is what this trade IS — you are bidding at
a zone, not chasing. It cuts the round trip from 0.31R to about 0.09R, which
is the whole difference between gross +0.192R and a positive net.

The trap: orders that DO NOT fill are disproportionately the winners — price
left without you. So this measures the missed ones too. If the no-fills are
where the money was, the maker number is a mirage and the honest expectancy is
somewhere between the two.
"""
import os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zonelab as Z
import zones, trade_costs as TC
SP = os.environ["SP"]
GOOD_FOR = 32          # bars an order rests before it is pulled (8h of 15m)


def limit_trades(bars, p, rest="signal", flip=False):
    """rest='signal' rests at the signal close; 'zone' rests at the zone's
    middle, which is a better price and a tighter stop but fills less often."""
    Z.apply(p)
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
        if f["side"] != "long":
            continue
        px = float(closed[i][4])
        pl = zones.plan(px, {"top": f["top"], "bottom": f["bottom"]}, "long")
        if not pl:
            continue
        oh = zones._overhead(closed[:i + 1], {"side": "long", "price": px})
        if not Z.clear_overhead(px, pl["tp"], oh):
            continue
        bid = px if rest == "signal" else (f["top"] + f["bottom"]) / 2.0
        if bid > px:
            bid = px                      # never bid above the market
        sl = f["bottom"] * (1 - zones.STOP_BUFFER)
        risk = bid - sl
        if risk <= 0:
            continue
        stop_pct = risk / bid * 100
        if not (zones.MIN_STOP_PCT * 100 <= stop_pct <= zones.MAX_STOP_PCT * 100):
            continue
        tp = bid + risk * zones.TP_R
        if flip:                      # same level, same distances, other way
            sl, tp = bid + risk, bid - risk * zones.TP_R
        day = int(closed[i][0]) // 86400000

        # what the TAKER version of this same signal did, for the comparison
        def settle(entry, sl_, tp_, start):
            long_ = tp_ > entry
            for j in range(start, min(start + 384, len(closed))):
                hi, lo = float(closed[j][2]), float(closed[j][3])
                if (lo <= sl_) if long_ else (hi >= sl_):
                    return -1.0
                if (hi >= tp_) if long_ else (lo <= tp_):
                    return abs(tp_ - entry) / abs(entry - sl_)
            return None

        filled_at = None
        break_at = sl if not flip else (bid - risk)
        for k in range(i + 1, min(i + 1 + GOOD_FOR, len(closed))):
            if float(closed[k][4]) <= break_at:   # zone broke — pull the order
                break
            if float(closed[k][3]) <= bid:
                filled_at = k
                break
        if filled_at is None:
            # the one that got away: what the TAKER entry would have made
            g = settle(px, pl["sl"], pl["tp"], i + 1)
            out.append({"day": day, "filled": False, "missed_r": g})
            continue
        g = settle(bid, sl, tp, filled_at)
        if g is None:
            continue
        cost = TC.limit_cost_r(stop_pct)
        out.append({"day": day, "filled": True, "r": g - cost,
                    "gross": g, "cost": cost, "stop_pct": stop_pct})
    return out


def report(D, p, rest, label):
    t = []
    for bars in D.values():
        t += limit_trades(bars, p, rest=rest)
    fills = [x for x in t if x["filled"]]
    miss = [x for x in t if not x["filled"] and x["missed_r"] is not None]
    if len(fills) < 20:
        print(f"  {label:<34} fills={len(fills)}")
        return
    net = [x["r"] for x in fills]
    lo, hi = Z.boot(net, [x["day"] for x in fills])
    star = "  ←" if lo is not None and lo > 0 else ""
    rate = len(fills) / len(t) * 100
    print(f"  {label:<34} n={len(fills):<4} net {np.mean(net):+.3f}R  "
          f"gross {np.mean([x['gross'] for x in fills]):+.3f}R  "
          f"fill {rate:3.0f}%  cost {np.mean([x['cost'] for x in fills]):.3f}R"
          f"  CI [{lo:+.2f},{hi:+.2f}]{star}")
    if miss:
        print(f"       {'':<28} the {len(miss)} that never filled would have "
              f"made {np.mean([x['missed_r'] for x in miss]):+.3f}R as takers")


D = Z.load(f"{SP}/hist")
print(f"search set: {len(D)} coins · 只做多 + 上方無壓 · 15m\n")
print("── resting limit AT THE SIGNAL PRICE")
for r in (2.0, 3.0):
    report(D, {"tp_r": r}, "signal", f"  wait for a retest, {r}R")
print("\n── resting limit IN THE ZONE (better price, fills less)")
for r in (2.0, 3.0):
    report(D, {"tp_r": r}, "zone", f"  bid inside the zone, {r}R")
