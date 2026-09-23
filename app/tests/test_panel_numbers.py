"""The engine panels must not state numbers their own engines disagree with.

Audited 2026-09-08 across the four panels and /strategies. Every guard below
pins a defect that was live on the page, not a hypothetical.

The recurring shape is a SECOND COPY. A number is measured in a module, then
retyped into a template, and the two drift the moment one of them is corrected
— which is exactly what happened to S7 two days after its evidence block was
fixed. So most of these assert that the copy does not exist rather than that
its digits are right.
"""
import os
import re

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
IDX = os.path.join(APP, "templates", "index.html")
STRAT = os.path.join(APP, "templates", "strategies.html")


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def code(text):
    """Source with // comments stripped — every fix below is QUOTED in the
    comment that explains it, so a raw grep matches its own tombstone."""
    return "\n".join(re.sub(r"//.*$", "", ln) for ln in text.split("\n"))


def panel(card):
    src = read(IDX)
    i = src.index(f'data-card="{card}"')
    return code(src[i:src.index("})();", i)])


# ── /strategies: one source for the overview table ──────────────────────────
def test_the_overview_table_does_not_carry_its_own_numbers():
    """It headlined S7 at +2.320% [+1.36, +3.28] median +2.395% while S7's own
    panel one scroll down said +3.097% [+0.87, +5.09] median +4.769 — the
    evidence block was corrected 2026-09-06 and the JS literal was not."""
    src = read(STRAT)
    block = src[src.index("var LINEUP = ["):]
    block = code(block[:block.index("];") + 2])
    assert "LU_NUM" in src, "the table is no longer server-sourced"
    for key in ("per:", "lo:", "hi:", "med:"):
        assert not re.search(re.escape(key) + r"\s*-?\d", block), \
            f"LINEUP hardcodes {key} again — it will drift from the panel"


def test_the_rendered_lineup_matches_the_measured_source():
    import app as A
    p = A._strategies_params()
    lu = p["lineup"]
    assert lu["s7"]["per"] == p["s7"]["measured"]["per"]
    assert lu["s7"]["med"] == p["s7"]["measured"]["median"]
    assert lu["s6"]["per"] == p["s6"]["measured"]["bybit"]
    # S5's median IS measured and negative; it used to render as "not measured"
    assert lu["s5"]["med"] == p["s5"]["measured"]["median_trade"] < 0
    assert lu["s5"]["lo"] == p["s5"]["measured"]["ci_lo"]


# ── 壓力翻支撐 ──────────────────────────────────────────────────────────────
def test_the_macd_tag_does_not_claim_more_than_the_boolean_says():
    """`macd_above` is MACD above its SIGNAL LINE. MACD can be deep negative
    and still cross its signal, and the tag said 'MACD>0' about it."""
    seg = panel("flips")
    assert "'MACD>0'" not in seg, "the tag asserts a condition nobody measured"


def test_an_extreme_oi_tag_needs_the_floor_as_well_as_the_percentile():
    """This copied crowd_radar's 98th-percentile threshold and dropped
    MIN_OI_PCT — the guard that exists because the 98th percentile of a flat
    book is still nothing. 'OI +0.89%' was getting the emphasised tag."""
    seg = panel("flips")
    assert "OI_FLOOR_PCT" in seg, "the percentile fires with no floor again"
    m = re.search(r"Number\(oi\.pctile\)\s*>=\s*98[^\]]*", seg)
    assert m and "OI_FLOOR_PCT" in m.group(0), \
        "the floor is defined but not applied to the tag's highlight"


def test_the_oi_delta_names_its_window():
    seg = panel("flips")
    # Shortened to '%·2h' on 2026-09-08: the longer form pushed the tag row
    # past the card width and wrapped it to a second line. Still labelled.
    assert "%·2h" in seg or "% (2h)" in seg, \
        "an unlabelled OI delta on a page whose OI panel labels all four"


