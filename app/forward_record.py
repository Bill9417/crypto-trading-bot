"""📒 實盤紀錄 — what the dry-run engines have actually done, in time order.

WHAT THIS PAGE IS FOR, and what it deliberately is not.

  /strategies  states each rule and the number it MEASURED before going live.
  /reality     holds the studies behind those numbers.
  /receipts    holds the alert ledger (things that never became trades).
  HERE         is what has happened SINCE — every settled trade, the record
               per engine, and how that record has moved month by month.

A backtest is an argument; this is the outcome. They disagree, and that is the
most useful thing on the page: S5 was the one rule that measured positive
out-of-sample, and its forward book (140 trades, 2026-09-23) averages -0.47%
with an interval that still spans zero. The page says n — and, for the percent
books, how many distinct DAYS that n rests on — so a small record is never
read as a refutation or a confirmation.

⚠️ THREE FAMILIES, NEVER ONE TABLE. They are not the same kind of object:

  PERCENT trades  S5–S8 hold for a fixed time with no stop, so a trade settles
                  as a percent of the position.
  R trades        zones and flips have a stop, so a trade settles as a multiple
                  of what it risked. A -0.31R zone trade and a -0.31% S5 trade
                  are not the same event and must never share a column.
  OBSERVATIONS    vegas and thrust take NO position — they ship no entry, stop
                  or target, and are measured as the forward move at fixed
                  horizons. Listing them as trades would invent a position that
                  was never taken, which is the worst of the three mistakes
                  because it is the most plausible.

⚠️ THE FORWARD RECORD IS NOT THE MEASURED ONE. Nothing here is copied from a
study: every figure comes from the book it describes, computed by that book's
own stats(). Where a book publishes an interval, the verdict word comes from
reality.tag_from_ci — never written here, never invented in the browser.
"""
import importlib
import time

# key, 中文, English, module, unit. Order is the order they appear.
ENGINES = (
    # S9 first: the only rule here whose backtest survived the point-in-time
    # test (2026-09-27) — see strategy9.py.
    ("s9", "趨勢突破", "Trend breakout", "strategy9_outcomes", "pct"),
    ("s7", "大幣波段", "Large-cap swing", "strategy7_outcomes", "pct"),
    ("s6", "美股回檔", "US pullback", "strategy6_outcomes", "pct"),
    ("s5", "順勢回檔", "Trend pullback", "strategy5_outcomes", "pct"),
    ("s8", "三線動能", "Three-line momentum", "strategy8_outcomes", "pct"),
    ("zone", "供需區", "Supply / demand zones", "zone_outcomes", "R"),
    ("flip", "壓力翻支撐", "Resistance → support", "flip_outcomes", "R"),
    ("vegas", "隧道翻多", "Tunnel reclaim", "vegas_outcomes", "horizon"),
    ("thrust", "隧道上方爆量", "Volume thrust", "thrust_outcomes", "horizon"),
)

# Which horizon an observation engine is reported at. The answer CHANGES with
# the question, so the one shown is named rather than picked silently.
HORIZON = {"vegas": 24, "thrust": 24}


def _verdict(exp, ci, n):
    """The word for an interval, in reality.py's vocabulary or not at all.

    A book with no interval gets no verdict — a manufactured grade on a page
    that RANKS by grade is the worst possible bug here, and it is the same rule
    /desk follows."""
    if not ci or len(ci) != 2 or ci[0] is None or ci[1] is None:
        return {"tag": None, "zh": None, "en": None}
    try:
        import reality
        tag = reality.tag_from_ci(exp, ci[0], ci[1], n=n)
        zh, en = reality.short_words(tag)
        return {"tag": tag, "zh": zh, "en": en}
    except Exception:  # noqa: BLE001 — a missing vocabulary loses the word, not the number
        return {"tag": None, "zh": None, "en": None}


def _pct_engine(mod):
    """S5–S8: paper_book.Book, settles in percent."""
    v = mod.web_view(limit=0)
    st = v.get("stats") or {}
    ci, days = _pct_ci(mod)
    return {
        "n": st.get("n") or 0, "open": st.get("open") or 0,
        "waiting": st.get("waiting") or 0,
        "per_trade": st.get("mean"), "median": st.get("median"),
        "wr": st.get("wr"), "total": st.get("total"),
        "hold": st.get("hold"), "cost": st.get("cost_pct"),
        "ci": ci, "days": days, "since": st.get("since"),
    }


def _pct_ci(mod):
    """(ci, distinct signal days) from the book's own settled rows.

    Book.stats() publishes no interval, which left all four percent engines
    without a verdict — including S5, whose 140-trade forward book is the
    largest here. The interval is clustered by the UTC day the signal fired:
    these engines fire on market-wide dips, so trades from one day are one
    piece of evidence, not twelve. Fewer than reality.MIN_CLUSTERS days →
    no interval → no verdict, same as before."""
    import reality
    rows = [r for r in ((mod.load() or {}).get("rows") or [])
            if r.get("net_pct") is not None]
    days = [time.strftime("%Y-%m-%d", time.gmtime(r.get("fired_ts") or 0))
            for r in rows]
    ci = reality.clustered_ci([r["net_pct"] for r in rows], days)
    return (list(ci) if ci else None), len(set(days))


