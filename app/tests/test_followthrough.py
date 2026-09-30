"""📮 The alert follow-through ledger — the guards that keep it honest.

This is measurement code that will be used to argue a competitor is wrong, so
the bar is the same one this project applies to its own engines: the null has
to be the right null, absent has to stay absent, and the verdict must not
claim more than a 12-rotation rank can support.
"""
import os
import time

import pytest

import followthrough as F

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(HERE, "templates", "receipts.html")


def _page():
    with open(PAGE, encoding="utf-8") as f:
        return f.read()


def _store():
    return {"rows": [], "since": 0.0}


def _bars(n=600, start=100.0, step=0.0, t0=1_700_000_000.0):
    """Flat or linear bars on the module's own timeframe."""
    return [(t0 + i * F.TF_SEC, start + i * step) for i in range(n)]


# ── recording ───────────────────────────────────────────────────────────────
def test_an_alert_with_no_price_is_refused():
    """No anchor = nothing to measure against. Recording it would inflate the
    denominator with rows that can never produce an answer."""
    st = _store()
    assert F.note("oi_radar", "AAAUSDT", None, 1, store=st) is False
    assert F.note("oi_radar", "AAAUSDT", 0, 1, store=st) is False
    assert F.note("oi_radar", "", 5.0, 1, store=st) is False
    assert st["rows"] == []


def test_the_same_coin_and_detector_is_not_booked_twice_in_one_hour():
    """A coin that sits over the gate for an hour books one row, not twelve.
    Without this its outcome is counted once per sweep."""
    st = _store()
    t = 1_700_000_000.0
    assert F.note("oi_radar", "AAAUSDT", 1.0, 1, ts=t, store=st) is True
    assert F.note("oi_radar", "AAAUSDT", 1.0, 1, ts=t + 60, store=st) is False
    assert len(st["rows"]) == 1


def test_a_different_detector_on_the_same_coin_is_its_own_row():
    st = _store()
    t = 1_700_000_000.0
    assert F.note("oi_radar", "AAAUSDT", 1.0, 1, ts=t, store=st) is True
    assert F.note("mover", "AAAUSDT", 1.0, 1, ts=t, store=st) is True
    assert len(st["rows"]) == 2


# ── the fabricated-zero family ──────────────────────────────────────────────
def test_an_alert_with_no_direction_is_recorded_and_never_scored():
    """Direction 0 means the detector made NO claim. Scoring it as 0.0% would
    assert the price did not move — this repo's most-repeated bug."""
    st = _store()
    F.note("whale", "BTC", 100.0, 0, ts=_bars()[0][0], store=st)
    row = st["rows"][0]
    F._score_row(row, _bars(step=1.0), _bars()[0][0] + 100 * 3600)
    for h in F.HORIZONS:
        assert row.get(f"r_{h:g}h") is None, "an unclaimed direction was scored"
        # the raw move IS recorded — the price did something, we just do not
        # get to call it right or wrong
        assert row.get(f"r_{h:g}h_raw") is not None
    s = F.stats("whale", hours=1, store=st)
    assert s["n"] == 0 and s["n_no_direction"] == 1


def test_a_horizon_with_no_price_data_is_marked_not_zeroed():
    st = _store()
    t0 = 1_800_000_000.0                       # outside the bar series
    F.note("oi_radar", "AAAUSDT", 1.0, 1, ts=t0, store=st)
    row = st["rows"][0]
    F._score_row(row, _bars(), t0 + 100 * 3600)
    for h in F.HORIZONS:
        assert row.get(f"r_{h:g}h") is None
        assert row.get(f"r_{h:g}h_x") is True, "unmeasurable was not marked"
    assert F.stats("oi_radar", hours=1, store=st)["n_unmeasurable"] == 1


def test_a_row_too_new_to_score_is_not_marked_unmeasurable():
    """"Not yet" and "never" are different states and only one of them means
    the detector could not be read."""
    st = _store()
    now = time.time()
    F.note("oi_radar", "AAAUSDT", 1.0, 1, ts=now, store=st)
    s = F.stats("oi_radar", hours=1, store=st)
    assert s["n_waiting"] == 1 and s["n_unmeasurable"] == 0


