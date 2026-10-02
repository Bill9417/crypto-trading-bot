"""壓力翻支撐 says it is not an entry signal — and says only what was measured.

2026-10-03, owner: 「so much lose — you have enough data to improve and
provide the best signal」. labs/flip_null.py re-simulated the forward record
against the same bracket at the same moment on a random coin: in both weeks
measured, the coin the board picked did worse. A target dial, the filter
search and the mirror short all failed to turn that into anything a buyer can
use. So the board states it above its cards (breakout_flip.MEASURED_LONG_NULL)
beside the engines whose forward record the phone gate backs right now — the
second half read live, because a list typed into a page is stale by Monday.
"""
import os

import app as APP
import breakout_flip as B

ROOT = os.path.dirname(os.path.abspath(APP.__file__))


def _client():
    APP.app.config["TESTING"] = True
    c = APP.app.test_client()
    with c.session_transaction() as s:
        s["_user_id"] = "1"
        s["_fresh"] = True
    return c


def test_the_measurement_backs_every_word_the_banner_says():
    m = B.MEASURED_LONG_NULL
    assert m["measured"] and os.path.exists(os.path.join(ROOT, m["lab"])), "a result must name its lab"
    ws = m["windows"]
    assert len(ws) >= 2, "「one week … the next」 needs two windows"
    for w in ws:
        lo, hi = w["edge_ci"]
        assert w["n"] > 0 and lo <= w["edge_vs_coin"] <= hi
        assert w["edge_vs_coin"] < 0, "the banner says it picked worse than random — in every window"
    assert any(w["edge_ci"][1] < 0 for w in ws), \
        "「worse than a random coin」 needs at least one interval wholly below zero"
    fades = [w["fade_net"] for w in ws]
    assert min(fades) < 0 < max(fades), "「shorting it won one week and lost the next」"


def test_the_endpoint_ships_the_measurement_and_a_live_list():
    d = _client().get("/api/flips").get_json()
    assert d["long_measured"]["measured"] == B.MEASURED_LONG_NULL["measured"]
    ev = d.get("evidence_backed")
    assert ev is None or isinstance(ev, list), "unknown is None, never a fabricated empty list"
    for e in ev or []:
        assert e.get("ok") or e.get("trial"), f"{e.get('key')} is listed without the gate backing it"
    src = open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()
    blk = src[src.index("def api_flips"):]
    blk = blk[:blk.index("\n@app.route")]
    assert "phone_gate.status()" in blk, "the list must be the gate's live judgement"


def test_the_board_draws_only_what_the_payload_carries():
    html = open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8").read()
    assert 'id="flip-warn"' in html
    i = html.index("function flipWarn(d)")
    fn = html[i:html.index("wolfLive('flips'", i)]
    assert "d.long_measured" in fn and "d.evidence_backed" in fn
    for typed in ("S6", "美股", "2026-", "0.37", "0.08", "4.12"):
        assert typed not in fn, f"the banner hard-codes {typed!r} instead of reading it"
