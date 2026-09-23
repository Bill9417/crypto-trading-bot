"""幣種分析 — the readings must not invent what nobody measured.

Two defects found 2026-09-07 while building the 籌碼集中度 panel, both in the
page that is supposed to be the most precise thing on this site.

THE WRONG SERIES. `read_ls_ratio` was fed `topLongShortPositionRatio` — the
top 20% of accounts by margin balance, their POSITION split — while being
labelled 散戶 and read CONTRARIAN. The three Binance ratio endpoints return
identical field names with different meanings, which is how it survived. The
contrarian rule is written for the crowd ("everyone is 2x long, fade it"), so
pointed at the top-trader series it inverted into "the biggest accounts are
2x long, vote SHORT" — the page faded smart money under a retail label.

FABRICATED ZEROS, the defect this repo has shipped five times. A missing open
-interest history became `oi_pct = 0.0`, and 0.0 is not neutral to `oi_read`:
>= 0 is a BUILD, so "no history" arrived as `longs_opening` and voted LONG. A
missing 24h momentum became `m24 or 0.0` against a BTC baseline of 0.0, so on
a day BTC fell 3% a coin with no reading scored +3% relative strength and
voted LONG again.
"""
import os

import coin_analysis as A

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ── the wrong series ────────────────────────────────────────────────────────
def test_the_contrarian_read_is_pointed_at_the_retail_series():
    """The fetch and the label have to name the same thing."""
    src = open(A.__file__, encoding="utf-8").read()
    body = _code(src[src.index("def _build("):])
    assert "globalLongShortAccountRatio" in body, \
        "the retail read has no retail series to read"
    ls_call = body[body.index("ls = read_ls_ratio("):][:60]
    assert "retail" in ls_call, \
        f"read_ls_ratio is being fed {ls_call!r} — check which series that is"


def test_a_crowded_retail_long_is_read_contrarian_not_followed():
    assert A.read_ls_ratio(2.5)["read"] == A.SHORT
    assert A.read_ls_ratio(0.4)["read"] == A.LONG
    assert A.read_ls_ratio(1.1)["read"] == A.NEUTRAL


def test_the_whale_reading_never_votes():
    """Measured 2026-09-07, 50 coins x 360 days: the signed whale indicator
    scored -0.082%/trade at 24h against a +0.004% matched null, and picking
    the side with it instead of with price turned +0.15% into -0.26%. Same
    posture as read_cvd — shown, never counted."""
    for w, r in ((3.0, 0.4), (0.3, 2.9), (1.0, 1.0), (2.0, 1.9), (0.5, 0.5)):
        assert A.read_whale_ratio(w, r, 1.63, 1.02)["read"] == A.NEUTRAL, \
            f"whale {w}/retail {r} cast a vote"


def test_the_whale_note_carries_the_measurement_that_silenced_it():
    note = A.read_whale_ratio(2.4, 0.6, 1.63, 1.02)["note"]
    assert "只看不投票" in note and "沒有一種贏過隨機進場" in note


# Whale long share, and the coin's own median, as ratios. 1.63 -> 62% long,
# which is the POOLED MEDIAN measured over 228,393 coin-hours.
W_NORM, R_NORM = 1.63, 1.02


def test_half_is_not_the_centre_of_either_series():
    """The defect this whole reader exists to avoid, and it was shipped twice.

    Measured 2026-09-07, 40 coins x 238 days: 92.7% of whale coin-hours sit
    ABOVE a 0.50 long share (crowd 86.4%), pooled whale median 0.619, per-coin
    medians 0.497 to 0.753. So whales at 53% long are not "mildly bullish" —
    against their own centre they are unusually SHORT, and a panel anchored on
    a half prints the sign backwards.
    """
    r = A.read_whale_ratio(1.13, 0.96, W_NORM, R_NORM)      # 53% vs a 62% norm
    assert r["w_share"] < r["w_base"], "fixture broken"
    assert "-9" in r["note"] or "−9" in r["note"], \
        f"a reading 9 points BELOW its own normal was described as {r['note']!r}"
    assert "偏多" not in r["note"].split("　")[0], \
        "a below-normal whale share is being called bullish"


