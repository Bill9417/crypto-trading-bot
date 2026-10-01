"""
Strategy 2 — 15m signal scanner (ALERT + PAGE only, never places orders).

Stand-alone process: it has its OWN Binance REST client so it never competes with
the live S1 bot's rate budget. Every cycle it sweeps all USDT perps on the 15m
timeframe, runs strategy2_meter.compute_signal (the green/red-triangle arm-and-fire
that mirrors TV.pine), and on a NEW signal it:

  • appends it to strategy2_signals.json  → the /strategy2 page "Live 15m Signals"
  • sends a Telegram alert (deduped per symbol+direction with a cooldown)

It is alert-only BY CONSTRUCTION — this process has no order path and does
not import the order layer. The opt-in live layer that used to sit beside it
was retired: the S2 triangle measures −0.081R ± 0.018 over 22,631 scored
outcomes (interval clear of zero) and every replayed exit rule is negative.
You read the signal, the record beside it, and decide.

Run detached (like the bot/web):
    nohup ./run_strategy2.sh >/dev/null 2>&1 & disown
"""
import atomic_io
import json
import os
import sys
import threading
import time

import bybit_data
import tg_format
import config
import daily_report
import event_radar
import indicators
import price_alerts
import backup_state
import eth_mom
import liq_alerts
import morning_brief
import signal_outcomes
import tech_news
import tg_commands
import tw_intraday
import tw_stocks
import us_market
import watchdog
import whale_tracker
import s2_plan
import strategy2_meter as S2
import telegram_utils
from market_data import SafeBinanceClient, RateLimitCooldownError, is_tradfi_market

# ── tunables (env-overridable, sensible defaults) ────────────────────────────
TIMEFRAME = os.getenv("STRATEGY2_TIMEFRAME", "15m")
INTERVAL_SEC = int(os.getenv("STRATEGY2_INTERVAL_SEC", "300"))      # gap between full sweeps
ALERT_COOLDOWN_SEC = int(os.getenv("STRATEGY2_ALERT_COOLDOWN_SEC", "14400"))  # 4h per symbol+dir
# DERIVED from the meter, never a bare literal. On 2026-08-11 the All-in-One
# tunnel moved to EMA676, which raised strategy2_meter.SIGNAL_MIN_CANDLES from
# 367 to 688. This line still said 400, so compute_signal took its
# `n < SIGNAL_MIN_CANDLES` early return on EVERY symbol of EVERY sweep and
# returned signal=None — the scanner ran clean, logged clean, and produced
# ZERO signals for three days. That commit correctly bumped S4_CANDLES 450→750
# for the same reason and missed the meter's own scanner.
#
# "No signals" is indistinguishable from "quiet market", which is why nothing
# alerted. The max() is the guard: raising the meter's requirement now raises
# the fetch with it instead of silently disarming the scanner.
CANDLES = max(int(os.getenv("STRATEGY2_CANDLES", "750")),
              S2.SIGNAL_MIN_CANDLES + 20)
RETAIN_HOURS = float(os.getenv("STRATEGY2_RETAIN_HOURS", "24"))    # how long signals stay on the page
MAX_KEEP = int(os.getenv("STRATEGY2_MAX_KEEP", "60"))
DIGEST_SEC = int(os.getenv("STRATEGY2_DIGEST_SEC", "1800"))        # Telegram: one grouped digest every 30 min
# Meter scores for the N most-liquid symbols are persisted every sweep → the
# /strategy2 heatmap. Universe is volume-sorted, so these finish early in a sweep.
HEATMAP_TOP = int(os.getenv("STRATEGY2_HEATMAP_TOP", "40"))
# High-conviction fired signals (the same score bar live execution uses) send an
# IMMEDIATE Telegram alert that bypasses quiet mode — these are the "I would take
# this trade myself" moments. The 30-min digest still covers everything else.
HC_ALERT = os.getenv("STRATEGY2_HC_ALERT", "true").strip().lower() in ("1", "true", "yes", "on")

# ── Pump Radar ────────────────────────────────────────────────────────────────
# Piggybacks on the sweep's already-fetched candles (zero extra API calls) to
# catch coins moving RIGHT NOW: 1h price change + last-hour volume vs its own
# 24h norm. Alert-grade movers (both thresholds crossed) send an immediate
# Telegram alert; the dashboard's 🚀 Pump Radar strip shows the top list.
#
# PUMPS ONLY are alert-grade. A dump used to fire the same alert with a 📉,
# which reads as "short this" — and momentum shorts are the one signal this
# repo has measured as confidently negative (−0.211R/trade, interval clear of
# zero; top_picks.MOVER_SHORT_NOTE). Falling coins still appear on the strip
# as information about the tape; they are never alerted and never voted.
MOVER_1H_PCT = float(os.getenv("MOVER_1H_PCT", "4"))            # +1h % for alert grade
MOVER_VOL_MULT = float(os.getenv("MOVER_VOL_MULT", "3"))        # last-hour vol vs 24h norm
MOVER_ALERT_COOLDOWN_SEC = int(os.getenv("MOVER_ALERT_COOLDOWN_SEC", "7200"))
MOVER_KEEP = int(os.getenv("MOVER_KEEP", "12"))                 # rows on the dashboard
MOVER_STALE_SEC = 1800                                          # drop entries not re-seen

SIGNALS_FILE = os.path.join(os.path.dirname(__file__), "strategy2_signals.json")

# Latest meter score per top symbol, refreshed in place during each sweep.
LATEST_SCORES: dict = {}
# Latest mover read per symbol, refreshed in place during each sweep.
LATEST_MOVERS: dict = {}
# 📦 Zone re-entries seen this run, plus their per-symbol cooldown. Alert-only
# and deliberately NOT gated on the trend agreement: measured +0.175R with the
# trend vs -0.032R against over 3,653 replayed entries, but the plain signal
# dies when the best five symbols are dropped and the early half of the window
# straddles zero. Recording both halves is what makes the cut answerable.
LATEST_ZONES: dict = {}
_ZONE_STATE: dict = {}

# 🚀 Resistance→support flips seen this run, and the per-symbol alert cooldown.
# The cooldown now survives a restart — see _save_cooldowns.
LATEST_FLIPS: dict = {}

# 🔻 支撐翻壓力 — the breakdown mirror. DETECT-ONLY and kept in its own dict so
# it can never be mistaken for the long book: it is measured at -0.003R against
# its own null (breakout_flip.MEASURED_SHORT), i.e. no edge at all. It is drawn
# on the dashboard because the owner wants to SEE the structure; it must never
# alert and must never open a book row.
LATEST_SHORT_FLIPS: dict = {}
_BFLIP_STATE: dict = {}

# ⚡ 隧道上方爆量 — price already above the middle tunnel with an hour of buying
# underneath it. The cooldown lives ON DISK (vol_thrust.STATE_FILE) rather than
# here, because unlike a flip this is a STATE that persists for hours: an
# in-process cooldown would reset on every restart and re-alert the same surge.
_THRUST_STATE: dict = {}
# Confirmations cost ONE 5m call each. The universe is volume-sorted, so a
# per-sweep counter spends them on the most liquid names first — same burst-cap
# idiom the ⭐ premium alerts use. Reported, never silent.
THRUST_MAX_CONFIRM = int(os.getenv("THRUST_MAX_CONFIRM", "40"))


def _mover_metrics(ohlcv):
    """1h/24h change + last-hour volume vs its 24h average, on CLOSED 15m
    candles. Needs ~25h of history; returns None when there isn't enough."""
    o = ohlcv[:-1] if ohlcv else []                 # drop the forming candle
    if len(o) < 101:
        return None
    closes = [float(c[4]) for c in o]
    vols = [float(c[5]) for c in o]
    if not closes[-5] or not closes[-97]:
        return None
    vol_1h = sum(vols[-4:])
    prior = vols[-100:-4]                           # the 24h before this hour
    avg_1h = sum(prior) / len(prior) * 4
    return {
        "chg_1h": (closes[-1] / closes[-5] - 1) * 100,
        "chg_24h": (closes[-1] / closes[-97] - 1) * 100,
        "vol_mult": (vol_1h / avg_1h) if avg_1h > 0 else 0.0,
        "price": closes[-1],
    }


def _mover_hot(mv: dict) -> bool:
    """Alert-grade = a PUMP with both thresholds crossed. Dumps never qualify:
    the mirror-image "short the dump" is the one measured-negative signal in
    this repo (−0.211R, interval clear of zero) and an alert is a nudge."""
    return (mv.get("chg_1h") or 0) >= MOVER_1H_PCT and \
        (mv.get("vol_mult") or 0) >= MOVER_VOL_MULT


def _top_movers() -> list:
    """Freshest reads, biggest 1h move first, trimmed for the dashboard."""
    cutoff = time.time() - MOVER_STALE_SEC
    rows = [m for m in LATEST_MOVERS.values() if m["ts"] >= cutoff and abs(m["chg_1h"]) >= 1.0]
    rows.sort(key=lambda m: -abs(m["chg_1h"]))
    return rows[:MOVER_KEEP]


def _tv_url(symbol: str) -> str:
    base = symbol.split("/")[0].split(":")[0]
    return f"https://www.tradingview.com/chart/?symbol=BINANCE:{base}{config.QUOTE_ASSET}.P"


# ── BTC regime (once per sweep) ──────────────────────────────────────────────
# Mirrors bot.check_btc_regime: 1h EMA50, price above a RISING ema = bull,
# below a FALLING ema = bear, else neutral. Measured on 120 real fired
# signals + a 60d replay: trading WITH this regime was the single biggest
# win-rate lever, so it gates the ⭐ premium tier below.
def _btc_regime(client) -> str:
    try:
        need = config.BTC_REGIME_EMA + config.BTC_REGIME_SLOPE_LOOKBACK + 5
        rows = client.call("fetch_ohlcv", config.BTC_REGIME_SYMBOL,
                           config.BTC_REGIME_TIMEFRAME, None, need)
        closes = [float(r[4]) for r in rows or []]
        # ONE rule, shared with bot.check_btc_regime and the backtester.
        return indicators.btc_regime_from_closes(
            closes, config.BTC_REGIME_EMA, config.BTC_REGIME_SLOPE_LOOKBACK)
    except Exception as exc:  # noqa: BLE001 — regime is a filter, not a dependency
        print(f"[strategy2] BTC regime check failed: {exc}")
    return "neutral"


