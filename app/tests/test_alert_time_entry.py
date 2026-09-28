"""Every board measures from the moment its alert was PUBLISHED.

Owner, 2026-09-28, on a 隧道翻多 tile reading 警報後 +11.89% for a signal that
went out 49 minutes after its candle closed: "when I get the information
already so high but it shows over 10 percent since alert? It a lil bit cheat",
then: "All data make sure is correct that if I follow the signal and will get
the same result".

A setup is read at a candle's CLOSE, but nobody can act before the alert
exists. Every price between the two was booked as if someone already held the
trade: the 1h scan published a median 41 min late, the 15m sweep 222 s late.
These tests pin the three halves of the fix —
  · the alert-time price is captured and survives into every stored row
    (each book copies a FIXED field list, which is how a fix silently does
    nothing),
  · the books enter there, keep the levels, and count what could not be
    followed at all instead of scoring it,
  · the cards measure 警報後 from it and show the pre-alert gap on its own.
"""
import json
import os
import shutil
import subprocess

import pytest

import strategy4_outcomes as S4O

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(os.path.dirname(HERE), "templates", "index.html")
NODE = shutil.which("node")

H = 3_600_000
BAR = 1_700_002_800_000          # a 1h candle open, divisible by 900 s and 3600 s


# ── the follower's plan ─────────────────────────────────────────────────────
def test_the_entry_moves_to_the_alert_price_and_the_levels_stay():
    plan = {"entry": 100.0, "sl": 98.0, "tp": 106.0, "rr": 3.0, "stop_pct": 2.0}
    out, void = S4O.at_fire(plan, 101.0, "long")
    assert void is None
    assert out["entry"] == 101.0 and out["plan_entry"] == 100.0
    assert out["sl"] == 98.0 and out["tp"] == 106.0
    # Risk and reward re-measured from where a follower actually got in.
    assert out["stop_pct"] == round(3.0 / 101.0 * 100, 3)
    assert out["rr"] == round(5.0 / 3.0, 2)
    assert out["entry_basis"] == "fire_px"


def test_a_short_is_replanned_on_its_own_side():
    plan = {"entry": 100.0, "sl": 102.0, "tp": 94.0}
    out, void = S4O.at_fire(plan, 99.0, "short")
    assert void is None
    assert out["entry"] == 99.0
    assert out["stop_pct"] == round(3.0 / 99.0 * 100, 3)
    assert out["rr"] == round(5.0 / 3.0, 2)


@pytest.mark.parametrize("side,fire,why", [
    ("long", 97.9, "past_stop"), ("long", 106.0, "past_target"),
    ("short", 102.5, "past_stop"), ("short", 93.0, "past_target"),
])
def test_an_alert_already_past_a_level_is_void(side, fire, why):
    """Nobody could follow it, so it is not a trade — neither a free win nor
    a phantom loss."""
    plan = ({"entry": 100.0, "sl": 98.0, "tp": 106.0} if side == "long"
            else {"entry": 100.0, "sl": 102.0, "tp": 94.0})
    assert S4O.at_fire(plan, fire, side)[1] == why


@pytest.mark.parametrize("fire", [None, 0, -1, "n/a"])
def test_no_fire_price_keeps_the_plan_and_says_so(fire):
    plan = {"entry": 100.0, "sl": 98.0, "tp": 106.0}
    out, void = S4O.at_fire(plan, fire, "long")
    assert void is None and out["entry"] == 100.0
    assert out["entry_basis"] == "signal_close"


# ── the sweep captures it ───────────────────────────────────────────────────
class _Ticker:
    def __init__(self, last=None, boom=False):
        self.last, self.boom, self.calls = last, boom, []

    def call(self, method, *a):
        self.calls.append(method)
        if self.boom:
            raise RuntimeError("down")
        return {"last": self.last}


