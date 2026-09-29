"""
📓 Outcome book for the zone (SELL/LONG at the box) signals.

A THIN WRAPPER, not a copy. flip_outcomes already owns the settle/tally logic
— which itself delegates to strategy4_outcomes.settle — and every function
there already accepts an explicit store. So this file supplies a different
FILE and reuses the rest. A second implementation of "walk the candles and
decide what happened" is how two books start disagreeing about what a win is.

The book exists before the signal is trusted, on purpose: the zone shape
measured +0.175R with-trend over 3,653 replayed entries, but the plain cut
died when the best five symbols were removed and the early half of the window
straddled zero. That is promising, not proven, and the only thing that settles
it is a forward record nobody can tune.
"""
import os
import time

import flip_outcomes as F

STORE_FILE = os.path.join(os.path.dirname(__file__), "zone_outcomes.json")


def load() -> dict:
    return F.load(STORE_FILE)


def save(store: dict) -> None:
    F.save(store, STORE_FILE)


def note(sig: dict, now_ts: float = None) -> bool:
    """Record one alerted zone entry. False if it was already there, or if
    every slot was full when it fired — and the skip is PERSISTED either way
    (see flip_outcomes.note)."""
    return F.note(sig, now_ts, path=STORE_FILE, book="zone")


def tick(client=None, now_ts: float = None) -> dict:
    """Settle whatever is due. Same cadence and caps as the flip book."""
    store = load()
    done = F.evaluate_open(client, store, now_ts, book="zone")
    save(store)
    return {**done, "open": len(store["open"]), "closed": len(store["closed"])}


def stats(segment: str = "all") -> dict:
    return F.stats(load(), segment)


# The zone shape's OWN measurement, RE-RUN 2026-08-23 after zones.py was made
# a faithful mirror of the .pine. The previous numbers here (+0.082R over 3,653
# entries) described a different detector — 3-bar pivots, percentage boxes, no
# strength score, no role flipping, and a bounce that fired on the opposite bar
# — so they were deleted rather than kept for comparison. A measurement of the
# wrong machine is not a baseline.
#
# Method unchanged: replayed bar by bar over the most liquid Binance USDT
# perps, 1,000×15m each, same bracket and the same pessimistic intra-candle
# rule as every other book here (a bar touching both levels is scored as the
# stop). 324 signals had no stop inside 0.5-6% and were declined, not counted.
#
# THE RESULT, and it is not the one the shape deserves: gross of costs the
# edge is real at +0.168R with an interval clear of zero. Net of costs it is
# -0.171R, also clear of zero, because the stop sits just beyond a zone that
# is only 0.50 × ATR50 thick — a MEDIAN STOP OF 0.94%, on which a round trip
# of 0.055%/side plus 10bp/side slippage costs 0.339R. The indicator is right
# about where price turns; this repo's stop rule is what loses the money.
# ⚠️ THIS REPLAY IS A 2R BRACKET. THE ENGINE RUNS 3R.
#
# Verified three independent ways on 2026-09-08:
#   · the arithmetic only closes at 2R — gross = wr x TP_R - (1-wr) gives
#     0.389x2 - 0.611 = +0.167, matching the stated +0.168; at 3R it would be
#     +0.556. The PF and the net figure reconcile at 2R and nowhere else.
#   · .env sets ZONE_TP_R=3, so zones.TP_R is 3.0 with config loaded.
#   · every one of the 400 recorded closes since 2026-08-30 carries rr 3.0.
#
# So these numbers describe a bracket the engine stopped running nine days
# before anyone noticed, and they were the panel's HEADLINE. The dashboard now
# leads with the settled book instead and every cut below is labelled 回測 2R.
#
# AND THE GROSS EDGE IS NOT THERE EITHER. +0.168R has three independent
# contradictions, all on the same detector: this module's own closed book
# reads -0.004R gross, the Bybit book +0.039R, and labs/extract.py over 10,411
# signals x 180 days reads -0.010R — indistinguishable from picking the side
# by coin flip, which is [[zone-side-is-a-coin]]. Whatever this 493-signal
# window caught, three larger records do not reproduce it.
#
# Left in place rather than deleted because it is the honest record of what
# was measured and when, and because deleting a superseded number is how a
# page ends up unable to explain why it once said something else. It is
# LABELLED, not trusted.
MEASURED = {
    "bracket_r": 2.0, "superseded_on": "2026-08-30",
    "n": 493, "exp": -0.171, "ci": [-0.300, -0.042], "wr": 38.9, "pf": 0.79,
    # The whole story in two lines.
    "gross": {"n": 493, "exp": 0.168, "ci": [0.039, 0.298]},
    "cost_per_trade": 0.339, "median_stop_pct": 0.94,
    # The indicator's two signal types, which are different trades.
    "bounce": {"n": 193, "exp": -0.333, "ci": [-0.533, -0.133]},
    "break": {"n": 300, "exp": -0.067, "ci": [-0.235, 0.101]},
    "long": {"n": 290, "exp": 0.001, "ci": [-0.170, 0.173]},
    "short": {"n": 203, "exp": -0.417, "ci": [-0.608, -0.227]},
    # The parts that stop this being an accident of one window: it is negative
    # in BOTH halves and gets worse without the best symbols, so the sign is
    # not resting on a lucky few. The one positive cut, break-long at +0.173R,
    # has an interval containing zero and is a hypothesis, not a finding.
    "minus_top5": {"n": 445, "exp": -0.255, "ci": [-0.389, -0.122]},
    "early_half": {"n": 246, "exp": -0.230, "ci": [-0.414, -0.047]},
    "late_half": {"n": 247, "exp": -0.112, "ci": [-0.293, 0.069]},
    "break_long": {"n": 171, "exp": 0.173, "ci": [-0.053, 0.399]},
    "window": "2026-08-23, 52 symbols × ~10 days of 15m",
    # One window, one regime. The short side being far worse than the long
    # side is exactly what a bull window produces whether or not the rule is
    # bad, so it is reported and not acted on.
    "caveat": "one window, one regime",
}