def _conviction(direction: str, score) -> int:
    """Score distance from neutral: long 85 ⇒ 85, short 15 ⇒ 85. Robust to a
    literal 0 score (a maximally-bearish short is conviction 100, not 0) —
    `score or 100` would mis-handle it if the trendline factor were ever
    un-pinned and pushed a score to exactly 0."""
    s = 0 if score is None else int(score)
    return s if direction == "long" else 100 - s


def classify_signal(direction: str, score, adx, regime: str) -> dict:
    """Tiering for one fired signal — pure, unit-testable.
    aligned = trades WITH the BTC regime.

    premium was documented as "the measured best gate" and was not measured
    until 2026-08-30 (labs/meter_lab.py), when it turned out to select WORSE
    trades than plain conviction. The alignment requirement is the part that
    hurt, so it now defaults OFF; `aligned` is still computed and reported
    because it is a fact about the signal worth showing, just not a gate."""
    aligned = (direction == "long" and regime == "bull") or \
              (direction == "short" and regime == "bear")
    against = (direction == "long" and regime == "bear") or \
              (direction == "short" and regime == "bull")
    conv = _conviction(direction, score)
    premium = (conv >= config.STRATEGY2_PREMIUM_MIN_SCORE
               and (aligned or not config.STRATEGY2_PREMIUM_REQUIRE_ALIGNED)
               and (adx or 0) >= config.STRATEGY2_PREMIUM_MIN_ADX)
    return {"aligned": aligned, "against": against, "conviction": conv,
            "premium": bool(premium)}


def digest_worthy(sig: dict) -> bool:
    """Does this signal clear the topic's digest bar? (Everything still
    shows on the /strategy2 page — this only limits Telegram noise.)"""
    # Counter-trend signals used to be DROPPED here, and combined with the ⭐
    # gate's alignment requirement that closed both alert paths at once: while
    # BTC sits in a bear regime, every long — including score 100 — produced no
    # immediate alert AND no digest row. Silence, not lateness. That is how
    # BOME fired LONG at score 100 on 2026-08-15 21:13 and nothing was sent,
    # three and a half hours before it moved 16%.
    #
    # They are now shown in their own section rather than suppressed, because
    # the suppression was not earning anything: measured over 22,631 scored
    # signals, aligned is -0.074R and counter-trend is -0.103R, a lift of
    # +0.029R ±0.038 — indistinguishable from zero. A filter that removes half
    # the output for no measurable gain is just a blindfold.
    #
    # Set STRATEGY2_DIGEST_SKIP_COUNTER_BTC=true to restore the old silence.
    if sig.get("against") and config.STRATEGY2_DIGEST_SKIP_COUNTER_BTC:
        return False
    return _conviction(sig.get("direction"), sig.get("score")) >= \
        config.STRATEGY2_DIGEST_MIN_CONV


def universe(client, tickers: dict = None) -> list:
    """All active USDT-margined perps, most-liquid first (so hot coins scan first).
    TradFi stock perps are dropped (EXCLUDE_TRADFI_PERPS) — the account can't
    trade them, so a signal there is a guaranteed -4411 at entry."""
    markets = client.call("load_markets")
    syms = [s for s, m in markets.items()
            if m.get("swap") and m.get("quote") == config.QUOTE_ASSET and m.get("active", True)
            and s.endswith(":" + config.QUOTE_ASSET)
            and not (config.EXCLUDE_TRADFI_PERPS and is_tradfi_market(m))]
    try:
        if tickers is None:
            tickers = client.call("fetch_tickers")
        syms.sort(key=lambda s: (tickers.get(s, {}) or {}).get("quoteVolume") or 0, reverse=True)
    except Exception as exc:  # noqa: BLE001 — sorting is a nicety, not required
        print(f"[strategy2] ticker sort skipped: {exc}")
    return syms


def _load_recent() -> list:
    try:
        with open(SIGNALS_FILE, "r", encoding="utf-8") as f:
            return (json.load(f) or {}).get("signals", [])
    except Exception:  # noqa: BLE001
        return []


def _write(recent: list, scanning: int, done: int) -> None:
    cutoff = time.time() - RETAIN_HOURS * 3600
    recent = [s for s in recent if s.get("ts", 0) >= cutoff][:MAX_KEEP]
    payload = {
        "generated_at": time.time(),
        "last_scan_human": time.strftime("%Y-%m-%d %H:%M:%S"),
        "timeframe": TIMEFRAME,
        "scanning": scanning,
        "done": done,
        "signals": recent,
        # Volume-ranked meter scores for the heatmap (rank preserved via list order).
        "scores": list(LATEST_SCORES.values()),
        # 🚀 Pump Radar rows for the dashboard strip.
        "movers": _top_movers(),
    }
    tmp = atomic_io.tmp_path(SIGNALS_FILE)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f)
    os.replace(tmp, SIGNALS_FILE)


def _fmt_price(p) -> str:
    try:
        return f"{float(p):.6g}"
    except (TypeError, ValueError):
        return str(p)


def premium_alert_text(sig: dict) -> str:
    """The ⭐ premium alert in the shared house style (tg_format): headline ·
    方向 · 標的 · 週期 / 信心·BTC·ADX / monospace 進場停損目標 block / Bybit link /
    免責. Only signals that passed the measured premium gate reach this."""
    direction = sig.get("direction")
    base = sig["base"]
    is_long = direction == "long"
    adx = sig.get("adx")
    head = f"⭐ 精選訊號 · {tg_format.dir_zh(direction)} {base} · {TIMEFRAME}"
    meta = [f"信心 {sig.get('score')}",
            "BTC同向" if sig.get("aligned") else "BTC盤整"]
    if adx:
        meta.append(f"ADX {adx:.0f}")
    lines = [head, " · ".join(meta)]
    plan = tg_format.mono_plan(sig.get("entry"), sig.get("sl"),
                               sig.get("tp1"), sig.get("tp2"), is_long=is_long)
    if plan:
        lines += [tg_format.DIV, plan, tg_format.DIV]
    lines.append(tg_format.bybit_line(base, sig.get("price")))
    lines.append("⚠️ 非投資建議 · 到目標先平半、停損移進場")
    return "\n".join(x for x in lines if x)


DIGEST_MAX_ROWS = int(os.getenv("STRATEGY2_DIGEST_MAX_ROWS", "12"))   # per side


def _digest_text(sigs: list) -> str:
    """ONE clean Strategy-2 digest, 中文為主 — grouped by direction, highest
    conviction first, capped at DIGEST_MAX_ROWS per side (a raw 80-signal
    chop-day list once blew Telegram's 4096-char limit and was lost).
    Row price = live BYBIT price when the coin trades there (one cached bulk
    ticker call), otherwise the Binance signal price."""
    longs = sorted([s for s in sigs if s["direction"] == "long"], key=lambda s: -s["score"])
    shorts = sorted([s for s in sigs if s["direction"] == "short"], key=lambda s: s["score"])
    lines = [f"📊 策略2 訊號榜 · {TIMEFRAME}",
             f"— 最近 {DIGEST_SEC // 60} 分鐘 · {len(sigs)} 個新訊號 —"]

    def _price_part(s):
        px = bybit_data.last_price(s["base"])
        return f"Bybit {_fmt_price(px)}" if px is not None else _fmt_price(s.get("price"))

    def _side(title, rows):
        if not rows:
            return
        lines.append(f"\n{title}")
        cells = [("", "幣種", "信心", "現價", "停損", "目標")]
        for s in rows[:DIGEST_MAX_ROWS]:
            has_plan = s.get("sl") and s.get("tp2")
            cells.append(("⭐" if s.get("premium") else "•", s["base"],
                          s["score"], _price_part(s),
                          _fmt_price(s["sl"]) if has_plan else "",
                          _fmt_price(s["tp2"]) if has_plan else ""))
        lines.append(tg_format.pre_table(cells, align="llrrrr"))
        if len(rows) > DIGEST_MAX_ROWS:
            lines.append(f"…還有 {len(rows) - DIGEST_MAX_ROWS} 個 (完整清單見網頁)")

    # Counter-trend gets its OWN section, not a merge. Sorting it in beside the
    # aligned rows would hide the one fact that distinguishes them, and these
    # were invisible until now precisely because nobody had to look at them.
    _side("🟢 做多", [s for s in longs if not s.get("against")])
    _side("🔴 做空", [s for s in shorts if not s.get("against")])
    counter = [s for s in longs + shorts if s.get("against")]
    if counter:
        _side("⚠️ 逆勢 (與 BTC 方向相反)", counter)
        # The number is stated because this section exists at the owner's
        # request against the measurement, not because of it.
        lines.append("逆勢訊號實測 −0.10R/筆 (22,631 筆)，跟順勢的 −0.07R "
                     "沒有統計差異 —— 兩邊都是負的。這裡只是不再幫你隱藏。")
    lines.append("\n⭐ = 精選 (信心+BTC同向+趨勢確認) · 僅供參考，非投資建議")
    return "\n".join(lines)


def _send_digest(sigs: list) -> str:
    """Send the digest on the DIGEST_SEC cadence (default every 30 min) instead
    of a message per signal. Only signals clearing the digest bar (conviction
    ≥ STRATEGY2_DIGEST_MIN_CONV, not counter-BTC) reach Telegram — the raw
    70/30 firehose measured ~49% TP1-first / 65% eventual-SL, and sending
    coin-flips is what made the topic's win rate feel awful. Everything still
    shows on the /strategy2 page.

    Returns 'sent' | 'suppressed' | 'muted' | 'failed'. Separate outcomes,
    not one False: this used to return a bare False both when Telegram
    rejected the message AND when every signal was deliberately held back, so
    the caller logged a quiet market as "digest of 19 signal(s) FAILED". All 14
    FAILED lines in strategy2.log were that — zero were real send errors —
    which is exactly the kind of false alarm that trains you to ignore the log.

    'muted' is the same lesson again. The Telegram sender drops a muted kind
    and answers False, and the 's2' kind has been muted by default since
    2026-09-05 — so from then on EVERY digest was logged as FAILED: 405 lines
    between 09-19 and 09-28 and not one real send error among them.
    """
    rows = [s for s in sigs if digest_worthy(s)]
    if not rows:
        if sigs:
            print(f"[strategy2] digest: all {len(sigs)} signal(s) below the "
                  f"topic bar (conv<{config.STRATEGY2_DIGEST_MIN_CONV} or "
                  f"counter-BTC) — nothing sent")
        return "suppressed"
    try:
        import alert_prefs
        if alert_prefs.is_muted("s2"):
            return "muted"
    except Exception:  # noqa: BLE001 — a prefs failure falls through to the send
        pass
    try:
        ok = telegram_utils.send_message(_digest_text(rows),
                                         parse_mode="HTML", channel="signals",
                                         kind="s2")
        return "sent" if ok else "failed"
    except Exception as exc:  # noqa: BLE001 — a failed alert must never kill the loop
        print(f"[strategy2] digest send failed: {telegram_utils.redact(exc)}")
        return "failed"