def _sig():
    return {"symbol": "X/USDT:USDT", "side": "long", "ts": BAR,
            "plan": {"entry": 100.0, "sl": 98.0, "tp": 106.0, "rr": 3.0,
                     "stop_pct": 2.0}}


def test_the_sweep_prices_a_fired_signal_at_a_fresh_ticker():
    import strategy2_scanner as SC
    sig = _sig()
    ohlcv = [[BAR, 1, 1, 1, 99.0, 0], [BAR + 900_000, 1, 1, 1, 100.5, 0]]
    assert SC._at_fire(_Ticker(last=101.0), "X/USDT:USDT", ohlcv, sig) is None
    assert sig["fire_px"] == 101.0 and sig["plan"]["entry"] == 101.0
    assert sig["plan"]["plan_entry"] == 100.0
    assert isinstance(sig["fire_lag_s"], int)


def test_a_failed_ticker_falls_back_to_the_latest_candle():
    import strategy2_scanner as SC
    sig = _sig()
    ohlcv = [[BAR, 1, 1, 1, 99.0, 0], [BAR + 900_000, 1, 1, 1, 100.5, 0]]
    SC._at_fire(_Ticker(boom=True), "X/USDT:USDT", ohlcv, sig)
    assert sig["fire_px"] == 100.5 and sig["plan"]["entry"] == 100.5


def test_the_sweep_marks_a_signal_that_could_not_be_followed():
    import strategy2_scanner as SC
    sig = _sig()
    assert SC._at_fire(_Ticker(last=97.0), "X/USDT:USDT", [], sig) == "past_stop"
    assert sig["void"] == "past_stop"


# ── the books keep it and enter there ───────────────────────────────────────
def _fired(fire=101.0):
    import strategy2_scanner as SC
    sig = {**_sig(), "base": "X", "zone_top": 99.5, "zone_bottom": 98.5,
           "touches": 3, "blue_sky": True}
    SC._at_fire(_Ticker(last=fire), "X/USDT:USDT", [], sig)
    return sig


def test_the_flip_row_enters_at_the_alert_price():
    import flip_outcomes as F
    store = F._blank()
    assert F.record(_fired(), store, BAR / 1000 + 1200) is True
    row = next(iter(store["open"].values()))
    assert row["entry"] == 101.0 and row["plan_entry"] == 100.0
    assert row["entry_basis"] == "fire_px" and row["fire_px"] == 101.0
    assert row["fire_lag_s"] is not None
    assert row["stop_pct"] == round(3.0 / 101.0 * 100, 3)


def test_a_void_signal_is_counted_and_persisted_never_booked(tmp_path):
    import flip_outcomes as F
    path = str(tmp_path / "book.json")
    assert F.note(_fired(fire=97.0), BAR / 1000 + 1200, path=path) is False
    saved = json.load(open(path, encoding="utf-8"))
    assert saved["skipped_at_fire"] == 1 and not saved["open"]


def test_settlement_scores_r_from_the_alert_price():
    """Same candles, same target: entered at the alert price the R is what a
    follower got (5/3), not what the candle close would have paid (6/2)."""
    import flip_outcomes as F
    store = F._blank()
    F.record(_fired(), store, BAR / 1000 + 1200)
    row = next(iter(store["open"].values()))
    later = [[BAR + 2 * 900_000, 101, 106.5, 100.5, 106, 0]]
    done = S4O.settle(row, later, BAR / 1000 + 5 * 3600,
                      not_before_ms=int((BAR / 1000 + 1200) * 1000))
    assert done["outcome"] == "tp"
    assert done["r_gross"] == round(5.0 / 3.0, 4)


def test_the_uncapped_log_keeps_the_basis_and_refuses_a_void(tmp_path):
    import trade_log as TL
    store = {"rows": []}
    assert TL.record(_fired(), "flip", store, BAR / 1000 + 1200) is True
    row = store["rows"][0]
    assert row["entry"] == 101.0 and row["entry_basis"] == "fire_px"
    assert row["plan_entry"] == 100.0
    assert TL.record(_fired(fire=97.0), "zone", store, BAR / 1000 + 1200) is False


