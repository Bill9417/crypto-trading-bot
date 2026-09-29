"""📲 ⭐ signals to the phone (web_push) — only what the board stars, once.

Owner, 2026-09-29: 「高品質訊號 請幫我送給 phone notification」 for the
iPhone home-screen app. What must hold:
  · the phone gets exactly the rows the dashboard stars — same rules;
  · each ⭐ once (a persistent OI build or a restart must not buzz twice);
  · a phone that uninstalled (404/410) is dropped, one bad phone never stops
    the others;
  · the suite never sends and never writes the production files.
"""
import base64
import json
import os

import pytest

import web_push as W

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SUB = {"endpoint": "https://web.push.apple.com/abc",
       "keys": {"p256dh": "BPk", "auth": "aa"}}


@pytest.fixture
def files(tmp_path, monkeypatch):
    for name in ("KEYS_FILE", "SUBS_FILE", "SENT_FILE"):
        monkeypatch.setattr(W, name, str(tmp_path / f"{name}.json"))
    return tmp_path


class _Fake:
    """Stands in for pywebpush.webpush; records, or fails like the real one."""
    def __init__(self, status=None):
        self.calls, self.status = [], status

    def __call__(self, **kw):
        self.calls.append(kw)
        if self.status:
            err = Exception(f"push failed {self.status}")
            err.response = type("R", (), {"status_code": self.status})()
            raise err


# ── the ⭐ rules are the dashboard's ────────────────────────────────────────
def test_best_rung_is_the_dashboards_wolfBestRung():
    assert W.best_rung([[2, -0.07], [3, -0.02], [4, 0.03], [6, 0.094, 437]]) == 6
    assert W.best_rung([[2, -0.1], [3, -0.2]]) is None
    assert W.best_rung([]) is None


@pytest.fixture
def sent(monkeypatch):
    got = []
    monkeypatch.setattr(W, "notify_star", lambda key, title, body, url="/", **k:
                        got.append((key, title, body, url)) or True)
    return got


def test_only_a_blue_sky_long_zone_is_starred(sent):
    base = {"symbol": "X/USDT:USDT", "base": "X", "ts": 1, "plan": {"entry": 1, "sl": 0.9, "tp": 1.3, "rr": 3}}
    assert W.star_zone({**base, "side": "long", "blue_sky": True})
    assert not W.star_zone({**base, "side": "long", "blue_sky": False})
    assert not W.star_zone({**base, "side": "long", "blue_sky": None})
    assert not W.star_zone({**base, "side": "short", "blue_sky": True})
    assert sent[0][1] == "⭐ 供需區 做多 X" and "進 1" in sent[0][2] and sent[0][3] == "/coin/X"


def test_only_a_full_setup_flip_is_starred(sent):
    base = {"symbol": "X/USDT:USDT", "base": "X", "ts": 1, "plan": {}}
    assert W.star_flip({**base, "full_setup": True})
    assert not W.star_flip({**base, "full_setup": False})


def test_volume_boards_star_at_the_best_rung_only(sent):
    ladder = [[2, -0.07], [6, 0.094]]
    assert W.star_volume("vegas", {"symbol": "X/USDT:USDT", "base": "X", "ts": 1, "vol_mult": 6.2}, ladder)
    assert not W.star_volume("vegas", {"symbol": "X/USDT:USDT", "base": "X", "ts": 1, "vol_mult": 5.9}, ladder)
    assert not W.star_volume("thrust", {"symbol": "X/USDT:USDT", "vol_mult": 50}, [[2, -0.1]])
    assert not W.star_volume("thrust", {"symbol": "X/USDT:USDT", "vol_mult": None}, ladder)


def test_only_the_top_oi_tier_is_starred(sent):
    row = {"symbol": "X/USDT:USDT", "state": "long_build", "oi_pct": 12.0}
    assert W.star_oi({**row, "quality": {"tier": "top"}})
    assert not W.star_oi({**row, "quality": {"tier": "good"}})
    assert not W.star_oi(row)


# ── once, to everyone, dropping dead phones ─────────────────────────────────
def test_a_star_is_sent_once(files, monkeypatch):
    W.subscribe(SUB, user_id=1)
    fake = _Fake()
    monkeypatch.setattr(W, "send_all", lambda *a, **k: fake(a=a))
    assert W.notify_star("zone:X:1", "t", "b", background=False, now=1000.0)
    assert not W.notify_star("zone:X:1", "t", "b", background=False, now=2000.0)
    assert W.notify_star("zone:X:1", "t", "b", background=False,
                         now=1000.0 + W.DEDUPE_SEC + 1)
    assert len(fake.calls) == 2


def test_no_subscribers_means_nothing_is_recorded_as_sent(files):
    assert not W.notify_star("zone:X:1", "t", "b", background=False)
    assert not os.path.exists(W.SENT_FILE)


