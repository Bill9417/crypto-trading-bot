"""
Strategy 3 — BYBIT execution layer.

Strategy 3 reads its signals from BINANCE 15m charts (same candles as the
TradingView chart the user watches) but places its orders on the user's BYBIT
account — completely separate from the Binance account the S1/S2 engines use,
so none of the shared Binance executor machinery applies here.

Credentials come from app/.env:
    BYBIT_API_KEY=...
    BYBIT_API_SECRET=...
(create the key on Bybit with ONLY the derivatives-trade permission — never
withdrawal). The account must be in ONE-WAY position mode (Bybit's default).

Safety model:
  • the global LIVE_TRADING gate applies here too — while it is false every
    order is logged as a DRY-RUN and nothing touches Bybit;
  • missing keys ⇒ alert-only (the scanner says so at startup);
  • every entry is a market order with a position stop-loss ATTACHED (Bybit
    v5 order-level stopLoss). ensure_stop() re-checks each loop and re-arms
    the stop via the trading-stop endpoint if it is ever missing;
  • MANUAL closes are respected: the scanner sees the position is gone and
    stands down until the NEXT flag (it never re-enters on the old one).
"""
import math
import os
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import ccxt

import bybit_mode
import config

_client = None

# account_snapshot() does 2 Bybit REST calls (fetch_balance + fetch_positions).
# Uncached, it was called fresh on every /api/bybit hit — polled every 8s by
# the /bybit page and every 15s by the home dashboard's account strip, PER
# OPEN TAB, from the web process alone. That ran concurrently with
# strategy3_scanner.py's own 45s loop and bot.py's guardian (both separate
# processes with their own independent Bybit client), and none of the three
# knew about the others — each paced itself as if it had the whole quota.
# Bybit's "Too many visits" (10006) is enforced per API key, not per process.
# Same fix executor.py already uses for the Binance account snapshot.
_account_cache: dict = {"ts": 0.0, "data": None}
_account_cache_lock = threading.Lock()
ACCOUNT_CACHE_TTL = 5.0  # seconds


def keys_present() -> bool:
    return bool(os.getenv("BYBIT_API_KEY") and os.getenv("BYBIT_API_SECRET"))


def is_live() -> bool:
    """True only when orders will really reach Bybit."""
    return bool(config.LIVE_TRADING and keys_present())


# ── one handle, two connections (2026-10-05) ─────────────────────────────────
# The Bybit API key expired at 14:43 that day (retCode 33004 "Your api key has
# expired"), and the keyed client refused even PUBLIC calls with it: the S5
# sweep and settles, the Bybit zone sweep, the S7/👑 boards' live prices, and —
# at the next daily close — S7/S9's own daily data all stopped together. Public
# market data never needed the key. client() is now one handle over two
# connections: account actions (balance, orders, positions, private_*) go to
# the keyed client, everything else to a client with NO key — so a key that
# expires can only stop trading, never the signals or the boards.
_public = None
_PRIVATE_PREFIXES = (
    "private", "create", "cancel", "edit", "set_", "add_margin", "reduce_margin",
    "close_", "withdraw", "transfer", "borrow", "repay", "fetch_balance",
    "fetch_position", "fetch_order", "fetch_open", "fetch_closed", "fetch_my",
    "fetch_ledger", "fetch_deposit", "fetch_withdraw", "fetch_leverage",
    "fetch_trading_fee", "fetch_margin", "fetch_account", "fetch_borrow",
)


def keyed():
    """The client WITH the key — account actions only."""
    global _client
    if _client is None:
        c = ccxt.bybit({
            "apiKey": os.getenv("BYBIT_API_KEY", ""),
            "secret": os.getenv("BYBIT_API_SECRET", ""),
            "enableRateLimit": True,
            "options": {"defaultType": "swap"},
        })
        c.load_markets()
        _client = c
    return _client


def public():
    """A client with NO key — tickers, candles, funding prints, markets."""
    global _public
    if _public is None:
        c = ccxt.bybit({"enableRateLimit": True, "options": {"defaultType": "swap"}})
        c.load_markets()
        _public = c
    return _public


class _Bybit:
    def __getattr__(self, name):
        return getattr(keyed() if name.startswith(_PRIVATE_PREFIXES) else public(), name)


_HANDLE = _Bybit()


def client():
    return _HANDLE