def test_both_books_state_the_new_entry_rule():
    import flip_outcomes as F
    import zone_outcomes as Z
    for b in (F.basis(), Z.basis()):
        assert "發出警報" in b["entry"] and S4O.FIRE_SINCE in b["entry"]


# ── the 1h scan: on the hour, and priced at the scan ────────────────────────
def test_the_hourly_scan_runs_once_per_closed_candle_not_an_hour_after_itself():
    """It was "an hour since the last run", which drifts to any phase of the
    hour: live signals fired 34-49 min after their candle closed."""
    import vegas_scan as VS
    top = BAR / 1000
    assert VS._due(top - 3600 + 240, top + 30)        # first sweep after the close
    assert not VS._due(top + 30, top + 3000)          # same hour: already ran
    assert VS._due(top - 60, top + 5)                 # 65 s apart, new hour
    assert VS._due(0, top)                            # never ran


def test_the_vegas_row_keeps_the_alert_price_and_delay():
    import vegas_outcomes as VO
    store = {"open": {}, "closed": [], "recent": []}
    sig = {"symbol": "X/USDT:USDT", "base": "X", "ts": BAR, "close": 100.0,
           "fire_px": 103.0, "fire_lag_s": 2460, "atr_pct": 2.0}
    assert VO.record(sig, store, BAR / 1000 + 3600 + 2460) is True
    row = next(iter(store["open"].values()))
    assert row["fire_px"] == 103.0 and row["fire_lag_s"] == 2460


def _hourly(n, px=100.0):
    return [[BAR + i * H, px, px + 0.5, px - 0.5, px + i * 0.1, 0] for i in range(n)]


def test_vegas_settles_from_the_alert_price_and_a_full_horizon_after_it():
    import vegas_outcomes as VO
    fired = BAR / 1000 + 3600 + 240                   # 4 min after the close
    row = {"key": "k", "symbol": "X/USDT:USDT", "bar_ts": BAR, "fired_ts": fired,
           "fire_px": 100.2, "side": "long"}
    candles = _hourly(60)
    done = VO.settle(row, candles, BAR / 1000 + 60 * 3600, horizons=(6,))
    assert done["entry"] == 100.2 and done["entry_basis"] == "fire_px"
    assert done["entry_ts"] == fired
    # First candle to CLOSE at least 6h after the alert: opens at +7h.
    i = next(i for i, c in enumerate(candles) if c[0] + H >= fired * 1000 + 6 * H)
    assert candles[i][0] == BAR + 7 * H
    assert done["fwd_6h"] == round((candles[i][4] - 100.2) / 100.2 * 100, 4)


def test_vegas_never_settles_a_horizon_on_a_forming_candle():
    import vegas_outcomes as VO
    fired = BAR / 1000 + 3600 + 240
    row = {"key": "k", "symbol": "X/USDT:USDT", "bar_ts": BAR, "fired_ts": fired,
           "fire_px": 100.2}
    # The 6h candle exists but has not closed yet at `now`.
    now = (BAR + 7 * H) / 1000 + 600
    assert VO.settle(row, _hourly(9), now, horizons=(6,)) is None


def test_an_old_row_keeps_the_entry_it_was_recorded_with():
    import vegas_outcomes as VO
    row = {"key": "k", "symbol": "X/USDT:USDT", "bar_ts": BAR,
           "fired_ts": BAR / 1000 + 3600 + 2400}
    candles = _hourly(20)
    done = VO.settle(row, candles, BAR / 1000 + 20 * 3600, horizons=(6,))
    assert done["entry"] == candles[1][1] and done["entry_basis"] == "next_open"