# ── candle cache ─────────────────────────────────────────────────────────────
# Closed 15m candles only change once per 15-min bucket, but the sweep runs
# every ~5 min — so 2 of every 3 sweeps used to re-download identical data
# for ~530 symbols (measured 172s/sweep, all of it Binance rate-limit
# spacing). Now a symbol is re-fetched only when a NEW bucket has started;
# in between, the cached rows are reused with just the forming candle
# refreshed from the bulk ticker the sweep already fetches for volume
# sorting. Signal semantics are unchanged (closed bars identical, live
# price fresher than the old snapshot). Kill switch: STRATEGY2_OHLCV_CACHE.
OHLCV_CACHE_ON = os.getenv("STRATEGY2_OHLCV_CACHE", "true").strip().lower() \
    in ("1", "true", "yes", "on")
_TF_SEC = 900                       # matches TIMEFRAME (15m)
_ohlcv_cache: dict = {}             # sym -> {"bucket": int, "rows": list}


def _bucket(ts: float) -> int:
    return int(ts // _TF_SEC)


def _patch_forming(rows: list, px, now: float) -> list:
    """Refresh cached rows' forming candle with the live ticker price: update
    close, stretch high/low. Appends a synthetic forming candle when the
    cache snapshot ended exactly on a bucket boundary. Mutates in place so
    the intra-bucket high/low keeps accumulating across sweeps."""
    if not px:
        return rows
    cur_open_ms = _bucket(now) * _TF_SEC * 1000
    if rows and int(rows[-1][0]) >= cur_open_ms:
        last = rows[-1]
        last[2] = max(last[2], px)
        last[3] = min(last[3], px)
        last[4] = px
    else:
        rows.append([cur_open_ms, px, px, px, px, 0.0])
    return rows


def _get_ohlcv(client, sym: str, tickers: dict, now: float = None):
    """Cache-aware candle fetch (see the cache note above)."""
    now = now or time.time()
    if OHLCV_CACHE_ON:
        slot = _ohlcv_cache.get(sym)
        if slot and slot["bucket"] == _bucket(now):
            px = (tickers.get(sym) or {}).get("last")
            return _patch_forming(slot["rows"], px, now), True
    rows = client.call("fetch_ohlcv", sym, TIMEFRAME, None, CANDLES)
    if OHLCV_CACHE_ON and rows:
        _ohlcv_cache[sym] = {"bucket": _bucket(now), "rows": rows}
    return rows, False


# ── cooldowns that survive a restart ────────────────────────────────────────
# Every "don't alert this coin again for N hours" map in this process lived in
# memory, so a restart forgot them and the first sweep after it re-fired every
# signal still inside its window. Measured 2026-09-28: 48 scanner restarts
# since 09-20, and ALL 127 same-coin repeats in S2's outcome record in that
# span came within 15 min of one — overall 1,069 of 29,105 records (3.7%) were
# a second copy of one signal, 987 of them with the identical result. Zones and
# flips re-fired the same way: 4 zones after each of that day's two restarts,
# counted twice by the book.
COOLDOWN_FILE = os.path.join(os.path.dirname(__file__), "sweep_cooldowns.json")
_DEFAULT_COOLDOWN_FILE = COOLDOWN_FILE
# Longer than any cooldown restored here (S2 4h, flips 4h, zones 6h), so an
# entry is never dropped while it could still suppress a repeat.
_COOLDOWN_KEEP_SEC = 24 * 3600


def _cooldown_path():
    # The suite never writes the production file — only a path it chose itself.
    if "pytest" in sys.modules and COOLDOWN_FILE == _DEFAULT_COOLDOWN_FILE:
        return None
    return COOLDOWN_FILE


def _fresh(m: dict, now: float) -> dict:
    return {k: t for k, t in (m or {}).items()
            if isinstance(t, (int, float)) and now - t < _COOLDOWN_KEEP_SEC}


def _save_cooldowns(last_alert: dict, now: float = None) -> None:
    """S2's own alert map plus the zone and flip ones. Tuple keys are joined
    with "|", which no ccxt symbol contains."""
    p = _cooldown_path()
    if not p:
        return
    now = now if now is not None else time.time()
    data = {"alert": _fresh({"|".join(k): t for k, t in (last_alert or {}).items()}, now),
            "zone": _fresh(_ZONE_STATE.get("last"), now),
            "flip": _fresh(_BFLIP_STATE.get("last"), now)}
    tmp = atomic_io.tmp_path(p)
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, p)
    except OSError as exc:
        print(f"[strategy2] cooldown save failed: {exc}")


def _load_cooldowns(now: float = None) -> dict:
    """Restore all three; returns S2's alert map. Missing or unreadable means
    starting empty — exactly the old behaviour, never worse."""
    p = _cooldown_path()
    if not p:
        return {}
    now = now if now is not None else time.time()
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f) or {}
    except (OSError, ValueError):
        return {}
    _ZONE_STATE.setdefault("last", {}).update(_fresh(d.get("zone"), now))
    _BFLIP_STATE.setdefault("last", {}).update(_fresh(d.get("flip"), now))
    return {tuple(k.split("|")): t for k, t in _fresh(d.get("alert"), now).items()}


def _at_fire(client, sym: str, ohlcv: list, sig: dict, stop_bounds: tuple = None):
    """Re-plan a fired flip or zone from the price when its alert goes out.

    The detector reads the last CLOSED 15m candle and plans from its close;
    this sweep reaches the symbol a median 222 s later and publishes then, and
    a follower can only trade from here — so the alert, the card and the book
    all enter at this price (strategy4_outcomes.at_fire). A fresh ticker read,
    not ohlcv[-1]: on a cached bucket that close is the sweep-start ticker, up
    to a whole sweep old. `stop_bounds` is the detector's own stop-% rule,
    checked on the stop a follower actually has. Returns the void reason, or
    None."""
    import strategy4_outcomes as S4O
    now = time.time()
    px = None
    try:
        px = float((client.call("fetch_ticker", sym) or {}).get("last") or 0) or None
    except Exception:  # noqa: BLE001 — a failed read falls back, never costs the signal
        px = None
    if px is None:
        try:
            px = float(ohlcv[-1][4]) or None
        except (TypeError, ValueError, IndexError):
            px = None
    plan, void = S4O.at_fire(sig.get("plan") or {}, px, sig.get("side"),
                             stop_bounds=stop_bounds)
    bar_ts = int(sig.get("ts") or 0)
    sig.update(plan=plan, fire_px=px, void=void,
               fire_lag_s=round(now - (bar_ts / 1000.0 + _TF_SEC)) if bar_ts else None)
    return void


