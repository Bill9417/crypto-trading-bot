"""
👑 終極組合 — the Ultimate portfolio: 50% S9 (BTC/ETH trend) + 50% S6 (US dips).

Owner, 2026-10-03: 「combine all strategy and indicator … find a ultimate
signal that must can earn money」, then 「Yes please I wanna have a ultimate
signal on the dashboard」 — after being told it means letting S9 onto the
phone on its backtest. labs/ultimate_20261003.py tested four pre-registered
combinations; ONE passed (H3):

    half the money  S9  BTC + ETH SPOT, 1x: in on a daily close above the
                        prior 55-day high, out on a close below the 20-day low
    half the money  S6  US stocks: close above the 200-day and RSI(2) < 10 →
                        buy at the next close (limit order), sell on the first
                        close above the 5-day average or after 10 sessions;
                        10 slots of 5% each, first come
    reset to 50/50 on the 1st of each month

Stacking every indicator into one score failed again (H4), and so did gating
S7 by BTC's trend (H1). What works is two INDEPENDENT edges that lose at
different times (monthly correlation +0.08).

This module is the card's and the phone's one view of it. Both legs' state is
READ from their own engines (watch_setups.s9_block, the S6 book and sweep) —
nothing is re-computed here, so the card cannot disagree with them. The lab
number is dated and stays a backtest: S9 was chosen on the same history, most
of the CAGR is 2019-21, and 2025/26 made +5% / +6%. Each leg's FORWARD record
is printed beside it — the only number that can still prove or disprove it.
"""
import json
import time

import paths

LEGS = ("s9", "s6")
APPROVED = {"date": "2026-10-03", "by": "owner",
            "zh": "業主核准（回測證據）", "en": "owner-approved (backtest evidence)"}

# The lab's RESULTS block, copied once and pinned by a test against the file.
MEASURED = {
    "measured": "2026-10-03", "lab": "labs/ultimate_20261003.py",
    "window": "2018-03 → 2026-10",
    "cagr": 21.3, "mdd": -22.5, "sharpe": 1.07, "x": 5.25,
    "years_up": 7, "years": 9,
    "by_year": {"2018": -14, "2019": 36, "2020": 81, "2021": 53, "2022": -14,
                "2023": 25, "2024": 35, "2025": 5, "2026": 6},
    "halves": [28.8, 14.3], "corr": 0.08, "double_cost_cagr": 19.4,
    "legs": {"s9": {"cagr": 36.3, "mdd": -37.4, "sharpe": 1.05},
             "s6": {"cagr": 4.5, "mdd": -14.8}},
}

S9_EACH = 25.0                 # % of the portfolio per coin while long (half, split 50/50)
S6_SLOTS = 10
S6_EACH = 50.0 / S6_SLOTS      # 5% per stock


def _read(name: str) -> dict:
    try:
        with open(paths.data(name), encoding="utf-8") as f:
            return json.load(f) or {}
    except (OSError, ValueError):
        return {}


def evidence(row: dict) -> dict:
    """A leg's standing in words, from phone_gate's judgement of its FORWARD
    record — the same row the gate pushes with. Never a verdict it lacks."""
    row = row or {}
    n, u = row.get("n") or 0, row.get("unit")
    per = row.get("per_trade")
    per_txt = (f"{per:+.2f}%" if u == "pct" else f"{per:+.2f}R") if isinstance(per, (int, float)) else "—"
    if row.get("ok"):
        return {"tag": "proven", "zh": f"前瞻紀錄通過：{n} 筆 · 每筆 {per_txt}",
                "en": f"forward record passes: {n} trades · {per_txt} per trade"}
    if row.get("trial"):
        try:
            import reality
            more = max(0, int(reality.MIN_N_FOR_VERDICT) - int(n))
        except Exception:  # noqa: BLE001
            more = None
        tail_zh = f" · 還要 {more} 筆才算證明" if more else ""
        tail_en = f" · {more} more trades to prove" if more else ""
        return {"tag": "trial", "zh": f"試用中：前瞻 {n} 筆 · 每筆 {per_txt}（區間仍高於 0）{tail_zh}",
                "en": f"on trial: {n} forward trades · {per_txt} per trade (interval above 0){tail_en}"}
    return {"tag": "approved",
            "zh": f"前瞻 {n} 筆，還沒有結論 · 加入是根據回測（{APPROVED['date']} 業主核准）",
            "en": f"{n} forward trades, no verdict yet · included on the backtest "
                  f"({APPROVED['date']}, owner-approved)"}


