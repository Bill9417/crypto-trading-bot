"""📲 A broken stack reaches the owner's phone (2026-09-29, after a 9.5h
outage nobody was told about). Three paths: the in-process watchdog's down /
recovery alerts, a feed that stops updating while its process looks alive,
and the auto-heal agent — the only thing left running when everything dies."""
import json
import os
import time

import watchdog as W

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_a_stale_sweep_is_reported_and_a_fresh_or_missing_one_is_not(tmp_path):
    f = tmp_path / "strategy2_signals.json"
    now = time.time()
    f.write_text(json.dumps({"generated_at": now - 3600}), encoding="utf-8")
    assert W.stale_feeds(now, str(tmp_path)) == ["feed:s2_sweep"]
    f.write_text(json.dumps({"generated_at": now - 60}), encoding="utf-8")
    assert W.stale_feeds(now, str(tmp_path)) == []
    f.unlink()
    assert W.stale_feeds(now, str(tmp_path)) == []          # unknown is not stale


def test_the_phone_gets_the_watchdogs_alert_in_words(monkeypatch):
    """No file names, no English label inside Chinese, the time it started,
    and both languages (each phone gets the one it uses)."""
    import web_push
    sent = []
    monkeypatch.setattr(web_push, "send_all", lambda *a, **k: sent.append((a, k)))
    t0 = time.time() - 600
    W._phone("down", "strategy2_scanner.py", t0)
    k = sent[0][1]
    assert k["url"] == "/health" and k["kind"] == "outage" and k["ts"] == t0
    zh_t, zh_b = k["texts"]["zh"]
    assert zh_t == "🔴 S2 掃描器停止了" and ".py" not in zh_b and time.strftime("%H:%M", time.localtime(t0)) in zh_b
    assert k["texts"]["en"][0] == "🔴 The S2 scanner stopped"
    W._phone("up", "strategy2_scanner.py", t0)
    up = sent[1][1]
    assert up["kind"] == "recovery" and "中斷約 10 分鐘" in up["texts"]["zh"][1]
    assert up["topic"] == k["topic"]           # an unread "down" is replaced by its "back"


def test_the_public_link_alert_does_not_send_you_to_a_page_that_cannot_load(monkeypatch):
    import web_push
    sent = []
    monkeypatch.setattr(web_push, "send_all", lambda *a, **k: sent.append(k))
    W._phone("down", "public_url", time.time(), public={"bad": ["a"], "ok": ["b"]}, fixing=True)
    zh = sent[0]["texts"]["zh"][1]
    assert "50%" in zh and "已自動重新註冊" in zh and "點開" not in zh


def test_a_failed_push_never_breaks_the_watchdog(monkeypatch):
    import web_push

    def boom(*a, **k):
        raise RuntimeError("push service down")
    monkeypatch.setattr(web_push, "send_all", boom)
    W._phone("t", "b")                                        # must not raise


def test_down_and_recovery_both_push_and_stale_feeds_can_recover():
    src = open(os.path.join(ROOT, "watchdog.py"), encoding="utf-8").read()
    assert '_phone("down"' in src and '_phone("up"' in src
    assert "set(FEEDS)" in src[src.index("watched = "):][:120]
    assert 'state["down_since"]' in src                        # so "back" can say how long


def test_the_autoheal_agent_pushes_when_everything_is_down():
    sh = open(os.path.join(os.path.dirname(ROOT), "autoheal.sh"), encoding="utf-8").read()
    i = sh.index("notify() {")
    assert "phone " in sh[i:sh.index("\n}", i)]
    assert "phone_notes.autoheal" in sh
    for stage in ("restarting", "ok", "failed"):
        assert f"notify {stage}" in sh or f'notify "{stage}"' in sh