def qty_for(price: float, margin: float, leverage: int,
            step: float, min_qty: float, min_notional: float) -> tuple:
    """(qty, error) — margin×leverage worth of contracts, floored to the lot
    step, checked against Bybit's minimum quantity AND minimum notional.

    Floors via floor(x + epsilon) rather than int(x): plain float division
    can land a hair BELOW an exact multiple (e.g. 0.3/0.1 == 2.9999999999999996
    in IEEE754), so int() truncates one whole step too low — a silent ~33%
    under-size in that example. The epsilon absorbs that without rounding a
    genuinely-fractional quantity up to the next step."""
    if price <= 0 or step <= 0:
        return 0.0, "bad price/step"
    raw = (margin * leverage) / price
    qty = math.floor(raw / step + 1e-9) * step
    qty = round(qty, 10)
    if qty < min_qty or qty <= 0:
        need = min_qty * price / leverage
        return 0.0, (f"qty {qty} < Bybit min {min_qty} — raise "
                     f"STRATEGY3_MARGIN_USDT to at least ~{need:.2f}")
    if min_notional and qty * price < min_notional:
        need = min_notional / leverage
        return 0.0, (f"notional {qty * price:.2f} < Bybit min {min_notional} — raise "
                     f"STRATEGY3_MARGIN_USDT to at least ~{need:.2f}")
    return qty, ""


def account_snapshot(*, force: bool = False) -> dict:
    """Read-only Bybit balance + open positions across config.STRATEGY3_SYMBOLS —
    same shape as executor.account_snapshot() so the web page can show BOTH
    live accounts side by side. Works whenever keys exist, independent of
    LIVE_TRADING/STRATEGY3_LIVE, so the page shows the real account even in
    alert-only mode. NEVER sends an order.

    Cached ~5s (force=True bypasses it) — see the module-level comment by
    _account_cache for why this matters here specifically."""
    if not keys_present():
        return {"ok": False, "error": "No Bybit API keys configured.",
                "live": False, "balance": None, "positions": [], "foreign": []}
    now = time.time()
    with _account_cache_lock:
        cached = _account_cache["data"]
        if not force and cached is not None and (now - _account_cache["ts"]) < ACCOUNT_CACHE_TTL:
            return cached
    try:
        ex = client()
        raw = ex.fetch_balance()
        acct = (((raw.get("info") or {}).get("result") or {}).get("list") or [{}])[0]

        def _num(key):
            v = acct.get(key)
            try:
                return float(v) if v not in (None, "") else None
            except (TypeError, ValueError):
                return None

        balance = {
            "equity": _num("totalEquity"),
            "wallet": _num("totalWalletBalance"),
            "available": _num("totalAvailableBalance"),
            "unrealized_pnl": _num("totalPerpUPL"),
        }

        s3_symbols = {f"{b}/{config.QUOTE_ASSET}:{config.QUOTE_ASSET}"
                      for b in config.STRATEGY3_SYMBOLS}
        # 🪞 the S1 mirror's Bybit positions are OURS too — without this they
        # were invisible to the daily report, /positions and the /bybit page.
        mirror_symbols = set()
        try:
            import s1_bybit_mirror
            mirror_symbols = set(s1_bybit_mirror._load().keys())
        except Exception:  # noqa: BLE001 — mirror state is optional decoration
            pass
        our_symbols = s3_symbols | mirror_symbols
        positions = []
        foreign = []
        for p in ex.fetch_positions(None, params={"settleCoin": config.QUOTE_ASSET}):
            qty = float(p.get("contracts") or 0)
            if not qty:
                continue
            sl = str((p.get("info") or {}).get("stopLoss") or "").strip()
            if p.get("symbol") not in our_symbols:
                # NOT ours to manage — but it is the owner's money, and
                # `balance.unrealized_pnl` already counts it. Reporting the
                # account as 持倉 無 while quoting that number was a
                # self-contradiction the daily report printed for weeks.
                # Kept in a SEPARATE list so nothing that acts on positions can
                # pick it up by accident.
                foreign.append({
                    "symbol": p.get("symbol"),
                    "side": (p.get("side") or "").upper(),
                    "contracts": qty,
                    "entry": p.get("entryPrice"),
                    "mark": p.get("markPrice"),
                    "unrealized_pnl": p.get("unrealizedPnl"),
                    "pnl_pct": p.get("percentage"),
                    "sl": float(sl) if sl not in ("", "0") else None,
                    "engine": "手動",
                })
                continue
            positions.append({
                "symbol": p.get("symbol"),
                "side": (p.get("side") or "").upper(),
                "contracts": qty,
                "notional": p.get("notional"),
                "entry": p.get("entryPrice"),
                "mark": p.get("markPrice"),
                "liq": p.get("liquidationPrice"),
                "leverage": p.get("leverage"),
                "unrealized_pnl": p.get("unrealizedPnl"),
                "pnl_pct": p.get("percentage"),
                "sl": float(sl) if sl not in ("", "0") else None,
                "engine": "s1鏡" if p.get("symbol") in mirror_symbols else "s3",
            })
        data = {"ok": True, "error": None, "live": is_live(),
                "balance": balance, "positions": positions, "foreign": foreign}
        with _account_cache_lock:
            _account_cache["ts"] = now
            _account_cache["data"] = data
        return data
    except Exception as exc:  # noqa: BLE001 — a read-only page must never 500 on an API blip
        return {"ok": False, "error": str(exc)[:300], "live": is_live(),
                "balance": None, "positions": [], "foreign": []}


