"""
📓 S9 趨勢突破 track record — BTC/ETH perps, paper, charged REAL funding.

The backtest behind the rule is in strategy9.py. This book is what happens
next: every breakout the sweep records, entered at the next daily close,
exited on the rule's own 20-day-low close — the paper_book convention, so the
record is comparable with every other daily engine here.

⚠️ FUNDING IS PART OF THE RESULT. The other daily books charge a flat cost;
this rule HOLDS perps for ~5 weeks at a time, and a long perp paid ~30% in
funding over 2022–2026 held continuously. A perp record without it would
overstate every trade. Each closed row is re-priced once with Bybit's own
funding prints between entry and exit (`funding_pct`, long pays); a row whose
prints could not be fetched keeps `funding_pct: None` and is retried on the
next tick — never charged a guessed zero.

The percentages are UNLEVERED price moves. `size` on each row is what the
vol-target rule would have used; the page shows both, so a 1x record is never
read as the leveraged one or the other way round.
"""
import os

import paper_book

import strategy9 as S9

STORE_FILE = os.path.join(os.path.dirname(__file__), "s9_outcomes.json")
# Bybit perp TAKER both ways plus slippage: the rule acts on a daily close, at
# market. S7/S8 record maker 0.08; a breakout is chased, not rested for.
COST_PCT = float(os.getenv("S9_COST_PCT", "0.21"))
SETTLE_EVERY_SEC = float(os.getenv("S9_SETTLE_EVERY_SEC", "3600"))


def _client():
    import strategy3_exec as X
    return X.client()


def _bars_for(now_ts, client=None):
    import strategy9_scan as S9S
    client = client or _client()

    def bars(ticker):
        sym = next((s for s in S9.SYMBOLS if s.split("/")[0] == ticker), None)
        return S9S.closed_daily(client, sym, now_ts) if sym else []
    return bars


_BOOK = paper_book.Book(
    prefix="s9", store_file=STORE_FILE, cost_pct=COST_PCT,
    should_exit=S9.should_exit, bars_for=_bars_for, live_keys=None,
    settle_every_sec=SETTLE_EVERY_SEC)

load, save, key_of, note = _BOOK.load, _BOOK.save, _BOOK.key_of, _BOOK.note
open_at, close_at = _BOOK.open_at, _BOOK.close_at
settle, stats = _BOOK.settle, _BOOK.stats


def funding_between(client, sym: str, t0_ms: int, t1_ms: int):
    """Summed funding rate (fraction) over [t0, t1), paged BACKWARDS from t1 —
    Bybit returns nothing for a startTime before listing. None on failure."""
    try:
        total, until, seen = 0.0, int(t1_ms) - 1, set()
        for _ in range(40):
            r = client.fetch_funding_rate_history(sym, limit=200, params={"endTime": until})
            if not r:
                break
            for x in r:
                ts = int(x["timestamp"])
                if t0_ms <= ts < t1_ms and ts not in seen:
                    seen.add(ts)
                    total += float(x.get("fundingRate") or 0.0)
            first = min(int(x["timestamp"]) for x in r)
            if first <= t0_ms or first >= until:
                break
            until = first - 1
        return total
    except Exception as exc:  # noqa: BLE001 — retried on the next tick
        print(f"[s9] funding fetch failed for {sym}: {exc}")
        return None


def apply_funding(store: dict, client=None) -> int:
    """Charge funding on closed rows not yet charged. Returns rows charged.
    A failed fetch leaves `funding_pct` None and is retried next tick."""
    todo = [r for r in store.get("rows", [])
            if r.get("exit_price") is not None and r.get("funding_pct") is None]
    if not todo:
        return 0
    client = client or _client()
    n = 0
    for r in todo:
        sym = r.get("symbol") or next(
            (s for s in S9.SYMBOLS if s.split("/")[0] == r.get("ticker")), None)
        if not sym or not r.get("entry_ts") or not r.get("exit_ts"):
            continue
        f = funding_between(client, sym, int(r["entry_ts"] * 1000), int(r["exit_ts"] * 1000))
        if f is None:
            continue
        r["funding_pct"] = round(f * 100, 4)
        r["net_pct"] = round(r["gross_pct"] - r["cost_pct"] - r["funding_pct"], 4)
        n += 1
    return n


def exit_text(r: dict) -> str:
    import tg_format as F
    sz = r.get("size") or 1.0
    net = r.get("net_pct")
    fund = ("扣手續費與資金費" if r.get("funding_pct") is not None
            else "扣手續費（資金費待計）")
    return "\n".join([
        f"📈 <b>S9 趨勢突破 · {F.esc(r.get('ticker'))} 出場</b>（紙上）",
        f"{F.esc(r.get('exit_reason') or '')} · 持有 {r.get('held_days')} 天",
        f"進場 {F.fmt_price(r.get('entry'))} → 出場 {F.fmt_price(r.get('exit_price'))}",
        f"{fund}：{F.pct(net)}（1x）· 以 {sz}x 計 {F.pct((net or 0) * sz)}",
    ])


def tick(client=None, now_ts: float = None) -> dict:
    """Settle from candles (paper_book), charge funding on what closed, and
    send ONE exit alert per trade — flagged `alerted` so a restart or a retry
    can never send it twice, and sent even when funding is still pending."""
    res = _BOOK.tick(client, now_ts)
    store = load()
    closed = [r for r in store["rows"] if r.get("exit_price") is not None]
    if not closed:
        return res
    try:
        res["funded"] = apply_funding(store, client)
    except Exception as exc:  # noqa: BLE001 — the record matters more than the charge
        print(f"[s9] funding pass failed: {exc}")
        res["funded"] = 0
    fresh = [r for r in closed if not r.get("alerted")]
    for r in fresh:
        try:
            import telegram_utils
            telegram_utils.send_message(exit_text(r), parse_mode="HTML", channel="trades")
        except Exception as exc:  # noqa: BLE001
            print(f"[s9] exit alert failed: {exc}")
        r["alerted"] = True
    if res.get("funded") or fresh:
        save(store)
    return res


def web_view(limit: int = 40) -> dict:
    v = _BOOK.web_view(limit, rule={
        "n_in": S9.N_IN, "n_out": S9.N_OUT, "vol_target": S9.VOL_TARGET,
        "max_lev": S9.MAX_LEV, "cost": COST_PCT, "symbols": list(S9.SYMBOLS),
    }, extra={
        # Carried in the payload so no page can show this book without the
        # backtest it is being checked against.
        "measured": {
            "verdict": "backtest POSITIVE, point-in-time-proof universe — paper until the record agrees",
            "spot_cagr": 36.3, "spot_mdd": -37.4, "spot_sharpe": 1.05,
            "bh_cagr": 23.5, "bh_mdd": -81.9, "null_p": 0.019,
            "perp_vol75_cagr": 48.6, "perp_vol75_mdd": -53.3,
            "perp_1x_cagr": 31.4, "perp_1x_mdd": -39.6,
            "lab": "labs/search_20260927_trend.py, labs/search_20260927_perp.py"}})
    st = v.get("stats") or {}
    rows = [r for r in (load().get("rows") or []) if r.get("net_pct") is not None]
    st["funding_mean"] = (round(sum((r.get("funding_pct") or 0) for r in rows) / len(rows), 4)
                          if rows else None)
    return v