def _r_engine(mod):
    """zones / flips: settle in R, and publish an interval.

    ⚠️ `n` is the LIFETIME tally and the book only retains the most recent
    rows — 820 settled zone trades against 400 kept. The per-trade figure
    covers all 820; the log below can only show 400, and the page says so
    rather than letting a reader count the rows and disbelieve the number."""
    st = ((mod.web_view() or {}).get("stats") or {})
    all_ = st.get("all") or st
    store = mod.load() or {}
    return {
        "n": all_.get("n") or 0,
        "kept": len(store.get("closed") or []),
        "open": len(store.get("open") or {}),
        "waiting": 0,
        "per_trade": all_.get("exp"), "median": all_.get("median"),
        "wr": all_.get("wr"), "total": all_.get("net"),
        "hold": None, "cost": None,
        "ci": all_.get("ci"), "since": None,
    }


def _horizon_engine(mod, key):
    """vegas / thrust: NOT trades. The forward move at a fixed horizon.

    No entry, no stop, no target — their own cards say 只做觀察 — so there is
    no per-trade result and no win rate in the trading sense. `up_pct` is how
    often price was higher at that horizon, which is a different claim from a
    win rate and is labelled as one."""
    st = mod.stats() or {}
    # ⚠️ The horizon keys are INTEGERS here and STRINGS once the payload has
    # been through JSON, because JSON has no integer keys. Looking one up with
    # the wrong type returns None, and a None per-trade reads on the page as
    # "this engine has no record" when it has fifty-six readings. Matched on
    # the value, not on the type.
    bands = {str(k): v for k, v in (st.get("horizons") or {}).items()}
    h = str(HORIZON.get(key) or "")
    if h not in bands:
        h = sorted(bands, key=lambda x: float(x))[0] if bands else None
    band = bands.get(h) or {}
    return {
        "n": band.get("n") or st.get("n") or 0,
        "kept": len((mod.load() or {}).get("closed") or []),
        "open": len((mod.load() or {}).get("open") or {}),
        "waiting": 0,
        "horizon": h,
        "per_trade": band.get("mean"), "median": band.get("median"),
        # NOT a win rate: nothing was bought, so nothing won.
        "up_pct": band.get("up_pct"), "wr": None,
        "total": None, "hold": None, "cost": None,
        "ci": None, "since": None,
    }


def _rows_of(mod, unit):
    """Every SETTLED trade, normalised to one shape.

    Only settled ones: an open position has no result, and rendering it with a
    blank result in a list of results is how a row that has not happened yet
    gets counted as one that did."""
    store = mod.load() or {}
    out = []
    if unit == "horizon":
        return []          # no position was taken; there is no trade to list
    if unit == "pct":
        for r in store.get("rows") or []:
            if r.get("net_pct") is None:
                continue
            out.append({"base": r.get("base") or (r.get("symbol") or "").split("/")[0],
                        "side": r.get("side"), "entry": r.get("entry"),
                        "exit": r.get("exit_price"), "ts": r.get("exit_ts"),
                        "fired": r.get("fired_ts"), "result": r.get("net_pct")})
    else:
        for r in store.get("closed") or []:
            if r.get("r") is None:
                continue
            out.append({"base": r.get("base") or (r.get("symbol") or "").split("/")[0],
                        "side": r.get("side"), "entry": r.get("entry"),
                        "exit": r.get("exit_price"), "ts": r.get("exit_ts"),
                        "fired": r.get("fired_ts") or r.get("ts"),
                        "result": r.get("r"), "outcome": r.get("outcome")})
    return out


def _by_month(rows):
    """{'2026-08': {'n': 12, 'sum': -3.1}} — the record MOVING.

    The single lifetime number is what every other page already shows. A rule
    that was flat for two months and then broke is a different object from one
    that bled evenly, and only this tells them apart."""
    out = {}
    for r in rows:
        ts = r.get("ts")
        if not ts or r.get("result") is None:
            continue
        m = time.strftime("%Y-%m", time.localtime(ts))
        b = out.setdefault(m, {"n": 0, "sum": 0.0, "wins": 0})
        b["n"] += 1
        b["sum"] = round(b["sum"] + r["result"], 4)
        b["wins"] += 1 if r["result"] > 0 else 0
    return out


def board(trade_limit: int = 300) -> dict:
    """Every engine's forward record, plus the trades behind it."""
    engines, trades = [], []
    for key, zh, en, mod_name, unit in ENGINES:
        row = {"key": key, "zh": zh, "en": en, "unit": unit,
               "module": mod_name}
        try:
            mod = importlib.import_module(mod_name)
            row.update(_pct_engine(mod) if unit == "pct"
                       else _horizon_engine(mod, key) if unit == "horizon"
                       else _r_engine(mod))
            rs = _rows_of(mod, unit)
            row["months"] = _by_month(rs)
            for r in rs:
                r["engine"] = key
                r["unit"] = unit
                r["zh"] = zh
                r["en"] = en
            trades.extend(rs)
        except Exception as exc:  # noqa: BLE001 — one dead book is not a dead page
            # Stated, never silently zeroed: "this book could not be read" and
            # "this book has no trades" are different facts.
            row["error"] = str(exc)[:120]
            row["n"] = None
            row["months"] = {}
        row["verdict"] = _verdict(row.get("per_trade"), row.get("ci"),
                                  row.get("n") or 0)
        engines.append(row)

    trades.sort(key=lambda r: -(r.get("ts") or 0))
    # Trades only. An observation engine's n counts readings, not trades, and
    # adding the two would report a number of trades that were never taken.
    settled = sum(e.get("n") or 0 for e in engines if e.get("unit") != "horizon")
    observed = sum(e.get("n") or 0 for e in engines if e.get("unit") == "horizon")
    return {
        "engines": engines,
        "trades": trades[:trade_limit],
        "trades_total": len(trades),
        "settled": settled, "observed": observed,
        "open": sum(e.get("open") or 0 for e in engines),
        "generated": time.time(),
    }
