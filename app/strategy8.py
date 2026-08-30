"""
📓 S8 三線動能 — the owner's KD / RSI / MACD notebook, run forward as PAPER.

⚠️ THIS RULE MEASURED NEGATIVE. It is recorded, not traded, and the page says
so. Read labs/s8_lab.py for the full workings; the short version:

    US equities, 99 names, 10 years
        buy EVERY bar, same hold      n=42947   mean +0.445%   median -0.338%
        this rule                     n=17570   mean +0.341%   median -0.540%
        edge over doing nothing                 mean -0.104%   median -0.202%

    Crypto perps, 30 names, ~4 years
        buy EVERY bar                 n= 3843   mean +0.234%   median -1.995%
        this rule                     n=  761   mean +2.098%   median -1.973%
        edge over doing nothing                 mean +1.864%   median +0.022%

SO WHY RUN IT AT ALL. Because a backtest is a hypothesis and the forward
record is the only thing that can settle it, and because the crypto column is
the one place the rule beat the null — on a 35% win rate, a negative median
and a single bull regime, which is exactly the shape that needs live evidence
rather than more searching. Recording costs nothing. Believing the backtest
without recording is how a rule gets re-tested from scratch in six months.

WHAT WOULD CHANGE THE VERDICT: a positive MEDIAN over a meaningful sample.
The mean can be dragged positive by two lucky trades; the median cannot.

THE RULES, exactly as the notebook writes them:
    ① KD   不看高低點，只看鈍化 — 低檔鈍化 (K<20 持續) 不急著接
                                 高檔鈍化 (K>80 持續) 不急著賣
    ② RSI  不看 70/30，只看 50 — 50 以上且往上才做多
    ③ MACD 先看柱狀體，不等交叉 — 柱狀體放大／負值往正值靠近 = 進場
                                  柱狀體縮短 = 動能減弱，出場

Entry fills at the NEXT daily close, never the signal bar. Numbers here are
mirrored in labs/s8_lab.py and tests/test_strategy8.py compares the two on
random data — this repo has twice shipped an indicator that had drifted from
the source it was mirroring.
"""
import os

RSI_LEN = int(os.getenv("S8_RSI_LEN", "14"))
RSI_FLOOR = float(os.getenv("S8_RSI_FLOOR", "50"))
KD_LEN = int(os.getenv("S8_KD_LEN", "9"))
KD_SMOOTH = int(os.getenv("S8_KD_SMOOTH", "3"))
DULL_BARS = int(os.getenv("S8_DULL_BARS", "3"))     # 鈍化 = a RUN, not one bar
DULL_HIGH = float(os.getenv("S8_DULL_HIGH", "80"))
DULL_LOW = float(os.getenv("S8_DULL_LOW", "20"))
SHRINK_BARS = int(os.getenv("S8_SHRINK_BARS", "2"))
SMA_TREND = int(os.getenv("S8_SMA_TREND", "200"))
MAX_HOLD_DAYS = int(os.getenv("S8_MAX_HOLD_DAYS", "20"))
TIMEFRAME = "1d"
# Derived from the longest lookback, never a literal: a warm-up raised in one
# module and left stale in the fetch is how S2 fired nothing for three days.
MIN_BARS = SMA_TREND + 60


def sma(vals: list, n: int):
    if len(vals) < n:
        return None
    return sum(float(v) for v in vals[-n:]) / n


def _rma(vals: list, n: int) -> list:
    """Wilder smoothing, seeded at the first sample — the lab's _rma."""
    if not vals:
        return []
    a = 1.0 / n
    out = [float(vals[0])]
    for v in vals[1:]:
        out.append(a * float(v) + (1 - a) * out[-1])
    return out


def _ema(vals: list, n: int) -> list:
    if not vals:
        return []
    a = 2.0 / (n + 1)
    out = [float(vals[0])]
    for v in vals[1:]:
        out.append(a * float(v) + (1 - a) * out[-1])
    return out


def rsi_series(closes: list, n: int = RSI_LEN) -> list:
    """Wilder RSI over the whole series. The first delta is 0, matching
    np.diff(c, prepend=c[0]) in the lab."""
    if not closes:
        return []
    d = [0.0] + [float(closes[i]) - float(closes[i - 1])
                 for i in range(1, len(closes))]
    up = _rma([max(x, 0.0) for x in d], n)
    dn = _rma([max(-x, 0.0) for x in d], n)
    return [100 - 100 / (1 + u / (v if v else 1e-12)) for u, v in zip(up, dn, strict=True)]


