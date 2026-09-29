"""🔐 The tamper-evident ledger: every recorded trade and result on a hash chain.

What must hold, and why each is here:
  · the chain verifies, and ANY edit — a changed number, a dropped line, two
    lines swapped — is caught at the line where it happened;
  · the hash covers the stored text, so the browser (tests run the page's own
    verifier under node) agrees with the server byte for byte;
  · every book writes its alerts and results, under its own name;
  · the genesis line pins each book's totals, and "start + logged = now" is
    checked, so a headline that moves without a logged result is visible;
  · the suite can never write the production ledger.
"""
import json
import os
import shutil
import subprocess

import pytest

import alert_ledger as L

HERE = os.path.dirname(os.path.abspath(__file__))
NODE = shutil.which("node")


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    p = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(L, "LEDGER_FILE", str(p))
    monkeypatch.setattr(L, "_book_totals", lambda: {"flip": {"closed": 3, "tally_n": 10,
                                                             "tally_sum": -1.5}})
    return p


def _lines(p):
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


# ── the chain ───────────────────────────────────────────────────────────────
def test_the_first_event_is_preceded_by_a_genesis_commitment(ledger):
    L.append("alert", book="flip", key="X:1", entry=1.0)
    recs = _lines(ledger)
    assert [json.loads(r["data"])["kind"] for r in recs] == ["genesis", "alert"]
    assert json.loads(recs[0]["data"])["books"]["flip"]["tally_n"] == 10
    assert recs[0]["prev"] == L.GENESIS and recs[1]["prev"] == recs[0]["hash"]


def test_an_untouched_chain_verifies(ledger):
    for i in range(5):
        L.append("alert", book="zone", key=f"X:{i}", entry=1.0 + i)
    v = L.verify(L.read(str(ledger)))
    assert v["ok"] and v["n"] == 6 and v["head"] == _lines(ledger)[-1]["hash"]


@pytest.mark.parametrize("edit", ["number", "drop", "swap"])
def test_any_edit_is_caught_where_it_happened(ledger, edit):
    for i in range(4):
        L.append("outcome", book="flip", key=f"X:{i}", r=-1.0)
    lines = ledger.read_text(encoding="utf-8").splitlines()
    if edit == "number":                       # a loss quietly turned into a win
        lines[2] = lines[2].replace('\\"r\\":-1.0', '\\"r\\":2.0')
    elif edit == "drop":
        del lines[2]
    else:
        lines[2], lines[3] = lines[3], lines[2]
    ledger.write_text("\n".join(lines) + "\n", encoding="utf-8")
    v = L.verify(L.read(str(ledger)))
    assert not v["ok"] and v["broken_at"] == 3


def test_floats_are_written_without_noise(ledger):
    L.append("alert", book="flip", key="X:1", entry=0.1 + 0.2)
    assert '"entry":0.3' in _lines(ledger)[-1]["data"]


def test_the_suite_never_writes_the_production_ledger():
    assert L.LEDGER_FILE == L._DEFAULT_LEDGER_FILE
    assert L._path() is None
    assert L.append("alert", book="flip", key="X:1") is None


def test_a_ledger_failure_never_raises_into_a_book(ledger, monkeypatch):
    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(L, "_tail", boom)
    assert L.append("alert", book="flip", key="X:1") is None


# ── the browser agrees with the server ──────────────────────────────────────
def _page_verifier():
    src = open(os.path.join(os.path.dirname(HERE), "templates", "receipts.html"),
               encoding="utf-8").read()
    i = src.index("window.wolfVerifyLedger = function")
    return src[i:src.index("</script>", i)]


@pytest.mark.skipif(not NODE, reason="node not available")
def test_the_pages_own_verifier_agrees_and_catches_an_edit(ledger):
    for i in range(3):
        L.append("outcome", book="flip", key=f"X:{i}", r=-1.0, exit_price=1e-07)
    good = ledger.read_text(encoding="utf-8")
    bad = good.replace('\\"r\\":-1.0', '\\"r\\":2.0', 1)
    js = ("var window = {}; var crypto = globalThis.crypto;\n" + _page_verifier() +
          "\nPromise.all([window.wolfVerifyLedger(" + json.dumps(good) + "), "
          "window.wolfVerifyLedger(" + json.dumps(bad) + ")])"
          ".then(function (r) { console.log(JSON.stringify(r)); });")
    out = json.loads(subprocess.run([NODE, "-e", js], capture_output=True, text=True,
                                    check=True).stdout)
    assert out[0] == {"ok": True, "n": 4, "broken_at": None}
    assert out[1]["ok"] is False and out[1]["broken_at"] == 2


# ── every book writes, under its own name ───────────────────────────────────
BAR = 1_700_002_800_000


def _flip_sig(**kw):
    return {"symbol": "X/USDT:USDT", "base": "X", "ts": BAR, "blue_sky": True,
            "zone_top": 99.5, "zone_bottom": 98.5, "touches": 3,
            "plan": {"entry": 100.0, "sl": 98.0, "tp": 106.0, "rr": 3.0, "stop_pct": 2.0},
            **kw}


def _kinds_books(p):
    return [(json.loads(r["data"])["kind"], json.loads(r["data"]).get("book"))
            for r in _lines(p)[1:]]


def test_flip_and_zone_books_write_alerts_under_their_own_names(ledger, tmp_path):
    import flip_outcomes as F
    F.note(_flip_sig(), BAR / 1000 + 1200, path=str(tmp_path / "f.json"))
    F.note(_flip_sig(symbol="Z/USDT:USDT"), BAR / 1000 + 1200,
           path=str(tmp_path / "z.json"), book="zone")
    assert _kinds_books(ledger) == [("alert", "flip"), ("alert", "zone")]
    alert = json.loads(_lines(ledger)[1]["data"])
    assert alert["entry"] == 100.0 and alert["key"] == f"X/USDT:USDT:{BAR}"


