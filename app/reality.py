"""Reality Check — what the measured record actually says, not what it feels like.

signal_outcomes.py has been quietly evaluating every S2 signal against six exit
rules for months; at the time of writing that is 19,295 scored outcomes. All of
it was reachable only as Telegram text (/outcomes, /winrate), which is the worst
possible surface for a number you are supposed to *sit with* before sizing up.

This module turns that tally into a page. It computes nothing new — the numbers
are already on disk — but it does add the two things the Telegram tables never
had: a confidence interval, and an explicit verdict about whether the sample is
big enough to mean anything at all.

── ON THE CONFIDENCE INTERVAL ───────────────────────────────────────────────
The lifetime tally stores n, sum, wins, gain and loss. It does NOT store a sum
of squares, so the true per-trade variance is not recoverable from it, and an
exact CI is therefore impossible for historical data. Inventing one would be
worse than having none — a fabricated error bar on a page built to stop
self-deception is a contradiction.

So this computes the variance of the MINIMUM-VARIANCE distribution consistent
with the stored figures: every win sitting exactly at the average win, every
loss exactly at the average loss. Within-class spread can only add variance, so
that is a strict lower bound, and the interval it produces is the NARROWEST any
honest interval could be.

That asymmetry cuts ONE way, and it does not care about the sign of the result:

  · zero INSIDE the narrowest possible interval  → conclusively inconclusive.
    The real interval is wider, so it contains zero too. This is a verdict.
  · zero OUTSIDE it                              → proves nothing, in EITHER
    direction. The real interval is wider and may still contain zero. A
    negative result gets no more benefit of the doubt here than a positive one.

There is no bound in the other direction to lean on: `_settle` marks positions
still open at the end of the window to the last close, so R has no upper limit
and a Popoviciu-style maximum-variance bound does not exist.

`_accumulate` in signal_outcomes.py now also records `sumsq`, so exact
intervals become available as new outcomes land; `ci()` uses them the moment
a cohort has enough of them and says which basis it used.

── WHAT HAPPENED vs WHAT IT PREDICTS ────────────────────────────────────────
Keeping those two apart is the point of the page, because only one of them
needs statistics:

  · net R, win rate and profit factor are FACTS about trades that already
    happened. PF 0.87 means gross losses exceeded gross gains. No interval,
    no assumption, nothing to argue with.
  · expectancy is a PREDICTION about the next trade, and that is the number
    that needs an interval before it deserves to be believed.

So the board reports the realised record plainly and hedges only the forecast.
"""
import json
import math
import os

import signal_outcomes as SO

STATE_FILE = SO.STATE_FILE

# Below this many outcomes, no expectancy number deserves a verdict at all.
MIN_N_FOR_VERDICT = 30

# Plain-English names. The Telegram tables are Chinese; the web page carries
# both, because the rule names are jargon in either language.
RULE_LABEL = {
    "hold":       ("Hold to TP2/SL", "抱到底"),
    "be":         ("Stop to breakeven at TP1", "TP1 後移到成本"),
    "partial":    ("Take 50% at TP1", "TP1 減半"),
    "partial_be": ("50% at TP1 + breakeven", "減半 + 保本"),
    "tp1_only":   ("Close all at TP1", "TP1 全出"),
    "trail_1r":   ("Trail after 1R", "1R 後移動停利"),
}
COHORT_LABEL = {
    "all":     ("Every signal", "全部"),
    "long":    ("Longs only", "做多"),
    "short":   ("Shorts only", "做空"),
    "hc":      ("High conviction", "高信心"),
    "premium": ("Premium ⭐", "⭐ 精選"),
    # 2026-09-27: the low-volatility cut s1_regime_lab found for S1, applied
    # to S2's signals as a COHORT — measured going forward, not assumed.
    "lowvol":  ("Low volatility · ATR ≤ 1%", "低波動"),
}


def load(path: str = None) -> dict:
    """The raw state file, or an empty shell when it does not exist yet."""
    try:
        with open(path or STATE_FILE, encoding="utf-8") as f:
            return json.load(f) or {}
    except (OSError, ValueError):
        return {}


