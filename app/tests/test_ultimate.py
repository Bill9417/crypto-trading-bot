"""👑 終極組合 — the Ultimate portfolio card, its phone exception, its inputs.

Owner, 2026-10-03: 「Yes please I wanna have a ultimate signal on the
dashboard」. labs/ultimate_20261003.py found ONE combination that passed: half
S9 (BTC/ETH trend, spot) and half S6 (US dips), reset monthly. What must hold:
  · the card's numbers are the lab's appended RESULTS, dated — never retyped;
  · both legs' state is READ from their engines, and the allocation follows
    the lab's book (25% per held coin; 10 first-come slots of 5%);
  · the phone exception is the owner's and NOTHING more: both legs' entries
    and exits reach the phone as 👑 — status() still keeps `passing` and
    `trial` forward-only, and every other book's exits stay off the phone;
  · S6 prints tomorrow's exit price for every held name, even one that left
    today's universe, and a held name never re-fires;
  · a featured card added after a layout was saved starts at the top.
"""
import os
import re

import pytest

import alert_ledger
import dashboard_layout as L
import phone_gate as G
import reality
import strategy6 as S6
import strategy6_outcomes as S6O
import ultimate as U
import web_push as W

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N = reality.MIN_N_FOR_VERDICT


# ── the numbers are the lab's ───────────────────────────────────────────────
def test_the_card_quotes_the_labs_appended_results_and_dates_them():
    lab = open(os.path.join(APP, U.MEASURED["lab"]), encoding="utf-8").read()
    res = lab[lab.index("RESULTS"):]
    m = U.MEASURED
    assert f"CAGR +{m['cagr']}%  MDD {m['mdd']}%  Sharpe {m['sharpe']}" in res
    years = " ".join(f"{y[2:]}:{v:+d}" for y, v in m["by_year"].items())
    assert years in res, years
    assert f"halves +{m['halves'][0]}% / +{m['halves'][1]}%" in res
    assert f"+{m['corr']:.2f}" in res and f"+{m['double_cost_cagr']}%" in res
    assert m["measured"] == "2026-10-03" and m["years_up"] == sum(v > 0 for v in m["by_year"].values())


def test_a_leg_without_a_verdict_says_so_and_never_claims_one():
    ok = U.evidence({"ok": True, "n": 40, "unit": "pct", "per_trade": 1.0})
    trial = U.evidence({"trial": True, "n": 20, "unit": "pct", "per_trade": 4.12})
    none = U.evidence({"n": 0, "unit": "pct"})
    assert ok["tag"] == "proven" and trial["tag"] == "trial" and none["tag"] == "approved"
    assert "業主核准" in none["zh"] and U.APPROVED["date"] in none["en"]
    assert "前瞻紀錄通過" not in none["zh"] and "試用中" not in none["zh"]
    assert U.evidence(None)["tag"] == "approved"


# ── the allocation follows the lab's book ───────────────────────────────────
def _rows(n_live, waiting=()):
    rows = []
    for i in range(n_live):
        tk = f"T{i:02d}"
        rows.append({"ticker": tk, "fired_ts": 1000 + i, "signal_close": 10.0,
                     "entry": None if tk in waiting else 10.0, "entry_ts": 2000 + i,
                     "exit_price": None})
    rows.append({"ticker": "OLD", "fired_ts": 1, "entry": 9.0, "exit_price": 9.5,
                 "exit_ts": 5, "net_pct": 5.5, "exit_reason": "收盤站上 5 日均"})
    return rows


def test_the_allocation_is_the_labs_book(monkeypatch):
    import watch_setups
    monkeypatch.setattr(watch_setups, "s9_block", lambda prices: {"coins": [
        {"base": "BTC", "long": True, "low_out": 70000.0}, {"base": "ETH", "long": False, "high_in": 3000.0}],
        "readings_ts": 1.0})
    monkeypatch.setattr(G, "status", lambda board=None: {"engines": [], "passing": [], "trial": [], "ultimate": ["s9", "s6"]})
    files = {"s6_outcomes.json": {"rows": _rows(12, waiting=("T03",))},
             "s6_scan_state.json": {"readings": [{"ticker": "T00", "close": 11.0, "exit_above": 10.5}],
                                    "last_day": "2026-10-02"}}
    monkeypatch.setattr(U, "_read", lambda name: files.get(name, {}))
    v = U.view({})
    held, waiting = v["legs"]["s6"]["held"], v["legs"]["s6"]["waiting"]
    assert [h["ticker"] for h in held][:3] == ["T00", "T01", "T02"], "first come, by fired_ts"
    assert [w["ticker"] for w in waiting] == ["T03"]
    assert [h["in_portfolio"] for h in held].count(True) == 9, "10 slots, one of them is waiting to buy"
    a = v["allocation"]
    assert a["s9"] == U.S9_EACH and a["s6"] == 9 * U.S6_EACH and a["s6_waiting"] == 1
    assert a["cash"] == pytest.approx(100 - U.S9_EACH - 9 * U.S6_EACH)
    assert held[0]["move_pct"] == pytest.approx(10.0) and held[0]["exit_above"] == 10.5
    assert held[1]["move_pct"] is None and held[1]["exit_above"] is None, "no reading → unknown, never 0"
    assert v["legs"]["s6"]["recent"][0]["ticker"] == "OLD"


