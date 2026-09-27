"""
🔍 One coin, everything this system knows about it.

Search a ticker, get the same read the scanners use — funding, open interest,
taker pressure, retail positioning, relative strength, price structure — each
one measured, each one with a direction, and the S2/S4/crowd-radar/flip
verdicts alongside.

WHY THERE ARE NO POINTS HERE
The panel this was modelled on scores factors "+24 分 / −7 分" and sums them.
Those weights are the whole claim: they say a CVD-confirmed OI rise is six
times more informative than a funding reading, and nothing in that panel or
this repo has measured that. Inventing them here would manufacture the exact
thing this project keeps disproving — a number that looks like an edge and is
not. This repo has measured 48 high-win-rate setups and found 46 losing money;
a weighted score is how that happens.

So the composite is a COUNT: how many independent factors currently lean long,
how many lean short. A count claims only what it can support — "six of eight
readings are bullish right now" — and cannot be mistaken for an expected
return. If weights are ever earned by measurement, they belong here then.

Every factor is a fact plus a rule for reading it. The facts are exact; the
readings are conventional and labelled as such.

Data: Binance public endpoints only — no key, no account. Market cap comes from
openInterestHist's CMCCirculatingSupply × price, so OI/市值 costs no extra call.
"""
import os
import time

import requests

import config
import strategy2_meter as S2
from indicators import adx_components, atr_pct, btc_regime_from_closes, calculate_ema

# DERIVED from the meter, never a bare literal. _strategies() runs
# S2.compute_signal on these candles; at the old 400 it took the
# `n < SIGNAL_MIN_CANDLES` early return on every coin, so the S2 row read
# "no signal" for reasons that had nothing to do with the market.
# See the same note on strategy2_scanner.CANDLES. +21 rather than +20: the
# S4 gates and the zone read run on the CLOSED slice (one bar fewer), and at
# +20 S4 answered "not enough history" on every coin for the same non-reason.
K15_CANDLES = max(400, S2.SIGNAL_MIN_CANDLES + 21)

BASE = "https://fapi.binance.com"
TIMEOUT = 12
CACHE_TTL = float(os.getenv("COIN_CACHE_TTL", "60"))
_cache: dict = {}

LONG, SHORT, NEUTRAL = "long", "short", "neutral"

# Funding is judged against the symbol's OWN recent median rather than an
# absolute number, for the same reason crowd_radar ranks OI per symbol: 0.01%
# is ordinary on one perp and extreme on another.
FUNDING_HOT_MULT = 3.0
# Relative strength vs BTC over the same window. Below this the coin is simply
# a worse expression of the same move.
# How far a side must be off 50/50 before the gap is called a disagreement,
# and how wide a same-side gap has to be before it is worth a sentence.
# Not fitted — there is nothing to fit against, since the whale series was
# measured as having no directional content. They exist so a rounding
# difference cannot be printed as a divergence.
WHALE_FLAT_PCT = float(os.getenv("COIN_WHALE_FLAT_PCT", "2.0"))
WHALE_WIDE_PCT = float(os.getenv("COIN_WHALE_WIDE_PCT", "10.0"))
# Bars of long/short history pulled alongside the latest reading, to get the
# coin's OWN centre. 30 hours is enough for a median and costs the same single
# request that limit=1 cost.
LS_BASE_BARS = int(os.getenv("COIN_LS_BASE_BARS", "30"))
RS_WEAK_PCT = -5.0
RS_STRONG_PCT = 5.0
# Volume: the last hour against the previous 24h, on the 15m bars already
# fetched. 2× is "a loud hour". The vegas gate that measured +0.12R asks for
# ≥3× on 1h bars against a 20-bar mean — a different base, which the note on
# the flag says rather than borrowing the number.
VOL_SURGE_MULT = float(os.getenv("COIN_VOL_SURGE_MULT", "2.0"))


