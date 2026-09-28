"""A restart must not re-fire what already fired.

Every "don't alert this coin again for N hours" map in the S2 scanner lived in
memory. Measured 2026-09-28: 48 scanner restarts since 09-20, and all 127
same-coin repeats in S2's outcome record in that span came within 15 minutes
of one — 1,069 of 29,105 records (3.7%) were a second copy of one signal, 987
with the identical result. Zones and flips re-fired the same way. The maps now
survive a restart, and the outcome record refuses a second copy on its own.
"""

import pytest

import signal_outcomes as SO
import strategy2_scanner as SC

NOW = 1_800_000_000.0


@pytest.fixture
def cooldown_file(tmp_path, monkeypatch):
    monkeypatch.setattr(SC, "COOLDOWN_FILE", str(tmp_path / "cd.json"))
    monkeypatch.setattr(SC, "_ZONE_STATE", {})
    monkeypatch.setattr(SC, "_BFLIP_STATE", {})
    return tmp_path / "cd.json"


def test_all_three_maps_come_back_after_a_restart(cooldown_file):
    alerts = {("X/USDT:USDT", "long"): NOW - 60, ("mover", "Y/USDT:USDT"): NOW - 120}
    SC._ZONE_STATE["last"] = {"Z/USDT:USDT": NOW - 300}
    SC._BFLIP_STATE["last"] = {"F/USDT:USDT": NOW - 900}
    SC._save_cooldowns(alerts, NOW)
    SC._ZONE_STATE.clear()                       # the restart
    SC._BFLIP_STATE.clear()
    got = SC._load_cooldowns(NOW + 30)
    assert got == alerts
    assert SC._ZONE_STATE["last"] == {"Z/USDT:USDT": NOW - 300}
    assert SC._BFLIP_STATE["last"] == {"F/USDT:USDT": NOW - 900}


def test_an_expired_entry_is_not_restored(cooldown_file):
    SC._save_cooldowns({("X/USDT:USDT", "long"): NOW - 25 * 3600}, NOW)
    assert SC._load_cooldowns(NOW) == {}


def test_a_missing_or_broken_file_starts_empty_like_before(cooldown_file):
    assert SC._load_cooldowns(NOW) == {}
    cooldown_file.write_text("{not json", encoding="utf-8")
    assert SC._load_cooldowns(NOW) == {}


def test_a_restored_zone_cooldown_actually_blocks_the_repeat(cooldown_file, monkeypatch):
    import zones

    def _detector_reached(*a, **k):
        raise AssertionError("the cooldown did not block the repeat")
    monkeypatch.setattr(zones, "signal", _detector_reached)
    SC._ZONE_STATE["last"] = {"Z/USDT:USDT": NOW - 60}
    SC._save_cooldowns({}, NOW)
    SC._ZONE_STATE.clear()
    SC._load_cooldowns(NOW)
    rows = [[0, 1, 1, 1, 1, 0]] * (zones.MIN_CANDLES + 2)
    assert zones.consider("Z/USDT:USDT", rows, SC._ZONE_STATE, NOW) == {}
    # …and without the restored map the detector IS reached.
    with pytest.raises(AssertionError):
        zones.consider("Z/USDT:USDT", rows, {}, NOW)


def test_the_suite_never_touches_the_production_file():
    assert SC.COOLDOWN_FILE == SC._DEFAULT_COOLDOWN_FILE
    assert SC._cooldown_path() is None


def test_the_scanner_loads_them_at_start_and_saves_on_each_fire():
    src = open("strategy2_scanner.py", encoding="utf-8").read()
    assert "last_alert = _load_cooldowns()" in src
    assert src.count("_save_cooldowns(last_alert") >= 4      # S2, mover, flip, zone


# ── the record's own guard ──────────────────────────────────────────────────
def _sig(ts, direction="short", sym="VIRTUAL/USDT:USDT"):
    return {"symbol": sym, "direction": direction, "ts": ts, "entry": 1.0,
            "sl": 1.01, "tp1": 0.99, "tp2": 0.98}


def test_the_same_signal_fired_twice_in_one_candle_is_recorded_once():
    """VIRTUAL, 2026-09-28: 15:30:39 in the old process, 15:32:12 after a
    restart — the same short, the same candle."""
    slot = 1_790_551_800                          # a 15m boundary
    state = {"signals": {}, "evaluated": {}}
    SO._snapshot(state, [_sig(slot + 39), _sig(slot + 132)], slot + 200)
    assert len(state["signals"]) == 1


def test_a_repeat_of_an_already_evaluated_signal_is_refused_too():
    slot = 1_790_551_800
    state = {"signals": {}, "evaluated": {
        f"VIRTUAL/USDT:USDT:{slot + 39}": {"direction": "short", "sig_ts": slot + 39.5}}}
    SO._snapshot(state, [_sig(slot + 132)], slot + 200)
    assert state["signals"] == {}


def test_different_candles_sides_or_coins_are_all_kept():
    slot = 1_790_551_800
    state = {"signals": {}, "evaluated": {}}
    SO._snapshot(state, [_sig(slot + 39), _sig(slot + 900 + 39),
                         _sig(slot + 40, "long"), _sig(slot + 41, sym="JUP/USDT:USDT")],
                 slot + 1000)
    assert len(state["signals"]) == 4
