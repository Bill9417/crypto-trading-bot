"""📒 The trade log and the variant replay.

Asked for 2026-08-22: a page listing every trade in two versions — take
everything, versus skip a setup with resistance overhead — with a full log for
both.

THE LOAD-BEARING IDEA, and the one that is easy to get wrong: Type 2 is NOT
Type 1's log with the ceiling rows removed. A book holding 8 positions at once
DECLINES what fires while it is full — the flip book had declined 824 signals
against 82 taken. Skipping a ceiling setup FREES A SLOT, so a later setup that
Type 1 had to decline gets taken instead. The two rule-sets hold different
portfolios and neither is a subset of the other.

That is why the log is uncapped and the filters run at read time, and it is
what most of this file tests.
"""
import os

import pytest

import strategy4_outcomes as S4O
import trade_log as L
import trade_log as TL

BASE_TS = 1_700_000_000.0


def _sig(sym="A", ts=1, blue=True, entry=10.0, sl=9.0, tp=12.0):
    return {"symbol": f"{sym}/USDT:USDT", "base": sym, "ts": ts,
            "blue_sky": blue, "room_pct": None if blue else 3.2, "touches": 3,
            "plan": {"entry": entry, "sl": sl, "tp": tp, "stop_pct": 10.0,
                     "rr": 2.0, "side": "long"}}


def _row(key, seg, fired, exit_ts=None, r=None, outcome=None):
    """entry 10 → tp 12, so the target is +20%: a ceiling at +5% is in the way
    and one at +30% is not."""
    blue = {"blue": True, "ceiling": False}.get(seg)
    return {"key": key, "source": "flip", "symbol": f"{key}/USDT:USDT",
            "base": key, "side": "long", "segment": seg,
            "blue_sky": blue, "room_pct": None if blue is not False else 5.0,
            "entry": 10.0, "sl": 9.0, "tp": 12.0, "stop_pct": 10.0,
            "fired_ts": fired, "exit_ts": exit_ts, "r": r,
            "r_gross": r, "cost_r": 0.0, "outcome": outcome}


# ── the log records everything ───────────────────────────────────────────────
def test_it_records_far_past_the_capacity_cap():
    """The whole reason this file exists. flip_outcomes stops at 8 and the
    trades a different rule would have taken instead are never settled, so its
    book cannot answer the question."""
    st = L._blank()
    for i in range(30):
        assert L.record(_sig(f"S{i}", ts=i), "flip", st, BASE_TS + i) is True
    assert len(st["rows"]) == 30 > L.MAX_CONCURRENT


def test_the_same_bar_is_never_logged_twice():
    st = L._blank()
    assert L.record(_sig("A", ts=7), "flip", st, BASE_TS) is True
    assert L.record(_sig("A", ts=7), "flip", st, BASE_TS + 999) is False
    assert L.record(_sig("A", ts=8), "flip", st, BASE_TS + 999) is True


def test_a_signal_with_no_plan_is_refused():
    """No entry/stop/target means nothing to replay. Logging it would put a
    row in the book that can never be scored."""
    st = L._blank()
    bad = _sig("A")
    bad["plan"] = {}
    assert L.record(bad, "flip", st, BASE_TS) is False
    assert st["rows"] == []


def test_the_row_carries_what_the_filters_key_on():
    """A field not stored at record time cannot be filtered on later, and
    back-filling it is impossible once the bar is gone."""
    st = L._blank()
    L.record(_sig("A", blue=False), "flip", st, BASE_TS)
    r = st["rows"][0]
    assert r["segment"] == "ceiling" and r["blue_sky"] is False
    for f in ("entry", "sl", "tp", "stop_pct", "bar_ts", "fired_ts", "source"):
        assert r.get(f) is not None, f
    # unsettled fields exist as None so a row's shape never changes
    for f in ("outcome", "exit_price", "exit_ts", "r", "cost_r"):
        assert f in r and r[f] is None


def test_since_is_stamped_once():
    """The page states when the log starts, because everything the capped book
    declined BEFORE that was never settled and cannot be recovered."""
    st = L._blank()
    L.record(_sig("A", ts=1), "flip", st, BASE_TS)
    L.record(_sig("B", ts=2), "flip", st, BASE_TS + 500)
    assert st["since"] == BASE_TS


# ── the replay ───────────────────────────────────────────────────────────────
def test_skipping_a_setup_frees_its_slot_for_a_later_one():
    """THE test. With one slot: A (ceiling) hogs it and B is declined; filter A
    out and B gets in. Neither run is a subset of the other."""
    rows = [_row("A", "ceiling", 0, 100, -1.0, "sl"),
            _row("B", "blue", 10, 200, 2.0, "tp"),
            _row("C", "blue", 150, 300, 2.0, "tp")]
    take_all = L.replay(rows, keep=L.VARIANTS["all"]["keep"], max_concurrent=1)
    blue_only = L.replay(rows, keep=L.VARIANTS["blue_only"]["keep"],
                         max_concurrent=1)
    a = {r["key"] for r in take_all["taken"]}
    b = {r["key"] for r in blue_only["taken"]}
    assert a == {"A", "C"} and b == {"B"}
    assert b - a, "the filtered run took nothing the unfiltered run could not"
    assert a - b


def test_the_reason_a_signal_was_declined_is_recorded():
    """'the rule skipped it' and 'there was no room' are different facts, and
    only one of them is about the strategy."""
    rows = [_row("A", "ceiling", 0, 100), _row("B", "blue", 1, 100),
            _row("C", "blue", 2, 100)]
    res = L.replay(rows, keep=L.VARIANTS["blue_only"]["keep"], max_concurrent=1)
    why = {r["key"]: r["skipped_because"] for r in res["skipped"]}
    assert why == {"A": "filter", "C": "no_slot"}


def test_a_slot_is_returned_when_its_trade_closes():
    rows = [_row("A", "blue", 0, 50), _row("B", "blue", 60, 100)]
    res = L.replay(rows, max_concurrent=1)
    assert [r["key"] for r in res["taken"]] == ["A", "B"]


def test_an_unsettled_trade_holds_its_slot():
    """Capacity you have not got back is capacity you have not got. Treating
    an open position as free would let the replay take trades a real account
    could not have."""
    rows = [_row("A", "blue", 0, None), _row("B", "blue", 10, 100)]
    res = L.replay(rows, max_concurrent=1)
    assert [r["key"] for r in res["taken"]] == ["A"]
    assert res["skipped"][0]["skipped_because"] == "no_slot"


def test_signals_are_replayed_in_fire_order_whatever_order_they_are_stored():
    rows = [_row("C", "blue", 300, 400), _row("A", "blue", 0, 100),
            _row("B", "blue", 150, 250)]
    res = L.replay(rows, max_concurrent=1)
    assert [r["key"] for r in res["taken"]] == ["A", "B", "C"]


# ── the arithmetic ───────────────────────────────────────────────────────────
def test_only_settled_trades_score():
    """An open trade has no result; counting it as a zero would be an outcome
    nobody observed."""
    st = L.stats([_row("A", "blue", 0, 100, 2.0, "tp"),
                  _row("B", "blue", 1, None)])
    assert st["n"] == 1 and st["open"] == 1
    assert st["exp"] == 2.0


def test_an_empty_book_reports_none_rather_than_zero():
    st = L.stats([])
    assert st["n"] == 0
    assert st["exp"] is None and st["net"] is None and st["wr"] is None


def test_the_interval_needs_more_than_one_trade():
    assert L.stats([_row("A", "blue", 0, 1, 2.0, "tp")])["ci"] is None
    two = L.stats([_row("A", "blue", 0, 1, 2.0, "tp"),
                   _row("B", "blue", 2, 3, -1.0, "sl")])
    assert two["ci"] and two["ci"][0] < two["exp"] < two["ci"][1]


# ── the board ────────────────────────────────────────────────────────────────
def _seed(monkeypatch, tmp_path, rows):
    monkeypatch.setattr(L, "STORE_FILE", str(tmp_path / "log.json"))
    L.save({"rows": rows, "since": 0.0})


def test_the_board_computes_every_variant_from_the_same_rows(monkeypatch,
                                                             tmp_path):
    rows = [_row("A", "ceiling", 0, 100, -1.0, "sl"),
            _row("B", "blue", 10, 200, 2.0, "tp")]
    _seed(monkeypatch, tmp_path, rows)
    b = L.board()
    assert set(b["variants"]) == set(L.VARIANTS)
    for v in b["variants"].values():
        assert "stats" in v and "trades" in v and "skipped" in v