def test_a_settled_flip_writes_its_outcome(ledger, monkeypatch):
    import flip_outcomes as F
    monkeypatch.setattr(F, "PACE_SEC", 0)

    class _C:
        def call(self, *a):
            return [[BAR + 2 * 900_000, 100, 106.5, 99.5, 106, 0]]
    store = F._blank()
    F.record(_flip_sig(), store, BAR / 1000 + 1200)
    F.evaluate_open(_C(), store, BAR / 1000 + 5 * 3600, book="zone")
    (kind, book), = _kinds_books(ledger)
    out = json.loads(_lines(ledger)[-1]["data"])
    assert (kind, book) == ("outcome", "zone") and out["outcome"] == "tp"


def test_vegas_and_thrust_are_told_apart_by_their_file(ledger, tmp_path):
    import vegas_outcomes as V
    sig = {"symbol": "X/USDT:USDT", "base": "X", "ts": BAR, "close": 1.0,
           "fire_px": 1.01, "atr_pct": 2.0}
    V.note(sig, BAR / 1000 + 3900, path=str(tmp_path / "vegas_outcomes.json"))
    V.note(sig, BAR / 1000 + 3900, path=str(tmp_path / "thrust_outcomes.json"))
    assert _kinds_books(ledger) == [("alert", "vegas"), ("alert", "thrust")]


def test_s5_writes_its_alert_and_its_result(ledger):
    import strategy5_outcomes as S5O
    store = {"rows": []}
    S5O.note({"entry": 1.0, "ts": BAR, "fire_px": 1.01}, "X/USDT:USDT", "X",
             store=store, now_ts=BAR / 1000 + 1200)

    class _C:
        def fetch_ohlcv(self, *a, **k):
            due = int(store["rows"][0]["due_ts"] * 1000)
            return [[due, 1, 1, 1, 1.05, 0]]
    S5O.settle(store, _C(), now_ts=store["rows"][0]["due_ts"] + 3600)
    assert _kinds_books(ledger) == [("alert", "s5"), ("outcome", "s5")]


def test_a_paper_book_logs_what_its_settler_filled_and_closed(ledger, tmp_path):
    import paper_book

    b = paper_book.Book(prefix="s9", store_file=str(tmp_path / "s9.json"), cost_pct=0.1,
                        should_exit=lambda *a: "", bars_for=lambda *a: (lambda t: []))
    store = b.load()                          # note() leaves the save to its caller
    b.note({"close": 10.0, "ts": BAR}, "X", store=store, now_ts=BAR / 1000 + 60)
    b.save(store)

    def settle(store, client=None, now_ts=None):
        r = store["rows"][0]
        r.update(entry=10.2, entry_ts=now_ts, exit_price=11.0, exit_ts=now_ts,
                 exit_reason="test", held_days=1, gross_pct=7.84, net_pct=7.74)
        return 1
    b.settle = settle
    b.tick(now_ts=BAR / 1000 + 10 * 86400)
    assert _kinds_books(ledger) == [("alert", "s9"), ("entry", "s9"), ("outcome", "s9")]


# ── the headline is checked against the chain ───────────────────────────────
def test_totals_then_plus_logged_results_must_equal_totals_now(ledger, monkeypatch, tmp_path):
    (tmp_path / "flip_outcomes.json").write_text(json.dumps(
        {"closed": [], "tally": {"all": {"n": 12, "sum": -2.0}}}), encoding="utf-8")
    monkeypatch.setattr(L, "BOOKS", {"flip": "flip_outcomes.json"})
    monkeypatch.setattr(L, "BOOK_DIR", str(tmp_path))
    L.append("outcome", book="flip", key="X:1", r=-1.0)
    L.append("outcome", book="flip", key="X:2", r=-1.0)
    c = L.web_view(str(ledger))["consistency"]["flip"]
    assert c == {"genesis": 10, "logged": 2, "now": 12, "ok": True}
    (tmp_path / "flip_outcomes.json").write_text(json.dumps(
        {"closed": [], "tally": {"all": {"n": 13, "sum": 0.0}}}), encoding="utf-8")
    assert L.web_view(str(ledger))["consistency"]["flip"]["ok"] is False


# ── the page, the API and the daily fingerprint ─────────────────────────────
def test_the_api_serves_the_exact_bytes_and_a_verdict(ledger):
    import app as A
    L.append("alert", book="flip", key="X:1", entry=1.0)
    with A.app.test_request_context():
        raw = A.api_ledger.__wrapped__()
        view = A.api_ledger_view.__wrapped__().get_json()
    assert raw.get_data(as_text=True) == ledger.read_text(encoding="utf-8")
    assert view["verify"]["ok"] is True and view["verify"]["n"] == 2


def test_the_daily_report_carries_the_fingerprint(ledger):
    import datetime
    import daily_report
    L.append("alert", book="flip", key="X:1", entry=1.0)
    msg = daily_report.build_report({}, datetime.datetime(2026, 9, 29, 8, 0))
    h = L.head(str(ledger))
    assert f"#{h['seq']} · {h['hash'][:16]}" in msg


def test_an_empty_ledger_adds_nothing_to_the_report(ledger):
    import datetime
    import daily_report
    assert "紀錄指紋" not in daily_report.build_report({}, datetime.datetime(2026, 9, 29, 8, 0))
