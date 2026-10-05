"""
📲 The phone gets only what has EARNED it — one evidence gate between a book's
alert and the iPhone.

Asked 2026-09-30: 「My phone will just receive the best and high quality
signal」. "Best" here is MEASURED, never chosen.

WHY THE ⭐ PUSHES WERE REMOVED. Until today the phone received each board's ⭐
row: the best cut of an in-sample ladder, picked on the data it was scored on.
An audit of all 13 signal sources that day (each ⭐ checked against its own
forward record) found none with a net-of-cost interval clear of zero, and three
of the five pushed tiers clearly LOSING forward:
    ⭐ 隧道翻多        n=49   −0.603R/trade   95% [−0.917, −0.289]
    ⭐ OI 異常         n=90   −0.98% at 4h    95% [−1.74, −0.22]
    ⭐ 隧道上方爆量    n=23   −3.10% at 24h   interval wholly below zero
    ⭐ 壓力翻支撐      n=259  −0.144R         95% [−0.313, +0.026]
    ⭐ 供需區          n=49   −0.015R         95% [−0.544, +0.514]
A phone that buzzes for measured losers is the opposite of what was asked.

THE RULE. An engine reaches the phone when ITS OWN FORWARD RECORD — alert-time
entry, real candles, net of cost, the same row /performance shows
(forward_record.board) — has
  • at least reality.MIN_N_FOR_VERDICT settled trades, and
  • a 95% interval whose LOWER bound is above zero after the cost a manual
    follower pays that the book did not charge: a phone alert is followed with
    a market order, so a book that records a maker round trip is held to the
    taker one (trade_costs, the model the zone/flip books already use).
The forward record is the one test here with no look-ahead and no survivor
list: every trade in it was published before its outcome existed, and each is
on the tamper-evident ledger. The backtests all fail that bar (S6 is a
survivor list, S7's point-in-time interval spans zero, S9 has no held-out
span), so the backtest earns nothing here.

Nothing is hand-listed. An engine joins the day its record earns it and leaves
the day it stops; each change is pushed ONCE, so a quiet phone means "nothing
has earned it yet", never "broken". On 2026-09-30 no engine passes. The nearest
is S6 美股回檔: n=18 of 30, +4.26%/trade, 95% [+0.75, +7.76] over 7 signal days.

Observation boards (vegas, thrust) take no position, so they can never pass.
The ops alerts (watchdog, autoheal) do not come through here: they report the
system, not the market, and were asked for separately.

WHERE IT HOOKS: alert_ledger.append — the single funnel every book's "alert"
already passes through. So the phone receives exactly the trade the public
record will score, at the moment it is recorded.

👑 THE ONE EXCEPTION — the owner's, 2026-10-03. 「Yes please I wanna have a
ultimate signal on the dashboard」, answered after being told it means letting
S9 onto the phone on its BACKTEST. The Ultimate portfolio (ultimate.py) is
the one combination that passed labs/ultimate_20261003.py; its S9 leg trades
~7 times a year, so the rule above would not admit it for years. Its two legs
(ultimate.LEGS) reach the phone — entries AND exits, because a portfolio is
followed both ways — titled 👑, each message carrying that leg's own forward
standing, and a leg with no verdict says so. It is NOT a verdict: status()
keeps `passing` and `trial` forward-only, so every evidence list (the flip
banner, the weekly report) still says only what the forward record does. The
phone's 📲 menu can switch it off (web_push pref "ultimate").
"""
import atomic_io
import json
import os
import sys
import threading
import time