def macd_hist_series(closes: list, fast=12, slow=26, sig=9) -> list:
    ef, es = _ema(closes, fast), _ema(closes, slow)
    line = [a - b for a, b in zip(ef, es, strict=True)]
    return [a - b for a, b in zip(line, _ema(line, sig), strict=True)]


def kd_series(highs: list, lows: list, closes: list, n: int = KD_LEN,
              smooth: int = KD_SMOOTH) -> list:
    """Taiwan-convention KD (9,3,3): RSV smoothed twice by a 1/3 RMA.

    Not the textbook %K. Every 台股 platform draws this form, and the notebook
    was written against what those platforms draw — a KD that disagrees with
    the chart the rule came from is a different rule.
    """
    k_in = []
    for i in range(len(closes)):
        lo = min(float(x) for x in lows[max(0, i - n + 1):i + 1])
        hi = max(float(x) for x in highs[max(0, i - n + 1):i + 1])
        rng = (hi - lo) or 1e-12
        k_in.append((float(closes[i]) - lo) / rng * 100)
    return _rma(k_in, smooth)


def dull(k: list, bars: int = DULL_BARS, high: bool = True) -> bool:
    """鈍化 — `bars` CONSECUTIVE readings past the threshold, ending now.

    A run, not a level. One bar poking over 80 is 'KD is high today', which is
    the reading the notebook explicitly tells you not to trade on.
    """
    if len(k) < bars:
        return False
    tail = k[-bars:]
    return all(x > DULL_HIGH for x in tail) if high \
        else all(x < DULL_LOW for x in tail)


def signal(daily: list) -> dict:
    """Read the LAST COMPLETED daily bar. → {} when it does not qualify.

    `daily` is [ts, o, h, l, c, v] oldest-first, COMPLETED days only — the
    caller drops today's forming bar. Evaluating an unclosed bar is how the
    paper tracker booked zero trades in a week.
    """
    if len(daily or []) < MIN_BARS:
        return {}
    closes = [float(r[4]) for r in daily]
    highs = [float(r[2]) for r in daily]
    lows = [float(r[3]) for r in daily]

    trend = sma(closes, SMA_TREND)
    if trend is None or closes[-1] <= trend:
        return {}                                    # 順勢 only

    r = rsi_series(closes)
    if len(r) < 2 or r[-1] <= RSI_FLOOR or r[-1] <= r[-2]:
        return {}                                    # 50 以上「且往上」

    hist = macd_hist_series(closes)
    if len(hist) < 2 or hist[-1] <= hist[-2]:
        return {}                                    # 柱狀體放大／靠近正值

    k = kd_series(highs, lows, closes)
    if dull(k, high=False):
        return {}                                    # 低檔鈍化不急接

    return {"side": "long", "close": closes[-1],
            "rsi": round(r[-1], 2), "k": round(k[-1], 2),
            "hist": round(hist[-1], 6),
            "sma_trend": trend,
            "above_pct": round((closes[-1] - trend) / trend * 100, 2),
            "ts": int(daily[-1][0]), "max_hold_days": MAX_HOLD_DAYS}


def should_exit(daily: list, held_days: int) -> str:
    """'' to hold, else the reason. The same exits the lab measured.

    ORDER MATTERS. 高檔鈍化不急賣 is checked FIRST and overrides the momentum
    exit — that is the notebook's rule, and reversing the two turns a hold
    into a sale on exactly the bars the note is about.
    """
    if held_days >= MAX_HOLD_DAYS:
        return f"滿 {MAX_HOLD_DAYS} 天"
    closes = [float(r[4]) for r in (daily or [])]
    highs = [float(r[2]) for r in (daily or [])]
    lows = [float(r[3]) for r in (daily or [])]
    if len(closes) < SHRINK_BARS + 2:
        return ""

    if dull(kd_series(highs, lows, closes), high=True):
        return ""                                    # 高檔鈍化不急賣

    hist = macd_hist_series(closes)
    if len(hist) > SHRINK_BARS and all(
            hist[-i] < hist[-i - 1] for i in range(1, SHRINK_BARS + 1)):
        return f"柱狀體連 {SHRINK_BARS} 根縮短"        # 動能減弱

    r = rsi_series(closes)
    if r and r[-1] < RSI_FLOOR:
        return f"RSI 跌破 {RSI_FLOOR:.0f}"            # 趨勢破壞
    return ""
