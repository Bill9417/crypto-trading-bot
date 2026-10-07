"""🔑 An expired trading key stops trading — never the signals or the boards.

2026-10-05: the Bybit API key expired at 14:43 (retCode 33004). The keyed ccxt
client refused even PUBLIC calls with it, so the S5 sweep and settles, the
Bybit zone sweep and the S7/👑 boards' live prices all stopped; the watch board
drew an empty chart and 0 / 0 / 0 with its explanation at the bottom, and
nothing told the owner — he found out from a screenshot eight hours later.
What must hold:
  · strategy3_exec.client() routes account actions to the keyed client and
    everything else (tickers, candles, markets) to a client with no key;
  · with no live price the board places every coin by its last daily close,
    says so per row, and never claims a live number;
  · the watchdog tells the phone ONCE when Bybit refuses the key, never for a
    network error, and again when it works.
"""
import json

import pytest

import strategy3_exec as X
import watch_setups as WS
import watchdog as W


# ── the client: account vs market data ──────────────────────────────────────
class _Probe:
    def __init__(self, tag):
        self.tag = tag

    def __getattr__(self, name):
        return f"{self.tag}:{name}"


def test_market_data_never_touches_the_key_and_account_calls_always_do(monkeypatch):
    monkeypatch.setattr(X, "keyed", lambda: _Probe("keyed"))
    monkeypatch.setattr(X, "public", lambda: _Probe("public"))
    h = X._HANDLE
    for name in ("fetch_tickers", "fetch_ticker", "fetch_ohlcv", "fetch_funding_rate_history",
                 "load_markets", "markets", "market", "amount_to_precision", "parse8601"):
        assert getattr(h, name) == f"public:{name}", name
    for name in ("fetch_balance", "fetch_positions", "create_order", "cancel_order", "set_leverage",
                 "fetch_open_orders", "private_get_v5_position_closed_pnl", "privateGetV5PositionList"):
        assert getattr(h, name) == f"keyed:{name}", name


# ── the board without live prices ───────────────────────────────────────────
def _reading(**k):
    r = {"base": "AAA", "sym": "AAA/USDT:USDT", "close": 10.0, "rsi": 12.0, "above_pct": 8.0,
         "fire_below": 9.5, "floor": 9.0, "reachable": True, "exit_above": 11.0, "vol20": 3.0,
         "sma": 9.2, "au": 0.2, "ad": 0.3, "path": []}
    r.update(k)
    return r


def test_with_no_live_price_a_row_is_placed_by_its_last_close_and_says_so():
    row = WS._row(_reading(), None, {})
    assert row["basis"] == "close" and row["live"] is None, "a close must never be labelled live"
    assert row["live_rsi"] == 12.0 and row["live_above"] == 8.0, "the reading's own numbers at that close"
    assert row["need_pct"] == pytest.approx(-5.0) and row["z1"] is not None
    live = WS._row(_reading(), 9.8, {})
    assert live["basis"] == "live" and live["live"] == 9.8


# ── the watchdog's key check ────────────────────────────────────────────────
def test_only_bybits_own_refusal_is_called_a_key_problem(monkeypatch):
    def boom(msg):
        def f():
            raise RuntimeError(msg)
        return f
    monkeypatch.setattr(X, "keyed", boom('bybit {"retCode":33004,"retMsg":"Your api key has expired."}'))
    assert W.bybit_key_problem() == "已過期"
    monkeypatch.setattr(X, "keyed", boom("HTTPSConnectionPool: Read timed out"))
    assert W.bybit_key_problem() == "", "a network error must never be reported as an expired key"


