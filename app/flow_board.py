"""
💧 資金流向 — which corner of the market money is actually moving INTO.

A board of 300 tickers sorted by % change tells you what moved. It cannot tell
you what is being ACCUMULATED, and those are different questions: a coin can
rise 8% on nobody taking a position, and a sector can bleed capital for a week
while its prices look flat. This module measures the second question.

WHAT "FLOW" MEANS HERE — and it means two different things per market, so the
page must never present them as one number.

CRYPTO — real, not a proxy.
    Perp open interest is a balance-sheet quantity: it is the notional of
    positions that exist right now. Its change is money committing to, or
    abandoning, a position. That is as close to "capital flow" as a market
    ever gives you for free.

    ⚠️ THE TRAP, measured before this module was written: OI is published both
    as a coin count (sumOpenInterest) and as a USD notional
    (sumOpenInterestValue), and the OBVIOUS measure — the change in the USD
    notional — IS WRONG. Notional moves when PRICE moves, with no position
    having been opened at all. Real reading, ETHUSDT 2026-08-30:

        Δnotional   = +$7M    →  "money flowed in"
        Δcoins × px = −$27M   →  positions were CLOSED

    Opposite signs on the same day. Price rose enough to paper over holders
    leaving. So flow here is Δ(coin OI) × price: contracts genuinely added or
    removed, valued at the price they were added or removed at. This is the
    same class of bug as [[fabricated-zeros]] — a number that is always
    present and always plausible, and silently answers a different question
    than the one on the label.

US STOCKS — a PROXY, and labelled as one everywhere it is shown.
    There is no free feed of US sector fund flows. Creation/redemption data is
    paid. What is free is OHLCV, so this uses the Chaikin Money Flow numerator
    in dollars:

        ((c−l) − (h−c)) / (h−l) × volume × close

    …i.e. dollar volume signed by WHERE IN THE DAY'S RANGE the close landed.
    A published indicator, not an invention — but it is an estimate built from
    tape, not a record of money that moved, and the page says so. Calling it
    法人買超 would be a fabrication: US exchanges publish no such figure, and
    the Taiwanese board this design borrows from can only show it because the
    TWSE files it daily.

MEDIAN FOR RETURNS, SUM FOR FLOWS. A sector's return is the median member —
one memecoin at +80% must not paint its sector green ([[sectors]] settled
this). A sector's flow is the SUM, because $50M into one L1 and $50M spread
over ten of them are the same $50M arriving.

NO COLD START. Both feeds serve ~30 days of history on demand, so the replay
and the accountability review below work on the day this ships. The 台股
outcome ledger shipped with a scorecard that read 0/0 forever because it had
to accumulate its own history first ([[tw-outcome-ledger]]); this does not.
"""
import paths
import atomic_io
import datetime as dt
import json
import os
import statistics as st
import time

import sectors

_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = paths.data("flow_board.json")

DAYS = int(os.getenv("FLOW_DAYS", "31"))          # 30 deltas need 31 samples
RUN_EVERY_SEC = float(os.getenv("FLOW_EVERY_SEC", "1800"))
TOP_N = int(os.getenv("FLOW_TOP_N", "240"))       # perps by 24h turnover
PACE_SEC = float(os.getenv("FLOW_PACE_SEC", "0.12"))
MIN_MEMBERS = int(os.getenv("FLOW_MIN_MEMBERS", "3"))
TIMEOUT = 15

# The acceleration window. "Is money still arriving as fast as it was?" needs a
# baseline, and 5 sessions is the shortest one that survives a single quiet
# holiday without flipping a sector's quadrant.
FAST = 5
SLOW = 20