# ── the settler livelock ────────────────────────────────────────────────────
def test_a_row_is_due_only_when_a_horizon_has_actually_arrived():
    """The bug this replaced: `due` asked "older than the SHORTEST horizon",
    which every row past 1h answers yes to forever. The settler re-fetched the
    same forty symbols for thirty passes while `pending` sat at 140 and rows
    41+ never got their 1h reading at all."""
    now = time.time()
    row = {"ts": now - 30 * 60, "done": False}
    assert F._due(row, now) is False, "due before any horizon arrived"
    row = {"ts": now - 2 * 3600, "done": False}
    assert F._due(row, now) is True
    row["r_1h_raw"] = 0.5                       # 1h answered, 4h not yet due
    assert F._due(row, now) is False


def test_a_directionless_row_stops_being_due_once_answered():
    """Same livelock, one branch over: a direction-0 row never receives a
    signed r_* value, so a `due` test keyed on that field never lets go."""
    now = time.time()
    row = {"ts": now - 100 * 3600, "done": False, "dir": 0}
    assert F._due(row, now) is True
    for h in F.HORIZONS:
        row[f"r_{h:g}h_raw"] = 0.1
    assert F._due(row, now) is False


def test_settling_marks_done_only_when_every_horizon_is_resolved():
    st = _store()
    t0 = _bars()[0][0]
    F.note("oi_radar", "AAAUSDT", 100.0, 1, ts=t0, store=st)
    row = st["rows"][0]
    assert F._score_row(row, _bars(step=0.1), t0 + 2 * 3600) is False
    assert F._score_row(row, _bars(step=0.1), t0 + 100 * 3600) is True


# ── the null ────────────────────────────────────────────────────────────────
def test_the_null_is_a_rotation_of_the_whole_schedule_not_a_reshuffle():
    """Alerts cluster: one dump fires forty rows in a minute. Forty rows
    observing the same hour are not forty independent observations, and a null
    drawing forty INDEPENDENT random hours has far less variance than the real
    sample — noise then reads as significance.

    Rotation j must therefore be sample j from EVERY row, so the whole
    schedule slides together and the clustering survives.
    """
    src = open(os.path.join(HERE, "followthrough.py"), encoding="utf-8").read()
    fn = src[src.index("def stats("):src.index("def board(")]
    assert "r[nk][j] for r in scored" in fn, \
        "the null no longer takes the same sample index from every row"
    assert "random" not in fn.lower(), "a reshuffle crept back into the null"


def test_each_row_stores_one_null_sample_per_rotation():
    st = _store()
    t0 = _bars()[0][0] + F.ROTATIONS * F.LAG_H * 3600.0
    F.note("oi_radar", "AAAUSDT", 100.0, 1, ts=t0, store=st)
    row = st["rows"][0]
    F._score_row(row, _bars(n=900, step=0.05), t0 + 100 * 3600)
    samples = row.get(f"n_{min(F.HORIZONS):g}h")
    assert isinstance(samples, list) and len(samples) == F.ROTATIONS
    assert any(x is not None for x in samples)


def test_the_null_is_signed_the_same_way_as_the_real_reading():
    """A short call scored against a long null would show an 'edge' equal to
    twice the market's drift."""
    st = _store()
    t0 = _bars()[0][0] + F.ROTATIONS * F.LAG_H * 3600.0
    bars = _bars(n=900, step=0.05)              # steadily rising
    F.note("oi_radar", "AAAUSDT", 100.0, -1, ts=t0, store=st)   # a SHORT call
    row = st["rows"][0]
    F._score_row(row, bars, t0 + 100 * 3600)
    h = min(F.HORIZONS)
    assert row[f"r_{h:g}h"] < 0, "a short call in a rising market scored positive"
    assert all(x < 0 for x in row[f"n_{h:g}h"] if x is not None), \
        "the null kept the long sign while the real reading was short"


def test_a_rotation_missing_from_most_rows_is_dropped_not_padded():
    """A row short of history must weaken that rotation only, never silently
    shrink every one of them."""
    st = _store()
    st["rows"] = [{"kind": "k", "ts": 1, "dir": 1, "r_1h": 1.0,
                   "n_1h": [0.0] * F.ROTATIONS} for _ in range(40)]
    st["rows"][0]["n_1h"] = [None] * F.ROTATIONS
    s = F.stats("k", hours=1, store=st)
    assert s["rotations"] == F.ROTATIONS