def scan_once(client, recent: list, last_alert: dict, pending: list) -> list:
    btc_regime = _btc_regime(client)              # once per sweep, for the ⭐ gate
    premium_alerts_sent = 0                        # burst cap (per-sweep)
    try:
        tickers = client.call("fetch_tickers") or {}
    except Exception:  # noqa: BLE001 — tickers are reused for sort + cache
        tickers = {}
    syms = universe(client, tickers)
    total = len(syms)
    hits = 0
    # Liveness, not freshness. This file was REWRITTEN every sweep while
    # carrying zero signals for three days, so every mtime check called the
    # scanner healthy. A quiet market and a disarmed scanner look identical in
    # the signal count — but not here: a quiet market still produces USABLE
    # reads that simply don't fire, while a disarmed one produces nothing but
    # insufficient-history reads. Counting them separates the two.
    unusable = 0
    # ⚡ 隧道上方爆量, per sweep. The funnel counts SURVIVORS at each stage
    # rather than first-failures: on a normal sweep almost every symbol fails
    # the tunnel gate, and a first-failure tally reads identically whether the
    # detector is discriminating or hardcoded to False.
    _THRUST_FUNNEL = {"above": 0, "confirmed": 0, "fired": 0}
    _THRUST_CANDIDATES: list = []
    _THRUST_STORE = __import__("vol_thrust").load_state()
    # the cooldown survives a restart: rebuilt from the hits kept on disk
    __import__("vol_thrust").seed_cooldowns(_THRUST_STATE, _THRUST_STORE)
    for stale in [s for s in _ohlcv_cache if s not in set(syms)]:
        del _ohlcv_cache[stale]                 # delisted symbols leave the cache
    print(f"[strategy2] scanning {total} {TIMEFRAME} perps…")
    for i, sym in enumerate(syms):
        try:
            ohlcv, cached = _get_ohlcv(client, sym, tickers)
            hits += cached
        except RateLimitCooldownError as exc:
            print(f"[strategy2] cooldown: {exc}; pausing 30s")
            time.sleep(30)
            continue
        except Exception:  # noqa: BLE001 — a bad/new symbol must not kill the sweep
            continue

        try:
            res = S2.compute_signal(ohlcv)
        except Exception as exc:  # noqa: BLE001
            print(f"[strategy2] compute error {sym}: {exc}")
            continue

        unusable += bool(res.get("insufficient"))

        if i < HEATMAP_TOP:
            LATEST_SCORES[sym] = {
                "symbol": sym, "base": sym.split("/")[0],
                "score": res.get("score"), "price": res.get("price"),
                "ts": time.time(), "tv_url": _tv_url(sym),
            }

        # 🔻 支撐翻壓力 — the mirror, on the same candles. Watch-only: see
        # LATEST_SHORT_FLIPS and breakout_flip.MEASURED_SHORT for why it does
        # not alert.
        try:
            import breakout_flip as _bfm
            _bfs = _bfm.consider_short(sym, ohlcv, _BFLIP_STATE, time.time())
            if _bfs:
                LATEST_SHORT_FLIPS[sym] = {**_bfs, "tv_url": _tv_url(sym)}
        except Exception as exc:  # noqa: BLE001 — never kill the sweep
            print(f"[bflip-short] {sym}: {exc}")

        # 🚀 壓力翻支撐 — same candles again, still no extra API call. Broke a
        # multi-touch resistance zone, came back, the zone held as support, and
        # nothing overhead. Detection only; the numbers behind it are in
        # breakout_flip.MEASURED and every interval straddles zero.
        try:
            import breakout_flip
            # Did this symbol fire a LONG triangle recently? `recent` already
            # holds every fired signal with its timestamp, so the sequence the
            # owner trades costs one list scan rather than ~24 extra
            # compute_signal calls per flip.
            _now = time.time()
            _tri = max((s["ts"] for s in recent
                        if s.get("symbol") == sym and s.get("direction") == "long"
                        and _now - s["ts"] <= breakout_flip.TRIANGLE_WINDOW_SEC),
                       default=None)
            _bf = breakout_flip.consider(sym, ohlcv, _BFLIP_STATE, _now,
                                         recent_long_ts=_tri)
            # Planned from the price when the alert goes out. One that was
            # already through its stop or target by then is counted by the
            # book and goes no further: nobody could have followed it.
            _void = _at_fire(client, sym, ohlcv, _bf) if _bf else None
            if _bf:
                _save_cooldowns(last_alert)
            if _bf and _void:
                import flip_outcomes
                flip_outcomes.note(_bf)
                print(f"[flip] {sym} void at alert time: {_void} "
                      f"(signal {_bf['plan'].get('entry')}, now {_bf.get('fire_px')})")
            elif _bf:
                LATEST_FLIPS[sym] = {**_bf, "tv_url": _tv_url(sym)}
                # Written to disk BEFORE the alert: a Telegram failure must not
                # cost the record. The track record is the only thing that can
                # ever settle whether this pattern pays.
                import flip_outcomes
                flip_outcomes.note(_bf)
                # …and into the UNCAPPED log. flip_outcomes declines a signal
                # when its 8 slots are full — 824 declined against 82 taken —
                # so its book cannot answer "what would a different rule have
                # done", because the trades that rule would have taken instead
                # were never settled. trade_log records every signal and lets
                # each variant apply its own filter and capacity at read time.
                try:
                    import trade_log
                    trade_log.note(_bf, "flip")
                except Exception as exc:  # noqa: BLE001 — never kill the sweep
                    print(f"[tradelog] flip record failed: {exc}")
                # 📲 a dashboard ⭐ to the phones that want this board (star_push —
                # the same rule the ⭐ row applies, sent with that cut's real record).
                try:
                    import star_push
                    star_push.offer("flip", _bf)
                except Exception as exc:  # noqa: BLE001 — a push never costs a signal
                    print(f"[star-push] flip: {exc}")
                telegram_utils.send_message(
                    breakout_flip.format_alert(sym, _bf, _bf["plan"]),
                    parse_mode="HTML", force=True, channel="signals",
                    kind="flip")
                print(f"[flip] {sym} zone {_bf['zone_top']:.6g} held · "
                      f"{'blue sky' if _bf['blue_sky'] else 'room %.1f%%' % (_bf['room_pct'] or 0)}"
                      + (" · ⭐ 完整型態 (三角→翻轉→無壓)" if _bf.get("full_setup") else ""))
        except Exception as exc:  # noqa: BLE001 — detection never kills the sweep
            print(f"[flip] {sym} error: {exc}")

        # 📦 Zone re-entry (SELL/LONG at the box). The 15m read is pure
        # geometry on candles already in hand — CPU, no API budget. The 5m
        # confirmation costs ONE call and is only asked after a 15m entry has
        # passed everything free, so it fires a handful of times a sweep
        # rather than 300.
        try:
            import zones
            _zs = zones.consider(
                sym, ohlcv, _ZONE_STATE, _now,
                fetch_tf=lambda _s, _tf, _n: client.call("fetch_ohlcv", _s, _tf, None, _n))
            # Same as the flip above: planned from the price at alert time,
            # and a void one is counted by the book and shown nowhere.
            _zvoid = (_at_fire(client, sym, ohlcv, _zs,
                               stop_bounds=(zones.MIN_STOP_PCT * 100,
                                            zones.MAX_STOP_PCT * 100))
                      if _zs else None)
            if _zs:
                _save_cooldowns(last_alert)
            if _zs and _zvoid:
                import zone_outcomes
                zone_outcomes.note(_zs)
                print(f"[zone] {sym} void at alert time: {_zvoid}")
            elif _zs:
                LATEST_ZONES[sym] = {**_zs, "tv_url": _tv_url(sym)}
                import zone_outcomes
                zone_outcomes.note(_zs)
                try:
                    import trade_log
                    trade_log.note(_zs, "zone")
                except Exception as exc:  # noqa: BLE001
                    print(f"[tradelog] zone record failed: {exc}")
                # 📲 a dashboard ⭐ to the phones that want this board (star_push —
                # the same rule the ⭐ row applies, sent with that cut's real record).
                try:
                    import star_push
                    star_push.offer("zone", _zs)
                except Exception as exc:  # noqa: BLE001 — a push never costs a signal
                    print(f"[star-push] zone: {exc}")
                # NO EXECUTION FROM HERE. This sweep reads BINANCE candles,
                # and sending its signals to a Bybit account is the mismatch
                # that lost 11 trades in a row: GRASS was scored a target on
                # Binance data while the real position stopped out. The
                # executor is driven by zone_bybit_scan, which detects on the
                # venue that holds the money.
                print(f"[zone] {sym} {_zs['side']} at {_zs['kind']} "
                      f"{_zs['zone_bottom']:.6g}-{_zs['zone_top']:.6g} "
                      f"x{_zs['touches']}"
                      # None = the slope could not be fitted. Saying 逆勢
                      # there claims the setup fights a trend nobody measured,
                      # so an unreadable trend says nothing at all.
                      + ("" if _zs['with_trend'] is None
                         else (" · 順勢" if _zs['with_trend'] else " · 逆勢"))
                      + f" · 5m {_zs.get('tf5', 'unknown')}")
        except Exception as exc:  # noqa: BLE001 — detection never kills the sweep
            print(f"[zone] {sym} error: {exc}")

        # ⚡ 隧道上方爆量 — COLLECT here, confirm after the loop.
        # The tunnel read is free on the candles already in hand. The surge
        # read is not: it costs one 5m call, and it has to be a 5m call
        # because this sweep caches candles per 15m bucket and never patches
        # VOLUME onto the forming bar, so volume that arrived inside the
        # current bucket is invisible here. A detector reading only these
        # candles would always be up to 20 minutes late and nothing would
        # say so.
        #
        # Deferred rather than inline because the calls are CAPPED and the cap
        # binds hard: on a broadly bullish morning 81 of the top 100 symbols
        # sit above their tunnel. Confirming inline spends the budget in
        # volume order — on whoever came first — instead of on whoever is
        # actually being bought. Collecting first costs nothing and lets the
        # budget go to the highest 15m volume ratio.
        try:
            import vol_thrust
            _t_read = vol_thrust.tunnel_read(ohlcv)
            if _t_read and _t_read["above"] and \
                    _t_read["atr_pct"] >= vol_thrust.MIN_ATR_PCT:
                _THRUST_FUNNEL["above"] += 1
                _THRUST_CANDIDATES.append(
                    (vol_thrust.recent_volume_rank(ohlcv), sym, ohlcv))
        except Exception as exc:  # noqa: BLE001 — detection never kills the sweep
            print(f"[thrust] {sym} error: {exc}")

        # 🚀 Pump Radar — reuses this symbol's candles, no extra API call.
        mv = _mover_metrics(ohlcv)
        if mv:
            hot = _mover_hot(mv)
            LATEST_MOVERS[sym] = {
                "symbol": sym, "base": sym.split("/")[0], "hot": hot,
                "ts": time.time(), "tv_url": _tv_url(sym), **mv,
            }
            key = ("mover", sym)
            now_ts = time.time()
            if hot and now_ts - last_alert.get(key, 0) >= MOVER_ALERT_COOLDOWN_SEC:
                last_alert[key] = now_ts
                _save_cooldowns(last_alert, now_ts)
                arrow, zh = "🚀", "急拉"
                base_ = sym.split("/")[0]
                print(f"[strategy2] MOVER {base_} {mv['chg_1h']:+.1f}% 1h "
                      f"vol {mv['vol_mult']:.1f}x")
                try:
                    by_line = bybit_data.price_line(base_, fallback_price=mv["price"])
                    telegram_utils.send_message(
                        # A mover is market news, so it goes to 訊號 rather
                        # than to the general 警報 topic, which is retired.
                        channel="signals",
                        kind="mover",
                        message=f"{arrow} {zh} MOVER · {base_} 一小時 {mv['chg_1h']:+.1f}%\n"
                        f"成交量 {mv['vol_mult']:.1f}× 平常 · 24h {mv['chg_24h']:+.1f}%"
                        + (f"\n{by_line}" if by_line else "")
                        + f"\n{bybit_data.trade_url(base_) or _tv_url(sym)}",
                        force=True)
                except Exception as exc:  # noqa: BLE001 — alert must never kill the sweep
                    print(f"[strategy2] mover alert failed {sym}: {exc}")
                # DOES A PUMP KEEP GOING? The alert is framed as market news
                # and carries no recommendation, but a 🚀 on the board is read
                # as one, so the continuation is worth measuring. Direction is
                # the direction it JUST moved — the claim being tested is
                # "it carries on", which is the one every reader infers.
                try:
                    import followthrough
                    followthrough.note(
                        "mover", sym, mv.get("price"),
                        1 if mv["chg_1h"] > 0 else -1, ts=now_ts,
                        meta={"chg_1h": mv.get("chg_1h"),
                              "chg_24h": mv.get("chg_24h"),
                              "vol_mult": mv.get("vol_mult")})
                except Exception as exc:  # noqa: BLE001
                    print(f"[strategy2] mover followthrough failed: {exc}")

        if res.get("signal"):
            direction = res["signal"]
            key = (sym, direction)
            now = time.time()
            if now - last_alert.get(key, 0) >= ALERT_COOLDOWN_SEC:
                last_alert[key] = now
                _save_cooldowns(last_alert, now)
                sig = {
                    "symbol": sym,
                    "base": sym.split("/")[0],
                    "direction": direction,
                    "score": res["score"],
                    "price": res["price"],
                    "ts": now,
                    "tv_url": _tv_url(sym),
                }
                # ⭐ premium tiering — the measured win-rate gate (see config):
                # conviction + BTC-regime alignment + ADX trend confirmation.
                try:
                    adx = indicators.calculate_adx(ohlcv)
                except Exception:  # noqa: BLE001
                    adx = None
                tier = classify_signal(direction, sig["score"], adx, btc_regime)
                sig.update({"adx": round(adx, 1) if adx is not None else None,
                            "btc_regime": btc_regime, "aligned": tier["aligned"],
                            "against": tier["against"], "premium": tier["premium"]})
                # The symbol's own 1h ATR% (4 × 15m closed bars → 1h), so the
                # outcome tracker can cohort this signal as "lowvol" and
                # /reality can say whether S1's low-volatility finding holds
                # for S2 too. Recorded, never gated on.
                try:
                    _a = indicators.atr_pct(indicators.resample_ohlcv(ohlcv[:-1], 4))
                    sig["atr_pct_1h"] = round(_a, 3) if _a is not None else None
                except Exception:  # noqa: BLE001 — a missing reading is not a missing signal
                    sig["atr_pct_1h"] = None
                # Trade plan attached to every fired signal, so the Telegram
                # alert/digest and the /strategy2 page show a complete
                # Entry/SL/TP plan, not just a naked price. ⭐ signals publish
                # the measured premium geometry; the rest keep the classic
                # 1.5×ATR / 1R / 2R plan.
                try:
                    levels_fn = (s2_plan.premium_trade_levels if sig["premium"]
                                 else s2_plan.trade_levels)
                    entry, sl, tp1, tp2 = levels_fn(
                        res["price"], direction == "long", s2_plan.atr(ohlcv))
                    sig.update({"entry": entry, "sl": sl, "tp1": tp1, "tp2": tp2})
                except Exception as exc:  # noqa: BLE001 — plan is a bonus, never blocks
                    print(f"[strategy2] plan calc failed {sym}: {exc}")
                # Fee-burn guard: a stop closer than STRATEGY2_MIN_STOP_PCT of
                # price is untradeable noise (USDC once fired 82 signals in 60d
                # with a 0.002% stop — fees alone ≈ 55R). Drop it entirely.
                if sig.get("sl") and sig.get("entry"):
                    stop_pct = abs(sig["entry"] - sig["sl"]) / sig["entry"]
                    if stop_pct < config.STRATEGY2_MIN_STOP_PCT:
                        print(f"[strategy2] drop {sig['base']} {direction}: stop "
                              f"{stop_pct * 100:.3f}% < "
                              f"{config.STRATEGY2_MIN_STOP_PCT * 100:.1f}% floor "
                              f"(fee-burn)")
                        continue
                recent.insert(0, sig)
                pending.append(sig)                  # buffered → next 30-min digest
                print(f"[strategy2] SIGNAL {direction.upper()} {sig['base']} "
                      f"score {sig['score']}"
                      f"{' ⭐PREMIUM' if sig['premium'] else ''}")
                # ⭐ premium signals alert IMMEDIATELY (bilingual, Bybit data)
                # and punch through quiet mode. Deduped by the 4h cooldown
                # above. This replaces the old score-only HC alert — measured
                # on real fires, score alone did NOT raise the win rate. Burst-
                # capped per sweep (STRATEGY2_PREMIUM_ALERTS_PER_SWEEP): extras
                # still ride the 30-min digest + the page, just no instant push.
                cap = config.STRATEGY2_PREMIUM_ALERTS_PER_SWEEP
                if HC_ALERT and sig["premium"] and (cap <= 0 or premium_alerts_sent < cap):
                    premium_alerts_sent += 1
                    try:
                        telegram_utils.send_message(
                            premium_alert_text(sig), force=True,
                            channel="signals", kind="s2")
                    except Exception as exc:  # noqa: BLE001 — alert must never kill the sweep
                        print(f"[strategy2] premium alert failed {sym}: {exc}")
                elif HC_ALERT and sig["premium"]:
                    print(f"[strategy2] ⭐ {sig['base']} over per-sweep alert cap "
                          f"({cap}) — digest only")
                _write(recent, total, i + 1)        # surface on the page immediately

        if (i + 1) % 25 == 0:
            _write(recent, total, i + 1)            # progress for the page

    _write(recent, total, total)

    # ⚡ The 5m confirmation pass — highest 15m volume ratio first, capped.
    # Ranked on a BUCKET-OLD reading, which is fine for choosing who to LOOK
    # at and would not be fine as a gate: it cannot see the newest volume, so
    # it decides priority, never outcome.
    try:
        import vol_thrust
        for _rank, _sym, _rows in sorted(_THRUST_CANDIDATES,
                                         key=lambda c: -c[0])[:THRUST_MAX_CONFIRM]:
            _THRUST_FUNNEL["confirmed"] += 1
            try:
                _ts = vol_thrust.consider(
                    _sym, _rows, _THRUST_STATE, time.time(),
                    fetch_tf=lambda _s, _tf, _n: client.call(
                        "fetch_ohlcv", _s, _tf, None, _n))
            except Exception as exc:  # noqa: BLE001 — one symbol, not the pass
                print(f"[thrust] confirm {_sym}: {exc}")
                continue
            if _ts:
                _THRUST_FUNNEL["fired"] += 1
                _THRUST_STORE = vol_thrust.note(_ts, _THRUST_STORE, time.time())
                # …and into the OUTCOME book. vol_thrust's own state records
                # sightings only, so without this the card carried a backtest
                # and could never accumulate anything to check it against.
                try:
                    import thrust_outcomes
                    thrust_outcomes.note(_ts, time.time())
                except Exception as exc:  # noqa: BLE001 — never kill the sweep
                    print(f"[thrust] outcome record failed: {exc}")
                # 📲 a dashboard ⭐ to the phones that want this board (star_push —
                # the same rule the ⭐ row applies, sent with that cut's real record).
                try:
                    import star_push
                    star_push.offer("thrust", _ts)
                except Exception as exc:  # noqa: BLE001 — a push never costs a signal
                    print(f"[star-push] thrust: {exc}")
                print(f"[thrust] {_sym} 隧道上方 +{_ts['above_pct']:.2f}% · "
                      f"這小時量 {_ts['vol_mult']:.1f}x · "
                      f"買方 {100 * (_ts['buy_share'] or 0):.0f}% · "
                      f"延遲 {_ts['age_s']}s")
    except Exception as exc:  # noqa: BLE001
        print(f"[thrust] confirm pass failed: {exc}")

    # ⚡ Both numbers, always: "0 fired" alone cannot be told apart from a
    # detector that never ran. `above` is the free gate, `confirmed` is how
    # many 5m calls were actually spent, and the cap is named when it bites.
    _tf = _THRUST_FUNNEL
    _skipped = max(0, _tf["above"] - _tf["confirmed"])
    _capped = f" · {_skipped} above the tunnel NOT confirmed (cap)" if _skipped else ""
    print(f"[thrust] {_tf['fired']} fired · {_tf['above']} above the tunnel · "
          f"{_tf['confirmed']}/{THRUST_MAX_CONFIRM} 5m confirms{_capped}")
    _THRUST_STORE["skipped_cap"] = _skipped
    try:
        import vol_thrust
        _THRUST_STORE["ran_ts"] = time.time()
        _THRUST_STORE["scanned"] = total
        _THRUST_STORE["confirmed"] = _tf["confirmed"]
        _THRUST_STORE["confirm_cap"] = THRUST_MAX_CONFIRM
        _THRUST_STORE["funnel"] = dict(_tf)
        vol_thrust.save_state(_THRUST_STORE)
    except Exception as exc:  # noqa: BLE001
        print(f"[thrust] state save failed: {exc}")
    if OHLCV_CACHE_ON:
        print(f"[strategy2] candle cache: {hits} reused / {total - hits} fetched")
    # A handful of insufficient reads is normal — newly listed perps have no
    # history yet. Nearly ALL of them is not a market condition, it is a broken
    # scanner, and it is the ONLY thing that separates the two from outside.
    if total and unusable >= max(10, int(total * 0.9)):
        print(f"[strategy2] ⚠ DISARMED: {unusable}/{total} symbols returned "
              f"insufficient history — compute_signal cannot fire on ANY of "
              f"them. Fetching {CANDLES} candles, meter needs "
              f"{S2.SIGNAL_MIN_CANDLES}. This is not a quiet market.")

    # 👀 每日觀察清單 — fold this sweep's sightings into today's tally here, on
    # the scanner's cadence, instead of only when somebody opens the dashboard.
    #
    # ⚠️ THE TALLY IS WHAT STAMPS EACH COIN'S ANCHOR PRICE. Leaving it to page
    # loads meant "the price when the third engine agreed" was in fact "the
    # price the next time a human looked", which on a quiet evening is hours
    # later and several percent away. Runs LAST because it reads the state
    # files this sweep has just written, _write() included.
    #
    # Costs no exchange call: every source is a file, and `tickers` is the bulk
    # snapshot this sweep already paid for. The base → symbol map comes from
    # the exchange's own market list rather than from gluing "/USDT:USDT" onto
    # a base name — a base is not an asset id, and that shortcut is the one
    # that once sized a live order 344x wrong.
    try:
        import daily_watch
        _mk = getattr(getattr(client, "exchange", None), "markets", None) or {}
        _by_base = {}
        for _sym in tickers:
            _m = _mk.get(_sym) or {}
            if _m.get("swap") and _m.get("quote") == "USDT" and _m.get("base"):
                _by_base[_m["base"]] = _sym
        daily_watch.refresh(price_of=lambda b: (
            tickers.get(_by_base.get(b)) or {}).get("last"))
    except Exception as exc:  # noqa: BLE001 — a watchlist never kills a sweep
        print(f"[watch] refresh failed: {exc}")
    return recent