# ── 2026-09-13: CAN A MORE PRECISE ENTRY FIX IT? ────────────────────────────
# Asked by the owner: "the signal isn't really precise". Measured before any
# rule changed (the lab is pre-registered in its own docstring), on data this
# repo had never used for zones: 60 Binance USDT perps by volume, 120 days of
# 5m candles, with 15m RESAMPLED from those same bars so the two timeframes
# cannot disagree about a price. 8,410 signals from the live engine at the live
# settings (3R, 6h cooldown, 0.5-6% stop), settled on 5m bars, stop first when
# both touch, first 5m bar after the signal skipped.
#
# Each variant changes only HOW the same signals are entered. Every trade gets
# a twin on the same bar with the side flipped, so `edge` is what the direction
# is worth over a coin — the one number no exit rule can manufacture.
#
#   A  enter at the 15m close (today)
#   B  only when the 5m bar touches ANY strong 5m level (the old tf5)
#   C  only when a strong 5m level overlaps the 15m zone
#   D  wait up to an hour for a 5m rejection candle at the zone, enter on it
#   E  enter at the next 5m open after the ~4 min record latency
#   F  B and C together: the 5m bar touches a 5m level at the SAME price (ships)
#
# RESULT: none of them gives the direction information. Every edge interval
# contains zero, and the 5m rejection trigger is the worst of the five. After
# costs all of them lose 0.36-0.45R a trade, because the stop is the zone edge
# (median 0.85%) and a third of trades are stopped inside the first hour.
#
# The ONE split that held in all four halves is by signal kind: BREAKS were
# worse than their own coin flip in every half, pooled CI clear of zero, and
# they were 62% of what the board showed. They are no longer recorded
# (zones.SIGNAL_KINDS). Bounces were not worse than a coin; they are not proven
# either, and net of costs they still lose.
MEASURED_PRECISION = {
    "date": "2026-09-13",
    "window": "60 Binance USDT perps × 120 days of 5m (15m resampled from the same bars)",
    "method": "same signals, entry varied; each trade vs a flipped-side twin on the same bar; "
              "day-clustered bootstrap; halves = symbols 1/2, time 1/2",
    "variants": {
        "A": {"label_zh": "15m 收盤進場（原本）", "label_en": "enter at the 15m close (before)",
              "n": 8410, "gross": -0.053, "edge": -0.044, "edge_ci": [-0.129, 0.041],
              "net": -0.413, "net_ci": [-0.467, -0.362], "stop_1h_pct": 35},
        "B": {"label_zh": "5m 碰到任一區間才進", "label_en": "5m touches any level",
              "n": 1686, "gross": -0.038, "edge": -0.046, "edge_ci": [-0.193, 0.097],
              "net": -0.408, "net_ci": [-0.500, -0.325], "stop_1h_pct": 40},
        "C": {"label_zh": "5m 區間與 15m 重疊才進", "label_en": "5m level overlaps the 15m zone",
              "n": 3692, "gross": -0.019, "edge": -0.008, "edge_ci": [-0.116, 0.093],
              "net": -0.373, "net_ci": [-0.439, -0.312], "stop_1h_pct": 34},
        "D": {"label_zh": "等 5m 反轉 K 再進", "label_en": "wait for a 5m rejection candle",
              "n": 3436, "gross": -0.050, "edge": -0.081, "edge_ci": [-0.174, 0.016],
              "net": -0.453, "net_ci": [-0.510, -0.388], "stop_1h_pct": 38},
        "E": {"label_zh": "延遲 4 分鐘再進", "label_en": "enter 4 min later (record latency)",
              "n": 7210, "gross": -0.034, "edge": -0.021, "edge_ci": [-0.121, 0.083],
              "net": -0.364, "net_ci": [-0.428, -0.299], "stop_1h_pct": 30},
        "F": {"label_zh": "5m 同價位區間（現在的 5m ✓）", "label_en": "5m level at the same price (today's 5m ✓)",
              "n": 1300, "gross": -0.022, "edge": -0.005, "edge_ci": [-0.165, 0.160],
              "net": -0.409, "net_ci": [-0.500, -0.310], "stop_1h_pct": 42},
    },
    "kinds": {
        "bounce": {"label_zh": "反彈守住", "label_en": "level held",
                   "n": 3221, "gross": -0.023, "edge": 0.069, "edge_ci": [-0.043, 0.181],
                   "net": -0.373, "net_ci": [-0.437, -0.296],
                   "halves": [0.057, 0.079, -0.009, 0.158], "stop_1h_pct": 30},
        "break": {"label_zh": "突破", "label_en": "breakout",
                  "n": 5189, "gross": -0.072, "edge": -0.114, "edge_ci": [-0.221, -0.014],
                  "net": -0.438, "net_ci": [-0.506, -0.370],
                  "halves": [-0.153, -0.078, -0.126, -0.100], "stop_1h_pct": 38},
    },
}


