"""🎯 今日作戰室 — the guards that keep the desk honest.

The page ranks five engines on one surface, which is exactly the arrangement
that makes unequal evidence look equal. Most of what is asserted here is about
that: that a grade exists on every row, that it comes from the engine's own
interval rather than from a string written on the page, that it is allowed to
contradict the engine, and that nothing is invented where an interval is
absent.
"""
import os
import re
import time

import pytest

import desk

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(HERE, "templates", "desk.html")


def _page():
    with open(PAGE, encoding="utf-8") as f:
        return f.read()


# ── the grade ───────────────────────────────────────────────────────────────
def test_a_positive_average_with_an_interval_across_zero_is_not_an_edge():
    """S5's own case, and the reason grading is derived rather than declared.

    Its docstring calls it the only crypto rule here that measured positive
    out of sample — true, and its interval is [-0.288, +0.840]. A desk that
    took the engine's word for it would rank it above rules with intervals
    clear of zero.
    """
    g = desk.grade_for("s5", {"oos": 0.203, "ci_lo": -0.288, "ci_hi": 0.840,
                              "oos_n": 475, "in_sample": 0.381})
    assert g["tag"] == "no edge"
    assert g["per"] == 0.203


def test_an_interval_clear_of_zero_grades_positive():
    g = desk.grade_for("s6", {"bybit": 0.413, "b_lo": 0.294, "b_hi": 0.524,
                              "bybit_n": 4728, "years_pos": 13, "years": 15,
                              "wr": 67, "hold": 3.1})
    assert g["tag"] == "positive"
    assert "13" in g["note_zh"] and "13" in g["note_en"]


def test_no_interval_means_no_verdict_rather_than_a_guessed_one():
    """台股 and 美股 report a per-trade number against a random-day null and
    no error bar. A manufactured tag there would be the worst bug this page
    could carry, because the whole layout sorts by it."""
    g = desk.grade_for("s7", {"per": 3.097})          # no ci_lo / ci_hi
    assert g["tag"] is None
    assert g["zh"] is None and g["en"] is None


def test_an_engine_with_no_measurement_at_all_is_ungraded():
    g = desk.grade_for("s5", None)
    assert g["tag"] is None and g["per"] is None


def test_the_verdict_words_come_from_reality_and_not_from_this_module():
    """One vocabulary across the whole site. A synonym invented here would
    read as a different judgement than the same tag elsewhere."""
    import reality
    g = desk._grade(1.0, 0.5, 1.5, n=999)
    assert (g["zh"], g["en"]) == reality.short_words(g["tag"])
    g = desk._grade(-1.0, -1.5, -0.5, n=999, exact=True)
    assert (g["zh"], g["en"]) == reality.short_words(g["tag"]) != (None, None)
    src = open(os.path.join(HERE, "desk.py"), encoding="utf-8").read()
    body = src[src.index("def _grade("):]
    assert "reality.short_words" in body
    assert "reality.tag_from_ci" in body


def test_the_grades_are_not_a_second_copy_of_the_measured_numbers():
    """The specific drift this project already paid for: on 2026-09-08 the
    strategies overview headlined S7 33% away from S7's own panel because a
    JS literal held a second copy. desk.py must hold none — every figure
    arrives through `evidence`."""
    src = open(os.path.join(HERE, "desk.py"), encoding="utf-8").read()
    code = re.sub(r'"""(?:.|\n)*?"""', "", src)       # strip docstrings
    code = re.sub(r"#.*", "", code)
    # A bare float with 3+ decimals is what a copied measurement looks like.
    for m in re.finditer(r"\b\d+\.\d{3,}\b", code):
        pytest.fail(f"desk.py holds what looks like a copied measurement: {m.group()}")


# ── ordering ────────────────────────────────────────────────────────────────
def test_better_evidence_sorts_above_a_closer_setup():
    """The alternative — sorting by proximity — puts a rule that loses to a
    coin flip above one with an interval clear of zero whenever the bad one
    happens to be nearer. That is the mistake this page exists to stop."""
    good = {"id": "A", "stage": "ready", "gap": 7.0,
            "evidence": {"tag": "positive"}}
    bad = {"id": "B", "stage": "ready", "gap": 0.1,
           "evidence": {"tag": "negative"}}
    assert sorted([bad, good], key=desk._sort_key) == [good, bad]