def _closed_pnl_rows(limit: int = 200) -> list:
    """Raw Bybit v5 closed-pnl rows across ALL our symbols (settleCoin scope,
    not per-symbol), newest-first pages concatenated until `limit` or the API
    runs dry. Bybit paginates via nextPageCursor, not offset/since."""
    ex = client()
    rows = []
    cursor = ""
    while len(rows) < limit:
        params = {"category": "linear", "settleCoin": config.QUOTE_ASSET, "limit": 100}
        if cursor:
            params["cursor"] = cursor
        r = ex.private_get_v5_position_closed_pnl(params)
        result = (r or {}).get("result") or {}
        page = result.get("list") or []
        rows.extend(page)
        cursor = result.get("nextPageCursor") or ""
        if not cursor or not page:
            break
    return rows[:limit]


def closed_pnl_history(limit: int = 80) -> dict:
    """Read-only realized-P&L history for the Bybit sub-account — Strategy 3
    flips only, since this key only ever trades config.STRATEGY3_SYMBOLS."""
    if not keys_present():
        return {"ok": False, "error": "No Bybit API keys configured.", "trades": []}
    try:
        trades = []
        for it in _closed_pnl_rows(limit):
            try:
                pnl = float(it.get("closedPnl") or 0.0)
            except (TypeError, ValueError):
                pnl = 0.0
            # entry+side identify the POSITION a row belongs to: Bybit emits one
            # row per closing FILL, and every partial close of the same position
            # repeats that position's average entry. The breaker needs this to
            # avoid reading one chunk-closed trade as several losses.
            trades.append({"symbol": it.get("symbol"), "pnl": pnl,
                            "asset": config.QUOTE_ASSET,
                            "entry": it.get("avgEntryPrice"),
                            "side": it.get("side"),
                            "time": int(it.get("updatedTime") or 0)})
        trades.sort(key=lambda x: x["time"], reverse=True)
        return {"ok": True, "trades": trades}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300], "trades": []}