def test_the_price_channel_is_sent_a_real_market_not_a_prefixed_id():
    """'S' + symbol went into data-sym, which /api/live_px queries with, so the
    whole 支撐翻壓力 board stopped ticking and ~40 junk symbols went out every
    5s. Identity and symbol are now separate fields."""
    src = code(read(IDX))
    assert "c.sym || c.id || c.base" in src, \
        "data-sym is back on the id, which is not a market"
    # The board this was found on — 支撐翻壓力's short mirror — was removed on
    # 2026-09-13 (it measured -0.003R, no edge). The RULE it taught outlives it
    # and is what the assertion above holds: every card that prefixes its id to
    # stay unique must still hand the price channel a real market. So the check
    # moves to the boards that still do it.
    for board in ("zones", "flips", "oi"):
        seg = panel(board)
        if "sym:" in seg:
            assert re.search(r"sym:\s*[\w.]+(\.symbol|\s*\|\|)", seg), \
                f"{board} passes something that is not a market as sym"


# ── 隧道上方爆量 ────────────────────────────────────────────────────────────
def test_the_tracked_count_is_the_book_not_the_retain_window():
    """`tracked_n` counts rows inside a 12h window, so a book FULL for 42h
    reported 紀錄有跟 1 beside 同時最多 8 — and beside a 沒空位略過 count that
    only makes sense when it is full."""
    seg = panel("thrust")
    assert "d.live.open" in seg, "the chip is back on the retain-window count"


@pytest.mark.parametrize("card", ["thrust", "vegas", "zones", "flips"])
def test_no_panel_hardcodes_the_tunnel_emas(card):
    """`(p.fast||144) + '/' + (p.slow||169)` asserts a configuration nobody
    reported, and duplicates two env-overridable constants."""
    seg = panel(card)
    assert "||144)" not in seg.replace(" ", "") or "fast" not in seg, \
        f"{card} substitutes a default EMA it never received"


# ── 供需區進場: the headline must be the book, not a superseded replay ───────
def test_the_zones_headline_is_the_live_book_not_the_backtest():
    """It read 「扣成本前 +0.168R · 扣成本後 −0.171R · 實盤已結算 614」 — a per-trade
    figure from a REPLAY next to a count from the LIVE book, which reads as
    −0.171R x 614 ≈ −105R. Those trades actually returned −225.7R, because the
    settled expectancy is −0.360R: 2.1x worse than the number beside the count.
    """
    seg = panel("zones")
    # 2026-09-13: the surface chip is gone at the owner's request, so the rule
    # moved to where the numbers now live — the 實盤紀錄 row of the drawer's
    # grid. The claim it guards is unchanged: the LIVE book's own expectancy is
    # what sits beside the live count, never a replay's.
    i = seg.index("st.exp")
    row = seg[max(0, i - 700):i + 300]
    assert "st.n" in row, "the live row no longer reads the settled book"
    assert "實盤" in row, "the live row is no longer labelled as the live book"
    assert "m.gross" not in row, \
        "the replay's gross figure is back beside the live count"
    assert "m.exp" not in row, \
        "a replay per-trade figure sits next to a live count again"


def test_the_zones_replay_declares_the_bracket_it_was_run_on():
    """MEASURED is a 2R replay and the engine has run 3R since 2026-08-30.
    The arithmetic is the proof: gross = wr x TP_R − (1−wr), and 0.389x2 −
    0.611 = +0.167 matches the stated +0.168, while 3R would give +0.556."""
    import zone_outcomes as ZO
    m = ZO.MEASURED
    assert m.get("bracket_r") == 2.0, "the replay does not say which bracket"
    wr = m["wr"] / 100.0
    gross = m["gross"]["exp"]
    assert abs((wr * m["bracket_r"] - (1 - wr)) - gross) < 0.01, \
        "bracket_r does not reconcile with the stated gross — one of them moved"


def test_every_replay_cut_is_labelled_as_a_replay():
    """The live 實盤 row sits in the SAME grid under the same 期望值 column."""
    seg = panel("zones")
    grid = seg[seg.index("var grid = wolfGrid("):]
    grid = grid[:grid.index("]);")]
    for m in re.finditer(r"cut\('([^']+)'", grid):
        assert m.group(1).startswith("回測"), \
            f"cut {m.group(1)!r} is not marked as a backtest next to a live row"


def test_the_live_row_does_not_invent_outcome_counts():
    """`(st.tp || 0)` printed 「停利 0」 for a tally missing the key — a measured
    zero-win book. And tp+sl never equals n, because expired trades are
    neither, so the row could not be reconciled by anyone reading it."""
    seg = panel("zones")
    assert "(st.tp || 0)" not in seg and "(st.sl || 0)" not in seg
    assert "到期" in seg, "the expired trades are still unaccounted for"
