"""💸 Paper mode — and the ONE exception to it.

2026-08-20: the owner moved the balance to a different Bybit account and asked
for the engines to keep running so results still accumulate.

2026-08-23: the owner armed exactly one of them — 供需區 "跳過上方有壓" on the
real Bybit account at 200 USDT — and asked that everything else stay dry. So
this file no longer asserts that nothing is armed. It asserts WHICH ONE is,
which is the stronger claim: any OTHER path coming live now fails here.

The point survives intact, and it is why the list is exhaustive rather than a
spot check: ONE flag is not enough. s1_bybit_mirror.enabled() consults its own
switch and the API keys and never LIVE_TRADING. The Binance executor read
LIVE_TRADING ALONE until BINANCE_LIVE was added — and since a Bybit strategy
cannot leave dry-run without LIVE_TRADING, arming Bybit armed Binance.
"""
import os
import re

import config

ENV = os.path.join(os.path.dirname(os.path.abspath(config.__file__)), ".env")


def _env(key):
    with open(ENV, encoding="utf-8") as f:
        m = re.search(rf"^{re.escape(key)}=(.*)$", f.read(), re.M)
    return (m.group(1).strip() if m else None)


def _armed() -> dict:
    import copy_engine
    import executor
    import s1_bybit_mirror
    import strategy3_exec
    import strategy4_exec
    import zone_bybit_exec
    return {
        "S1 / Binance": bool(executor.is_live()),
        "S1 mirror / Bybit": bool(s1_bybit_mirror.enabled()
                                  and strategy3_exec.is_live()),
        "S4 / Bybit": bool(strategy4_exec.enabled()),
        "S3 / Bybit": bool(config.STRATEGY3_LIVE and strategy3_exec.is_live()),
        "S2": bool(config.STRATEGY2_LIVE),
        "copy followers": bool(copy_engine.live()),
        "供需區 / Bybit": bool(zone_bybit_exec.enabled()
                                and strategy3_exec.is_live()),
    }


# 2026-08-24: DISARMED again after 11 real trades, 11 losses, -33.87 USDT.
# The cause was not the strategy losing its nerve — Bybit triggers position
# TP/SL on MARK price while every book here scores LAST-price candles, and on a
# ~1% stop that gap decides the trade. GRASS was recorded a TARGET because the
# last-price low missed the stop by 0.004%; the mark reached it and the
# position closed.
#
# Back to nothing armed until a Bybit-measured record has run long enough to
# say whether the edge survives on the venue that trades it.
ARMED_ON_PURPOSE: set = set()


def test_only_the_strategy_that_was_armed_on_purpose_is_armed():
    on = {k for k, v in _armed().items() if v}
    assert on == ARMED_ON_PURPOSE, (
        f"armed: {sorted(on)} — expected exactly {sorted(ARMED_ON_PURPOSE)}")


def test_arming_bybit_does_not_arm_binance():
    """The trap this file exists for. LIVE_TRADING has to be true for ANY
    Bybit strategy to leave dry-run, and the Binance executor read that switch
    alone — so the running bot, which recorded exec="binance", would have
    started placing real Binance orders for a strategy whose walk-forward is
    negative."""
    import executor
    assert config.LIVE_TRADING is True, "the premise of this test is gone"
    assert config.BINANCE_LIVE is False
    assert executor.is_live() is False, "Binance is armed"


def test_the_binance_gate_is_a_second_switch_not_a_rename(monkeypatch):
    """If BINANCE_LIVE simply REPLACED LIVE_TRADING, the two would still be
    welded together — just in the other direction.

    Checked by flipping the switches, not by reading the source: a source
    check passed against a version that had dropped LIVE_TRADING entirely,
    because the name survived in the docstring.
    """
    import executor
    monkeypatch.setattr(executor, "_keys_present", lambda: True)
    monkeypatch.setattr(executor, "_safety_halt", None, raising=False)
    cases = {(True, True): True, (True, False): False,
             (False, True): False, (False, False): False}
    for (master, binance), want in cases.items():
        monkeypatch.setattr(executor, "LIVE_TRADING", master)
        monkeypatch.setattr(executor, "BINANCE_LIVE", binance)
        got = executor.is_live()
        assert got is want, (
            f"LIVE_TRADING={master} BINANCE_LIVE={binance} → {got}, want {want}")


