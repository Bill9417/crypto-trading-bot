"""₿ BTC's move, travelling with every trade.

The forward book's ONLY positive hour was the hour BTC rose 0.61%; the other
five were negative. A book that cannot answer "does this earn when BTC is not
going up" cannot tell an edge from beta — and on a few days of data it will
always look like whichever way the market happened to go.
"""
import os

import pytest

import btc_context as B
import trade_log as L

HOUR = 3600
# HOUR-ALIGNED. 1_700_000_000 is not: it sits 800s into its hour, so `T0` and
# `T0 + HOUR - 1` land in DIFFERENT buckets and a fixture built on it asserts
# the opposite of what it means to.
T0 = 1_700_000_000 // HOUR * HOUR


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "STORE_FILE", str(tmp_path / "btc.json"))
    yield


class _Client:
    def __init__(self, rows):
        self.rows = rows
        self.asked = []

    def call(self, method, symbol, tf, since, limit):
        self.asked.append((method, symbol, tf, limit))
        return self.rows


def _candles(specs, t0=T0):
    """[(hour_index, pct_move)] → 1h ohlcv."""
    out = []
    for i, pct in specs:
        o = 100.0
        c = o * (1 + pct / 100)
        out.append([(t0 + i * HOUR) * 1000, o, max(o, c), min(o, c), c, 1])
    return out


def test_a_missing_hour_is_none_not_flat():
    """A reading that does not exist, written as a neutral default, asserts
    that BTC did not move — a claim about the market made by its absence.
    This repo has now shipped that mistake five times."""
    assert B.change_at(T0) is None
    assert B.bucket(None) == "unknown"
    assert B.bucket(0.0) == "flat"      # measured zero IS flat


def test_the_hour_is_keyed_by_its_open_not_its_close():
    """A trade at 16:59 belongs to the 16:00 hour it fired IN, not to the one
    that had just finished."""
    B.tick(_Client(_candles([(0, +1.0)])))
    t0 = T0
    assert B.change_at(t0) == pytest.approx(1.0)
    assert B.change_at(t0 + HOUR - 1) == pytest.approx(1.0)
    assert B.change_at(t0 + HOUR) is None


def test_a_quiet_hour_is_not_a_direction():
    """Without a band a 0.02% drift becomes "BTC was falling" and the book
    splits on noise."""
    assert B.FLAT_PCT > 0
    assert B.bucket(B.FLAT_PCT / 2) == "flat"
    assert B.bucket(-B.FLAT_PCT / 2) == "flat"
    assert B.bucket(B.FLAT_PCT) == "up"
    assert B.bucket(-B.FLAT_PCT) == "down"