def test_without_a_baseline_it_refuses_to_lean():
    """Falling back to 0.5 is the error; saying nothing is the alternative."""
    r = A.read_whale_ratio(1.13, 0.96, None, None)
    assert r["diverge"] is None and "不判讀" in r["note"]


def test_a_rounding_difference_is_not_a_divergence():
    """Without a deadband the panel shouts 背離 at noise, on most coins."""
    assert A.read_whale_ratio(W_NORM, R_NORM, W_NORM, R_NORM)["diverge"] is False
    assert A.read_whale_ratio(1.65, 1.03, W_NORM, R_NORM)["diverge"] is False
    # ...and a real one still reads as one.
    wide = A.read_whale_ratio(2.40, 0.62, W_NORM, R_NORM)
    assert wide["diverge"] is True and "背離" in wide["note"]


def test_a_reading_off_its_normal_is_never_called_normal():
    """9 points below its own centre sits between the deadband and the wide
    gate, and the else-branch called that 「都在常態內」."""
    note = A.read_whale_ratio(1.13, 0.96, W_NORM, R_NORM)["note"]
    assert "都在常態內" not in note


def test_the_build_actually_passes_the_baselines_through():
    """The reader refuses to lean without a centre, which is only a safeguard
    if the centre is really fetched. Dropping it silently downgrades every
    coin to 沒有基準可比 — a page that looks fine and says nothing."""
    src = open(A.__file__, encoding="utf-8").read()
    body = _code(src[src.index("def _build("):])
    assert "whale_r, whale_base = _ratio(" in body
    assert "retail_r, retail_base = _ratio(" in body
    assert "read_whale_ratio(whale_r, retail_r, whale_base, retail_base)" in body, \
        "the baselines are fetched but not handed to the reader"
    assert "limit=LS_BASE_BARS" in body, \
        "the ratio fetch is back to a single bar — there is no median in one row"
    assert A.LS_BASE_BARS >= 10


def test_the_shipped_divergence_flag_is_not_anchored_on_a_half():
    import market_intel as M
    src = open(M.__file__, encoding="utf-8").read()
    body = _code(src[src.index("def _ls_one("):])
    assert "(wl >= 0.5) != (rl >= 0.5)" not in body, \
        "the ⚠ Diverge chip is back on a centre neither series has"
    assert "DIVERGE_PCT" in body


def test_a_missing_ratio_is_absent_not_neutral():
    r = A.read_whale_ratio(None, 0.9, 1.63, 1.02)
    assert r["gap"] is None and r["diverge"] is None and r["read"] == A.NEUTRAL


# ── fabricated zeros ────────────────────────────────────────────────────────
def test_no_open_interest_history_does_not_vote_long():
    """0.0 is not a neutral value to oi_read: >= 0 is a build."""
    assert A.read_oi(None, 1.2)["read"] == A.NEUTRAL
    assert A.read_oi(0.0, None)["read"] == A.NEUTRAL
    assert A.read_oi(None, None)["state"] is None
    # a real zero reading is still a reading
    assert A.read_oi(0.0, 1.2)["state"] is not None


def test_no_daily_reading_does_not_become_moving_with_btc():
    assert A.read_rs(None, -3.0)["read"] == A.NEUTRAL
    assert A.read_rs(-3.0, None)["diff"] is None
    assert A.read_rs(-3.0, -3.0)["read"] == A.NEUTRAL      # genuinely level
    assert A.read_rs(0.0, -8.0)["read"] == A.LONG          # genuinely strong


def test_no_volume_reports_no_buy_share_rather_than_zero_percent():
    """`taker.get('share') or 0` printed 買 0.0% — a measured-looking zero
    standing in for silence, on exactly the coins with no tape."""
    r = A.read_taker(0.0, 0.0)
    assert "share" in r and r["share"] is None, \
        "the key must exist and be None, or a caller's `or 0` re-invents it"