# 15m candles close on the quarter hour. INTERVAL_SEC divides 900 exactly, so
# aligning the loop to the wall clock puts a sweep right after EVERY close
# instead of wherever the previous sweep happened to finish.
SETTLE_SEC = float(os.getenv("STRATEGY2_SETTLE_SEC", "20"))


def _sleep_until_next_slot(now: float = None) -> float:
    """Seconds to wait so the next sweep starts just after a wall-clock slot.

    Unaligned, a sweep read a candle that had closed anywhere from 0 to
    INTERVAL_SEC seconds ago — the age depended on when the loop happened to
    come round, which is a function of how long unrelated work took. Aligned,
    a 15m close is always picked up on the next slot, so the age is bounded by
    SETTLE_SEC plus the sweep's own duration.

    SETTLE_SEC exists because the just-closed candle is not immediately
    retrievable; asking at :00.000 can return the previous bar or a partial
    one, which would read the market one candle late.

    The 15s floor is kept from the old pacing: if a sweep overruns its slot,
    the next one starts promptly rather than idling to the following slot, but
    the loop still cannot spin.
    """
    now = time.time() if now is None else now
    elapsed_in_slot = (now - SETTLE_SEC) % INTERVAL_SEC
    return max(15.0, INTERVAL_SEC - elapsed_in_slot)