def closed_pnl_summary(limit: int = 1000) -> dict:
    """Ground-truth Bybit sub-account P&L for the /performance page's Bybit
    panel — same shape as executor.realized_pnl_summary() so both accounts'
    panels can share frontend rendering code.

    Unlike Binance's income stream (which reports REALIZED_PNL/COMMISSION/
    FUNDING_FEE as separate rows), Bybit's closed-pnl endpoint reports one
    already-net 'closedPnl' per closed position — there is no separate fee/
    funding breakdown available here, so commission/funding are always 0 and
    net == realized. (This account only ever trades STRATEGY3_SYMBOLS, so
    there is no cross-strategy contamination to worry about either way.)"""
    if not keys_present():
        return {"ok": False, "error": "No Bybit API keys configured."}
    try:
        rows = _closed_pnl_rows(limit)
        tz = ZoneInfo("Asia/Taipei")

        # Bybit books ONE closed-pnl row per closing EXECUTION, so a position
        # scaled out in several partial closes (e.g. manually taking 10% off)
        # yields several rows. Counting each row as a trade turned one position
        # into many "wins" — the bug the operator caught. Group a position's
        # partial closes back into a SINGLE trade, won or lost on its NET p&l:
        # in one-way mode a symbol holds one position at a time, and Bybit keeps
        # the same avgEntryPrice across every reduction of that position, so —
        # walking a symbol's closes in time order — they are contiguous and
        # share an entry price; a new trade begins when that entry changes.
        raw = []
        for it in rows:
            try:
                pnl = float(it.get("closedPnl") or 0.0)
            except (TypeError, ValueError):
                pnl = 0.0
            try:
                qty = float(it.get("qty") or 0.0)
                entry_px = float(it.get("avgEntryPrice") or 0.0)
                lev = float(it.get("leverage") or 0.0)
            except (TypeError, ValueError):
                qty = entry_px = lev = 0.0
            # Bybit's closedPnl is already NET of fees, and the fee legs are
            # reported alongside — so gross = net + fees, which is the only way
            # to see what share of the edge the exchange is taking.
            try:
                fees = float(it.get("openFee") or 0.0) + float(it.get("closeFee") or 0.0)
            except (TypeError, ValueError):
                fees = 0.0
            raw.append({"symbol": it.get("symbol"),
                        "entry": str(it.get("avgEntryPrice") or ""),
                        "pnl": pnl, "fees": fees,
                        # size fingerprint — lets strategy_ledger infer the owner
                        # of trades that closed before the ledger existed
                        "notional": qty * entry_px, "lev": lev,
                        "time": int(it.get("updatedTime") or it.get("createdTime") or 0)})
        raw.sort(key=lambda r: (r["symbol"] or "", r["time"]))
        trades = []
        cur = None
        for r in raw:
            if cur and cur["symbol"] == r["symbol"] and cur["entry"] == r["entry"]:
                cur["pnl"] += r["pnl"]
                cur["fees"] += r["fees"]
                cur["time"] = max(cur["time"], r["time"])
                cur["notional"] += r["notional"]      # partial closes re-add up
                cur["parts"] += 1
            else:
                cur = {"symbol": r["symbol"], "entry": r["entry"], "pnl": r["pnl"],
                       "fees": r["fees"], "notional": r["notional"], "lev": r["lev"],
                       "time": r["time"], "parts": 1}
                trades.append(cur)
        for t in trades:
            t["pnl"] = round(t["pnl"], 6)
            t["fees"] = round(t["fees"], 6)
        trades.sort(key=lambda x: x["time"], reverse=True)

        # daily net (last 14 days), booked on each grouped trade's close time
        day_net: dict = {}
        for t in trades:
            if t["time"]:
                day = datetime.fromtimestamp(t["time"] / 1000, tz).strftime("%Y-%m-%d")
                day_net[day] = day_net.get(day, 0.0) + t["pnl"]
        today = datetime.now(tz).date()
        daily = []
        for i in range(13, -1, -1):
            d = (today - timedelta(days=i)).strftime("%Y-%m-%d")
            daily.append({"date": d, "net": round(day_net.get(d, 0.0), 4)})

        sym_agg: dict = {}
        for t in trades:
            s = sym_agg.setdefault(t["symbol"] or "?", {"net": 0.0, "n": 0, "wins": 0, "losses": 0})
            s["net"] += t["pnl"]; s["n"] += 1
            if t["pnl"] > 0: s["wins"] += 1
            elif t["pnl"] < 0: s["losses"] += 1
        by_symbol = [{"symbol": k, "net": round(v["net"], 4), "n": v["n"],
                      "wins": v["wins"], "losses": v["losses"]} for k, v in sym_agg.items()]
        by_symbol.sort(key=lambda x: x["net"])

        hour_agg = [{"hour": h, "net": 0.0, "wins": 0, "losses": 0} for h in range(24)]
        for t in trades:
            if not t["time"]:
                continue
            h = datetime.fromtimestamp(t["time"] / 1000, tz).hour
            b = hour_agg[h]
            b["net"] += t["pnl"]
            if t["pnl"] > 0: b["wins"] += 1
            elif t["pnl"] < 0: b["losses"] += 1
        for b in hour_agg:
            b["net"] = round(b["net"], 4)

        pnls = [t["pnl"] for t in trades]
        wins = sum(1 for p in pnls if p > 0)
        losses = sum(1 for p in pnls if p < 0)
        n = wins + losses
        gross_win = sum(p for p in pnls if p > 0)
        gross_loss = -sum(p for p in pnls if p < 0)
        cum = peak = mdd = 0.0
        for t in sorted(trades, key=lambda x: x["time"]):
            cum += t["pnl"]; peak = max(peak, cum); mdd = min(mdd, cum - peak)
        streak = 0
        streak_type = None
        for p in pnls:
            res = "W" if p > 0 else ("L" if p < 0 else None)
            if res is None:
                continue
            if streak_type is None:
                streak_type, streak = res, 1
            elif res == streak_type:
                streak += 1
            else:
                break
        realized = sum(pnls)
        return {
            "ok": True,
            "realized": round(realized, 4), "commission": 0.0, "funding": 0.0,
            "net": round(realized, 4),
            "n_trades": n, "wins": wins, "losses": losses,
            "win_rate": round(wins / n * 100, 1) if n else 0.0,
            "gross_win": round(gross_win, 4),
            "gross_loss": round(gross_loss, 4),
            "profit_factor": (round(gross_win / gross_loss, 2) if gross_loss > 0
                              else (None if gross_win == 0 else float("inf"))),
            "avg_win": round(gross_win / wins, 4) if wins else 0.0,
            "avg_loss": round(-gross_loss / losses, 4) if losses else 0.0,
            "expectancy": round(realized / n, 4) if n else 0.0,
            "max_drawdown": round(mdd, 4),
            "streak": streak, "streak_type": streak_type,
            "best": round(max(pnls), 4) if pnls else 0.0,
            "worst": round(min(pnls), 4) if pnls else 0.0,
            "daily": daily,
            "by_symbol": by_symbol,
            "hourly": hour_agg,
            "trades": [{"symbol": t["symbol"], "pnl": t["pnl"], "time": t["time"],
                        "parts": t["parts"], "notional": round(t["notional"], 4),
                        "lev": t["lev"]} for t in trades[:80]],
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300]}