import trade_costs as TC

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "instance", "phone_gate.json")
_DEFAULT_STATE_FILE = STATE_FILE
# What a follower pays on a market order in and out (trade_costs, per side ×2).
FOLLOWER_RT_PCT = 2 * (TC.TAKER_FEE + TC.SLIPPAGE) * 100
NOTICE_GAP_SEC = 24 * 3600          # one join/leave notice per engine per day
# ON TRIAL (owner, 2026-10-02: 「send the best and high quality signal」). An
# engine with at least TRIAL_MIN_N forward trades whose 95% lower bound is
# ALREADY above zero after the follower's cost — positive so far, just short of
# the 30 a verdict needs. Its alerts reach the phone, labelled 試用中 n/30 with
# the record, so the reader knows it is the best the evidence has, not proven.
TRIAL_MIN_N = 10
_LOCK = threading.Lock()


def _live() -> bool:
    """False under pytest unless a test repointed the state file."""
    return "pytest" not in sys.modules or STATE_FILE != _DEFAULT_STATE_FILE


def _min_n() -> int:
    import reality
    return reality.MIN_N_FOR_VERDICT


def _board() -> dict:
    import forward_record
    return forward_record.board(trade_limit=0)


# ── the judgement ───────────────────────────────────────────────────────────
def follower_extra(engine: dict) -> float:
    """What a market-order follower pays beyond what the book charged.

    Percent books state their cost; R books (zones, flips) already charge the
    taker model per trade, so they owe nothing extra."""
    if engine.get("unit") != "pct":
        return 0.0
    cost = engine.get("cost")
    cost = float(cost) if isinstance(cost, (int, float)) else 0.0
    return round(max(0.0, FOLLOWER_RT_PCT - cost), 6)


def judge(engine: dict) -> dict:
    """{"ok", "zh", "en"} for one forward_record engine row."""
    unit, n = engine.get("unit"), engine.get("n")
    if unit == "horizon":
        return {"ok": False, "zh": "只觀察，沒有進出場", "en": "observation only, no trade"}
    if engine.get("error") or n is None:
        return {"ok": False, "zh": "讀不到紀錄", "en": "record unreadable"}
    need = _min_n()
    ci = engine.get("ci")
    ci_ok = bool(ci) and len(ci) == 2 and all(isinstance(x, (int, float)) for x in ci)
    if n < need:
        if n >= TRIAL_MIN_N and ci_ok and ci[0] - follower_extra(engine) > 0:
            return {"ok": False, "trial": True,
                    "zh": f"試用中 {n}/{need} 筆（扣跟單成本後區間仍高於 0）",
                    "en": f"on trial, {n} of {need} trades (interval above 0 after follower cost)"}
        return {"ok": False, "zh": f"前瞻 {n}/{need} 筆", "en": f"{n} of {need} forward trades"}
    if not ci_ok:
        return {"ok": False, "zh": "沒有信賴區間", "en": "no interval"}
    if ci[1] < 0:
        return {"ok": False, "zh": "前瞻紀錄為負（整個區間低於 0）",
                "en": "forward record is negative (whole interval below 0)"}
    lo = ci[0] - follower_extra(engine)
    if lo <= 0:
        return {"ok": False, "zh": "區間下緣沒有高於 0（扣跟單成本後）",
                "en": "interval's lower bound not above 0 after follower cost"}
    return {"ok": True, "zh": "前瞻紀錄通過", "en": "forward record passes"}


def status(board: dict = None) -> dict:
    """Every engine's standing, the passing keys, and one line each way."""
    board = board if board is not None else _board()
    rows, passing, trial = [], [], []
    for e in board.get("engines") or []:
        j = judge(e)
        rows.append({"key": e.get("key"), "zh": e.get("zh"), "en": e.get("en"),
                     "unit": e.get("unit"), "n": e.get("n"),
                     "per_trade": e.get("per_trade"), "ci": e.get("ci"),
                     "extra": round(follower_extra(e), 4), **{f"why_{k}": j[k] for k in ("zh", "en")},
                     "ok": j["ok"], "trial": bool(j.get("trial"))})
        if j["ok"]:
            passing.append(e.get("key"))
        elif j.get("trial"):
            trial.append(e.get("key"))
    return {"engines": rows, "passing": passing, "trial": trial,
            "ultimate": list(_legs()),
            "summary": _summary(rows, passing, trial)}