def _gate_rows() -> dict:
    try:
        import phone_gate
        return {r["key"]: r for r in phone_gate.status()["engines"] if r.get("key") in LEGS}
    except Exception as exc:  # noqa: BLE001 — unknown, said as unknown
        print(f"[ultimate] gate read failed: {exc}")
        return {}


def s9_leg(prices: dict) -> dict:
    import watch_setups
    blk = watch_setups.s9_block(prices or {})
    coins = []
    for c in blk.get("coins") or []:
        coins.append({k: c.get(k) for k in ("base", "long", "since_ts", "signal_close", "high_in",
                                            "low_out", "close", "live", "px_live", "pnl_pct",
                                            "to_entry_pct", "to_exit_pct")}
                     | {"weight": S9_EACH if c.get("long") else 0.0})
    return {"coins": coins, "readings_ts": blk.get("readings_ts")}


def s6_leg() -> dict:
    book = _read("s6_outcomes.json")
    state = _read("s6_scan_state.json")
    reads = {r.get("ticker"): r for r in state.get("readings") or [] if r.get("ticker")}
    rows = book.get("rows") or []
    live = [r for r in rows if r.get("exit_price") is None]
    # The lab's book: 10 slots, first come — ties by name, no hindsight.
    live.sort(key=lambda r: (float(r.get("fired_ts") or 0), str(r.get("ticker"))))
    held, waiting = [], []
    for n, r in enumerate(live):
        rd = reads.get(r.get("ticker")) or {}
        last = rd.get("close")
        item = {"ticker": r.get("ticker"), "signal_close": r.get("signal_close"),
                "fired_ts": r.get("fired_ts"), "entry": r.get("entry"),
                "entry_ts": r.get("entry_ts"), "rsi": r.get("rsi"),
                "last_close": last, "exit_above": rd.get("exit_above"),
                "in_portfolio": n < S6_SLOTS,
                "move_pct": (round((last / r["entry"] - 1) * 100, 2)
                             if isinstance(last, (int, float)) and r.get("entry") else None)}
        (held if r.get("entry") is not None else waiting).append(item)
    closed = sorted((r for r in rows if r.get("exit_price") is not None),
                    key=lambda r: float(r.get("exit_ts") or 0))[-5:]
    return {"held": held, "waiting": waiting,
            "recent": [{k: r.get(k) for k in ("ticker", "entry", "exit_price", "exit_ts",
                                               "exit_reason", "held_days", "net_pct")}
                       for r in reversed(closed)],
            "readings_ts": state.get("readings_ts"), "last_day": state.get("last_day")}


def view(prices: dict = None) -> dict:
    """Everything the 👑 card shows, from the engines' own state."""
    gate = _gate_rows()
    s9 = s9_leg(prices or {})
    s6 = s6_leg()
    s9_w = sum(c["weight"] for c in s9["coins"])
    s6_w = S6_EACH * sum(1 for h in s6["held"] if h["in_portfolio"])
    return {
        "measured": MEASURED, "approved": APPROVED,
        "legs": {"s9": s9 | {"evidence": evidence(gate.get("s9"))},
                 "s6": s6 | {"evidence": evidence(gate.get("s6"))}},
        "allocation": {"s9": s9_w, "s6": s6_w, "cash": round(100.0 - s9_w - s6_w, 2),
                       "s6_waiting": sum(1 for w in s6["waiting"] if w["in_portfolio"])},
        "rules": {"s9_each": S9_EACH, "s6_slots": S6_SLOTS, "s6_each": S6_EACH},
        "ts": time.time(),
    }
