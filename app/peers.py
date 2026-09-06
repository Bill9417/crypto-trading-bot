"""🔗 相關幣種 — who else in this coin's group is moving, and what that is worth.

The idea came from a competitor's 生態圈 panel and from the owner's own reading
of it: "如果獵手有發現到暴漲幣種，去他的生態圈逛逛，同生態的幣種有上到推薦或
OI 儀表板，你就能提早佈局" — when one coin in a group runs, its group-mates are
about to.

That is a co-movement LEAD claim, so it was measured before any of this was
drawn.

MEASURED 2026-09-06 — 98 Binance perps across 8 sector groups, 60 days of 1h
bars. A firing is: 3+ members of a group up >=5% over 6h while this coin is
up <1%. Forward window 24h. Costs charged (taker both ways + slippage).

    raw, per (coin, hour)              n=724  +1.63%   <- pseudo-replication
    de-clustered, one per coin/24h     n=311  +1.70%
    ONE PER GROUP EPISODE              n= 51  +1.90%   median +0.81%

    same coin, any hour (null)         n=1020 +0.26%   median -0.05%
    same coin, BTC-MATCHED hours       n= 51  +1.11%   median +0.41%

    edge vs the plain null       +1.64%
    edge vs the BTC-matched null +0.79%   <- the only one that matters

MOST OF THE EFFECT IS MARKET BETA. When a group runs, BTC is usually running
too, and a BTC-matched hour on the same coin already gives +1.11% of the
+1.90%. The peer-specific residual is +0.79% on n=51, and the null's mean sits
INSIDE the signal's interval [+0.16, +3.64] — so it is not separable from zero
at this sample.

The honest reading: this panel tells you WHERE MONEY IS MOVING, which is real
information. It does not tell you the laggard is about to catch up. The two
largest groups did both carry it independently (DeFi n=138 +1.90%, L1 n=61
+1.98% on the de-clustered pass) and the split-half agreed (+1.66% / +1.71%),
so the raw co-movement is real — it is the ATTRIBUTION that is unresolved.

Everything here is a READ of the bulk ticker snapshot pulse already caches for
90s, so the panel costs no extra request.
"""
import os

import pulse

# What counts as "running" for a peer, over the 24h the ticker snapshot covers.
RUN_PCT = float(os.getenv("PEERS_RUN_PCT", "5.0"))
# ...and how many must be running before the group is called hot. Three is what
# the measurement above used; changing it here changes the panel but NOT the
# numbers in MEASURED, which were taken at three.
MIN_RUNNING = int(os.getenv("PEERS_MIN_RUNNING", "3"))
MAX_SHOWN = int(os.getenv("PEERS_MAX_SHOWN", "12"))

MEASURED = {
    "episodes": 51, "fired": 1.897, "fired_median": 0.813,
    "fired_ci": (0.157, 3.637),
    "btc_matched": 1.111, "btc_matched_ci": (0.479, 1.744),
    "plain_null": 0.260,
    "edge_vs_plain": 1.637, "edge_vs_btc": 0.785,
    "window": "98 perps × 8 groups × 60d 1h",
    "measured": "2026-09-06",
    "verdict": "raw co-movement is real; most of it is market beta and the "
               "peer-specific part is not separable from zero at n=51",
}

# ── ecosystems ───────────────────────────────────────────────────────────────
# A DIFFERENT AXIS from pulse.SECTORS, which groups by what a coin DOES (DeFi,
# Memes, L1). This groups by WHICH CHAIN IT LIVES ON, and the two disagree
# usefully: JUP, RAY and JTO are all "DeFi" to the sector map, but so are UNI
# and AAVE, which trade on a different chain's flows entirely.
#
# Hand-curated, like the sector map, and for the same reason: there is no free
# feed that maps a perp ticker to its chain. A coin missing here simply has no
# ecosystem row, which is the honest outcome — inventing one would put a coin
# in a group whose moves have nothing to do with it.
ECOSYSTEMS = {
    "SOL 生態": ["SOL", "JUP", "RAY", "JTO", "BOME", "PYTH", "WIF", "POPCAT",
                 "MEW", "BONK", "PUMP", "DRIFT", "ORCA", "TNSR", "W", "KMNO",
                 "CLOUD", "ZEUS", "IO", "RENDER", "HNT", "MOBILE", "ACT",
                 "GOAT", "PNUT", "FARTCOIN", "AI16Z", "GRIFFAIN", "ZEREBRO"],
    "ETH 生態": ["ETH", "ARB", "OP", "LDO", "UNI", "AAVE", "MKR", "SKY", "ENS",
                 "ETHFI", "EIGEN", "PENDLE", "CRV", "SNX", "BLUR", "MANTA",
                 "METIS", "ZK", "STRK", "LINEA", "SCR", "ENA", "ETHW", "SSV",
                 "RPL", "FXS", "BAL", "COMP", "1INCH", "DYDX"],
    "BNB 生態": ["BNB", "CAKE", "XVS", "TWT", "BAKE", "ALPACA", "BURGER",
                 "FLOKI", "BANANA", "SANTOS"],
    "TON 生態": ["TON", "NOT", "DOGS", "HMSTR", "CATI"],
    "BTC 生態": ["BTC", "ORDI", "SATS", "1000SATS", "RATS", "STX", "MUBI"],
    "SUI 生態": ["SUI", "CETUS", "NAVX", "DEEP", "WAL", "BLUE"],
    "APT 生態": ["APT", "THL", "AMI"],
    "AVAX 生態": ["AVAX", "JOE", "COQ", "GMX"],
    "Base 生態": ["AERO", "BRETT", "DEGEN", "TOSHI", "ZORA"],
}