def _legs() -> tuple:
    try:
        import ultimate
        return tuple(ultimate.LEGS)
    except Exception:  # noqa: BLE001 — no module, no exception
        return ()


def _summary(rows: list, passing: list, trial: list = None) -> dict:
    trial = trial or []
    tr = [r for r in rows if r["key"] in trial]
    tzh = "；試用中：" + "、".join(f"{r['zh']} {r['n']}/{_min_n()}（每筆 {_num(r['unit'], r['per_trade'])}）" for r in tr) if tr else ""
    ten = "; on trial: " + ", ".join(f"{r['en']} {r['n']}/{_min_n()} ({_num(r['unit'], r['per_trade'])}/trade)" for r in tr) if tr else ""
    if passing:
        names = [r for r in rows if r["key"] in passing]
        return {"zh": "目前送到手機：" + "、".join(r["zh"] for r in names) + tzh,
                "en": "Reaching the phone: " + ", ".join(r["en"] for r in names) + ten}
    if tr:
        return {"zh": "還沒有已證明的策略" + tzh + "（附紀錄送到手機）",
                "en": "No proven strategy yet" + ten + " (sent with its record)"}
    # the nearest: most trades among the trading engines whose interval is
    # already above the line, else most trades among the trading engines
    trading = [r for r in rows if r["unit"] != "horizon" and isinstance(r.get("n"), int)]
    above = [r for r in trading if r.get("ci") and isinstance(r["ci"][0], (int, float))
             and r["ci"][0] - r["extra"] > 0]
    near = max(above or [], key=lambda r: r["n"], default=None)
    zh, en = "目前沒有策略通過，手機只會收到系統異常通知", "No strategy passes yet; the phone gets system alerts only"
    if near:
        zh += f"（最接近：{near['zh']} {near['why_zh']}）"
        en += f" (nearest: {near['en']}, {near['why_en']})"
    return {"zh": zh, "en": en}


# ── the push for one alert ──────────────────────────────────────────────────
def _px(v) -> str:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "—"
    return f"{v:,.6g}" if v >= 1000 else f"{v:.6g}"


def _num(unit: str, v) -> str:
    if not isinstance(v, (int, float)):
        return "—"
    return f"{v:+.3f}R" if unit == "R" else f"{v:+.2f}%"


def _dist(entry, level):
    """Signed % from entry to a level — real numbers from the alert itself."""
    try:
        e, x = float(entry), float(level)
    except (TypeError, ValueError):
        return ""
    return f"（{(x / e - 1) * 100:+.1f}%）" if e > 0 else ""