def _crowd_loop() -> None:
    """🐋 OI radar on ITS OWN clock, in a daemon thread.

    It used to run at the end of each 15m sweep, which made its cadence the
    SWEEP's cadence, not its own: measured from the logs, ticks landed 317s to
    709s apart (mean ~500s) against a configured CROWD_RUN_EVERY_SEC of 240.
    A pile-up could therefore sit undetected for up to twelve minutes, and the
    variance came from however long the 300-symbol scan happened to take that
    round — nothing to do with open interest.

    Decoupled, the cadence is its own. The radar already self-paces on
    RUN_EVERY_SEC and already upgrades near-gate symbols with a LIVE openInterest
    read (crowd_radar.live_oi), so the binned 15m history is not the floor.

    WHY A THREAD IS SAFE HERE. The radar talks to Binance's PUBLIC fapi
    endpoints with its own pacing, and the work is ~290 weight-1 calls per
    tick — under 2 req/s even at the faster cadence, against a 2400
    weight/minute IP budget shared with the sweep. It writes one state file
    atomically and takes no lock the sweep holds. Daemon, so it can never keep
    the process alive after the scanner exits.
    """
    import crowd_radar
    while True:
        try:
            crowd = crowd_radar.tick()
            if crowd.get("checked"):
                print(f"[crowd] checked {crowd['checked']} · "
                      f"{crowd.get('shown', 0)} extreme · "
                      f"{crowd.get('alerted', 0)} alerted"
                      + (f" · {crowd['held_back']} held back (cap)"
                         if crowd.get("held_back") else ""))
        except Exception as exc:  # noqa: BLE001 — a watch-only scan never kills the loop
            print(f"[strategy2] crowd radar error: {exc}")
        # Wake often; tick() itself decides whether enough time has passed, so
        # the cadence stays governed by CROWD_RUN_EVERY_SEC in one place.
        time.sleep(20)


