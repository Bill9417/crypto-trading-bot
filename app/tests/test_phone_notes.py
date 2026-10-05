"""📲 What the phone is told — owner, 2026-10-01: 「improve the notification
message to phone」.

What must hold:
  · every notice says what happened, when, and what is being done — in the
    language that phone reads the site in;
  · no file names or English labels inside Chinese, and no "tap to open the
    site" when the thing that is down is the site;
  · urgent kinds wake the phone, stale trade alerts expire, and an unread
    "down" is replaced by its "back up" (Topic);
  · each notification carries WHEN THE EVENT HAPPENED;
  · every send is logged with what the push service answered.
"""
import json
import os
import re
import time

import pytest

import phone_notes as P
import web_push as W

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUB = {"endpoint": "https://web.push.apple.com/abc", "keys": {"p256dh": "B", "auth": "a"}}


@pytest.fixture
def files(tmp_path, monkeypatch):
    for name in ("KEYS_FILE", "SUBS_FILE", "SENT_FILE", "LOG_FILE"):
        monkeypatch.setattr(W, name, str(tmp_path / f"{name}.json"))
    return tmp_path


class _Fake:
    def __init__(self):
        self.calls = []

    def __call__(self, **kw):
        self.calls.append(kw)


# ── delivery ────────────────────────────────────────────────────────────────
def test_each_phone_gets_its_own_language(files):
    W.subscribe(SUB, lang="en")
    W.subscribe({**SUB, "endpoint": "https://web.push.apple.com/zh"}, lang="zh")
    W.subscribe({**SUB, "endpoint": "https://web.push.apple.com/old"})     # before languages: 中文
    fake = _Fake()
    W.send_all(texts={"zh": ("中", "文"), "en": ("E", "N")}, kind="outage", webpush=fake)
    got = {c["subscription_info"]["endpoint"].rsplit("/", 1)[1]: json.loads(c["data"])["title"] for c in fake.calls}
    assert got == {"abc": "E", "zh": "中", "old": "中"}


def test_a_refresh_keeps_the_stored_language(files):
    W.subscribe(SUB, lang="en")
    W.subscribe(SUB)                                   # re-subscribe with no language
    assert W.language_of(SUB["endpoint"]) == "en"


def test_urgency_ttl_and_topic_follow_the_kind(files):
    W.subscribe(SUB)
    fake = _Fake()
    W.send_all("t", "b", kind="trade", webpush=fake)
    W.send_all("t", "b", kind="outage", topic="wd-app.py", webpush=fake)
    trade, outage = fake.calls
    assert trade["headers"]["Urgency"] == "high" and trade["ttl"] == W.KINDS["trade"]["ttl"] <= 3600
    # A decodable base64url token per event (web_push.topic_token): stripping
    # characters, the old rule, left "wd-public_url" 13 long and Apple refused it.
    assert outage["ttl"] > trade["ttl"] and outage["headers"]["Topic"] == W.topic_token("wd-app.py")
    assert "Topic" not in trade["headers"]


def test_every_send_is_logged_with_the_answer(files):
    W.subscribe(SUB)
    W.send_all(texts={"zh": ("🔴 網站停止了", "b"), "en": ("x", "y")}, kind="outage", webpush=_Fake())
    rows = W.recent_log()
    assert rows[0]["title"] == "🔴 網站停止了" and rows[0]["ok"] == 1 and rows[0]["kind"] == "outage"


def test_the_log_is_never_the_production_file_in_tests():
    assert W._log_path() is None


# ── the words ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name", ["app.py", "bot.py", "strategy2_scanner.py", "strategy3_scanner.py",
                                  "feed:s2_sweep", "public_url"])
def test_outage_notices_name_things_like_a_person(name):
    t = P.down_texts(name, time.time(), public={"bad": ["a"], "ok": []})
    for lang in ("zh", "en"):
        title, body = t[lang]
        assert ".py" not in title + body and "feed:" not in title + body
        assert time.strftime("%H:%M") in body                         # when
    assert not re.search(r"[A-Za-z]{4,}", t["zh"][0].replace("S2", "").replace("S1", "").replace("S3", ""))
    assert t["en"][0][2].isupper()                                     # "🔴 The …", not "🔴 the …"


def test_the_public_link_notice_does_not_send_you_to_the_site():
    t = P.down_texts("public_url", time.time(), public={"bad": ["a", "b"], "ok": []}, fixing=True)
    assert "完全連不上" in t["zh"][1] and "已自動重新註冊" in t["zh"][1]
    assert "點開" not in t["zh"][1] and "open" not in t["en"][1].lower()


def test_back_up_says_for_how_long():
    now = time.time()
    t = P.up_texts("bot.py", now - 3 * 3600 - 600, now)
    assert "3 小時 10 分" in t["zh"][1] and "3 h 10 min" in t["en"][1]


def test_autoheal_speaks_in_three_stages():
    r = P.autoheal_texts("restarting", ["app.py", "bot.py"])
    assert "網站、S1 交易引擎停止了" in r["zh"][1] and "約 4 分鐘" in r["zh"][1]
    assert P.autoheal_texts("ok")["zh"][0] == "🟢 系統已恢復"
    assert "./run_all.sh bg" in P.autoheal_texts("failed")["zh"][1]


def test_security_notices_say_what_the_owner_can_do():
    until = time.time() + 900
    acct = P.security_texts("account", user="22***", ip="203.0.113.5", until=until)
    assert "22***" in acct["zh"][0] and "登入過的裝置不受影響" in acct["zh"][1]
    nd = P.security_texts("new_device", user="22***", ip="1.2.3.4",
                          ua="Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) Safari/604.1")
    assert "iPhone Safari" in nd["zh"][1] and "使用者" in nd["zh"][1]
    assert "改密碼" in P.security_texts("weak_blocked", user="2***", ip="x")["zh"][1]


def test_the_test_notice_lists_what_this_phone_receives():
    t = P.test_texts({"zh": "目前沒有策略通過", "en": "No strategy passes yet"})
    assert "紀錄為正的策略" in t["zh"][1] and "系統異常" in t["zh"][1] and "登入安全" in t["zh"][1]
    assert "⭐ 最佳篩選" in t["zh"][1]                     # boards only when switched on
    assert t["zh"][1].endswith("目前沒有策略通過") and "No strategy passes yet" in t["en"][1]


# ── the phone side ──────────────────────────────────────────────────────────
def _read(*parts):
    return open(os.path.join(APP_DIR, *parts), encoding="utf-8").read()


def test_the_service_worker_shows_the_events_time_and_always_lands_the_tap():
    sw = _read("static", "sw.js")
    assert "timestamp: d.ts" in sw
    assert "w.postMessage({ type: 'wolf-open'" in sw and "openWindow(url.href)" in sw
    assert "url.origin !== self.location.origin" in sw                 # never off-site
    nav = _read("templates", "_nav.html")
    assert "d.type !== 'wolf-open'" in nav and "u.origin === location.origin" in nav


def test_the_dashboard_button_offers_a_test_and_keeps_the_language():
    idx = _read("templates", "index.html")
    assert 'id="pm-test"' in idx and 'id="pm-off"' in idx
    assert "post('/api/push/test', {endpoint: SUB.endpoint})" in idx
    assert "lang: LANG" in idx and "syncLang()" in idx
    assert "confirm((line ? line" not in idx                           # the old one-way confirm is gone


def test_the_receipts_page_states_its_gaps():
    html = _read("templates", "receipts.html")
    assert "d.gaps" in html and "存檔錯誤遺失" in html and "系統停機" in html