def get_position(symbol: str, side: str = None) -> dict | None:
    """The open Bybit position on symbol, or None.

    `side` ('long'/'short') picks ONE side, which matters in hedge mode: XAUT
    runs hedged, so a long (positionIdx 1) and a short (positionIdx 2) can both
    exist at once. Without it this returns whichever fetch_positions happens to
    list first, so a manual short could mask S3's long entirely.

    NOTE this is the RAW exchange position — S3's own share of it is tracked
    separately in the state file, because on the SAME side Bybit merges a
    manual trade and ours into one position and the exchange cannot tell them
    apart.
    """
    ex = client()
    for p in ex.fetch_positions([symbol]):
        qty = float(p.get("contracts") or 0)
        if side and p.get("side") != side:
            continue
        if qty > 0:
            info = p.get("info") or {}
            sl = str(info.get("stopLoss") or "").strip()
            mark = p.get("markPrice")
            # A live position's own index is the one authoritative reading of
            # this symbol's mode — the placeholder rows Bybit returns for a FLAT
            # symbol show both hedge indices regardless, so they cannot be used.
            bybit_mode.learn_from_idx(symbol, info.get("positionIdx"))
            return {
                "side": p.get("side"),                      # 'long' / 'short'
                "qty": qty,
                "entry": float(p.get("entryPrice") or 0),
                "mark": float(mark) if mark else None,
                "sl": float(sl) if sl not in ("", "0") else None,
                "idx": int(info.get("positionIdx") or 0),
            }
    return None


def _market_limits(symbol: str) -> tuple:
    m = client().market(symbol)
    lot = ((m.get("info") or {}).get("lotSizeFilter") or {})
    step = float(lot.get("qtyStep") or m.get("precision", {}).get("amount") or 0.001)
    min_qty = float(lot.get("minOrderQty") or (m.get("limits", {}).get("amount", {}).get("min") or 0))
    min_notional = float(lot.get("minNotionalValue") or 0)
    return step, min_qty, min_notional


# Bybit triggers position TP/SL on MARK PRICE unless told otherwise, and every
# book in this repo measures LAST-PRICE candles. On a ~1% stop the gap between
# the two is enough to decide the trade.
#
# GRASS, 2026-08-24: the record read a TARGET (+1.74R) and the account was
# stopped out for -4.17 USDT. Bybit's last-price low that bar was 0.353400
# against a stop of 0.353385 — it MISSED BY 0.004% — so no candle series, on
# either exchange, ever showed a stop. The mark price reached it and closed the
# position. Every one of the 11 live trades was a loss.
#
# LastPrice makes the exchange trigger on the same series the record scores.
# The trade-off is real and worth stating: mark price is harder to push around
# on a thin book, so this trades a little manipulation-resistance for the
# record and the account meaning the same thing.
TRIGGER_BY = os.getenv("BYBIT_TRIGGER_BY", "LastPrice")