def texts(book: str, f: dict, row: dict) -> tuple:
    """({"zh": (title, body), "en": (title, body)}, url) for one alert of a
    passing engine. Action first (side and coin), then the plan with the
    stop and target as distances, then the record that earned the push."""
    base = f.get("ticker") or str(f.get("symbol") or "").split("/")[0]
    short = f.get("side") == "short"
    dot = "🔴" if short else "🟢"
    zh_side, en_side = ("做空", "Short") if short else ("做多", "Long")
    name_zh, name_en = row.get("zh") or book, row.get("en") or row.get("zh") or book
    if row["unit"] == "R":
        e = f.get("entry")
        plan_zh = (f"進場 {_px(e)} · 停損 {_px(f.get('sl'))}{_dist(e, f.get('sl'))}"
                   f" · 目標 {_px(f.get('tp'))}{_dist(e, f.get('tp'))}")
        plan_en = (f"Entry {_px(e)} · stop {_px(f.get('sl'))}{_dist(e, f.get('sl')).replace('（', ' (').replace('）', ')')}"
                   f" · target {_px(f.get('tp'))}{_dist(e, f.get('tp')).replace('（', ' (').replace('）', ')')}")
        if isinstance(f.get("rr"), (int, float)):
            plan_zh += f" · {f['rr']:g}R"
            plan_en += f" · {f['rr']:g}R"
    elif isinstance(f.get("due_ts"), (int, float)):          # S5: timed exit, no stop
        due = time.strftime("%m-%d %H:%M", time.localtime(f["due_ts"]))
        plan_zh = f"進場 {_px(f.get('entry'))} · {due} 出場 · 沒有停損"
        plan_en = f"Entry {_px(f.get('entry'))} · exit {due} · no stop"
    else:                                                    # paper books: next close
        plan_zh = f"訊號收盤 {_px(f.get('signal_close'))} · 進場＝下一根日線收盤"
        plan_en = f"Signal close {_px(f.get('signal_close'))} · entry = the next daily close"
    ci = row.get("ci") or [None, None]
    u = row["unit"]
    ev_zh = f"紀錄 {row['n']} 筆 · 平均每筆 {_num(u, row.get('per_trade'))} · 95% [{_num(u, ci[0])}, {_num(u, ci[1])}]"
    ev_en = (f"Record: {row['n']} trades · {_num(u, row.get('per_trade'))} per trade · "
             f"95% [{_num(u, ci[0])}, {_num(u, ci[1])}]")
    url = "/performance" if book == "s6" else f"/coin/{base}"
    return ({"zh": (f"{dot} {zh_side} {base} · {name_zh}", f"{plan_zh}\n{ev_zh}"),
             "en": (f"{dot} {en_side} {base} · {name_en}", f"{plan_en}\n{ev_en}")}, url)


def message(book: str, f: dict, row: dict, lang: str = "zh") -> tuple:
    """(title, body, url) in one language — see texts()."""
    tx, url = texts(book, f, row)
    t, b = tx.get(lang) or tx["zh"]
    return t, b, url


def _offer_now(book: str, fields: dict) -> bool:
    import web_push
    st = status()
    if book in (st.get("ultimate") or ()):
        return _ultimate_now(book, fields, st, exit_=False)
    on_trial = book in (st.get("trial") or [])
    if book not in st["passing"] and not on_trial:
        return False
    row = next(r for r in st["engines"] if r["key"] == book)
    tx, url = texts(book, fields, row)
    if on_trial:
        need = _min_n()
        tx = {"zh": (tx["zh"][0] + "（試用中）",
                     tx["zh"][1] + f" · 還要 {max(0, need - (row.get('n') or 0))} 筆才算證明"),
              "en": (tx["en"][0] + " (on trial)",
                     tx["en"][1] + f" · {max(0, need - (row.get('n') or 0))} more trades to prove")}
    title, body = tx["zh"]
    return web_push.notify_once(f"gate:{fields.get('key') or book}", title, body, url,
                                background=False, texts=tx, kind="trial" if on_trial else "trade")


def offer(book: str, fields: dict, background: bool = True) -> bool:
    """One recorded alert → the phone, only if its engine passes. Never raises."""
    try:
        import web_push
        if not web_push._live() or not web_push.count():
            return False
        if background:
            threading.Thread(target=_offer_now, args=(book, dict(fields)),
                             name="phone-gate", daemon=True).start()
            return True
        return _offer_now(book, fields)
    except Exception as exc:  # noqa: BLE001 — a push never costs a record
        print(f"[phone] offer failed: {exc}")
        return False


def offer_exit(book: str, fields: dict, background: bool = True) -> bool:
    """👑 One recorded EXIT → the phone, for the Ultimate legs only (every
    other book's exits stay off the phone). Never raises."""
    try:
        if book not in _legs():
            return False
        import web_push
        if not web_push._live() or not web_push.count():
            return False
        if background:
            threading.Thread(target=_ultimate_now, args=(book, dict(fields), None, True),
                             name="phone-gate-exit", daemon=True).start()
            return True
        return _ultimate_now(book, fields, None, True)
    except Exception as exc:  # noqa: BLE001 — a push never costs a record
        print(f"[phone] exit offer failed: {exc}")
        return False


