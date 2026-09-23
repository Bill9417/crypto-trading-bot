"""🧲 BTC 牽引力 — a READING, and these tests are mostly about keeping it one.

The owner's hypotheses were measured before the module existed (four years,
1,458 UTC days, 82 alt perps). Two of the three results are nulls, and a null
that is not pinned quietly becomes a feature: the next person to read
"87% of alts follow BTC" will want to trade it, and the measurement says the
predictive version of that number is zero.
"""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import btc_grip as G  # noqa: E402


def _rows(btc, alts, base="A"):
    out = [{"base": "BTC", "change_pct": btc, "price": 1.0, "volume_usdt": 1.0}]
    for i, p in enumerate(alts):
        out.append({"base": f"{base}{i:03d}", "change_pct": p,
                    "price": 1.0, "volume_usdt": 1.0})
    return out


SAT = datetime(2026, 9, 19, 12, 0, tzinfo=timezone.utc)      # a Saturday
WED = datetime(2026, 9, 16, 12, 0, tzinfo=timezone.utc)      # a Wednesday


def test_the_weekday_comes_from_utc_not_taipei():
    """The baseline is built on UTC daily closes, which is the unit the
    exchange closes a candle on. Every other date on this site is 台北 time,
    so this is the one place that difference has to be deliberate: at the
    boundary a 台北 Sunday is still a UTC Saturday, and Saturday is the whole
    finding."""
    assert G.weekday(SAT) == 5
    assert G.weekday(WED) == 2
    # 台北 Sunday 07:00 is UTC Saturday 23:00 — must still read as Saturday.
    from zoneinfo import ZoneInfo
    tpe = datetime(2026, 9, 20, 7, 0, tzinfo=ZoneInfo("Asia/Taipei"))
    assert G.weekday(tpe) == 5


def test_a_missing_quote_is_not_counted_as_disagreeing():
    """The fabricated-zero shape, in its sneakiest form here: a coin the feed
    could not price is not a coin that failed to follow BTC. Counting it as
    one drags the share down and makes an ordinary day look decoupled."""
    rows = _rows(2.0, [1.0, 1.5, 2.0] * 10)
    rows.append({"base": "DEAD", "change_pct": None})
    rows.append({"base": "ALSODEAD", "price": 1.0})        # key absent entirely
    r = G.read(rows, now=WED)
    assert r["n"] == 30, "an unpriced coin was counted"
    assert r["share"] == 1.0


def test_btc_barely_moving_is_its_own_state_not_a_share_near_half():
    """With BTC flat there is no direction to follow, so "52% agree" would be
    a precise number about nothing — and it would read as a market split down
    the middle, which is a claim nobody measured."""
    r = G.read(_rows(0.02, [1.0, -1.0] * 20), now=WED)   # 40 alts, over MIN_ALTS
    assert r["state"] == "btc_flat"
    assert r["share"] is None, "a share was computed against a flat BTC"
    assert "0.02" in r["why_en"]


def test_too_few_alts_reports_unknown_rather_than_rounding():
    r = G.read(_rows(2.0, [1.0, 2.0]), now=WED)
    assert r["state"] == "unknown" and r["share"] is None


def test_today_is_placed_against_this_weekday_and_not_a_flat_average():
    """A 70% reading is ordinary on a Saturday and low on a Wednesday. Judging
    both against one average is how a normal Saturday gets reported as unusual
    fifty-two times a year."""
    alts = [1.0] * 21 + [-1.0] * 9                  # 70% with BTC, over MIN_ALTS
    sat = G.read(_rows(2.0, alts), now=SAT)
    wed = G.read(_rows(2.0, alts), now=WED)
    assert sat["share"] == wed["share"] == 0.7
    assert wed["state"] == "decoupled", "70% should be low for a Wednesday"
    assert sat["state"] == "normal", "70% is ordinary for a Saturday"


def test_saturday_is_the_day_the_study_actually_found():
    """The claim was "Friday to Sunday". The measurement says Friday is an
    ordinary weekday and Sunday is close to one; Saturday is the outlier, and
    the module must not quietly widen that back out to the original claim."""
    wk = G.MEASURED["weekday"]
    sat = wk[5]
    assert G.QUIET_WD == 5
    for other in (0, 1, 2, 3, 4, 6):
        assert sat["btc_abs"] < wk[other]["btc_abs"], other
        assert sat["corr"] < wk[other]["corr"], other
        assert sat["ratio"] > wk[other]["ratio"], other
    # Friday must NOT look like a weekend day, or the original claim sneaks in.
    assert wk[4]["corr"] > 0.5 and wk[4]["btc_abs"] > 1.0


def test_the_next_bar_null_travels_with_the_module():
    """The same-bar number is strong and true; the next-bar number is nothing.
    Shipping the first without the second is how a description becomes a
    trading signal on its way to the page."""
    nb = G.MEASURED["next_bar"]
    assert len(nb) >= 3
    for row in nb:
        lo, hi = row["ci"]
        assert lo <= 0 <= hi, f"{row['when']} no longer contains zero — rerun the study"


def test_the_failed_filter_results_are_kept():
    """Neither factor improved S7, the best-evidenced rule here. If that ever
    stops being recorded, someone will add the filter again."""
    s7 = G.MEASURED["s7_filter"]
    assert abs(s7["btc_sma200"]) < 0.5, "the 200d filter is still ~nothing"
    assert s7["weekday_only"] < 0, "skipping weekends measured WORSE"


def test_nothing_in_the_project_votes_on_this():
    """A reading, enforced. btc_grip may be read by the web layer and by its
    own tests; the moment a scanner or an executor imports it, this module has
    become a factor and the measurement does not support that."""
    import glob
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    allowed = {"app.py", "btc_grip.py"}
    guilty = []
    for f in glob.glob(os.path.join(root, "*.py")):
        name = os.path.basename(f)
        if name in allowed:
            continue
        with open(f, encoding="utf-8") as fh:
            body = "\n".join(ln.split("#", 1)[0] for ln in fh.read().splitlines())
        if "btc_grip" in body:
            guilty.append(name)
    assert not guilty, (
        f"{guilty} import btc_grip — it measured NO predictive edge "
        f"(every next-bar interval contains zero) and must not gate or score")


def test_concentration_is_arithmetic_and_says_so():
    """The one place this reading changes a decision — and it changes a SIZING
    decision, never an entry one."""
    r = G.read(_rows(2.0, [1.0] * 30), now=WED)         # 100% together
    c = G.concentration(r, 8)
    assert c["effective"] == 1.0, "at total agreement 8 signals are one bet"
    r2 = G.read(_rows(2.0, [1.0] * 15 + [-1.0] * 15), now=WED)   # a coin flip
    c2 = G.concentration(r2, 8)
    assert c2["effective"] == 8.0, "at a coin flip they are eight bets"
    assert G.concentration({}, 8) == {}
    assert G.concentration(r, 0) == {}