def test_an_ungraded_rule_outranks_a_measured_negative_one():
    """"Not scored" and "scored and lost" are different claims."""
    unknown = {"id": "A", "stage": "ready", "evidence": {"tag": None}}
    lost = {"id": "B", "stage": "ready", "evidence": {"tag": "negative"}}
    assert sorted([lost, unknown], key=desk._sort_key) == [unknown, lost]


# ── empty vs blind vs stale ─────────────────────────────────────────────────
def test_never_swept_is_not_reported_as_a_quiet_market():
    w = desk._why_empty({"scanned": 0, "readings_ts": None}, time.time())
    assert w["never"] is True and w["stale"] is False


def test_readings_older_than_their_own_refresh_are_flagged_stale():
    now = time.time()
    w = desk._why_empty({"scanned": 40, "readings_ts": now - 4 * 3600,
                         "stale_h": 1.5}, now)
    assert w["stale"] is True and w["age_h"] == 4.0


def test_a_scan_holding_rows_with_no_prices_reads_as_blind():
    """Overnight every dist_pct is None, so without this a stock board
    reports no opportunities every night for entirely the wrong reason."""
    w = desk._why_empty({"scanned": 0, "blind": True,
                         "readings_ts": time.time()}, time.time())
    assert w["blind"] is True


def test_the_page_prints_why_a_section_is_empty():
    js = _page()
    assert "emptyNote(" in js
    for state in ("blind", "never", "stale", "error"):
        assert state in js, f"the page cannot distinguish '{state}'"


# ── the watch list ──────────────────────────────────────────────────────────
def test_the_watch_cap_is_reported_when_it_bites():
    """A silently truncated list reads as "that is everything near a
    trigger" when it is not."""
    js = _page()
    assert "watching_total" in js


def test_a_coin_below_its_own_trend_is_not_a_near_miss():
    """Failing the trend half of the gate is a different situation from
    being two RSI points away, and one distance number cannot say which."""
    src = open(os.path.join(HERE, "desk.py"), encoding="utf-8").read()
    assert src.count("if above <= 0") >= 1


def test_a_missing_reading_is_skipped_rather_than_placed_at_zero():
    """The fabricated-zero shape, five times over in this repo: an absent
    reading rendered as 0 asserts that it was measured and found flat."""
    src = open(os.path.join(HERE, "desk.py"), encoding="utf-8").read()
    assert "if rsi is None or above is None" in src


# ── the board ───────────────────────────────────────────────────────────────
def test_the_board_builds_with_no_evidence_at_all():
    b = desk.board(evidence=None)
    assert b["graded"] is False
    for r in b["ready"] + b["watching"] + b["holding"]:
        ev = r.get("evidence") or {}
        assert "tag" in ev, "every row carries a grade slot even when ungraded"


def test_every_row_on_the_board_carries_an_evidence_block():
    b = desk.board(evidence={"s6": {"bybit": 0.413, "b_lo": 0.294,
                                    "b_hi": 0.524, "bybit_n": 4728}})
    for r in b["ready"] + b["watching"] + b["holding"]:
        assert r.get("evidence") is not None, f"{r.get('engine')} row has no grade"
        assert r.get("engine") and r.get("market")