# ── the statistics ───────────────────────────────────────────────────────────
def ci(bucket: dict, z: float = 1.96):
    """95% CI for mean R, plus the basis it was computed on.

    Returns (lo, hi, basis) where basis is "exact" when a stored sum of squares
    made a real variance available, and "floor" when it is the minimum-variance
    bound described in the module docstring. None when n is too small to say
    anything.
    """
    n = bucket.get("n") or 0
    if n < 2:
        return None
    mean = (bucket.get("sum") or 0.0) / n

    # "exact" requires the sum of squares to cover EVERY trade in the bucket.
    # sumsq started being recorded on 2026-08-10, so for a long time it will
    # describe a recent slice of a much older tally; mixing that slice's
    # variance with the whole bucket's mean and n would produce a confident
    # interval computed from data that does not match. Coverage is tracked
    # explicitly rather than inferred, and anything short of complete falls
    # through to the lower bound.
    sumsq = bucket.get("sumsq")
    covered = bucket.get("sumsq_n") or 0
    if isinstance(sumsq, (int, float)) and sumsq > 0 and covered >= n:
        var = (sumsq - n * mean * mean) / (n - 1)
        basis = "exact"
    else:
        wins = bucket.get("wins") or 0
        losses = n - wins
        gain = bucket.get("gain") or 0.0
        loss = bucket.get("loss") or 0.0
        if wins <= 0 or losses <= 0:
            return None                       # degenerate: one class only
        avg_w, avg_l = gain / wins, -loss / losses
        ss = wins * (avg_w - mean) ** 2 + losses * (avg_l - mean) ** 2
        var = ss / (n - 1)
        basis = "floor"

    if var <= 0:
        return None
    half = z * math.sqrt(var / n)
    return (mean - half, mean + half, basis)


MIN_CLUSTERS = 5


def clustered_ci(values: list, clusters: list, z: float = 1.96,
                 min_clusters: int = MIN_CLUSTERS):
    """95% CI for a mean whose observations arrive in BUNCHES.

    S5–S8 fire on market-wide dips: one bad UTC day puts a dozen correlated
    trades in the book at once. An interval that treats those as independent
    can be far too narrow (S6 forward, 2026-09-23: naive ±1.91% vs clustered
    ±3.70% — 17 trades but only 6 distinct days; the day is the unit of
    evidence, not the trade). This is the standard cluster-robust SE: residuals
    are summed within a cluster before squaring, with the G/(G-1) small-sample
    correction. Deterministic, so a test can pin it and a page cannot flicker.

    Returns (lo, hi) or None when there are fewer than `min_clusters`
    clusters — a verdict on two days of trading is not one.
    """
    n = len(values)
    if n < 2 or len(clusters) != n:
        return None
    mean = sum(values) / n
    resid: dict = {}
    for x, c in zip(values, clusters, strict=True):
        resid[c] = resid.get(c, 0.0) + (x - mean)
    g = len(resid)
    if g < max(2, min_clusters):
        return None
    var = g / (g - 1) * sum(e * e for e in resid.values()) / (n * n)
    if var <= 0:
        return None
    half = z * math.sqrt(var)
    return (mean - half, mean + half)


def trades_needed(bucket: dict, z: float = 1.96):
    """How many outcomes it would take for THIS effect size to clear zero.

    Answers the question that actually matters when a result is inconclusive:
    is it 200 more trades away, or 200,000? Uses the same variance basis as
    ci(), so on 'floor' data it is an optimistic lower bound — the real number
    is larger. None when the effect is zero (no sample size ever settles it).
    """
    n = bucket.get("n") or 0
    if n < 2:
        return None
    mean = (bucket.get("sum") or 0.0) / n
    if mean == 0:
        return None
    got = ci(bucket, z)
    if not got:
        return None
    lo, hi, _ = got
    half = (hi - lo) / 2.0
    sd_over_sqrt_n = half / z
    sd = sd_over_sqrt_n * math.sqrt(n)
    need = (z * sd / abs(mean)) ** 2
    return int(math.ceil(need))


