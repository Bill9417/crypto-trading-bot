"""The quote cache must not make a visitor wait for a network call.

Two separate faults lived in one function. The TTL is 30s while the TW market
is open and the TWSE fetch takes about 2.4s, so a steady trickle of visitors
each paid the full fetch to render a 12KB page. Worse, `_lock` — one lock
shared by the tw/us/perp keys — was held ACROSS that call, so simultaneous
visitors to /tw, /us and /stocks queued behind each other instead of being
served from three independent caches.
"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import stocks_data  # noqa: E402


def _reset(key="tw", data=None, ts=0.0):
    stocks_data._cache[key] = {"ts": ts, "data": data, "error": None}
    stocks_data._refreshing.discard(key)


def test_a_cold_slot_still_fetches_inline():
    """With nothing cached there is nothing to serve, so the caller must wait —
    that case is not optimisable and must keep working."""
    _reset()
    got, err = stocks_data._cached("tw", 30, lambda: {"rows": [1]})
    assert got == {"rows": [1]} and err is None


def test_a_fresh_slot_does_not_fetch():
    _reset(data={"rows": ["cached"]}, ts=time.time())

    def boom():
        raise AssertionError("fetched despite a fresh cache")

    got, _ = stocks_data._cached("tw", 30, boom)
    assert got == {"rows": ["cached"]}


def test_a_stale_slot_serves_immediately_and_refreshes_behind(monkeypatch):
    monkeypatch.setattr(stocks_data, "BACKGROUND_REFRESH", True)
    _reset(data={"rows": ["old"]}, ts=time.time() - 999)
    started, release = threading.Event(), threading.Event()

    def slow():
        started.set()
        release.wait(5)
        return {"rows": ["new"]}

    t0 = time.time()
    got, _ = stocks_data._cached("tw", 30, slow)
    served_in = time.time() - t0
    assert got == {"rows": ["old"]}, "stale value was not served immediately"
    assert served_in < 0.5, f"caller waited {served_in:.2f}s on a stale hit"
    assert started.wait(3), "no background refresh was started"
    release.set()
    for _ in range(100):                      # let the refresh land
        if stocks_data._cache["tw"]["data"] == {"rows": ["new"]}:
            break
        time.sleep(0.02)
    assert stocks_data._cache["tw"]["data"] == {"rows": ["new"]}
    _reset()


def test_only_one_refresh_runs_per_key(monkeypatch):
    monkeypatch.setattr(stocks_data, "BACKGROUND_REFRESH", True)
    _reset(data={"rows": ["old"]}, ts=time.time() - 999)
    calls, release = [], threading.Event()

    def slow():
        calls.append(1)
        release.wait(5)
        return {"rows": ["new"]}

    for _ in range(5):
        stocks_data._cached("tw", 30, slow)
    release.set()
    time.sleep(0.3)
    assert len(calls) == 1, f"{len(calls)} concurrent refreshes for one key"
    _reset()


def test_the_lock_is_not_held_during_a_fetch():
    """The regression that made three visitors queue: a fetch for one key must
    not block a cache read for another."""
    _reset("tw", data={"rows": ["tw"]}, ts=time.time())
    _reset("us")
    other_ok = []

    def slow_us():
        # while this "network call" is in flight, a tw read must still return
        other_ok.append(stocks_data._cached("tw", 30, lambda: None)[0])
        return {"rows": ["us"]}

    stocks_data._cached("us", 30, slow_us)
    assert other_ok == [{"rows": ["tw"]}], \
        "a fetch for one key blocked a cached read of another"


def test_a_failed_refresh_keeps_the_stale_snapshot(monkeypatch):
    """A blip must not blank the page."""
    monkeypatch.setattr(stocks_data, "BACKGROUND_REFRESH", True)
    _reset(data={"rows": ["old"]}, ts=time.time() - 999)

    def dead():
        raise RuntimeError("TWSE down")

    got, _ = stocks_data._cached("tw", 30, dead)
    assert got == {"rows": ["old"]}
    time.sleep(0.3)
    assert stocks_data._cache["tw"]["data"] == {"rows": ["old"]}
    assert "TWSE down" in (stocks_data._cache["tw"]["error"] or "")
    _reset()
