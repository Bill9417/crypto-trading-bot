"""📲 phone_gate — the phone gets only engines whose forward record earned it.

Owner, 2026-09-30: 「My phone will just receive the best and high quality
signal」. What must hold:
  · an engine passes only on its OWN forward record: n ≥ the verdict floor and
    a 95% lower bound above zero after a market-order follower's cost;
  · observation boards never pass (no position was taken);
  · a passing engine's alert reaches the phone through the ledger's single
    alert funnel, with the plan and the evidence; a failing one's never does;
  · joining and leaving are each said once; the first run only records;
  · the suite never pushes and never writes the production state file.
"""
import os

import pytest

import alert_ledger
import forward_record
import phone_gate as G
import reality
import trade_costs as TC
import web_push as W

N = reality.MIN_N_FOR_VERDICT


def _e(key="s6", unit="pct", n=N, ci=(0.5, 2.0), cost=0.06, per=1.2, **k):
    return {"key": key, "zh": {"s6": "美股回檔", "zone": "供需區", "s5": "順勢回檔"}.get(key, key),
            "en": key, "unit": unit, "n": n, "ci": list(ci) if ci else None,
            "cost": cost, "per_trade": per, **k}


# ── the judgement ───────────────────────────────────────────────────────────
def test_the_follower_pays_the_taker_round_trip_the_books_use():
    assert G.FOLLOWER_RT_PCT == pytest.approx(2 * (TC.TAKER_FEE + TC.SLIPPAGE) * 100)
    assert G.follower_extra(_e(cost=0.06)) == pytest.approx(G.FOLLOWER_RT_PCT - 0.06)
    assert G.follower_extra(_e(cost=0.31)) == 0.0          # S5 already charges it
    assert G.follower_extra(_e(unit="R", cost=None)) == 0.0  # R books charge taker per trade


def test_too_few_trades_never_pass_however_good():
    j = G.judge(_e(n=N - 1, ci=(3.0, 9.0)))
    assert not j["ok"] and f"{N - 1}/{N}" in j["zh"]


def test_a_lower_bound_inside_the_follower_cost_does_not_pass():
    extra = G.FOLLOWER_RT_PCT - 0.06
    assert not G.judge(_e(ci=(extra - 0.01, 3.0)))["ok"]     # above 0, not above cost
    assert G.judge(_e(ci=(extra + 0.01, 3.0)))["ok"]


def test_an_interval_touching_zero_or_missing_or_unreadable_fails():
    assert not G.judge(_e(unit="R", ci=(-0.1, 0.4)))["ok"]
    assert not G.judge(_e(ci=None))["ok"]
    assert not G.judge(_e(n=None, error="boom"))["ok"]
    assert G.judge(_e(unit="R", ci=(0.02, 0.4), cost=None))["ok"]


def test_observation_boards_never_pass():
    assert not G.judge(_e(key="vegas", unit="horizon", n=10_000, ci=(5, 9)))["ok"]


def test_summary_names_the_nearest_when_nothing_passes():
    # 8 trades: below the trial floor too (TRIAL_MIN_N), so only "nearest"
    st = G.status({"engines": [_e(n=8, ci=(0.75, 7.76)), _e(key="zone", unit="R", n=1530,
                                                           ci=(-0.44, -0.27), cost=None)]})
    assert st["passing"] == [] and st["trial"] == []
    assert "目前沒有策略通過" in st["summary"]["zh"] and "美股回檔" in st["summary"]["zh"]
    assert f"8/{N}" in st["summary"]["zh"]
    # 18 positive trades with the interval above the follower's cost: on trial
    st = G.status({"engines": [_e(n=18, ci=(0.75, 7.76))]})
    assert st["trial"] == ["s6"] and f"試用中：美股回檔 18/{N}" in st["summary"]["zh"]
    st = G.status({"engines": [_e()]})
    assert st["passing"] == ["s6"] and "美股回檔" in st["summary"]["zh"]


# ── one alert → the phone ───────────────────────────────────────────────────
def test_the_message_carries_the_plan_and_the_evidence():
    """Action first (side + coin), then the plan with the stop and target as
    real distances from the entry, then the record that earned the push —
    in each phone's own language."""
    row = {"zh": "供需區", "en": "Supply/demand zone", "unit": "R", "n": 40, "per_trade": 0.21,
           "ci": [0.05, 0.37]}
    f = {"symbol": "SOL/USDT:USDT", "side": "long", "entry": 150.0, "sl": 147.0, "tp": 159.0, "rr": 3}
    t, b, u = G.message("zone", f, row)
    assert t == "🟢 做多 SOL · 供需區" and u == "/coin/SOL"
    assert "進場 150 · 停損 147（-2.0%） · 目標 159（+6.0%） · 3R" in b
    assert "紀錄 40 筆" in b and "+0.210R" in b and "[+0.050R, +0.370R]" in b
    t, b, _ = G.message("zone", f, row, lang="en")
    assert t == "🟢 Long SOL · Supply/demand zone"
    assert "Entry 150 · stop 147 (-2.0%) · target 159 (+6.0%)" in b and "Record: 40 trades" in b
    t, _, _ = G.message("zone", {**f, "side": "short"}, row)
    assert t.startswith("🔴 做空 SOL")
    row = {"zh": "美股回檔", "en": "US pullback", "unit": "pct", "n": 31, "per_trade": 2.0, "ci": [0.6, 3.4]}
    t, b, u = G.message("s6", {"ticker": "AMZN", "side": "long", "signal_close": 180.5}, row)
    assert "下一根日線收盤" in b and "180.5" in b and u == "/performance"
    t, b, u = G.message("s5", {"symbol": "ETH/USDT:USDT", "entry": 2500.0, "due_ts": 1.8e9},
                        {**row, "zh": "順勢回檔"})
    assert "沒有停損" in b and "2,500" in b