def test_the_binance_switch_defaults_off():
    """A fresh deploy with no BINANCE_LIVE in its .env must not trade Binance.
    The default is a literal, so this reads the literal."""
    import inspect

    import config
    src = inspect.getsource(config)
    assert '_env_bool("BINANCE_LIVE", False)' in src


def test_the_env_says_what_the_code_says():
    """A flag set in .env that config does not read is the failure mode that
    made the owner's own edit inert: LIVE_TRADING was defined TWICE and the
    first one won, so setting it at the end of the file changed nothing."""
    for key, want in (("LIVE_TRADING", "true"), ("BINANCE_LIVE", "false"),
                      ("ZONE_BYBIT_LIVE", "false")):
        assert _env(key) == want, f"{key} in .env is {_env(key)!r}"
    with open(ENV, encoding="utf-8") as f:
        body = f.read()
    for key in ("LIVE_TRADING", "BINANCE_LIVE", "ZONE_BYBIT_LIVE"):
        n = len(re.findall(rf"^{key}=", body, re.M))
        assert n == 1, f"{key} is defined {n} times — the first one wins"



def test_the_mirror_is_disarmed_by_its_own_flag_not_the_master():
    """Pins the trap. If this ever starts passing via LIVE_TRADING alone,
    someone has changed the mirror's gate and the belt-and-braces is gone."""
    import s1_bybit_mirror
    src = open(s1_bybit_mirror.__file__, encoding="utf-8").read()
    fn = src[src.index("def enabled()"):]
    fn = fn[:fn.index("\n\n")]
    assert "LIVE_TRADING" not in fn, \
        "the mirror now checks the master switch — update this note, not the test"
    assert _env("S1_BYBIT_MIRROR") in ("false", "0", "no", "off")


def test_signals_are_still_recorded_while_money_is_off():
    """The whole point of paper mode: the book must keep growing."""
    import strategy4_outcomes as O
    store = O.load()
    n0 = len(store["open"]) + len(store["closed"])
    sig = {"symbol": "PAPER/USDT:USDT", "base": "PAPER", "segment": "crypto",
           "side": "long", "bar_ts": 1_787_000_000_000,
           "plan": {"entry": 100.0, "sl": 98.0, "tp": 104.0, "rr": 2.0, "stop_pct": 2.0}}
    import copy
    st = copy.deepcopy(store)
    assert O.record([sig], st, now_ts=1_787_000_100.0) == 1
    assert len(st["open"]) + len(st["closed"]) == n0 + 1


def test_the_execution_path_declines_instead_of_ordering():
    import strategy4_exec as X
    out = X.open_trade({"symbol": "PAPER/USDT:USDT", "side": "long",
                        "plan": {"entry": 100.0, "sl": 98.0, "tp": 104.0}})
    assert out.get("ok") is not True and out.get("skipped") is True
    assert out.get("reason") == "disabled"


def test_the_startup_line_cannot_say_live_while_orders_are_gated(monkeypatch):
    """It printed "Execution: LIVE on LIVE MAINNET" at a restart where
    is_live() was False, because the line read LIVE_TRADING while the gate had
    moved to BINANCE_LIVE. The operator's only view of the state said the
    opposite of the truth — and this is the state a person acts on."""
    import executor
    monkeypatch.setattr(executor, "_keys_present", lambda: True)
    monkeypatch.setattr(executor, "_safety_halt", None, raising=False)
    for master in (True, False):
        for binance in (True, False):
            monkeypatch.setattr(executor, "LIVE_TRADING", master)
            monkeypatch.setattr(executor, "BINANCE_LIVE", binance)
            says_live = "LIVE on" in executor.status_line()
            assert says_live is executor.is_live(), (
                f"LIVE_TRADING={master} BINANCE_LIVE={binance}: line says "
                f"{'LIVE' if says_live else 'DRY'}, gate says "
                f"{'LIVE' if executor.is_live() else 'DRY'}")
