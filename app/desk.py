"""
🎯 今日作戰室 — one ranked decision list for the whole trading day.

REPLACES 交易紀錄, and the reason it does is worth writing down. That page
replayed the zone/flip log under five rule-sets and printed five negative
expectancies (-0.246R to -0.490R over 3,816 settled trades). Every number on
it was honest and none of it was usable: it answered "what would five robots
have done?", which is not a question anyone has at 09:00, and the answer was
always the same word. A page nobody opens is not a measurement, it is a file.

WHAT THIS ANSWERS INSTEAD, in the order a trading day actually asks it:

    which markets are even open right now          sessions
    what can I do about it this minute             ready
    what is close enough to keep an eye on         watching
    what am I already carrying, and when is it out holding
    what is deliberately NOT here, and why         muted

THE ONLY NEW IDEA HERE IS PUTTING THEM SIDE BY SIDE. Every row comes from a
scan that already ran, and no new rule is invented here.

⚠️ "Fetches nothing" would be the wrong claim, and it was the one written here
first. The crypto half genuinely reads only files and cached readings. The
stock half calls tw_stocks/us_stocks.web_view(), which pull live quotes through
`stocks_data._cached` — a 30s in-process cache shared with /tw, /us and
/stocks. So the desk adds no requests those pages were not already making, but
a cold process does hit the network on the first board(): 1.3s cold, 1ms warm,
measured. Do not restate this as free.

台股, 美股 and 幣圈 have never shared a surface in this project — they run on
three different clocks, three different cost structures and three different
measured edges — and "what should I be doing today" is the one question that
does not respect that split.

────────────────────────────────────────────────────────────────────────────
THE GRADE TRAVELS WITH EVERY ROW, AND IT IS NOT THIS MODULE'S OPINION.

A desk that lists five engines side by side quietly asserts they are peers.
They are not: measured on this project's own data they run from "interval
clear of zero and positive" (S6) to "loses to a random entry day on the same
stock" (台股 回檔/突破). So every row carries its engine's measured verdict,
in the SAME vocabulary reality.py uses everywhere else — the words come from
reality.short_words(), never from a string written here — and the sort puts
better-evidenced rules above worse ones.

Where an engine has a confidence interval, the verdict is derived from it by
reality.tag_from_ci() and can therefore contradict the engine's own
enthusiasm. S5 is the case that matters: its out-of-sample average is +0.203%
but the interval is [-0.288, +0.840], so it grades as 無優勢 here even though
it is the only crypto rule in this repo that measured positive out of sample.
That is the correct read and the code is not allowed to soften it.

Where an engine has NO interval — 台股 and 美股 both report a per-trade number
against a random-day null and no error bar — no tag is invented. The
comparison is printed as the engine states it and `tag` stays None, which the
page renders as 「—」. A fabricated grade on a page built to rank by evidence
would be the worst possible bug to have here.

────────────────────────────────────────────────────────────────────────────
EMPTY IS THE NORMAL STATE, AND IT IS NOT THE SAME AS BLIND.

Five pullback rules across ~250 instruments produce nothing on most days;
that is what waiting for price to come to you looks like. So an empty board
is a legitimate answer and is never padded — a "top 5" filled out with names
8% from their trigger is the one thing a page called 現在可做 must not do.

But an empty list also looks exactly like a dead feed, and this project has
shipped that confusion more than once (fabricated zeros, the 15m cache that
patched price and not volume, the paper books that stopped settling in silence).
So every section reports WHY it is empty: `blind` when a scan holds rows but
has no prices for any of them, `stale` with the age when its readings predate
its own refresh interval, and a plain count when it simply looked and found
nothing. The page prints the difference.
"""
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import reality

TZ = ZoneInfo(os.getenv("TZ_DISPLAY", "Asia/Taipei"))

# How long a fired crypto signal stays "enterable" before it becomes something
# you are simply holding. S5 records its entry at fire, so unlike S6/S7 it has
# no awaiting-entry state to read; this window is what separates the two, and
# it is a display choice, not a rule of the strategy.
FRESH_MIN = float(os.getenv("DESK_FRESH_MIN", "90"))