# ── US sector universe ───────────────────────────────────────────────────────
# Sector ETFs rather than a hand-rolled map of 500 member stocks. Three reasons:
# an ETF's tape IS the sector's tape (that is what the fund is), it costs 1
# request per sector instead of 40, and it cannot drift out of date the way a
# curated membership list does. The 11 SPDR sectors are the standard GICS
# partition; the rest are the themes that actually rotate on their own.
US_SECTORS = [
    ("XLK", "科技", "Technology"), ("XLF", "金融", "Financials"),
    ("XLE", "能源", "Energy"), ("XLV", "醫療保健", "Health Care"),
    ("XLI", "工業", "Industrials"), ("XLY", "非必需消費", "Cons. Discretionary"),
    ("XLP", "必需消費", "Cons. Staples"), ("XLU", "公用事業", "Utilities"),
    ("XLB", "原物料", "Materials"), ("XLRE", "房地產", "Real Estate"),
    ("XLC", "通訊服務", "Communication Svcs"),
    ("SMH", "半導體", "Semiconductors"), ("IGV", "軟體", "Software"),
    ("XBI", "生技", "Biotech"), ("ITA", "國防航太", "Aerospace & Defense"),
    ("KRE", "區域銀行", "Regional Banks"), ("GDX", "黃金礦業", "Gold Miners"),
    ("XOP", "油氣開採", "Oil & Gas E&P"), ("JETS", "航空", "Airlines"),
    ("TAN", "太陽能", "Solar"), ("URA", "鈾", "Uranium"),
    ("HACK", "資安", "Cybersecurity"), ("ARKK", "破壞式創新", "Disruptive Innovation"),
    ("IBIT", "比特幣 ETF", "Bitcoin ETF"),
]

# ── bilingual labels ─────────────────────────────────────────────────────────
# The site's phrase table translates TEXT NODES, and almost every word on this
# page is assembled in JS around a live number — or painted onto a canvas,
# where no DOM walker can reach it at all. i18n.js documents this exact case
# and exposes window.wolfLang() for it: "a page that builds its own copy asks
# which language is active and writes it directly". So the English name travels
# WITH the data instead of being reconstructed from 2-character phrase keys,
# which is also what keeps 科技 out of the substitution table — a 2-char key
# there rewrites the inside of longer words (訊號 once turned 訊號專區 into
# "signals專區").
SECTOR_EN = {
    "L1 公鏈": "L1 Chains", "L2 擴容": "L2 Scaling", "DeFi": "DeFi", "AI": "AI",
    "迷因": "Memes", "遊戲 / 元宇宙": "Gaming / Metaverse",
    "預言機 / 基建": "Oracles / Infra", "交易所平台幣": "Exchange Tokens",
    "隱私": "Privacy", "RWA / 穩定收益": "RWA / Yield",
    "儲存 / DePIN": "Storage / DePIN", "比特幣生態": "Bitcoin Ecosystem",
    "新幣 / 話題": "New / Narrative",
}
SECTOR_EN.update({zh: en for _t, zh, en in US_SECTORS})


# ── quadrant model ───────────────────────────────────────────────────────────
# The four states the reference board uses, kept because they answer the
# question a flow number provokes: not "is money arriving" but "is it still
# arriving FASTER than it was". A sector with a big positive flow that is
# decelerating is a crowded trade, and it must not sit in the same bucket as
# one that is accelerating.
RISING = "rising"      # 漲潮 — inflow, and speeding up
ROTATING = "rotating"  # 輪動 — inflow, but slowing
WATCHING = "watching"  # 觀望 — outflow, but slowing
EBBING = "ebbing"      # 退潮 — outflow, and speeding up

QUAD_ZH = {RISING: "漲潮", ROTATING: "輪動", WATCHING: "觀望", EBBING: "退潮"}
QUAD_NOTE = {
    RISING: "資金加速流入", ROTATING: "資金流入但放緩",
    WATCHING: "資金流出但放緩", EBBING: "資金加速流出",
}


def classify(fast_rate, slow_rate) -> str:
    """Quadrant from (recent rate, baseline rate). Both are $/session.

    None in, None out — a sector without enough history has no quadrant, and
    defaulting it to 觀望 would put "we did not measure this" in the same
    bucket as "measured, and it is drifting out".
    """
    if fast_rate is None or slow_rate is None:
        return None
    if fast_rate >= 0:
        return RISING if fast_rate >= slow_rate else ROTATING
    return EBBING if fast_rate <= slow_rate else WATCHING


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _median(xs):
    xs = [x for x in xs if x is not None]
    return st.median(xs) if xs else None


