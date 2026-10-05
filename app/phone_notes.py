"""
📲 What the phone is told, in words — every notification that is not a trade.

Owner, 2026-10-01: 「improve the notification message to phone」. What the
phone used to receive for an outage was

    🚨 web dashboard
    app.py 停止運行 — 點開看系統健康

an English label, a file name, and an instruction to open a web page that —
when the thing that stopped IS the website, or the public link — cannot load.

Every message here follows one shape:
    title   what happened, in the reader's language, in a few words
    line 1  the facts, with WHEN (the push can arrive late; its time is the
            event's, not the delivery's)
    line 2  what is already being done, or the one thing the reader must do
and comes in both languages: each phone gets the one it uses (web_push).

Trade alerts are written in phone_gate, beside the rule that decides them.
"""
import time

import web_push

# The four processes and the two watched feeds, as a person would name them.
LABELS = {
    "app.py": ("網站", "the website"),
    "bot.py": ("S1 交易引擎", "the S1 engine"),
    "strategy2_scanner.py": ("S2 掃描器", "the S2 scanner"),
    "strategy3_scanner.py": ("S3 掃描器", "the S3 scanner"),
    "feed:s2_sweep": ("S2 掃描資料", "the S2 scan data"),
    "public_url": ("對外網址", "the public link"),
    "cloudflared": ("Cloudflare 通道", "the Cloudflare tunnel"),
    "bybit_key": ("Bybit 金鑰", "the Bybit API key"),
}


def label(name: str) -> tuple:
    return LABELS.get(name, (name, name))


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _hm(ts: float = None) -> str:
    return time.strftime("%H:%M", time.localtime(ts if ts is not None else time.time()))


def _dur(sec: float) -> tuple:
    m = max(1, int(round(sec / 60)))
    if m < 60:
        return f"{m} 分鐘", f"{m} min"
    h, m = divmod(m, 60)
    return (f"{h} 小時 {m} 分", f"{h} h {m} min") if m else (f"{h} 小時", f"{h} h")


def _send(kind: str, texts: dict, url: str, topic: str = None, ts: float = None) -> dict:
    try:
        return web_push.send_all(url=url, tag=topic or kind, texts=texts, kind=kind,
                                 ts=ts, topic=topic)
    except Exception as exc:  # noqa: BLE001 — a notice never breaks its caller
        print(f"[phone] send failed: {exc}")
        return {}


# ── the watchdog ────────────────────────────────────────────────────────────
def down_texts(name: str, since: float = None, *, public: dict = None,
               fixing: bool = False) -> dict:
    zh, en = label(name)
    at = _hm(since)
    if name == "public_url" and public:
        bad, ok = len(public.get("bad") or []), len(public.get("ok") or [])
        total = bad + ok or 1
        if ok:
            head_zh = f"約 {round(100 * bad / total)}% 的連線打不開網站（{bad}/{total} 個中繼沒回應）"
            head_en = f"About {round(100 * bad / total)}% of visits fail ({bad} of {total} relays silent)"
        else:
            head_zh, head_en = "網站從外面完全連不上", "The site cannot be reached from outside at all"
        fix_zh = "已自動重新註冊，約 1 分鐘生效，好了會再通知你。" if fixing else "修復：Mac 上執行 ./tailscale.sh rearm"
        fix_en = ("Re-registering automatically, about a minute; you will be told when it is back."
                  if fixing else "Fix: run ./tailscale.sh rearm on the Mac")
        return {"zh": (f"🔴 {zh}出問題", f"{at} 發現 · {head_zh}\n{fix_zh}"),
                "en": (f"🔴 Problem with {en}", f"Noticed {at} · {head_en}\n{fix_en}")}
    if name == "bybit_key":
        return {"zh": ("🔑 Bybit 金鑰失效了",
                       f"{at} 發現 · 下單、帳戶頁、跟單停了；訊號和看板照常\n"
                       "修復：Bybit → API 管理建新金鑰（綁定 IP 就不會過期），更新 .env 後重啟"),
                "en": ("🔑 The Bybit API key stopped working",
                       f"Noticed {at} · orders, account pages and copy trading stopped; signals and boards still work\n"
                       "Fix: make a new key in Bybit → API management (an IP-bound key never expires), "
                       "put it in .env, restart")}
    if name.startswith("feed:"):
        return {"zh": (f"🟠 {zh}停止更新", f"{at} 發現 · 程式還在跑，但資料沒有更新\n好了會再通知你；持續的話到 Mac 上重啟。"),
                "en": (f"🟠 {_cap(en)} stopped updating",
                       f"Noticed {at} · the process runs but its data is not refreshing\n"
                       "You will be told when it recovers; if it persists, restart on the Mac.")}
    return {"zh": (f"🔴 {zh}停止了", f"{at} 發現 · 自動修復會在 5 分鐘內重啟\n好了會再通知你，不用開網頁。"),
            "en": (f"🔴 {_cap(en)} stopped",
                   f"Noticed {at} · auto-repair restarts it within 5 minutes\n"
                   "You will be told when it is back; no need to open the site.")}