# How far from its own gate a reading may sit and still be worth watching.
# Past this it is not a near-miss, it is a different trade — the same line
# stock_picks draws with WATCH_MAX_PCT.
RSI_NEAR = float(os.getenv("DESK_RSI_NEAR", "8"))
WATCH_MAX = int(os.getenv("DESK_WATCH_MAX", "6"))

# Readings older than this are shown WITH their age rather than as current.
# A daily rule refreshes once a session, an intraday one every sweep, so they
# cannot share one number.
STALE_H = {"s5": float(os.getenv("DESK_STALE_S5_H", "1.5")),
           "s6": float(os.getenv("DESK_STALE_S6_H", "30")),
           "s7": float(os.getenv("DESK_STALE_S7_H", "30"))}

# Verdict ordering — better evidence sorts first. An engine with no interval
# (None) sits below every graded one and above the measured-negative ones,
# because "not scored" is not the same claim as "scored and lost".
TAG_RANK = {"positive": 0, "probably positive": 1, "no edge": 2,
            "too few": 3, None: 4, "probably negative": 5, "negative": 6}


def _grade(per, lo, hi, n=0, unit="%", note_zh="", note_en="", exact=False):
    """One row's evidence, in reality.py's vocabulary and nobody else's.

    per/lo/hi absent → tag None, which the page renders 「—」. This is the
    branch 台股 and 美股 take: they report a per-trade number against a
    random-day null but no error bar, and a verdict needs an interval.
    """
    tag = reality.tag_from_ci(per, lo, hi, n=n, exact=exact) if lo is not None \
        else None
    zh, en = reality.short_words(tag) if tag else (None, None)
    return {"tag": tag, "zh": zh, "en": en, "per": per, "lo": lo, "hi": hi,
            "n": n or None, "unit": unit,
            "note_zh": note_zh or None, "note_en": note_en or None}


def _fresh(fired_ts, now_ts) -> bool:
    """Still enterable, rather than something you are simply carrying.

    Only S5 needs this. S6 and S7 fill at the NEXT close, so a row with no
    entry recorded IS the actionable state and the book says so exactly. S5
    books its entry at fire and has no such state, so freshness stands in —
    a display choice, not a rule of the strategy. An unstamped row is not
    fresh: a missing timestamp is not evidence of recency.
    """
    age = _age_h(fired_ts, now_ts)
    return age is not None and age * 60 <= FRESH_MIN


def _age_h(ts, now_ts):
    if not ts:
        return None
    return round(max(0.0, (now_ts - float(ts)) / 3600.0), 1)


def _read_state(path: str) -> dict:
    import json
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), path),
                  encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:  # noqa: BLE001 — a missing file is "no readings", not a 500
        return {}


def _book(mod_name: str) -> list:
    try:
        mod = __import__(mod_name)
        return (mod.load() or {}).get("rows") or []
    except Exception:  # noqa: BLE001
        return []


# (market, zh, en, tz, open, close, hours_zh, hours_en). Both languages are
# stored: the session strip is the first thing on the page, and it was the
# first thing to leak 台北/紐約 onto the English surface.
MARKET_HOURS = (
    ("tw", "台股", "TW", "Asia/Taipei", (9, 0), (13, 30),
     "09:00–13:30 台北", "09:00–13:30 Taipei"),
    ("us", "美股", "US", "America/New_York", (9, 30), (16, 0),
     "09:30–16:00 紐約", "09:30–16:00 New York"),
)


