"""🇹🇼 台股資金流向 — the one market whose flow is a filed record.

flow_board measures three markets and they are three different quantities:
crypto is derived (Δ open contracts × price), US is a PROXY (Chaikin money
flow from the tape), and 台股 is neither — the TWSE publishes 三大法人買賣超
every trading day. That makes it the only board here entitled to the words
法人買超, and it is also the one with the most ways to be quietly wrong:
the filing is in SHARES, the money is in NEW TAIWAN DOLLARS, and the industry
arrives as a bare numeric code.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import flow_board as F  # noqa: E402
import tw_flow as T  # noqa: E402


def test_shares_are_multiplied_by_price_and_not_summed_raw():
    """A share count is not money. A million shares of a NT$20 stock and a
    million of a NT$2,000 stock are two orders of magnitude apart, and summing
    the raw counts would rank the cheapest industry first every single day."""
    cache = {
        "industry": {"1111": "24", "2222": "24", "3333": "24"},
        "industry_ts": 0,
        "days": {"20260918": {
            "1111": [1_000_000, 20.0, 0.0],      # NT$20M
            "2222": [1_000_000, 2000.0, 0.0],    # NT$2,000M
            "3333": [-500_000, 100.0, 0.0],      # −NT$50M
        }},
    }
    b = T.collect_tw(days=5, cache=cache)
    flow = b["sectors"]["半導體業"]["flow"][-1]
    assert flow == 1_000_000 * 20 + 1_000_000 * 2000 - 500_000 * 100
    assert flow != 1_000_000 + 1_000_000 - 500_000, "raw share counts were summed"


def test_flow_is_a_sum_and_return_is_a_median():
    """The same split flow_board applies to the other two markets: NT$400億
    into one name and NT$400億 across ten are the same NT$400億 arriving, but
    one stock limit-up must not paint a whole industry green."""
    cache = {
        "industry": {f"{i}": "24" for i in range(1000, 1005)},
        "industry_ts": 0,
        "days": {"20260918": {
            "1000": [100, 10.0, 0.1], "1001": [100, 10.0, 0.1],
            "1002": [100, 10.0, 0.1], "1003": [100, 10.0, 0.1],
            "1004": [100, 10.0, 90.0],            # one runaway
        }},
    }
    s = T.collect_tw(days=5, cache=cache)["sectors"]["半導體業"]
    assert s["flow"][-1] == 5 * 100 * 10, "flow is not the sum"
    assert s["ret"][-1] is not None and s["ret"][-1] < 5, \
        f"one stock at +90% dragged the industry to {s['ret'][-1]} — not a median"


def test_taiwan_dollars_are_never_printed_with_a_dollar_sign():
    """+$13.8B over a TWSE filing states a figure about thirty times the real
    one in the currency a reader assumes — and it is the same glyph, so nothing
    looks wrong. Taiwan counts in 億, which is what the TWSE files."""
    assert F._usd(6.7122e10, "tw") == "+671.2億"
    assert F._usd(-5.2e9, "tw") == "−52.0億"
    assert "$" not in F._usd(6.7e10, "tw")
    # the other two markets are dollars and must keep saying so
    assert F._usd(6.7e10, "crypto").startswith("+$")
    assert F._usd(6.7e10, "us").startswith("+$")


def test_a_thin_industry_is_dropped_rather_than_reported():
    cache = {"industry": {"1111": "24"}, "industry_ts": 0,
             "days": {"20260918": {"1111": [1, 1.0, 0.0]}}}
    assert T.collect_tw(days=5, cache=cache)["sectors"] == {}


def test_a_non_trading_day_contributes_nothing_rather_than_a_zero():
    """TWSE answers 沒有符合條件的資料 for a holiday. An empty day must drop
    out, never become a flat NT$0 that dilutes the averages."""
    cache = {
        "industry": {f"{i}": "24" for i in range(1000, 1004)},
        "industry_ts": 0,
        "days": {"20260917": {}, "20260918": {
            f"{i}": [100, 10.0, 1.0] for i in range(1000, 1004)}},
    }
    b = T.collect_tw(days=5, cache=cache)
    assert b["days"] == ["2026-09-18"], b["days"]
    assert b["sectors"]["半導體業"]["flow"] == [4000]


def test_the_page_says_which_of_the_three_quantities_it_is_showing():
    """"資金流向" over a proxy and over a filed record are not the same claim."""
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "templates", "flow.html")
    with open(p, encoding="utf-8") as f:
        html = f.read()
    assert "三大法人買賣超股數" in html
    assert "唯一不是推估" in html, "the TW board no longer says it is not an estimate"
    assert "美股沒有免費的法人買賣超公開資料" in html, \
        "the US proxy no longer admits it is a proxy"
    # and the unit label must differ per market
    assert F._parts([], {}, "tw")["unit_zh"] == "法人買賣超"
    assert F._parts([], {}, "us")["unit_zh"] == "成交金額"
    assert F._parts([], {}, "crypto")["unit_zh"] == "未平倉"


def test_the_board_owns_its_data_and_cannot_be_blanked_by_an_old_scanner():
    """flow_board.save() writes the WHOLE state dict, so a scanner still
    running code that has never heard of "tw" would drop the key on its next
    pass and the board would blink out every thirty minutes until a restart.
    The 台股 view is assembled from tw_flow's own cache for that reason."""
    import inspect
    src = inspect.getsource(F.web_view)
    assert "tw_flow" in src, "the tw view reads flow_board's state again"
    assert "tw" not in F._blank(), \
        "_blank claims a key this module does not keep"


