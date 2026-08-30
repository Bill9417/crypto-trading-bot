"""💧 The flow board must measure POSITION flow, not notional drift.

Open interest is published twice — as a coin count and as a USD notional —
and the obvious series is the wrong one. Measured on ETHUSDT, 2026-08-30:

    Δ(notional)      = +$7M    → "money flowed in"
    Δ(coins) × price = −$27M   → positions were CLOSED

Opposite signs on the same day, because price rose enough to paper over
holders leaving. A board built on the first number would have reported an
inflow every time a sector's prices rose, which is the same class of bug as
the fabricated zeros: always present, always plausible, and silently answering
a different question than the one on the label.

The rest of these pin the things a flow board gets quietly wrong: a missing
day summed as if it were zero, a sector scored against zero instead of against
the sectors that were NOT picked, and a review that reports a verdict off a
sample too small to have one.
"""
import flow_board as F

DAY = "2026-08-%02d"


def _oi(rows):
    """[(day, coins, price)] from (coins, price) pairs."""
    return [(DAY % (i + 1), c, p) for i, (c, p) in enumerate(rows)]


# ── the core measurement ─────────────────────────────────────────────────────
def test_price_rise_with_contracts_leaving_is_an_OUTFLOW():
    """The ETHUSDT 2026-08-30 case, in miniature.

    Notional goes UP (2000×100 = 200k → 1950×110 = 214.5k) while contracts go
    DOWN. The naive notional delta says +14.5k in; the truth is 50 contracts
    left at 110 = −5.5k out.
    """
    rows = _oi([(2000, 100.0), (1950, 110.0)])
    (_day, flow, ret, oi_usd) = F.flow_series(rows)[0]
    assert flow < 0, "positions were closed; a price rise must not read as inflow"
    assert flow == (1950 - 2000) * 110.0
    assert round(ret, 4) == 10.0
    assert oi_usd == 1950 * 110.0


def test_contracts_added_while_price_falls_is_an_INFLOW():
    """The mirror image — the case a notional-based board would miss entirely,
    because the notional barely moves."""
    rows = _oi([(2000, 100.0), (2100, 95.0)])
    flow = F.flow_series(rows)[0][1]
    assert flow > 0
    assert flow == 100 * 95.0


def test_flow_series_emits_one_row_per_DELTA_not_per_sample():
    assert len(F.flow_series(_oi([(1, 1.0)] * 5))) == 4


# ── quadrants ────────────────────────────────────────────────────────────────
def test_quadrants_split_on_acceleration_not_just_sign():
    assert F.classify(100, 50) == F.RISING      # inflow, speeding up
    assert F.classify(50, 100) == F.ROTATING    # inflow, slowing
    assert F.classify(-100, -50) == F.EBBING    # outflow, speeding up
    assert F.classify(-50, -100) == F.WATCHING  # outflow, slowing


def test_a_sector_without_history_has_NO_quadrant():
    """Not 觀望. Defaulting an unmeasured sector into a real bucket puts
    "we did not look" beside "we looked, and money is trickling out"."""
    assert F.classify(None, 10) is None
    assert F.classify(10, None) is None
    assert F.sentiment([{"quadrant": None}])["score"] is None


def test_rates_need_two_readings():
    assert F.rates([]) == (None, None)
    assert F.rates([5]) == (None, None)
    assert F.rates([None, None]) == (None, None)


# ── aggregation ──────────────────────────────────────────────────────────────
def _coins(**kw):
    return {b: {"series": s, "chg_24h": 0.0} for b, s in kw.items()}


def test_a_missing_day_contributes_NOTHING_not_a_zero():
    """BTC has 3 days, ETH only the last two. Day 1 must be BTC's flow alone —
    and ETH must not vote a fabricated 0 into it."""
    coins = _coins(
        BTC=[(DAY % 1, 100.0, 1.0, 10.0), (DAY % 2, 100.0, 1.0, 10.0),
             (DAY % 3, 100.0, 1.0, 10.0)],
        ETH=[(DAY % 2, 50.0, 3.0, 10.0), (DAY % 3, 50.0, 3.0, 10.0)],
        SOL=[(DAY % 2, 50.0, 3.0, 10.0), (DAY % 3, 50.0, 3.0, 10.0)],
    )
    out = F.build_sectors(coins, min_members=3)
    l1 = out["sectors"]["L1 公鏈"]
    assert out["days"] == [DAY % 1, DAY % 2, DAY % 3]
    assert l1["flow"] == [100, 200, 200]
    assert l1["seen"] == [1, 3, 3], "day 1 was measured on ONE member, and says so"