def test_the_board_reports_how_the_rule_sets_differ(monkeypatch, tmp_path):
    """The only reason to run several is the difference, so the page states it
    rather than leaving it to be worked out from three lists."""
    rows = [_row("A", "ceiling", 0, 100, -1.0, "sl"),
            _row("B", "blue", 10, 200, 2.0, "tp")]
    rows[1]["stop_pct"] = 2.0
    _seed(monkeypatch, tmp_path, rows)
    monkeypatch.setattr(L, "MAX_CONCURRENT", 1)
    only = {d["variant"]: d["only"] for d in L.board()["differences"]}
    assert set(only) == set(L.VARIANTS)
    assert only["all"] >= 1, "the ceiling trade only `all` took is not counted"


def test_the_board_scopes_to_one_detector(monkeypatch, tmp_path):
    """Two detectors have different setups, stops and hit rates. A combined
    expectancy is an average over two populations, not a result for either."""
    rows = [_row("A", "blue", 0, 100, 2.0, "tp"),
            {**_row("Z", "blue", 5, 100, -1.0, "sl"), "source": "zone"}]
    _seed(monkeypatch, tmp_path, rows)
    assert L.board(source="flip")["logged"] == 1
    assert L.board(source="zone")["logged"] == 1
    assert L.board()["logged"] == 2
    assert L.board()["sources"] == {"flip": 1, "zone": 1}


def test_trades_are_newest_first(monkeypatch, tmp_path):
    rows = [_row("A", "blue", 0, 100, 2.0, "tp"),
            _row("B", "blue", 500, 600, 2.0, "tp")]
    _seed(monkeypatch, tmp_path, rows)
    t = L.board()["variants"]["all"]["trades"]
    assert [r["key"] for r in t] == ["B", "A"]


# ── the page ─────────────────────────────────────────────────────────────────
def _client():
    import app as APP
    APP.app.config["TESTING"] = True
    c = APP.app.test_client()
    with c.session_transaction() as s:
        s["_user_id"] = "1"
        s["_fresh"] = True
    return c


def test_the_page_and_its_api_answer():
    c = _client()
    assert c.get("/trades").status_code == 200
    r = c.get("/api/trade_log?source=flip")
    assert r.status_code == 200
    assert set(r.get_json()["variants"]) == set(L.VARIANTS)


def test_the_page_needs_a_login():
    import app as APP
    APP.app.config["TESTING"] = True
    assert APP.app.test_client().get("/trades").status_code in (301, 302, 401)


def test_the_page_paints_its_own_background():
    """app.css does not paint the body on a standalone page. Omitting it
    rendered /trades transparent with BLACK text while the rest of the app is
    dark — it looked like a bad screenshot and it was the page."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "trades.html"),
              encoding="utf-8") as f:
        html = f.read()
    head = html[:html.index("</style>")]
    assert "body {" in head and "background:" in head, \
        "the page never sets a background"
    assert "--wolf-slate" in head


def test_the_page_states_what_the_log_cannot_recover():
    """Signals the capped book declined before the log existed were never
    settled. A page that quietly starts its history is claiming completeness
    it does not have."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "trades.html"),
              encoding="utf-8") as f:
        html = f.read()
    assert "紀錄從" in html, "the page never says when its history starts"
    assert "算不出來" in html, "the page never says what it cannot compute"


def test_the_page_explains_that_the_rule_sets_differ():
    """Named from the DATA. A hand-written sentence about "the two versions"
    went stale the day a third was added."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "trades.html"),
              encoding="utf-8") as f:
        html = f.read()
    assert "d.differences" in html, "the page hardcodes which variants differ"
    assert "空出位子" in html, "the page never explains WHY they differ"


def test_only_means_no_other_rule_set_took_it():
    """`only` must mean "no OTHER rule-set took this", not "the next one
    didn't" — with four variants a pairwise diff counts a shared trade twice.

    Built from explicit rows rather than by filling slots: the replay is
    UNCAPPED now, so a fixture that leaned on MAX_CONCURRENT silently produced
    no rows at all and asserted nothing.
    """
    import trade_log as TL
    # taken by `all` alone: overhead blocked, short, no resting fill
    solo = _row("C", "ceiling", 0, 100, -1.0, "sl")
    solo["side"] = "short"
    solo["tunnel"] = "below"
    # taken by EVERY variant: clear overhead, long, above the band, filled
    shared = _row("B", "blue", 10, 200, 2.0, "tp")
    shared["side"], shared["tunnel"] = "long", "above"
    shared["limit"] = {"filled": True, "why": "filled", "outcome": "tp",
                       "r": 1.8, "r_gross": 2.0, "cost_r": 0.2}
    b = TL.board(store={"rows": [solo, shared], "since": 0.0})
    only = {d["variant"]: d["only"] for d in b["differences"]}
    assert set(only) == set(TL.VARIANTS)
    assert only["all"] == 1, "the row only `all` took is not counted"
    for name in ("blue_only", "long_above_tunnel", "limit_entry"):
        assert only[name] == 0, f"{name} claimed a trade every variant shares"



def test_the_stop_band_rule_is_gone_and_stays_gone():
    """"tight_blue" skipped stops outside 1-4%, on the theory that a tight one
    is eaten by fees and a wide one cannot reach 2R. The first half was right
    and the conclusion was backwards — measured over 608 Bybit trades the EDGE
    LIVES IN THE TIGHT STOPS:

        stop     n     GROSS      cost     NET
        <1%     312   +0.163R    0.453R   -0.289R
        2-3%     41   -0.415R    0.128R   -0.543R

    Excluding them threw away the only place the shape works, so the rule is
    RETIRED rather than retuned — no stop band can fix a cost problem.
    """
    assert "tight_blue" not in L.VARIANTS
    for v in L.VARIANTS.values():
        assert "STOP_MIN_PCT" not in str(v.get("desc", ""))


def test_the_stop_distance_is_stored_as_a_positive_number():
    """The band gate compares magnitudes. If a producer ever stored the signed
    move to the stop, a short's -2% would fall outside 1-4% and every short
    would silently vanish from Type 3."""
    st = L._blank()
    L.record(_sig("A"), "flip", st, BASE_TS)
    assert st["rows"][0]["stop_pct"] > 0


def test_the_page_never_hardcodes_how_many_rule_sets_there_are():
    """A sentence saying "both versions" is a fact about the code, and it went
    stale the moment a third rule-set was added."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "trades.html"),
              encoding="utf-8") as f:
        html = f.read()
    assert "兩個版本" not in html
    assert "Object.keys(d.variants).length" in html


def test_the_stop_distance_is_shown_as_a_distance():
    """It was printed with a hardcoded '−'. A short's stop sits ABOVE entry,
    so that column asserted the wrong direction for every short in the book."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "trades.html"),
              encoding="utf-8") as f:
        html = f.read()
    assert "'−'+num(r.stop_pct" not in html
    assert "Math.abs(r.stop_pct)" in html


# ── the losing factors ───────────────────────────────────────────────────────
def test_a_bucket_with_no_trades_reports_none_not_zero():
    """An empty band with "0.0R" printed next to it asserts a break-even result
    nobody observed — the same fabricated-zero that has bitten this repo four
    times."""
    f = L.factors([])
    assert f["n"] == 0
    for c in f["overhead"] + f["stop"]:
        assert c["n"] == 0 and c["exp"] is None and c["wr"] is None


def test_an_unmeasured_overhead_is_its_own_bucket():
    """Folding "we never read the overhead" into either answer would put rows
    under a label that was never checked for them."""
    r = _row("A", None, 0, 100, 2.0, "tp")
    f = L.factors([r])
    by = {c["label"]: c["n"] for c in f["overhead"]}
    assert by["上方無壓"] == 0 and by["上方有壓"] == 0
    assert by["沒量到"] == 1


def test_the_stop_bands_cover_every_distance_without_overlapping():
    """A row that lands in two bands is counted twice; one that lands in none
    disappears. Either way the column stops adding up to the book."""
    edges = L.STOP_BANDS
    assert edges[0][0] == 0.0
    # strict=False is the point: the list is deliberately offset by one.
    for (lo, hi), (nlo, _) in zip(edges, edges[1:], strict=False):
        assert hi == nlo, "gap or overlap between stop bands"
    rows = []
    for i, pct in enumerate([0.5, 1.5, 2.5, 3.5, 5.0, 20.0, 999.0]):
        r = _row(f"S{i}", "blue", i, 100, 1.0, "tp")
        r["stop_pct"] = pct
        rows.append(r)
    f = L.factors(rows)
    assert sum(c["n"] for c in f["stop"]) == len(rows)


def test_the_factor_table_is_labelled_in_sample():
    """It is the book the Type 3 gate was chosen from. Presented without that
    sentence it reads as a validated result."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "trades.html"),
              encoding="utf-8") as f:
        html = f.read()
    assert "同一份資料" in html
    assert "paintFactors" in html and "f.overhead" in html and "f.stop" in html