@pytest.fixture
def wd(monkeypatch, tmp_path):
    monkeypatch.setattr(W, "STATE_FILE", str(tmp_path / "wd.json"))
    for flag, v in (("WATCH_TUNNEL", False), ("WATCH_PUBLIC", False), ("WATCH_STALE", False),
                    ("WATCH_BYBIT_KEY", True), ("CHECK_SEC", 0), ("KEY_CHECK_SEC", 0)):
        monkeypatch.setattr(W, flag, v)
    monkeypatch.setattr(W, "_ps", lambda: "\n".join(f"python -u {s}" for s in W.EXPECTED))
    import telegram_utils
    sent = []
    monkeypatch.setattr(telegram_utils, "send_message", lambda msg, **k: sent.append(msg) or True)
    phone = []
    monkeypatch.setattr(W, "_phone", lambda stage, name, since=None, **k: phone.append((stage, name)))
    key = {"why": "已過期"}
    monkeypatch.setattr(W, "bybit_key_problem", lambda: key["why"])
    return {"phone": phone, "sent": sent, "key": key, "state": tmp_path / "wd.json"}


def test_an_expired_key_reaches_the_phone_once_with_the_fix_and_its_recovery(wd):
    W.tick("strategy2_scanner.py")
    W.tick("strategy2_scanner.py")
    assert wd["phone"] == [("down", "bybit_key")]
    assert any("API 管理" in m and ".env" in m for m in wd["sent"]), "Telegram must carry the fix"
    wd["key"]["why"] = ""
    W.tick("strategy2_scanner.py")
    assert wd["phone"] == [("down", "bybit_key"), ("up", "bybit_key")]


def test_the_key_is_checked_on_its_own_cadence_not_every_tick(wd, monkeypatch):
    calls = []
    monkeypatch.setattr(W, "KEY_CHECK_SEC", 1800)
    monkeypatch.setattr(W, "bybit_key_problem", lambda: calls.append(1) or "")
    W.tick("strategy2_scanner.py")
    W.tick("strategy2_scanner.py")
    assert len(calls) == 1 and json.loads(wd["state"].read_text())["bybit_key"]["why"] == ""


def test_the_phone_note_names_the_fix():
    import phone_notes
    t = phone_notes.down_texts("bybit_key", 0)
    assert "Bybit" in t["zh"][0] and ".env" in t["zh"][1] and ".env" in t["en"][1]


def test_a_restarted_watchdog_rechecks_the_key_at_once(wd, monkeypatch):
    """The owner renews the key and restarts: a result from before the restart
    is about the OLD key and must not hold the recovery back for 30 minutes."""
    calls = []
    monkeypatch.setattr(W, "KEY_CHECK_SEC", 1800)
    monkeypatch.setattr(W, "bybit_key_problem", lambda: calls.append(1) or "")
    W.tick("strategy2_scanner.py")                      # this process's first check
    st = json.loads(wd["state"].read_text())
    st["bybit_key"] = {"ts": st["bybit_key"]["ts"], "why": "已過期"}   # as an old process left it
    wd["state"].write_text(json.dumps(st))
    monkeypatch.setattr(W, "_STARTED", st["bybit_key"]["ts"] + 1)    # …and then a restart
    W.tick("strategy2_scanner.py")
    assert len(calls) == 2 and json.loads(wd["state"].read_text())["bybit_key"]["why"] == ""


def test_the_key_reminder_is_twice_a_day_not_hourly(wd, monkeypatch):
    W.tick("strategy2_scanner.py")
    key_msgs = lambda: [m for m in wd["sent"] if "Bybit API 金鑰" in m]   # noqa: E731
    assert len(key_msgs()) == 1
    st = json.loads(wd["state"].read_text())
    st["last_alert"]["bybit_key"] -= 2 * 3600                          # two hours on
    wd["state"].write_text(json.dumps(st))
    W.tick("strategy2_scanner.py")
    assert len(key_msgs()) == 1, "an hourly reminder for something only the owner can fix"
    st = json.loads(wd["state"].read_text())
    st["last_alert"]["bybit_key"] -= 11 * 3600                         # thirteen hours on
    wd["state"].write_text(json.dumps(st))
    W.tick("strategy2_scanner.py")
    assert len(key_msgs()) == 2
    assert wd["phone"] == [("down", "bybit_key")], "the phone still hears once"