# ── sessions ────────────────────────────────────────────────────────────────
def sessions(now_ts: float = None) -> list:
    """Which markets are open, on the clock alone.

    Deliberately no network: stocks_data._in_session is the same helper the
    /stocks board and stock_picks use, so the three cannot disagree about when
    a market is open. The clock cannot see holidays — `blind` on each market's
    own rows is what actually catches those, and it is reported separately.
    """
    now_ts = now_ts if now_ts is not None else time.time()
    out = [{"market": "crypto", "zh": "幣圈", "en": "Crypto", "state": "open",
            "hours_zh": "24 小時", "hours_en": "24h", "always": True}]
    try:
        import stocks_data
        for market, zh, en, tz, o, c, hz, he in MARKET_HOURS:
            out.append({"market": market, "zh": zh, "en": en,
                        "hours_zh": hz, "hours_en": he,
                        "state": "open" if stocks_data._in_session(tz, o, c)
                                 else "closed"})
    except Exception:  # noqa: BLE001 — a session we cannot read is stated as unknown
        for market, zh, en, _tz, _o, _c, hz, he in MARKET_HOURS:
            out.append({"market": market, "zh": zh, "en": en,
                        "hours_zh": hz, "hours_en": he, "state": None})
    return out


# ── crypto: S5 順勢回檔 (15m) and S7 大幣波段 (daily) ───────────────────────
def _crypto(engine: str, ev: dict, now_ts: float) -> dict:
    """One crypto engine's ready / watching / holding, from its own book and
    its own cached readings. No network at all — the sweep already paid for
    every number here, which is what makes the readings worth storing."""
    if engine == "s5":
        import strategy5 as S
        book, state = _book("strategy5_outcomes"), _read_state("s5_scan_state.json")
        gate_zh = f"RSI{S.RSI_LEN} < {S.RSI_MAX:g} 且站上 EMA{S.EMA_TREND}"
        gate_en = (f"RSI{S.RSI_LEN} < {S.RSI_MAX:g} and above the "
                   f"EMA{S.EMA_TREND}")
        exit_zh = f"{S.HOLD_BARS // 4} 小時後平倉（無停損）"
        exit_en = f"flat after {S.HOLD_BARS // 4}h (no stop)"
        name_zh, name_en, rsi_max = "順勢回檔", "Trend Pullback", S.RSI_MAX
        idkey, tf = "base", S.TIMEFRAME
    else:
        import strategy7 as S
        book, state = _book("strategy7_outcomes"), _read_state("s7_scan_state.json")
        gate_zh = f"RSI({S.RSI_LEN}) < {S.RSI_MAX:g} 且站上 {S.SMA_TREND} 日均"
        gate_en = (f"RSI({S.RSI_LEN}) < {S.RSI_MAX:g} and above the "
                   f"{S.SMA_TREND}-day SMA")
        exit_zh = f"收盤站上 {S.SMA_EXIT} 日均，最多 {S.MAX_HOLD_DAYS} 天"
        exit_en = (f"close above the {S.SMA_EXIT}-day SMA, "
                   f"{S.MAX_HOLD_DAYS} days max")
        name_zh, name_en, rsi_max = "大幣波段", "Large-cap Swing", S.RSI_MAX
        idkey, tf = "ticker", "1d"

    ready, holding = [], []
    for r in book:
        if r.get("exit_price") is not None:
            continue
        who = r.get(idkey) or r.get("base") or r.get("ticker")
        row = {"engine": engine.upper(), "name_zh": name_zh, "name_en": name_en,
               "market": "crypto", "id": who, "side": r.get("side") or "long",
               "price": r.get("entry"), "entry": r.get("entry"),
               "rsi": r.get("rsi"), "above_pct": r.get("above_pct"),
               "tf": tf, "gate_zh": gate_zh, "gate_en": gate_en,
               "exit_zh": exit_zh, "exit_en": exit_en,
               "fired_ts": r.get("fired_ts"), "evidence": ev}
        # S6/S7 fill at the NEXT close, so a row with no entry yet is an order
        # still to place — the one genuinely actionable state a daily rule has.
        # S5 books its entry at fire and has no such state, so freshness is
        # what separates "just fired" from "carrying it".
        if r.get("entry") is None:
            row["stage"] = "awaiting_entry"
            ready.append(row)
        elif engine == "s5" and _fresh(r.get("fired_ts"), now_ts):
            row["stage"] = "fresh"
            ready.append(row)
        else:
            row["stage"] = "held"
            row["due_ts"] = r.get("due_ts")
            holding.append(row)

    held_ids = {r["id"] for r in ready + holding}
    watching, reads = [], state.get("readings") or []
    for d in reads:
        who = d.get(idkey) or d.get("base") or d.get("ticker")
        if not who or who in held_ids or d.get("qualifies"):
            continue
        rsi, above = d.get("rsi"), d.get("above_pct")
        # Both halves of the gate have to be reported, because failing the
        # trend half is a different situation from being 2 RSI points away and
        # a single "distance" number cannot say which. None stays None: a
        # reading we do not have is not a reading of zero.
        if rsi is None or above is None:
            continue
        if above <= 0:                      # below its own trend — not a near-miss
            continue
        gap = round(rsi - rsi_max, 1)
        if gap > RSI_NEAR:
            continue
        watching.append({
            "engine": engine.upper(), "name_zh": name_zh, "name_en": name_en,
            "market": "crypto", "id": who, "side": "long", "stage": "watching",
            "price": d.get("close"), "rsi": rsi, "above_pct": above,
            "gap": gap, "tf": tf, "gate_zh": gate_zh, "gate_en": gate_en,
            "exit_zh": exit_zh, "exit_en": exit_en, "evidence": ev,
            "need_zh": f"RSI 還要再跌 {gap:.1f}",
            "need_en": f"needs {gap:.1f} more RSI",
        })
    watching.sort(key=lambda r: r["gap"])
    return {"ready": ready, "watching": watching, "holding": holding,
            "scanned": len(reads), "readings_ts": state.get("readings_ts"),
            "stale_h": STALE_H.get(engine)}


