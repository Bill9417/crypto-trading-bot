"""
🔎 S9 趨勢突破 sweep — Bybit daily candles for BTC and ETH, PAPER ONLY.

ONE PER DAY, after the UTC daily close. The universe is fixed to the two
symbols in strategy9.SYMBOLS rather than a turnover ranking — that choice is
the whole reason the rule's backtest can be believed (see strategy9.py).

THE CALLBACK ALERTS AND DOES NOTHING ELSE. `on_fire` has no default in
DailySweep so every sweep must answer "what happens on a signal". Here the
answer is a Telegram message to the owner's private trades channel. There is
no strategy9_exec; the test suite asserts this callback cannot reach one.
"""
import os
import time

import daily_sweep
import strategy9 as S9
import strategy9_outcomes as S9O

STATE_FILE = os.path.join(os.path.dirname(__file__), "s9_scan_state.json")
PACE_SEC = float(os.getenv("S9_PACE_SEC", "0.12"))
AFTER_MIN_UTC = int(os.getenv("S9_AFTER_MIN_UTC", "20"))


def alert_text(sig: dict, base: str) -> str:
    """The entry alert. Plain facts the owner can act on by hand: what broke
    out, where the rule exits, the size the backtest used — and that it is
    paper."""
    import tg_format as F
    px, lo = sig.get("close"), sig.get("low_out")
    stop = (f"{F.fmt_price(lo)}（{F.pct((lo / px - 1) * 100)}）" if px and lo else "—")
    return "\n".join([
        f"📈 <b>S9 趨勢突破 · {F.esc(base)} 做多</b>（紙上）",
        f"收盤 {F.fmt_price(px)} 突破 {S9.N_IN} 日高點 {F.fmt_price(sig.get('high_in'))}",
        "進場：明天的日收盤（台北 08:00）",
        f"出場：日收盤跌破 {S9.N_OUT} 日低點 — 目前 {stop}，之後隨低點上移",
        f"建議倉位：{sig.get('size')}x（波動率目標 {int(S9.VOL_TARGET * 100)}%，上限 {S9.MAX_LEV:g}x）",
        "回測：BTC+ETH 2018–2026 年化 +36%、最大回撤 −37%（1x）· 不保證未來",
    ])


def _alert_only(sig, base, sym):
    """Telegram only. Never an order — there is nothing here that could place one."""
    try:
        import telegram_utils
        # No `kind`: like 供需區 this posts only to the private trades channel,
        # and a /mute switch there would be attached to nothing.
        telegram_utils.send_message(alert_text(sig, base), parse_mode="HTML",
                                    channel="trades")
    except Exception as exc:  # noqa: BLE001 — an alert failure must not stop the sweep
        print(f"[s9] alert failed: {exc}")


class _S9Sweep(daily_sweep.DailySweep):
    def universe(self, client=None) -> list:
        """The two symbols, confirmed against the exchange's own market list —
        a base name glued onto "/USDT:USDT" is not an asset ID."""
        now = time.time()
        if self._universe["syms"] and now - self._universe["ts"] < 3600:
            return self._universe["syms"]
        client = client or self.client()
        mk = client.markets or client.load_markets()
        syms = [s for s in S9.SYMBOLS
                if (mk.get(s) or {}).get("swap") and (mk.get(s) or {}).get("active", True)]
        self._universe.update(ts=now, syms=syms)
        return syms

    def describe(self, sig, base):
        return (f"趨勢突破 {base} close {sig['close']} > {S9.N_IN}d high "
                f"{sig['high_in']} · size {sig['size']}x")


_SWEEP = _S9Sweep(
    tag="s9", detector=S9, book=S9O, state_file=STATE_FILE, on_fire=_alert_only,
    # 400, not the detector's minimum: signal() replays the whole trend to
    # tell a new breakout from a new high inside a trend already held.
    candles=int(os.getenv("S9_CANDLES", "400")), pace_sec=PACE_SEC,
    max_names=len(S9.SYMBOLS), after_min_utc=AFTER_MIN_UTC)

CANDLES = _SWEEP.candles
universe, closed_daily = _SWEEP.universe, _SWEEP.closed_daily
is_due, sweep, tick = _SWEEP.is_due, _SWEEP.sweep, _SWEEP.tick
readings_only = _SWEEP.readings_only
