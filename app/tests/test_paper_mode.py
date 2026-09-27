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

import pytest

import config

ENV = os.path.join(os.path.dirname(os.path.abspath(config.__file__)), ".env")


def _env(key):
    # These assertions are about the OPERATOR's .env. A clean checkout (CI, a
    # fresh clone) has none, and "no file" is not "an engine is armed".
    if not os.path.exists(ENV):
        pytest.skip(".env not present — nothing can be armed")
    with open(ENV, encoding="utf-8") as f:
        m = re.search(rf"^{re.escape(key)}=(.*)$", f.read(), re.M)
    return (m.group(1).strip() if m else None)


def _armed() -> dict:
    import copy_engine
    import executor
    import s1_bybit_mirror
    import strategy3_exec
    import strategy5_exec
    import strategy6_exec
    import strategy7_exec
    import zone_bybit_exec
    return {
        "S1 / Binance": bool(executor.is_live()),
        "S1 mirror / Bybit": bool(s1_bybit_mirror.enabled()
                                  and strategy3_exec.is_live()),
        "S3 / Bybit": bool(config.STRATEGY3_LIVE and strategy3_exec.is_live()),
        "copy followers": bool(copy_engine.live()),
        "供需區 / Bybit": bool(zone_bybit_exec.enabled()
                                and strategy3_exec.is_live()),
        # S5 was missing from this list while it was the ONLY engine trading
        # real money — the tripwire cannot catch what it does not enumerate.
        "S5 順勢回檔 / Bybit": bool(strategy5_exec.enabled()
                                     and strategy3_exec.is_live()),
        "S6 美股回檔 / Bybit": bool(strategy6_exec.enabled()
                                    and strategy3_exec.is_live()),
        "S7 大幣波段 / Bybit": bool(strategy7_exec.enabled()
                                    and strategy3_exec.is_live()),
    }


# 2026-08-25. 供需區 is DISARMED and S5 順勢回檔 is the only engine with money
# behind it. The reason is measurement, not preference:
#
#   供需區   break-even at BEST — +0.009R pooled with the most favourable
#            honest cost model, interval across zero, and the in-sample
#            number did not replicate out of sample (-0.122R on 80 coins it
#            was never fitted on). It also competes for the margin S5 turns
#            into +0.27 USDT a trade.
#   S5       the only rule here that measured positive OUT OF SAMPLE:
#            +0.203%/trade on 475 trades over coins never used to choose it.
#            Its interval still includes zero, which is why the size is set
#            so that being wrong is survivable.
#
# 反向做單 was armed on 2026-08-25 at the owner's request and disarmed the
# same day: inverting flips gross and never cost, so it pays only where a
# slice loses more than TWICE its cost, and the worst slice of 33,046 trades
# loses about 1.05x.
#
# 2026-08-29: the owner asked for Bybit live trading off — "just dry run but
# record the correct data" — so S5, S6 and S7 come down with everything else
# and this set is empty again. Empty is the strongest form of the assertion
# this file makes: ANY path going live now fails here, with no exception to
# reason about first. The Bybit account was flat when it happened (140.59
# USDT, zero positions), which matters — a disarmed engine does not run its
# guardian, so anything still open would have been left with nobody to close
# it.
ARMED_ON_PURPOSE: set = set()


def test_only_the_strategy_that_was_armed_on_purpose_is_armed():
    on = {k for k, v in _armed().items() if v}
    assert on == ARMED_ON_PURPOSE, (
        f"armed: {sorted(on)} — expected exactly {sorted(ARMED_ON_PURPOSE)}")


def test_binance_is_not_armed():
    """The trap this file exists for. LIVE_TRADING has to be true for ANY
    Bybit strategy to leave dry-run, and the Binance executor read that switch
    alone — so the running bot, which recorded exec="binance", would have
    started placing real Binance orders for a strategy whose walk-forward is
    negative.

    This used to open with `assert config.LIVE_TRADING is True` to state its
    own premise, which made a POSTURE change fail a test about a COUPLING bug:
    turning the master off on 2026-08-29 broke it, reporting "the premise of
    this test is gone" for a system that had become strictly safer. The
    standing claim is just that Binance is dry, and it must hold under every
    posture. The coupling itself is proved by flipping all four combinations
    in the next test, which needs no premise at all."""
    import executor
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
    # Tests the MECHANISM, not the settings. It used to pin each flag to a
    # literal, so every deliberate change to what trades broke it for the
    # wrong reason and taught nothing — the question is whether config reads
    # what .env says, whatever .env says.
    import config
    for key, attr in (("LIVE_TRADING", "LIVE_TRADING"),
                      ("BINANCE_LIVE", "BINANCE_LIVE"),
                      ("ZONE_BYBIT_LIVE", "ZONE_BYBIT_LIVE")):
        want = (_env(key) or "").strip().lower() in ("1", "true", "yes")
        assert getattr(config, attr) is want, (
            f"{key}={_env(key)!r} in .env but config.{attr} is "
            f"{getattr(config, attr)!r} — the file is not what runs")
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



# The S4 execution-gate test lived here until 2026-08-26. S5 and S6 carry
# the same property and are covered in their own files.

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