def row(bucket: dict, key: str, labels: dict) -> dict:
    """One scoreboard line: the numbers plus the honest reading of them."""
    n = bucket.get("n") or 0
    en, zh = labels.get(key, (key, key))
    out = {"key": key, "label": en, "label_zh": zh, "n": n}
    if n <= 0:
        return {**out, "exp": None, "wr": None, "pf": None, "net": None,
                "ci": None, "basis": None, "verdict": "no data"}
    total = bucket.get("sum") or 0.0
    loss = bucket.get("loss") or 0.0
    out.update({
        "exp": total / n,
        "net": total,
        "wr": 100.0 * (bucket.get("wins") or 0) / n,
        "pf": ((bucket.get("gain") or 0.0) / loss) if loss > 0 else None,
    })
    got = ci(bucket)
    if got:
        lo, hi, basis = got
        out["ci"] = [lo, hi]
        out["basis"] = basis
        out["straddles_zero"] = lo <= 0 <= hi
    else:
        out["ci"] = None
        out["basis"] = None
        out["straddles_zero"] = None
    out["need"] = trades_needed(bucket)
    out["verdict"] = verdict(out)
    out["tag"] = tag(out)
    out["realised"] = realised(out)
    return out


def tag(r: dict) -> str:
    """Two or three words for the table cell.

    The full verdict() sentence is correct but identical on every row when the
    whole board points the same way, and eleven copies of the same paragraph is
    noise that hides the numbers — on a phone it was clipped mid-word. The page
    prints the sentence ONCE, under the table, and each row carries only what
    actually differs between rows.
    """
    n, exp = r.get("n") or 0, r.get("exp")
    if exp is None or n < MIN_N_FOR_VERDICT:
        return "too few"
    if r.get("straddles_zero"):
        return "no edge"
    exact = r.get("basis") == "exact"
    if exp < 0:
        return "negative" if exact else "probably negative"
    return "positive" if exact else "probably positive"


# ── the same verdict, in two words ──────────────────────────────────────────
# tag() is the vocabulary; these are its short forms, and they exist so the
# compact chip on a panel header says the SAME thing as the sentence in that
# panel's drawer. Before this, zones and flips carried a server tag while
# thrust and vegas carried only a 32-character sentence, so a chip built from
# what was available would have said different kinds of thing on different
# panels — which is the drift the redesign is meant to end.
#
# The browser may not invent these words (see the evidence-language rules): it
# maps a server tag to a COLOUR, and prints a server string. So both languages
# ship from here.
SHORT_ZH = {
    "negative": "負期望值", "probably negative": "偏負",
    "no edge": "無優勢", "positive": "正期望值",
    "probably positive": "偏正", "too few": "樣本不足",
}
SHORT_EN = {
    "negative": "negative", "probably negative": "likely negative",
    "no edge": "no edge", "positive": "positive",
    "probably positive": "likely positive", "too few": "too few",
}


def short_words(t: str) -> tuple:
    """(zh, en) for a tag, or (None, None) for one nobody defined."""
    return SHORT_ZH.get(t), SHORT_EN.get(t)


def tag_from_ci(exp, lo, hi, n: int = 0, exact: bool = False) -> str:
    """The same verdict vocabulary for an engine that ships a CI but no row.

    thrust and vegas hold their evidence in a MEASURED dict rather than in a
    reality row, so they had no tag at all. Deriving it from their own numbers
    keeps one vocabulary without asking them to restate a judgement by hand.
    """
    if exp is None or lo is None or hi is None:
        return "too few"
    if n and n < MIN_N_FOR_VERDICT:
        return "too few"
    if lo <= 0 <= hi:
        return "no edge"
    if exp < 0:
        return "negative" if exact else "probably negative"
    return "positive" if exact else "probably positive"


def basis_note(rows: list) -> str:
    """The single sentence the table's tags all mean, chosen from what is on
    the board so it never claims more than the rows do."""
    if not rows:
        return ""
    if any(r.get("basis") == "floor" for r in rows):
        return ("“Probably” is doing real work here: the lifetime tally records "
                "totals but not a sum of squares, so the range shown is the "
                "narrowest one consistent with the data. The true range is wider. "
                "That is enough to rule an edge OUT when the range already "
                "touches zero, and never enough to rule one IN. Exact ranges "
                "start appearing as new outcomes are scored.")
    return ("Ranges are exact — computed from the recorded variance of every "
            "trade in the bucket.")


def realised(r: dict) -> str:
    """What ALREADY happened, stated without a hedge because it is not a
    forecast. PF < 1 means gross losses exceeded gross gains over these exact
    trades — an arithmetic fact, not an inference."""
    n, net, pf = r.get("n") or 0, r.get("net"), r.get("pf")
    if not n or net is None:
        return ""
    verb = "lost" if net < 0 else "made"
    pf_txt = f" · PF {pf:.2f}" if pf else ""
    return f"{verb} {abs(net):,.0f}R over {n:,} trades{pf_txt}"