def basis() -> dict:
    """The zone book's own terms. It shares flip's settle logic and its
    concurrency cap, but NOT its stop rule: the stop sits beyond the far side
    of the zone that produced the signal, and a stop distance outside
    MIN/MAX_STOP_PCT means no trade at all rather than an invented one."""
    import zones
    return F.basis({
        "entry": F.S4O.FIRE_ENTRY_ZH,
        "sl": "區間另一側再加緩衝（結構性停損；距離不在 "
              f"{zones.MIN_STOP_PCT * 100:.1f}%–{zones.MAX_STOP_PCT * 100:.1f}% "
              "之間就不進場）",
        "tp": f"訊號價 ± 停損距離 × {zones.TP_R:g}（價位固定；R 從發出價重算）",
        "not_modelled": __import__("trade_costs").funding_note("zone"),
        # Which of the indicator's two signals is recorded, and since when —
        # the lifetime tally before this date holds both kinds.
        "kinds": ("只記錄「反彈守住」；突破訊號自 " + zones.KINDS_SINCE +
                  " 起不記錄（實測方向比擲硬幣還差）")
                 if zones.SIGNAL_KINDS == ("bounce",) else
                 "記錄：" + "、".join({"bounce": "反彈守住", "break": "突破"}[k]
                                    for k in zones.SIGNAL_KINDS),
    })


FRONTIER_TARGETS = (0.5, 1.0, 1.5, 2.0, 3.0)


