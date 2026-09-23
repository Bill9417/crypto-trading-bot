"""An exchange dropping a long-lived socket is routine — _run_ws reconnects in
10s. websocket-client logs it at ERROR, and 173 of those lines in app.log were
burying the real errors. The drop is demoted to INFO (kept, not deleted), and
anything else the library says at ERROR stays an ERROR."""
import logging

import liquidations as L


def _record(msg, level=logging.ERROR):
    return logging.LogRecord("websocket", level, __file__, 1, msg, None, None)


def test_a_routine_drop_is_demoted_to_info_not_dropped():
    f = L._RoutineDropIsInfo()
    for msg in ("Connection to remote host was lost. - goodbye",
                "ping/pong timed out - goodbye"):
        r = _record(msg)
        assert f.filter(r) is True           # still logged
        assert r.levelno == logging.INFO and r.levelname == "INFO"


def test_any_other_websocket_error_stays_an_error():
    r = _record("Handshake status 403 Forbidden")
    assert L._RoutineDropIsInfo().filter(r) is True
    assert r.levelno == logging.ERROR


def test_the_filter_is_installed_and_reconnects_are_reported():
    assert any(isinstance(f, L._RoutineDropIsInfo)
               for f in logging.getLogger("websocket").filters)
    assert set(L.snapshot()["reconnects"]) == {"binance", "bybit", "okx"}