def up_texts(name: str, since: float = None, now: float = None) -> dict:
    zh, en = label(name)
    now = now if now is not None else time.time()
    if since:
        dz, de = _dur(now - since)
        return {"zh": (f"🟢 {zh}恢復了", f"中斷約 {dz}（{_hm(since)} → {_hm(now)}）"),
                "en": (f"🟢 {_cap(en)} is back", f"Down about {de} ({_hm(since)} → {_hm(now)})")}
    return {"zh": (f"🟢 {zh}恢復了", f"{_hm(now)} 恢復正常"),
            "en": (f"🟢 {_cap(en)} is back", f"Normal again at {_hm(now)}")}


def watchdog_down(name: str, since: float = None, **kw) -> dict:
    return _send("outage", down_texts(name, since, **kw), "/health", topic=f"wd-{name}", ts=since)


def watchdog_up(name: str, since: float = None, now: float = None) -> dict:
    return _send("recovery", up_texts(name, since, now), "/health", topic=f"wd-{name}", ts=now)


# ── the autoheal agent (autoheal.sh) ────────────────────────────────────────
def autoheal_texts(stage: str, missing: list = None) -> dict:
    names = [label(m) for m in (missing or [])]
    nz = "、".join(n[0] for n in names) or "部分程式"
    ne = ", ".join(n[1] for n in names) or "some processes"
    at = _hm()
    if stage == "restarting":
        return {"zh": ("🛠 系統自動重啟中", f"{at} · {nz}停止了\n正在重新啟動全部程式（先跑完測試，約 4 分鐘），好了會再通知你。"),
                "en": ("🛠 Restarting the system", f"{at} · {ne} stopped\n"
                       "Restarting everything (tests first, about 4 minutes); you will be told when done.")}
    if stage == "ok":
        return {"zh": ("🟢 系統已恢復", f"{at} · 全部程式重新運行中"),
                "en": ("🟢 System is back", f"{at} · every process is running again")}
    return {"zh": ("🔴 自動重啟失敗", f"{at} · 測試沒有通過，系統沒有重新啟動\n需要你到 Mac 上處理：./run_all.sh bg"),
            "en": ("🔴 Automatic restart failed", f"{at} · the tests did not pass, nothing was restarted\n"
                   "Needs you on the Mac: ./run_all.sh bg")}


def autoheal(stage: str, missing: list = None) -> dict:
    kind = "outage" if stage in ("restarting", "failed") else "recovery"
    return _send(kind, autoheal_texts(stage, missing), "/health", topic="autoheal")


# ── login security (login_guard) ────────────────────────────────────────────
def device_name(ua: str) -> tuple:
    ua = ua or ""
    dev = ("iPhone" if "iPhone" in ua else "iPad" if "iPad" in ua else
           "Android" if "Android" in ua else "Mac" if "Macintosh" in ua else
           "Windows" if "Windows" in ua else "Linux" if "Linux" in ua else "")
    app = ("LINE" if " Line/" in ua else "Edge" if "Edg/" in ua else "Chrome" if "Chrome/" in ua
           or "CriOS/" in ua else "Firefox" if "Firefox/" in ua or "FxiOS/" in ua else
           "Safari" if "Safari/" in ua else "")
    name = " ".join(x for x in (dev, app) if x)
    return (name or "不明裝置", name or "unknown device")


