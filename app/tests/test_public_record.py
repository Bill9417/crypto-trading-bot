"""🔐 /record — the ledger anyone can check, 24 hours behind live."""
import json

import pytest

import alert_ledger as L


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "LEDGER_FILE", str(tmp_path / "l.jsonl"))
    monkeypatch.setattr(L, "_book_totals", lambda: {})
    return tmp_path / "l.jsonl"


def _write_at(monkeypatch, t, kind, **f):
    monkeypatch.setattr(L.time, "time", lambda: t)
    L.append(kind, **f)


def test_only_events_older_than_the_delay_are_public(ledger, monkeypatch):
    now = 2_000_000_000.0
    _write_at(monkeypatch, now - 3 * 86400, "alert", book="zone", key="ABC/USDT:USDT:1",
              symbol="ABC/USDT:USDT", side="long", entry=1.0)
    _write_at(monkeypatch, now - 2 * 86400, "outcome", book="zone", key="ABC/USDT:USDT:1",
              r=2.1, exit_price=1.2, outcome="tp")
    _write_at(monkeypatch, now - 3600, "alert", book="zone", key="NEW/USDT:USDT:2",
              symbol="NEW/USDT:USDT", side="long", entry=5.0)          # live — not public
    pre = L.public_prefix(now)
    assert [json.loads(r["data"])["kind"] for r in pre] == ["genesis", "alert", "outcome"]
    assert L.verify(pre)["ok"] is True                                  # a prefix verifies
    v = L.public_view(now)
    o = v["outcomes"][0]
    assert (o["base"], o["side"], o["entry"], o["result"], o["unit"]) == ("ABC", "long", 1.0, 2.1, "R")
    assert v["books"]["zone"]["n"] == 1 and "NEW" not in json.dumps(v)


def test_a_trade_that_predates_the_ledger_still_names_its_coin():
    assert L._base_of_key("s5|BTW/USDT:USDT|1790") == "BTW"
    assert L._base_of_key("s7|BTC|1790") == "BTC"
    assert L._base_of_key("0G/USDT:USDT:1790681400000") == "0G"


def test_the_page_is_public_and_the_full_ledger_is_not(ledger, monkeypatch):
    import app as A
    now = 2_000_000_000.0
    _write_at(monkeypatch, now - 3 * 86400, "outcome", book="s5", key="s5|X/USDT:USDT|1", net_pct=1.5)
    monkeypatch.setattr(L.time, "time", lambda: now)
    with A.app.test_client() as c:
        page = c.get("/record")
        raw = c.get("/record/ledger.jsonl")
        assert page.status_code == 200 and "公開紀錄" in page.get_data(as_text=True)
        lines = [json.loads(x) for x in raw.get_data(as_text=True).splitlines()]
        assert L.verify(lines)["ok"] and len(lines) == 2
        assert c.get("/api/ledger").status_code in (302, 401)          # the live one stays private


def test_the_public_page_carries_no_account_data(ledger, monkeypatch):
    """Paper results only — no balance, size, leverage or margin, in the
    visible text or in the data behind it."""
    import re
    import app as A
    now = 2_000_000_000.0
    _write_at(monkeypatch, now - 3 * 86400, "outcome", book="zone", key="X/USDT:USDT:1", r=-1.0)
    monkeypatch.setattr(L.time, "time", lambda: now)
    with A.app.test_client() as c:
        html = c.get("/record").get_data(as_text=True)
    text = re.sub(r"<style.*?</style>|<script.*?</script>|<[^>]+>", " ", html, flags=re.S)
    for word in ("balance", "餘額", "margin", "保證金", "leverage", "槓桿", "qty", "數量"):
        assert word not in text.lower(), word
    blob = json.dumps(L.public_view(now))
    for field in ("balance", "qty", "size", "leverage", "margin"):
        assert f'"{field}"' not in blob, field