def rates(flow: list) -> tuple:
    """(fast $/session, slow $/session) over the trailing windows."""
    live = [f for f in flow if f is not None]
    if len(live) < 2:
        return None, None
    fast = _mean(live[-FAST:])
    slow = _mean(live[-SLOW:]) if len(live) >= FAST + 2 else fast
    return fast, slow


# ── crypto collection ────────────────────────────────────────────────────────
def _day(ts_ms: int) -> str:
    return dt.datetime.fromtimestamp(ts_ms / 1000, dt.timezone.utc).strftime("%Y-%m-%d")


def daily_oi(symbol: str, days: int = DAYS) -> list:
    """[(day, coin_oi, price)] — daily open interest, UTC days.

    Returns the coin count AND the implied price separately on purpose; see
    the module docstring for why the USD notional alone is the wrong series.
    """
    import crowd_radar
    rows = crowd_radar._get("/futures/data/openInterestHist",
                            {"symbol": symbol, "period": "1d", "limit": days})
    out = []
    for r in rows or []:
        try:
            coins = float(r["sumOpenInterest"])
            value = float(r["sumOpenInterestValue"])
            ts = int(r["timestamp"])
        except (KeyError, TypeError, ValueError):
            continue
        if coins > 0:
            out.append((_day(ts), coins, value / coins))
    return out


def flow_series(oi_rows: list) -> list:
    """[(day, flow_usd, ret_pct, oi_usd)] — one row per day AFTER the first.

    flow = Δcontracts × today's price. ret = the implied price's own change,
    which is what the sector return is taken from: it comes from the same
    series as the flow, so a coin can never contribute a flow reading and a
    return reading measured hours apart.
    """
    out = []
    for i in range(1, len(oi_rows)):
        (_, c0, _p0), (day, c1, p1) = oi_rows[i - 1], oi_rows[i]
        out.append((day, (c1 - c0) * p1, (p1 / _p0 - 1) * 100 if _p0 else None,
                    c1 * p1))
    return out


def collect_crypto(top_n: int = TOP_N, now: float = None) -> dict:
    import market_intel
    now = now or time.time()
    skip = sectors.tradfi_bases()

    tickers = (market_intel.binance_tickers(top_n=400) or {}).get("rows") or []
    universe = []
    for r in tickers:
        base = sectors.normalise(r.get("base"))
        if base in skip or (r.get("base") or "").upper() in skip:
            continue
        if not sectors.SECTOR_MAP.get(base):
            continue          # unmapped names cannot land in a sector anyway
        universe.append((base, (r.get("base") or "") + "USDT", r.get("change_pct")))
        if len(universe) >= top_n:
            break
    # Coverage is REPORTED, never swallowed. "隱私 is the strongest sector"
    # means something different when a third of the board was never classified
    # — the same rule sectors.board() already enforces for the 板塊 card.
    unmapped = sum(1 for r in tickers
                   if sectors.normalise(r.get("base")) not in skip
                   and (r.get("base") or "").upper() not in skip
                   and not sectors.SECTOR_MAP.get(sectors.normalise(r.get("base"))))

    coins, errors = {}, []
    for base, symbol, chg in universe:
        try:
            rows = daily_oi(symbol)
        except Exception as e:  # noqa: BLE001 — one dead ticker must not stop a sweep
            errors.append(f"{base}: {str(e)[:60]}")
            continue
        finally:
            time.sleep(PACE_SEC)
        if len(rows) < 2:
            continue
        coins[base] = {"series": flow_series(rows), "chg_24h": chg}
    return {"coins": coins, "errors": errors[:6], "universe": len(universe),
            "unmapped": unmapped, "scanned": len(tickers)}