def target_frontier(store: dict = None) -> dict:
    """WIN RATE IS A SETTING, measured on this book's own settled rows.

    The owner asked (2026-09-23) for a higher win rate. On 1,215 forward trades
    a nearer target moves it 25% → 65% while net stays ≈ −0.3R at every target:
    a coin's frontier ([[zone-side-is-a-coin]]). So the card shows the dial
    instead of turning it — computed LIVE from the kept rows, never a pasted
    study, so it moves with the book.

    Replay: a row's `mfe` is its best move BEFORE the exit (tracking stops at
    the stop or the target), so reaching T counts as T. A bar that touched both
    T and the stop is really a stop, so `wr` is an UPPER bound — stated on the
    card, and it only flatters the nearer targets. Targets above a row's own
    rr are unknowable (tracking ended at its target) and are not replayed.
    Net charges each row its own recorded cost_r (the book's taker model).
    """
    import reality
    store = load() if store is None else store
    rows = [r for r in (store.get("closed") or [])
            if r.get("mfe") is not None and r.get("r_gross") is not None
            and r.get("rr") is not None]
    out = {"n": len(rows), "targets": [], "current_rr": None,
           "since": None, "until": None}
    if not rows:
        return out
    out["current_rr"] = max(r["rr"] for r in rows)
    ts = [r.get("fired_ts") for r in rows if r.get("fired_ts")]
    out["since"], out["until"] = (min(ts), max(ts)) if ts else (None, None)
    day = lambda r: time.strftime("%Y-%m-%d", time.gmtime(r.get("fired_ts") or 0))  # noqa: E731

    def replay(r, t):
        if r["mfe"] >= t:
            return t
        if r.get("outcome") == "sl":
            return -1.0
        return min(r["r_gross"], t)          # expired below T: marked at expiry

    for t in FRONTIER_TARGETS:
        rs = [r for r in rows if r["rr"] >= t]
        if len(rs) < 2:
            continue
        g = [replay(r, t) for r in rs]
        net = [x - (r.get("cost_r") or 0.0) for x, r in zip(g, rs, strict=True)]
        ci = reality.clustered_ci(net, [day(r) for r in rs])
        out["targets"].append({
            "t": t, "n": len(rs),
            "wr": round(sum(1 for x in g if x > 0) / len(g) * 100, 1),
            "net": round(sum(net) / len(net), 3),
            "ci": [round(ci[0], 3), round(ci[1], 3)] if ci else None,
        })
    return out


SEGMENTS = ("trend:with", "trend:against", "tf5:agree", "tf5:no")
SEGMENT_ZH = {"trend:with": "順勢", "trend:against": "逆勢",
              "tf5:agree": "5m 也在區間", "tf5:no": "5m 不在區間"}


def web_view(limit: int = 20) -> dict:
    """The board, with the ZONE's numbers on it.

    flip_outcomes.web_view() attaches MEASURED / MEASURED_OOS / MEASURED_SEQ —
    the FLIP's track record. Passing those through would have put another
    strategy's evidence next to these signals, which is the worst kind of
    wrong: plausible, specific, and about something else.
    """
    store = load()
    v = F.web_view(store, limit)
    for k in ("measured", "measured_oos", "measured_seq"):
        v.pop(k, None)
    v["measured"] = MEASURED
    v["measured_precision"] = MEASURED_PRECISION
    import zones
    v["signal_kinds"] = list(zones.SIGNAL_KINDS)
    v["kinds_since"] = zones.KINDS_SINCE
    # The live record on the replay's own cuts. flip's web_view only knows
    # its blue/ceiling segments; these are the ones THIS book was built to
    # settle, shown beside the replay figure each one is testing.
    tally = store.get("tally") or {}
    for seg in SEGMENTS:
        if tally.get(seg):
            v["stats"][seg] = F.stats(store, seg)
    v["segment_zh"] = {**(v.get("segment_zh") or {}), **SEGMENT_ZH}
    # Same reason as the MEASURED swap above: flip's basis describes flip's
    # stop rule, and these signals do not use it.
    v["basis"] = basis()
    try:
        v["frontier"] = target_frontier()
    except Exception as exc:  # noqa: BLE001 — the dial is context, not the board
        v["frontier"] = {"n": None, "targets": [], "error": str(exc)[:120]}
    return v
