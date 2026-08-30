"""
🔎 S8 三線動能 sweep — Bybit daily candles, PAPER ONLY.

ONE PER DAY, after the UTC daily close: this is a daily rule and a bar that
has not closed has no close to read.

NO EXECUTOR IS CALLED HERE, and there is no strategy8_exec to call. S7's sweep
ends by handing the signal to its executor; that line is deliberately absent
rather than guarded by a flag, because the rule measured negative
(labs/s8_lab.py) and the safest way to keep a losing rule off an account is
for the code that could place the order not to exist.
"""
import os

import daily_sweep
import strategy8 as S8
import strategy8_outcomes as S8O

STATE_FILE = os.path.join(os.path.dirname(__file__), "s8_scan_state.json")
PACE_SEC = float(os.getenv("S8_PACE_SEC", "0.12"))
MAX_NAMES = int(os.getenv("S8_MAX_NAMES", "40"))
AFTER_MIN_UTC = int(os.getenv("S8_AFTER_MIN_UTC", "20"))


class _S8Sweep(daily_sweep.DailySweep):
    def describe(self, sig, base):
        return (f"三線動能 {base} RSI {sig['rsi']} · K {sig['k']} · "
                f"{sig['above_pct']:+.1f}% above SMA{S8.SMA_TREND}")


# on_fire=None — the argument has no default, so this had to be answered.
# That is the point: the copied version of this file inherited S7's
# strategy7_exec.consider() and would have traded a paper strategy live.
_SWEEP = _S8Sweep(
    tag="s8", detector=S8, book=S8O, state_file=STATE_FILE, on_fire=None,
    candles=int(os.getenv("S8_CANDLES", "0")), pace_sec=PACE_SEC,
    max_names=MAX_NAMES, after_min_utc=AFTER_MIN_UTC)

CANDLES = _SWEEP.candles
universe, closed_daily = _SWEEP.universe, _SWEEP.closed_daily
is_due, sweep, tick = _SWEEP.is_due, _SWEEP.sweep, _SWEEP.tick