def _code(text):
    """Source with comments stripped — the fixed patterns are QUOTED in the
    comments that explain them, so a raw grep matches its own tombstone."""
    return "\n".join(ln.split("#")[0] for ln in text.split("\n"))


def test_the_build_passes_none_through_rather_than_zero():
    src = open(A.__file__, encoding="utf-8").read()
    body = _code(src[src.index("def _build("):])
    for bad in ("read_oi(oi_pct, px_1h or 0.0)",
                "read_rs(m24 or 0.0",
                "taker.get('share') or 0",
                "taker.get(\"share\") or 0"):
        assert bad not in body, f"fabricated zero is back: {bad}"


def test_an_all_short_book_is_a_reading_not_a_dash():
    """`if ls['ratio']` was truthiness, so a ratio of exactly 0.0 — every
    account short — rendered as '—', the most extreme reading available shown
    as no reading at all."""
    src = open(A.__file__, encoding="utf-8").read()
    body = _code(src[src.index("factors = ["):])
    assert 'if ls["ratio"] is None' in body or "if ls['ratio'] is None" in body, \
        "the long/short value is still gated on truthiness"
    assert A.read_ls_ratio(0.0)["ratio"] == 0.0
    assert A.read_ls_ratio(0.0)["read"] == A.LONG


# ── the split verdict, and the fold that made the verdict reachable ─────────
def test_a_one_vote_split_does_not_name_a_side(monkeypatch):
    """The banner read 「綜合傾向 · 偏空」 directly above its own explanation,
    「因子分歧，差距 1 票 —— 不算方向」. Two claims, one screen, opposite
    meanings — and the banner is the half people read."""
    src = open(os.path.join(HERE, "coin_analysis.py"), encoding="utf-8").read()
    body = src[src.index('if lean_tier == "split":'):]
    assert '"方向不明"' in body[:200] and '"no clear direction"' in body[:200]
    # and the words still come from the server, not the browser
    page = open(os.path.join(HERE, "templates", "coin.html"), encoding="utf-8").read()
    assert "d.lean_en || d.lean" in page
    assert "'偏空'" not in page.split("function leanWord")[1][:400]


def test_the_verdict_is_rendered_before_the_chart():
    """Measured on a 430px phone: the verdict sat at y=763 behind a 488px
    chart, i.e. below the fold. The one line the page exists to deliver was
    the last thing reachable."""
    page = open(os.path.join(HERE, "templates", "coin.html"), encoding="utf-8").read()
    lean = page.index("class=\"lean ' + leanCls")
    chart = page.index("chart-fold")
    assert lean < chart, "the chart is built before the verdict again"


def test_the_three_tallest_blocks_are_disclosures_on_a_phone():
    """chart 488px + 相關幣種 842px + 爆倉地圖 480px = 1,810px of a 3,405px
    page, all of it below the verdict it was burying."""
    page = open(os.path.join(HERE, "templates", "coin.html"), encoding="utf-8").read()
    assert page.count("window.innerWidth > 760 ? ' open' : ''") >= 3
    assert page.count("fold-h") >= 4


def test_a_canvas_inside_a_closed_fold_is_mounted_when_it_opens():
    """A chart library and a canvas both size themselves from their container,
    and a container inside a closed <details> measures zero — they would draw
    once at 0x0 and never redraw."""
    page = open(os.path.join(HERE, "templates", "coin.html"), encoding="utf-8").read()
    assert "function whenOpen(" in page
    assert "whenOpen('chart-fold'" in page and "whenOpen('liq-card'" in page
    assert "el.dataset.mounted" in page, "opening twice would build two charts"


def test_the_counts_are_labelled_rather_than_shown_as_a_fraction():
    """"0 / 4" beside the words 偏多 / 偏空 reads as a score out of four —
    precisely the weighted number this panel refuses to compute."""
    page = open(os.path.join(HERE, "templates", "coin.html"), encoding="utf-8").read()
    assert "lean-counts" in page
    assert "d.long_count + ' / ' + d.short_count" not in page
