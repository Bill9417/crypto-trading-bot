"""⭐ by evidence — owner, 2026-10-02: 「the high quality on the web is actually
not that precise, also needs to be modified」 and 「send the best and high
quality signal」.

What must hold:
  · a ⭐ is judged on its FORWARD record: proven (n ≥ 30, 95% lower bound
    above 0), losing (upper bound below 0), else unproven;
  · the dashboard never calls a cut 高品質 — it is the board's 最佳篩選, and
    every ⭐ header carries the verdict, from the same numbers the phone uses;
  · the phone's trial tier carries an engine whose record is positive so far
    (lower bound above 0 after the follower's cost) but short of 30 trades.
"""
import os

import phone_gate as G
import star_evidence as E

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _src(*p):
    return open(os.path.join(APP, *p), encoding="utf-8").read()


def test_the_verdicts():
    assert E.verdict({"n": 40, "mean": 0.2, "ci": [0.05, 0.35]}) == "proven"
    assert E.verdict({"n": 20, "mean": 0.2, "ci": [0.05, 0.35]}) == "unproven"      # too few
    assert E.verdict({"n": 249, "mean": -0.31, "ci": [-0.48, -0.14]}) == "losing"
    assert E.verdict({"n": 50, "mean": -0.23, "ci": [-0.73, 0.26]}) == "unproven"
    assert E.verdict({"n": 1, "mean": 1.0, "ci": None}) == "unproven"


def test_the_words_say_worse_than_the_board_when_it_is():
    s = E._stats([-0.5, -0.4, -0.6, -0.45] * 10)
    a = E._stats([0.0, -0.1, 0.05, -0.02] * 20)
    zh, en = E._words("vegas", s, a, E.verdict(s))
    assert zh.startswith("實測虧損：40 筆，每筆 -0.49R") and "比看板全部" in zh
    assert en.startswith("measured losing: 40 trades") and "worse than the board overall" in en


def test_a_board_that_cannot_be_read_is_unproven_not_a_crash(monkeypatch):
    monkeypatch.setattr(E, "_measure", lambda b: (_ for _ in ()).throw(RuntimeError("gone")))
    b = E.board("flip")
    assert b["verdict"] == "unproven" and b["n"] == 0


def test_the_dashboard_says_best_filter_with_its_verdict():
    idx = _src("templates", "index.html")
    code = "\n".join(ln for ln in idx.splitlines() if not ln.strip().startswith(("/*", "*", "//")))
    assert "T('高品質', 'High quality')" not in code and "('高品質', 'High quality')" not in code
    assert code.count("wolfStarVerdict(") >= 3 and "board: 'flip'" in code and "board: 'vegas'" in code
    assert "board: 'thrust'" in code and "wolfStarVerdict('zone')" in code and "wolfStarVerdict('oi')" in code
    assert "⭐ 只看最佳篩選" in idx and "T('只看最佳篩選', 'Best filters only')" in idx
    assert "window.WOLF_STAR_EVIDENCE = {{ (star_evidence if star_evidence is defined else {})|tojson }}" in idx


def test_the_phone_menu_is_off_unless_proven():
    idx = _src("templates", "index.html")
    assert "var on = stars[b] === true" in idx
    app = _src("app.py")
    assert "prefs.get(k, star_evidence.ok(k))" in app


# ── the trial tier ──────────────────────────────────────────────────────────
def _e(n, ci, cost=0.06, key="s6"):
    return {"key": key, "zh": "美股回檔", "en": "US pullback", "unit": "pct", "n": n, "ci": ci,
            "cost": cost, "per_trade": 4.1}


def test_a_positive_record_short_of_thirty_is_on_trial():
    j = G.judge(_e(20, [0.94, 7.3]))
    assert not j["ok"] and j.get("trial") and "試用中 20/30" in j["zh"]


def test_trial_needs_ten_trades_and_a_lower_bound_above_the_followers_cost():
    assert not G.judge(_e(9, [0.94, 7.3])).get("trial")                       # too few
    extra = G.FOLLOWER_RT_PCT - 0.06
    assert not G.judge(_e(20, [extra - 0.01, 7.3])).get("trial")              # inside the cost
    assert not G.judge(_e(20, None)).get("trial")


def test_the_summary_names_the_trial_engine():
    st = G.status({"engines": [_e(20, [0.94, 7.3])]})
    assert st["trial"] == ["s6"] and st["passing"] == []
    assert "試用中：美股回檔 20/30" in st["summary"]["zh"]


def test_a_trial_alert_is_labelled_as_one(monkeypatch, tmp_path):
    import web_push as W
    for name in ("KEYS_FILE", "SUBS_FILE", "SENT_FILE", "LOG_FILE"):
        monkeypatch.setattr(W, name, str(tmp_path / f"{name}.json"))
    monkeypatch.setattr(G, "STATE_FILE", str(tmp_path / "gate.json"))
    W.subscribe({"endpoint": "https://web.push.apple.com/x", "keys": {"p256dh": "B", "auth": "a"}})
    got = []
    monkeypatch.setattr(W, "notify_once", lambda key, title, body, url="/", **k: got.append((title, body, k)) or True)
    # S7, not S6: S6 is a 👑 leg since 2026-10-03 and goes out through the
    # Ultimate path (tests/test_ultimate.py) — still saying it is on trial.
    monkeypatch.setattr(G, "_board", lambda: {"engines": [_e(20, [0.94, 7.3], key="s7")]})
    assert G.offer("s7", {"key": "s7|SOL|1", "ticker": "SOL", "signal_close": 219.4}, background=False)
    title, body, k = got[0]
    assert title.endswith("（試用中）") and "還要 10 筆才算證明" in body and k["kind"] == "trial"