_EXIT_EN = (("日均", "close above the 5-day average"), ("天", "held the full 10 sessions"),
            ("日低點", "daily close below the 20-day low"))


def _next_us_close(now: float = None) -> str:
    """The next weekday US close (16:00 New York) in Taipei time, "10/07 04:00".
    Holidays are not known here — the message says it slides if one falls."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    ny = ZoneInfo("America/New_York")
    t = datetime.fromtimestamp(now if now is not None else time.time(), ny)
    day = t.date()
    while True:
        close = datetime(day.year, day.month, day.day, 16, 0, tzinfo=ny)
        if close > t and close.weekday() < 5:
            break
        day += timedelta(days=1)
    return close.astimezone(ZoneInfo("Asia/Taipei")).strftime("%m/%d %H:%M")


def _s9_exit_level(ticker: str):
    """The 20-day-low close that ends an S9 trade, from the sweep's own reading."""
    try:
        import paths
        with open(paths.data("s9_scan_state.json"), encoding="utf-8") as fh:
            for r in (json.load(fh) or {}).get("readings") or []:
                if r.get("base") == ticker:
                    return r.get("low_out")
    except (OSError, ValueError):
        pass
    return None


def ultimate_texts(book: str, f: dict, row: dict, exit_: bool, now: float = None) -> tuple:
    """({"zh": (title, body), "en": (title, body)}, url) for one 👑 leg event.
    The action with its price and time first, then that leg's own standing."""
    import ultimate
    tk = f.get("ticker") or (str(f.get("key") or "").split("|") + ["", ""])[1] or "?"
    leg = "S9" if book == "s9" else "S6"
    ev = ultimate.evidence(row)
    if exit_:
        why = str(f.get("exit_reason") or "")
        why_en = next((en for k, en in _EXIT_EN if k in why), why or "exit rule")
        net = f.get("net_pct")
        res_zh = f" · 這筆 {net:+.2f}%（扣成本）" if isinstance(net, (int, float)) else ""
        res_en = f" · this trade {net:+.2f}% after costs" if isinstance(net, (int, float)) else ""
        when_zh = "還持有的話：現在用現貨賣出" if book == "s9" else "還持有的話：下一個美股開盤賣出"
        when_en = ("still holding? sell the spot now" if book == "s9"
                   else "still holding? sell at the next US open")
        tx = {"zh": (f"👑 賣出 {tk} · 終極組合 {leg}", f"規則已出場：{why or '出場規則'}{res_zh}\n{when_zh}\n{ev['zh']}"),
              "en": (f"👑 Sell {tk} · Ultimate {leg}", f"The rule exited: {why_en}{res_en}\n{when_en}\n{ev['en']}")}
    elif book == "s9":
        px, lo = _px(f.get("signal_close")), _s9_exit_level(tk)
        stop_zh = f"日收盤跌破 20 日低點（目前約 {_px(lo)}）才賣" if lo else "日收盤跌破 20 日低點才賣"
        stop_en = (f"sell on a daily close below the 20-day low (now about {_px(lo)})" if lo
                   else "sell on a daily close below the 20-day low")
        tx = {"zh": (f"👑 買進 {tk} · 終極組合 S9",
                     f"日收盤 {px} 創 55 日新高 · 現在用現貨買、不加槓桿，占組合 {ultimate.S9_EACH:g}% · "
                     f"{stop_zh}\n{ev['zh']}"),
              "en": (f"👑 Buy {tk} · Ultimate S9",
                     f"Daily close {px} made a 55-day high · buy SPOT now, no leverage, "
                     f"{ultimate.S9_EACH:g}% of the portfolio · {stop_en}\n{ev['en']}")}
    else:
        px, at = _px(f.get("signal_close")), _next_us_close(now)
        tx = {"zh": (f"👑 買進 {tk} · 終極組合 S6",
                     f"訊號收盤 {px} · 下一個美股收盤（台北 {at}，遇休市順延）用限價單買，占組合 "
                     f"{ultimate.S6_EACH:g}% · 收盤站上 5 日均或滿 10 個交易日就賣\n{ev['zh']}"),
              "en": (f"👑 Buy {tk} · Ultimate S6",
                     f"Signal close {px} · buy at the next US close ({at} Taipei, later if the market "
                     f"is closed) with a LIMIT order, {ultimate.S6_EACH:g}% of the portfolio · sell on a "
                     f"close above the 5-day average or after 10 sessions\n{ev['en']}")}
    return tx, "/#ultimate-card"