def verdict(r: dict) -> str:
    """What the FORECAST is worth — deliberately not a summary of the P&L.

    The realised record (net, win rate, PF) is stated as fact elsewhere and
    needs no hedging. This hedges only the claim about the next trade.

    A 'floor' interval licenses exactly one conclusion — "inconclusive" when it
    already contains zero — and it licenses it regardless of sign. A negative
    result gets no free pass here: an interval that is the narrowest possible
    cannot establish significance in either direction, so a losing rule reads
    as "probably losing", not "proven losing".
    """
    n, exp = r.get("n") or 0, r.get("exp")
    if exp is None or n < MIN_N_FOR_VERDICT:
        return "too few trades to forecast anything"
    if r.get("straddles_zero"):
        return "no measurable edge — even the narrowest range contains zero"
    exact = r.get("basis") == "exact"
    if exp < 0:
        return ("negative, and the interval clears zero" if exact
                else "probably negative — lost money over the sample, but the "
                     "interval shown is the narrowest possible")
    return ("positive, and the interval clears zero" if exact
            else "probably positive — but the interval shown is the narrowest "
                 "possible, so this is not yet proven")


# ── the board ────────────────────────────────────────────────────────────────
def rules_board(state: dict, cohort: str = "all") -> list:
    """Every exit rule, on one cohort, worst-to-best by expectancy."""
    totals = ((state.get("totals") or {}).get(cohort) or {})
    rows = [row(totals.get(k) or {}, k, RULE_LABEL) for k in SO.EXIT_RULES]
    rows = [r for r in rows if r["n"] > 0]
    rows.sort(key=lambda r: (r["exp"] is None, -(r["exp"] or 0)))
    return rows


def cohorts_board(state: dict, rule: str = SO.BASE_RULE) -> list:
    """Every cohort, on one exit rule, best-to-worst by expectancy."""
    totals = state.get("totals") or {}
    rows = [row((totals.get(c) or {}).get(rule) or {}, c, COHORT_LABEL)
            for c in COHORT_LABEL]
    rows = [r for r in rows if r["n"] > 0]
    rows.sort(key=lambda r: (r["exp"] is None, -(r["exp"] or 0)))
    return rows


def win_rate_lesson(rules: list) -> dict:
    """The single most expensive lesson in this repo, stated from live data.

    48 mean-reversion configs, a 5-year TW backtest and a Bybit account have all
    made the same point: the highest win rate in a set is routinely NOT the rule
    that makes money. If the measured record says it again, say it out loud —
    with both rules named, so it reads as evidence rather than a slogan.
    """
    scored = [r for r in rules if r.get("wr") is not None and r.get("exp") is not None]
    if len(scored) < 2:
        return {}
    best_wr = max(scored, key=lambda r: r["wr"])
    best_exp = max(scored, key=lambda r: r["exp"])
    if best_wr["key"] == best_exp["key"]:
        return {"agree": True, "rule": best_wr["label"],
                "wr": best_wr["wr"], "exp": best_wr["exp"]}
    return {
        "agree": False,
        "wr_rule": best_wr["label"], "wr_wr": best_wr["wr"], "wr_exp": best_wr["exp"],
        "exp_rule": best_exp["label"], "exp_wr": best_exp["wr"], "exp_exp": best_exp["exp"],
    }


def headline(state: dict, rules: list) -> dict:
    """The one thing to read if you read nothing else."""
    all_tot = ((state.get("totals") or {}).get("all") or {})
    base = all_tot.get(SO.BASE_RULE) or {}
    n = base.get("n") or 0
    positive = [r for r in rules if (r.get("exp") or 0) > 0]
    proven = [r for r in positive if r.get("straddles_zero") is False
              and r.get("basis") == "exact"]
    return {
        "n": n,
        "signals": len(state.get("evaluated") or {}),
        "since": state.get("totals_since"),
        "rules_tested": len(rules),
        "rules_positive": len(positive),
        "rules_proven": len(proven),
        "any_edge": bool(proven),
        "best": rules[0] if rules else None,
    }