# ── 美股 S6 回檔 RSI(2) ─────────────────────────────────────────────────────
def _s6(ev: dict, now_ts: float) -> dict:
    import strategy6 as S6
    book, state = _book("strategy6_outcomes"), _read_state("s6_scan_state.json")
    gate_zh = f"RSI({S6.RSI_LEN}) < {S6.RSI_MAX:g} 且站上 {S6.SMA_TREND} 日均"
    gate_en = (f"RSI({S6.RSI_LEN}) < {S6.RSI_MAX:g} and above the "
               f"{S6.SMA_TREND}-day SMA")
    exit_zh = f"收盤站上 {S6.SMA_EXIT} 日均，最多 {S6.MAX_HOLD_DAYS} 天"
    exit_en = (f"close above the {S6.SMA_EXIT}-day SMA, "
               f"{S6.MAX_HOLD_DAYS} days max")
    base = {"engine": "S6", "name_zh": "美股回檔", "name_en": "US Pullback",
            "market": "us", "tf": "1d", "gate_zh": gate_zh, "gate_en": gate_en,
            "exit_zh": exit_zh, "exit_en": exit_en, "evidence": ev}
    ready, holding = [], []
    for r in book:
        if r.get("exit_price") is not None:
            continue
        row = {**base, "id": r.get("ticker"), "side": r.get("side") or "long",
               "price": r.get("entry") or r.get("signal_close"),
               "entry": r.get("entry"), "rsi": r.get("rsi"),
               "above_pct": r.get("above_pct"), "fired_ts": r.get("fired_ts")}
        if r.get("entry") is None:
            row["stage"] = "awaiting_entry"
            ready.append(row)
        else:
            row["stage"] = "held"
            holding.append(row)
    held_ids = {r["id"] for r in ready + holding}
    watching, reads = [], state.get("readings") or []
    for d in reads:
        who = d.get("ticker")
        rsi, above = d.get("rsi"), d.get("above_pct")
        if not who or who in held_ids or d.get("qualifies"):
            continue
        if rsi is None or above is None or above <= 0:
            continue
        gap = round(rsi - S6.RSI_MAX, 1)
        if gap > RSI_NEAR:
            continue
        watching.append({**base, "id": who, "side": "long", "stage": "watching",
                         "price": d.get("close"), "rsi": rsi,
                         "above_pct": above, "gap": gap,
                         "need_zh": f"RSI 還要再跌 {gap:.1f}",
                         "need_en": f"needs {gap:.1f} more RSI"})
    watching.sort(key=lambda r: r["gap"])
    return {"ready": ready, "watching": watching, "holding": holding,
            "scanned": len(reads), "readings_ts": state.get("readings_ts"),
            "stale_h": STALE_H["s6"]}


