"""📲 ⭐ 看板高品質 → the phone. Owner, 2026-10-01: 「I wanna high quality on
dashboard that I can receive」.

What must hold:
  · the phone gets exactly what the dashboard stars — the same rule per
    board, so the page and the phone can never disagree;
  · every message carries that ⭐ cut's real record (a filter, not a promise);
  · each board can be switched off per phone, and is on until then;
  · one signal is one push; a garbage signal never raises into the sweep.
"""
import json
import os

import pytest

import star_push as S
import web_push as W

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUB = {"endpoint": "https://web.push.apple.com/p1", "keys": {"p256dh": "B", "auth": "a"}}
EV = {"zone": {"verdict": "unproven", "zh": "未證明：50 筆，每筆 -0.23R", "en": "unproven: 50 trades, -0.23R per trade"},
      "flip": {"verdict": "losing", "zh": "實測虧損：249 筆，每筆 -0.31R", "en": "measured losing: 249 trades, -0.31R per trade"},
      "vegas": {"verdict": "losing", "zh": "實測虧損：53 筆", "en": "measured losing: 53 trades"},
      "thrust": {"verdict": "unproven", "zh": "未證明：23 筆", "en": "unproven: 23 trades"},
      "oi": {"verdict": "losing", "zh": "實測虧損：92 筆，4 小時後 -2.33%", "en": "measured losing: 92 events, -2.33% 4h after"}}


@pytest.fixture(autouse=True)
def evidence(monkeypatch):
    import star_evidence
    ev = {k: dict(v) for k, v in EV.items()}
    monkeypatch.setattr(star_evidence, "all_boards", lambda now=None: ev)
    return ev


def _src(*p):
    return open(os.path.join(APP, *p), encoding="utf-8").read()


# ── the same rule as the dashboard's ⭐ row ─────────────────────────────────
def test_the_rules_are_the_dashboards_rules():
    idx = _src("templates", "index.html")
    assert "function isTop(z) { return z.side !== 'short' && z.blue_sky === true; }" in idx
    assert "uniq.filter(function (r) { return r.full_setup; })" in idx
    assert "wolfBestRung(vm.dose)" in idx and "wolfBestRung(tm.dose)" in idx
    assert "qt === 'top'" in idx                                   # the OI card's ⭐ ribbon
    assert S.is_star("zone", {"side": "long", "blue_sky": True})
    assert not S.is_star("zone", {"side": "short", "blue_sky": True})
    assert not S.is_star("zone", {"side": "long", "blue_sky": "yes"})      # True, not truthy
    assert S.is_star("flip", {"full_setup": True}) and not S.is_star("flip", {})
    assert S.is_star("oi", {"quality": {"tier": "top"}}) and not S.is_star("oi", {"quality": {"tier": "good"}})


def test_volume_boards_star_at_the_best_positive_rung():
    assert S.best_rung([(2, -0.1, 9), (4, 0.03, 8), (6, 0.09, 7), (10, -0.01, 3)]) == (6, 0.09, 7)
    assert S.best_rung([(2, -0.1, 9), (4, -0.03, 8)]) is None                 # nothing positive
    rung = S.best_rung(S._dose("vegas"))
    if rung:
        assert S.is_star("vegas", {"vol_mult": rung[0]}) and not S.is_star("vegas", {"vol_mult": rung[0] - 0.01})


# ── every message carries its record ────────────────────────────────────────
def test_the_message_says_the_verdict_in_the_title_and_the_record_under_the_plan():
    """2026-10-02: a ⭐ that measured losing must not arrive looking like a
    high-quality pick — ⭐ proven · 🔎 unproven · ⚠️ measured losing."""
    tx, url = S.texts("zone", {"symbol": "SOL/USDT:USDT", "base": "SOL", "side": "long", "blue_sky": True,
                               "plan": {"entry": 150.0, "sl": 147.0, "tp": 159.0, "rr": 3}})
    t, b = tx["zh"]
    assert t == "🔎 做多 SOL · 供需區" and url == "/coin/SOL"                  # unproven
    assert "進場 150 · 停損 147（-2.0%） · 目標 159（+6.0%） · 3R" in b
    assert b.endswith("未證明：50 筆，每筆 -0.23R")
    tx, _ = S.texts("flip", {"symbol": "ZRO/USDT:USDT", "base": "ZRO", "side": "long", "full_setup": True,
                             "plan": {"entry": 2.0, "sl": 1.9, "tp": 2.3, "rr": 3}})
    assert tx["zh"][0].startswith("⚠️ 做多 ZRO") and "實測虧損" in tx["zh"][1]  # losing
    assert tx["en"][0] == "⚠️ Long ZRO · Resistance-to-support flip"


def test_a_proven_board_gets_the_star(evidence):
    evidence["flip"]["verdict"] = "proven"
    tx, _ = S.texts("flip", {"symbol": "ZRO/USDT:USDT", "base": "ZRO", "side": "long", "full_setup": True,
                             "plan": {"entry": 2.0, "sl": 1.9, "tp": 2.3, "rr": 3}})
    assert tx["zh"][0].startswith("⭐ 做多 ZRO")


