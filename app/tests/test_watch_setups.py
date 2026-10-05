"""🎯 每日觀察清單 v2 — the S7 trigger board must say only what is true.

The board's headline claim is "this close fires S7". That is solved from
Wilder's averages rather than searched, so these tests check the algebra
against the module's own rsi()/sma() by brute force — a trigger that is off by
a tick would put a coin in the fire band that the sweep then does not fire.
"""
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import strategy7 as S7  # noqa: E402
import watch_setups as WS  # noqa: E402


def _walk(seed, n=260, drift=0.0015, vol=0.03):
    random.seed(seed)
    px, out = 100.0, []
    for _ in range(n):
        px *= 1 + random.gauss(drift, vol)
        out.append(px)
    return out


def _fires(closes):
    return closes[-1] > S7.sma(closes, S7.SMA_TREND) and \
        S7.rsi(closes, S7.RSI_LEN) < S7.RSI_MAX


def test_the_trigger_band_is_exactly_where_the_rule_fires():
    bad = 0
    for seed in range(60):
        cl = _walk(seed)
        b = S7.trigger(cl)
        lo, hi = min(cl[-1] * 0.6, b["floor"] * 0.9), cl[-1] * 1.2
        for j in range(600):
            c = lo + (hi - lo) * j / 599
            edge = min(abs(c - b["floor"]), abs(c - b["fire_below"]))
            if edge < 1e-6 * c:
                continue
            if _fires(cl + [c]) != (b["floor"] < c < b["fire_below"]):
                bad += 1
    assert bad == 0


def test_live_rsi_is_one_more_wilder_step():
    cl = _walk(7)
    b = S7.trigger(cl)
    for px in (cl[-1] * 0.9, cl[-1], cl[-1] * 1.05):
        assert abs(S7.live_rsi(cl[-1], b["au"], b["ad"], px) - S7.rsi(cl + [px], 2)) < 1e-9


def test_every_path_step_fires_and_a_gentler_slide_does_not():
    checked = 0
    for seed in range(30):
        cl = _walk(seed)
        for p in S7.path(cl):
            x = -p["daily_pct"]
            sim = list(cl)
            for _ in range(p["days"]):
                sim.append(sim[-1] * (1 - x / 100))
            assert _fires(sim), (seed, p)
            if x > 0.01:
                soft = list(cl)
                for _ in range(p["days"]):
                    soft.append(soft[-1] * (1 - (x - 0.01) / 100))
                assert S7.rsi(soft, 2) >= S7.RSI_MAX, (seed, p)
            checked += 1
    assert checked > 20


def _reading(cl, base="AAA"):
    r = S7.reading([[i, c, c, c, c, 1] for i, c in enumerate(cl)])
    r["base"], r["sym"] = base, f"{base}/USDT:USDT"
    return r


def test_no_live_price_means_no_live_claims():
    """A missing price is never dressed up as live: `live` stays None and
    `basis` says "close". Since 2026-10-05 the row is still PLACED, by its last
    daily close (the key expired and the board drew nothing) — the odds table
    was measured on closes, so a close-based distance is the very quantity it
    was built on, and the page says which close above the board."""
    r = _reading(_walk(3))
    row = WS._row(r, None, WS._odds())
    assert row["live"] is None and row["basis"] == "close"
    assert row["live_rsi"] == r["rsi"] and row["live_above"] == r["above_pct"]


def test_a_price_inside_the_band_is_the_fire_tier_and_carries_no_borrowed_odds():
    for seed in range(40):
        r = _reading(_walk(seed))
        if r["reachable"]:
            break
    row = WS._row(r, (r["fire_below"] + r["floor"]) / 2, WS._odds())
    assert row["in_band"] and WS._tier(row) == "fire"
    assert row["odds"] is None, "the table never measured the in-band state"


def test_below_trend_is_broken_and_has_no_odds():
    cl = _walk(11, drift=-0.004)
    r = _reading(cl)
    row = WS._row(r, cl[-1], WS._odds())
    assert WS._tier(row) == "broken" and row["odds"] is None


def test_the_odds_table_is_measured_and_monotone():
    """The table is what turns a distance into a rate. If it stops being
    monotone in the one-day distance, something upstream broke."""
    t = json.load(open(WS.ODDS_FILE))
    assert t["trend_days"] > 5000
    f1 = [t["buckets"][f"1d:{e}"]["f1"] for e in t["edges"][:-1]
          if f"1d:{e}" in t["buckets"]]
    assert f1 == sorted(f1, reverse=True), f1
    assert t["buckets"]["none"]["f4"] < 1


def test_readings_only_can_never_fire_or_record():
    import daily_sweep

    class Boom:
        TIMEFRAME, MIN_BARS = "1d", 10

        @staticmethod
        def reading(daily):
            return {"close": daily[-1][4]}

        @staticmethod
        def signal(daily):
            raise AssertionError("readings_only evaluated a signal")

    class Book:
        def load(self):
            raise AssertionError("readings_only touched the book")

    class Client:
        def fetch_ohlcv(self, *a, **k):
            return [[0, 1, 1, 1, 1, 1], [86400000, 2, 2, 2, 2, 1]]

    import tempfile
    d = tempfile.mkdtemp()

    def on_fire(*a):
        raise AssertionError("readings_only reached on_fire")

    sw = daily_sweep.DailySweep(tag="t", detector=Boom, book=Book(),
                                state_file=d + "/s.json", on_fire=on_fire,
                                pace_sec=0)
    sw._universe = {"ts": 9e18, "syms": ["AAA/USDT:USDT"]}
    assert sw.readings_only(Client(), now_ts=10 * 86400) == 1
    assert json.load(open(d + "/s.json"))["readings"][0]["base"] == "AAA"


