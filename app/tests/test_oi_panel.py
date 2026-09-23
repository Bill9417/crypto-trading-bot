"""🐋 OI 異常 — two times, two sides, and a price that is really live.

Three properties the owner asked for, each of which had a reason it was
missing rather than a reason it was wrong:

1. TWO TIMES. A coin alerts more than once — measured on 2026-09-11, FOURTEEN
   of the twenty rows on the board had, with runs up to eleven hours and one
   coin (LSK) firing fifteen times. The dashboard card printed only the FIRST
   alert and /market's table printed only the NEWEST, so on either page a run
   that started six hours ago and is still firing looked identical to one that
   started six hours ago and went quiet five hours ago. Those are opposite
   situations.

2. TWO SIDES. Long builds outnumber short ones about 5.4 to 1, so in a single
   FIFO strip a short build is scrolled off the end within hours. `balanced()`
   held a third of the slots for the short side, which fixed the symptom — the
   rows were present — and left them interleaved, where finding them meant
   reading every card's colour.

3. A PRICE THAT IS REALLY LIVE. The shared ticker snapshot serves a stale
   reading immediately and refreshes behind it, which is what keeps a page load
   off the exchange. So 「即時價格」 could be a minute old with a pulsing dot
   beside it and nothing saying so — the same fabrication as printing 0 for a
   value nobody measured.
"""
import os
import re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IDX = os.path.join(HERE, "templates", "index.html")
MKT = os.path.join(HERE, "templates", "market.html")


def _src(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _oi_block(src):
    """Just the OI panel's script, so a match somewhere else on a 7,000-line
    page cannot stand in for the thing being checked."""
    i = src.index('data-card="oi"')
    return src[i:src.index("wolfLive('oi'", i)]


# ── 1. both times ───────────────────────────────────────────────────────────

def test_the_dashboard_card_shows_the_first_alert_and_the_newest():
    b = _oi_block(_src(IDX))
    # Anchored on the two lines that BUILD them, not on the words appearing
    # anywhere in a 250-line block: 首次警報 is also the anchor-price label, so
    # a looser match passed with the age label deleted.
    age = re.search(r"age:\s*(.+?),\s*\n", b)
    assert age, "the card no longer sets an age at all"
    assert "first_ts" in age.group(1), "the age slot is not the FIRST alert"
    assert "首次 " in age.group(1) and "first " in age.group(1), \
        "the first-alert time carries no label to tell it from the newest"
    last = re.search(r"sig-last[^;]+?wolfAgo\(r\.ts\)", b, re.S)
    assert last, "the newest alert is not rendered beside the count"
    assert "最新 " in last.group(0) and "latest " in last.group(0), \
        "the newest-alert chip carries no label"


def test_a_single_alert_prints_one_time_not_the_same_one_twice():
    """"first 20m · latest 20m" is one fact twice, and a number printed twice
    reads as two findings."""
    b = _oi_block(_src(IDX))
    assert re.search(r"var multi = .*hits.*> 1", b), \
        "nothing gates the second time on there BEING a second alert"
    assert "multi ?" in b, "the labels are not conditional on it"


def test_the_market_table_shows_both_times_too():
    """It printed the opposite half of the pair from the dashboard."""
    m = _src(MKT)
    assert "首次 / 最新" in m, "the column still claims to hold one time"
    assert 'data-ts="{{ r.first_ts or r.ts }}"' in m, "the first alert is missing"
    assert re.search(r'data-ts="\{\{ r\.ts \}\}"[^>]*data-label="最新', m), \
        "the newest alert is missing"


def test_the_market_label_survives_the_repaint():
    """The cell repaints on a timer and textContent would wipe a label written
    beside it — which is how a labelled cell silently loses its label sixty
    seconds after the page loads."""
    m = _src(MKT)
    assert "el.dataset.label" in m, "the label is not read back on repaint"


# ── 2. both sides ───────────────────────────────────────────────────────────

def test_the_board_is_split_by_side():
    b = _oi_block(_src(IDX))
    assert "oi-side" in b and "['bull', 'bear']" in b, \
        "the strip is not split into a long and a short side"
    assert "偏多" in b and "偏空" in b
    assert "Bullish" in b and "Bearish" in b, "the split is not bilingual"


def test_the_side_is_what_the_move_means_for_price_not_the_sign_of_oi():
    """Shorts piling in is a bearish build even though OI ROSE, and shorts
    covering is bullish even though OI FELL. Splitting on the sign of the OI
    number would put those two on the wrong side of the board."""
    b = _oi_block(_src(IDX))
    assert "m.bull === want" in b, "the split does not use the READ table's side"
    src = _src(IDX)
    for state, bull in (("longs_opening", "true"), ("shorts_closing", "true"),
                        ("shorts_opening", "false"), ("longs_closing", "false")):
        assert re.search(state + r":\s*\{[^}]*bull:\s*" + bull, src), \
            f"{state} is no longer classified as bull:{bull}"


def test_each_side_states_how_many_it_is_not_showing():
    """"14" where the truth is "14 of 34" is the same claim as "that is all of
    them".

    The API now sends the WHOLE board, so on a normal render the two numbers
    agree and only one is printed. The disclosure has to survive anyway: a
    caller can still pass a limit, and a board that silently shows a subset is
    the failure this exists for."""
    b = _oi_block(_src(IDX))
    assert "d.bull_n" in b and "d.bear_n" in b, "the true counts are not read"
    assert re.search(r"total\s*!==\s*mine\.length[^;]*' / ' \+ total", b), \
        "a side that is showing fewer rows than exist does not say so"


def test_the_board_sends_every_row_and_hides_the_overflow_in_the_browser():
    """「點開看全部」 could not show anything while the cap was server-side: the
    cards it counted had never been built. Owner: 「in the OI i wanna have a
    whole complete data if it possible」."""
    import crowd_radar
    import inspect
    src = inspect.getsource(crowd_radar.web_view)
    assert "limit: int = None" in src, "web_view still caps by default"
    assert "eps if limit is None else balanced" in src, \
        "the uncapped path is gone"
    b = _oi_block(_src(IDX))
    assert "wolfCapped(" in b, "the strip does not use the render-all-hide-rest helper"
    assert "OI_CAP" in b, "there is no visible cap at all"


# ── 3. a live price that is really live ─────────────────────────────────────

def test_the_live_dot_stops_claiming_live_when_the_quote_is_old():
    src = _src(IDX)
    assert "window.wolfPaintPrices = function (cards, px, age)" in src, \
        "the painter never receives the snapshot age"
    assert "classList.toggle('stale', stale)" in src, \
        "a stale quote still gets a pulsing live dot"
    assert re.search(r"\.sig-dot\.stale\s*\{[^}]*animation:\s*none", src), \
        "the stale dot still animates"


def test_the_dot_states_the_age_it_is_claiming():
    src = _src(IDX)
    assert "dot.title" in src and "wolfAgoSec" in src, \
        "the quote age is not stated anywhere the reader can reach it"


def test_a_board_that_re_renders_asks_for_the_real_price_immediately():
    """The OI list polls every three minutes; its own response carries a price
    that old. Without this the card shows it — under a label reading 即時 —
    until the next five-second tick."""
    src = _src(IDX)
    assert "window.wolfPriceTickSoon" in src, "no immediate re-tick exists"
    assert "_tickSoon" in src, "the re-tick is not debounced, so N boards = N requests"
    assert "wolfPriceTickSoon()" in _oi_block(src), \
        "the OI board does not ask for a fresh price after it re-renders"
