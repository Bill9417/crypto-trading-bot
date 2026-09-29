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


def test_the_phone_gets_the_watchdogs_alert(monkeypatch):
    import web_push
    sent = []
    monkeypatch.setattr(web_push, "send_all", lambda *a, **k: sent.append((a, k)))
    W._phone("🚨 S2 掃描器", "strategy2_scanner.py 停止運行")
    assert sent and sent[0][0][0] == "🚨 S2 掃描器" and sent[0][0][2] == "/health"


def test_a_failed_push_never_breaks_the_watchdog(monkeypatch):
    import web_push

    def boom(*a, **k):
        raise RuntimeError("push service down")
    monkeypatch.setattr(web_push, "send_all", boom)
    W._phone("t", "b")                                        # must not raise


def test_down_and_recovery_both_push_and_stale_feeds_can_recover():
    src = open(os.path.join(ROOT, "watchdog.py"), encoding="utf-8").read()
    assert src.count("_phone(") >= 3                          # def + down + recovery
    assert "set(FEEDS)" in src[src.index("watched = "):][:120]


def test_the_autoheal_agent_pushes_when_everything_is_down():
    sh = open(os.path.join(os.path.dirname(ROOT), "autoheal.sh"), encoding="utf-8").read()
    i = sh.index("notify() {")
    assert 'phone "$1"' in sh[i:sh.index("\n}", i)]
    assert "web_push.send_all" in sh
