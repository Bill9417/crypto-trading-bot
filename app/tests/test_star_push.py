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
def test_a_zone_star_carries_the_plan_and_the_books_record(monkeypatch):
    import zone_outcomes as Z
    monkeypatch.setattr(Z, "web_view", lambda: {"stats": {
        "blue": {"n": 51, "exp": -0.063, "ci": [-0.58, 0.45]}, "all": {"n": 1561, "exp": -0.357}}})
    tx, url = S.texts("zone", {"symbol": "SOL/USDT:USDT", "base": "SOL", "side": "long", "blue_sky": True,
                               "plan": {"entry": 150.0, "sl": 147.0, "tp": 159.0, "rr": 3}})
    t, b = tx["zh"]
    assert t == "⭐ 做多 SOL · 供需區" and url == "/coin/SOL"
    assert "進場 150 · 停損 147（-2.0%） · 目標 159（+6.0%） · 3R" in b
    assert "實盤 51 筆 -0.06R/筆（全部 -0.36R），區間含 0 —— 還沒證明會賺" in b
    assert tx["en"][0] == "⭐ Long SOL · Supply/demand zone" and "interval includes 0" in tx["en"][1]


def test_a_flip_star_shows_the_replay_and_the_live_book():
    tx, _ = S.texts("flip", {"symbol": "ZRO/USDT:USDT", "base": "ZRO", "side": "long", "full_setup": True,
                             "plan": {"entry": 2.0, "sl": 1.9, "tp": 2.3, "rr": 3}})
    b = tx["zh"][1]
    assert "回放" in b and "實盤全部" in b and "分不出來" in b


def test_volume_and_oi_stars_say_what_they_are():
    tx, _ = S.texts("vegas", {"symbol": "BERA/USDT:USDT", "base": "BERA", "fire_px": 0.2524, "vol_mult": 7.2})
    assert "量能 7.2×" in tx["zh"][1] and "觀察用" in tx["zh"][1]
    tx, url = S.texts("oi", {"symbol": "ETHFIUSDT", "state": "longs_opening", "oi_pct": 12.3, "px_pct": 2.1,
                             "span_h": 6, "quality": {"tier": "top"}})
    assert url == "/coin/ETHFI" and "新多單進場 · OI +12.3%（6 小時） · 價格 +2.1%" in tx["zh"][1]
    assert "篩選條件，不是勝率" in tx["zh"][1] and "a filter, not a win rate" in tx["en"][1]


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


def test_every_board_is_on_until_switched_off(phones):
    sig = {"symbol": "SOL/USDT:USDT", "base": "SOL", "side": "long", "full_setup": True, "ts": 1,
           "plan": {"entry": 1.0, "sl": 0.9, "tp": 1.3, "rr": 3}}
    assert S.offer("flip", sig, background=False)
    assert sorted(p for p, _t in phones) == ["p1", "p2"]
    assert W.set_prefs(SUB["endpoint"], {"flip": False})
    phones.clear()
    assert S.offer("flip", {**sig, "ts": 2}, background=False)
    assert [p for p, _t in phones] == ["p2"]                             # p1 switched flips off
    assert W.prefs_of(SUB["endpoint"]) == {"flip": False}
    W.subscribe(SUB)                                                     # a refresh keeps the switch
    assert W.prefs_of(SUB["endpoint"]) == {"flip": False}


def test_one_signal_is_one_push_and_a_non_star_is_none(phones):
    sig = {"symbol": "X/USDT:USDT", "base": "X", "side": "long", "blue_sky": True, "ts": 5,
           "plan": {"entry": 1.0, "sl": 0.9, "tp": 1.3, "rr": 3}}
    assert S.offer("zone", sig, background=False)
    assert not S.offer("zone", sig, background=False)                    # the same signal again
    assert not S.offer("zone", {**sig, "ts": 6, "blue_sky": False}, background=False)
    assert len(phones) == 2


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
    assert "⭐ 高品質" in phone_notes.test_texts({})["zh"][1]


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