# ── the phone exception ─────────────────────────────────────────────────────
def _e(key, n=0, ci=None, per=None, unit="pct", cost=0.06):
    return {"key": key, "zh": key, "en": key, "unit": unit, "n": n, "ci": list(ci) if ci else None,
            "cost": cost, "per_trade": per}


@pytest.fixture
def phone(tmp_path, monkeypatch):
    for name in ("KEYS_FILE", "SUBS_FILE", "SENT_FILE"):
        monkeypatch.setattr(W, name, str(tmp_path / f"{name}.json"))
    monkeypatch.setattr(G, "STATE_FILE", str(tmp_path / "gate.json"))
    W.subscribe({"endpoint": "https://web.push.apple.com/x", "keys": {"p256dh": "B", "auth": "a"}})
    got = []
    monkeypatch.setattr(W, "notify_once", lambda key, title, body, url="/", **k:
                        got.append({"key": key, "title": title, "body": body, "url": url, **k}) or True)
    monkeypatch.setattr(G, "_board", lambda: {"engines": [
        _e("s9"), _e("s6", n=20, ci=(0.94, 7.3), per=4.12),
        _e("zone", n=1600, ci=(-0.44, -0.28), per=-0.36, unit="R", cost=None)]})
    return got


def test_status_keeps_its_verdicts_forward_only(phone):
    st = G.status()
    assert st["ultimate"] == list(U.LEGS)
    assert "s9" not in st["passing"] and "s9" not in st["trial"], \
        "the owner's exception must not read as a forward verdict anywhere"
    assert st["trial"] == ["s6"]


def test_s9_reaches_the_phone_as_the_owners_exception_and_says_so(phone):
    assert G.offer("s9", {"key": "s9|BTC|1", "ticker": "BTC", "signal_close": 87000.0}, background=False)
    p = phone[-1]
    assert p["key"] == "gate:s9|BTC|1" and p["kind"] == "ultimate" and p["pref"] == "ultimate"
    assert p["title"].startswith("👑 買進 BTC") and "現貨" in p["body"] and "業主核准" in p["body"]
    assert p["texts"]["en"][0].startswith("👑 Buy BTC") and "SPOT" in p["texts"]["en"][1]
    assert p["url"] == "/#ultimate-card"


def test_s6_entries_carry_their_trial_record(phone):
    assert G.offer("s6", {"key": "s6|HOOD|1", "ticker": "HOOD", "signal_close": 116.46}, background=False)
    p = phone[-1]
    assert p["title"].startswith("👑 買進 HOOD") and "限價單" in p["body"] and "試用中" in p["body"]
    assert f"還要 {N - 20} 筆才算證明" in p["body"] and "more trades to prove" in p["texts"]["en"][1]
    assert re.search(r"台北 \d\d/\d\d \d\d:00", p["body"]), "an entry must say WHEN, in Taipei time"


def test_a_legs_exit_reaches_the_phone_and_no_other_books_does(phone):
    assert G.offer_exit("s6", {"key": "s6|HOOD|1", "exit_reason": "收盤站上 5 日均",
                               "net_pct": 2.31}, background=False)
    p = phone[-1]
    assert p["key"] == "exit:s6|HOOD|1" and p["title"].startswith("👑 賣出 HOOD")
    assert "+2.31%" in p["body"] and "close above the 5-day average" in p["texts"]["en"][1]
    assert "還持有的話" in p["body"] and "still holding?" in p["texts"]["en"][1]
    assert G.offer_exit("s9", {"key": "s9|ETH|1", "exit_reason": "收盤跌破 20 日低點"}, background=False)
    assert "20-day low" in phone[-1]["texts"]["en"][1]
    before = len(phone)
    assert not G.offer_exit("zone", {"key": "zone|X|1", "net_pct": 1.0}, background=False)
    assert not G.offer("zone", {"key": "zone|X|2"}, background=False)
    assert len(phone) == before