# ── US collection ────────────────────────────────────────────────────────────
def money_flow(bar: tuple) -> float:
    """Chaikin money-flow volume in dollars for one daily bar.

    ((c−l)−(h−c))/(h−l) × volume × close. A doji closes mid-range and
    contributes ~0 rather than the full day's dollar volume with an arbitrary
    sign — which is the whole reason to prefer this over volume × sign(return).
    """
    _ts, _o, h, l, c, v = bar
    rng = h - l
    if not rng or not v:
        return 0.0
    return ((c - l) - (h - c)) / rng * v * c


def collect_us(now: float = None) -> dict:
    import us_stocks
    etfs, errors = {}, []
    for ticker, name, _en in US_SECTORS:
        try:
            bars = us_stocks._yahoo_daily(ticker, rng="3mo")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{ticker}: {str(e)[:60]}")
            continue
        finally:
            time.sleep(0.15)
        if len(bars) < 2:
            continue
        series = []
        for i in range(1, len(bars)):
            b, prev = bars[i], bars[i - 1]
            day = dt.datetime.fromtimestamp(b[0], dt.timezone.utc).strftime("%Y-%m-%d")
            ret = (b[4] / prev[4] - 1) * 100 if prev[4] else None
            series.append((day, money_flow(b), ret, b[4] * b[5]))
        etfs[name] = {"ticker": ticker, "series": series[-DAYS:],
                      "price": bars[-1][4]}
    return {"etfs": etfs, "errors": errors[:6]}


# ── aggregation ──────────────────────────────────────────────────────────────
def build_sectors(coins: dict, min_members: int = MIN_MEMBERS) -> dict:
    """Per-sector daily flow (SUM) and return (MEDIAN) on one shared date axis.

    The axis is the union of every member's days, and a member missing a day
    contributes NOTHING to it rather than a zero — a coin that was not listed
    yet did not have a flat day, and summing fabricated zeros into a sector
    total is how a quiet sector starts reading as a measured one.
    """
    buckets: dict = {}
    for base, d in coins.items():
        sec = sectors.SECTOR_MAP.get(sectors.normalise(base))
        if sec:
            buckets.setdefault(sec, {})[base] = d

    days = sorted({day for d in coins.values() for day, *_ in d["series"]})
    out = {}
    for sec, members in buckets.items():
        if len(members) < min_members:
            continue
        flow, ret, n_seen = [], [], []
        for day in days:
            fs, rs = [], []
            for d in members.values():
                for dday, f, r, _oi in d["series"]:
                    if dday == day:
                        fs.append(f)
                        if r is not None:
                            rs.append(r)
                        break
            flow.append(sum(fs) if fs else None)
            ret.append(round(st.median(rs), 3) if rs else None)
            n_seen.append(len(fs))

        last = {}
        for base, d in members.items():
            tail = d["series"][-1] if d["series"] else None
            f5 = sum(f for _d, f, _r, _o in d["series"][-FAST:])
            last[base] = {
                "base": base,
                "flow_1d": round(tail[1]) if tail else None,
                "flow_5d": round(f5),
                "chg_pct": d.get("chg_24h"),
                "oi_usd": round(tail[3]) if tail else None,
            }
        out[sec] = {
            "flow": [round(f) if f is not None else None for f in flow],
            "ret": ret,
            "n": len(members),
            "seen": n_seen,
            "members": sorted(last.values(),
                              key=lambda m: -(m["flow_5d"] or 0)),
        }
    return {"days": days, "sectors": out}


def build_us_sectors(etfs: dict) -> dict:
    days = sorted({day for d in etfs.values() for day, *_ in d["series"]})
    out = {}
    for name, d in etfs.items():
        by_day = {day: (f, r, dv) for day, f, r, dv in d["series"]}
        out[name] = {
            "flow": [round(by_day[day][0]) if day in by_day else None for day in days],
            "ret": [round(by_day[day][1], 3)
                    if day in by_day and by_day[day][1] is not None else None
                    for day in days],
            "n": 1,
            "ticker": d["ticker"],
            "price": d.get("price"),
            "members": [],
        }
    return {"days": days, "sectors": out}