# ── the verdict ─────────────────────────────────────────────────────────────
def test_beating_every_rotation_is_only_ever_PROBABLY_positive():
    """12 rotations is a resolution of 1/13 ≈ 7.7%. "positive" would claim a
    precision the rank cannot support."""
    assert F._verdict(F.ROTATIONS, F.ROTATIONS, 500) == "probably positive"
    assert F._verdict(0, F.ROTATIONS, 500) == "probably negative"
    assert F._verdict(6, F.ROTATIONS, 500) == "no edge"


def test_a_small_sample_gets_no_verdict_at_all():
    assert F._verdict(F.ROTATIONS, F.ROTATIONS, 5) == "too few"
    assert F._verdict(F.ROTATIONS, 2, 500) == "too few"


def test_the_verdict_words_come_from_reality_not_from_this_module():
    import reality
    st = _store()
    st["rows"] = [{"kind": "k", "ts": 1, "dir": 1, "r_1h": 5.0,
                   "n_1h": [0.0] * F.ROTATIONS} for _ in range(60)]
    s = F.stats("k", hours=1, store=st)
    assert (s["zh"], s["en"]) == reality.short_words(s["tag"])


def test_the_edge_is_real_minus_null_and_nothing_else():
    st = _store()
    st["rows"] = [{"kind": "k", "ts": 1, "dir": 1, "r_1h": 2.0,
                   "n_1h": [1.0] * F.ROTATIONS} for _ in range(50)]
    s = F.stats("k", hours=1, store=st)
    assert s["mean"] == 2.0 and s["null_mean"] == 1.0 and s["edge"] == 1.0


# ── symbol resolution ───────────────────────────────────────────────────────
class _Ex:
    markets = {"COTI/USDT:USDT": {}, "BTC/USDT:USDT": {}}
    markets_by_id = {"COTIUSDT": [{"symbol": "COTI/USDT:USDT", "swap": True}]}

    def load_markets(self):
        return self.markets


def test_a_raw_exchange_id_resolves_through_the_venues_own_map():
    """crowd_radar talks to fapi.binance.com directly and stores "COTIUSDT".
    Chopping the quote off by hand gets the first coin-margined pair wrong."""
    assert F.market_symbol(_Ex(), "COTIUSDT") == "COTI/USDT:USDT"
    assert F.market_symbol(_Ex(), "BTC") == "BTC/USDT:USDT"
    assert F.market_symbol(_Ex(), "BTC/USDT:USDT") == "BTC/USDT:USDT"
    # A unified symbol this venue does NOT list is not a symbol here either.
    # It used to be returned unchecked; its fetch then failed on every pass
    # and 301 such rows sat open at the head of the settle queue (2026-10-01).
    assert F.market_symbol(_Ex(), "SOL/USDT:USDT") is None


def test_a_base_this_venue_does_not_list_resolves_to_nothing():
    """The whale feed follows Hyperliquid and names coins that may not exist
    here. Guessing "<base>/USDT:USDT" and trusting it is the move that once
    sized a live order 344x wrong — a ticker is not an asset ID across venues."""
    assert F.market_symbol(_Ex(), "NOTACOIN") is None
    assert F.market_symbol(_Ex(), "") is None


def test_the_id_map_prefers_the_perpetual_when_an_id_is_shared():
    class E(_Ex):
        markets_by_id = {"XUSDT": [{"symbol": "X/USDT", "swap": False},
                                   {"symbol": "X/USDT:USDT", "swap": True}]}
    assert F.market_symbol(E(), "XUSDT") == "X/USDT:USDT"


# ── the board ───────────────────────────────────────────────────────────────
def test_the_default_horizon_is_one_that_has_data():
    """The page opened on the LONGEST horizon and showed an empty board while
    the ledger held 140 scored rows — every alert was younger than 24h. That
    reads as "this does not work", which is a different claim from "not enough
    time has passed"."""
    st = _store()
    st["rows"] = [{"kind": "k", "ts": 1, "dir": 1, "r_1h": 1.0} for _ in range(9)]
    assert F.best_horizon(st) == 1.0