def test_volume_and_oi_messages_say_what_they_are():
    tx, _ = S.texts("vegas", {"symbol": "BERA/USDT:USDT", "base": "BERA", "fire_px": 0.2524, "vol_mult": 7.2})
    assert "量能 7.2×" in tx["zh"][1] and "實測虧損" in tx["zh"][1]
    tx, url = S.texts("oi", {"symbol": "ETHFIUSDT", "state": "longs_opening", "oi_pct": 12.3, "px_pct": 2.1,
                             "span_h": 6, "quality": {"tier": "top"}})
    assert url == "/coin/ETHFI" and "新多單進場 · OI +12.3%（6 小時） · 價格 +2.1%" in tx["zh"][1]
    assert "4 小時後 -2.33%" in tx["zh"][1] and tx["zh"][0].startswith("⚠️")


# ── per-phone switches, once per signal ─────────────────────────────────────
@pytest.fixture
def phones(tmp_path, monkeypatch):
    for name in ("KEYS_FILE", "SUBS_FILE", "SENT_FILE", "LOG_FILE"):
        monkeypatch.setattr(W, name, str(tmp_path / f"{name}.json"))
    W.subscribe(SUB)
    W.subscribe({**SUB, "endpoint": "https://web.push.apple.com/p2"})
    sent = []

    def fake(**kw):
        sent.append((kw["subscription_info"]["endpoint"].rsplit("/", 1)[1], json.loads(kw["data"])["title"]))
    monkeypatch.setattr(W, "_send_one", lambda sub, payload, k, webpush=None, **kw:
                        (fake(subscription_info=sub, data=payload) or "ok"))
    return sent


def test_a_board_is_off_unless_proven_or_switched_on(phones, evidence):
    """2026-10-02: the ⭐ cuts measured losing or unproven going forward, so a
    phone gets a board only when its ⭐ is proven — or when the owner turns
    that board on in 📲 (the switch always wins)."""
    sig = {"symbol": "SOL/USDT:USDT", "base": "SOL", "side": "long", "full_setup": True, "ts": 1,
           "plan": {"entry": 1.0, "sl": 0.9, "tp": 1.3, "rr": 3}}
    S.offer("flip", sig, background=False)
    assert phones == []                                                  # losing → nobody by default
    assert W.set_prefs(SUB["endpoint"], {"flip": True})
    S.offer("flip", {**sig, "symbol": "B/USDT:USDT"}, background=False)
    assert [p for p, _t in phones] == ["p1"]                             # the one who opted in
    evidence["zone"]["verdict"] = "proven"
    phones.clear()
    S.offer("zone", {**sig, "blue_sky": True}, background=False)
    assert sorted(p for p, _t in phones) == ["p1", "p2"]                  # proven → on by default
    W.subscribe(SUB)                                                     # a refresh keeps the switch
    assert W.prefs_of(SUB["endpoint"]) == {"flip": True}


def test_one_push_per_coin_per_board_in_the_window(phones, evidence):
    """The first night sent TRX and MAGMA three times each."""
    evidence["zone"]["verdict"] = "proven"
    sig = {"symbol": "X/USDT:USDT", "base": "X", "side": "long", "blue_sky": True, "ts": 5,
           "plan": {"entry": 1.0, "sl": 0.9, "tp": 1.3, "rr": 3}}
    assert S.offer("zone", sig, background=False)
    assert not S.offer("zone", {**sig, "ts": 6}, background=False)      # same coin, new bar
    assert not S.offer("zone", {**sig, "symbol": "Y/USDT:USDT", "blue_sky": False}, background=False)
    assert S.offer("zone", {**sig, "symbol": "Y/USDT:USDT"}, background=False)
    assert len(phones) == 4


def test_garbage_never_raises():
    for b in list(S.BOARDS) + ["nope"]:
        assert S.offer(b, {"symbol": None, "plan": "x", "vol_mult": "big", "quality": None}) in (True, False)


def test_the_suite_never_pushes():
    assert S.offer("flip", {"full_setup": True, "symbol": "A/USDT:USDT"}, background=False) is False


def test_the_menu_has_a_switch_per_board_and_says_what_comes():
    idx = _src("templates", "index.html")
    assert "post('/api/push/prefs', {endpoint: SUB.endpoint, stars: p})" in idx
    assert "'/api/push/key?endpoint=' + encodeURIComponent(SUB.endpoint)" in idx
    import phone_notes
    assert "紀錄為正的策略" in phone_notes.test_texts({})["zh"][1] and "⭐ 最佳篩選" in phone_notes.test_texts({})["zh"][1]


def test_a_restart_does_not_re_alert_a_surge_already_announced():
    """2026-10-01: HEI and RE fired at 17:20 and again at 17:37, three
    minutes after a restart — the thrust cooldown lived only in memory. With
    phone pushes, every restart would have buzzed the same coins twice."""
    import time
    import vol_thrust as VT
    now = time.time()
    state = {}                                            # a fresh process
    VT.seed_cooldowns(state, {"recent": [{"symbol": "HEI/USDT:USDT", "fired_ts": now - 1020},
                                         {"symbol": "OLD/USDT:USDT", "fired_ts": now - 20 * 3600}]})
    assert now - state["last"]["HEI/USDT:USDT"] < VT.COOLDOWN_SEC            # still cooling down
    assert now - state["last"]["OLD/USDT:USDT"] > VT.COOLDOWN_SEC            # long free again
    state["last"]["NEW/USDT:USDT"] = now
    VT.seed_cooldowns(state, {"recent": [{"symbol": "NEW/USDT:USDT", "fired_ts": now - 50}]})
    assert state["last"]["NEW/USDT:USDT"] == now                             # never moved back
    src = open(os.path.join(APP, "strategy2_scanner.py"), encoding="utf-8").read()
    assert "seed_cooldowns(_THRUST_STATE, _THRUST_STORE)" in src