def test_the_board_carries_the_factors():
    b = L.board(store={"rows": [_row("A", "blue", 0, 100, 2.0, "tp")],
                       "since": 0.0})
    assert b["factors"]["n"] == 1


# ── is the resistance actually in the way? ──────────────────────────────────
def test_a_ceiling_further_away_than_the_target_is_not_in_the_way():
    """The rule that made this necessary: at a demand zone SOMETHING is always
    overhead, so a bare blue_sky flag reads False on essentially every zone
    signal. Live, 10 of 10 majors came back False. Filtering on it would leave
    the clear-overhead rule-sets permanently empty for the detector that fires
    most, while looking like a measured result."""
    r = _row("A", "ceiling", 0, 100, 1.0, "tp")   # target is +20%
    r["room_pct"] = 30.0
    assert L.overhead(r) == "clear"
    r["room_pct"] = 5.0
    assert L.overhead(r) == "blocked"


def test_the_yardstick_is_this_trade_s_own_target():
    """Not a fixed percentage. The same 8% ceiling blocks a 20% target and
    clears a 5% one, and a constant here would be a tuned parameter."""
    near = _row("A", "ceiling", 0, 100, 1.0, "tp")
    near["room_pct"] = 8.0
    assert L.overhead(near) == "blocked"          # target +20%
    near["tp"] = 10.5                             # target +5%
    assert L.overhead(near) == "clear"


def test_nothing_overhead_at_all_is_clear_without_a_distance():
    r = _row("A", "blue", 0, 100, 1.0, "tp")
    assert r["room_pct"] is None
    assert L.overhead(r) == "clear"


def test_a_ceiling_with_no_distance_is_unmeasured_not_blocked():
    """"There is something above" without how far is not an answer to this
    question. Guessing which side of the target it falls on is the fabricated
    reading this function exists to stop."""
    r = _row("A", "ceiling", 0, 100, 1.0, "tp")
    r["room_pct"] = None
    assert L.overhead(r) == "unmeasured"


def test_a_signal_whose_overhead_was_never_read_is_unmeasured():
    r = _row("A", None, 0, 100, 1.0, "tp")
    assert r["blue_sky"] is None
    assert L.overhead(r) == "unmeasured"


def test_an_unmeasured_row_is_not_taken_by_the_clear_overhead_rules():
    """It might be clear. "Might be" is not the rule, and counting it as clear
    would put trades in the filtered book that the filter never checked."""
    r = _row("A", None, 0, 100, 1.0, "tp")
    assert L.VARIANTS["blue_only"]["keep"](r) is False
    assert L.VARIANTS["all"]["keep"](r) is True


def test_the_page_pill_comes_from_the_server_not_from_segment():
    """The pill and the rule that skipped a trade must be the same reading. A
    page that re-derived it in JS drifted the moment the rule changed."""
    b = L.board(store={"rows": [_row("A", "ceiling", 0, 100, 1.0, "tp")],
                       "since": 0.0})
    assert b["variants"]["all"]["trades"][0]["overhead"] == "blocked"
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "trades.html"),
              encoding="utf-8") as f:
        html = f.read()
    assert "r.overhead===" in html and "r.segment===" not in html


# ── the tunnel rule ─────────────────────────────────────────────────────────
def _tun(key, side, tunnel, fired=0, exit_ts=100, r=1.0):
    row = _row(key, "blue", fired, exit_ts, r, "tp")
    row["side"] = side
    row["tunnel"] = tunnel
    return row


def test_only_longs_above_the_band_are_kept():
    keep = L.VARIANTS["long_above_tunnel"]["keep"]
    assert keep(_tun("A", "long", "above")) is True
    assert keep(_tun("B", "long", "below")) is False
    assert keep(_tun("C", "short", "above")) is False


def test_inside_the_band_is_declined_too():
    """The rule as first stated was "skip below". Measured, the INSIDE bucket
    is the worst of the three (-0.757R vs -0.341R), so a rule that only
    excluded `below` would leave the losers in and look like it had done
    something."""
    keep = L.VARIANTS["long_above_tunnel"]["keep"]
    assert keep(_tun("D", "long", "inside")) is False


def test_an_unread_band_is_not_treated_as_above_it():
    """None is a missing reading, not a passing one. Counting it as above
    would put trades in the filtered book the filter never checked — the same
    fabricated-default this repo has now hit five times."""
    keep = L.VARIANTS["long_above_tunnel"]["keep"]
    assert keep(_tun("E", "long", None)) is False
    row = _tun("F", "long", "above")
    del row["tunnel"]
    assert keep(row) is False


def test_the_band_reading_is_stored_on_every_logged_signal():
    """A rule cannot be measured against the trades it declines unless those
    trades carry the field too."""
    st = L._blank()
    sig = _sig("A")
    sig["tunnel"] = "below"
    L.record(sig, "zone", st, BASE_TS)
    assert st["rows"][0]["tunnel"] == "below"
    # ...and absence stays absence
    st2 = L._blank()
    L.record(_sig("B"), "zone", st2, BASE_TS)
    assert st2["rows"][0]["tunnel"] is None


def test_both_detectors_name_the_reading_the_same_thing():
    """Two names for one reading is two rules that drift. zones.py and
    vegas_reclaim.py both emit `tunnel`, so one variant covers both books."""
    import os
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for mod in ("zones.py", "vegas_reclaim.py"):
        with open(os.path.join(here, mod), encoding="utf-8") as f:
            assert '"tunnel"' in f.read(), mod


def test_the_page_lands_on_a_tab_that_has_trades_in_it():
    """It defaulted to 'flip' unconditionally, so an empty flip book rendered
    "no trades yet" with "zone (90)" sitting right beside it — which reads as a
    broken page, not as a tab you are supposed to click. A deliberate click on
    an empty source must still be honoured, so the auto-pick runs once."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "trades.html"),
              encoding="utf-8") as f:
        html = f.read()
    assert "if (!PICKED && !srcs[SOURCE])" in html
    assert "if (tab) PICKED = true;" in html, \
        "clicking a tab does not stop the auto-pick overriding it"


# ── capacity ────────────────────────────────────────────────────────────────
def test_take_everything_actually_takes_everything():
    """"全部進場" declining 10 signals for want of a slot was not taking
    everything, which is the one thing its name promises."""
    assert L.MAX_CONCURRENT == 0, "the default replay is capped again"
    rows = [_row(f"S{i}", "blue", i, None) for i in range(40)]
    res = L.replay(rows, keep=L.VARIANTS["all"]["keep"])
    assert len(res["taken"]) == 40 and res["skipped"] == []


def test_no_variant_is_capped_so_a_difference_is_the_rule():
    """A cap made the rule-sets differ in TWO ways at once — the filter AND
    which trades the book had room for — so a gap between two cards could not
    be attributed to the rule being compared."""
    rows = []
    for i in range(30):
        r = _row(f"S{i}", "blue" if i % 2 else "ceiling", i, None)
        r["side"], r["tunnel"], r["stop_pct"] = "long", "above", 2.0
        rows.append(r)
    b = L.board(store={"rows": rows, "since": 0.0})
    for name, v in b["variants"].items():
        assert not v["skipped"].get("no_slot"), f"{name} was capped"


def test_the_capacity_cost_is_still_reported():
    """Removing the cap must not quietly remove the fact that capacity is
    real — every variant says what a REFERENCE_CAP-sized book would have cost
    it, measured on its own trades."""
    rows = [_row(f"S{i}", "blue" if i % 2 else "ceiling", i, None)
            for i in range(20)]
    b = L.board(store={"rows": rows, "since": 0.0})
    assert b["reference_cap"] == L.REFERENCE_CAP
    assert b["variants"]["all"]["would_miss_at_cap"] == 20 - L.REFERENCE_CAP
    # ...and it must be measured on THIS variant's own trades. A rule that
    # takes half as many needs half as much room, so computing the cost over
    # the unfiltered book would overstate it for every filtered rule-set.
    blue = b["variants"]["blue_only"]
    assert blue["stats"]["open"] == 10, "the fixture stopped filtering"
    assert blue["would_miss_at_cap"] == 10 - L.REFERENCE_CAP
    assert blue["would_miss_at_cap"] < b["variants"]["all"]["would_miss_at_cap"]


def test_the_page_says_there_is_no_cap_rather_than_printing_zero():
    """"最多同時持有 0 筆" reads as "you may hold nothing"."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "trades.html"),
              encoding="utf-8") as f:
        html = f.read()
    assert "不設</b>同時持有上限" in html and "no cap" in html
    assert "capNote" in html, "the capacity cost is not shown anywhere"


