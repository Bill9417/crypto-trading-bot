"""📲 The phone hears what needs the owner — and it actually arrives.

2026-10-05, owner: 「I also wanna my phone can get the most precise signal」.
The push log said why it could not: 29 of 29 outage/recovery notices in three
days came back 400 BadWebPushTopic — Apple decodes the Topic header as base64,
and "wd-public_url" (13 characters) is not valid base64 — while the public URL
dropped and self-repaired every 1-4 hours, so fixing delivery alone would have
delivered ~10 notices a day for outages nobody had to touch. What must hold:
  · every Topic header is a decodable base64url token, fixed per event name;
  · a public-URL blip that the auto-repair fixes never reaches the phone;
  · one the repair cannot fix reaches it ONCE, and its recovery once;
  · a stopped process reaches it at once, once per outage.
"""
import base64
import json
import re

import pytest

import watchdog as W
import web_push as P


@pytest.mark.parametrize("name", ["wd-public_url", "wd-feed:s2_sweep", "sec-password_changed",
                                  "autoheal", "wd-app.py", "fix-confirm", "對外網址", "x"])
def test_every_topic_is_a_decodable_base64url_token(name):
    t = P._headers("outage", name)["Topic"]
    assert re.fullmatch(r"[A-Za-z0-9_-]{24}", t), t
    assert len(t) % 4 == 0 and base64.urlsafe_b64decode(t)
    assert t == P._headers("recovery", name)["Topic"], "same event, same topic — replacement must work"


def test_different_events_get_different_topics():
    assert P.topic_token("wd-public_url") != P.topic_token("wd-app.py")


# ── the watchdog's phone policy ─────────────────────────────────────────────
@pytest.fixture
def wd(monkeypatch, tmp_path):
    monkeypatch.setattr(W, "STATE_FILE", str(tmp_path / "wd.json"))
    monkeypatch.setattr(W, "WATCH_TUNNEL", False)
    monkeypatch.setattr(W, "WATCH_PUBLIC", True)
    monkeypatch.setattr(W, "WATCH_STALE", False)
    monkeypatch.setattr(W, "PUBLIC_AUTOFIX", True)
    monkeypatch.setattr(W, "CHECK_SEC", 0)
    procs = {"up": list(W.EXPECTED)}
    monkeypatch.setattr(W, "_ps", lambda: "\n".join(f"python -u {s}" for s in procs["up"]))
    monkeypatch.setattr(W, "public_host", lambda: "host.test")
    monkeypatch.setattr(W, "public_ips", lambda h: ["1.1.1.1", "2.2.2.2"])
    url = {"bad": ["1.1.1.1", "2.2.2.2"]}
    monkeypatch.setattr(W, "public_status", lambda h=None, i=None: {"ok": [], "bad": list(url["bad"])})
    monkeypatch.setattr(W, "run_autofix", lambda: True)
    import telegram_utils
    monkeypatch.setattr(telegram_utils, "send_message", lambda msg, **k: True)
    phone = []
    monkeypatch.setattr(W, "_phone", lambda stage, name, since=None, **k: phone.append((stage, name)))

    def age(name, sec):
        """Pretend the outage of `name` was confirmed `sec` seconds ago."""
        st = json.loads((tmp_path / "wd.json").read_text())
        st["down_since"][name] = st["down_since"][name] - sec
        (tmp_path / "wd.json").write_text(json.dumps(st))
    return {"phone": phone, "url": url, "procs": procs, "age": age}


def test_a_public_blip_the_repair_fixes_never_reaches_the_phone(wd):
    W.tick("strategy2_scanner.py")              # probe 1 of 2
    W.tick("strategy2_scanner.py")              # confirmed → repair + Telegram
    wd["url"]["bad"] = []
    W.tick("strategy2_scanner.py")              # back
    assert wd["phone"] == [], "a self-healed blip buzzed the phone"


def test_an_outage_the_repair_cannot_fix_reaches_the_phone_once(wd):
    W.tick("strategy2_scanner.py")
    W.tick("strategy2_scanner.py")              # confirmed, repair running
    assert wd["phone"] == []
    wd["age"]("public_url", W.PUBLIC_PHONE_AFTER_SEC + 1)
    W.tick("strategy2_scanner.py")              # still down after the repair's chance
    W.tick("strategy2_scanner.py")              # and again — no repeat
    assert wd["phone"] == [("down", "public_url")]
    wd["url"]["bad"] = []
    W.tick("strategy2_scanner.py")
    assert wd["phone"] == [("down", "public_url"), ("up", "public_url")]


def test_a_stopped_process_reaches_the_phone_at_once_and_once(wd):
    wd["url"]["bad"] = []
    gone = W.EXPECTED[-1] if isinstance(W.EXPECTED, (list, tuple)) else sorted(W.EXPECTED)[-1]
    wd["procs"]["up"] = [s for s in W.EXPECTED if s != gone]
    W.tick("strategy2_scanner.py")
    W.tick("strategy2_scanner.py")
    assert wd["phone"] == [("down", gone)]
    wd["procs"]["up"] = list(W.EXPECTED)
    W.tick("strategy2_scanner.py")
    assert wd["phone"] == [("down", gone), ("up", gone)]