def test_one_broken_engine_does_not_blank_the_others(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("exchange down")
    monkeypatch.setattr(desk, "_s6", boom)
    b = desk.board()
    assert b["why"]["s6"]["error"]
    assert "s5" in b["why"] and "s7" in b["why"]


def test_the_crypto_half_touches_no_network(monkeypatch):
    """The readings exist so that it does not have to. This asserts the half
    that CAN be free actually is — the stock half is a separate claim below,
    because monkeypatching urlopen never covered it and the first version of
    this test passed while board() opened nine sockets to TWSE."""
    import socket
    orig = socket.socket.connect
    seen = []
    monkeypatch.setattr(socket.socket, "connect",
                        lambda self, addr: (seen.append(addr), orig(self, addr))[1])
    for engine in ("s5", "s7"):
        desk._crypto(engine, {}, time.time())
    desk._s6({}, time.time())
    assert not seen, f"a crypto engine hit the network: {seen[:3]}"


def test_the_stock_half_goes_through_the_shared_quote_cache():
    """It DOES fetch, and saying otherwise is what this replaced. What makes
    that acceptable is that it is stocks_data's 30s cache — the same one /tw,
    /us and /stocks use — so two open pages cost one request, not two."""
    src = open(os.path.join(HERE, "desk.py"), encoding="utf-8").read()
    assert "stocks_data._cached" in src, \
        "the module no longer says where the stock half's fetches go"
    assert "Do not restate this as free." in src
    import stocks_data
    assert callable(stocks_data._cached)


def test_sessions_name_every_market_the_board_can_show():
    markets = {s["market"] for s in desk.sessions()}
    assert markets == {"crypto", "tw", "us"}


def test_the_muted_list_says_why_each_detector_is_absent():
    """An absence with no reason attached reads as an oversight — and these
    are the detectors whose panels the reader sees on every other page."""
    b = desk.board()
    assert len(b["muted"]) >= 5
    for m in b["muted"]:
        assert m["note_zh"] and m["note_en"]


# ── the page ────────────────────────────────────────────────────────────────
@pytest.fixture
def client():
    """LOGIN_DISABLED is process-wide, so it has to be put back. Leaving it on
    made three login-gate tests in other files pass a 200 as though it were a
    redirect — a fixture that silently disarms other people's guards."""
    import app
    was = app.app.config.get("LOGIN_DISABLED", False)
    app.app.config["LOGIN_DISABLED"] = True
    try:
        with app.app.test_client() as c:
            yield c
    finally:
        app.app.config["LOGIN_DISABLED"] = was


def test_the_page_and_its_api_answer(client):
    assert client.get("/desk").status_code == 200
    r = client.get("/api/desk")
    assert r.status_code == 200
    d = r.get_json()
    for k in ("ready", "watching", "holding", "sessions", "muted"):
        assert k in d


def test_the_api_passes_the_same_measured_objects_the_strategies_page_uses(client):
    """Not a similar number — the same source. This is the guard against the
    S7 drift returning by a different door."""
    import app
    src = open(os.path.join(HERE, "app.py"), encoding="utf-8").read()
    fn = src[src.index("def api_desk("):]
    fn = fn[:fn.index("\n@app.route")]
    for name in ("_s5_params", "_s6_params", "_s7_params"):
        assert name in fn, f"{name} is not the source of the desk's grades"
    d = client.get("/api/desk").get_json()
    want = (app._s6_params() or {}).get("measured") or {}
    for r in d["ready"] + d["watching"] + d["holding"]:
        if r.get("engine") == "S6" and (r.get("evidence") or {}).get("per") is not None:
            assert r["evidence"]["per"] == want.get("bybit")


def test_the_old_trade_log_page_is_gone_and_its_engine_is_not():
    """The page was deleted; trade_log.py still gates live zone orders through
    overhead() and still records every zone/flip signal. Deleting the module
    with the page would have silently disarmed that."""
    import app
    assert not os.path.exists(os.path.join(HERE, "templates", "trades.html"))
    rules = {str(r) for r in app.app.url_map.iter_rules()}
    assert "/trades" not in rules and "/api/trade_log" not in rules
    import trade_log
    assert callable(trade_log.overhead) and callable(trade_log.note)
    exec_src = open(os.path.join(HERE, "zone_bybit_exec.py"), encoding="utf-8").read()
    assert "trade_log.overhead(row)" in exec_src


def test_the_nav_points_at_the_desk():
    with open(os.path.join(HERE, "templates", "_nav.html"), encoding="utf-8") as f:
        nav = f.read()
    assert "/desk" in nav and "desk_page" in nav
    assert "/trades" not in nav and "trades_page" not in nav


# ── bilingual ───────────────────────────────────────────────────────────────
def test_every_chinese_string_in_the_page_script_sits_inside_a_bilingual_call():
    """The one-sided-string trap: a t() call with only Chinese in it survives
    into English mode looking deliberate. Every sentence here is built around a
    live number, which is why the shared phrase table cannot reach them.

    Matched by BRACKET DEPTH, not by a fixed lookback. The first version
    scanned four lines back, which passed only because no bilingual call had
    yet grown past four lines — adding one sentence to the footer broke it, and
    a guard that fails when correct code is reformatted gets loosened rather
    than believed.
    """
    html = _page()
    js = html[html.index("<script>"):]

    # Character spans covered by a t( ... ) call, by matching parentheses.
    spans, i = [], 0
    while True:
        i = js.find("t(", i)
        if i < 0:
            break
        # a real call, not the tail of an identifier like `format(`
        if i and (js[i - 1].isalnum() or js[i - 1] in "_.$"):
            i += 2
            continue
        depth, j = 0, i + 1
        while j < len(js):
            if js[j] == "(":
                depth += 1
            elif js[j] == ")":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        spans.append((i, j))
        i += 2

    def covered(pos):
        return any(a <= pos <= b for a, b in spans)

    cjk = re.compile(r"[一-鿿]")
    pos = 0
    for line in js.split("\n"):
        stripped = line.strip()
        if cjk.search(line) and not stripped.startswith(("//", "*")):
            hit = pos + line.index(cjk.search(line).group())
            assert covered(hit), \
                f"Chinese outside a bilingual call: {stripped[:70]}"
        pos += len(line) + 1


def test_the_page_reads_the_active_language():
    js = _page()
    assert "window.wolfLang" in js


def test_the_server_supplies_both_languages_for_every_note():
    """A note written in one language only would render blank in the other."""
    b = desk.board()
    for m in b["muted"]:
        assert m["note_zh"] and m["note_en"]
    import desk as D
    for engine in ("s5", "s6", "s7"):
        zh, en = D.NOTES[engine]
        assert zh and en


def test_the_page_paints_its_own_background():
    """Carried over from the page this replaced. Every page here paints its
    own ground; a page that does not lets the translucent sidebar pick up a
    different colour than it has everywhere else — which is measured by the
    pixel-sampling guards in test_nav_footer.py, and is how this was caught.
    """
    html = _page()
    body = html[html.index("body {"):]
    body = body[:body.index("}")]
    assert "--wolf-slate" in body, "the page has no background of its own"


def test_the_engine_explanation_is_printed_once_not_once_per_row():
    """Five 台股 setups printed the same two-line paragraph five times. A page
    that repeats its most important sentence on every row teaches the reader to
    skip it. The GRADE still rides on every row — that is what the sort is by."""
    js = _page()
    assert "function rows(" in js, "rows are still mapped one at a time"
    assert "evidence(r.evidence, withNote)" in js
    assert "var note = withNote ?" in js
    # the grade word itself must NOT be behind the same flag
    ev = js[js.index("function evidence("):js.index("function why(")]
    word_line = [ln for ln in ev.split("\n") if "out = [" in ln][0]
    assert "withNote" not in word_line, "the verdict word became conditional"


# ── the readings the watch tier is built on ─────────────────────────────────
def _rising_bars(n, start=100.0, step=0.5, last_drop=0.0):
    """Bars climbing steadily, so the close sits above a long trend average."""
    out, px = [], start
    for i in range(n):
        px += step
        out.append([1_700_000_000_000 + i * 900_000, px, px, px, px, 10.0])
    if last_drop:
        px2 = out[-1][4] * (1 - last_drop)
        out[-1] = [out[-1][0], px2, px2, px2, px2, 10.0]
    return out


def test_s5_records_where_every_coin_sits_not_only_the_ones_that_fire(monkeypatch):
    """S5 had no reading() at all and S6 had one NOTHING had ever called. The
    watch tier does not exist without them, and "nothing fired" cannot be told
    apart from "nothing is anywhere near" — the same shape as a book with a
    tick() no caller invokes."""
    import strategy5 as S5
    import strategy5_scan as SC

    bars = _rising_bars(S5.MIN_CANDLES + 5)

    class C:
        def fetch_ohlcv(self, sym, tf, since=None, limit=None):
            return bars

    monkeypatch.setattr(SC, "universe", lambda c: ["AAA/USDT:USDT",
                                                   "BBB/USDT:USDT"])
    monkeypatch.setattr(SC, "PACE_SEC", 0)
    monkeypatch.setattr(SC.S5O, "note", lambda *a, **k: False)
    monkeypatch.setattr(SC.S5O, "load", lambda: {"rows": []})
    out = SC.sweep(client=C())
    assert out["fired"] == 0, "this fixture is meant to fire nothing"
    assert len(out["readings"]) == 2, "a sweep that fires nothing recorded nothing"
    r = out["readings"][0]
    for k in ("close", "rsi", "above_pct", "qualifies", "base", "sym"):
        assert k in r, f"the reading has no {k}"


def test_s6_hands_its_readings_to_tick_rather_than_writing_state_itself():
    """tick() owns the one atomic write of the state file. A second writer
    racing it is how an update is silently lost."""
    for mod in ("strategy5_scan.py", "strategy6_scan.py"):
        src = open(os.path.join(HERE, mod), encoding="utf-8").read()
        sweep = src[src.index("def sweep("):src.index("def tick(")]
        assert 'out["readings"] = readings' in sweep, f"{mod} drops its readings"
        assert "os.replace" not in sweep, f"{mod} writes state from sweep()"
        tick = src[src.index("def tick("):]
        assert 'res.pop("readings"' in tick, f"{mod}'s tick never stores them"


def test_s6_will_not_stamp_a_holiday_sweep_as_todays_readings():
    """On a US holiday the loop still runs and still returns a full set,
    computed from YESTERDAY's bar. Overwriting with those would date-stamp
    stale numbers as current, and the desk ages readings by that stamp."""
    src = open(os.path.join(HERE, "strategy6_scan.py"), encoding="utf-8").read()
    tick = src[src.index("def tick("):]
    assert "if fresh and readings is not None:" in tick


def test_the_actionable_count_says_when_none_of_it_is_well_evidenced():
    """"⭐ Actionable now: 5" reads as encouragement. A reader skimming the
    headings takes the number at face value, and on a day when all five come
    from 台股 — a rule measured to lose to a random entry day in the same
    stock — the number alone is the wrong impression."""
    js = _page()
    assert "with positive evidence" in js
    assert "none from a rule with positive evidence" in js
    assert "沒有一筆來自已證實有正期望值的規則" in js


def test_the_page_does_not_tell_the_reader_it_fetches_nothing():
    """It said so, and it was opening nine sockets to TWSE at the time. A page
    whose whole argument is "the numbers here are what was measured" cannot
    carry a false claim about itself in its own footer."""
    js = _page()
    assert "fetches nothing" not in js
    assert "不再抓任何資料" not in js
    assert "30s cache" in js and "30 秒快取" in js


def test_a_signal_with_no_fire_time_is_not_treated_as_fresh():
    """A missing timestamp is not evidence of recency. Read the other way it
    would park every unstamped row in 現在可做 forever."""
    now = time.time()
    assert desk._fresh(now - 60, now) is True
    assert desk._fresh(now - 86400, now) is False
    assert desk._fresh(None, now) is False
    assert desk._fresh(0, now) is False


def test_the_page_survives_the_routes_error_payload():
    """/api/desk degrades to {"error": ...} rather than 500ing. Rendered
    blind that printed "undefined Wed" in the date slot, which reads as a
    clock bug rather than as a board that did not load."""
    js = _page()
    assert "the board failed to load" in js and "讀取看板失敗" in js
    assert "d = d || {};" in js


def test_the_route_degrades_instead_of_500ing():
    import app
    src = open(os.path.join(HERE, "app.py"), encoding="utf-8").read()
    fn = src[src.index("def api_desk("):]
    fn = fn[:fn.index("\n@app.route")]
    assert "except Exception" in fn and "200" in fn
    assert '"ready": []' in fn and '"error"' in fn
    del app


def test_every_row_says_whether_it_is_a_position_or_a_paper_record():
    """📌 手上 is not a portfolio while every engine is disarmed.

    LIVE_TRADING=false and S5/S6/S7_LIVE=false, so each exec module's enabled()
    gate refuses before an order exists — the books are a forward paper record,
    which is this project's deliberate posture, not a bug. What WAS a bug is
    that the page showed 28 of those under 📌 手上 / "Holding" and offered
    「目前沒有部位。」 / "No open positions." as the empty state, which fixes the
    reading of the non-empty state as money at risk.

    `live` is asked of the exec module rather than re-derived here, so a second
    opinion about whether real money is involved cannot appear in this file.
    """
    import desk
    import strategy5_outcomes
    import strategy7_outcomes

    # The conftest guard points every book at an empty tmp file, so this test
    # has to bring its own rows — reading the production books made it pass or
    # fail on whatever the engines happened to be holding (and, under the
    # guard, always fail: "the books are empty"). One S5 row being carried and
    # one S7 row still waiting for its entry cover both `holding` and `ready`.
    now = time.time()
    strategy5_outcomes.save({"rows": [{
        "base": "TESTA", "side": "long", "entry": 1.0, "exit_price": None,
        "fired_ts": now - 6 * 3600, "due_ts": now + 18 * 3600}]})
    strategy7_outcomes.save({"rows": [{
        "ticker": "TESTB", "side": "long", "entry": None, "exit_price": None,
        "fired_ts": now - 3600}]})

    b = desk.board(now_ts=now)
    rows = (b.get("holding") or []) + (b.get("ready") or [])
    ids = {r.get("id") for r in rows}
    assert {"TESTA", "TESTB"} <= ids, f"seeded rows missing from the board: {ids}"
    for r in rows:
        assert r.get("live") in (True, False), (
            f'{r.get("id")} has live={r.get("live")!r} — neither a position '
            f'nor a paper record')
    armed = desk._armed()
    for r in rows:
        eng = str(r.get("engine", "")).lower()
        if eng in armed:
            assert r["live"] is armed[eng]
        else:
            # TW/US have no executor at all, so there is nothing that could
            # place an order and the row must not claim otherwise.
            assert r["live"] is False


def test_an_armed_engine_stamps_its_rows_as_real_and_only_its_rows(monkeypatch):
    """Every engine is disarmed today, so the test above only ever sees
    live=False. This one arms S5 alone and checks the stamp follows the gate
    per engine — the case that matters on the day something is re-armed."""
    import desk
    import strategy5_outcomes
    import strategy7_outcomes
    now = time.time()
    strategy5_outcomes.save({"rows": [{
        "base": "TESTA", "side": "long", "entry": 1.0, "exit_price": None,
        "fired_ts": now - 6 * 3600, "due_ts": now + 18 * 3600}]})
    strategy7_outcomes.save({"rows": [{
        "ticker": "TESTB", "side": "long", "entry": None, "exit_price": None,
        "fired_ts": now - 3600}]})
    monkeypatch.setattr(desk, "_armed",
                        lambda: {"s5": True, "s6": False, "s7": False})
    b = desk.board(now_ts=now)
    live = {r["id"]: r["live"] for r in (b["holding"] + b["ready"])}
    assert live["TESTA"] is True
    assert live["TESTB"] is False


def test_an_unreadable_exec_gate_is_reported_as_not_armed(monkeypatch):
    """The safe direction for a label that says "this is a real position"."""
    import importlib

    import desk
    real = importlib.import_module

    def boom(name, *a, **k):
        if name.endswith("_exec"):
            raise ImportError("gone")
        return real(name, *a, **k)

    monkeypatch.setattr(importlib, "import_module", boom)
    assert desk._armed() == {"s5": False, "s6": False, "s7": False}


def test_the_board_reports_engine_staleness_outside_the_empty_state():
    """A stale engine used to be invisible on any day the others had rows.

    `_why_empty()` computes {scanned, age_h, stale, blind, never, error} for all
    five engines and the template consumed it in exactly one place — the note
    shown when a section is EMPTY. On the day this was found S6's readings were
    38.6 hours old while 現在可做 and 接近觸發 both had rows, so the note never
    rendered and S6's absence was indistinguishable from "S6 looked and found
    nothing". The two are completely different claims.
    """
    import os
    import re

    import desk
    b = desk.board()
    why = b.get("why") or {}
    assert why, "the board no longer reports per-engine health"
    for k, v in why.items():
        assert set(v) >= {"stale", "blind", "never", "error"}, k

    tpl = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "templates", "desk.html")
    with open(tpl, encoding="utf-8") as f:
        html = f.read()
    # Rendered unconditionally on every paint, not only from the empty branch.
    assert "paintHealth(d)" in html
    body = html[html.index("function render(d)"):]
    assert re.search(r"paintHealth\(d\);\s+document\.getElementById\('d-ready'\)", body), \
        "the health strip is no longer painted before the sections"