def test_the_baseline_does_not_still_describe_a_cap():
    """"滿了就等" / "when the book is full, wait" described behaviour that was
    removed. A card whose prose contradicts its own numbers is worse than one
    with no prose."""
    v = L.VARIANTS["all"]
    assert "滿了就等" not in v["desc"]
    assert "full" not in v["desc_en"].lower()
    assert "不設同時持有上限" in v["desc"] and "no cap" in v["desc_en"]


def test_every_field_the_detector_offers_for_a_cut_is_stored():
    """record() copies a FIXED set of fields, so anything a detector returns
    and this list omits is GONE — not defaulted, not recoverable. 217 live
    zone rows lost `signal_kind` and `role` that way, which are the bounce-vs-
    break split the whole detector distinguishes.

    Named from the detector's own payload rather than a hand-written list, so
    a new field has to be considered rather than silently dropped.
    """
    st = L._blank()
    sig = _sig("A")
    sig.update({"signal_kind": "break", "role": "support", "strength": 11,
                "tunnel": "above"})
    L.record(sig, "zone", st, BASE_TS)
    r = st["rows"][0]
    for k in ("signal_kind", "role", "strength", "tunnel"):
        assert r.get(k) == sig[k], f"{k} was dropped on the way into the log"


def test_a_cut_the_log_cannot_make_is_not_offered():
    """Guards the guard: the fields above are only worth storing if something
    can group by them. If the board ever stops carrying the rows themselves
    this test still passes while the data is useless."""
    st = L._blank()
    for i, kind in enumerate(("bounce", "break")):
        sig = _sig(f"S{i}", ts=i)
        sig.update({"signal_kind": kind, "role": "support", "strength": 9})
        L.record(sig, "zone", st, BASE_TS + i)
    b = L.board(store=st, source="zone")
    kinds = {t.get("signal_kind") for t in b["variants"]["all"]["trades"]}
    assert kinds == {"bounce", "break"}


# ── the source tabs ─────────────────────────────────────────────────────────
def _page():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "trades.html"),
              encoding="utf-8") as f:
        return f.read()


def test_the_tabs_do_not_print_the_internal_key():
    """They read "flip" and "zone" — the names the CODE uses, shown nowhere
    else on the site, and a reader had to ask what they meant. Every other
    surface calls them 壓力翻支撐 and 供需區."""
    html = _page()
    assert "esc(T.srcName(s))" in html
    assert "esc(s)+' ('+srcs[s]+')'" not in html


def test_every_source_the_log_can_hold_has_a_name():
    """Named from the SOURCES, not a hand-written list. A detector wired into
    trade_log.note() without a label here shows a raw key again."""
    import re

    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # EVERY module that records, not just the scanner — zone_bybit_scan notes
    # its own source and the old version of this test could not see it, so the
    # tab shipped showing the raw key "zone_bybit".
    wired = set()
    for mod in ("strategy2_scanner.py", "zone_bybit_scan.py"):
        with open(os.path.join(here, mod), encoding="utf-8") as f:
            wired |= set(re.findall(
                r"""trade_log\.note\([^,]+,\s*['"](\w+)['"]""", f.read()))
    assert len(wired) >= 3, f"the regex only found {wired}"
    html = _page()
    block = html[html.index("srcName: function(k){"):html.index("srcDesc:")]
    for src in wired:
        assert re.search(rf"\b{src}\s*:", block), \
            f"'{src}' is logged but the tab has no name for it"


def test_an_unknown_source_shows_its_key_rather_than_a_guess():
    """A detector added later should look unfamiliar, not mislabelled."""
    html = _page()
    assert "return m[k] || k;" in html


def test_the_active_source_is_explained():
    """A name alone still left "what does 供需區 mean here" unanswered.

    Checked in the RENDER path, not just as a string: `.tl-srcdesc` is also a
    CSS rule, so "is the class mentioned anywhere" passes on a page that never
    emits the element.
    """
    html = _page()
    js = html[html.index("<script>"):]
    assert "T.srcDesc(SOURCE)" in js, "the description is never computed"
    assert "tl-srcdesc" in js, "the description is never rendered"
    assert ".tl-srcdesc {" in html, "the description has no styling"
    assert "四個條件同時成立" in html      # what makes flip rare
    assert "反彈" in html and "突破" in html


# ── n is not the number of independent observations ─────────────────────────
def _clustered(n, hours, r=1.7):
    """n winning trades packed into `hours` distinct clock-hours."""
    out = []
    for i in range(n):
        row = _row(f"C{i}", "blue", BASE_TS + (i % hours) * 3600 + i, 
                   BASE_TS + (i % hours) * 3600 + i + 600, r, "tp")
        row["base"] = f"C{i}"
        out.append(row)
    return out


def test_a_sample_with_no_losses_gets_no_confidence_interval():
    """A normal interval over ten wins that all pay about 2R collapses to the
    spread of the PAYOUT — [1.55, 1.72] printed beside "100% win rate", where
    it reads as confidence about the strategy. It is the opposite: nothing has
    been learned about losing yet."""
    st = L.stats(_clustered(10, 3))
    assert st["n"] == 10 and st["losses"] == 0
    assert st["exp"] > 1.6
    assert st["ci"] is None, "an interval was printed for a sample with no losses"


def test_the_rule_of_three_bounds_what_has_not_been_seen():
    """Zero losses in 10 still allows a true loss rate near 30%."""
    assert L.stats(_clustered(10, 3))["max_loss_rate"] == 30.0
    assert L.stats(_clustered(4, 2))["max_loss_rate"] == 75.0
    # ...and a sample WITH a loss does not carry the bound
    mixed = _clustered(9, 3) + [_row("L", "blue", BASE_TS, BASE_TS + 60,
                                     -1.0, "sl")]
    st = L.stats(mixed)
    assert st["max_loss_rate"] is None and st["ci"] is not None


def test_the_interval_returns_once_both_outcomes_are_present():
    """Guards the guard: suppressing it always would be its own dishonesty."""
    mixed = _clustered(6, 3) + [_row(f"L{i}", "blue", BASE_TS + i,
                                     BASE_TS + i + 60, -1.0, "sl")
                                for i in range(4)]
    st = L.stats(mixed)
    assert st["ci"] and st["ci"][0] < st["exp"] < st["ci"][1]


def test_how_concentrated_the_sample_is_gets_measured():
    """Ten longs inside one rising hour are about ONE observation of "the
    market went up", not ten. The live book was exactly that: 7 of 10 wins in
    the single hour BTC rose 0.61%."""
    st = L.stats(_clustered(10, 3))
    assert st["distinct_hours"] == 3
    assert st["busiest_hour"] >= 4 and st["busiest_hour"] < 10
    assert 0 < st["span_hours"] < 3
    assert st["distinct_symbols"] == 10


def test_the_card_states_the_span_every_time_not_only_when_it_looks_bad():
    """A reader told the span every time learns to ask for it; one told only
    sometimes reads its absence as a clean bill of health."""
    html = _page()
    js = html[html.index("<script>"):]
    assert "T.sample(st)" in js
    assert "st.n ?" in js, "the sample line is conditional on more than having trades"
    assert "T.noLoss(st)" in js and "T.oneSession(" in js


def test_the_caveats_are_not_styled_as_a_footnote():
    """A card showing +1.633R and 100% in the biggest type on the page, with
    the reason it means nothing in grey underneath, has still told the reader
    to trade it."""
    html = _page()
    assert ".tl-warn {" in html
    warn = html[html.index(".tl-warn {"):html.index("}", html.index(".tl-warn {"))]
    assert "background" in warn and "border" in warn