def main() -> None:
    print(f"[strategy2] 15m signal scanner starting — interval {INTERVAL_SEC}s, "
          f"cooldown {ALERT_COOLDOWN_SEC}s. ALERT-ONLY: this process has no order path.")
    threading.Thread(target=_crowd_loop, name="crowd-radar", daemon=True).start()
    # 📱 LINE 開機通知 + webhook 自動註冊(quick-tunnel 網址每次重啟都會換,
    # 由程式打 LINE API 重新指向,不必手動改 console)。
    try:
        import line_push
        if line_push.enabled():
            # sync_webhook() ALWAYS runs — it re-points LINE at the current
            # quick-tunnel URL, which changes on every restart. Only the
            # 已啟動 notice is optional (LINE_LIFECYCLE_NOTICE, default off).
            line_push.sync_webhook()
            line_push.send_lifecycle(line_push.START_MSG)
    except Exception as exc:  # noqa: BLE001 — LINE must never block startup
        print(f"[strategy2] line start notice failed: {exc}")
    client = SafeBinanceClient(
        min_rest_interval=float(os.getenv("STRATEGY2_REST_INTERVAL", "0.25")),
        max_retries=3,
    )
    recent = _load_recent()
    # Restored, not {}: see _save_cooldowns. A restart used to re-fire every
    # signal still inside its cooldown and book it a second time.
    last_alert = _load_cooldowns()
    print(f"[strategy2] restored cooldowns: {len(last_alert)} alert · "
          f"{len(_ZONE_STATE.get('last') or {})} zone · "
          f"{len(_BFLIP_STATE.get('last') or {})} flip")
    pending = []                    # new signals awaiting the next digest
    last_digest = time.time()       # cadence anchor for the 30-min digest

    # 🤖 Telegram command bot — /winrate /positions /signals /alerts /report,
    # answered from a daemon thread (long-polls getUpdates; read-only).
    try:
        tg_commands.start()
    except Exception as exc:  # noqa: BLE001 — the command bot is optional
        print(f"[strategy2] tg command bot failed to start: {exc}")

    # 💥 Liquidation collector — Binance+Bybit+OKX WebSockets feeding the
    # BTC/ETH cascade alerts (this process keeps its own rolling buffer).
    try:
        liq_alerts.start()
    except Exception as exc:  # noqa: BLE001 — the collector is optional
        print(f"[strategy2] liq collector failed to start: {exc}")

    while True:
        start = time.time()
        try:
            recent = scan_once(client, recent, last_alert, pending)
        except Exception as exc:  # noqa: BLE001 — keep the loop alive
            print(f"[strategy2] sweep error: {exc}")
        # 🌍 Event Radar — big-event news / macro-calendar / BTC-ETH shock
        # alerts into the group's Events topic, once per sweep.
        try:
            event_radar.tick(client)
        except Exception as exc:  # noqa: BLE001 — radar must never kill the loop
            print(f"[strategy2] event radar error: {exc}")
        # 📱 LINE webhook keep-alive — re-registers the endpoint if the
        # cloudflare quick-tunnel URL rotated mid-run (no-op otherwise) —
        # plus a daily push-quota check (200/mo runs out silently).
        try:
            import line_push
            line_push.sync_webhook()
            line_push.quota_tick()
        except Exception as exc:  # noqa: BLE001
            print(f"[strategy2] line webhook sync error: {exc}")
        # 🔗 Site link — when the tunnel URL rotates (reboot), push the fresh
        # dashboard link to the Telegram group + LINE group automatically.
        try:
            import site_link
            site_link.tick()
        except Exception as exc:  # noqa: BLE001
            print(f"[strategy2] site link error: {exc}")
        # 💻 Tech digest — 6-hourly tech/AI headlines into the Tech topic
        # (self-paced: tick() is a no-op until the cadence is due).
        try:
            tech_news.tick()
        except Exception as exc:  # noqa: BLE001 — digest must never kill the loop
            print(f"[strategy2] tech news error: {exc}")
        # 📈 Daily report — one account+market summary per local day into the
        # Report topic (self-paced: no-op until DAILY_REPORT_HOUR has passed).
        try:
            daily_report.tick()
        except Exception as exc:  # noqa: BLE001 — report must never kill the loop
            print(f"[strategy2] daily report error: {exc}")
        # 📊 Sunday evening: what the forward record says, and what changed.
        try:
            import weekly_evidence
            weekly_evidence.tick()
        except Exception as exc:  # noqa: BLE001 — report must never kill the loop
            print(f"[strategy2] weekly evidence error: {exc}")
        # 📲 An engine joining or leaving the phone (phone_gate), said once.
        try:
            import phone_gate
            phone_gate.tick()
        except Exception as exc:  # noqa: BLE001 — a notice must never kill the loop
            print(f"[strategy2] phone gate error: {exc}")
        # ☀️ Public morning brief — market-only snapshot into the group's
        # Report topic (the private report above goes to the owner's DM).
        try:
            morning_brief.tick(client)
        except Exception as exc:  # noqa: BLE001 — brief must never kill the loop
            print(f"[strategy2] morning brief error: {exc}")
        # 🧵 Meta Threads — the same public snapshot as a daily post. Two API
        # calls split across two sweeps so Meta's ~30s container delay costs
        # this loop nothing. No-op unless THREADS_ENABLED and connected.
        try:
            import threads_post
            threads_post.tick(client)
        except Exception as exc:  # noqa: BLE001 — marketing never kills the loop
            print(f"[strategy2] threads error: {exc}")
        # 🔔 Price alerts — user-set levels from the dashboard, checked against
        # live tickers each sweep (one bulk fetch_tickers call).
        try:
            price_alerts.tick(client)
        except Exception as exc:  # noqa: BLE001 — alerts must never kill the loop
            print(f"[strategy2] price alerts error: {exc}")
        # 🇹🇼 台股 scan — TW50 pullback setups into the twstocks topic, once
        # per TWSE trading day after the 13:30 close (self-paced no-op else).
        try:
            tw_stocks.tick()
        except Exception as exc:  # noqa: BLE001 — scan must never kill the loop
            print(f"[strategy2] tw stocks error: {exc}")
        # 🇹🇼 台股盤中 — live session updates (opening bell, movers, TAIEX
        # shock, setup SL/TP touches); no-op outside 09:00–13:35 台北.
        try:
            tw_intraday.tick()
        except Exception as exc:  # noqa: BLE001 — intraday must never kill the loop
            print(f"[strategy2] tw intraday error: {exc}")
        # 🇺🇸 美股收盤 — last night's US session in Chinese at 08:00 台北, one
        # hour before the TWSE open (no-op every other sweep and at weekends).
        try:
            us_market.tick()
        except Exception as exc:  # noqa: BLE001 — digest must never kill the loop
            print(f"[strategy2] us market error: {exc}")
        # 🇺🇸 美股進場掃描 — oversold-in-uptrend setups on US100, 09:00 台北,
        # just after the close digest. Watch-only; measured edge +1.34%/trade
        # over a random-day baseline (see the module docstring).
        try:
            import us_stocks
            us_stocks.tick()
        except Exception as exc:  # noqa: BLE001 — a watch-only scan never kills the loop
            print(f"[strategy2] us stocks error: {exc}")
        # 📋 台股週結 — honest Sunday-morning TP/SL scorecard to LINE
        # (self-paced no-op except Sunday mornings).
        try:
            tw_stocks.scorecard_tick()
        except Exception as exc:  # noqa: BLE001 — scorecard must never kill the loop
            print(f"[strategy2] tw scorecard error: {exc}")
        # 💥 Liquidation cascades — BTC/ETH stop-run bursts into the liq topic
        # (thresholded + cooled down; a quiet market sends nothing).
        try:
            liq_alerts.tick(client)
        except Exception as exc:  # noqa: BLE001 — alerts must never kill the loop
            print(f"[strategy2] liq alerts error: {exc}")
        # 🐳 Whale tracker — curated Hyperliquid addresses open/close/flip into
        # the same liq topic (self-paced to WHALE_POLL_SEC).
        try:
            whale_tracker.tick(client)
        except Exception as exc:  # noqa: BLE001 — must never kill the loop
            print(f"[strategy2] whale tracker error: {exc}")
        # 🚨 Watchdog — bark on Telegram if a stack process died (S3 watches us).
        try:
            watchdog.tick("strategy2_scanner.py")
        except Exception as exc:  # noqa: BLE001
            print(f"[strategy2] watchdog error: {exc}")
        # 📓 壓力翻支撐 outcomes — replay alerted flips against real candles so
        # the 163-trade backtest gains forward data it did not choose.
        try:
            import flip_outcomes
            _fo = flip_outcomes.tick(client)
            if _fo.get("settled"):
                print(f"[flip] settled {_fo['settled']} · {_fo['open']} open · "
                      f"{_fo['closed']} closed")
        except Exception as exc:  # noqa: BLE001
            print(f"[strategy2] flip outcomes error: {exc}")
        # 🌊 Vegas 隧道翻多 — hourly 1h scan (self-paced; every gate compares
        # against a CLOSED 1h bar, so between bar closes the answer cannot
        # change). Observe-list only: measured break-even after costs, so it
        # ships no entry/stop/target and places no orders.
        try:
            import vegas_scan
            # universe() costs a fetch_tickers, so it is built only on the one
            # sweep an hour that will actually use it. `syms` is scan_once's
            # local and is NOT in scope here — reaching for it raised a
            # NameError that this try/except would have swallowed forever,
            # leaving a scanner that looked wired and never ran.
            _vg = (vegas_scan.tick(client, universe(client))
                   if vegas_scan.is_due() else {"skipped": "not due"})
            if _vg.get("fired"):
                for _s in _vg["signals"]:
                    print(f"[vegas] {_s['symbol']} 站回隧道 · EMA200 翻正 · "
                          f"量 {_s['vol_mult']:.1f}x · ATR {_s['atr_pct']:.2f}%")
            elif "skipped" not in _vg:
                print(f"[vegas] 0 fired · {_vg['checked']}/{_vg['universe']} "
                      f"checked · funnel {_vg.get('funnel')}")
        except Exception as exc:  # noqa: BLE001 — must never kill the loop
            print(f"[strategy2] vegas scan error: {exc}")
        # 📓 Vegas forward record — settles at +6/24/48h in the same units the
        # card quotes, so its claim is falsifiable rather than decorative.
        try:
            import vegas_outcomes
            _vo = vegas_outcomes.tick(client)
            if _vo.get("settled"):
                print(f"[vegas] settled {_vo['settled']} · {_vo['open']} open")
        except Exception as exc:  # noqa: BLE001
            print(f"[strategy2] vegas outcomes error: {exc}")
        # 📦🟣 供需區 measured on BYBIT — the venue the money would trade.
        # The Binance record above cannot describe a Bybit account: GRASS was
        # scored a TARGET there while the real position was stopped out. This
        # sweep runs the SAME detector on Bybit's own candles and universe, so
        # the number on the card is one the account could actually get.
        try:
            import zone_bybit_scan
            _zb = zone_bybit_scan.tick()
            if not _zb.get("skipped"):
                print(f"[zone-bybit] swept {_zb.get('scanned')} · "
                      f"fired {_zb.get('fired')} · errors {_zb.get('errors')}")
        except Exception as exc:  # noqa: BLE001
            print(f"[zone-bybit] sweep error: {exc}")
        # 📮 What happened after the alert-only detectors spoke. Runs before
        # the strategy sweeps because it is pure bookkeeping on rows that are
        # already hours old — nothing downstream waits on it, and a slow
        # settle must not delay a signal.
        try:
            import followthrough
            _ft = followthrough.tick(client)
            if _ft.get("settled") or _ft.get("errors"):
                print(f"[followthrough] settled {_ft['settled']}"
                      f" · checked {_ft['checked']} · pending {_ft['pending']}"
                      f" · unlisted {_ft.get('unlisted', 0)} · errors {_ft['errors']}")
        except Exception as exc:  # noqa: BLE001
            print(f"[followthrough] settle error: {exc}")
        # 📉📈 S5 順勢回檔 — pullback inside an uptrend, 24h hold, PAPER.
        # The only rule in this stack that measured positive out-of-sample on
        # coins it was never fitted on (+0.203%, n=475). Its interval still
        # includes zero, so what is wanted from it is more trades, not a
        # position — the sweep records and cannot order.
        try:
            import strategy5_scan
            _s5 = strategy5_scan.tick()
            if not _s5.get("skipped"):
                print(f"[s5] swept {_s5.get('scanned')} · fired {_s5.get('fired')}"
                      f" · holding {_s5.get('held')} · errors {_s5.get('errors')}")
        except Exception as exc:  # noqa: BLE001
            print(f"[s5] sweep error: {exc}")
        # 🇺🇸 S6 美股回檔 — Connors RSI(2) on Bybit's US stock perps. Once a
        # day after the US close; is_due() makes it a no-op the rest of the
        # time. The best-evidenced rule in this project: +0.413%/trade over
        # 4,728 trades on the names Bybit lists, 13 of 15 years positive.
        try:
            import strategy6_scan
            _s6 = strategy6_scan.tick()
            if not _s6.get("skipped"):
                print(f"[s6] swept {_s6.get('scanned')} · fired {_s6.get('fired')}"
                      f" · holding {_s6.get('held')} · errors {_s6.get('errors')}")
        except Exception as exc:  # noqa: BLE001
            print(f"[s6] sweep error: {exc}")
        # 🐋 S7 大幣波段 — the same RSI(2) shape on Bybit's OWN daily candles,
        # large caps only. Once a UTC day; a no-op the rest of the time. The
        # only rule here whose MEDIAN trade is positive, which is what
        # "資金持續成長" actually requires. No figure quoted here on purpose —
        # this comment said +2.395%, which was the pre-2026-09-06 study on the
        # OLD exit (SMA5/10d); the rule has run SMA20/20d since 09-03 and its
        # median is +4.769%. _s7_params()["measured"] is the one copy.
        try:
            import strategy7_scan
            _s7 = strategy7_scan.tick()
            if not _s7.get("skipped"):
                print(f"[s7] swept {_s7.get('scanned')} · fired {_s7.get('fired')}"
                      f" · holding {_s7.get('held')} · errors {_s7.get('errors')}")
        except Exception as exc:  # noqa: BLE001
            print(f"[s7] sweep error: {exc}")
        # 📐 中樞 — 缠論 structure, once per UTC day. OBSERVATION ONLY: the
        # 三買/三賣 entry measured no edge (labs/czsc_lab.py), so this places
        # nothing and czsc_scan passes on_fire=None explicitly. What it is for
        # is the reading it keeps for every coin it scans — where price sits
        # relative to the range that coin's own market overlapped.
        try:
            import czsc_scan
            _cz = czsc_scan.tick()
            if not _cz.get("skipped") and not _cz.get("error"):
                print(f"[czsc] swept {_cz.get('scanned')} · fired {_cz.get('fired')}"
                      f" · readings {_cz.get('readings')} · errors {_cz.get('errors')}")
        except Exception as exc:  # noqa: BLE001
            print(f"[czsc] sweep error: {exc}")
        try:
            import strategy7_exec
            _s7g = strategy7_exec.guardian_tick()
            if _s7g:
                print(f"[s7-exec] moved {_s7g} position(s)")
        except Exception as exc:  # noqa: BLE001
            print(f"[s7-exec] guardian error: {exc}")
        # 🧹 S6's EXIT — the 5-day-SMA close, which IS the rule. Runs every
        # sweep but is a no-op until a US session finishes; a position whose
        # guardian does not run has only its -12% catastrophe stop under it.
        try:
            import strategy6_exec
            _s6g = strategy6_exec.guardian_tick()
            if _s6g:
                print(f"[s6-exec] moved {_s6g} position(s)")
        except Exception as exc:  # noqa: BLE001
            print(f"[s6-exec] guardian error: {exc}")
        # 🧹 S5's EXIT. The rule is "hold 24h then leave", so this tick IS
        # the exit — a position whose guardian does not run has only its
        # -20% catastrophe stop under it.
        try:
            import strategy5_exec
            _s5g = strategy5_exec.guardian_tick()
            if _s5g:
                print(f"[s5-exec] closed/cleared {_s5g} position(s)")
        except Exception as exc:  # noqa: BLE001
            print(f"[s5-exec] guardian error: {exc}")
        try:
            import strategy5_outcomes
            _s5o = strategy5_outcomes.tick()
            if _s5o.get("settled"):
                print(f"[s5] settled {_s5o['settled']} · {_s5o['open']} open")
        except Exception as exc:  # noqa: BLE001
            print(f"[s5] outcomes error: {exc}")
        # 📒 S6 and S7 settle from CANDLES, not from fills. Their open_at /
        # close_at are reachable only from guardian_tick(), which returns 0
        # while the engine is dry — so in paper mode both books appended
        # signals that could never be scored. Written out one call each rather
        # than looped over their names: the posture test finds a book's settle
        # by parsing THIS file for `<book>.tick`, and a dynamic __import__ is
        # invisible to it. Each tick is gated to once a day internally.
        try:
            import strategy6_outcomes
            _s6o = strategy6_outcomes.tick()
            if _s6o.get("settled"):
                print(f"[s6] settled {_s6o['settled']} · {_s6o['open']} open")
        except Exception as exc:  # noqa: BLE001
            print(f"[s6] outcomes error: {exc}")
        try:
            import strategy7_outcomes
            _s7o = strategy7_outcomes.tick()
            if _s7o.get("settled"):
                print(f"[s7] settled {_s7o['settled']} · {_s7o['open']} open")
        except Exception as exc:  # noqa: BLE001
            print(f"[s7] outcomes error: {exc}")
        # 📓 S8 三線動能 — the owner's KD/RSI/MACD notebook, recorded forward.
        # It measured NEGATIVE (labs/s8_lab.py) and is paper-only: there is no
        # strategy8_exec, so the scan below cannot reach an account. Written
        # out rather than looped: the posture tripwire finds a book's settle by
        # parsing THIS file for `<book>.tick`, and a dynamic import is
        # invisible to it.
        try:
            import strategy8_scan
            _s8 = strategy8_scan.tick()
            if _s8.get("fired"):
                print(f"[s8] swept {_s8['scanned']} · fired {_s8['fired']} · "
                      f"holding {_s8['held']} · errors {_s8['errors']}")
        except Exception as exc:  # noqa: BLE001
            print(f"[s8] scan error: {exc}")
        try:
            import strategy8_outcomes
            _s8o = strategy8_outcomes.tick()
            if _s8o.get("settled"):
                print(f"[s8] settled {_s8o['settled']} · {_s8o['open']} open")
        except Exception as exc:  # noqa: BLE001
            print(f"[s8] outcomes error: {exc}")
        # 📈 S9 趨勢突破 — BTC/ETH 55/20 breakout, paper. Same once-a-day sweep
        # gate as S7/S8; the book settles hourly and charges real funding.
        try:
            import strategy9_scan
            _s9 = strategy9_scan.tick()
            if _s9.get("fired"):
                print(f"[s9] swept {_s9['scanned']} · fired {_s9['fired']} · "
                      f"holding {_s9['held']} · errors {_s9['errors']}")
        except Exception as exc:  # noqa: BLE001
            print(f"[s9] scan error: {exc}")
        try:
            import strategy9_outcomes
            _s9o = strategy9_outcomes.tick()
            if _s9o.get("settled") or _s9o.get("funded"):
                print(f"[s9] settled {_s9o['settled']} · {_s9o['open']} open · "
                      f"funded {_s9o.get('funded', 0)}")
        except Exception as exc:  # noqa: BLE001
            print(f"[s9] outcomes error: {exc}")
        # 💧 The 資金流向 board: ~260 OI/OHLC calls, rate-gated to once every
        # 30 minutes inside tick(). It lives here rather than in the /flow
        # route for the reason the 板塊 card had to learn the hard way — a
        # 300-symbol fetch inside a web request holds a waitress worker for
        # 17 seconds per poll and the cache never gets a chance to help.
        try:
            import flow_board
            _fb = flow_board.tick()
            if _fb.get("ran"):
                print(f"[flow] board rebuilt · {_fb.get('crypto')} crypto / "
                      f"{_fb.get('us')} US sectors")
        except Exception as exc:  # noqa: BLE001
            print(f"[flow] board error: {exc}")
        # ₿ What BTC was doing, hour by hour. Refreshed HERE and never from a
        # web request: the /trades page must not wait on an exchange, and a
        # page that fell back to "flat" on a failed fetch would assert a
        # market condition nobody observed.
        # 🧹 Reconcile what the zone executor thinks it holds against the
        # exchange. A hand-closed position otherwise leaves a row that blocks
        # its symbol forever.
        try:
            import zone_bybit_exec
            _zg = zone_bybit_exec.guardian_tick()
            if _zg:
                print(f"[zone-exec] guardian cleared {_zg} stale row(s)")
        except Exception as exc:  # noqa: BLE001
            print(f"[zone-exec] guardian error: {exc}")
        try:
            import btc_context
            _bc = btc_context.tick(client)
            if _bc.get("fetched"):
                print(f"[btc] context refreshed · {_bc['hours']} hours cached")
        except Exception as exc:  # noqa: BLE001
            print(f"[btc] context error: {exc}")
        # 🔻 Persist this sweep's breakdown shapes. Merged with what is
        # already on disk rather than overwriting: a symbol only qualifies for
        # a few bars, so a straight overwrite would empty the card between
        # sightings and make a 12h window look like a 5-minute one.
        try:
            import breakout_flip as _bfm
            _prev = {r["symbol"]: r for r in (_bfm.load_short_state().get("rows") or [])}
            _prev.update(LATEST_SHORT_FLIPS)
            _bfm.save_short_state(list(_prev.values()))
            LATEST_SHORT_FLIPS.clear()
        except Exception as exc:  # noqa: BLE001 — never kill the sweep
            print(f"[bflip-short] save failed: {exc}")

        # 📒 The uncapped trade log — settles EVERY recorded signal, so the
        # variant replay has real outcomes for the trades each rule-set would
        # have taken rather than only for the ones that fit in 8 slots.
        try:
            import trade_log
            _tl = trade_log.tick(client)
            if _tl.get("settled"):
                print(f"[tradelog] settled {_tl['settled']} · "
                      f"{_tl['open']} open · {_tl['rows']} logged")
        except Exception as exc:  # noqa: BLE001
            print(f"[strategy2] trade log error: {exc}")
        # 📓 隧道上方爆量 outcomes — forward % at +1/6/24/48h, the same
        # horizons the card's backtest quotes, so the two can be read side by
        # side. Added 2026-08-21: the detector had been recording sightings
        # with no outcome book at all.
        try:
            import thrust_outcomes
            _to = thrust_outcomes.tick(client)
            if _to.get("settled"):
                print(f"[thrust] settled {_to['settled']} · {_to['open']} open")
        except Exception as exc:  # noqa: BLE001
            print(f"[strategy2] thrust outcomes error: {exc}")
        # 📓 供需區 outcomes — settle replayed zone entries, exactly as the
        # flip book above does. This call did not exist until 2026-08-21 and
        # its absence was silent and total: nothing ever settled, so the book
        # reached 76 rows against a MAX_CONCURRENT of 8, at which point
        # record() correctly refused every new signal — and note() then
        # declined to save, so zone_outcomes.json stopped being written
        # altogether. The card kept showing the backtest beside an empty live
        # record for 13 hours, which is the unfalsifiable-claim failure this
        # book exists to prevent. Surfaced by the per-card data-age chip.
        try:
            import zone_outcomes
            _zo = zone_outcomes.tick(client)
            if _zo.get("settled"):
                print(f"[zone] settled {_zo['settled']} · {_zo['open']} open · "
                      f"{_zo['closed']} closed")
        except Exception as exc:  # noqa: BLE001
            print(f"[strategy2] zone outcomes error: {exc}")
        # 📋 Signal outcomes — replay 48h-old signals against real candles;
        # Sunday scorecard closes the honesty loop.
        try:
            signal_outcomes.tick(client)
        except Exception as exc:  # noqa: BLE001
            print(f"[strategy2] outcomes error: {exc}")
        # 📐 ETH 14d momentum — paper forward-test of the honest backtest winner.
        try:
            eth_mom.tick(client)
        except Exception as exc:  # noqa: BLE001
            print(f"[strategy2] eth-mom error: {exc}")
        # 💾 Daily state backup + 🧹 scheduled message clean (both self-paced).
        try:
            backup_state.tick()
        except Exception as exc:  # noqa: BLE001
            print(f"[strategy2] backup error: {exc}")
        try:
            telegram_utils.auto_clean_tick()
        except Exception as exc:  # noqa: BLE001
            print(f"[strategy2] auto-clean error: {exc}")
        # 🐋 Crowd radar — abnormal open-interest builds across 300 crypto
        # perps, small caps included (that tier is the point: a 6% build on
        # BTC is a rounding error on a $10B book).
        #
        # DEAD LAST, and the position is load-bearing. This is the slowest step
        # in the loop by an order of magnitude — ~90s for 300 symbols against
        # ~10s for everything else combined. Placed mid-sweep it delayed
        # liq_alerts (which watch a 10-minute cascade window) and, worse, the
        # WATCHDOG: funnel outages would have been detected 90s later every
        # sweep, adding that to every public-URL outage. Nothing time-sensitive
        # may ever sit behind this call.
        # MOVED OUT OF THE SWEEP on 2026-09-03 — see _crowd_loop() below. It
        # now runs on its own timer, because sitting here made its cadence the
        # SWEEP's cadence rather than its own.
        # Flush a single grouped Telegram digest on a clean DIGEST_SEC cadence
        # (default every 30 min). Silent when nothing new fired in the window.
        if time.time() - last_digest >= DIGEST_SEC:
            if pending:
                outcome = _send_digest(pending)
                if outcome == "muted":
                    print(f"[strategy2] digest of {len(pending)} signal(s) not "
                          "sent — the 's2' alert type is muted (/unmute s2)")
                elif outcome != "suppressed":     # suppression already logged
                    print(f"[strategy2] digest of {len(pending)} signal(s) "
                          f"{'sent' if outcome == 'sent' else 'FAILED'}")
                pending.clear()
            last_digest = time.time()
        elapsed = time.time() - start
        sleep_for = _sleep_until_next_slot()
        print(f"[strategy2] sweep done in {elapsed:.0f}s; sleeping {sleep_for:.0f}s "
              f"(next slot in {sleep_for:.0f}s)")
        time.sleep(sleep_for)