def _get(path, **params):
    r = requests.get(BASE + path, params=params, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def resolve(query: str) -> str:
    """'beat', 'BEAT', 'BEATUSDT', 'BEAT/USDT:USDT' → 'BEATUSDT' or ''."""
    q = (query or "").strip().upper()
    if not q:
        return ""
    # Only the ccxt-style suffix is stripped; INTERNAL whitespace is a reject,
    # not something to squeeze out. Deleting it turned "A B/C" into "ABUSDT" —
    # a different, real ticker — so a typo silently analysed the wrong coin.
    q = q.split("/")[0].split(":")[0]
    if not q or any(ch.isspace() for ch in q):
        return ""
    if not q.isalnum():
        return ""
    return q if q.endswith("USDT") else q + "USDT"


def search(query: str, universe: list, limit: int = 8) -> list:
    """Ticker matches for the search box: exact first, then prefix, then
    substring — so typing 'BE' offers BEAT before SBEAT."""
    q = (query or "").strip().upper()
    if not q:
        return []
    bases = [s[:-4] for s in universe if s.endswith("USDT")]
    exact = [b for b in bases if b == q]
    pre = sorted(b for b in bases if b.startswith(q) and b != q)
    sub = sorted(b for b in bases if q in b and not b.startswith(q))
    return (exact + pre + sub)[:limit]


# ── the factors ──────────────────────────────────────────────────────────────
def _pct(a, b):
    return (a - b) / abs(b) * 100 if b else 0.0


def read_momentum(closes: list, bars: int) -> tuple:
    if len(closes) <= bars:
        return None, NEUTRAL
    chg = _pct(closes[-1], closes[-1 - bars])
    return chg, (LONG if chg > 0 else SHORT if chg < 0 else NEUTRAL)


def read_funding(current: float, history: list) -> dict:
    """Funding against its own recent median.

    An absolute threshold ("0.01% is high") is wrong per symbol and per regime.
    What matters is whether THIS perp is paying unusually to hold one side.
    Crowded longs pay shorts, so extreme positive funding is a crowded-long
    warning, not a bullish reading — the sign is deliberately inverted here and
    that is the conventional read, not a measured one.
    """
    if not history:
        return {"value": current, "read": NEUTRAL, "median": None,
                "note": "沒有足夠的資金費率歷史"}
    med = sorted(history)[len(history) // 2]
    hot = abs(current) > abs(med) * FUNDING_HOT_MULT and abs(current) > 0.0001
    if not hot:
        return {"value": current, "median": med, "read": NEUTRAL,
                "note": f"在常態範圍內（中位 {med * 100:+.4f}%），不做多空偏見"}
    if current > 0:
        return {"value": current, "median": med, "read": SHORT,
                "note": "多單付錢給空單且異常高 —— 擁擠的多方"}
    return {"value": current, "median": med, "read": LONG,
            "note": "空單付錢給多單且異常高 —— 擁擠的空方"}


def read_cvd(k15: list) -> dict:
    """Cumulative volume delta, detrended — flow, NOT a direction.

    `read` is ALWAYS NEUTRAL, deliberately. The composite on this page is a
    COUNT of factors leaning long or short, so any read other than neutral
    enrols CVD as a vote. It was tested as exactly that against this project's
    real trade book (n=136 live closes) and did not survive:

        CVD rising at entry   -0.171R (n=62)   vs   +0.326R not-rising
        Spearman(slope, R)    rho -0.037, permutation p = 0.77

    and the split is confounded with meter score (56.0 rising vs 37.2 not), so
    "CVD rising" largely restates "high score", separately measured as negative
    expectancy. It is shown because it is the one reading here that is not a
    function of close, and it is shown WITHOUT a vote for the same reason.
    """
    import cvd as _cvd
    r = _cvd.reading(k15)
    if not r:
        return {"read": NEUTRAL, "note": "K 線不足，無法算出基準"}
    src = "真實主動買賣" if r["source"] == _cvd.REAL else "收盤位置估算"
    where = "基準之上" if r["detrended"] > 0 else "基準之下"
    pct = r.get("pctile")
    band = "" if pct is None else f"（近 200 根的第 {pct:.0f} 百分位）"
    return {"read": NEUTRAL, "value": r["detrended"], "pctile": pct,
            "source": r["source"],
            "note": f"資金流在{where}{band} · 來源：{src}"
                    f" —— 只看不投票：當方向濾網實測每筆 -0.171R"}


def read_taker(buy_vol: float, sell_vol: float) -> dict:
    """Taker buy vs sell volume — who was the AGGRESSOR.

    This is the honest version of the "CVD" line: it is measured, unlike open
    interest which cannot name the aggressive side because every contract has
    both. Ratio > 1 means market buyers lifted more than sellers hit.
    """
    total = buy_vol + sell_vol
    if total <= 0:
        # `share` is present and None, not absent. A caller reaching for a
        # missing key with `or 0` turns "no volume" into "0% of it was buying".
        return {"ratio": None, "share": None, "read": NEUTRAL,
                "note": "沒有成交量資料"}
    ratio = buy_vol / sell_vol if sell_vol else float("inf")
    share = buy_vol / total * 100
    if ratio >= 1.05:
        return {"ratio": ratio, "share": share, "read": LONG,
                "note": f"主動買盤佔 {share:.1f}% —— 買方主導"}
    if ratio <= 0.95:
        return {"ratio": ratio, "share": share, "read": SHORT,
                "note": f"主動買盤僅 {share:.1f}% —— 賣方主導"}
    return {"ratio": ratio, "share": share, "read": NEUTRAL,
            "note": f"主動買賣接近均衡（買 {share:.1f}%）"}


def read_oi(oi_pct: float, px_pct: float) -> dict:
    """The four-state read, shared with crowd_radar so the two pages cannot
    disagree about the same symbol.

    EITHER LEG MISSING MEANS NO READ. The caller used to pass 0.0 for an
    absent open-interest history and `px_1h or 0.0` for an absent price move,
    which made "we have no history for this coin" arrive here as the specific
    claim "open interest did not change and price did not move" — and that
    claim is `longs_opening`, a LONG vote, because oi_read treats >= 0 as a
    build. A brand-new listing therefore voted long for a reason nobody
    measured. This repo has shipped a neutral default as a reading five times.
    """
    import crowd_radar as C
    if oi_pct is None or px_pct is None:
        return {"oi_pct": None, "state": None, "read": NEUTRAL,
                "note": "未平倉歷史不足，沒有讀數"}
    state = C.oi_read(oi_pct, px_pct)
    read = LONG if state in (C.LONGS_OPENING, C.SHORTS_CLOSING) else SHORT
    return {"oi_pct": oi_pct, "state": state, "read": read,
            "note": C.READ_ZH.get(state, "")}


def read_ls_ratio(ratio: float) -> dict:
    """RETAIL account long/short — globalLongShortAccountRatio, every account.

    ⚠️ THIS USED TO BE FED THE WRONG SERIES. The fetch was
    `topLongShortPositionRatio`, which is the TOP 20% of accounts by margin
    balance and their POSITION split — whales, not retail. The three endpoints
    return identical field names (longAccount / shortAccount / longShortRatio)
    with different meanings, which is how the swap survived unnoticed.

    The consequence was not cosmetic. The contrarian rule below is written for
    the crowd: "everyone is 2x long, fade it". Applied to the top-trader
    series it inverted into "the biggest accounts are 2x long, so vote SHORT"
    — the page was fading smart money under a label that said 散戶.

    Contrarian at the extremes and silent otherwise is the conventional use of
    the retail series, and it is STILL UNMEASURED on this system. It votes
    because it always has; see the module docstring on what the count is worth.
    """
    if ratio is None:
        return {"ratio": None, "read": NEUTRAL, "note": "沒有多空比資料"}
    if ratio >= 2.0:
        return {"ratio": ratio, "read": SHORT,
                "note": f"散戶 {ratio:.2f} 倍偏多 —— 過度擁擠（反向解讀）"}
    if ratio <= 0.5:
        return {"ratio": ratio, "read": LONG,
                "note": f"散戶 {ratio:.2f} 倍偏空 —— 過度擁擠（反向解讀）"}
    return {"ratio": ratio, "read": NEUTRAL,
            "note": f"多空情緒均衡（多方 {ratio / (1 + ratio) * 100:.0f}%）"}


def read_whale_ratio(whale: float, retail: float,
                     whale_base: float = None, retail_base: float = None) -> dict:
    """🐋 籌碼集中度 — where the big accounts sit versus everyone else.

    `whale` is topLongShortPositionRatio (top 20% of accounts by margin, their
    POSITION split). `retail` is globalLongShortAccountRatio (all accounts, by
    head count). They answer different questions, and the gap between them is
    the only thing neither says alone.

    ⚠️ 0.5 IS NOT THE CENTRE, and assuming it was is a defect this project
    shipped twice. Measured 2026-09-07 on the public 5m metrics archive, 40
    coins × 238 days, 228,393 coin-hours: the whale long share has a POOLED
    MEDIAN OF 0.619 and 92.7% of all coin-hours sit above 0.50 (the crowd
    86.4%). Per-coin medians span 0.497 to 0.753. So "whales are 53% long" is
    not mildly bullish — on most coins it is unusually BEARISH, and a panel
    printing a bare 0.547 next to the word 偏多 has the sign backwards.

    Each side is therefore measured against ITS OWN recent median for THIS
    coin, not against a half. When no baseline is available the reading is
    reported without a lean rather than falling back to 0.5.

    READ IS ALWAYS NEUTRAL, deliberately — the same posture as read_cvd.
    Measured on the same archive: of 36 divergence rules tested, ZERO beat
    their own matched null; the rule this repo already ships scored an edge of
    +0.021% at 24h (p=0.905), and the single best rule (p=0.060) collapsed to
    p=0.250 under a rotation null and flipped sign between halves. A separate
    360-day study of the signed whale indicator found the same nothing: taking
    plain momentum entries and letting the WHALE reading pick the side instead
    of price turned +0.15% into -0.26% on identical entries.

    So this is shown because it is real, current and not derivable from price
    — and it does not vote, because it has been asked to pick a side and could
    not.
    """
    if whale is None or retail is None:
        return {"whale": whale, "retail": retail, "gap": None,
                "w_share": None, "r_share": None, "diverge": None,
                "read": NEUTRAL, "note": "缺少大戶或散戶多空比，沒有讀數"}
    def share(r):
        return r / (1 + r) * 100

    w_share, r_share = share(whale), share(retail)
    gap = w_share - r_share
    base_w = share(whale_base) if whale_base else None
    base_r = share(retail_base) if retail_base else None
    out = {"whale": whale, "retail": retail, "gap": gap,
           "w_share": w_share, "r_share": r_share,
           "w_base": base_w, "r_base": base_r, "read": NEUTRAL}
    # BOTH LANGUAGES FROM HERE. These sentences wrap numbers, and the phrase
    # table only does substring swaps — pointed at "大戶 -9%、散戶 -2% 相對各自
    # 常態" it produced "whales 9%% above normal" and left half the line in
    # Chinese. Same fix as lean/lean_en.

    if base_w is None or base_r is None:
        # No centre, so no lean. Reporting the raw shares against an assumed
        # half is exactly the error this docstring exists to record.
        out["diverge"] = None
        out["note"] = (f"大戶 {w_share:.0f}% / 散戶 {r_share:.0f}% 偏多"
                       f"（沒有基準可比，不判讀）")
        out["note_en"] = (f"whales {w_share:.0f}% / retail {r_share:.0f}% long "
                          f"(no baseline to compare against - no read)")
        return out

    off_w, off_r = w_share - base_w, r_share - base_r
    # A DEADBAND, because "opposite sides" is a claim and a rounding
    # difference is not one.
    if abs(off_w) < WHALE_FLAT_PCT and abs(off_r) < WHALE_FLAT_PCT:
        out["diverge"] = False
        out["note"] = (f"大戶與散戶都在自己的常態附近"
                       f"（{w_share:.0f}% / {r_share:.0f}%）")
        out["note_en"] = (f"whales and retail both near their own normal "
                          f"({w_share:.0f}% / {r_share:.0f}%)")
    elif (off_w > 0) != (off_r > 0) and min(abs(off_w), abs(off_r)) >= WHALE_FLAT_PCT:
        out["diverge"] = True
        out["note"] = (f"大戶比常態{'多' if off_w > 0 else '空'} {abs(off_w):.0f}%"
                       f"、散戶反向 {abs(off_r):.0f}% —— 兩邊背離")
        out["note_en"] = (f"whales {abs(off_w):.0f}% "
                          f"{'above' if off_w > 0 else 'below'} their normal, "
                          f"retail {abs(off_r):.0f}% the other way - they diverge")
    elif abs(off_w) >= WHALE_WIDE_PCT:
        out["diverge"] = False
        out["note"] = (f"大戶比自己常態{'多' if off_w > 0 else '空'} {abs(off_w):.0f}%"
                       f"（{w_share:.0f}%，常態 {base_w:.0f}%）")
        out["note_en"] = (f"whales {abs(off_w):.0f}% "
                          f"{'above' if off_w > 0 else 'below'} their own normal "
                          f"({w_share:.0f}%, normal {base_w:.0f}%)")
    else:
        # Between the deadband and the wide gate. It is NOT "within normal" —
        # the flat branch above already claimed that for the readings that
        # earn it — so this states the offsets and lets them be read.
        out["diverge"] = False
        out["note"] = (f"大戶 {off_w:+.0f}%、散戶 {off_r:+.0f}% 相對各自常態"
                       f"（{w_share:.0f}% / {r_share:.0f}%）")
        out["note_en"] = (f"whales {off_w:+.0f}%, retail {off_r:+.0f}% vs their "
                          f"own normal ({w_share:.0f}% / {r_share:.0f}%)")
    out["note"] += "　只看不投票：36 種背離規則實測，沒有一種贏過隨機進場"
    # HTML collapses runs of spaces, so a two-space separator vanished and the
    # note rendered as one run-on sentence.
    out["note_en"] += (" · shown, never counted: 36 divergence rules measured, "
                       "none beat random entry")
    return out


def read_rs(coin_pct: float, btc_pct: float) -> dict:
    """Relative strength over the same window. A coin lagging BTC in a rally
    carries its own selling pressure; leading it means real demand.

    Both legs required. `m24 or 0.0` against a BTC baseline of 0.0 made a coin
    with too little history read as "moving exactly with BTC" — and on a day
    BTC fell 3%, a coin with NO 24h reading scored as 3% relative strength and
    voted LONG.
    """
    if coin_pct is None or btc_pct is None:
        return {"diff": None, "read": NEUTRAL, "note": "24 小時資料不足"}
    diff = coin_pct - btc_pct
    if diff <= RS_WEAK_PCT:
        return {"diff": diff, "read": SHORT,
                "note": f"相較 BTC 弱 {abs(diff):.1f}% —— 幣種本身存在額外賣壓"}
    if diff >= RS_STRONG_PCT:
        return {"diff": diff, "read": LONG,
                "note": f"相較 BTC 強 {diff:.1f}% —— 幣種本身有額外買盤"}
    return {"diff": diff, "read": NEUTRAL,
            "note": f"與 BTC 同步（差 {diff:+.1f}%）"}


def read_structure(ohlcv: list) -> dict:
    """Price structure via the flip detector's own pivots, so 'resistance' means
    the same thing on this page as it does in the 壓力翻支撐 alerts."""
    import breakout_flip as B
    if not ohlcv or len(ohlcv) < 60:
        return {"read": NEUTRAL, "note": "K 線不足"}
    closed = ohlcv[:-1]
    highs = [float(c[2]) for c in closed]
    price = float(closed[-1][4])
    at = len(closed) - 1
    room = B.overhead_room(highs, price, at)
    sig = B.detect(closed)
    if sig:
        return {"read": LONG, "flip": True,
                "note": f"壓力翻支撐成立（{sig['zone_top']:.6g} 回踩不破）"}
    if room["blue_sky"]:
        return {"read": LONG, "blue_sky": True,
                "note": "上方無前高壓力（區間新高）"}
    return {"read": NEUTRAL, "room_pct": room["room_pct"],
            "note": f"上方最近壓力還有 {room['room_pct']:.1f}%"}


# ── precision context: the factors this repo has actually MEASURED ──────────
# 2026-09-27. The eight readings above are conventional: exact numbers, read
# by convention. These four vote too, but each one carries a number this repo
# measured on its own signals, and the note says which — so "more precise"
# means "more of the things that were shown to matter", not more dials.
def read_regime(btc_closes: list) -> dict:
    """BTC's 1h regime — the SAME rule the S1 bot, the S2 scanner and the
    backtester read. Measured on real S2 fires: signals aligned with it reach
    TP1 first 57% of the time, counter-regime ones 41% — the single biggest
    win-rate lever found, and the reason the ⭐ tier requires alignment."""
    regime = btc_regime_from_closes(btc_closes)
    if regime == "bull":
        return {"regime": regime, "read": LONG,
                "note": "BTC 1h 站在上升的 EMA50 之上 —— 順勢做多。實測：與大盤同向的訊號 57% 先到 TP1，逆勢只有 41%"}
    if regime == "bear":
        return {"regime": regime, "read": SHORT,
                "note": "BTC 1h 跌破下降的 EMA50 —— 順勢做空。實測：與大盤同向的訊號 57% 先到 TP1，逆勢只有 41%"}
    return {"regime": regime, "read": NEUTRAL,
            "note": "BTC 盤整 —— 沒有方向濾網；⭐ 精選要求與大盤同向，所以此刻不會發"}


def read_frames(price, ema50_4h, ema200_1h) -> dict:
    """The two higher-timeframe gates the engines already use — S1's 4H EMA50
    filter and S2/S4's 1H EMA200 side — asked whether they agree."""
    if price is None or ema50_4h is None or ema200_1h is None:
        return {"read": NEUTRAL, "note": "K 線不足以算 4H EMA50 / 1H EMA200"}
    above = (float(price) > float(ema50_4h), float(price) > float(ema200_1h))
    if all(above):
        return {"read": LONG, "note": "4H EMA50 與 1H EMA200 之上 —— S1 的 4H 濾網和 S2/S4 的 EMA200 門檻都同意做多"}
    if not any(above):
        return {"read": SHORT, "note": "4H EMA50 與 1H EMA200 之下 —— 兩個時框都同意做空"}
    return {"read": NEUTRAL,
            "note": f"時框不一致（4H 在{'上' if above[0] else '下'}、1H 在{'上' if above[1] else '下'}）—— S1 的 4H 濾網會擋掉其中一邊"}


def read_adx(k1h_closed: list) -> dict:
    """Trend strength on 1h. Below the ⭐ tier's bar the reading is 'chop' and
    takes no side — a confluence signal in chop is where this repo's signals
    have measured worst."""
    comp = adx_components(k1h_closed, 14) if k1h_closed else None
    if not comp or comp.get("adx") is None:
        return {"adx": None, "read": NEUTRAL, "note": "K 線不足以算 ADX"}
    adx, th = float(comp["adx"]), float(config.STRATEGY2_PREMIUM_MIN_ADX)
    if adx < th:
        return {"adx": adx, "read": NEUTRAL,
                "note": f"ADX {adx:.1f} < {th:g} —— 盤整；共振訊號在這裡最常失準（⭐ 精選要求 ≥{th:g}）"}
    bull = float(comp.get("plus_di") or 0) > float(comp.get("minus_di") or 0)
    return {"adx": adx, "read": LONG if bull else SHORT,
            "note": f"ADX {adx:.1f} 有趨勢（≥{th:g}）· {'+DI 領先' if bull else '−DI 領先'}"
                    f"{'、還在增強' if comp.get('rising') else ''}"}


def read_zone(k15_closed: list) -> dict:
    """Is price INSIDE a strong supply / demand zone — the 供需區 engine's own
    zones (zones.zones_at, the indicator's volume-anchored levels) — and if
    not, how far away the nearest strong ones sit.

    MERGED 2026-09-27. Written against zones.build()/"fresh" zones; this
    repo's zones.py was rebuilt as a port of the indicator in the meantime
    and has neither. The engine's own bar for a level that matters is
    strength ≥ SIG_MIN_STR ("verified once"), so that is the bar here — a
    second definition of "fresh" would be a zone the engine never trades."""
    import zones as Z
    if not k15_closed or len(k15_closed) < 60:
        return {"read": NEUTRAL, "note": "K 線不足"}
    rec = "實測順勢 +0.175R / 逆勢 −0.032R（3,653 筆重播），帳本 2026-08-20 重算中"
    if Z.at_zone(k15_closed, "long"):
        return {"read": LONG, "in_zone": "demand", "note": f"價格正在強支撐區內 —— 供需區引擎的 LONG 條件。{rec}"}
    if Z.at_zone(k15_closed, "short"):
        return {"read": SHORT, "in_zone": "supply", "note": f"價格正在強壓力區內 —— 供需區引擎的 SELL 條件。{rec}"}
    price = float(k15_closed[-1][4])
    strong = [z for z in Z.zones_at(k15_closed) if z.get("strength", 0) >= Z.SIG_MIN_STR]
    above = sorted((z for z in strong if z["bottom"] > price), key=lambda z: z["bottom"])
    below = sorted((z for z in strong if z["top"] < price), key=lambda z: -z["top"])
    parts = []
    if above:
        parts.append(f"上方壓力區 +{_pct(above[0]['bottom'], price):.1f}%")
    if below:
        parts.append(f"下方支撐區 −{_pct(price, below[0]['top']):.1f}%")
    return {"read": NEUTRAL, "in_zone": None,
            "note": ("不在任何強區間內 · " + " · ".join(parts)) if parts else "附近沒有強的供需區"}


# Quality flags: they do NOT vote. A volatile coin is not bearish and a loud
# hour is not bullish; they say whether the conditions the engines were
# measured under hold right now.
def read_volatility(k1h_closed: list) -> dict:
    """The symbol's own 1h ATR as a % of price, against the ceiling
    s1_regime_lab found (config.LOWVOL_ATR_PCT — the same number paper_tracker
    and the S2 outcome cohort use)."""
    pct = atr_pct(k1h_closed) if k1h_closed else None
    ceiling = float(config.LOWVOL_ATR_PCT)
    if pct is None:
        return {"ok": None, "value": "—", "atr_pct": None, "note": "K 線不足以算 ATR"}
    if pct <= ceiling:
        return {"ok": True, "value": f"{pct:.2f}%", "atr_pct": pct,
                "note": f"1h ATR 是價格的 {pct:.2f}%，在 {ceiling:g}% 天花板之下 —— S1 實驗室唯一一致的改善："
                        f"天花板越緊期望值越高（31 檔、多空皆轉正）"}
    return {"ok": False, "value": f"{pct:.2f}%", "atr_pct": pct,
            "note": f"1h ATR 是價格的 {pct:.2f}%，高於 {ceiling:g}% —— S1 的訊號在高波動幣種上歷史上是虧的"}


def read_volume(k15_closed: list) -> dict:
    """The last hour's volume against the previous 24h, per hour, on closed
    15m bars — the same arithmetic as the Pump Radar."""
    vols = [float(c[5]) for c in (k15_closed or [])]
    if len(vols) < 100:
        return {"ok": None, "value": "—", "mult": None, "note": "K 線不足以比較量能"}
    last = sum(vols[-4:])
    prior = vols[-100:-4]
    avg = sum(prior) / len(prior) * 4
    mult = (last / avg) if avg > 0 else 0.0
    if mult >= VOL_SURGE_MULT:
        return {"ok": True, "value": f"{mult:.1f}×", "mult": mult,
                "note": f"最近一小時成交量是過去 24h 平均的 {mult:.1f} 倍 —— 量能是隧道翻多唯一有效的濾網（+0.12R，以 1h ≥3× 量）；"
                        f"但單獨追量能實測 −0.054R，它是確認、不是理由"}
    return {"ok": False, "value": f"{mult:.1f}×", "mult": mult,
            "note": f"最近一小時成交量是過去 24h 平均的 {mult:.1f} 倍 —— 沒有量能確認"}


def premium_gate(score, regime: str, adx) -> dict:
    """The ⭐ premium tier's three gates on this coin right now — the best
    combination the 60-day replay found (conviction ≥85 + BTC-aligned + ADX
    ≥20 → 58.7% first to TP1 at the ⭐ geometry, against ~49% for the raw
    feed). Not a prediction: it says whether the conditions that were
    measured best are present."""
    if score is None:
        return {"ok": False, "direction": None, "conviction": None, "gates": [],
                "note": "儀表沒有讀數"}
    direction = LONG if float(score) >= 50 else SHORT
    conv = float(score) if direction == LONG else 100 - float(score)
    min_conv = int(config.STRATEGY2_PREMIUM_MIN_SCORE)
    min_adx = float(config.STRATEGY2_PREMIUM_MIN_ADX)
    aligned = (direction == LONG and regime == "bull") or (direction == SHORT and regime == "bear")
    gates = [
        {"key": "conv", "label": f"信心 ≥ {min_conv}", "ok": conv >= min_conv, "value": f"{conv:.0f}"},
        {"key": "aligned", "label": "與 BTC 同向", "ok": bool(aligned),
         "value": {"bull": "牛", "bear": "熊"}.get(regime, "盤整")},
        {"key": "adx", "label": f"ADX ≥ {min_adx:g}", "ok": adx is not None and float(adx) >= min_adx,
         "value": f"{float(adx):.1f}" if adx is not None else "—"},
    ]
    ok = all(g["ok"] for g in gates)
    return {"ok": ok, "direction": direction, "conviction": conv, "gates": gates,
            "note": ("三關全過 —— 本專案 60 天回放量到最好的組合：58.7% 先到 TP1（原始訊號約 49%）" if ok else
                     "沒過的關：" + "、".join(g["label"] for g in gates if not g["ok"]) + " —— 不到 ⭐ 精選等級")}


# The S4 scan names its rejections in English for the logs; the page reads
# in 中文. Unknown keys pass through unchanged so a new gate shows as itself.
S4_REJ_ZH = {
    "no long triangle": "沒有做多三角", "no short triangle": "沒有做空三角",
    "EMA200 not rising": "EMA200 沒上升", "EMA200 not falling": "EMA200 沒下降",
    "no support below": "下方沒有支撐", "no resistance above": "上方沒有壓力",
    "stop distance out of range": "停損距離不合格", "not enough history": "K 線不足",
    "no OI data": "前四關通過 · 未平倉未查", "OI not supportive": "未平倉方向相反",
    "no side enabled": "多空都關閉",
}


def s4_reason_zh(reason) -> str:
    import re
    r = str(reason or "")
    if r in S4_REJ_ZH:
        return S4_REJ_ZH[r]
    m = re.match(r"^no recent (bullish|bearish) divergence$", r)
    if m:
        return "沒有多頭背離" if m.group(1) == "bullish" else "沒有空頭背離"
    m = re.match(r"^only (\d+) of (\d+) divergence sources$", r)
    if m:
        return f"背離只有 {m.group(1)}/{m.group(2)} 個"
    m = re.match(r"^stop ([\d.]+)% under the ([\d.]+)% fee floor$", r)
    if m:
        return f"停損 {m.group(1)}% 低於手續費下限"
    return r


def _meter_score(k15: list):
    try:
        return S2.compute_signal(k15).get("score")
    except Exception:  # noqa: BLE001
        return None


# ── assembly ─────────────────────────────────────────────────────────────────
def _factor(key, label, value, r: dict):
    return {"key": key, "label": label, "value": value,
            "read": r.get("read", NEUTRAL), "note": r.get("note", "")}


def analyse(query: str, now: float = None) -> dict:
    """Everything, for one symbol. Cached briefly — the page polls."""
    sym = resolve(query)
    if not sym:
        return {"ok": False, "error": "看不懂這個代號"}
    now = now if now is not None else time.time()
    hit = _cache.get(sym)
    if hit and now - hit[0] < CACHE_TTL:
        return hit[1]
    try:
        out = _build(sym)
    except requests.HTTPError as e:
        code = getattr(e.response, "status_code", 0)
        msg = f"{sym} 在幣安永續找不到" if code == 400 else f"抓資料失敗：{e}"
        return {"ok": False, "error": msg, "symbol": sym}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"抓資料失敗：{str(e)[:110]}", "symbol": sym}
    _cache[sym] = (now, out)
    return out


def _build(sym: str) -> dict:
    base = sym[:-4]
    # 1h deep enough for EMA200 + ADX warm-up; 4h for S1's EMA50 filter.
    k1h = _get("/fapi/v1/klines", symbol=sym, interval="1h", limit=260)
    k4h = _get("/fapi/v1/klines", symbol=sym, interval="4h", limit=120)
    k15 = _get("/fapi/v1/klines", symbol=sym, interval="15m", limit=K15_CANDLES)
    # 📐 Daily bars for the strategy levels. One request, failure-tolerant:
    # a page without levels is still a page, and says so.
    try:
        kd = _get("/fapi/v1/klines", symbol=sym, interval="1d", limit=300)
    except Exception:  # noqa: BLE001
        kd = []
    tick = _get("/fapi/v1/ticker/24hr", symbol=sym)
    prem = _get("/fapi/v1/premiumIndex", symbol=sym)
    frh = _get("/fapi/v1/fundingRate", symbol=sym, limit=30)
    oih = _get("/futures/data/openInterestHist", symbol=sym, period="15m", limit=100)
    # TWO SERIES, because they are two different questions and the page used
    # to ask one and print the other's name. topLongShortPositionRatio is the
    # top 20% of accounts by margin and their POSITION split;
    # globalLongShortAccountRatio is every account, by head count. Both are
    # failure-tolerant: a missing ratio is not a failed page.
    # LATEST **AND** THIS COIN'S OWN BASELINE, in the same call. limit=30 at
    # period=1h costs exactly what limit=1 cost — one request — and it is the
    # difference between "the whales are long" and "the whales are long FOR
    # THIS COIN", which are not the same statement. See read_whale_ratio.
    def _ratio(path):
        try:
            rows = _get(path, symbol=sym, period="1h", limit=LS_BASE_BARS)
            vals = [float(r["longShortRatio"]) for r in rows
                    if r.get("longShortRatio") is not None]
            if not vals:
                return None, None
            return vals[-1], sorted(vals)[len(vals) // 2]
        except Exception:  # noqa: BLE001
            return None, None

    whale_r, whale_base = _ratio("/futures/data/topLongShortPositionRatio")
    retail_r, retail_base = _ratio("/futures/data/globalLongShortAccountRatio")
    # The BTC baseline pays for that extra call: it was refetched on every
    # coin, including when the coin already IS BTC — a duplicate of the
    # klines call ten lines up.
    btc = (k1h if sym == "BTCUSDT"
           else _get("/fapi/v1/klines", symbol="BTCUSDT", interval="1h", limit=120))

    closes = [float(c[4]) for c in k1h]
    price = float(tick["lastPrice"])
    chg24 = float(tick["priceChangePercent"])

    # taker aggression over the last 4 closed hours
    buy = sum(float(c[9]) for c in k1h[-5:-1])
    total = sum(float(c[5]) for c in k1h[-5:-1])
    taker = read_taker(buy, max(0.0, total - buy))

    # CVD off the 15m series that is ALREADY fetched above — 400 bars, which is
    # what a 200-bar detrend needs and the 48-bar 1h series cannot give. No
    # extra request.
    cvd_r = read_cvd(k15)

    # OI: 1h change, plus notional and its share of market cap
    oi_amt = [float(r["sumOpenInterest"]) for r in oih]
    oi_val = [float(r["sumOpenInterestValue"]) for r in oih]
    # None, not 0.0. See read_oi — a fabricated zero here is a LONG vote.
    oi_pct = _pct(oi_amt[-1], oi_amt[-5]) if len(oi_amt) >= 5 else None
    px_1h, _ = read_momentum(closes, 1)
    oi = read_oi(oi_pct, px_1h)
    supply = float(oih[-1].get("CMCCirculatingSupply") or 0) if oih else 0
    mcap = supply * price if supply else None
    oi_share = (oi_val[-1] / mcap * 100) if mcap else None

    fr = read_funding(float(prem["lastFundingRate"]),
                      [float(r["fundingRate"]) for r in frh])
    ls = read_ls_ratio(retail_r)
    whale = read_whale_ratio(whale_r, retail_r, whale_base, retail_base)
    m1, m1r = read_momentum(closes, 1)
    m24, m24r = read_momentum(closes, 24)
    btc_closes = [float(c[4]) for c in btc]
    rs = read_rs(m24, _pct(btc_closes[-1], btc_closes[-25])
                 if len(btc_closes) > 24 else None)
    struct = read_structure(k15)

    # 🔗 相關幣種 — the group this coin sits in and who else in it is moving.
    # A READ of the ticker snapshot pulse already caches, so it costs no extra
    # request. It carries its own measurement (peers.MEASURED) because the
    # co-movement claim was tested before this was drawn and most of it turned
    # out to be market beta.
    try:
        import peers as _peers
        # `base` is set at the top of _build (sym[:-4]) — the Binance form
        # here is "JUPUSDT", not the ccxt "JUP/USDT:USDT", so splitting on a
        # slash returned the whole string and every panel came back empty.
        peer_panel = _peers.panel(base)
    except Exception:  # noqa: BLE001 — a context panel never breaks the page
        peer_panel = {}

    # The measured context. Closed bars only — the forming candle still moves.
    k1h_closed, k4h_closed, k15_closed = k1h[:-1], k4h[:-1], k15[:-1]
    closes_1h = [float(c[4]) for c in k1h_closed]
    closes_4h = [float(c[4]) for c in k4h_closed]
    ema200_1h = calculate_ema(closes_1h, 200) if len(closes_1h) >= 200 else None
    ema50_4h = calculate_ema(closes_4h, 50) if len(closes_4h) >= 50 else None
    regime = read_regime(btc_closes)
    frames = read_frames(price, ema50_4h, ema200_1h)
    adx = read_adx(k1h_closed)
    zone = read_zone(k15_closed)
    vol = read_volatility(k1h_closed)
    volume = read_volume(k15_closed)
    gate = premium_gate(_meter_score(k15), regime["regime"], adx["adx"])

    factors = [
        _factor("regime", "大盤 · BTC 趨勢",
                {"bull": "牛", "bear": "熊", "neutral": "盤整"}.get(regime["regime"], "—"), regime),
        _factor("frames", "時框一致性 · 4H/1H",
                (f"4H {'上' if ema50_4h is not None and price > ema50_4h else '下'} · "
                 f"1H {'上' if ema200_1h is not None and price > ema200_1h else '下'}")
                if ema50_4h is not None and ema200_1h is not None else "—", frames),
        _factor("adx", "趨勢強度 · ADX",
                f"{adx['adx']:.1f}" if adx.get("adx") is not None else "—", adx),
        _factor("oi", "市場結構 · 未平倉",
                "—" if oi_pct is None else f"{oi_pct:+.2f}% (1h)", oi),
        # `taker.get('share') or 0` printed 買 0.0% when read_taker had NO
        # volume at all — a measured-looking zero standing in for silence.
        _factor("taker", "主動買賣 · 誰在追價",
                "—" if taker.get("share") is None
                else f"買 {taker['share']:.1f}%", taker),
        _factor("cvd", "資金流 CVD · 主動買賣累積",
                "—" if cvd_r.get("pctile") is None
                else f"第 {cvd_r['pctile']:.0f} 百分位", cvd_r),
        _factor("structure", "價格結構", struct.get("note", ""), struct),
        _factor("zone", "供需區", {"demand": "需求區內", "supply": "供給區內"}.get(zone.get("in_zone"), "區間外"), zone),
        _factor("m1", "動能 1H", f"{m1:+.2f}%" if m1 is not None else "—",
                {"read": m1r, "note": "近一小時價格方向"}),
        _factor("m24", "動能 24H", f"{m24:+.2f}%" if m24 is not None else "—",
                {"read": m24r, "note": "近一日價格方向"}),
        _factor("funding", "資金費率",
                f"{fr['value'] * 100:+.4f}%", fr),
        # `if ls["ratio"]` was truthiness: a genuine ratio of exactly 0.0 —
        # every account short — rendered as "—", i.e. the most extreme reading
        # available displayed as no reading at all.
        _factor("ls", "多空比 · 散戶帳戶",
                "—" if ls["ratio"] is None else f"{ls['ratio']:.2f}", ls),
        # The value is the whale share against ITS OWN centre, because a raw
        # share is unreadable without one: 53% long is the 19th percentile on
        # this data, not "mildly bullish".
        _factor("whale", "籌碼集中度 · 大戶 vs 散戶",
                "—" if whale.get("w_base") is None
                else f"{whale['w_share'] - whale['w_base']:+.0f}% vs 常態", whale),
        _factor("rs", "相對強弱 vs BTC",
                "—" if rs["diff"] is None else f"{rs['diff']:+.1f}%", rs),
    ]

    # ENGLISH NOTES, keyed by factor. _factor()'s five-key contract is pinned
    # by a test, so this rides at the top level instead — and it finally gives
    # `key` a consumer, which it has never had. Only the readings that wrap a
    # NUMBER need it; the rest are whole phrases the substring table can swap.
    #
    # Keyed explicitly rather than zipped against `factors`: a parallel list
    # has to be kept in the same order by hand, and when it drifts it does not
    # break — it silently hangs one row's English on another row.
    notes_en = {k: r["note_en"] for k, r in
                (("oi", oi), ("taker", taker), ("cvd", cvd_r),
                 ("structure", struct), ("funding", fr), ("ls", ls),
                 ("whale", whale), ("rs", rs))
                if isinstance(r, dict) and r.get("note_en")}

    longs = sum(1 for f in factors if f["read"] == LONG)
    shorts = sum(1 for f in factors if f["read"] == SHORT)
    lean = ("偏多" if longs > shorts else
            "偏空" if shorts > longs else "中性")
    # BOTH LANGUAGES, from here. 偏多/偏空/中性 are two CJK characters each, and
    # the phrase table only substitutes a short phrase when it IS the whole
    # text node — inside 「綜合傾向 · 偏空」 it never matches, so the banner read
    # "Composite lean · 偏空" for every English reader. Sending the pair is the
    # fix that does not require whitelisting a two-character word for global
    # substring replacement across every page.
    lean_en = ("bullish" if longs > shorts else
               "bearish" if shorts > longs else "neutral")

    # HOW LOPSIDED, as its own field. The page painted a full green banner for
    # 4-vs-3 and an identical one for 7-vs-0, because the only thing it read
    # was which count was larger — so a one-vote margin looked exactly like a
    # near-unanimous one. The tier says which of those it is, and the WORD
    # comes from here rather than the browser for the same reason every other
    # verdict on this project does.
    #
    # Still a count and still not a score. "六個因子同向" is a fact about the
    # eight readings above it; it is not a probability and nothing here has
    # ever been scored against forward returns.
    # The TIER is a judgement and lives here. The SENTENCE beside it is built
    # in the browser, because it is nothing but these counts restated — the
    # same category as 「信賴區間含 0」, which the evidence-language tests
    # explicitly allow a renderer to say. Composing it here would mean a third
    # Chinese-only string the phrase table has to reach into with a number in
    # the middle of it.
    margin = abs(longs - shorts)
    if margin <= 1:
        lean_tier = "split"
    elif max(longs, shorts) >= 5 and min(longs, shorts) <= 1:
        lean_tier = "strong"
    else:
        lean_tier = "lean"

    # A SPLIT DOES NOT GET TO NAME A SIDE. The tier was added to stop 4-vs-3
    # painting the same banner as 7-vs-0, but the WORD kept saying "偏空"
    # whichever way a one-vote margin fell — so the headline read
    # 「綜合傾向 · 偏空」 directly above its own explanation, 「因子分歧，差距
    # 1 票 —— 不算方向」. The banner and the sentence under it contradicted
    # each other, and the banner is the half people read.
    if lean_tier == "split":
        lean, lean_en = "方向不明", "no clear direction"

    return {
        "ok": True, "symbol": sym, "base": base, "price": price,
        "chg_24h": chg24,
        "turnover": float(tick.get("quoteVolume") or 0),
        # BINANCE ONLY, and labelled that way on the page. The panel this was
        # modelled on shows a CoinGlass AGGREGATE across every venue, so its
        # OI/市值 of 20.2% and this one's 3.6% are not a discrepancy — they are
        # different measurements. Presenting a single-venue number under an
        # aggregate's name would be the more comfortable lie.
        "oi_usd": oi_val[-1] if oi_val else None,
        "oi_venue": "Binance 永續",
        # Present ONLY when the radar has actually flagged this coin. {} means
        # "no OI episode on record", which the page renders as nothing at all —
        # never as a zeroed-out event card.
        "oi_event": oi_event(sym, price),
        "mcap": mcap, "oi_share": oi_share,
        "funding": fr["value"], "funding_median": fr.get("median"),
        "factors": factors,
        "peers": peer_panel,
        "factor_count": len(factors),
        "long_count": longs, "short_count": shorts,
        "neutral_count": len(factors) - longs - shorts,
        "notes_en": notes_en,
        "lean": lean, "lean_en": lean_en,
        "lean_tier": lean_tier, "lean_margin": margin,
        "regime": regime["regime"],
        # Quality flags do NOT vote — they say whether the conditions the
        # engines were measured under hold right now.
        "quality": [
            {"key": "volatility", "label": "波動 · 1h ATR / 價格", **vol},
            {"key": "volume", "label": "量能 · 最近一小時 vs 24h", **volume},
        ],
        "premium_gate": gate,
        "spark": [float(c[4]) for c in k15[-48:]],
        "levels": (lv := levels(base, kd, price)),
        "strategies": _strategies(k15, base, lv),
        "ts": time.time(),
    }


# The two coins S9's backtest can be believed on — see strategy9.py. Every
# other coin gets the same levels labelled as reference: on the point-in-time
# universe this breakout LOST money (labs/search_20260927_pit.py).
S9_COINS = ("BTC", "ETH")


def _s9_engine_state(base: str) -> dict:
    """The S9 ENGINE's own reading for BTC/ETH (Bybit bars), so the coin page
    and the dashboard strip can never disagree about what the rule holds."""
    try:
        import json as _j

        import watch_setups
        with open(watch_setups.S9_STATE, encoding="utf-8") as f:
            for r in (_j.load(f) or {}).get("readings") or []:
                if r.get("base") == base:
                    return r
    except Exception:  # noqa: BLE001 — no sweep yet: fall back to Binance bars
        pass
    return {}


def _s7_engine_state(base: str) -> dict:
    """The S7 sweep's own reading (Bybit bars) when the coin is in its
    universe — the same band the dashboard's watchlist shows."""
    try:
        import json as _j

        import watch_setups
        with open(watch_setups.STATE, encoding="utf-8") as f:
            for r in (_j.load(f) or {}).get("readings") or []:
                if r.get("base") == base and r.get("fire_below") is not None:
                    return r
    except Exception:  # noqa: BLE001
        pass
    return {}


def levels(base: str, kd: list, price: float = None, now_ms: int = None) -> dict:
    """📐 Where the coin sits against the rules that have evidence, on DAILY
    bars: the 200-day trend, S9's 55/20 breakout channel, S7's RSI(2) band,
    and a volatility-based size. {} when the history is too short to say.

    Honest labels travel with every block: S9 is validated on BTC/ETH only,
    and S7's headline was measured on a survivor list (point-in-time it is
    +1.27%/trade with an interval containing zero)."""
    import strategy7 as S7
    import strategy9 as S9
    now_ms = now_ms or int(time.time() * 1000)
    daily = []
    for r in kd or []:
        try:
            if int(r[6]) < now_ms:                      # completed days only
                daily.append([int(r[0]), float(r[1]), float(r[2]), float(r[3]),
                              float(r[4]), float(r[5])])
        except Exception:  # noqa: BLE001
            continue
    if len(daily) < S9.MIN_BARS:
        return {"bars": len(daily), "short": True}
    closes = [r[4] for r in daily]
    px = float(price or closes[-1])
    out = {"bars": len(daily), "px": px}
    if len(closes) >= 200:
        s200 = sum(closes[-200:]) / 200
        out["trend"] = {"sma200": s200, "above_pct": round((px / s200 - 1) * 100, 2)}
    # S9 breakout — the engine's own state for BTC/ETH, else Binance bars
    eng = _s9_engine_state(base) if base in S9_COINS else {}
    r9 = eng or S9.reading(daily)
    if r9:
        st = r9.get("state") or {}
        on = bool(st.get("long"))
        sc = st.get("signal_close")
        out["breakout"] = {
            "validated": base in S9_COINS, "source": "engine" if eng else "binance",
            "long": on, "since_ts": st.get("since_ts"), "signal_close": sc,
            "high_in": r9.get("high_in"), "low_out": r9.get("low_out"),
            "to_entry_pct": round((r9["high_in"] / px - 1) * 100, 2) if r9.get("high_in") else None,
            "to_exit_pct": round((r9["low_out"] / px - 1) * 100, 2) if r9.get("low_out") else None,
            "pnl_pct": round((px / sc - 1) * 100, 2) if on and sc else None,
            "size": r9.get("size"), "vol": r9.get("vol"),
            "n_in": S9.N_IN, "n_out": S9.N_OUT}
    # S7 band
    eng7 = _s7_engine_state(base)
    if eng7 or len(daily) >= S7.MIN_BARS:
        # the ENGINE's band when S7 tracks this coin (one source of truth with
        # the dashboard), else the same algebra on Binance's daily bars
        r7 = eng7 or S7.reading(daily)
        if eng7:
            closes = closes[:-1] + [float(eng7.get("close") or closes[-1])]
        fb, fl = r7.get("fire_below"), r7.get("floor")
        rsi_now = (S7.live_rsi(closes[-1], r7["au"], r7["ad"], px)
                   if r7.get("au") is not None else None)
        sma_now = (fl * (S7.SMA_TREND - 1) + px) / S7.SMA_TREND if fl else None
        out["dip"] = {
            "rsi2": round(rsi_now, 1) if rsi_now is not None else r7.get("rsi"),
            "trend": bool(sma_now and px > sma_now),
            "reachable": bool(r7.get("reachable")), "fire_below": fb, "floor": fl,
            "in_band": bool(fb and fl and fl < px < fb),
            "need_pct": (round((fb / px - 1) * 100, 2) if fb and px >= fb else 0.0)
            if r7.get("reachable") else None,
            "path": r7.get("path") or [], "source": "engine" if eng7 else "binance"}
    else:
        out["dip"] = {"too_young": True, "need_bars": S7.MIN_BARS}
    return out


def _strategies(k15: list, base: str = "", lv: dict = None) -> list:
    """What this repo's rules say about the symbol right now, BEST EVIDENCE
    FIRST, each with its honest status. S2 used to lead with a green arrow at
    89/100 — a rule measured NET NEGATIVE — while the two rules with real
    evidence were not on the page at all."""
    out = []
    lv = lv or {}
    bo = lv.get("breakout")
    if bo:
        on = bo.get("long")
        if bo.get("validated"):
            out.append({"name": "S9 趨勢突破", "value":
                        (f"持有中 {bo['pnl_pct']:+.1f}%" if on and bo.get("pnl_pct") is not None
                         else "持有中" if on else "空手"),
                        "read": LONG if on else NEUTRAL,
                        "note": "唯一通過無後見之明測試的規則：BTC/ETH 2018–2026 年化 +36%、"
                                "最大回撤 −37%（現貨 1x）· 紙上追蹤中"})
        else:
            out.append({"name": "S9 突破通道（僅參考）", "value":
                        "在通道上方" if on else "未突破",
                        "read": NEUTRAL,
                        "note": "這條規則只在 BTC/ETH 驗證過；放到其他幣做無後見之明測試是虧的"
                                "（5 檔組合年化 −15%）"})
    dp = lv.get("dip") or {}
    if dp and not dp.get("too_young"):
        val = ("觸發區內" if dp.get("in_band") else
               f"還差 {dp['need_pct']:+.1f}%" if dp.get("need_pct") is not None else
               "今天不會觸發" if dp.get("trend") else "跌破趨勢")
        out.append({"name": "S7 大幣波段", "value": val,
                    "read": LONG if dp.get("in_band") else NEUTRAL,
                    "note": "今日前 40 大回測 +3.1%/筆，但改用當時的前 40 大只剩 +1.27%，"
                            "區間含 0 —— 紙上"})
    try:
        m = S2.compute_signal(k15)
        score = m.get("score")
        lean = ("偏多" if (score or 50) >= 60 else "偏空" if (score or 50) <= 40 else "中性")
        out.append({"name": "S2 儀表", "value":
                    f"{score:.0f}/100 · {lean}" if score is not None else "—",
                    # Drawn as a dot, never an arrow: the meter measured NET
                    # NEGATIVE, and an arrow on this card reads as a call.
                    "read": NEUTRAL,
                    "note": "實測扣成本後為負（毛利 +0.164 ATR < 成本 0.772 ATR）—— 只當參考"})
    except Exception:  # noqa: BLE001
        pass
    try:
        import breakout_flip as B
        sig = B.detect(k15[:-1])
        out.append({"name": "壓力翻支撐", "value": "成立" if sig else "無",
                    "read": LONG if sig else NEUTRAL,
                    "note": f"回測 {B.MEASURED['n']} 筆，信賴區間仍含 0 —— 未驗證"})
    except Exception:  # noqa: BLE001
        pass
    # S4's five gates on Binance candles: the open-interest gate needs Bybit's
    # OI history, which this page does not fetch, so "front four passed" is
    # the most it can honestly say. Every rejection is named, like the scan.
    try:
        import strategy4 as S4
        res = S4.evaluate_sides(k15[:-1]) or {}
        side = res.get("side")
        if res.get("pass"):
            out.append({"name": "S4 五道關卡", "value": "通過 · " + ("做多" if side == "long" else "做空"),
                        "read": LONG if side == "long" else SHORT,
                        "note": "流動性→三角→EMA200 斜率→結構位→背離 全過；紀錄自 2026-08-19 重新累積，尚無把握"})
        else:
            out.append({"name": "S4 五道關卡", "value": "卡在 · " + s4_reason_zh(res.get("reason")),
                        "read": NEUTRAL,
                        "note": "五道關卡由便宜到昂貴依序檢查，第一道沒過的就是答案（未平倉那關需 Bybit 資料，此處未查）"})
    except Exception:  # noqa: BLE001
        pass
    return out


DISCLAIMER = ("⚠️ 這頁是「現在的條件」，不是預測。每個因子都是實際量到的數字，"
              "但把它們加權成一個分數等於宣稱知道哪個因子比較重要 —— "
              "本專案沒有量過，所以這裡只數「幾項偏多、幾項偏空」。"
              "前三項（大盤趨勢、時框一致、ADX）和品質旗標是本專案量過確實有差的條件；"
              "其餘是慣例讀法。本專案量過 48 組高勝率設定有 46 組在賠錢。")

_universe: tuple = (0.0, [])
UNIVERSE_TTL = 600


def universe(now: float = None) -> list:
    """Every liquid USDT perp ticker, cached — the search box's corpus.

    Lives here rather than in app.py so the web layer needs no HTTP client of
    its own; the first version reached for `requests` in app.py, which does not
    import it, and the search box silently returned nothing.
    """
    global _universe
    now = now if now is not None else time.time()
    if _universe[1] and now - _universe[0] < UNIVERSE_TTL:
        return _universe[1]
    rows = _get("/fapi/v1/ticker/24hr")
    syms = sorted(r["symbol"] for r in rows
                  if r["symbol"].endswith("USDT")
                  and float(r.get("quoteVolume") or 0) > 1e6)
    _universe = (now, syms)
    return syms



# ── the default view ─────────────────────────────────────────────────────────
# Opening /coin to an empty search box wastes the page: the interesting coins
# right now are the ones the OI radar just flagged, and BTC/ETH are the two
# everything else is read against. Both are already on disk or one bulk call
# away, so the default costs ~1 request rather than 7 per coin.
PINNED = ("BTCUSDT", "ETHUSDT")
DEFAULT_MAX = int(os.getenv("COIN_DEFAULT_MAX", "10"))


def default_symbols(limit: int = DEFAULT_MAX) -> list:
    """BTC and ETH first, then the most recent OI anomalies, newest first.

    Deduped by symbol: crowd_radar records every fresh alert, so a coin that
    keeps building appears several times (EDEN was in there three times) and an
    undeduped list would be one coin wearing three rows.
    """
    out = list(PINNED)
    seen = set(out)
    try:
        import crowd_radar as C
        rows = sorted(C.web_view(limit=60).get("recent") or [],
                      key=lambda r: -(r.get("ts") or 0))
        for r in rows:
            s = r.get("symbol")
            if s and s not in seen:
                seen.add(s)
                out.append(s)
    except Exception as exc:  # noqa: BLE001 — an empty radar still leaves BTC/ETH
        print(f"[coin] default list: {exc}")
    return out[:limit]


def oi_event(sym: str, price: float = None, store: dict = None) -> dict:
    """The OI radar's own record for this coin, or {} when it never flagged it.

    The eight-factor panel already reports OI as "+5.67% (1h)" — a rate with no
    moment attached. What it could not answer is the question anyone looking at
    a flagged coin actually asks: WHEN did this build start, what did the coin
    cost then, and what has it done since. Those three live in the radar's
    episode row and were simply never carried to /coin.

    `first_px` is the anchor and it is the EARLIEST RECORDED price in the run,
    with `first_px_ts` travelling beside it — an anchor price and the time it
    was taken describe one moment, and reporting them as two would measure the
    move from a price captured hours after the timestamp printed next to it.
    A run with no recorded price returns since_pct None, never 0.0: a missing
    anchor is not a flat move.
    """
    try:
        import crowd_radar as C
        rows = (store or C.load()).get("recent") or []
        ep = next((r for r in C.episodes(rows) if r.get("symbol") == sym), None)
    except Exception as exc:  # noqa: BLE001 — a radar fault never breaks /coin
        print(f"[coin] oi_event {sym}: {str(exc)[:60]}")
        return {}
    if not ep:
        return {}
    first_px = ep.get("first_px")
    since = (_pct(price, first_px)
             if (price and first_px) else None)
    state = ep.get("state")
    return {
        "state": state,
        # There is no BULLISH constant — shorts piling in and longs being
        # carried out are both bearish and arrive as OPPOSITE signs of OI, so
        # the radar only names the bearish set. Anything not in it that is a
        # real state is the upside; an unknown state stays None rather than
        # defaulting to 長, which would put a direction on a reading that
        # has none.
        "side": None if state not in (C.LONGS_OPENING, C.SHORTS_OPENING,
                                      C.LONGS_CLOSING, C.SHORTS_CLOSING)
        else ("short" if state in C.BEARISH else "long"),
        "oi_pct": ep.get("oi_pct"),
        "px_pct": ep.get("px_pct"),
        "pctile": ep.get("pctile"),
        "notional": ep.get("notional"),
        "tier": ep.get("tier"),
        "massive": bool(ep.get("massive")),
        "spans": ep.get("spans") or {},
        "span_h": ep.get("span_h"),
        # the moment, and the price at that moment
        "first_ts": ep.get("first_ts"),
        "first_px": first_px,
        "first_px_ts": ep.get("first_px_ts"),
        "last_ts": ep.get("ts"),
        "hits": ep.get("hits"),
        "since_pct": since,
    }


def _oi_brief(sym: str) -> dict:
    """A cheap OI read for a coin the radar has not flagged (BTC/ETH usually).
    One call; failure just means the row shows price only."""
    try:
        import crowd_radar as C
        oi, px = C.oi_history(sym, period="15m", limit=120)
        if len(oi) < C.SPAN_BARS + 2:
            return {}
        a = C.assess(oi, px)
        return {"oi_pct": a.get("oi_pct"), "pctile": a.get("pctile"),
                "state": a.get("state")}
    except Exception:  # noqa: BLE001
        return {}


def overview(limit: int = DEFAULT_MAX, now: float = None) -> dict:
    """Compact rows for the default view — NOT the full eight-factor analysis.

    Deliberately cheap: one bulk ticker call for every price, the radar's own
    stored numbers for the flagged coins, and one extra call each for the
    pinned two. Running analyse() across ten coins would be ~70 requests and a
    page that takes half a minute to open.
    """
    now = now if now is not None else time.time()
    syms = default_symbols(limit)
    try:
        tick = {t["symbol"]: t for t in _get("/fapi/v1/ticker/24hr")}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"抓行情失敗：{str(exc)[:90]}", "rows": []}

    flagged = {}
    try:
        import crowd_radar as C
        for r in sorted(C.web_view(limit=60).get("recent") or [],
                        key=lambda x: x.get("ts") or 0):
            flagged[r["symbol"]] = r          # later rows win = most recent
    except Exception:  # noqa: BLE001
        pass

    rows = []
    for s in syms:
        t = tick.get(s)
        if not t:
            continue
        row = {"symbol": s, "base": s[:-4],
               "price": float(t["lastPrice"]),
               "chg_24h": float(t["priceChangePercent"]),
               "turnover": float(t.get("quoteVolume") or 0),
               "pinned": s in PINNED}
        f = flagged.get(s)
        if f:
            row.update({"oi_pct": f.get("oi_pct"), "pctile": f.get("pctile"),
                        "state": f.get("state"), "tier": f.get("tier"),
                        "notional": f.get("notional"), "flagged_ts": f.get("ts"),
                        "flagged": True})
        elif s in PINNED:
            row.update({**_oi_brief(s), "flagged": False})
        rows.append(row)
    return {"ok": True, "rows": rows, "ts": now,
            "read_zh": __import__("crowd_radar").READ_ZH}