def test_a_held_coin_still_reports_its_reading():
    """Its exit level is the most useful number on the board for a held coin,
    and the sweep used to skip held coins before reading them."""
    import daily_sweep

    seen = []

    class Det:
        TIMEFRAME, MIN_BARS = "1d", 1

        @staticmethod
        def reading(daily):
            return {"close": 1}

        @staticmethod
        def signal(daily):
            seen.append("signal")
            return {}

    class Book:
        def load(self):
            return {"rows": [{"ticker": "AAA", "exit_price": None}]}

    class Client:
        def fetch_ohlcv(self, *a, **k):
            return [[0, 1, 1, 1, 1, 1]]

    import tempfile
    sw = daily_sweep.DailySweep(tag="t", detector=Det, book=Book(),
                                state_file=tempfile.mkdtemp() + "/s.json",
                                on_fire=None, pace_sec=0)
    sw._universe = {"ts": 9e18, "syms": ["AAA/USDT:USDT"]}
    out = sw.sweep(Client(), now_ts=10 * 86400)
    assert [r["base"] for r in out["readings"]] == ["AAA"]
    assert seen == [], "a held coin must not be evaluated for a second entry"


def test_the_board_reads_bybit_never_the_binance_ticker():
    """S7's bands are Bybit closes; a Binance price against them is the
    cross-venue collision this repo has paid for before."""
    src = open(WS.__file__, encoding="utf-8").read()
    assert "rest_client" not in src and "import app" not in src
    assert "strategy3_exec" in src


def test_the_api_needs_a_login():
    import app as APP
    c = APP.app.test_client()
    r = c.get("/api/setups")
    assert r.status_code in (302, 401)


def test_the_board_ranks_fire_then_measured_odds():
    rows = []
    for seed in range(40):
        r = _reading(_walk(seed), base=f"C{seed}")
        rows.append(r)
    prices = {r["sym"]: r["close"] for r in rows}
    import tempfile
    d = tempfile.mkdtemp()
    old = WS.STATE
    try:
        WS.STATE = d + "/s.json"
        json.dump({"readings": rows}, open(WS.STATE, "w"))
        b = WS.board(prices=prices)
    finally:
        WS.STATE = old
    order = ["fire", "near", "watch", "far", "slide", "out", "broken"]
    tiers = [order.index(r["tier"]) for r in b["rows"]]
    assert tiers == sorted(tiers)
    assert sum(b["counts"].values()) == len(rows) == b["universe"]
    assert math.isclose(b["next_close"] % 86400, 0)


# ── the evidence column (2026-09-27: "a huge blank" under the radar) ─────────

def test_recent_trades_mark_open_rows_live_and_never_invent_an_entry(monkeypatch):
    import strategy7_outcomes as O7
    import strategy9_outcomes as O9
    rows7 = [{"ticker": "AAA", "symbol": "AAA/USDT:USDT", "fired_ts": 3.0, "entry": 10.0,
              "exit_price": None, "net_pct": None},
             {"ticker": "BBB", "symbol": "BBB/USDT:USDT", "fired_ts": 2.0, "entry": None,
              "exit_price": None, "net_pct": None},
             {"ticker": "CCC", "symbol": "CCC/USDT:USDT", "fired_ts": 1.0, "entry": 5.0,
              "exit_price": 6.0, "net_pct": 19.79, "held_days": 4}]
    monkeypatch.setattr(O7, "load", lambda: {"rows": rows7})
    monkeypatch.setattr(O9, "load", lambda: {"rows": []})
    got = WS.recent_trades({"AAA/USDT:USDT": 11.0, "BBB/USDT:USDT": 99.0})
    by = {r["ticker"]: r for r in got}
    assert [r["ticker"] for r in got] == ["AAA", "BBB", "CCC"]          # newest first
    assert by["AAA"]["status"] == "open" and by["AAA"]["live_pct"] == 10.0
    assert by["BBB"]["status"] == "waiting" and by["BBB"]["live_pct"] is None
    assert by["CCC"]["status"] == "closed" and by["CCC"]["net_pct"] == 19.79


def test_the_odds_table_reads_nearest_first_and_pools_the_multi_day_rows():
    tab = WS.odds_table(WS._odds())
    one_day = [r for r in tab if r["kind"] == "1d"]
    assert [r["lo"] for r in one_day] == sorted(r["lo"] for r in one_day)
    assert one_day[-1]["hi"] is None                   # the open-ended last bucket
    nd = [r for r in tab if r["kind"] == "nd"]
    b = WS._odds()["buckets"]
    assert nd and nd[0]["n"] == sum(v["n"] for k, v in b.items() if k.startswith("nd:"))