# ── 台股 / 美股 pullback scans, via the ranking stock_picks already does ────
def _stocks(now_ts: float) -> dict:
    """台股 and 美股 rows, reusing stock_picks' ready/watching split.

    NOT re-ranked here. stock_picks defines "actionable" as price still inside
    the entry band the scan itself measured, and a second opinion about that
    on this page would be a second copy of a rule — the drift this project
    keeps paying for. What is added is the grade, and for 台股 that grade is
    the reason the rows sit at the bottom of the board.

    THIS IS THE HALF THAT TOUCHES THE NETWORK. web_view() reads live quotes
    via stocks_data._cached (30s TTL, background refresh, shared with /tw and
    /us), so it costs nothing extra while those pages are open and costs one
    fetch on a cold process.
    """
    out = {"tw": {"ready": [], "watching": [], "holding": []},
           "us": {"ready": [], "watching": [], "holding": []}}
    try:
        import stock_picks
        picks = stock_picks.picks()
    except Exception as exc:  # noqa: BLE001 — stocks down must not blank crypto
        for m in out:
            out[m]["error"] = str(exc)[:120]
        return out

    ev = {"tw": _tw_grade(), "us": _us_grade()}
    for market in ("tw", "us"):
        p = picks.get(market) or {}
        name_zh = "台股回檔" if market == "tw" else "美股回檔 RSI14"
        name_en = "TW Pullback" if market == "tw" else "US Pullback RSI14"
        for tier in ("ready", "watching"):
            for r in p.get(tier) or ():
                out[market][tier].append({
                    "engine": "TW" if market == "tw" else "US",
                    "name_zh": name_zh, "name_en": name_en, "market": market,
                    # `code` for both markets — stock_picks._row names a 台股
                    # code and a US ticker with the same key on purpose.
                    "id": r.get("code"), "label": r.get("name"),
                    "side": "long",
                    "stage": "ready" if tier == "ready" else "watching",
                    "price": r.get("price"), "entry": r.get("ref"),
                    # Already formatted by the scan that owns the decimals —
                    # 台股 prices are 2dp and US are not, and re-deriving that
                    # here would put a second rounding rule in the codebase.
                    "sl_s": r.get("sl_s"), "tp_s": r.get("tp_s"),
                    "price_s": r.get("price_s"), "entry_s": r.get("ref_s"),
                    "risk_pct": r.get("risk_now"), "rr": r.get("rr_now"),
                    "dist_pct": r.get("dist_pct"),
                    "held_days": r.get("days") or r.get("age_days"),
                    # NOT r["why"] / r["verdict"] — both are Chinese prose and
                    # they reached the English page verbatim, where the phrase
                    # table then half-translated 第 21 天 into "#21 天". The
                    # numbers behind them are already on this row, so the
                    # sentence is rebuilt in whichever language is showing.
                    "gate_zh": p.get("rule"), "gate_en": p.get("rule"),
                    "evidence": ev[market],
                })
        out[market].update({
            "open_count": p.get("open_count"), "blind": p.get("blind"),
            "priced": p.get("priced"), "market_state": p.get("market_state"),
            "regime_ok": p.get("regime_ok"),
            "regime_why": p.get("regime_why"), "error": p.get("error"),
            # The stock scans hold no cached readings — web_view() recomputes
            # on every call — so they have no readings_ts of their own. Left
            # unset, _why_empty read that absence as "has not swept yet" and
            # printed it under a list that was showing five 台股 rows at the
            # time. What they DO have is a count of tracked setups, which is
            # the same fact the crypto engines report as `scanned`.
            "scanned": p.get("open_count") or 0,
            "readings_ts": now_ts,
        })
    return out