_ECO_OF: dict = {}
for _name, _members in ECOSYSTEMS.items():
    for _b in _members:
        # First wins. A coin bridged to several chains belongs to the one it
        # was listed under first, and guessing between them would be a claim.
        _ECO_OF.setdefault(_b, _name)


def ecosystem_of(base: str) -> str:
    return _ECO_OF.get((base or "").upper(), "")


def _snapshot() -> dict:
    """{base: {price, pct, volume}} off the cached bulk ticker read."""
    try:
        rows = (pulse.perp_tickers() or {}).get("rows") or []
    except Exception:  # noqa: BLE001 — a peer panel must never break a page
        return {}
    out = {}
    for r in rows:
        b = r.get("base")
        if b and isinstance(r.get("pct"), (int, float)):
            out[b] = {"price": r.get("price"), "pct": r["pct"],
                      "volume": r.get("volume") or 0.0}
    return out


def _group(base: str, name: str, members: list, snap: dict) -> dict:
    """One group's row, or {} when too little of it is priced.

    A group where only two members have a quote is not a group — its "3 of 5
    running" would be counted out of whatever happened to be listed today.
    """
    base = (base or "").upper()
    rows = []
    for m in members:
        q = snap.get(m)
        if not q or m == base:
            continue
        rows.append({"base": m, "pct": q["pct"], "price": q.get("price")})
    if len(rows) < MIN_RUNNING + 1:
        return {}
    rows.sort(key=lambda r: -r["pct"])
    running = [r for r in rows if r["pct"] >= RUN_PCT]
    me = snap.get(base) or {}
    return {
        "name": name,
        "members": rows[:MAX_SHOWN],
        "shown": min(len(rows), MAX_SHOWN),
        "total": len(rows),
        "running": len(running),
        "hot": len(running) >= MIN_RUNNING,
        # Where this coin sits inside its own group, which is the thing the
        # panel exists to answer: is it leading or is it the one left behind?
        "my_pct": me.get("pct"),
        "rank": (1 + sum(1 for r in rows if r["pct"] > (me.get("pct") or -1e9))
                 if me.get("pct") is not None else None),
        "median_pct": (sorted(r["pct"] for r in rows)[len(rows) // 2]
                       if rows else None),
    }


def panel(base: str) -> dict:
    """Both groupings for one coin. {} when it belongs to neither.

    Returns the groups plus MEASURED, so a caller cannot render the peers
    without the number that says what they are worth.
    """
    base = (base or "").upper()
    if not base:
        return {}
    snap = _snapshot()
    if not snap:
        return {}
    groups = []
    eco = ecosystem_of(base)
    if eco:
        g = _group(base, eco, ECOSYSTEMS[eco], snap)
        if g:
            g["axis"] = "ecosystem"
            groups.append(g)
    sec = ""
    try:
        sec = pulse.sector_of(base) or ""
    except Exception:  # noqa: BLE001
        sec = ""
    if sec and sec in pulse.SECTORS:
        g = _group(base, sec, pulse.SECTORS[sec], snap)
        if g:
            g["axis"] = "sector"
            groups.append(g)
    if not groups:
        return {}
    return {"base": base, "groups": groups, "measured": MEASURED,
            "run_pct": RUN_PCT, "min_running": MIN_RUNNING}