def test_the_ledger_offers_exits_and_still_offers_only_alerts_to_the_entry_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(alert_ledger, "LEDGER_FILE", str(tmp_path / "ledger.jsonl"))
    entries, exits = [], []
    monkeypatch.setattr(G, "offer", lambda book, f, **k: entries.append((book, f.get("key"))))
    monkeypatch.setattr(G, "offer_exit", lambda book, f, **k: exits.append((book, f.get("key"))))
    alert_ledger.append("alert", book="s6", key="s6|A|1")
    alert_ledger.append("outcome", book="s6", key="s6|A|1", net_pct=1.0)
    assert entries == [("s6", "s6|A|1")] and exits == [("s6", "s6|A|1")]


def test_the_push_kind_and_the_phone_switch_exist():
    assert "ultimate" in W.KINDS
    src = open(os.path.join(APP, "app.py"), encoding="utf-8").read()
    assert 'k == "ultimate"' in src and '"ultimate": prefs.get("ultimate", True)' in src


# ── S6 prints tomorrow's exit price ─────────────────────────────────────────
def _bars(closes):
    return [(i * 86400, c, c, c, c, 1) for i, c in enumerate(closes)]


def test_the_exit_price_is_exactly_the_close_that_triggers_the_exit():
    base = [100.0 + (i % 7) for i in range(S6.MIN_BARS + 10)]
    lvl = S6.reading(_bars(base))["exit_above"]
    for nudge, expect in ((+0.01, True), (-0.01, False)):
        nxt = base + [lvl + nudge]
        assert bool(S6.should_exit(_bars(nxt), held_days=1)) is expect


def test_a_held_name_keeps_its_reading_off_the_universe_and_never_refires(monkeypatch):
    import strategy6_scan as SC
    bars = _bars([100.0 + (i % 5) for i in range(S6.MIN_BARS + 5)])
    fired = []
    monkeypatch.setattr(SC, "universe", lambda c=None: [("AAA", "AAA/USDT:USDT")])
    monkeypatch.setattr(SC, "_closed_daily", lambda t, n: bars)
    monkeypatch.setattr(SC, "PACE_SEC", 0)
    monkeypatch.setattr(S6, "signal", lambda d: {"side": "long", "close": 1.0, "rsi": 5.0, "above_pct": 1.0})
    monkeypatch.setattr(S6O, "load", lambda: {"rows": [{"ticker": "HOOD", "exit_price": None}], "since": None})
    monkeypatch.setattr(S6O, "note", lambda sig, tk, **k: fired.append(tk) or True)
    monkeypatch.setattr(S6O, "save", lambda store: None)
    out = SC.sweep(now_ts=10 ** 9)
    got = {r["ticker"]: r for r in out["readings"]}
    assert "HOOD" in got and got["HOOD"]["held"] is True and got["HOOD"]["exit_above"] is not None
    assert fired == ["AAA"], "a held name re-fired"


# ── the board ───────────────────────────────────────────────────────────────
def test_a_featured_card_starts_at_the_top_until_someone_moves_it():
    assert L.CARD_IDS[0] == "ultimate" and "ultimate" in L.FEATURED
    assert L.normalise({"order": ["news", "picks"]})["order"][:3] == ["ultimate", "news", "picks"]
    assert L.normalise({"order": ["picks", "ultimate"]})["order"][:2] == ["picks", "ultimate"]


def test_the_card_draws_only_what_the_payload_carries():
    html = open(os.path.join(APP, "templates", "index.html"), encoding="utf-8").read()
    assert 'data-card="ultimate"' in html and 'id="ultimate-card"' in html and 'id="pm-ult"' in html
    i = html.index("if (window.wolfCardOff && window.wolfCardOff('ultimate')) return;")
    js = html[i:html.index("wolfLive('ultimate', load, 300000);", i)]
    for typed in ("21.3", "22.5", "1.07", "0.08", "19.4", "2018-03", "2026-10-03", "4.12"):
        assert typed not in js, f"the card hard-codes {typed!r} instead of reading it"
    assert re.search(r"fetch\('/api/ultimate'", js)


def test_the_endpoint_serves_the_view(monkeypatch):
    import app as APPM
    import watch_setups
    monkeypatch.setattr(watch_setups, "bybit_prices", lambda syms: {})
    APPM.app.config["TESTING"] = True
    c = APPM.app.test_client()
    with c.session_transaction() as s:
        s["_user_id"] = "1"
        s["_fresh"] = True
    d = c.get("/api/ultimate").get_json()
    assert d["measured"]["measured"] == U.MEASURED["measured"]
    assert set(d["legs"]) == {"s9", "s6"} and {"s9", "s6", "cash"} <= set(d["allocation"])