# ── a bar that predates the signal cannot fill it ───────────────────────────
def test_no_fill_on_a_bar_that_opened_before_the_signal_was_recorded():
    """The scanner records a signal a MEDIAN 222 SECONDS after the bar it read
    closes — a quarter of the way into the next bar. Scoring a fill inside
    that bar credits or debits price action from before the position existed.

    Live this was not a rounding error: 22 of 157 settled trades exited on a
    bar that opened before their own signal was recorded, ALL 22 were losses,
    and they carried 99% of the book's negative R.
    """
    import strategy4_outcomes as S4O

    bar_ts = 1_700_000_000_000
    trade = {"entry": 100.0, "sl": 99.0, "tp": 102.0, "side": "long",
             "bar_ts": bar_ts, "stop_pct": 1.0, "symbol": "A/USDT:USDT"}
    # the bar right after the signal bar dives through the stop...
    dive = [bar_ts + 900_000, 100.0, 100.1, 98.0, 98.5, 1]
    # ...and the one after that runs to the target
    # ...and the one after that runs to the target WITHOUT touching the stop —
    # a bar spanning both is scored as the loss, so a careless fixture would
    # read "sl" for the wrong reason and look like the fix had failed.
    run = [bar_ts + 1_800_000, 99.6, 103.0, 99.5, 102.5, 1]
    candles = [[bar_ts, 100, 100.2, 99.9, 100.0, 1], dive, run]
    now = bar_ts / 1000 + 99_999

    # recorded AT the close: the dive is fair game and stops it out
    prompt = S4O.settle(trade, candles, now, not_before_ms=bar_ts + 900_000)
    assert prompt and prompt["outcome"] == "sl"

    # recorded 222s INTO that bar: the dive already happened, so it cannot
    # fill, and the next bar's run to target is the first real chance
    late = S4O.settle(trade, candles, now,
                      not_before_ms=bar_ts + 900_000 + 222_000)
    assert late and late["outcome"] == "tp", late


def test_an_unknown_record_time_does_not_invent_one():
    """None must leave the old behaviour rather than guessing a moment — a
    back-filled or hand-written row has no wall clock to appeal to."""
    import strategy4_outcomes as S4O

    bar_ts = 1_700_000_000_000
    trade = {"entry": 100.0, "sl": 99.0, "tp": 102.0, "side": "long",
             "bar_ts": bar_ts, "stop_pct": 1.0}
    candles = [[bar_ts, 100, 100.2, 99.9, 100.0, 1],
               [bar_ts + 900_000, 100.0, 100.1, 98.0, 98.5, 1]]
    got = S4O.settle(trade, candles, bar_ts / 1000 + 99_999, not_before_ms=None)
    assert got and got["outcome"] == "sl"


