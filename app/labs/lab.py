"""Exit-rule lab. Settles any rule on stored paths, with day-clustered errors.

TWO THINGS THIS GUARDS AGAINST, both of which have bitten this repo:

  pseudo-replication — when BTC drops, thirty symbols fire and all lose. The
    naive standard error counts those as thirty observations. The bootstrap
    here resamples whole CALENDAR DAYS, so a bad afternoon counts once.

  fitting the grid — a search over N rules finds a positive one by luck. Every
    number reported in-sample is paired with a walk-forward number, and the
    grid size is printed next to it.
"""
import sys, os, json, math, random, collections
sys.path.insert(0,"/Users/wolfman/wolfscanner/app"); os.chdir("/Users/wolfman/wolfscanner/app")
import trade_costs as TC

SP = os.environ["SP"]
random.seed(20260824)


def settle(s, rule):
    """→ (r_net, stop_pct) or None if the rule declines the signal."""
    long_ = s["side"] == "long"
    sl = s["sw_sl"] if rule["stop"] == "structural" else s["live_sl"]
    stop_pct = s["sw_stop"] if rule["stop"] == "structural" else s["live_stop"]
    if sl is None or not stop_pct:
        return None
    entry = s["entry"]
    risk = (entry - sl) if long_ else (sl - entry)
    if risk <= 0:
        return None

    kind, val = rule["target"]
    if kind == "frac":
        base = s["sw_tp"]
        if base is None:
            return None
        tp = entry + val * (base - entry)
    else:                                       # "rmult"
        tp = entry + val * risk if long_ else entry - val * risk
    if (tp <= entry) if long_ else (tp >= entry):
        return None

    be = rule.get("be")                         # move stop to entry after b×risk
    trail = rule.get("trail")                   # (arm, dist) in risk units
    horizon = rule.get("bars") or len(s["path"])

    cur_sl, armed, peak = sl, False, entry
    for k, (hi, lo, close) in enumerate(s["path"][:horizon]):
        # Stop first on the same bar — the pessimistic rule the books use.
        if (lo <= cur_sl) if long_ else (hi >= cur_sl):
            exit_px = cur_sl
            break
        if (hi >= tp) if long_ else (lo <= tp):
            exit_px = tp
            break
        peak = max(peak, hi) if long_ else min(peak, lo)
        adv = ((peak - entry) if long_ else (entry - peak)) / risk
        if be and not armed and adv >= be:
            cur_sl = max(cur_sl, entry) if long_ else min(cur_sl, entry)
            armed = True
        if trail:
            arm, dist = trail
            if adv >= arm:
                t = peak - dist * risk if long_ else peak + dist * risk
                cur_sl = max(cur_sl, t) if long_ else min(cur_sl, t)
    else:
        exit_px = float(s["path"][min(horizon, len(s["path"])) - 1][2])

    gross = ((exit_px - entry) if long_ else (entry - exit_px)) / risk
    return gross - TC.cost_r(stop_pct), stop_pct


def run(sigs, rule):
    out = []
    for s in sigs:
        r = settle(s, rule)
        if r is not None:
            out.append((s["ts"], r[0]))
    return out


def day_boot(pairs, iters=2000):
    """Block bootstrap over calendar days → (mean, lo, hi)."""
    if len(pairs) < 5:
        return None, None, None
    byday = collections.defaultdict(list)
    for ts, r in pairs:
        byday[ts // 86400000].append(r)
    days = list(byday.values())
    mean = sum(r for _, r in pairs) / len(pairs)
    means = []
    for _ in range(iters):
        pick = [random.choice(days) for _ in range(len(days))]
        flat = [r for d in pick for r in d]
        if flat:
            means.append(sum(flat) / len(flat))
    means.sort()
    return mean, means[int(.025 * len(means))], means[int(.975 * len(means))]


def rep(pairs, label, mark=True):
    m, lo, hi = day_boot(pairs)
    if m is None:
        print(f"  {label:<40} n={len(pairs)}")
        return None
    w = sum(1 for _, r in pairs if r > 0)
    flag = "  ←" if (mark and lo is not None and lo > 0) else ""
    print(f"  {label:<40} n={len(pairs):<5} {m:+.3f}R  wr {w/len(pairs)*100:3.0f}%"
          f"  day-CI [{lo:+.3f},{hi:+.3f}]{flag}")
    return m