@pytest.mark.skipif(os.getenv("TW_FLOW_LIVE") != "1",
                    reason="set TW_FLOW_LIVE=1 to check the map against TWSE")
def test_the_industry_map_still_matches_the_exchange():
    """The filing carries a CODE; the names here are curated. This checks four
    bellwethers against the live company file, so a drifted entry fails loudly
    rather than quietly filing TSMC under cement."""
    ind = T.industry_map(force=True)
    want = {"2330": "半導體業", "2603": "航運業",
            "2882": "金融保險", "1101": "水泥工業"}
    for code, name in want.items():
        got = T.INDUSTRY.get(ind.get(code, ""), ("?",))[0]
        assert got == name, f"{code}: TWSE says {ind.get(code)} → {got}, expected {name}"


def test_an_ex_dividend_day_is_measured_from_the_reference_price():
    """⚠️ TWSE PRINTS 0.00 AND MEANS "NOT APPLICABLE".

    On an ex-dividend day the 漲跌(+/-) cell is "X" and 漲跌價差 is filed as
    0.00 — a placeholder, not a reading. Passed through, it says the stock did
    not move on exactly the day it moved for a reason; differenced from the
    previous close instead, it calls a dividend a crash.

    Measured on one real week: 42 rows, every one a dividend payer. 00918 on
    2026-09-18 is the clearest — previous close 36.25, ex-dividend reference
    34.50, dividend 1.75, close 34.15:

        placeholder        0.00%    "unchanged"        wrong
        close-to-close    -5.79%    "it crashed"       wrong
        vs reference      -1.01%    what happened      right

    This repo has already paid for the second one once, on a TW split.
    """
    import tw_flow as TW
    # the exchange's own numbers for that row
    close, ref, prev = 34.15, 34.50, 36.25
    chg = close - ref
    got = (chg / (close - chg)) * 100          # the same arithmetic collect_tw does
    assert abs(got - (-1.01)) < 0.02, got
    naive = (close / prev - 1) * 100
    assert abs(naive - (-5.79)) < 0.02, "the naive reading is no longer -5.79%"
    assert abs(got - naive) > 4, "the fix would be indistinguishable from the bug"

    # and the collector must call an ex-dividend day with no filing UNKNOWN,
    # never 0 — a missing reference is not a flat day.
    cache = {"industry": {f"{i}": "24" for i in range(1000, 1004)},
             "industry_ts": 0,
             "days": {"20260918": {
                 "1000": [100, 10.0, None],          # ex-div, filing missing
                 "1001": [100, 10.0, 0.5],
                 "1002": [100, 10.0, 0.5],
                 "1003": [100, 10.0, 0.5]}}}
    s = TW.collect_tw(days=5, cache=cache)["sectors"]["半導體業"]
    assert s["flow"][-1] == 4000, "an unknown RETURN must not drop the FLOW"
    assert s["ret"][-1] is not None
    assert abs(s["ret"][-1] - 5.263) < 0.01, s["ret"][-1]


def test_the_collector_reads_the_ex_rights_filing_at_all():
    """A guard on the wiring: the join is three endpoints, and losing the third
    reintroduces the placeholder silently — every number still renders."""
    import inspect

    import tw_flow as TW
    src = inspect.getsource(TW.fetch_day)
    assert "EXRIGHT_URL" in src
    assert "除權息參考價" in src
    assert '"X" in sign' in src, "the ex-dividend marker is no longer detected"