def test_sector_return_is_the_MEDIAN_member():
    """One coin at +80% must not paint its sector. Flows SUM (money is money);
    returns take the median (a sector's move is its typical member's move)."""
    coins = _coins(
        BTC=[(DAY % 1, 10.0, 1.0, 1.0)], ETH=[(DAY % 1, 10.0, 2.0, 1.0)],
        SOL=[(DAY % 1, 10.0, 80.0, 1.0)],
    )
    s = F.build_sectors(coins, min_members=3)["sectors"]["L1 公鏈"]
    assert s["ret"] == [2.0]
    assert s["flow"] == [30]


def test_a_thin_sector_is_dropped_not_reported():
    coins = _coins(BTC=[(DAY % 1, 10.0, 1.0, 1.0)], ETH=[(DAY % 1, 10.0, 1.0, 1.0)])
    assert F.build_sectors(coins, min_members=3)["sectors"] == {}


# ── the accountability review ────────────────────────────────────────────────
def _board(days, flows, rets):
    return {"days": days,
            "sectors": {n: {"flow": flows[n], "ret": rets[n]} for n in flows}}


def test_review_scores_picked_against_UNPICKED_not_against_zero():
    """If every sector rises 5% tomorrow, picking the top 3 flow sectors bought
    nothing — and a board that reported "+5%" would be claiming an edge it did
    not have. The number reported is the DIFFERENCE."""
    days = ["d1", "d2"]
    names = list("ABCDE")
    flows = {n: [i, 0] for i, n in enumerate(names)}        # E, D, C are top-3
    rets = {n: [0.0, 5.0] for n in names}                   # everything +5%
    rev = F.review(_board(days, flows, rets), top=3)
    assert rev["n"] == 1
    assert rev["latest"]["picked_ret"] == 5.0
    assert rev["latest"]["edge"] == 0.0, "no edge when everything rose together"


def test_review_finds_a_real_edge_when_there_is_one():
    days = ["d1", "d2"]
    names = list("ABCDE")
    flows = {n: [i, 0] for i, n in enumerate(names)}
    rets = {n: [0.0, 3.0 if n in ("C", "D", "E") else 1.0] for n in names}
    rev = F.review(_board(days, flows, rets), top=3)
    assert rev["latest"]["edge"] == 2.0
    assert rev["hit_rate"] == 100


def test_review_refuses_a_verdict_on_thin_history():
    """It reports the reason instead of a 0 — the 台股 scorecard shipped
    reading 0/0 forever and looked like a measured result."""
    rev = F.review({"days": ["d1"], "sectors": {}})
    assert rev["n"] == 0 and rev["reason"]


def test_a_small_sample_says_so_in_the_verdict():
    days = ["d1", "d2"]
    names = list("ABCDE")
    rev = F.review(_board(days, {n: [i, 0] for i, n in enumerate(names)},
                          {n: [0.0, 9.0] for n in names}), top=3)
    assert "樣本太小" in rev["verdict"]


# ── the US proxy ─────────────────────────────────────────────────────────────
def test_a_doji_contributes_almost_no_money_flow():
    """Closing mid-range means the day settled nothing. volume × sign(return)
    would have charged the full dollar volume to whichever side won by a cent."""
    doji = (0, 100.0, 110.0, 90.0, 100.0, 1_000_000)
    assert abs(F.money_flow(doji)) < 1.0


def test_close_on_the_high_is_the_full_dollar_volume():
    top = (0, 95.0, 110.0, 90.0, 110.0, 1000)
    assert F.money_flow(top) == 1000 * 110.0
    bottom = (0, 105.0, 110.0, 90.0, 90.0, 1000)
    assert F.money_flow(bottom) == -1000 * 90.0


def test_a_zero_range_bar_cannot_divide_by_zero():
    assert F.money_flow((0, 5.0, 5.0, 5.0, 5.0, 1000)) == 0.0
    assert F.money_flow((0, 5.0, 6.0, 4.0, 5.5, 0)) == 0.0


