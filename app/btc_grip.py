"""🧲 BTC 牽引力 — is today a day when everything IS BTC, or a day when the
alts do their own thing?

MEASURED FIRST, on 1,458 completed UTC days across 82 alt perps
(2022-09-23 → 2026-09-19, four years, the same universe filter the live
scanners use so no stock perp's weekend leaks in). Two claims were tested.

── CLAIM 1 · "Friday to Sunday the majors go quiet and alts move a lot" ──────
Half right, and the half that is right is sharper than the claim:

  it is SATURDAY, not Friday-to-Sunday.  Friday behaves like a weekday
  (BTC 1.30% vs 1.36-1.50 Mon-Thu) and Sunday is close behind it (1.00%).

  · BTC's median daily move is 0.44% on Saturday against 1.42% Mon-Thu — it
    goes roughly three times quieter.
  · The alts go quieter TOO (1.63% vs 2.50%), so they do not move "a lot" in
    absolute terms. What rises is the RATIO: 3.44× BTC on Saturday against
    1.7-2.0× on weekdays.
  · The part that is properly true: BTC's grip loosens. Correlation between
    BTC and the alts falls to 0.398 on Saturday from 0.54-0.60 the rest of
    the week — R² 0.16 vs 0.32, so BTC explains HALF as much of an alt's move.
    Day-clustered 95% intervals do not overlap: Sat [0.302, 0.481] against
    Mon-Fri [0.542, 0.605].
  · Stable in every year measured: Saturday's correlation is 0.45 / 0.46 /
    0.39 / 0.38 / 0.44 for 2022-2026 — the tightest band of any weekday, and
    below every other day's yearly floor in four years of five.

── CLAIM 2 · "when BTC grows it brings the alts with it" ─────────────────────
TRUE ON THE SAME BAR, and strongly. Correlation +0.553, beta 1.29, and the
alt moves the same way as BTC on 74.7% of the 92,885 alt-days measured. When
BTC gains more than 2%, 87.3% of alts are green and the median alt is +3.51%;
when BTC drops more than 2%, only 10.5% are green.

WORTH NOTHING AS A FORECAST. Push it one bar forward and the whole thing
evaporates — every bucket's day-clustered interval contains zero:

    BTC > +2% today  → alt tomorrow  +0.29%   95% CI [-0.28, +0.84]
    BTC < -2% today  → alt tomorrow  +0.31%   95% CI [-0.34, +0.94]
    BTC flat today   → alt tomorrow  -0.14%   95% CI [-0.52, +0.24]

Note the shape of that: BOTH extremes are positive and neither is significant,
which is drift plus mean-reversion, not direction. By the time BTC is visibly
up, the alt has already moved — that is what a same-bar correlation of 0.55
means. The per-alt-day sample looks enormous (14,616 for the first row) but
every alt on one date shares that date's market move, so the honest unit is
the DAY: ~260 of them, and the interval says so.

── AND AS A STRATEGY FILTER, NEITHER HELPS ──────────────────────────────────
Tested against S7 大幣波段, because it is the one rule here with a positive
out-of-sample record and a factor that cannot improve the best rule will not
rescue the others. 494 replayed trades, 2023-05-11 → 2026-09-15, entries at
the next open, costs charged, signal() and should_exit() IMPORTED rather than
reimplemented:

    baseline, no filter          +2.38%/trade   CI [+0.66, +3.91]
    only when BTC > 200d SMA     +2.39%         kept − dropped:  +0.06%
    only on Mon-Fri              +2.14%         kept − dropped:  -1.14%

The 200-day filter moves the result by six hundredths of a percent, and
dropping weekend signals makes it WORSE. So this module ships as a READING and
never as a vote: nothing here gates, ranks or scores a signal.

── WHAT IT IS ACTUALLY FOR ──────────────────────────────────────────────────
Two things the site could not say before, both of which make existing numbers
more precise rather than adding a new claim:

  1. A move means different things on different days. 2% on a Saturday, when
     BTC's own median is 0.44%, is a far bigger event than 2% on a Wednesday.
  2. When the grip is tight, a board showing eight signals is not showing
     eight bets. At 87% same-direction they are one bet on BTC wearing eight
     names — which is the thing a list of independent-looking rows hides.
"""
import os
import time
from datetime import datetime, timezone

# BTC's own move has to be big enough for "moving with BTC" to mean anything.
# Below this the sign of a 0.03% drift is noise, and a share computed against
# it would be a precise-looking number about nothing. Same reasoning, and the
# same default, as btc_context.FLAT_PCT.
FLAT_PCT = float(os.getenv("GRIP_FLAT_PCT", "0.15"))