@pytest.fixture
def phone(tmp_path, monkeypatch):
    for name in ("KEYS_FILE", "SUBS_FILE", "SENT_FILE"):
        monkeypatch.setattr(W, name, str(tmp_path / f"{name}.json"))
    monkeypatch.setattr(G, "STATE_FILE", str(tmp_path / "gate.json"))
    W.subscribe({"endpoint": "https://web.push.apple.com/x", "keys": {"p256dh": "B", "auth": "a"}})
    got = []
    monkeypatch.setattr(W, "notify_once", lambda key, title, body, url="/", **k:
                        got.append((key, title, body, url)) or True)
    return got


def test_a_passing_engines_alert_reaches_the_phone_and_a_failing_ones_does_not(phone, monkeypatch):
    monkeypatch.setattr(G, "_board", lambda: {"engines": [
        _e(), _e(key="zone", unit="R", n=1530, ci=(-0.44, -0.27), cost=None)]})
    assert G.offer("s6", {"key": "s6|AMZN|1", "ticker": "AMZN", "signal_close": 180.0},
                   background=False)
    assert not G.offer("zone", {"key": "zone|X|1", "symbol": "X/USDT:USDT"}, background=False)
    assert not G.offer("vegas", {"key": "v|X|1"}, background=False)
    assert [p[0] for p in phone] == ["gate:s6|AMZN|1"]


def test_every_books_alert_goes_through_the_gate_via_the_ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(alert_ledger, "LEDGER_FILE", str(tmp_path / "ledger.jsonl"))
    seen = []
    monkeypatch.setattr(G, "offer", lambda book, fields, **k: seen.append((book, fields.get("key"))))
    alert_ledger.append("alert", book="s6", key="s6|AMZN|1")
    alert_ledger.append("outcome", book="s6", key="s6|AMZN|1", net_pct=1.0)
    assert seen == [("s6", "s6|AMZN|1")]


def test_the_gate_and_the_ledger_name_books_the_same_way():
    keys = {e[0] for e in forward_record.ENGINES}
    import strategy6_outcomes
    import strategy7_outcomes
    import strategy8_outcomes
    import strategy9_outcomes
    for m, k in ((strategy6_outcomes, "s6"), (strategy7_outcomes, "s7"),
                 (strategy8_outcomes, "s8"), (strategy9_outcomes, "s9")):
        assert m._BOOK.prefix == k and k in keys
    assert {"s5", "zone", "flip"} <= keys
    src = {n: open(os.path.join(os.path.dirname(G.__file__), n), encoding="utf-8").read()
           for n in ("strategy5_outcomes.py", "zone_outcomes.py")}
    assert 'book="s5"' in src["strategy5_outcomes.py"] and 'book="zone"' in src["zone_outcomes.py"]


# ── joins and leaves, said once ─────────────────────────────────────────────
def test_first_run_records_then_a_join_and_a_leave_are_each_said_once(phone):
    said = []
    send = lambda t, b: said.append(t)   # noqa: E731
    off = {"engines": [_e(n=18, ci=(0.75, 7.76))]}
    on = {"engines": [_e()]}
    assert G.tick(1000.0, board=on, send=send) == []                  # first run: record only
    assert G.tick(2000.0, board=on, send=send) == []                  # no change
    later = 2000.0 + G.NOTICE_GAP_SEC
    assert G.tick(later, board=off, send=send) == ["⛔ 美股回檔 停止送到手機"]
    assert G.tick(later + 60, board=on, send=send) == []              # inside the gap
    assert G.tick(later + 2 * G.NOTICE_GAP_SEC, board=off, send=send) == []   # already off
    assert G.tick(later + 3 * G.NOTICE_GAP_SEC, board=on, send=send) == ["✅ 美股回檔 的訊號開始送到手機"]
    assert said == ["⛔ 美股回檔 停止送到手機", "✅ 美股回檔 的訊號開始送到手機"]


def test_the_suite_never_pushes_or_writes_production_state():
    assert G.STATE_FILE == G._DEFAULT_STATE_FILE
    assert G.tick(board={"engines": [_e()]}) == []
    assert G.offer("s6", {"key": "k"}, background=False) is False


def test_the_scanner_ticks_the_gate():
    src = open(os.path.join(os.path.dirname(G.__file__), "strategy2_scanner.py"),
               encoding="utf-8").read()
    assert "phone_gate.tick()" in src


def test_a_wholly_negative_record_is_named_as_negative():
    j = G.judge(_e(key="zone", unit="R", n=1530, ci=(-0.44, -0.27), cost=None))
    assert not j["ok"] and "為負" in j["zh"]