def test_a_card_shows_the_resolved_base_not_the_raw_id():
    st = _store()
    st["rows"] = [{"kind": "oi_radar", "ts": 1, "dir": 1, "symbol": "COTIUSDT",
                   "msym": "COTI/USDT:USDT", "px": 1.0, "meta": {}}]
    assert F.recent(store=st)[0]["base"] == "COTI"


def test_live_move_needs_a_direction_and_an_anchor():
    assert F.live_move({"px": 100.0, "dir": 1}, 110.0) == 10.0
    assert F.live_move({"px": 100.0, "dir": -1}, 110.0) == -10.0
    assert F.live_move({"px": 100.0, "dir": 0}, 110.0) is None
    assert F.live_move({"px": None, "dir": 1}, 110.0) is None


def test_pruning_drops_settled_rows_before_unsettled_ones(tmp_path):
    """An unsettled row still owes an answer and is never dropped for age.

    Writes into tmp_path, NOT /dev/null: save() does os.replace(tmp, path), so
    pointing it at the device node would replace /dev/null with a regular file
    for the whole machine. It only failed harmlessly here because /dev is
    root-owned and save() swallows write errors.
    """
    st = {"since": 0.0, "rows":
          [{"key": f"s{i}", "done": True, "ts": i} for i in range(F.KEEP + 50)]
          + [{"key": "live", "done": False, "ts": 0}]}
    F.save(st, path=str(tmp_path / "ft.json"))
    assert any(r["key"] == "live" for r in st["rows"])
    assert len(st["rows"]) <= F.KEEP


# ── the page ────────────────────────────────────────────────────────────────
def test_the_page_shows_the_null_beside_the_real_number_not_below_it():
    """The comparison IS the content. A layout that made the real number big
    and the null a footnote would be the rival's page with extra steps."""
    html = _page()
    assert ".r-vs { display: grid; grid-template-columns: 1fr 1fr 1fr" in html
    js = html[html.index("<script>"):]
    assert "s.null_mean" in js and "s.edge" in js and "s.mean" in js


def test_the_page_prints_the_rank_rather_than_summarising_it():
    js = _page()
    assert "s.beat" in js and "s.rotations" in js
    assert "beat ' + s.beat" in js or "s.beat + '/' + s.rotations" in js


def test_the_page_says_the_verdict_is_a_rank_and_not_a_probability():
    html = _page()
    assert "p 值" in html and "p-value" in html
    for banned in ("機率", "significance", "statistically"):
        assert banned not in html, f"the page claims {banned}"


def test_the_page_states_the_card_cap():
    """A silently truncated list reads as "that is all of them"."""
    js = _page()
    assert "recent_of" in js


def test_the_page_and_its_api_answer():
    import app
    was = app.app.config.get("LOGIN_DISABLED", False)
    app.app.config["LOGIN_DISABLED"] = True
    try:
        with app.app.test_client() as c:
            assert c.get("/receipts").status_code == 200
            d = c.get("/api/followthrough").get_json()
            for k in ("kinds", "recent", "by_horizon", "horizons"):
                assert k in d
    finally:
        app.app.config["LOGIN_DISABLED"] = was


def test_the_detectors_that_already_have_a_book_are_not_double_recorded():
    """zones, flips, S2 and S5-S8 each own an outcome book. A second,
    differently-computed record of the same signal is the drift this project
    keeps paying for."""
    for mod in ("zones.py", "breakout_flip.py", "vol_thrust.py",
                "strategy5_scan.py", "strategy6_scan.py", "strategy7_scan.py"):
        src = open(os.path.join(HERE, mod), encoding="utf-8").read()
        assert "followthrough.note(" not in src, f"{mod} double-records"


def test_the_alert_only_detectors_are_wired():
    wired = {"crowd_radar.py": "oi_radar", "whale_tracker.py": "whale",
             "strategy2_scanner.py": "mover"}
    for mod, kind in wired.items():
        src = open(os.path.join(HERE, mod), encoding="utf-8").read()
        assert "followthrough" in src, f"{mod} records nothing"
        assert f'"{kind}"' in src, f"{mod} does not record as {kind}"