def rank(board: dict) -> list:
    """Sectors decorated with rates, quadrant and window sums, best-first."""
    out = []
    for name, s in (board.get("sectors") or {}).items():
        flow = s.get("flow") or []
        fast, slow = rates(flow)
        live = [f for f in flow if f is not None]
        out.append({
            **{k: v for k, v in s.items() if k not in ("flow", "ret", "seen")},
            "sector": name,
            # The board's OWN English name wins when it has one. SECTOR_EN is
            # the crypto map; 台股 industries are not in it, so looking there
            # first handed every TWSE industry its Chinese name back and the
            # English page printed 半導體業 in a row of English labels.
            "sector_en": s.get("sector_en") or SECTOR_EN.get(name, name),
            "flow_1d": live[-1] if live else None,
            "flow_5d": sum(live[-FAST:]) if live else None,
            "flow_20d": sum(live[-SLOW:]) if live else None,
            "ret_1d": (s.get("ret") or [None])[-1],
            "ret_5d": _sum_ret(s.get("ret") or [], FAST),
            "rate_fast": round(fast) if fast is not None else None,
            "rate_slow": round(slow) if slow is not None else None,
            "quadrant": classify(fast, slow),
            "spark": flow[-SLOW:],
            # The per-day arrays travel to the client so the replay slider can
            # recompute any 5-day window itself. 30 days × 2 arrays × 24
            # sectors is ~50KB; one fetch per replay FRAME would be 20 round
            # trips for one drag of the slider.
            "flow_raw": flow,
            "ret_raw": s.get("ret") or [],
        })
    out.sort(key=lambda s: -(s["flow_5d"] or 0))
    return out


def _sum_ret(ret: list, n: int):
    live = [r for r in ret[-n:] if r is not None]
    return round(sum(live), 2) if live else None


# ── the accountability review ────────────────────────────────────────────────
def review(board: dict, lookback: int = 20, top: int = 3) -> dict:
    """Did following the flow have worked? Yesterday's top-N inflow sectors,
    scored on what they did the NEXT session.

    This is the part of the reference design worth copying most, and the part
    a dashboard usually skips: it is the only element that can be WRONG in
    public. A flow board with no follow-up is a machine for producing
    confident-sounding hindsight — every number on it is true and none of it
    is a claim. This makes one claim, every day, and grades it.

    Reported against the UNPICKED sectors, not against zero: if the whole
    market rose 2% the top-3 rising 2.1% is not an edge, and "picked minus
    unpicked" is the comparison that says so ([[factor-lab]]).
    """
    days = board.get("days") or []
    secs = board.get("sectors") or {}
    if len(days) < 2 or not secs:
        return {"n": 0, "reason": "尚無足夠歷史",
                "reason_en": "not enough history yet"}

    rows = []
    # From 0, not 1: day 0 already carries a flow (it is the first Δ) and day 1
    # carries the return that scores it. Starting at 1 silently threw away the
    # oldest scorable day and made a 2-day board report "no history".
    for i in range(max(0, len(days) - lookback - 1), len(days) - 1):
        ranked = sorted(
            ((s["flow"][i], name) for name, s in secs.items()
             if i < len(s["flow"]) and s["flow"][i] is not None),
            reverse=True)
        if len(ranked) < top + 2:
            continue
        picked = [n for _f, n in ranked[:top]]
        rest = [n for _f, n in ranked[top:]]
        nxt = {name: secs[name]["ret"][i + 1] for name in picked + rest
               if i + 1 < len(secs[name]["ret"])
               and secs[name]["ret"][i + 1] is not None}
        p = [nxt[n] for n in picked if n in nxt]
        u = [nxt[n] for n in rest if n in nxt]
        if not p or not u:
            continue
        rows.append({
            "day": days[i], "next_day": days[i + 1], "picked": picked,
            "picked_ret": round(_mean(p), 3),
            "unpicked_ret": round(_mean(u), 3),
            "edge": round(_mean(p) - _mean(u), 3),
        })

    if not rows:
        return {"n": 0, "reason": "尚無足夠重疊的歷史",
                "reason_en": "not enough overlapping history yet"}
    edges = [r["edge"] for r in rows]
    return {
        "n": len(rows),
        "rows": rows[-lookback:],
        "latest": rows[-1],
        "avg_edge": round(_mean(edges), 3),
        "hit_rate": round(sum(1 for e in edges if e > 0) / len(edges) * 100),
        # Stated so the number is read as what it is: 20 sessions is a
        # hypothesis, not a verdict ([[s2-expectancy-negative]]).
        "verdict": ("樣本太小，僅供參考" if len(rows) < 30 else
                    ("跟著資金走有效" if _mean(edges) > 0 else "跟著資金走無效")),
        "verdict_en": ("Sample too small to call" if len(rows) < 30 else
                       ("Following the flow works" if _mean(edges) > 0
                        else "Following the flow does not work")),
    }