# Majors are excluded from "the alts" exactly as they were in the study.
MAJORS = ("BTC", "ETH")

# Fewest alts that can carry a share. Below this the percentage swings on one
# coin and the reading is reported as unavailable rather than rounded.
MIN_ALTS = int(os.getenv("GRIP_MIN_ALTS", "25"))

WD_ZH = ("週一", "週二", "週三", "週四", "週五", "週六", "週日")
WD_EN = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

# ── the measured baseline ────────────────────────────────────────────────────
# Per UTC weekday, from the study in the docstring. `share` is the median
# fraction of alts closing the same way as BTC; p25/p75 are that day's own
# quartiles, which is what a live reading is placed against — comparing
# today's Saturday to a Monday-shaped average is how a normal Saturday gets
# reported as unusual every single week.
MEASURED = {
    "n_days": 1458, "n_alts": 82, "window": "2022-09-23 → 2026-09-19",
    "same_bar": {"corr": 0.553, "beta": 1.29, "same_dir": 0.747,
                 "n_alt_days": 92885},
    # The next-bar test. Kept in the payload so the card can state the null
    # rather than merely omitting it.
    "next_bar": [
        {"when": "BTC > +2%", "mean": 0.2866, "ci": [-0.2845, 0.8401]},
        {"when": "BTC < -2%", "mean": 0.3088, "ci": [-0.3401, 0.9383]},
        {"when": "BTC flat", "mean": -0.1368, "ci": [-0.5156, 0.2406]},
    ],
    "s7_filter": {"base": 2.38, "base_ci": [0.66, 3.91],
                  "btc_sma200": 0.06, "weekday_only": -1.14, "n": 494},
    "weekday": {
        0: {"btc_abs": 1.39, "alt_abs": 2.50, "ratio": 1.86, "corr": 0.559,
            "share": 0.854, "p25": 0.634, "p75": 0.938, "n_days": 208},
        1: {"btc_abs": 1.45, "alt_abs": 2.34, "ratio": 1.69, "corr": 0.535,
            "share": 0.828, "p25": 0.649, "p75": 0.939, "n_days": 208},
        2: {"btc_abs": 1.50, "alt_abs": 2.69, "ratio": 1.86, "corr": 0.563,
            "share": 0.859, "p25": 0.716, "p75": 0.949, "n_days": 208},
        3: {"btc_abs": 1.36, "alt_abs": 2.49, "ratio": 1.78, "corr": 0.599,
            "share": 0.851, "p25": 0.658, "p75": 0.930, "n_days": 208},
        4: {"btc_abs": 1.30, "alt_abs": 2.42, "ratio": 1.99, "corr": 0.600,
            "share": 0.845, "p25": 0.638, "p75": 0.947, "n_days": 209},
        5: {"btc_abs": 0.44, "alt_abs": 1.63, "ratio": 3.44, "corr": 0.398,
            "share": 0.704, "p25": 0.490, "p75": 0.882, "n_days": 209},
        6: {"btc_abs": 1.00, "alt_abs": 2.06, "ratio": 2.26, "corr": 0.583,
            "share": 0.847, "p25": 0.657, "p75": 0.936, "n_days": 208},
    },
}

# The day the study says is different, so the card can name it without a
# magic number sitting in a template.
QUIET_WD = 5


def weekday(now=None) -> int:
    """UTC weekday, because the baseline is built on UTC daily closes.

    NOT 台北 time, even though every other date on this site is. A UTC day is
    the unit the exchange closes its daily candle on and therefore the unit the
    measurement used; reading a 台北 Sunday against a UTC Sunday baseline would
    be off by eight hours at the exact boundary the effect lives on.
    """
    now = now or datetime.now(timezone.utc)
    return now.astimezone(timezone.utc).weekday()


def baseline(wd: int = None, now=None) -> dict:
    return MEASURED["weekday"][weekday(now) if wd is None else wd]


