"""Does the crowd radar see short builds as well as it sees long builds?

The owner's report: "my OI is supposed to also catch some big short, like
APRUSDT" — a coin that fell 21% in 24h while its open interest rose 9.5%, and
never appeared on the board.

Two candidate explanations, and they need different fixes:
  A. the gate is symmetric but the WORLD is not — a dump closes longs at the
     same moment it opens shorts, so the NET coin-OI change is damped, and a
     |ΔOI| gate therefore fires less often on the short side
  B. the WINDOW is too short — a 2h window cannot see a build that took a day

This replays the real history and counts. Nothing here changes the live radar.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import crowd_radar as C  # noqa: E402

OUT = os.environ.get("SP", "/tmp") + "/oi"
os.makedirs(OUT, exist_ok=True)
HIST = 1000                      # 10.4 days at 15m — limit=1000 is served
SPANS = {"2h": 8, "6h": 24, "12h": 48, "24h": 96}


def fetch(symbols):
    for i, s in enumerate(symbols):
        p = f"{OUT}/{s}.json"
        if os.path.exists(p):
            continue
        try:
            rows = C._get("/futures/data/openInterestHist",
                          {"symbol": s, "period": "15m", "limit": HIST})
        except Exception as e:  # noqa: BLE001
            print(f"  {s}: {e}")
            continue
        oi, px, ts = [], [], []
        for r in rows:
            try:
                a, v = float(r["sumOpenInterest"]), float(r["sumOpenInterestValue"])
            except (KeyError, TypeError, ValueError):
                continue
            if a > 0:
                oi.append(a)
                px.append(v / a)
                ts.append(int(r["timestamp"]))
        with open(p, "w") as f:
            json.dump({"oi": oi, "px": px, "ts": ts}, f)
        if i % 25 == 0:
            print(f"  {i}/{len(symbols)} {s} {len(oi)} bars")
        time.sleep(0.12)


def load(sym):
    try:
        with open(f"{OUT}/{sym}.json") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def replay(d, span, pctile_gate=98.0, min_oi_pct=5.0, ref=400):
    """Every bar where this symbol would have fired, at this span.

    The reference distribution is the trailing `ref` bars ONLY — the live radar
    ranks against the 5 days behind it, so ranking against the whole file would
    let a bar be judged by history it could not have had.
    """
    oi, px, ts = d["oi"], d["px"], d["ts"]
    hits = []
    start = max(span + 1, ref + span)
    for i in range(start, len(oi)):
        o0, p0 = oi[i - span], px[i - span]
        if not o0 or not p0:
            continue
        oi_pct = (oi[i] - o0) / abs(o0) * 100.0
        px_pct = (px[i] - p0) / abs(p0) * 100.0
        if abs(oi_pct) < min_oi_pct:
            continue
        window = oi[i - ref - span:i]           # excludes the current bar
        dist = C.pct_changes(window, span)
        if C.percentile_of(dist, oi_pct) < pctile_gate:
            continue
        hits.append({"i": i, "ts": ts[i], "oi": round(oi_pct, 2),
                     "px": round(px_pct, 2),
                     "state": C.oi_read(oi_pct, px_pct)})
    return hits


def episodes(hits, ts_gap=6 * 3600):
    """One row per run, not one per bar — overlapping windows fire in clusters
    and counting bars would count the same event up to `span` times."""
    out, last = [], -1e18
    for h in hits:
        if h["ts"] / 1000 - last >= ts_gap:
            out.append(h)
        last = h["ts"] / 1000
    return out


if __name__ == "__main__":
    uni = [u["symbol"] for u in C.universe()]
    print(f"universe {len(uni)}")
    if "APRUSDT" not in uni:
        print("!! APRUSDT is NOT in the swept universe")
    fetch(uni)

    from collections import Counter
    for label, span in SPANS.items():
        cnt, per_state_oi = Counter(), {}
        coins = 0
        for s in uni:
            d = load(s)
            if not d or len(d["oi"]) < 500:
                continue
            coins += 1
            for h in episodes(replay(d, span)):
                cnt[h["state"]] += 1
                per_state_oi.setdefault(h["state"], []).append(abs(h["oi"]))
        lo, so = cnt["longs_opening"], cnt["shorts_opening"]
        tot = sum(cnt.values())
        print(f"\nspan {label:>3}  coins {coins}  episodes {tot}")
        for k in ("longs_opening", "shorts_opening", "shorts_closing", "longs_closing"):
            v = cnt[k]
            m = per_state_oi.get(k) or [0]
            print(f"   {k:<15} {v:>5}  {100*v/max(tot,1):>5.1f}%   median |ΔOI| "
                  f"{sorted(m)[len(m)//2]:>6.2f}%")
        print(f"   long-build : short-build = {lo}:{so}"
              f"  ({lo/max(so,1):.1f}x)")


def union_replay(d, spans=(8, 24, 48, 96), pctile_gate=98.0, min_oi_pct=5.0,
                 ref=400):
    """Fire if ANY window clears its own gate. Labelled by the widest one that
    fired, because that is the one saying "this has been going on"."""
    oi, px, ts = d["oi"], d["px"], d["ts"]
    hits = []
    biggest = max(spans)
    for i in range(ref + biggest, len(oi)):
        won = None
        for span in spans:
            o0, p0 = oi[i - span], px[i - span]
            if not o0 or not p0:
                continue
            oi_pct = (oi[i] - o0) / abs(o0) * 100.0
            if abs(oi_pct) < min_oi_pct:
                continue
            dist = C.pct_changes(oi[i - ref - span:i], span)
            if C.percentile_of(dist, oi_pct) < pctile_gate:
                continue
            px_pct = (px[i] - p0) / abs(p0) * 100.0
            won = {"i": i, "ts": ts[i], "oi": round(oi_pct, 2),
                   "px": round(px_pct, 2), "span": span,
                   "state": C.oi_read(oi_pct, px_pct)}
        if won:
            hits.append(won)
    return hits