# ── sentiment gauge ──────────────────────────────────────────────────────────
# The reference board's 情緒 dial, rebuilt from THIS page's own numbers rather
# than imported from a sentiment feed. That matters: a dial fed by news
# headlines beside a board fed by capital flow can point the opposite way from
# the data under it, and the reader has no way to tell which one is lying.
# Here the dial is a summary of the board, so it cannot disagree with it.
QUAD_SCORE = {RISING: 100.0, ROTATING: 66.0, WATCHING: 33.0, EBBING: 0.0}
MOOD = ((80, "強力流入", "Strong inflow"), (62, "偏多", "Leaning long"),
        (45, "中性", "Neutral"), (28, "偏空", "Leaning short"),
        (0, "資金撤離", "Money leaving"))


def sentiment(ranked: list) -> dict:
    """0 = every sector bleeding faster; 100 = every sector filling faster.

    UNWEIGHTED mean across sectors, on purpose. Weighting by flow size would
    let one $3.7B sector outvote eleven others and turn a breadth dial into a
    restatement of the largest number on the page.
    """
    scored = [QUAD_SCORE[s["quadrant"]] for s in ranked
              if s.get("quadrant") in QUAD_SCORE]
    if not scored:
        return {"score": None, "label": "資料不足", "label_en": "No data", "n": 0}
    v = _mean(scored)
    zh, en = next((z, e) for cut, z, e in MOOD if v >= cut)
    return {"score": round(v), "n": len(scored), "label": zh, "label_en": en}


# ── summary line ─────────────────────────────────────────────────────────────
def _usd(v, market: str = "crypto") -> str:
    """⚠️ NOT ALWAYS DOLLARS. 台股 flows are New Taiwan dollars, and a "$"
    in front of one states a number about thirty times its real value in the
    currency a reader assumes — with no visible sign that anything is wrong.
    Taiwan counts in 億, which is what the TWSE files and what every local
    board prints."""
    if v is None:
        return "—"
    a = abs(v)
    sign = "+" if v >= 0 else "−"
    if market == "tw":
        for cut, suf in ((1e12, "兆"), (1e8, "億"), (1e4, "萬")):
            if a >= cut:
                return f"{sign}{a / cut:.1f}{suf}"
        return f"{sign}{a:.0f}"
    for cut, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if a >= cut:
            return f"{sign}${a / cut:.1f}{suf}"
    return f"{sign}${a:.0f}"


def _parts(ranked: list, rev: dict, market: str) -> dict:
    """The facts a summary is made of, picked once so both languages agree.

    Composing each language from the same dict is what stops them drifting:
    two hand-written sentences fed by two passes over the data eventually
    disagree about which sector was strongest, and only one of them is read.
    """
    inflow = [s for s in ranked if (s["flow_5d"] or 0) > 0]
    outflow = [s for s in ranked if (s["flow_5d"] or 0) < 0]
    return {
        "in": inflow[:3], "out": outflow[-3:][::-1],
        "hot": [s for s in ranked if s["quadrant"] == RISING],
        # THREE MARKETS, THREE QUANTITIES. 台股 is the only one of them that is
        # a filed record rather than something derived or estimated, so it is
        # the only one allowed to say 法人買超 — see tw_flow's docstring.
        "unit_zh": {"crypto": "未平倉", "tw": "法人買賣超"}.get(market, "成交金額"),
        "unit_en": {"crypto": "open-interest",
                    "tw": "institutional net buy"}.get(market, "dollar-volume"),
        "rev": rev,
    }


