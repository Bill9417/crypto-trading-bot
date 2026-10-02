"""The suite never talks to the real Telegram, and never writes its ledgers.

2026-10-01: the command-router liveness test ran /clean as the owner. /clean
read the PRODUCTION sent-message ledger (app/tg_sent_log.json) and called the
real deleteMessage, with the real bot token, for every message 24–48h old —
the send stub covered _post_one only. It hung on the network and rewrote the
real ledger, from the pre-flight gate that runs on every restart. The owner's
rule since the test-DB incident: tests never touch production.
"""
import os

import pytest
import requests

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_no_request_reaches_the_telegram_api():
    for call in (lambda: requests.post("https://api.telegram.org/botX/deleteMessage", data={}, timeout=2),
                 lambda: requests.get("https://api.telegram.org/botX/getChat", timeout=2),
                 lambda: requests.Session().post("https://api.telegram.org/botX/pinChatMessage", timeout=2)):
        with pytest.raises(requests.ConnectionError):
            call()


def test_telegram_ledgers_and_command_state_are_not_the_real_files():
    import alert_prefs
    import price_alerts
    import telegram_utils
    import tg_commands
    for path in (telegram_utils.SENT_LOG, telegram_utils._AC_STATE, tg_commands.STATE_FILE,
                 alert_prefs.STORE_FILE, price_alerts.FILE):
        assert not os.path.abspath(path).startswith(APP_DIR + os.sep), path


def test_running_clean_from_the_router_touches_nothing_real():
    import tg_commands
    import paths
    real = paths.data("tg_sent_log.json")
    before = os.path.getmtime(real) if os.path.exists(real) else None
    tg_commands.handle("clean", "", owner=True)
    after = os.path.getmtime(real) if os.path.exists(real) else None
    assert before == after, "a test rewrote the production Telegram ledger"