def security_texts(event: str, **f) -> dict:
    user, ip = f.get("user") or "?", f.get("ip") or "?"
    mins = max(1, int(round((f.get("until", time.time()) - time.time()) / 60)))
    if event == "account":
        return {"zh": (f"🔐 有人在猜 {user} 的密碼",
                       f"15 分鐘內錯了多次 · 來源 {ip}\n新裝置暫停登入 {mins} 分鐘；你登入過的裝置不受影響。"),
                "en": (f"🔐 Someone is guessing {user}'s password",
                       f"Repeated failures in 15 min · from {ip}\n"
                       f"New devices are paused for {mins} min; your signed-in devices are unaffected.")}
    if event == "ip":
        return {"zh": ("🔐 封鎖了一個猜密碼的來源", f"{ip} 在 15 分鐘內錯了多次 · 封鎖 {mins} 分鐘"),
                "en": ("🔐 Blocked an address guessing passwords",
                       f"{ip} failed repeatedly in 15 min · blocked for {mins} min")}
    if event == "spray":
        return {"zh": ("🔐 大量登入嘗試",
                       f"15 分鐘內 {f.get('n', '?')} 次失敗、{f.get('ips', '?')} 個來源\n"
                       f"新裝置暫停登入 {mins} 分鐘；你登入過的裝置不受影響。"),
                "en": ("🔐 A wave of login attempts",
                       f"{f.get('n', '?')} failures in 15 min from {f.get('ips', '?')} addresses\n"
                       f"New devices are paused for {mins} min; your signed-in devices are unaffected.")}
    if event == "weak_blocked":
        return {"zh": (f"🔐 擋下 {user} 的新裝置登入",
                       f"{_hm()} · {ip} · 密碼正確，但太容易猜，只能在登入過的裝置使用\n"
                       "如果不是你：密碼已被猜到，請立刻在登入過的裝置上改密碼。"),
                "en": (f"🔐 Blocked a new-device login to {user}",
                       f"{_hm()} · {ip} · right password, but too easy to guess to use on a new device\n"
                       "If this was not you, it has been guessed: change it now from a signed-in device.")}
    if event == "new_device":
        dz, de = device_name(f.get("ua"))
        return {"zh": (f"🔐 新裝置登入：{user}",
                       f"{_hm()} · {dz} · {ip}\n不是你？到「使用者」頁登出它，並改密碼。"),
                "en": (f"🔐 New device signed in: {user}",
                       f"{_hm()} · {de} · {ip}\nNot you? Sign it out on the Users page and change the password.")}
    if event == "password_changed":
        return {"zh": (f"🔐 {user} 的密碼已更改", "其他裝置都已登出。\n不是你改的？請立刻用另一個管理員帳號重設。"),
                "en": (f"🔐 {user}'s password was changed", "Every other device was signed out.\n"
                       "Not you? Reset it at once from another admin account.")}
    return {"zh": ("🔐 登入安全", event), "en": ("🔐 Login security", event)}


def security(event: str, **f) -> dict:
    return _send("security", security_texts(event, **f), "/admin/users",
                 topic=f"sec-{event}")


# ── the 「測試」 button ─────────────────────────────────────────────────────
def test_texts(gate: dict = None) -> dict:
    g = gate or {}
    return {"zh": ("✅ 通知正常 · Wolf Scanner",
                   f"{_hm()} · 這支手機會收到：紀錄為正的策略（已證明或試用中，附紀錄）、系統異常、"
                   "登入安全警示，和你在 📲 打開的看板 ⭐ 最佳篩選。\n" + (g.get("zh") or "")),
            "en": ("✅ Notifications work · Wolf Scanner",
                   f"{_hm()} · This phone gets: strategies whose record is positive (proven or on trial, "
                   "with the record), system problems, login-security alerts, and any board ⭐ best filter "
                   "you switched on under 📲.\n" + (g.get("en") or ""))}