def _ultimate_now(book: str, fields: dict, st: dict = None, exit_: bool = False) -> bool:
    import web_push
    st = st if st is not None else status()
    row = next((r for r in st["engines"] if r.get("key") == book), {})
    tx, url = ultimate_texts(book, fields, row, exit_)
    title, body = tx["zh"]
    return web_push.notify_once(f"{'exit' if exit_ else 'gate'}:{fields.get('key') or book}",
                                title, body, url, background=False, texts=tx, kind="ultimate",
                                pref="ultimate", pref_default=True)


# ── joins and leaves, said once ─────────────────────────────────────────────
def _gate_texts(r: dict, joined: bool) -> dict:
    zh, en = r.get("zh") or "?", r.get("en") or r.get("zh") or "?"
    if joined:
        ci, u = r.get("ci") or [None, None], r.get("unit")
        ev = f"95% [{_num(u, ci[0])}, {_num(u, ci[1])}]"
        return {"zh": (f"✅ {zh} 的訊號開始送到手機",
                       f"前瞻 {r.get('n')} 筆 · 每筆 {_num(u, r.get('per_trade'))} · {ev}，扣掉跟單成本仍高於 0。"),
                "en": (f"✅ {en} now reaches this phone",
                       f"{r.get('n')} forward trades · {_num(u, r.get('per_trade'))} per trade · {ev}, "
                       "above zero after a follower's cost.")}
    return {"zh": (f"⛔ {zh} 停止送到手機", f"前瞻紀錄不再達標：{r.get('why_zh') or '—'}。"),
            "en": (f"⛔ {en} no longer reaches this phone",
                   f"Its forward record no longer passes: {r.get('why_en') or '—'}.")}


def _load() -> dict:
    try:
        with open(STATE_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _save(state: dict) -> None:
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = atomic_io.tmp_path(STATE_FILE)
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    os.replace(tmp, STATE_FILE)


def tick(now_ts: float = None, board: dict = None, send=None) -> list:
    """Called from the S2 sweep. Pushes one notice when an engine joins or
    leaves the phone; the first run only records. Returns the notices sent."""
    if not _live():
        return []
    now_ts = now_ts if now_ts is not None else time.time()
    st = status(board)
    with _LOCK:
        prev = _load()
        # `passing` in the file is what the phone was last TOLD, so a change
        # held back by the gap is announced once the gap has passed, and a
        # flap back inside the gap is never announced at all.
        state = {"passing": st["passing"], "checked": now_ts,
                 "noticed": (prev or {}).get("noticed") or {}}
        out = []
        if prev is not None:
            was, now = set(prev.get("passing") or []), set(st["passing"])
            told = set(was)
            by = {r["key"]: r for r in st["engines"]}
            for key in sorted(now ^ was):
                if now_ts - float(state["noticed"].get(key) or 0) < NOTICE_GAP_SEC:
                    continue
                told ^= {key}
                r = by.get(key) or {"zh": key, "en": key, "why_zh": "", "why_en": "", "unit": "pct"}
                tx = _gate_texts(r, key in now)
                title, body = tx["zh"]
                if send is None:
                    import web_push
                    web_push.send_all(title, body, "/performance", tag=f"wolf-gate-{key}",
                                      texts=tx, kind="gate", topic=f"gate-{key}")
                else:
                    send(title, body)
                state["noticed"][key] = now_ts
                out.append(title)
            state["passing"] = sorted(told)
        _save(state)
    return out
