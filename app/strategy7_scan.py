"""
🔎 S7 大幣波段 sweep — Bybit's own daily candles, so there is no venue gap.

ONE PER DAY, after the UTC daily close. This is a DAILY rule: a bar that has
not closed has no close to read.

NO CROSS-VENUE TICKER PROBLEM, unlike S6. The signal and the money are the
same instrument on the same exchange, which removes the whole class of bug
that made S6 need a price-agreement check on every name.
"""
import os

import daily_sweep
import strategy7 as S7
import strategy7_outcomes as S7O

STATE_FILE = os.path.join(os.path.dirname(__file__), "s7_scan_state.json")
PACE_SEC = float(os.getenv("S7_PACE_SEC", "0.12"))
MAX_NAMES = int(os.getenv("S7_MAX_NAMES", "40"))
AFTER_MIN_UTC = int(os.getenv("S7_AFTER_MIN_UTC", "20"))


def _on_fire(sig, base, sym):
    """S7 IS live-capable, so it names its executor explicitly."""
    import strategy7_exec
    strategy7_exec.consider(sig, base, sym)


class _S7Sweep(daily_sweep.DailySweep):
    def describe(self, sig, base):
        return (f"大幣波段 {base} RSI2 {sig['rsi']} · "
                f"{sig['above_pct']:+.1f}% above SMA{S7.SMA_TREND}")


_SWEEP = _S7Sweep(
    tag="s7", detector=S7, book=S7O, state_file=STATE_FILE, on_fire=_on_fire,
    candles=int(os.getenv("S7_CANDLES", "0")), pace_sec=PACE_SEC,
    max_names=MAX_NAMES, after_min_utc=AFTER_MIN_UTC)

CANDLES = _SWEEP.candles
universe, closed_daily = _SWEEP.universe, _SWEEP.closed_daily
is_due, sweep, tick = _SWEEP.is_due, _SWEEP.sweep, _SWEEP.tick
readings_only = _SWEEP.readings_only