def _armed() -> dict:
    """{engine: is its executor actually allowed to place an order}.

    Asked of each exec module rather than read from a config literal here: the
    gate is a conjunction (the master LIVE_TRADING switch AND the per-engine
    one AND whatever else that module checks), and a second copy of it in this
    file would be a second opinion about whether real money is involved. An
    engine whose module will not import is reported as NOT armed — the safe
    direction for a label that says "this is a real position".
    """
    out = {}
    for engine, mod in (("s5", "strategy5_exec"), ("s6", "strategy6_exec"),
                        ("s7", "strategy7_exec")):
        try:
            import importlib
            out[engine] = bool(importlib.import_module(mod).enabled())
        except Exception:  # noqa: BLE001 — unknown is not armed
            out[engine] = False
    return out


def _tw_grade() -> dict:
    """台股's own null study, read from tw_stocks.NULL_STUDY.

    This is the row that justifies grading at all. The 回檔 rule returns
    +2.257%/trade, which reads as a fine number until it is put beside the
    +2.649% a RANDOM entry day in the same stock returned over the same span:
    the setup is -0.393% against the calendar. No interval was computed, so no
    tag is manufactured — the two numbers are printed and the reader can see
    which is bigger.
    """
    try:
        import tw_stocks
        s = tw_stocks.NULL_STUDY
        p = s["pullback"]
        return _grade(
            p["edge"], None, None, n=p["n"],
            note_zh=(f"每筆 {p['per']:+.2f}%，同期隨機日進場 {p['null']:+.2f}%"
                     f" → 淨 {p['edge']:+.2f}%（n={p['n']}）。"
                     f"有證據的是 TAIEX 大盤濾網（值 {s['regime_worth']:+.2f}%），"
                     f"不是挑哪一檔。"),
            note_en=(f"{p['per']:+.2f}%/trade vs {p['null']:+.2f}% for a random "
                     f"entry day in the same stock → {p['edge']:+.2f}% net "
                     f"(n={p['n']}). What has evidence is the TAIEX regime "
                     f"filter ({s['regime_worth']:+.2f}%), not the stock pick."))
    except Exception:  # noqa: BLE001
        return _grade(None, None, None)


def _us_grade() -> dict:
    """美股 RSI14's edge string, quoted from us_stocks.web_view() rather than
    restated — it is already net of the random-day baseline."""
    try:
        import us_stocks
        note = (us_stocks.web_view() or {}).get("edge")
    except Exception:  # noqa: BLE001
        note = None
    return _grade(None, None, None, note_zh=note, note_en=note)


# Which fields of each engine's `measured` dict are its headline and interval.
# The dicts themselves live beside the strategies they describe and are passed
# IN — this module never keeps a second copy of a measured number, which is the
# specific failure that put S7 on one page at +2.320% and on another at
# +3.097% on the same day.
EVIDENCE_KEYS = {
    # engine: (per, lo, hi, n, unit, exact)
    "s5": ("oos", "ci_lo", "ci_hi", "oos_n", "%", False),
    "s6": ("bybit", "b_lo", "b_hi", "bybit_n", "%", True),
    "s7": ("per", "ci_lo", "ci_hi", "n", "%", True),
}

NOTES = {
    "s5": ("樣本內 +{in_sample:.3f}%、樣本外 +{oos:.3f}%，但區間跨過零。",
           "In-sample +{in_sample:.3f}%, out-of-sample +{oos:.3f}%, "
           "but the interval crosses zero."),
    "s6": ("{years_pos}/{years} 年為正，勝率 {wr}%，平均持有 {hold} 天。",
           "{years_pos} of {years} years positive, {wr}% win rate, "
           "{hold} days average hold."),
    "s7": ("中位數 {median:+.2f}%，勝率 {wr}%，最差一筆 {worst:+.0f}%。",
           "Median trade {median:+.2f}%, {wr}% win rate, "
           "worst single trade {worst:+.0f}%."),
}


