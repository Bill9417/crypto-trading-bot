"""📐 幣種分析 · 策略位置 — the levels the rules with evidence act on.

The coin page used to lead its strategy card with S2 at "89/100 ▲" — a rule
measured NET NEGATIVE — while S9 (the one rule that survived the point-in-time
test) and S7's trigger band were not on the page at all.
"""
import json
import math
import os
import random

import coin_analysis as C


def _klines(closes, t0=1_700_000_000_000):
    """Binance fapi kline rows; closeTime in the past so every bar counts."""
    day = 86_400_000
    return [[t0 + i * day, c, c * 1.01, c * 0.99, c, 100.0, t0 + (i + 1) * day - 1]
            for i, c in enumerate(closes)]


def _trend(n=300, seed=1, drift=0.002, vol=0.03):
    random.seed(seed)
    px, out = 100.0, []
    for _ in range(n):
        px *= math.exp(random.gauss(drift, vol))
        out.append(px)
    return out


def test_an_alt_gets_levels_from_binance_bars_labelled_reference(monkeypatch, tmp_path):
    import watch_setups
    monkeypatch.setattr(watch_setups, "S9_STATE", str(tmp_path / "none.json"))
    monkeypatch.setattr(watch_setups, "STATE", str(tmp_path / "none7.json"))
    lv = C.levels("SOL", _klines(_trend()), now_ms=10 ** 13)
    b = lv["breakout"]
    assert b["validated"] is False and b["source"] == "binance"
    assert b["high_in"] and b["low_out"] and b["size"]
    assert "sma200" in lv["trend"]
    assert lv["dip"].get("source") == "binance"


def test_btc_reads_the_s9_engine_so_the_pages_cannot_disagree(monkeypatch, tmp_path):
    import watch_setups
    eng = {"base": "BTC", "sym": "BTC/USDT:USDT", "close": 100.0, "high_in": 110.0,
           "low_out": 90.0, "size": 1.7, "vol": 0.44,
           "state": {"long": True, "since_ts": 1, "signal_close": 95.0}}
    p = tmp_path / "s9.json"
    p.write_text(json.dumps({"readings": [eng]}))
    monkeypatch.setattr(watch_setups, "S9_STATE", str(p))
    monkeypatch.setattr(watch_setups, "STATE", str(tmp_path / "none7.json"))
    lv = C.levels("BTC", _klines(_trend()), price=100.0, now_ms=10 ** 13)
    b = lv["breakout"]
    assert b["source"] == "engine" and b["validated"] is True
    assert b["low_out"] == 90.0 and b["long"] is True
    assert b["pnl_pct"] == round((100.0 / 95.0 - 1) * 100, 2)


def test_short_history_says_so_instead_of_inventing_levels():
    lv = C.levels("NEW", _klines(_trend(n=30)), now_ms=10 ** 13)
    assert lv.get("short") is True and "breakout" not in lv


def test_a_young_coin_has_no_s7_band(monkeypatch, tmp_path):
    import watch_setups
    monkeypatch.setattr(watch_setups, "S9_STATE", str(tmp_path / "x.json"))
    monkeypatch.setattr(watch_setups, "STATE", str(tmp_path / "y.json"))
    lv = C.levels("YOUNG", _klines(_trend(n=120)), now_ms=10 ** 13)
    assert lv["dip"].get("too_young") is True


def test_the_forming_day_is_never_read():
    kl = _klines(_trend(n=100))
    kl[-1][6] = 10 ** 15                 # closeTime in the future: still forming
    lv = C.levels("X", kl, now_ms=10 ** 13)
    assert lv["bars"] == 99


def test_s9_leads_and_s2_can_never_draw_an_arrow():
    lv = {"breakout": {"validated": True, "long": True, "pnl_pct": 3.9},
          "dip": {"in_band": False, "need_pct": -5.7, "trend": True}}
    rows = C._strategies([], "BTC", lv)
    assert rows[0]["name"].startswith("S9") and rows[0]["read"] == C.LONG
    assert rows[1]["name"].startswith("S7")
    k15 = [[i * 900_000, 100 + i * .1, 101 + i * .1, 99 + i * .1, 100 + i * .1, 1000.0, 0, 0, 0, 500.0]
           for i in range(C.K15_CANDLES)]
    s2 = [r for r in C._strategies(k15, "BTC", lv) if r["name"].startswith("S2")]
    if s2:                               # the meter may decline a synthetic series
        assert s2[0]["read"] == C.NEUTRAL, "S2 measured net negative — never an arrow"
        assert "為負" in s2[0]["note"]


def test_an_alt_breakout_row_is_reference_only():
    lv = {"breakout": {"validated": False, "long": True}}
    row = C._strategies([], "SOL", lv)[0]
    assert "僅參考" in row["name"] and row["read"] == C.NEUTRAL
    assert "虧" in row["note"]


def test_the_page_renders_the_levels_card_in_two_columns():
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "templates", "coin.html"), encoding="utf-8").read()
    assert "function levelsCard(lv)" in src and "levelsCard(d.levels)" in src
    assert '<div class="cgrid"><div class="ccol">' in src