def test_a_ledger_failure_never_stops_an_alert(monkeypatch):
    """A ledger line is bookkeeping. Losing one must not interfere with an
    alert that was about to go out."""
    for mod in ("crowd_radar.py", "whale_tracker.py", "strategy2_scanner.py"):
        src = open(os.path.join(HERE, mod), encoding="utf-8").read()
        i = src.index("followthrough")
        window = src[max(0, i - 500):i + 700]
        assert "except Exception" in window, f"{mod} has no guard around the note"


@pytest.mark.parametrize("kind", ["oi_radar", "whale", "mover"])
def test_every_wired_kind_has_a_display_name(kind):
    zh, en = F.label(kind)
    assert zh and en and zh != kind


# ── the weighted-composite study (labs/rival_score.py → /reality) ───────────
def test_the_composite_verdict_uses_the_day_clustered_interval():
    """The hourly interval says every variant is significant; the day-level
    one says none of them are. Consecutive hours hold largely the SAME top
    five, so the hourly reading counts one trade many times."""
    import reality
    src = open(os.path.join(HERE, "reality.py"), encoding="utf-8").read()
    fn = src[src.index("def composite_study("):]
    assert "day_ci" in fn and "tag_from_ci" in fn
    body = fn[fn.index("tag_from_ci"):fn.index("tag_from_ci") + 160]
    assert "lo, hi" in body, "the verdict is not built from the clustered bounds"
    assert reality.COMPOSITE_FILE.endswith("composite_score_study.json")


def test_the_study_reports_a_median_beside_every_mean():
    """A mean many times its own median is carried by a tail. Printing only
    the mean is how a lottery ticket reads as an edge."""
    import reality
    s = reality.composite_study()
    if not s.get("variants"):
        pytest.skip("study has not been run")
    for v in s["variants"]:
        assert "median" in v and "edge" in v


def test_no_variant_of_the_rebuilt_score_is_sold_as_an_edge():
    """If this ever fails, the study found something and the page copy that
    says otherwise has to change with it — not the other way round."""
    import reality
    s = reality.composite_study()
    if not s.get("variants"):
        pytest.skip("study has not been run")
    for v in s["variants"]:
        assert v["lo"] is None or v["lo"] <= 0 <= v["hi"], \
            f"{v['key']} now clears zero — the landing page claim is stale"


def test_the_landing_page_claims_match_the_stored_study():
    """The public page states "八個版本的信賴區間全都跨過零" and "完整加權分數
    還輸給只看 24 小時漲幅". Both are checkable, and a marketing line that
    outlives its measurement is the drift this project keeps paying for."""
    import reality
    s = reality.composite_study()
    if not s.get("variants"):
        pytest.skip("study has not been run")
    page = open(os.path.join(HERE, "templates", "welcome.html"),
                encoding="utf-8").read()
    assert "全都跨過零" in page
    assert str(len(s["variants"])) + "個版本" in page.replace(" ", "") or \
        "八個版本" in page
    full = next(v for v in s["variants"] if v["key"].startswith("composite"))
    mom = next(v for v in s["variants"] if v["key"] == "only mom_24h")
    assert full["edge"] < mom["edge"], \
        "the composite now beats 24h momentum — the landing page claim is stale"


def test_the_landing_page_states_the_window_it_measured():
    """21 days is one regime. A finding published without its window is a
    stronger claim than the data supports."""
    page = open(os.path.join(HERE, "templates", "welcome.html"),
                encoding="utf-8").read()
    assert "21 天" in page and "只有一種盤" in page


def test_the_study_does_not_name_a_competitor_on_a_public_page():
    """The finding is about a METHOD — additive scorecards are the dominant
    shape in this market. Naming a company on a public page is a business
    decision, not a code one, and it is not mine to make."""
    for f in ("templates/welcome.html", "templates/reality.html", "reality.py"):
        src = open(os.path.join(HERE, f), encoding="utf-8").read()
        for name in ("數據獵手", "datahunter", "DataHunter"):
            assert name not in src, f"{f} names a competitor"