def open_flip(symbol: str, direction: str, price: float, sl_price: float,
              margin: float, leverage: int) -> dict:
    """Market entry with the emergency stop attached. margin/leverage come
    from config.strategy3_params for this symbol — they are NOT always the
    global STRATEGY3_MARGIN_USDT/LEVERAGE, since XAUT trades a different size.
    Returns {ok, dry, qty, error, leverage_warning}. Dry-run (logged only)
    unless is_live()."""
    lev = leverage
    res = {"ok": False, "dry": not is_live(), "qty": 0.0, "error": None,
           "leverage_warning": None}

    if not is_live():
        # Keys may be absent (no market metadata to floor against) — fall back
        # to the unfloored estimate so the preview never crashes; with keys
        # present, show the SAME floored qty a live order would actually use.
        qty_preview = margin * lev / price
        if keys_present():
            try:
                step, min_qty, min_notional = _market_limits(symbol)
                floored, err = qty_for(price, margin, lev, step, min_qty, min_notional)
                if not err:
                    qty_preview = floored
            except Exception:  # noqa: BLE001 — preview only, never block dry-run
                pass
        res.update(ok=True, qty=round(qty_preview, 6))
        print(f"[s3-exec][DRY-RUN] {direction.upper()} {symbol} @ {price:.6g} "
              f"SL {sl_price:.6g} · {margin} USDT × {lev}x (no order sent — "
              f"{'LIVE_TRADING=false' if keys_present() else 'no Bybit keys'})")
        return res

    ex = client()
    step, min_qty, min_notional = _market_limits(symbol)
    qty, err = qty_for(price, margin, lev, step, min_qty, min_notional)
    if err:
        res["error"] = err
        return res

    try:
        ex.set_leverage(lev, symbol)
    except Exception as exc:  # noqa: BLE001 — 110043 'leverage not modified' is normal
        if "110043" not in str(exc) and "not modified" not in str(exc).lower():
            # Not benign: the account may stay on its PRIOR leverage tier, so
            # this trade could lock more margin than the configured margin
            # implies (same notional, less leverage ⇒ more margin required) —
            # surface it so the caller can tell the user, rather than a print()
            # nobody watches in real time.
            print(f"[s3-exec] set_leverage warning {symbol}: {exc}")
            res["leverage_warning"] = str(exc)[:200]

    side = "buy" if direction == "long" else "sell"
    try:
        # positionIdx tracks the POSITION (direction), not the order side, and
        # is retried under the other position mode if Bybit rejects it — see
        # bybit_mode. A hedge-mode symbol used to simply lose the trade.
        order = bybit_mode.send_with_mode(symbol, direction, lambda pidx:
            ex.create_order(symbol, "market", side, qty, params={
                "positionIdx": pidx,
                "stopLoss": ex.price_to_precision(symbol, sl_price),
                "slTriggerBy": TRIGGER_BY,
            }))
    except Exception as exc:  # noqa: BLE001
        res["error"] = str(exc)[:300]
        return res

    res.update(ok=True, qty=qty, order_id=(order or {}).get("id"))
    with _account_cache_lock:
        _account_cache["data"] = None               # force fresh snapshot
    # belt-and-braces: make sure the stop really rests on the position
    try:
        time.sleep(1.0)
        ensure_stop(symbol, sl_price)
    except Exception as exc:  # noqa: BLE001
        print(f"[s3-exec] ensure_stop after entry failed {symbol}: {exc}")
    return res


def open_limit(symbol: str, direction: str, price: float, sl_price: float,
               margin: float, leverage: int, post_only: bool = True) -> dict:
    """A RESTING limit entry with the stop attached, for trades that bid at a
    level instead of chasing one.

    Measured 2026-08-25 over 382 zone trades on 120 coins: a market entry pays
    0.310R of a ~1% stop, a resting one pays 0.196R. That difference is larger
    than the whole gross edge of the rule it serves.

    post_only is the point, not a detail. Without it Bybit will happily fill a
    "limit" that crosses the book AS A TAKER, at which case the fee saving —
    the only reason to rest an order at all — silently does not happen. With
    it, an order that would cross is REJECTED, which is the correct outcome:
    price has already left the level and this trade no longer exists.

    Returns {ok, dry, qty, order_id, error, rejected_post_only}.
    """
    lev = leverage
    res = {"ok": False, "dry": not is_live(), "qty": 0.0, "order_id": None,
           "error": None, "rejected_post_only": False}
    if not is_live():
        qty_preview = margin * lev / price
        if keys_present():
            try:
                step, min_qty, min_notional = _market_limits(symbol)
                floored, err = qty_for(price, margin, lev, step, min_qty, min_notional)
                if not err:
                    qty_preview = floored
            except Exception:  # noqa: BLE001 — preview only
                pass
        res.update(ok=True, qty=round(qty_preview, 6))
        print(f"[s3-exec][DRY-RUN] LIMIT {direction.upper()} {symbol} @ "
              f"{price:.6g} SL {sl_price:.6g} · {margin} USDT x {lev}x "
              f"(no order sent)")
        return res

    ex = client()
    step, min_qty, min_notional = _market_limits(symbol)
    qty, err = qty_for(price, margin, lev, step, min_qty, min_notional)
    if err:
        res["error"] = err
        return res
    try:
        ex.set_leverage(lev, symbol)
    except Exception as exc:  # noqa: BLE001 — 110043 is normal
        if "110043" not in str(exc) and "not modified" not in str(exc).lower():
            print(f"[s3-exec] set_leverage warning {symbol}: {exc}")
            res["leverage_warning"] = str(exc)[:200]

    side = "buy" if direction == "long" else "sell"
    params = {"stopLoss": ex.price_to_precision(symbol, sl_price),
              "slTriggerBy": TRIGGER_BY}
    if post_only:
        params["timeInForce"] = "PostOnly"
    try:
        order = bybit_mode.send_with_mode(symbol, direction, lambda pidx:
            ex.create_order(symbol, "limit", side, qty,
                            float(ex.price_to_precision(symbol, price)),
                            params={**params, "positionIdx": pidx}))
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        # 30076 / "would immediately match" — the book moved through the level
        # before the order landed. Not an error worth alerting on: the setup
        # that justified the bid is gone.
        if post_only and ("30076" in msg or "post only" in msg.lower()
                          or "immediately" in msg.lower()):
            res["rejected_post_only"] = True
            res["error"] = "post-only rejected (price already through)"
            return res
        res["error"] = msg[:300]
        return res
    res.update(ok=True, qty=qty, order_id=(order or {}).get("id"))
    with _account_cache_lock:
        _account_cache["data"] = None
    return res