def test_the_web_path_never_fetches():
    """The /trades page must not wait on an exchange, and a page that fell
    back to "flat" on a failed fetch would assert a market condition nobody
    observed. The scanner refreshes; the reader reads."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "btc_context.py"), encoding="utf-8") as f:
        src = f.read()
    body = src[src.index("def change_at("):src.index("def bucket(")]
    assert "client" not in body and "fetch" not in body
    with open(os.path.join(here, "strategy2_scanner.py"), encoding="utf-8") as f:
        assert "btc_context.tick(client)" in f.read(), \
            "nothing refreshes the cache, so it is empty forever"


def test_the_refresh_paces_itself():
    c = _Client(_candles([(0, +1.0)]))
    B.tick(c, now_ts=1_000_000)
    assert len(c.asked) == 1
    B.tick(c, now_ts=1_000_000 + 5)          # far inside the refresh window
    assert len(c.asked) == 1, "it re-fetched on every call"
    B.tick(c, now_ts=1_000_000 + B.REFRESH_SEC + 1)
    assert len(c.asked) == 2


def test_every_variant_is_split_by_what_btc_was_doing():
    B.tick(_Client(_candles([(0, +1.0), (1, -1.0), (2, 0.0)])))
    t0 = T0
    rows = []
    for i, (h, r) in enumerate(((0, 2.0), (1, -1.0), (2, 1.5), (1, -1.0))):
        rows.append({"key": f"K{i}", "source": "zone", "base": f"C{i}",
                     "symbol": f"C{i}/USDT:USDT", "side": "long",
                     "entry": 10.0, "sl": 9.0, "tp": 12.0, "stop_pct": 2.0,
                     "blue_sky": True, "room_pct": None, "tunnel": "above",
                     "segment": "blue", "fired_ts": t0 + h * HOUR + 60,
                     "exit_ts": t0 + h * HOUR + 600, "outcome": "tp" if r > 0 else "sl",
                     "r": r, "r_gross": r, "cost_r": 0.0})
    b = L.board(store={"rows": rows, "since": 0.0}, source="zone")
    btc = b["variants"]["all"]["btc"]
    assert btc["up"]["n"] == 1 and btc["up"]["exp"] == pytest.approx(2.0)
    assert btc["down"]["n"] == 2 and btc["down"]["exp"] == pytest.approx(-1.0)
    assert btc["flat"]["n"] == 1


def test_a_bucket_with_no_trades_says_so_rather_than_scoring_zero():
    """"Never traded a falling hour" and "breaks even in falling hours" are
    different facts, and only one of them is about the strategy."""
    B.tick(_Client(_candles([(0, +1.0)])))
    t0 = T0
    rows = [{"key": "K", "source": "zone", "base": "C", "symbol": "C/USDT:USDT",
             "side": "long", "entry": 10.0, "sl": 9.0, "tp": 12.0,
             "stop_pct": 2.0, "blue_sky": True, "room_pct": None,
             "tunnel": "above", "segment": "blue", "fired_ts": t0 + 60,
             "exit_ts": t0 + 600, "outcome": "tp", "r": 2.0, "r_gross": 2.0,
             "cost_r": 0.0}]
    btc = L.board(store={"rows": rows, "since": 0.0},
                  source="zone")["variants"]["all"]["btc"]
    assert btc["down"]["n"] == 0 and btc["down"]["exp"] is None


def test_the_card_shows_the_split():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "trades.html"),
              encoding="utf-8") as f:
        html = f.read()
    assert "btcRow(v.btc)" in html and "function btcRow(" in html
    assert "T.btcBucket" in html and "T.btcNone" in html
    assert ".tl-btc-cell" in html


def test_a_candle_that_does_not_open_on_the_hour_is_still_found():
    """Exchange 1h candles do open on the hour, so an unfloored key happens to
    work — until a venue, a backfill or a fixture hands over one that does
    not. Then every lookup silently misses and every trade reads "unknown",
    which is indistinguishable from "the cache is cold"."""
    off = [[(T0 + 900) * 1000, 100.0, 101.0, 100.0, 101.0, 1]]   # 15m past
    B.tick(_Client(off))
    assert B.change_at(T0 + 900) == pytest.approx(1.0)
    assert B.change_at(T0) == pytest.approx(1.0), \
        "the reading was filed under a key no lookup can reach"


def test_each_bucket_reports_its_own_wins_and_losses():
    """A cell showing an average and a count reads as an OUTCOME split: the
    owner saw "停損 9" beside "BTC 下跌 -1.41R 2" and asked why nine losses had
    become two. They had not — 7 of the 9 were in RISING hours. The buckets
    group by what the MARKET did."""
    B.tick(_Client(_candles([(0, +1.0), (1, -1.0)])))
    rows = []
    for i, (h, r) in enumerate(((0, 2.0), (0, -1.0), (0, -1.0), (1, -1.0))):
        rows.append({"key": f"K{i}", "source": "zone", "base": f"C{i}",
                     "symbol": f"C{i}/USDT:USDT", "side": "long",
                     "entry": 10.0, "sl": 9.0, "tp": 12.0, "stop_pct": 2.0,
                     "blue_sky": True, "room_pct": None, "tunnel": "above",
                     "segment": "blue", "fired_ts": T0 + h * HOUR + 60,
                     "exit_ts": T0 + h * HOUR + 600,
                     "outcome": "tp" if r > 0 else "sl",
                     "r": r, "r_gross": r, "cost_r": 0.0})
    b = L.board(store={"rows": rows, "since": 0.0}, source="zone")
    v = b["variants"]["all"]
    btc = v["btc"]
    assert btc["up"]["wins"] == 1 and btc["up"]["losses"] == 2
    assert btc["down"]["wins"] == 0 and btc["down"]["losses"] == 1
    # the buckets must reconcile with the headline, or one of them is lying
    total_losses = sum(btc[k]["losses"] for k in ("up", "flat", "down"))
    assert total_losses == v["stats"]["losses"] == 3


def test_the_card_shows_the_split_and_says_it_is_not_by_outcome():
    import os
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "trades.html"),
              encoding="utf-8") as f:
        html = f.read()
    assert "T.winLoss(d)" in html, "the cells still show only a count"
    assert "不是</b>按輸贏分組" in html, "the card never says what it groups by"
    assert "NOT by win" in html
