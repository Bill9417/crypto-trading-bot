"""
📊 每週證據報告 — every Sunday, what the forward record says and what CHANGED.

Asked for 2026-09-29 (idea 7). The numbers already exist: forward_record.board()
is the /performance page's own source — each engine's forward count, per-trade
result, interval and verdict word (reality.tag_from_ci). Nothing here computes
a statistic a second way; a weekly message that disagreed with the page would
be worse than no message.

What this adds is the DIFFERENCE. The lifetime number moves slowly and reads
the same week after week; the useful facts are "S6 added 3 trades", "S5's
verdict moved from no edge to likely negative", "nothing new settled on S9".
So each run stores a snapshot and the next one reports against it.

The ledger fingerprint rides along (alert_ledger), so a reader holding this
message can check later that the record was not rewritten.

Channel: the owner's private chat unless WEEKLY_EVIDENCE_CHANNEL says
otherwise (e.g. "signals" to post it in the group). It carries no balance,
size or account figure — only the paper books' results — so either is safe.
"""
import atomic_io
import json
import os
import time
from datetime import datetime, timedelta, timezone

import telegram_utils

STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "weekly_evidence.json")
TZ = timezone(timedelta(hours=8))                       # 台北
SEND_WEEKDAY = 6                                        # Sunday
SEND_HOUR = int(os.getenv("WEEKLY_EVIDENCE_HOUR", "20"))
CHANNEL = os.getenv("WEEKLY_EVIDENCE_CHANNEL", "private")


def _load() -> dict:
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f) or {}
    except (OSError, ValueError):
        return {}


def _save(state: dict) -> None:
    tmp = atomic_io.tmp_path(STATE_FILE)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False)
    os.replace(tmp, STATE_FILE)


def week_key(now: datetime) -> str:
    y, w, _ = now.isocalendar()
    return f"{y}-W{w:02d}"


def due(state: dict, now: datetime) -> bool:
    return (now.weekday() == SEND_WEEKDAY and now.hour >= SEND_HOUR
            and state.get("last_week") != week_key(now))


def snapshot(board: dict) -> dict:
    """The comparable part of each engine: count, per-trade, verdict."""
    out = {}
    for e in board.get("engines") or []:
        out[e["key"]] = {"n": int(e.get("n") or 0), "per": e.get("per_trade"),
                         "tag": ((e.get("verdict") or {}).get("tag")),
                         "zh": ((e.get("verdict") or {}).get("zh"))}
    return out


def _fmt(unit: str, v) -> str:
    if not isinstance(v, (int, float)):
        return "—"
    return f"{v:+.3f}R" if unit == "R" else f"{v:+.2f}%"


def build(board: dict, prev: dict, ledger: dict, now: datetime, phone: str = "") -> str:
    wd = "一二三四五六日"[now.weekday()]
    lines = [f"📊 每週證據報告 · {now:%Y-%m-%d}（週{wd}）", "",
             "每個引擎的前瞻紀錄（紙上交易，用真實 K 線結算）："]
    changes = []
    first = not prev
    for e in board.get("engines") or []:
        key, unit, n = e["key"], e.get("unit"), int(e.get("n") or 0)
        p = (prev or {}).get(key) or {}
        dn = n - int(p.get("n") or 0) if p else None
        verdict = (e.get("verdict") or {}).get("zh")
        if unit == "horizon":
            h = e.get("horizon") or "24"
            head = f"{h}h 後平均 {_fmt('pct', e.get('per_trade'))}"
            if e.get("up_pct") is not None:
                head += f"（上漲比例 {e['up_pct']:.0f}%）"
            head += " · 只觀察、不是交易"
        else:
            head = f"每筆 {_fmt(unit, e.get('per_trade'))}"
            if verdict:
                head += f" · {verdict}"
        added = "" if dn is None else (f"（本週 +{dn}）" if dn > 0 else "（本週沒有新結算）")
        lines.append(f"• {e.get('zh')}：{n} 筆{added} · {head}")
        if p and p.get("tag") != ((e.get("verdict") or {}).get("tag")) and (p.get("zh") or verdict):
            changes.append(f"• {e.get('zh')}：{p.get('zh') or '沒有判讀'} → {verdict or '沒有判讀'}")
        elif (p and isinstance(p.get("per"), (int, float)) and isinstance(e.get("per_trade"), (int, float))
              and dn and unit != "horizon"
              and _fmt(unit, p["per"]) != _fmt(unit, e["per_trade"])):   # a change you can see
            changes.append(f"• {e.get('zh')}：每筆 {_fmt(unit, p['per'])} → {_fmt(unit, e['per_trade'])}")
    lines.append("")
    if first:
        lines.append("（第一份報告 —— 下週起會列出和這週相比的變化。）")
    elif changes:
        lines += ["本週的變化："] + changes
    else:
        lines.append("本週沒有任何引擎的判讀改變。")
    if phone:                               # phone_gate: what reaches the phone, and why
        lines += ["", f"📲 {phone}"]
    if ledger.get("hash"):
        lines += ["", f"🔐 紀錄指紋 #{ledger['seq']} · {ledger['hash'][:16]}"
                      + (f"（本週新增 {ledger['week_events']} 筆）" if ledger.get("week_events") is not None else "")]
    lines += ["", "判讀來自每個引擎自己的信賴區間；樣本不足時只寫「樣本不足」。紙上紀錄，不是投資建議。"]
    return "\n".join(lines)


def _ledger_info(since_ts: float) -> dict:
    try:
        import alert_ledger as L
        recs = L.read()
    except Exception:  # noqa: BLE001 — the report goes out without it
        return {}
    if not recs:
        return {}
    week = sum(1 for r in recs if json.loads(r["data"]).get("t", 0) >= since_ts)
    return {"seq": recs[-1]["seq"], "hash": recs[-1]["hash"], "week_events": week}


def tick(now_ts: float = None, force: bool = False) -> bool:
    """Called from the S2 sweep. True only when a report was sent."""
    now = datetime.fromtimestamp(now_ts or time.time(), TZ)
    state = _load()
    if not force and not due(state, now):
        return False
    import forward_record
    board = forward_record.board(trade_limit=0)
    try:
        import phone_gate
        phone = phone_gate.status(board)["summary"]["zh"]
    except Exception:  # noqa: BLE001 — the report goes out without the line
        phone = ""
    msg = build(board, state.get("snapshot") or {},
                _ledger_info(now.timestamp() - 7 * 86400), now, phone)
    ok = telegram_utils.send_message(msg, force=True, channel=CHANNEL)
    if ok:
        state.update(last_week=week_key(now), sent_ts=now.timestamp(), snapshot=snapshot(board))
        _save(state)
        print(f"[weekly] evidence report sent for {week_key(now)}")
    return ok