if __name__ == "__main__":
    # Timestamp every line. These logs had none, which made
    # "is this error current?" unanswerable — see log_stamp.
    import log_stamp
    log_stamp.install()

    import signal as _signal

    def _term(signum, frame):        # ./run_all.sh stop pkills with SIGTERM —
        raise SystemExit(0)          # turn it into an exit that runs `finally`

    _signal.signal(_signal.SIGTERM, _term)
    try:
        main()
    except KeyboardInterrupt:
        pass
    finally:
        # 📱 LINE 關機通知 — covers stop, Ctrl+C and crashes alike.
        # Off by default (LINE_LIFECYCLE_NOTICE); every restart during testing
        # sent one of these, which is noise in 爸爸's group.
        try:
            import line_push
            if line_push.enabled():
                line_push.send_lifecycle(line_push.STOP_MSG)
        except Exception:  # noqa: BLE001 — dying anyway
            pass
        # Hard exit — same call, same reason as bot.py's.
        #
        # The _term handler above traded the kernel's guaranteed kill for a
        # Python-level unwind, and that unwind still has to get through
        # threading._shutdown(), which joins non-daemon threads. Every thread
        # this app starts is daemon=True, but market_intel runs a
        # concurrent.futures pool whose workers are not, and a worker parked in
        # a socket read is not obliged to come back. os._exit skips all of it.
        #
        # Prompted by 2026-08-09: a scanner outlived the pkill that was meant to
        # replace it and ran ~11h beside its replacement. Two getUpdates
        # pollers means Telegram serves one of them 409 Conflict, so every bot
        # command was dead for half a day while `ps` showed a healthy stack.
        # That process died on a plain SIGTERM when finally tested, so this exit
        # path is NOT confirmed to be what saved it — the true cause is still
        # unidentified. This closes a real hang that bot.py already had to fix;
        # the actual containment for duplicates is in run_all.sh, which now
        # verifies its kills instead of trusting pkill's exit code.
        os._exit(0)