# ── the cards measure from it ───────────────────────────────────────────────
def test_the_vegas_card_anchors_on_the_alert_price(monkeypatch):
    import vegas_scan as VS
    monkeypatch.setattr(VS.O, "web_view", lambda limit=20: {"open": [
        {"symbol": "OLD/USDT:USDT", "close": 50.0}]})
    state = {"recent": [{"symbol": "X/USDT:USDT", "close": 100.0,
                         "fire_px": 103.0, "fired_ts": 1}]}
    v = VS.web_view(state)
    assert v["recent"][0]["anchor_px"] == 103.0
    assert v["recent"][0]["anchor_basis"] == "fire"
    # A row recorded before fire_px falls back to the close, and says so.
    assert v["open"][0]["anchor_px"] == 50.0
    assert v["open"][0]["anchor_basis"] == "close"


def test_the_thrust_card_anchors_on_the_alert_price(monkeypatch):
    import vol_thrust as VT
    monkeypatch.setattr(VT, "tracked_symbols", lambda: set())
    monkeypatch.setattr(VT, "_record_view", lambda: {})
    now = 1_800_000_000.0
    state = {"recent": [
        {"symbol": "X/USDT:USDT", "base": "X", "price": 10.0, "fire_px": 10.4,
         "fired_ts": now - 60, "ts": BAR},
        {"symbol": "Y/USDT:USDT", "base": "Y", "price": 20.0,
         "fired_ts": now - 120, "ts": BAR}]}
    v = VT.web_view(state, now)
    by = {r["symbol"]: r for r in v["top"] + v["rest"]}
    assert by["X/USDT:USDT"]["anchor_px"] == 10.4
    assert by["Y/USDT:USDT"]["anchor_px"] == 20.0
    assert by["Y/USDT:USDT"]["anchor_basis"] == "close"


def test_the_thrust_sighting_stores_the_alert_price():
    import vol_thrust as VT
    st = VT.note({"symbol": "X/USDT:USDT", "base": "X", "ts": BAR, "fired_ts": 1,
                  "price": 10.0, "fire_px": 10.4, "fire_lag_s": 300}, {}, 1)
    assert st["recent"][0]["fire_px"] == 10.4
    assert st["recent"][0]["fire_lag_s"] == 300


def test_the_endpoints_measure_since_alert_from_the_anchor(monkeypatch):
    """/api/vegas measured 警報後 from the candle close and /api/thrust from the
    15m close — the gap the owner called cheating."""
    import app as A
    monkeypatch.setattr(A, "live_prices_for",
                        lambda syms: ({"X/USDT:USDT": 110.0}, 1.0))
    import vegas_scan as VS
    import vol_thrust as VT
    row = {"symbol": "X/USDT:USDT", "side": "long", "close": 90.0,
           "price": 90.0, "anchor_px": 100.0}
    monkeypatch.setattr(VS, "web_view", lambda: {"recent": [dict(row)], "open": []})
    monkeypatch.setattr(VT, "web_view", lambda: {"top": [dict(row)], "rest": []})
    with A.app.test_request_context():
        vg = A.api_vegas.__wrapped__().get_json()
        th = A.api_thrust.__wrapped__().get_json()
    assert vg["recent"][0]["since_pct"] == 10.0
    assert th["top"][0]["since_pct"] == 10.0


# ── the page ────────────────────────────────────────────────────────────────
def _tpl():
    with open(TPL, encoding="utf-8") as f:
        return f.read()


@pytest.mark.skipif(not NODE, reason="node not available")
def test_the_pre_alert_chip_is_signed_by_side_and_blank_when_unknown():
    src = _tpl()
    start = src.index("window.wolfPreAlert = function")
    end = src.index("window.wolfSigCard = function")
    js = ("var window = {wolfT: function (zh) { return zh; }};\n" + src[start:end] +
          "\nconsole.log(JSON.stringify(["
          "window.wolfPreAlert(100, 101, 'long', 2460),"
          "window.wolfPreAlert(100, 101, 'short', null),"
          "window.wolfPreAlert(null, 101, 'long', 60),"
          "window.wolfPreAlert(100, 0, 'long', 60)]));")
    out = json.loads(subprocess.run([NODE, "-e", js], capture_output=True,
                                    text=True, check=True).stdout)
    assert out[0] == "發出前已走 +1.00% · 晚 41 分"
    assert out[1] == "發出前已走 -1.00%"
    assert out[2] == "" and out[3] == ""