def test_a_phone_that_is_gone_is_dropped_and_others_still_get_it(files):
    W.subscribe(SUB)
    W.subscribe({**SUB, "endpoint": "https://fcm.googleapis.com/x"})
    calls = []

    def wp(**kw):
        calls.append(kw["subscription_info"]["endpoint"])
        if "apple" in kw["subscription_info"]["endpoint"]:
            raise _gone()
    out = W.send_all("t", "b", webpush=wp)
    assert out == {"ok": 1, "gone": 1, "error": 0} and len(calls) == 2
    assert W.count() == 1 and not W.subscribed(SUB["endpoint"])


def _gone():
    e = Exception("410")
    e.response = type("R", (), {"status_code": 410})()
    return e


def test_the_payload_carries_title_body_and_where_a_tap_goes(files):
    W.subscribe(SUB)
    fake = _Fake()
    W.send_all("⭐ 供需區 做多 X", "進 1", "/coin/X", tag="zone:X:1", webpush=fake)
    data = json.loads(fake.calls[0]["data"])
    assert data == {"title": "⭐ 供需區 做多 X", "body": "進 1", "url": "/coin/X", "tag": "zone:X:1"}
    assert fake.calls[0]["vapid_claims"]["sub"].startswith(("https://", "mailto:"))


# ── keys, subscriptions, isolation ──────────────────────────────────────────
def test_the_vapid_key_is_a_p256_point_and_is_kept(files):
    k = W.keys()
    pub = base64.urlsafe_b64decode(k["public"] + "=" * (-len(k["public"]) % 4))
    assert len(pub) == 65 and pub[0] == 4
    assert W.keys()["public"] == k["public"]


@pytest.mark.parametrize("bad", [
    {}, {"endpoint": "http://x", "keys": {"p256dh": "a", "auth": "b"}},
    {"endpoint": "https://x", "keys": {"p256dh": "a"}}])
def test_a_malformed_subscription_is_refused(files, bad):
    assert not W.subscribe(bad)
    assert W.count() == 0


def test_resubscribing_the_same_phone_does_not_duplicate_it(files):
    W.subscribe(SUB)
    W.subscribe(SUB)
    assert W.count() == 1


def test_the_suite_never_sends_or_writes_production_files():
    assert W._live() is False
    assert W.send_all("t", "b") == {"ok": 0, "gone": 0, "error": 0}
    assert W.notify_star("zone:X:1", "t", "b", background=False) is False


# ── the endpoints, the page and the service worker ──────────────────────────
def test_subscribe_and_unsubscribe_endpoints(files):
    import app as A
    with A.app.test_request_context(json={"subscription": SUB}):
        assert A.api_push_subscribe.__wrapped__()[1] == 200
    assert W.subscribed(SUB["endpoint"])
    with A.app.test_request_context(json={"endpoint": SUB["endpoint"]}):
        assert A.api_push_unsubscribe.__wrapped__().get_json() == {"ok": True}
    assert W.count() == 0
    with A.app.test_request_context(json={"subscription": {"endpoint": "nope"}}):
        assert A.api_push_subscribe.__wrapped__()[1] == 400


def test_the_service_worker_shows_the_push_and_opens_the_coin():
    sw = open(os.path.join(APP, "static", "sw.js"), encoding="utf-8").read()
    assert "addEventListener('push'" in sw and "showNotification" in sw
    assert "addEventListener('notificationclick'" in sw and "openWindow" in sw


def test_the_dashboard_button_asks_from_a_tap_and_explains_the_home_screen_step():
    s = open(os.path.join(APP, "templates", "index.html"), encoding="utf-8").read()
    assert 'id="zn-push"' in s
    i = s.index("document.getElementById('zn-push')")
    js = s[i:s.index("</script>", i)]
    assert "requestPermission" in js and "applicationServerKey" in js
    assert "加入主畫面" in js                      # the iPhone step, said out loud


def test_every_star_board_is_wired():
    src = open(os.path.join(APP, "strategy2_scanner.py"), encoding="utf-8").read()
    for call in ('_push("star_zone", _zs)', '_push("star_flip", _bf)',
                 '_push("star_volume", "thrust"'):
        assert call in src
    assert 'web_push.star_volume("vegas"' in open(os.path.join(APP, "vegas_scan.py"),
                                                  encoding="utf-8").read()
    assert "web_push.star_oi(row)" in open(os.path.join(APP, "crowd_radar.py"),
                                           encoding="utf-8").read()


def test_the_jwt_apple_accepts_a_real_sub_and_a_one_hour_expiry(files):
    """2026-09-29: web.push.apple.com answered 403 BadJwtToken until the
    claims carried the site's real https address and exp ≤ 1h."""
    import time
    W.subscribe(SUB)
    fake = _Fake()
    W.send_all("t", "b", webpush=fake)
    c = fake.calls[0]["vapid_claims"]
    assert c["sub"].startswith("https://") and "wolfscanner.local" not in c["sub"]
    assert 0 < c["exp"] - time.time() <= 3600
