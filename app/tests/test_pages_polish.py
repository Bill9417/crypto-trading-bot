"""Polish on the pages beyond the dashboard (2026-09-29), each measured first."""
import os
import time

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _t(name):
    return open(os.path.join(APP, "templates", name), encoding="utf-8").read()


def test_market_is_served_from_a_snapshot_refreshed_in_the_background(monkeypatch):
    """Cold /market waited on seven outside feeds: 5.7 s / 4.1 s measured."""
    import app as A
    calls = []
    monkeypatch.setattr(A.market_intel, "market_intel",
                        lambda top_n=15: calls.append(1) or {"generated_at": len(calls)})
    monkeypatch.setattr(A, "_MARKET_SNAP", {"data": None, "ts": 0.0, "busy": False})
    first = A.market_snapshot()
    assert first == {"generated_at": 1} and len(calls) == 1      # built once, synchronously
    assert A.market_snapshot() == first and len(calls) == 1      # fresh: no fetch at all
    A._MARKET_SNAP["ts"] = time.time() - A.MARKET_SNAP_TTL - 1
    assert A.market_snapshot() == first                          # stale: served at once…
    for _ in range(50):
        if len(calls) == 2:
            break
        time.sleep(0.02)
    assert len(calls) == 2 and A._MARKET_SNAP["data"] == {"generated_at": 2}   # …refreshed behind


def test_importing_app_never_starts_the_market_warmup():
    src = open(os.path.join(APP, "app.py"), encoding="utf-8").read()
    i = src.index('if __name__ == "__main__":')
    assert "warm_market_snapshot()" in src[i:] and src.count("warm_market_snapshot()") == 2


def test_strategy2_recent_scores_come_from_the_server():
    """The sparkline filled only while the page stayed open — empty on every visit."""
    import strategy2_meter as M
    import app as A
    rows = [[i * 3_600_000, 100 + i % 7, 101 + i % 7, 99 + i % 7, 100 + (i % 11) - 5, 1000]
            for i in range(800)]
    monkeypatch_call = A.rest_client.call
    A.rest_client.call = lambda *a, **k: rows
    try:
        with A.app.test_request_context():
            d = A.api_strategy2.__wrapped__("BTC/USDT:USDT").get_json()
    finally:
        A.rest_client.call = monkeypatch_call
    assert len(d["recent"]) == 24
    assert d["recent"][-1]["score"] == M.compute_meter(rows[:-1])["score"]   # last CLOSED bar
    assert "d.recent" in _t("strategy2.html")


def test_tap_and_type_floors_on_strategy2_and_coin():
    s2, coin = _t("strategy2.html"), _t("coin.html")
    assert "min-height: 32px" in s2[s2.index(".sig-tv {"):][:300]
    assert ".rec .k { font-size: .68rem;" in s2 and ".rec .n { font-size: .68rem;" in s2
    assert ".pg-ax{font-size:.68rem;" in coin and ".pg-n{font-size:.68rem;" in coin
    assert "min-height:32px" in coin[coin.index(".tv-out {"):][:200]


def test_stocks_can_show_only_the_rows_with_a_perp():
    s = _t("stocks.html")
    assert 'id="perp-only"' in s and "r.perp_price != null" in s
    assert "localStorage.getItem('wolf.stocks.perpOnly')" in s