def test_every_signal_tile_labels_an_alert_time_anchor():
    """The four boards whose rows now carry an alert-time price say so on
    the tile, and draw the gap with the one shared helper."""
    src = _tpl()
    assert src.count("wolfT('發出時', 'at alert')") >= 3       # vegas, thrust, flips
    assert "T('發出價 ', 'at alert ')" in src                   # zones
    assert src.count("wolfPreAlert(") >= 5


# ── the 15m S5 book and the daily 中樞 board ────────────────────────────────
def test_s5_enters_at_the_price_the_sweep_recorded_it_at():
    import strategy5_outcomes as S5O
    store = {"rows": []}
    sig = {"entry": 100.0, "ts": BAR, "rsi": 25.0, "fire_px": 100.8}
    assert S5O.note(sig, "X/USDT:USDT", "X", store=store, now_ts=BAR / 1000 + 1300)
    row = store["rows"][0]
    assert row["entry"] == 100.8 and row["signal_close"] == 100.0
    assert row["entry_basis"] == "fire_px"


def test_s5_without_a_sweep_price_keeps_the_close_and_says_so():
    import strategy5_outcomes as S5O
    store = {"rows": []}
    S5O.note({"entry": 100.0, "ts": BAR}, "X/USDT:USDT", store=store, now_ts=1.0)
    assert store["rows"][0]["entry"] == 100.0
    assert store["rows"][0]["entry_basis"] is None


def test_the_daily_sweep_hands_the_publish_price_to_the_board():
    """Signals read CLOSED days; the price the sweep saw on today's forming
    bar is where 警報後 starts."""
    import daily_sweep

    class _Det:
        TIMEFRAME, MIN_BARS = "1d", 3

        @staticmethod
        def signal(daily):
            return {"side": "long", "ts": int(daily[-1][0]), "price": daily[-1][4]}

    got = []

    class _Book:
        def load(self):
            return {"rows": []}

        def note(self, sig, base, store=None, now_ts=None):
            got.append(dict(sig))
            return True

        def save(self, store):
            pass

    day = 86_400_000
    today = 1_800_000_000_000 // day * day
    now = today / 1000 + 1800

    class _Client:
        def fetch_ohlcv(self, sym, tf, limit=None):
            return [[today - 2 * day, 1, 1, 1, 9.0, 0], [today - day, 1, 1, 1, 10.0, 0],
                    [today, 10, 11, 9, 10.7, 0]]

    sw = daily_sweep.DailySweep(tag="t", detector=_Det, book=_Book(),
                                state_file="/nonexistent", on_fire=None,
                                pace_sec=0)
    sw.universe = lambda client=None: ["X/USDT:USDT"]
    sw.sweep(_Client(), now)
    assert got and got[0]["price"] == 10.0 and got[0]["fire_px"] == 10.7


def test_the_czsc_card_anchors_on_the_publish_price(monkeypatch):
    import czsc_crypto as C
    import czsc_scan
    monkeypatch.setattr(czsc_scan, "scan_state", lambda: {})
    now = 1_800_000_000.0
    st = C.note({"symbol": "X/USDT:USDT", "base": "X", "side": "long",
                 "ts": BAR, "price": 10.0, "fire_px": 10.7, "push": 2.0},
                state={}, now=now)
    st = C.note({"symbol": "Y/USDT:USDT", "base": "Y", "side": "long",
                 "ts": BAR, "price": 20.0, "push": 1.0}, state=st, now=now)
    by = {r["symbol"]: r for r in C.web_view(st, now)["rows"]}
    assert by["X/USDT:USDT"]["anchor_px"] == 10.7
    assert by["X/USDT:USDT"]["anchor_basis"] == "fire"
    assert by["Y/USDT:USDT"]["anchor_px"] == 20.0
    assert by["Y/USDT:USDT"]["anchor_basis"] == "close"