def close_limit(symbol: str, qty: float, price: float,
                side: str = None) -> dict:
    """Rest a REDUCE-ONLY offer to close a position, as maker.

    reduceOnly is what makes this safe: it can only ever shrink a position,
    never open one the other way. If the position is already gone — stopped
    out while this order rested — the exchange rejects it rather than opening
    a short.

    PostOnly for the same reason it is on the entry: a "limit" that crosses
    the book fills as a TAKER and the fee saving, which is the entire point,
    silently does not happen.
    """
    res = {"ok": False, "dry": not is_live(), "order_id": None, "error": None}
    if not is_live():
        print(f"[s3-exec][DRY-RUN] LIMIT CLOSE {symbol} qty={qty} @ {price}")
        return {**res, "ok": True, "order_id": "dry"}
    if not qty or not price:
        return {**res, "error": "no qty/price"}
    ex = client()
    pos = get_position(symbol, side=side)
    if not pos:
        return {**res, "ok": True, "error": "already flat"}
    q = min(float(qty), pos["qty"])
    close_side = "sell" if (side or pos.get("side")) == "long" else "buy"
    try:
        order = bybit_mode.send_with_mode(symbol, side or pos.get("side"),
            lambda pidx: ex.create_order(
                symbol, "limit", close_side, q,
                float(ex.price_to_precision(symbol, price)),
                params={"positionIdx": pidx, "reduceOnly": True,
                        "timeInForce": "PostOnly"}))
    except Exception as exc:  # noqa: BLE001
        m = str(exc)
        if "30076" in m or "post only" in m.lower() or "immediately" in m.lower():
            return {**res, "error": "post-only rejected"}
        return {**res, "error": m[:300]}
    return {**res, "ok": True, "order_id": (order or {}).get("id")}


def order_status(symbol: str, order_id: str) -> dict:
    """{state} where state is 'open' | 'filled' | 'gone' | 'unknown'.

    DOES NOT USE fetch_order. ccxt's Bybit fetchOrder raises ArgumentsRequired
    for anything outside the last 500 orders and, in practice here, for
    everything — so this returned 'unknown' for every order ever placed. The
    guardian keeps unknown rows on purpose (never guess about live money), so
    every resting bid held its slot forever: fills were never promoted to
    positions, dead orders were never cleared, and the account took ONE trade
    while the book showed four. Found 2026-08-25.

    So the question is answered with endpoints that work:
        still in fetch_open_orders  -> open
        not resting, position there -> filled
        not resting, no position    -> gone

    'gone' covers cancelled, rejected and expired. They are one case for the
    caller: no order, no position, so the slot is free.
    """
    out = {"state": "gone", "filled_qty": 0.0, "avg": None}
    if not is_live():
        return {**out, "state": "open"}
    try:
        resting = client().fetch_open_orders(symbol)
    except Exception as exc:  # noqa: BLE001
        # An unreadable book is NOT an absent order. Saying 'gone' here frees
        # a slot while the order still rests, and the next signal doubles up.
        print(f"[s3-exec] open_orders {symbol}: {exc}")
        return {**out, "state": "unknown"}
    for o in resting or []:
        if str(o.get("id")) == str(order_id):
            return {"state": "open", "filled_qty": float(o.get("filled") or 0),
                    "avg": o.get("average")}
    try:
        pos = get_position(symbol)
    except Exception as exc:  # noqa: BLE001
        print(f"[s3-exec] position check {symbol}: {exc}")
        return {**out, "state": "unknown"}
    if pos:
        return {"state": "filled", "filled_qty": float(pos.get("qty") or 0),
                "avg": pos.get("entry")}
    return out