def summary_zh(ranked: list, rev: dict, market: str = "crypto") -> str:
    """A deterministic post-market read, built from the numbers on the page.

    Deterministic on purpose. An LLM call here would cost money per page view,
    could not be tested, and would occasionally describe a rotation that is not
    in the data — and this is the one line a reader will quote back later.
    """
    if not ranked:
        return "沒有足夠的資料可以總結。"
    p = _parts(ranked, rev, market)
    out = []
    if p["in"]:
        out.append(f"近 5 日{p['unit_zh']}資金流入集中在 "
                   + "、".join(s["sector"] for s in p["in"])
                   + f"，其中 {p['in'][0]['sector']} "
                     f"{_usd(p['in'][0]['flow_5d'], market)} 最強勢")
    if p["out"]:
        out.append("資金撤出 " + "、".join(s["sector"] for s in p["out"]))
    if p["hot"]:
        out.append(f"{len(p['hot'])} 個板塊處於漲潮（資金加速流入）")
    if rev.get("n"):
        e = rev["avg_edge"]
        out.append(f"回測近 {rev['n']} 個交易日，跟著資金流前三名做多"
                   f"，隔日平均{'贏' if e >= 0 else '輸'}其他板塊 {abs(e):.2f}%")
    return "；".join(out) + "。"


def summary_en(ranked: list, rev: dict, market: str = "crypto") -> str:
    """The same facts in English — see summary_zh. Written here rather than
    left to the phrase table because this sentence is assembled around live
    numbers and sector names, which a substring table cannot reach without
    2-character keys that corrupt longer words."""
    if not ranked:
        return "Not enough data to summarise."
    p = _parts(ranked, rev, market)
    name = lambda s: SECTOR_EN.get(s["sector"], s["sector"])  # noqa: E731
    out = []
    if p["in"]:
        out.append(f"Over the last 5 sessions {p['unit_en']} inflow concentrated in "
                   + ", ".join(name(s) for s in p["in"])
                   + f", with {name(p['in'][0])} "
                     f"{_usd(p['in'][0]['flow_5d'], market)} strongest")
    if p["out"]:
        out.append("money left " + ", ".join(name(s) for s in p["out"]))
    if p["hot"]:
        out.append(f"{len(p['hot'])} sector(s) are at rising tide (inflow accelerating)")
    if rev.get("n"):
        e = rev["avg_edge"]
        out.append(f"over the last {rev['n']} sessions, buying the top-3 inflow "
                   f"sectors {'beat' if e >= 0 else 'trailed'} the rest by "
                   f"{abs(e):.2f}% the next day")
    return "; ".join(out) + "."


# ── state ────────────────────────────────────────────────────────────────────
def _blank() -> dict:
    return {"ts": 0, "crypto": {}, "us": {}, "errors": []}


def load(path: str = None) -> dict:
    try:
        with open(path or STATE_FILE, encoding="utf-8") as f:
            d = json.load(f) or {}
    except (OSError, ValueError):
        return _blank()
    for k, v in _blank().items():
        d.setdefault(k, v)
    return d


def save(state: dict, path: str = None) -> None:
    tmp = atomic_io.tmp_path(path or STATE_FILE)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path or STATE_FILE)