def read(rows: list, now=None, skip: set = None) -> dict:
    """Today's coupling, from the ticker rows the dashboard already holds.

    `rows` is market_intel.binance_tickers()'s shape: base / change_pct /
    volume_usdt. NO exchange call of its own — this runs inside a page load.

    `skip` is the set of bases to leave out: stock perps and stablecoins. A
    stock perp genuinely IS decoupled from BTC at the weekend, for a reason
    that has nothing to do with crypto, and a stablecoin's ±0.02% drift has a
    sign but not a direction. Both would push the share toward 50% and make
    every day look like a Saturday.
    """
    wd = weekday(now)
    base = MEASURED["weekday"][wd]
    out = {"wd": wd, "wd_zh": WD_ZH[wd], "wd_en": WD_EN[wd], "base": base,
           "btc_pct": None, "share": None, "alt_abs": None, "ratio": None,
           "n": 0, "state": "unknown", "quiet_day": wd == QUIET_WD}

    skip = skip or set()
    btc = None
    alts = []
    for r in (rows or []):
        b = (r.get("base") or "").upper()
        p = r.get("change_pct")
        # An absent reading is not a flat one. A coin the feed could not price
        # must not be counted as "did not move with BTC".
        if not b or not isinstance(p, (int, float)):
            continue
        if b == "BTC":
            btc = float(p)
        elif b not in MAJORS and b not in skip:
            alts.append(float(p))

    if btc is None or len(alts) < MIN_ALTS:
        out["why_zh"] = "報價不足，今天算不出來"
        out["why_en"] = "not enough quotes to compute this today"
        return out

    out["btc_pct"] = round(btc, 2)
    out["n"] = len(alts)
    out["alt_abs"] = round(_median([abs(x) for x in alts]), 2)

    if abs(btc) < FLAT_PCT:
        # BTC has not moved enough for "moving with BTC" to mean anything.
        # Reported as its own state rather than as a number near 50%, which
        # would read as "half the market disagrees with BTC" when in truth
        # there is nothing to agree or disagree with.
        out["state"] = "btc_flat"
        out["why_zh"] = f"BTC 幾乎沒動（{btc:+.2f}%），沒有方向可以跟"
        out["why_en"] = (f"BTC has barely moved ({btc:+.2f}%) — there is no "
                         f"direction to follow")
        return out

    out["share"] = round(sum(1 for x in alts if (x > 0) == (btc > 0))
                         / len(alts), 3)
    out["ratio"] = round(out["alt_abs"] / abs(btc), 2)

    # Placed against THIS weekday's own quartiles.
    if out["share"] >= base["p75"]:
        out["state"] = "coupled"
    elif out["share"] <= base["p25"]:
        out["state"] = "decoupled"
    else:
        out["state"] = "normal"

    pct = out["share"] * 100
    med = base["share"] * 100
    if out["state"] == "coupled":
        out["why_zh"] = (f"{pct:.0f}% 的幣跟著 BTC 走（{WD_ZH[wd]}的常態是 "
                         f"{med:.0f}%）—— 今天整個盤就是 BTC 一個決定")
        out["why_en"] = (f"{pct:.0f}% of coins are moving with BTC "
                         f"({WD_EN[wd]} normally {med:.0f}%) — the whole board "
                         f"is one decision today")
    elif out["state"] == "decoupled":
        out["why_zh"] = (f"只有 {pct:.0f}% 跟著 BTC（{WD_ZH[wd]}的常態是 "
                         f"{med:.0f}%）—— 今天各走各的")
        out["why_en"] = (f"only {pct:.0f}% are moving with BTC "
                         f"({WD_EN[wd]} normally {med:.0f}%) — they are doing "
                         f"their own thing today")
    else:
        out["why_zh"] = (f"{pct:.0f}% 跟著 BTC，{WD_ZH[wd]}的常態就是 "
                         f"{med:.0f}% 左右")
        out["why_en"] = (f"{pct:.0f}% are moving with BTC, and {med:.0f}% is "
                         f"normal for a {WD_EN[wd]}")
    return out


def concentration(read_out: dict, n_signals: int) -> dict:
    """How many independent bets `n_signals` alt signals actually are.

    Not a model — arithmetic on the measured same-direction share, stated as
    what it is. At 87% agreement eight signals are eight names on one position;
    saying so is the one place this reading changes a decision, and it changes
    a SIZING decision rather than an entry one.
    """
    share = (read_out or {}).get("share")
    if not n_signals or share is None:
        return {}
    # The share of coins moving together IS the fraction that shares a fate.
    # Independent-ish count = the rest, plus the block counted once.
    together = max(0.0, (share - 0.5) * 2.0)      # 0 at a coin flip, 1 at 100%
    eff = n_signals * (1 - together) + together
    return {"n": n_signals, "effective": round(eff, 1), "together": round(together, 3),
            "zh": (f"{n_signals} 個訊號，實際上比較接近 {eff:.1f} 個獨立的賭注 —— "
                   f"其餘是同一筆 BTC 部位換了名字"),
            "en": (f"{n_signals} signals behave more like {eff:.1f} independent "
                   f"bets — the rest is one BTC position wearing other names")}


def _median(v: list):
    s = sorted(v)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def web_view(rows: list = None, now=None, skip: set = None) -> dict:
    r = read(rows or [], now=now, skip=skip)
    return {**r, "measured": MEASURED, "flat_pct": FLAT_PCT,
            "ts": int(time.time())}