def grade_for(engine: str, measured: dict) -> dict:
    """An engine's verdict, derived from ITS OWN interval by reality.py.

    Deliberately capable of contradicting the engine. S5's docstring calls it
    the only crypto rule that measured positive out of sample, and that is
    true; its interval is [-0.288, +0.840] and this returns 無優勢. Both are
    facts and the interval is the one that decides.
    """
    keys = EVIDENCE_KEYS.get(engine)
    if not keys or not measured:
        return _grade(None, None, None)
    per_k, lo_k, hi_k, n_k, unit, exact = keys
    zh, en = NOTES.get(engine, ("", ""))
    try:
        zh, en = zh.format(**measured), en.format(**measured)
    except Exception:  # noqa: BLE001 — a missing key drops the note, not the grade
        zh = en = ""
    return _grade(measured.get(per_k), measured.get(lo_k), measured.get(hi_k),
                  n=measured.get(n_k) or 0, unit=unit,
                  note_zh=zh, note_en=en, exact=exact)


# Engines that run here and are deliberately NOT on the board, each with the
# measurement that took it off. Printed on the page, because an absence with no
# reason attached reads as an oversight — and because these are the detectors
# whose panels the reader sees everywhere else.
MUTED = (
    ("zones", "支撐/壓力區", "Zones",
     "十萬筆等級的訊號量測下來，方向本身零資訊；實盤期望值為負。",
     "Measured over ten thousand signals: the direction itself carries zero "
     "information. Live expectancy is negative."),
    ("flips", "支撐翻壓力", "Flips",
     "對照自己的 null 之後與零無法區分。",
     "Indistinguishable from zero once measured against its own null."),
    ("thrust", "隧道上方爆量", "Vol Thrust",
     "正反兩個方向都測過，都是負的。",
     "Measured negative in both directions."),
    ("vegas", "隧道翻多", "Vegas Tunnel",
     "改用每小時計分後轉負 —— 訊號是成群出現的。",
     "Turns negative once scored per hour: the signals cluster."),
    ("s1", "S1 七燈", "S1 Seven Lights",
     "走勢外推驗證多數分段為負，每筆期望值為負。",
     "Most walk-forward folds negative, and negative per trade."),
    ("s2", "S2 儀表", "S2 Meter",
     "優勢是真的，但比它自己的交易成本小了好幾倍。",
     "The edge is real and several times smaller than its own trading costs."),
    ("s8", "三線動能", "S8 Momentum",
     "回測為負，只做紙上紀錄。",
     "Backtested negative; recorded on paper only."),
)

# ⚠️ NO DECIMALS IN THE NOTES ABOVE, and that is enforced by a test.
#
# Each of these engines has a panel of its own that reads its live book, and
# every precise figure belongs there. A per-trade number retyped into this
# tuple is a second copy that goes stale silently — the S2 ⭐ figures sat 2.5x
# out for weeks that way, and the S7 headline 33% out for two days. What is
# stated here is the DIRECTION of a completed measurement, which does not
# drift; the magnitude is one click away and always current.


def _sort_key(r: dict) -> tuple:
    """Better evidence first, then the ones you can act on soonest.

    Grade leads deliberately. The alternative — sorting by how close a setup
    is to firing — puts the rule that loses to a coin flip above the rule with
    an interval clear of zero whenever the bad one happens to be closer, which
    is the exact mistake this page exists to stop making.
    """
    g = (r.get("evidence") or {}).get("tag")
    return (TAG_RANK.get(g, TAG_RANK[None]),
            0 if r.get("stage") in ("awaiting_entry", "ready", "fresh") else 1,
            r.get("gap") if r.get("gap") is not None else
            (abs(r["dist_pct"]) if r.get("dist_pct") is not None else 99.0),
            str(r.get("id") or ""))


def _why_empty(part: dict, now_ts: float) -> dict:
    """"Nothing fired" vs "we cannot see" vs "these numbers are old".

    Three states that all render as an empty list and only one of which means
    the market is quiet. Every board in this project that skipped this
    distinction eventually reported a dead feed as a calm day.
    """
    age = _age_h(part.get("readings_ts"), now_ts)
    stale = part.get("stale_h")
    return {"scanned": part.get("scanned") or 0,
            "age_h": age,
            "stale": bool(age is not None and stale and age > stale),
            "blind": bool(part.get("blind")),
            "never": part.get("readings_ts") is None,
            "error": part.get("error")}


