"""A muted alert type is not a failed send.

send_message() drops a muted kind and returns False — the same False as a
send Telegram rejected. The S2 digest logged every muted digest as FAILED:
405 lines between 2026-09-19 and 09-28, not one of them a real send error,
because the 's2' kind has been muted by default since 09-05. The bot's RSI
batch said "send failed … will retry next scan" for the same reason, and the
retry it promised does not exist. A log that cries FAILED on a setting is a
log nobody reads the day something really fails.
"""
import strategy2_scanner as SC


def test_a_muted_digest_is_reported_as_muted(monkeypatch):
    import alert_prefs
    import telegram_utils
    monkeypatch.setattr(alert_prefs, "is_muted", lambda k: k == "s2")
    monkeypatch.setattr(SC, "digest_worthy", lambda s: True)
    sent = []
    monkeypatch.setattr(telegram_utils, "send_message",
                        lambda *a, **k: sent.append(1) or False)
    assert SC._send_digest([{"symbol": "X/USDT:USDT"}]) == "muted"
    assert sent == []


def test_an_unmuted_digest_that_telegram_rejects_is_still_failed(monkeypatch):
    import alert_prefs
    import telegram_utils
    monkeypatch.setattr(alert_prefs, "is_muted", lambda k: False)
    monkeypatch.setattr(SC, "digest_worthy", lambda s: True)
    monkeypatch.setattr(SC, "_digest_text", lambda rows: "x")
    monkeypatch.setattr(telegram_utils, "send_message", lambda *a, **k: False)
    assert SC._send_digest([{"symbol": "X/USDT:USDT"}]) == "failed"


def test_the_scanner_logs_a_muted_digest_without_the_word_failed():
    src = open("strategy2_scanner.py", encoding="utf-8").read()
    i = src.index('if outcome == "muted":')
    assert "FAILED" not in src[i:i + 200]


def test_the_rsi_batch_says_muted_and_never_promises_a_retry(monkeypatch, capsys):
    import alert_prefs
    import bot
    monkeypatch.setattr(alert_prefs, "is_muted", lambda k: k == "rsi")
    sent = []
    monkeypatch.setattr(bot, "send_message", lambda *a, **k: sent.append(1) or True)
    alerts = [{"symbol": "X/USDT:USDT", "timeframe": "1h", "rsi": 8.0,
               "candle_close_price": 1.0, "trigger": "oversold"}]
    assert bot.send_batch_alerts(alerts) == 0
    assert sent == []
    out = capsys.readouterr().out
    assert "muted" in out and "retry" not in out
    import re
    src = open("bot.py", encoding="utf-8").read()
    assert not re.search(r'print\([^\n]*will retry', src), \
        "a print still promises a retry that does not exist"