def board(path: str = None, cohort: str = "all", rule: str = SO.BASE_RULE) -> dict:
    """Everything /reality renders, in one JSON-safe dict."""
    state = load(path)
    rules = rules_board(state, cohort)
    cohorts = cohorts_board(state, rule)
    return {
        "ok": True,
        "cohort": cohort,
        "rule": rule,
        "rules": rules,
        "cohorts": cohorts,
        "headline": headline(state, rules),
        "lesson": win_rate_lesson(rules),
        "basis_note": basis_note(rules),
        "rule_keys": list(SO.EXIT_RULES),
        "cohort_keys": list(COHORT_LABEL),
        "min_n": MIN_N_FOR_VERDICT,
    }


def _fmt_env() -> str:
    return os.path.basename(STATE_FILE)


# ── the weighted-composite study ────────────────────────────────────────────
COMPOSITE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "composite_score_study.json")

# Plain-language names for the ablation variants. `structure` is the one worth
# naming carefully: it is the OI-plus-taker-flow term that carries the largest
# weight in every product of this shape, and it is the whole marketing claim —
# "看見價格底下的資金流、持倉結構".
VARIANT_ZH = {
    "composite (their weights)": "完整加權評分",
    "only structure": "只用 資金流／持倉結構（權重最大的那項）",
    "only mom_1h": "只用 1 小時動能",
    "only mom_24h": "只用 24 小時動能",
    "only funding": "只用 資金費率",
    "only ls_ratio": "只用 多空比",
    "only rel_btc": "只用 相對 BTC 強弱",
    "equal weights": "所有因子等權重",
}
VARIANT_EN = {
    "composite (their weights)": "full weighted score",
    "only structure": "flow / positioning structure alone (the heaviest term)",
    "only mom_1h": "1h momentum alone",
    "only mom_24h": "24h momentum alone",
    "only funding": "funding rate alone",
    "only ls_ratio": "long/short ratio alone",
    "only rel_btc": "strength vs BTC alone",
    "equal weights": "every factor equally weighted",
}


def composite_study(path: str = None) -> dict:
    """The weighted-score study, for the page. {} when it has not been run.

    WHY THIS IS ON THE MEASUREMENT PAGE AND NOT IN MARKETING COPY. Products
    that grade coins with an additive scorecard ("+40 分 市場結構, +8 分 動能")
    are the dominant shape in this market, and this project refuses to build
    one — coin_analysis says so in its own docstring. Refusing is only honest
    if the refusal was tested, so labs/rival_score.py builds the scorecard,
    ranks every liquid perp by it hour by hour, and measures the picks against
    the mean of every coin scored in that SAME hour. Market direction cancels;
    what is left is whether the ranking picks better than a dart.

    The variants are the point. A composite that cannot beat its own single
    strongest term is not combining information, it is decorating one factor.
    """
    try:
        with open(path or COMPOSITE_FILE, encoding="utf-8") as f:
            d = json.load(f) or {}
    except Exception:  # noqa: BLE001 — an unrun study is absent, not zero
        return {}
    out = []
    for v in d.get("variants") or ():
        tag_ = v.get("tag") or ""
        lo, hi = (v.get("day_ci") or [None, None])[:2]
        out.append({
            "key": tag_,
            "zh": VARIANT_ZH.get(tag_, tag_), "en": VARIANT_EN.get(tag_, tag_),
            "edge": (v.get("edge") or {}).get("24"),
            "median": (v.get("median") or {}).get("24"),
            "lo": lo, "hi": hi,
            "days": v.get("days"), "days_positive": v.get("days_positive"),
            "deciles": v.get("deciles"),
            # The verdict comes from the DAY-CLUSTERED interval, never the
            # hourly one: consecutive hours hold largely the same top five, so
            # the hourly interval counts one trade many times and every
            # variant looks significant through it.
            "tag": tag_from_ci((v.get("edge") or {}).get("24"), lo, hi,
                               n=(v.get("days") or 0) * 30),
        })
    return {
        "ran_ts": d.get("ran_ts"), "window_days": d.get("window_days"),
        "variants": out,
        "market_24h": (d.get("variants") or [{}])[0].get("market_24h"),
        "coins": (d.get("variants") or [{}])[0].get("coins"),
        "top_n": (d.get("variants") or [{}])[0].get("top_n"),
    }