def cancel(symbol: str, order_id: str) -> str:
    """'' on success, else the error. A missing order counts as success."""
    if not is_live():
        return ""
    try:
        client().cancel_order(order_id, symbol)
        return ""
    except Exception as exc:  # noqa: BLE001
        m = str(exc)
        if "not exist" in m.lower() or "110001" in m or "order not found" in m.lower():
            return ""
        return m[:200]


def close_flip(symbol: str, qty: float = None, side: str = None) -> dict:
    """Close a position at market (reduce-only). Dry-run unless live.

    `qty` closes only that much — S3's OWN share — leaving anything the owner
    opened by hand untouched. `side` picks which side to reduce in hedge mode.
    Both default to the old behaviour (whole position, whichever side is
    found), so every existing caller is unchanged.
    """
    res = {"ok": False, "dry": not is_live(), "error": None, "qty": 0.0}
    if not is_live():
        res["ok"] = True
        print(f"[s3-exec][DRY-RUN] CLOSE {symbol} qty={qty or 'ALL'} (no order sent)")
        return res
    pos = get_position(symbol, side=side)
    if not pos:
        res["ok"] = True                              # already flat
        return res
    # Never try to close more than is actually there: the rest may already have
    # been taken by a stop, and an oversized reduce-only is rejected outright.
    close_qty = min(float(qty), pos["qty"]) if qty else pos["qty"]
    if close_qty <= 0:
        res["ok"] = True
        return res
    res["qty"] = close_qty
    side_ = "sell" if pos["side"] == "long" else "buy"
    try:
        # pos["side"], not `side`: the index belongs to the position we are
        # reducing. Passing the order side here would aim a reduce-only sell at
        # the SHORT book in hedge mode and close nothing at all.
        bybit_mode.send_with_mode(symbol, pos["side"], lambda pidx:
            client().create_order(symbol, "market", side_, close_qty, params={
                "positionIdx": pidx, "reduceOnly": True,
            }))
        res["ok"] = True
        with _account_cache_lock:
            _account_cache["data"] = None            # force fresh snapshot
    except Exception as exc:  # noqa: BLE001
        res["error"] = str(exc)[:300]
    return res


def set_stop(symbol: str, sl_price: float, pos: dict = None) -> None:
    """Set/OVERWRITE the position's stop-loss via the v5 trading-stop endpoint.
    Unlike ensure_stop (which only fills a MISSING stop), this replaces an
    existing one — used by the break-even jump. Raises on failure so callers
    can retry next poll. No-op (logged) when not live.

    Pass `pos` (a fresh get_position result) to skip the extra fetch; it is
    needed at all only because a hedge-mode trading-stop must name the side it
    applies to."""
    if not is_live():
        print(f"[s3-exec][DRY-RUN] move stop {symbol} → {sl_price:.6g} (no order sent)")
        return
    ex = client()
    if pos is None:
        pos = get_position(symbol)
    if not pos:
        raise RuntimeError(f"no open position on {symbol} to stop")
    market_id = ex.market(symbol)["id"]
    setter = getattr(ex, "private_post_v5_position_trading_stop", None) or \
        getattr(ex, "privatePostV5PositionTradingStop", None)
    if setter is None:
        raise RuntimeError("no trading-stop endpoint in this ccxt build")
    bybit_mode.send_with_mode(symbol, pos["side"], lambda pidx: setter({
        "category": "linear", "symbol": market_id, "positionIdx": pidx,
        "tpslMode": "Full", "slTriggerBy": TRIGGER_BY,
        "stopLoss": ex.price_to_precision(symbol, sl_price)}))
    print(f"[s3-exec] moved stop on {symbol} → {sl_price:.6g}")


def ensure_stop(symbol: str, sl_price: float = None, pos: dict = None) -> None:
    """Guardian: if our position has NO stop-loss (order-attach failed, or it
    was removed by hand), set one via the v5 trading-stop endpoint. sl_price
    None ⇒ derive from entry ± STRATEGY3_EMERGENCY_SL_PCT. Pass `pos` (a fresh
    get_position result) to skip the extra position fetch."""
    if not is_live():
        return
    if pos is None:
        pos = get_position(symbol)
    if not pos or pos.get("sl"):
        return
    if sl_price is None:
        slp = config.STRATEGY3_EMERGENCY_SL_PCT
        sl_price = pos["entry"] * (1 - slp) if pos["side"] == "long" else pos["entry"] * (1 + slp)
    try:
        set_stop(symbol, sl_price, pos=pos)         # reuse the fetch above
        print(f"[s3-exec] guardian re-armed stop on {symbol} @ {sl_price:.6g}")
    except RuntimeError as exc:
        print(f"[s3-exec] {exc} — naked position on {symbol}!")