def collect(now: float = None) -> dict:
    now = now or time.time()
    errors = []
    try:
        c = collect_crypto(now=now)
        crypto = build_sectors(c["coins"])
        crypto["universe"] = c["universe"]
        crypto["unmapped"] = c["unmapped"]
        crypto["scanned"] = c["scanned"]
        errors += c["errors"]
    except Exception as e:  # noqa: BLE001
        crypto, _ = {}, errors.append(f"crypto: {str(e)[:80]}")
    try:
        u = collect_us(now=now)
        us = build_us_sectors(u["etfs"])
        errors += u["errors"]
    except Exception as e:  # noqa: BLE001
        us, _ = {}, errors.append(f"us: {str(e)[:80]}")
    try:
        # EXTENDS tw_flow's CACHE; the board itself is assembled on read (see
        # web_view). Capped per tick: a cold build is 30 trading days × 2
        # requests and this runs inside the scanner's loop, so it fills in over
        # a few passes rather than blocking the other two markets or leaning on
        # a polite public endpoint all at once.
        import tw_flow
        tw_flow.tick(now=now, max_fetch=int(os.getenv("TW_FLOW_MAX_FETCH", "12")))
    except Exception as e:  # noqa: BLE001 — 台股 never blocks the other markets
        errors.append(f"tw: {str(e)[:80]}")
    return {"ts": now, "crypto": crypto, "us": us, "errors": errors[:8]}


def tick(now: float = None) -> dict:
    """Rate-gated collector — safe to call from every sweep.

    ~260 REST calls, so it must never run inside a web request. The 板塊 card
    once called binance_futures(top_n=300) from a route and paid 17.6 seconds
    of a waitress worker per poll ([[web-perf-two-caches]]); this writes a file
    and the route reads it.
    """
    now = now or time.time()
    state = load()
    if now - float(state.get("ts") or 0) < RUN_EVERY_SEC:
        return {"ran": False, "age": round(now - float(state.get("ts") or 0))}
    fresh = collect(now)
    # A failed sweep must not blank a good board. Keep whichever half survived.
    for key in ("crypto", "us"):
        if not (fresh.get(key) or {}).get("sectors") and state.get(key):
            fresh[key] = state[key]
            fresh.setdefault("errors", []).append(f"{key}: kept previous board")
    save(fresh)
    return {"ran": True,
            "crypto": len((fresh.get("crypto") or {}).get("sectors") or {}),
            "us": len((fresh.get("us") or {}).get("sectors") or {}),
            "errors": fresh.get("errors")}


def web_view(market: str = "crypto") -> dict:
    """Everything the page needs, from disk. No network, so polling is free."""
    state = load()
    if market == "tw":
        # ⚠️ BUILT FROM tw_flow's OWN CACHE, not from this module's state file.
        #
        # Two reasons, and the second is the load-bearing one:
        #   · the aggregation is a local read plus a sum — there is nothing to
        #     gain by persisting a second copy of it;
        #   · save() writes the WHOLE state dict, so any scanner still running
        #     the previous code — one that has never heard of "tw" — would
        #     drop the key on its next pass and the board would blink out
        #     every thirty minutes until the stack restarted. Owning its own
        #     file makes 台股 immune to that, today and at every future
        #     deploy.
        try:
            import tw_flow
            board = tw_flow.collect_tw()
        except Exception as exc:  # noqa: BLE001 — an empty board, never a 500
            print(f"[flow] tw view failed: {exc}")
            board = {}
    else:
        board = state.get(market) or {}
    ranked = rank(board)
    rev = review(board)
    counts = {q: sum(1 for s in ranked if s["quadrant"] == q)
              for q in (RISING, ROTATING, WATCHING, EBBING)}
    return {
        "market": market,
        "ts": state.get("ts") or 0,
        "days": board.get("days") or [],
        "sectors": ranked,
        "counts": counts,
        "review": rev,
        "sentiment": sentiment(ranked),
        "summary": summary_zh(ranked, rev, market),
        "summary_en": summary_en(ranked, rev, market),
        "universe": board.get("universe"),
        "unmapped": board.get("unmapped"),
        "scanned": board.get("scanned"),
        "quad_zh": QUAD_ZH, "quad_note": QUAD_NOTE,
        "errors": state.get("errors") or [],
        "stale": bool(state.get("ts")) and time.time() - state["ts"] > RUN_EVERY_SEC * 3,
    }


if __name__ == "__main__":
    t = time.time()
    out = tick(now=time.time() + RUN_EVERY_SEC * 99)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    print(f"{time.time() - t:.1f}s")