# ── sentiment ────────────────────────────────────────────────────────────────
def test_sentiment_is_unweighted_breadth_not_the_biggest_number():
    """One enormous ebbing sector must not outvote ten rising ones. Weighting
    by flow would turn a breadth dial into a restatement of the largest flow
    on the page."""
    ranked = [{"quadrant": F.RISING, "flow_5d": 1}] * 10 \
        + [{"quadrant": F.EBBING, "flow_5d": 10 ** 12}]
    assert F.sentiment(ranked)["score"] > 85


def test_sentiment_extremes():
    assert F.sentiment([{"quadrant": F.RISING}])["score"] == 100
    assert F.sentiment([{"quadrant": F.EBBING}])["score"] == 0


# ── plumbing ─────────────────────────────────────────────────────────────────
def test_web_view_survives_an_empty_state(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "STATE_FILE", str(tmp_path / "none.json"))
    v = F.web_view("crypto")
    assert v["sectors"] == [] and v["counts"] and v["review"]["n"] == 0
    assert v["summary"]


def test_the_collector_is_rate_gated(tmp_path, monkeypatch):
    """~260 REST calls. An ungated tick in a 60-second sweep would be 15,000
    requests an hour against a shared rate limit ([[bybit-uncached-rate-limit]])."""
    monkeypatch.setattr(F, "STATE_FILE", str(tmp_path / "s.json"))
    F.save({"ts": 1000.0, "crypto": {}, "us": {}, "errors": []})
    called = []
    monkeypatch.setattr(F, "collect", lambda now: called.append(now) or
                        {"ts": now, "crypto": {}, "us": {}, "errors": []})
    assert F.tick(now=1000.0 + F.RUN_EVERY_SEC - 1)["ran"] is False
    assert not called
    assert F.tick(now=1000.0 + F.RUN_EVERY_SEC + 1)["ran"] is True
    assert len(called) == 1


def test_a_failed_sweep_keeps_the_previous_board(tmp_path, monkeypatch):
    """A board that blanks on one bad Binance response is worse than a stale
    one: the page would say "no sector has any flow", which is a claim."""
    monkeypatch.setattr(F, "STATE_FILE", str(tmp_path / "s.json"))
    good = {"days": ["d1"], "sectors": {"AI": {"flow": [5], "ret": [1.0]}}}
    F.save({"ts": 0.0, "crypto": good, "us": {}, "errors": []})
    monkeypatch.setattr(F, "collect", lambda now: {"ts": now, "crypto": {},
                                                   "us": {}, "errors": []})
    F.tick(now=10 ** 9)
    assert F.load()["crypto"]["sectors"]["AI"]["flow"] == [5]


def test_every_us_sector_ticker_and_name_is_unique():
    tickers = [t for t, _zh, _en in F.US_SECTORS]
    zh = [n for _t, n, _en in F.US_SECTORS]
    en = [n for _t, _zh, n in F.US_SECTORS]
    assert len(set(tickers)) == len(tickers)
    assert len(set(zh)) == len(zh)
    assert len(set(en)) == len(en)


def test_every_sector_has_an_english_name():
    """The page writes its own copy in whichever language is active, so a
    sector with no English name would render as 中文 inside an English
    sentence — the mixed-language state the phrase table exists to end."""
    import sectors
    for name in set(sectors.SECTOR_MAP.values()) | {z for _t, z, _e in F.US_SECTORS}:
        assert F.SECTOR_EN.get(name), f"{name} has no English name"


def test_both_summaries_report_the_same_leader():
    """Two hand-written sentences fed by two passes over the data drift; these
    are built from one pick, and this is the assertion that keeps them so."""
    ranked = [{"sector": "隱私", "sector_en": "Privacy", "flow_5d": 500,
               "quadrant": F.RISING},
              {"sector": "DeFi", "sector_en": "DeFi", "flow_5d": -900,
               "quadrant": F.EBBING}]
    zh = F.summary_zh(ranked, {"n": 0}, "crypto")
    en = F.summary_en(ranked, {"n": 0}, "crypto")
    assert "隱私" in zh and "Privacy" in en
    assert "DeFi" in zh and "DeFi" in en
    assert "$500" in zh and "$500" in en