def test_the_books_pass_the_moment_the_trade_became_real():
    """A parameter nothing passes is a parameter that does nothing."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for mod in ("trade_log.py", "flip_outcomes.py"):
        with open(os.path.join(here, mod), encoding="utf-8") as f:
            src = f.read()
        assert "not_before_ms=_actionable(" in src, mod
        assert "def _actionable(" in src, mod


def test_actionable_reads_the_wall_clock_not_the_bar():
    """fired_ts is when the SCANNER recorded it; bar_ts is the candle it read.
    Using bar_ts would restore exactly the behaviour this replaces."""
    assert L._actionable({"fired_ts": 1700.5, "bar_ts": 999_000}) == 1700500
    assert L._actionable({"bar_ts": 999_000}) is None
    assert L._actionable({"fired_ts": 0}) is None


# ── settling keeps up, and settles the right window ─────────────────────────
class _Tickers:
    """A client whose fetch_tickers reports one symbol already past its stop."""
    def __init__(self, past=(), ohlcv=None, fail_tickers=False):
        self.past, self.ohlcv, self.fail = set(past), ohlcv or [], fail_tickers
        self.asked = []

    def call(self, method, *a):
        self.asked.append((method, a[0] if a else None))
        if method == "fetch_tickers":
            if self.fail:
                raise RuntimeError("rate limited")
            return {s: {"last": 1.0 if s in self.past else 10.0}
                    for s in ("A/USDT:USDT", "B/USDT:USDT", "C/USDT:USDT")}
        return self.ohlcv


def _open(key, sym, checked=0.0):
    r = _row(key, "blue", BASE_TS, None, None, None)
    r["symbol"] = sym
    r["checked_ts"] = checked
    return r


def test_a_row_the_price_has_already_passed_is_checked_first():
    """Round-robin by age alone could not keep up: uncapping the log took the
    open book from 8 rows to 237 while the budget stayed at 14, so a full pass
    took ~90 minutes and the page showed 持倉 for trades that had closed."""
    rows = [_open("A", "A/USDT:USDT", checked=1.0),   # freshest — normally last
            _open("B", "B/USDT:USDT", checked=0.0),
            _open("C", "C/USDT:USDT", checked=0.5)]
    rows[0]["sl"] = 9.0                                # price 1.0 is below it
    order = L._in_check_order(rows, _Tickers(past=("A/USDT:USDT",)))
    assert order[0]["key"] == "A", "the resolved row was not prioritised"


def test_priority_is_an_ordering_not_a_filter():
    """A wick can cross a level and come back, so a row the current price has
    NOT passed may still have resolved. Nothing may be dropped."""
    rows = [_open(k, f"{k}/USDT:USDT") for k in ("A", "B", "C")]
    order = L._in_check_order(rows, _Tickers(past=("A/USDT:USDT",)))
    assert len(order) == len(rows)
    assert {r["key"] for r in order} == {"A", "B", "C"}


def test_a_failed_ticker_call_falls_back_to_age_order():
    """Priority is an optimisation. If it becomes a gate, a rate-limited tick
    settles nothing at all."""
    rows = [_open("A", "A/USDT:USDT", checked=9.0),
            _open("B", "B/USDT:USDT", checked=1.0)]
    order = L._in_check_order(rows, _Tickers(fail_tickers=True))
    assert [r["key"] for r in order] == ["B", "A"]


def test_the_budget_covers_the_open_book_in_a_few_ticks():
    """A budget sized for the old capped book is how the page fell 90 minutes
    behind reality."""
    assert L.MAX_EVAL_PER_TICK >= 50


def test_the_window_the_signal_was_recorded_inside_is_read_at_one_minute():
    """`not_before_ms` drops the bar that was already running when the signal
    fired — right, because part of it predates the trade, and wrong about the
    part that does not. 14% of trades resolved in exactly that window, so
    excluding it lets them ride on and settle at the opposite outcome.

    Here the stop is touched INSIDE that window, after the signal existed.
    """
    bar_ts = 1_700_000_000_000
    fired = bar_ts / 1000 + 900 + 170          # 170s into the next bar
    row = {"symbol": "A/USDT:USDT", "side": "long", "entry": 100.0,
           "sl": 99.0, "tp": 102.0, "stop_pct": 1.0,
           "bar_ts": bar_ts, "fired_ts": fired}
    minute = int(fired // 60 * 60)
    mins = [[(minute + i * 60) * 1000, 100.0, 100.2,
             98.5 if i == 3 else 99.8, 99.9, 1] for i in range(12)]
    got = L._partial_window(row, _Tickers(ohlcv=mins), fired + 99_999)
    assert got and got["outcome"] == "sl", got


def test_the_partial_window_is_not_read_before_that_bar_closes():
    """Reading it early settles on a bar still forming.

    The minute candles here DO resolve it — an empty list would make this pass
    whether or not the guard exists.
    """
    bar_ts = 1_700_000_000_000
    fired = bar_ts / 1000 + 900 + 170
    row = {"symbol": "A/USDT:USDT", "side": "long", "entry": 100.0,
           "sl": 99.0, "tp": 102.0, "stop_pct": 1.0,
           "bar_ts": bar_ts, "fired_ts": fired}
    minute = int(fired // 60 * 60)
    mins = [[(minute + i * 60) * 1000, 100.0, 100.2,
             98.5 if i == 2 else 99.8, 99.9, 1] for i in range(6)]
    early = L._partial_window(row, _Tickers(ohlcv=mins), fired + 60)
    assert early is None, "settled on a bar that had not closed"
    # ...and the same data DOES settle once that bar is behind us
    late = L._partial_window(row, _Tickers(ohlcv=mins), fired + 99_999)
    assert late and late["outcome"] == "sl"


def test_the_partial_window_never_reaches_back_before_the_signal():
    """The whole reason the bar was excluded. A minute before fired_ts must
    not be able to fill the trade."""
    bar_ts = 1_700_000_000_000
    fired = bar_ts / 1000 + 900 + 170
    row = {"symbol": "A/USDT:USDT", "side": "long", "entry": 100.0,
           "sl": 99.0, "tp": 102.0, "bar_ts": bar_ts, "fired_ts": fired}
    minute = int(fired // 60 * 60)
    # the dive happens BEFORE the signal was recorded
    mins = [[(minute - 300 + i * 60) * 1000, 100.0, 100.2,
             98.0 if i == 0 else 99.8, 99.9, 1] for i in range(4)]
    assert L._partial_window(row, _Tickers(ohlcv=mins), fired + 99_999) is None


class _TwoTimeframes:
    """15m candles that never resolve; 1m candles that do — so only a settle
    path which actually consults the partial window can close this row."""
    def __init__(self, fired):
        minute = int(fired // 60 * 60)
        self.m15 = [[1_700_000_000_000 + i * 900_000, 100.0, 100.2, 99.8,
                     100.0, 1] for i in range(6)]
        self.m1 = [[(minute + i * 60) * 1000, 100.0, 100.2,
                    98.5 if i == 3 else 99.9, 99.9, 1] for i in range(12)]
        self.saw = []

    def call(self, method, *a):
        if method == "fetch_tickers":
            return {}
        self.saw.append(a[1])
        return self.m1 if a[1] == "1m" else self.m15


def test_evaluate_actually_consults_the_partial_window():
    """The unit test above can pass while nothing calls it. This settles a row
    end to end through evaluate(), where the ONLY resolving data is in the
    minute candles."""
    bar_ts = 1_700_000_000_000
    fired = bar_ts / 1000 + 900 + 170
    row = {"key": "K", "source": "zone", "symbol": "A/USDT:USDT", "base": "A",
           "side": "long", "entry": 100.0, "sl": 99.0, "tp": 102.0,
           "stop_pct": 1.0, "blue_sky": True, "room_pct": None,
           "bar_ts": bar_ts, "fired_ts": fired, "outcome": None,
           "exit_price": None, "exit_ts": None, "r": None, "r_gross": None,
           "cost_r": None}
    store = {"rows": [row], "since": fired}
    c = _TwoTimeframes(fired)
    done = L.evaluate(c, store, now_ts=fired + 99_999)
    assert "1m" in c.saw, "the partial window was never fetched"
    assert done["settled"] == 1, done
    assert store["rows"][0]["outcome"] == "sl"


def test_the_partial_window_is_read_once_not_every_tick():
    """One extra call per row for its whole life. Re-reading it on every tick
    would double the settle cost of a book that is already behind."""
    bar_ts = 1_700_000_000_000
    fired = bar_ts / 1000 + 900 + 170
    row = {"key": "K", "source": "zone", "symbol": "A/USDT:USDT", "base": "A",
           "side": "long", "entry": 100.0, "sl": 99.0, "tp": 102.0,
           "stop_pct": 1.0, "bar_ts": bar_ts, "fired_ts": fired,
           "outcome": None, "checked_ts": fired + 10, "r": None}
    store = {"rows": [row], "since": fired}
    c = _TwoTimeframes(fired)
    L.evaluate(c, store, now_ts=fired + 99_999)
    assert "1m" not in c.saw, "a row already looked at re-read the window"


# ── the record must be kept on the venue that trades ────────────────────────
def test_a_row_says_which_exchange_it_was_measured_on():
    """GRASS was recorded as a TARGET on Binance candles while the real Bybit
    position was stopped out. On a ~1% stop two venues disagree by more than
    enough to flip the outcome, so a row that does not say where it was
    measured cannot be checked against an account."""
    st = L._blank()
    L.record(_sig("A"), "zone", st, BASE_TS)
    assert st["rows"][0]["venue"] == "binance"
    st2 = L._blank()
    sig = _sig("B")
    sig["venue"] = "bybit"
    L.record(sig, "zone_bybit", st2, BASE_TS)
    assert st2["rows"][0]["venue"] == "bybit"


def test_a_bybit_row_is_settled_on_bybit_candles():
    """Routing by venue is the whole fix. Settling a Bybit row on Binance data
    reproduces the bug exactly."""
    binance = object()
    assert L._venue_client({"venue": "binance"}, binance) is binance
    assert L._venue_client({}, binance) is binance          # legacy rows
    assert L._venue_client({"venue": "bybit"}, binance) is L._BYBIT


def test_the_bybit_adapter_speaks_the_same_call_shape():
    """evaluate() must not have to know which exchange it is talking to."""
    assert hasattr(L._BYBIT, "call")
    import inspect
    src = inspect.getsource(L._BybitCandles)
    assert "fetch_ohlcv" in src and "fetch_tickers" in src


def test_prices_for_priority_come_from_each_row_s_own_venue():
    """Pricing a Bybit row off Binance's ticker is the same mistake in
    miniature."""
    import inspect
    src = inspect.getsource(L._in_check_order)
    assert 'tk.get(r.get("venue")' in src, "one ticker map for both venues"
    assert "for venue in" in src


# ── the account, above the simulation ───────────────────────────────────────
def test_the_board_carries_what_the_account_actually_did():
    """The page showed +0.605R while the balance lost 33.87 USDT over eleven
    straight losses, and nothing on it said so."""
    b = L.board(store={"rows": [_row("A", "blue", 0, 100, 2.0, "tp")],
                       "since": 0.0})
    assert "real" in b and "net" in b["real"] and "n" in b["real"]


def test_an_unreadable_account_is_none_not_zero(monkeypatch):
    """"no trades" and "could not ask" are different facts, and a zero reads
    as "the account is flat" on the ONE panel meant to catch the record
    lying."""
    import strategy3_exec as X
    monkeypatch.setattr(L, "_REAL_CACHE", {"data": None, "ts": 0.0})
    monkeypatch.setattr(X, "keys_present", lambda: False)
    got = L.real_account()
    assert got["n"] is None and got["net"] is None


def test_a_broken_exchange_call_does_not_break_the_page(monkeypatch):
    import strategy3_exec as X
    monkeypatch.setattr(L, "_REAL_CACHE", {"data": None, "ts": 0.0})
    monkeypatch.setattr(X, "keys_present", lambda: True)
    monkeypatch.setattr(X, "client",
                        lambda: (_ for _ in ()).throw(RuntimeError("down")))
    assert L.real_account()["n"] is None


def test_the_real_panel_is_rendered_above_the_replay_cards():
    """Ordering is the point, not a layout choice: the simulated number was
    the first thing on the page while the account was bleeding."""
    html = _page()
    assert html.index('id="tl-real"') < html.index('id="tl-vs"')
    js = html[html.index("<script>"):]
    assert "paintReal(d.real)" in js and "function paintReal(" in js
    assert "以這一個為準" in html and "this one is the truth" in html


def test_the_real_panel_is_not_priced_off_this_book():
    """If it read the log it would agree with the log by construction, which
    is exactly the agreement that hid the problem."""
    import inspect
    src = inspect.getsource(L.real_account)
    assert "closed_pnl" in src or "closed-pnl" in src
    assert "load(" not in src and "rows" not in src.split("def real_account")[0][-1:]


# ── the resting limit entry ─────────────────────────────────────────────────
BT = 1_700_000_000_000


def _lrow(side="long", entry=100.0, sl=99.0, tp=102.0, fired_off=170):
    return {"key": "K", "source": "zone", "symbol": "A/USDT:USDT", "base": "A",
            "side": side, "entry": entry, "sl": sl, "tp": tp, "stop_pct": 1.0,
            "bar_ts": BT, "fired_ts": BT / 1000 + 900 + fired_off}


def _c(i, o, h, lo, cl):
    return [BT + (i + 1) * 900_000, o, h, lo, cl, 1]


def test_an_order_that_never_gets_hit_is_a_no_fill_not_a_zero():
    """The whole reason this is modelled rather than assumed. A no-fill is an
    absence of a trade — counting it as a 0R trade would dilute every real
    one and make the fill rate invisible."""
    away = [_c(i, 101, 102.5, 100.6, 101.5) for i in range(2, 8)]
    got = L.limit_result(_lrow(), away, BT / 1000 + 99_999)
    assert got["filled"] is False and got["why"] == "no_fill"
    assert got["r"] is None and got["outcome"] is None


def test_a_price_that_comes_back_fills_at_the_resting_price():
    """That is what a limit order is for: your price or nothing."""
    bars = [_c(2, 101, 101.5, 99.5, 101.0),      # trades through 100
            _c(3, 101, 102.5, 100.8, 102.2)]     # runs to the target
    got = L.limit_result(_lrow(), bars, BT / 1000 + 99_999)
    assert got["filled"] is True and got["outcome"] == "tp"
    assert got["r_gross"] > 1.9


def test_a_broken_level_cancels_the_order_before_it_fills():
    """"if the coin's situation change then should cancel". A close beyond the
    stop means the level the trade leans on has broken, so the reason for the
    order is gone — waiting there would fill into a market that already said
    no."""
    bars = [_c(2, 100.5, 100.8, 98.0, 98.2),     # closes BELOW the stop
            _c(3, 98.0, 101.0, 97.5, 100.5)]     # comes back through 100 later
    got = L.limit_result(_lrow(), bars, BT / 1000 + 99_999)
    assert got["filled"] is False and got["why"] == "invalidated"


def test_the_order_does_not_rest_for_ever():
    assert L.LIMIT_GOOD_FOR_BARS > 0
    long_wait = [_c(i, 101, 102.5, 100.6, 101.5)
                 for i in range(2, 2 + L.LIMIT_GOOD_FOR_BARS + 6)]
    long_wait.append(_c(90, 101, 101.5, 99.0, 101.0))   # would fill, too late
    got = L.limit_result(_lrow(), long_wait, BT / 1000 + 99_999)
    assert got["filled"] is False


def test_a_resting_entry_pays_maker_and_a_market_entry_pays_taker():
    """The whole point of the variant. Same trade, cheaper entry."""
    import trade_costs as TC
    assert TC.limit_cost_r(1.0) < TC.cost_r(1.0)
    bars = [_c(2, 101, 101.5, 99.5, 101.0), _c(3, 101, 102.5, 100.8, 102.2)]
    got = L.limit_result(_lrow(), bars, BT / 1000 + 99_999)
    assert got["cost_r"] == pytest.approx(TC.limit_cost_r(1.0))


def test_the_variant_scores_only_orders_that_filled():
    """An unfilled order is not a trade. If they counted, a rule that never
    fills would show a perfect record over nothing."""
    filled = _row("F", "blue", 0, 100, 2.0, "tp")
    filled["limit"] = {"filled": True, "why": "filled", "outcome": "tp",
                       "r": 1.8, "r_gross": 2.0, "cost_r": 0.2}
    missed = _row("M", "blue", 1, 100, -1.0, "sl")
    missed["limit"] = {"filled": False, "why": "no_fill", "outcome": None,
                       "r": None}
    b = L.board(store={"rows": [filled, missed], "since": 0.0})
    v = b["variants"]["limit_entry"]
    assert v["stats"]["n"] == 1 and v["stats"]["exp"] == pytest.approx(1.8)
    assert v["score"] == "limit"


def test_the_fill_rate_is_reported_beside_the_expectancy():
    """An entry that only fills on the losers shows a fine expectancy on a
    tiny fill rate. The two numbers are meaningless apart."""
    rows = []
    for i in range(4):
        r = _row(f"R{i}", "blue", i, 100, 2.0, "tp")
        r["limit"] = ({"filled": True, "why": "filled", "outcome": "tp",
                       "r": 1.8, "r_gross": 2.0, "cost_r": 0.2} if i == 0
                      else {"filled": False, "why": "no_fill", "r": None})
        rows.append(r)
    f = L.board(store={"rows": rows, "since": 0.0})["variants"]["limit_entry"]["fills"]
    assert f["offered"] == 4 and f["rate"] == 25.0
    assert f["why"]["no_fill"] == 3 and f["why"]["filled"] == 1


def test_a_market_variant_carries_no_fill_rate():
    """It would be a meaningless number there, and a 100% would read as a
    claim rather than an absence."""
    b = L.board(store={"rows": [_row("A", "blue", 0, 100, 2.0, "tp")],
                       "since": 0.0})
    assert b["variants"]["all"]["fills"] is None


def test_the_fill_rate_and_its_caveat_are_on_the_card():
    """A resting entry that only fills on the losers shows a fine expectancy
    on a tiny fill rate. Printing the expectancy alone is the failure."""
    html = _page()
    js = html[html.index("<script>"):]
    assert "T.fillLine(v.fills)" in js and "T.fillWarn()" in js
    assert "沒成交的單子多半是" in html
    assert "disproportionately the WINNERS" in html


def test_the_limit_variant_states_the_result_that_refuted_it():
    """It was built on an estimate that said +0.304R and measured -0.325R,
    worse than the market entry it was meant to beat. A card describing it as
    "cheaper, so better" would be selling the estimate over the measurement."""
    v = L.VARIANTS["limit_entry"]
    assert "-0.325R" in v["desc_en"] and "0.325R" in v["desc"]
    assert "winners" in v["desc_en"]
    src = open(L.__file__, encoding="utf-8").read()
    assert "ADVERSE SELECTION" in src


# ── which tab actually trades ───────────────────────────────────────────────
def test_the_board_says_which_source_reaches_the_account(monkeypatch):
    """The page listed 供需區 (Binance) beside 供需區·Bybit with nothing to
    separate them, so a signal on the research tab read as a missed trade —
    the owner asked why BTR "didn't enter" when that tab can never enter."""
    import strategy3_exec as X
    import zone_bybit_exec as Z
    monkeypatch.setattr(Z, "enabled", lambda: True)
    monkeypatch.setattr(X, "is_live", lambda: True)
    assert L.live_source() == "zone_bybit"
    monkeypatch.setattr(Z, "enabled", lambda: False)
    assert L.live_source() is None


def test_nothing_armed_means_no_tab_is_marked_live(monkeypatch):
    """A red LIVE badge on a disarmed system is worse than none."""
    import zone_bybit_exec as Z
    monkeypatch.setattr(Z, "enabled", lambda: False)
    b = L.board(store={"rows": [_row("A", "blue", 0, 100, 2.0, "tp")],
                       "since": 0.0})
    assert b["live_source"] is None


def test_the_live_source_is_the_executors_own_switch_not_a_string():
    """A hardcoded "it is live" survives disarming the executor."""
    import inspect
    src = inspect.getsource(L.live_source)
    assert "Z.enabled()" in src and "X.is_live()" in src


def test_the_page_marks_the_live_tab_and_says_the_others_are_records():
    html = _page()
    js = html[html.index("<script>"):]
    assert "d.live_source" in js
    assert "T.srcLiveNote(" in js and "T.srcPaperNote()" in js
    assert "tl-tab-live" in html and "tl-livedot" in html
    assert "不是「錯過」" in html
    assert "not a trade you missed" in html


def test_partial_closing_fills_are_one_trade_not_three(monkeypatch):
    """Bybit returns ONE ROW PER CLOSING FILL. STORJ came back as three rows
    with the same entry price and was counted as three wins; the same bug once
    read a single chunk-closed trade as four losses and halted S3."""
    import strategy3_exec as X
    monkeypatch.setattr(L, "_REAL_CACHE", {"data": None, "ts": 0.0})
    monkeypatch.setattr(X, "keys_present", lambda: True)
    now = 1_700_000_000

    class _C:
        def private_get_v5_position_closed_pnl(self, _p):
            return {"result": {"list": [
                {"symbol": "STORJUSDT", "avgEntryPrice": "0.0438",
                 "closedPnl": "0.436", "updatedTime": str((now - 10) * 1000)},
                {"symbol": "STORJUSDT", "avgEntryPrice": "0.0438",
                 "closedPnl": "3.568", "updatedTime": str((now - 9) * 1000)},
                {"symbol": "STORJUSDT", "avgEntryPrice": "0.0438",
                 "closedPnl": "0.672", "updatedTime": str((now - 8) * 1000)},
                {"symbol": "CATIUSDT", "avgEntryPrice": "0.0516",
                 "closedPnl": "-1.661", "updatedTime": str((now - 20) * 1000)},
            ]}}
    monkeypatch.setattr(X, "client", lambda: _C())
    got = L.real_account(now_ts=now)
    assert got["n"] == 2, f"{got['n']} trades from 4 fills — fills not grouped"
    assert got["fills"] == 4
    assert got["wins"] == 1 and got["losses"] == 1
    assert got["net"] == pytest.approx(0.436 + 3.568 + 0.672 - 1.661, abs=0.01)
    top = got["trades"][0]
    assert top["symbol"] == "STORJUSDT" and top["fills"] == 3


def test_two_positions_in_the_same_coin_are_not_merged(monkeypatch):
    """Grouping by symbol alone would fold a second trade in the same coin
    into the first. The entry price is what separates them."""
    import strategy3_exec as X
    monkeypatch.setattr(L, "_REAL_CACHE", {"data": None, "ts": 0.0})
    monkeypatch.setattr(X, "keys_present", lambda: True)
    now = 1_700_000_000

    class _C:
        def private_get_v5_position_closed_pnl(self, _p):
            return {"result": {"list": [
                {"symbol": "AUSDT", "avgEntryPrice": "1.00", "closedPnl": "2",
                 "updatedTime": str(now * 1000)},
                {"symbol": "AUSDT", "avgEntryPrice": "1.50", "closedPnl": "-1",
                 "updatedTime": str((now - 60) * 1000)},
            ]}}
    monkeypatch.setattr(X, "client", lambda: _C())
    assert L.real_account(now_ts=now)["n"] == 2


def test_the_panel_says_it_is_the_whole_account():
    """S1, S3 and hand trades share these keys. A total that silently includes
    manual trades is how /winrate once showed 80% that was ~90% manual — and
    the STORJ win on this page was the owner's own trade, not the bot's."""
    html = _page()
    assert "整個帳戶" in html and "WHOLE Bybit account" in html
    assert "手動" in html and "manual" in html


def test_the_panel_lists_the_actual_trades():
    """A total alone cannot answer "which trades were these" — which is what
    the owner asked when the page showed one coin and the account had five."""
    html = _page()
    js = html[html.index("<script>"):]
    # The GUARD, not just the strings: a dead branch still contains them, so
    # `(false ? ...)` passed a presence check while rendering nothing.
    assert "(r.trades && r.trades.length ?" in js
    assert "tl-realrow" in js and ".tl-realrow {" in html


def test_two_detectors_on_the_same_bar_are_two_rows_not_a_duplicate():
    """The Binance sweep and the Bybit sweep both watch GRASS. On 2026-08-24
    both fired on the 16:00 bar; the Binance one recorded first, the Bybit one
    collided on the key and note() returned False — while the EXECUTOR, which
    does not consult the log, opened the position anyway. It stopped out for
    -1.46 USDT and the book had NO ROW FOR IT.

    Two exchanges reading the same bar are two observations. Only a re-read of
    the same sweep is a duplicate.
    """
    st = L._blank()
    sig = _sig("GRASS", ts=1_787_557_500_000)
    assert L.record(sig, "zone", st, BASE_TS) is True
    assert L.record(sig, "zone_bybit", st, BASE_TS) is True, \
        "the second venue's view of the same bar was dropped"
    assert len(st["rows"]) == 2
    assert {r["source"] for r in st["rows"]} == {"zone", "zone_bybit"}


def test_the_same_sweep_still_cannot_record_a_bar_twice():
    """Guards the guard: keying on the source must not make every re-read a
    new row, which is what the key existed to prevent."""
    st = L._blank()
    sig = _sig("A", ts=7)
    assert L.record(sig, "zone_bybit", st, BASE_TS) is True
    assert L.record(sig, "zone_bybit", st, BASE_TS + 999) is False
    assert len(st["rows"]) == 1


def test_the_analysis_reading_survives_into_the_row():
    """A gate that is obeyed but not RECORDED cannot ever be scored — the row
    would show a trade taken with no way to see why, and the variant that
    measures the rule would silently match nothing."""
    st = L._blank()
    sig = _sig("A")
    sig.update({"ca_lean": "偏多", "ca_long": 5, "ca_short": 1})
    L.record(sig, "zone_bybit", st, BASE_TS)
    r = st["rows"][0]
    assert (r["ca_lean"], r["ca_long"], r["ca_short"]) == ("偏多", 5, 1)
    assert L.analysis_agrees(r) is True


def test_the_agreement_variant_selects_on_the_stored_reading():
    """Guards the guard: storing the field is only useful if a variant can
    group by it."""
    agree = _row("A", "blue", 0, 100, 2.0, "tp")
    agree.update({"side": "long", "ca_long": 4, "ca_short": 0})
    against = _row("B", "blue", 1, 100, -1.0, "sl")
    against.update({"side": "long", "ca_long": 0, "ca_short": 4})
    b = L.board(store={"rows": [agree, against], "since": 0.0})
    v = b["variants"]["blue_agree"]
    keys = {t["key"] for t in v["trades"]}
    assert keys == {"A"}, "the variant did not filter on the analysis"
    assert b["variants"]["blue_only"]["stats"]["n"] == 2


def test_the_unbacktested_rule_says_so_on_its_own_card():
    """Every other variant arrived with a measured number. This one cannot be
    backtested at all — coin_analysis reads the CURRENT funding, OI and
    long/short ratio, with no way to reconstruct a past bar's verdict. A card
    that showed it beside four measured rules without saying so would let that
    difference disappear."""
    html = _page()
    js = html[html.index("<script>"):]
    assert "T.noBacktest()" in js
    assert "name==='blue_agree'" in js, "the warning is not tied to that rule"
    assert "沒有回測" in html and "no backtest" in html


# ── 波段: the structural bracket ────────────────────────────────────────────
def _swing_row(**kw):
    """A long at 100 with a structural plan attached."""
    row = {"symbol": "AAAUSDT", "base": "AAA", "side": "long",
           "entry": 100.0, "sl": 99.0, "tp": 102.0, "stop_pct": 1.0,
           "bar_ts": 1_000_000_000, "fired_ts": 1_000_000.0,
           "swing_plan": {"entry": 100.0, "sl": 97.0, "tp": 112.0,
                          "stop_pct": 3.0, "rr": 4.0,
                          "target_from": "resistance"}}
    row.update(kw)
    return row


def _bars(start_ms, seq):
    """[(o,h,l,c)] → Bybit-shaped candles, one minute apart."""
    return [[start_ms + i * 60_000, o, h, low, c, 0]
            for i, (o, h, low, c) in enumerate(seq)]


def test_swing_settles_on_the_structural_levels_not_the_live_ones():
    """Price that clears the live 2R but not the structural target is OPEN.

    The whole point of the variant is that it holds for a farther exit. If it
    settled on row['tp'] it would report the live result under a new name.
    """
    row = _swing_row()
    # High 103 — past the live tp of 102, nowhere near the structural 112.
    c = _bars(1_000_060_000, [(100, 103, 99.5, 102.5)] * 5)
    now = c[-1][0] / 1000 + 60          # still inside the tracking window
    res = TL.swing_result(row, c, now_ts=now)
    assert res["outcome"] is None, res
    # ...and the live bracket on the SAME candles did take profit, which is
    # what makes this a discriminating check rather than a quiet one.
    live = S4O.settle(row, c, now, track_hours=TL.TRACK_HOURS,
                      not_before_ms=TL._actionable(row))
    assert live and live["outcome"] == "tp"


def test_swing_result_is_none_when_the_structure_offered_nothing():
    """No plan is an ABSENCE, not a flat trade.

    Returning a zero-R row here would put trades in the book that the rule
    never took, and drag the expectancy toward zero from both sides.
    """
    assert TL.swing_result(_swing_row(swing_plan=None), [], None) is None
    assert TL.swing_result(_swing_row(swing_plan={}), [], None) is None
    # A half-built plan is missing data too, not a tradeable bracket.
    assert TL.swing_result(
        _swing_row(swing_plan={"entry": 100.0, "sl": 97.0, "stop_pct": 3.0}),
        [], None) is None


def test_swing_variant_needs_clear_overhead_and_the_analysis():
    """Same two gates as the live Bybit rule — plus a plan to trade."""
    keep = TL.VARIANTS["swing"]["keep"]
    ok = _swing_row(blue_sky=True, ca_long=6, ca_short=2,
                    swing={"outcome": "tp", "r": 1.0})
    assert keep(ok)
    assert TL.overhead(ok) == "clear" and TL.analysis_read(ok) == "agrees"
    # room_pct 0.5% with a 2% target = a ceiling inside the trade
    assert not keep({**ok, "blue_sky": False, "room_pct": 0.5})
    assert not keep({**ok, "ca_long": 2, "ca_short": 6})   # analysis disagrees
    assert not keep({**ok, "swing": None})                 # no structure
    # A tie still trades, exactly as the live rule does.
    tie = {**ok, "ca_long": 4, "ca_short": 4}
    assert TL.analysis_read(tie) == "neutral" and keep(tie)


def test_swing_variant_scores_the_structural_outcome():
    """stats() under score='swing' must read row['swing'], not row['r']."""
    rows = [_swing_row(swing={"outcome": "tp", "r": 3.0, "r_gross": 3.3}),
            _swing_row(swing={"outcome": "sl", "r": -1.0, "r_gross": -0.9})]
    for r in rows:                       # live bracket says the opposite
        r["outcome"], r["r"] = ("sl", -1.0) if r["swing"]["r"] > 0 else ("tp", 2.0)
    st = TL.stats(rows, score="swing")
    assert st["n"] == 2 and st["wins"] == 1
    assert abs(st["exp"] - 1.0) < 1e-9, st["exp"]
    # The market reading of the same rows is different, which proves the
    # score parameter is doing the selecting.
    assert TL.stats(rows, score="market")["exp"] != st["exp"]


def test_table_rows_show_the_levels_the_card_scored():
    """A swing card above a table of live brackets cannot be reconciled."""
    row = _swing_row(swing={"outcome": "tp", "r": 3.0, "entry": 100.0,
                            "sl": 97.0, "tp": 112.0, "stop_pct": 3.0,
                            "exit_price": 112.0, "exit_ts": 1_100.0})
    proj = TL._projected(row, "swing")
    assert proj["sl"] == 97.0 and proj["tp"] == 112.0
    assert proj["r"] == 3.0 and proj["stop_pct"] == 3.0
    # market score leaves the row alone
    assert TL._projected(row, "market")["tp"] == 102.0