# ── the detector's own stop rule, on the stop a follower actually has ───────
def test_a_zone_stop_squeezed_under_its_floor_is_void():
    """Live, 2026-09-28: re-priced at alert time, 4 of the first 25 zone
    alerts had stops under zones' 0.5% floor and paid 1.21R each in costs.
    The plan itself never breaks that rule, so the follower's trade may not."""
    plan = {"entry": 0.1598, "sl": 0.16071, "tp": 0.1571}        # RED, short
    assert S4O.at_fire(plan, 0.1605, "short", stop_bounds=(0.5, 6.0))[1] == "stop_range"
    # The same trade without a rule to apply is still a trade.
    assert S4O.at_fire(plan, 0.1605, "short")[1] is None


def test_a_stop_inside_the_range_is_replanned_as_usual():
    plan = {"entry": 100.0, "sl": 98.0, "tp": 106.0}
    out, void = S4O.at_fire(plan, 100.5, "long", stop_bounds=(0.5, 6.0))
    assert void is None and out["entry"] == 100.5


def test_the_sweep_hands_zones_their_own_bounds(monkeypatch):
    import strategy2_scanner as SC
    seen = {}
    real = S4O.at_fire

    def spy(plan, px, side=None, stop_bounds=None):
        seen["bounds"] = stop_bounds
        return real(plan, px, side, stop_bounds=stop_bounds)
    monkeypatch.setattr(S4O, "at_fire", spy)
    sig = _sig()
    SC._at_fire(_Ticker(last=101.0), "X/USDT:USDT", [], sig, stop_bounds=(0.5, 6.0))
    assert seen["bounds"] == (0.5, 6.0)
    src = open(os.path.join(os.path.dirname(HERE), "strategy2_scanner.py"),
               encoding="utf-8").read()
    assert "stop_bounds=(zones.MIN_STOP_PCT * 100" in src


def test_each_void_reason_is_counted_apart():
    import flip_outcomes as F
    store = F._blank()
    for why in ("stop_range", "stop_range", "past_stop"):
        F.record({**_fired(), "void": why, "ts": BAR + len(store.get("skipped_at_fire_by") or {})},
                 store, BAR / 1000 + 1200)
    assert store["skipped_at_fire"] == 3
    assert store["skipped_at_fire_by"] == {"stop_range": 2, "past_stop": 1}


# ── each hourly alert carries its own moment ────────────────────────────────
def test_a_vegas_alert_is_stamped_when_it_goes_out_not_when_the_pass_began(monkeypatch):
    import vegas_scan as VS
    clock = iter([0.0, 57.0])                  # the pass starts, then 57 s later
    monkeypatch.setattr(VS.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(VS.time, "sleep", lambda s: None)
    start = BAR / 1000 + 3600 + 231            # 3m51s after the 1h close

    def consider(sym, rows, state, now):
        return {"symbol": sym, "ts": BAR, "fired_ts": now}
    monkeypatch.setattr(VS.V, "consider", consider)

    class _C:
        def call(self, *a):
            return [[BAR, 1, 1, 1, 1, 0], [BAR + H, 1, 1, 1, 1.05, 0]]
    out = VS.scan(_C(), ["XLM/USDT:USDT"], {}, start, max_symbols=0)
    sig = out["signals"][0]
    assert sig["fired_ts"] == start + 57
    assert sig["fire_lag_s"] == 231 + 57
    assert sig["fire_px"] == 1.05