def board(evidence: dict = None, now_ts: float = None) -> dict:
    """The whole desk. The crypto half reads files only; the stock half goes
    through stocks_data's shared 30s quote cache — see the module docstring.

    `evidence` is {engine: measured_dict} supplied by the caller, so the grades
    on this page and the figures on /strategies are literally the same objects.
    Passing nothing is allowed and grades everything 「—」 — a page with no
    verdicts is honest; a page with invented ones is not.
    """
    now_ts = now_ts if now_ts is not None else time.time()
    evidence = evidence or {}
    now = datetime.fromtimestamp(now_ts, TZ)
    parts, ready, watching, holding = {}, [], [], []

    armed = _armed()
    for engine, fn in (("s5", lambda e: _crypto("s5", e, now_ts)),
                       ("s7", lambda e: _crypto("s7", e, now_ts)),
                       ("s6", lambda e: _s6(e, now_ts))):
        try:
            p = fn(grade_for(engine, evidence.get(engine)))
        except Exception as exc:  # noqa: BLE001 — one engine never blanks the rest
            p = {"ready": [], "watching": [], "holding": [],
                 "error": str(exc)[:120]}
        parts[engine] = p
        # ⚠️ IS THIS A POSITION, OR A PAPER ROW? Every engine here is disarmed
        # (LIVE_TRADING=false and S5/S6/S7_LIVE=false), so nothing in `holding`
        # is something the owner is carrying — they are the dry-run books, which
        # is the deliverable by decision, not an accident. The page said
        # 📌 手上 / "Holding" over 28 of them and offered 「目前沒有部位。」 /
        # "No open positions." as the empty state, which fixes the reading of
        # the non-empty state as real money. The row now says which it is.
        ready += p["ready"]
        watching += p["watching"]
        holding += p["holding"]

    try:
        st = _stocks(now_ts)
    except Exception as exc:  # noqa: BLE001
        st = {"tw": {"error": str(exc)[:120]}, "us": {"error": str(exc)[:120]}}
    for market in ("tw", "us"):
        p = st.get(market) or {}
        parts[market] = p
        ready += p.get("ready") or []
        watching += p.get("watching") or []
        holding += p.get("holding") or []

    # Stamped HERE, after every source has contributed, rather than inside the
    # crypto loop — the TW and US setups join `ready` and `holding` further
    # down and were skipping the stamp entirely, which left them `undefined`:
    # the one value that renders as neither "real" nor "paper".
    #
    # The default is NOT armed. The TW/US scans have no executor module at all,
    # so there is nothing to ask and nothing that could place an order; an
    # engine whose gate cannot be read is reported the same way, because the
    # safe direction for a label that says "this is a real position" is to not
    # say it.
    for row in ready + holding:
        row["live"] = bool(armed.get(str(row.get("engine", "")).lower()))

    ready.sort(key=_sort_key)
    watching.sort(key=_sort_key)
    holding.sort(key=_sort_key)

    return {
        "ts": now_ts,
        "date": now.strftime("%Y-%m-%d"),
        "weekday_zh": "週" + "一二三四五六日"[now.weekday()],
        "weekday_en": now.strftime("%a"),
        "clock": now.strftime("%H:%M"),
        "tz": str(TZ),
        "sessions": sessions(now_ts),
        "ready": ready,
        # Capped, and the cap is REPORTED — a silently truncated watch list
        # reads as "that is everything near a trigger" when it is not.
        "watching": watching[:WATCH_MAX],
        "watching_total": len(watching),
        "holding": holding,
        "why": {k: _why_empty(v, now_ts) for k, v in parts.items()},
        "muted": [{"key": k, "zh": zh, "en": en, "note_zh": nz, "note_en": ne}
                  for k, zh, en, nz, ne in MUTED],
        "graded": bool(evidence),
    }
