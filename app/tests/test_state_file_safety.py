"""💾 State files survive concurrent writers.

followthrough.json — written from four threads of the S2 scanner through one
shared temp name — was WIPED three times in ten days (2026-09-21, 09-23,
09-28): two overlapping saves interleaved inside one temp file, the result
could not be parsed, load() answered "empty", and the next save made empty
permanent. What must hold now:
  · no two writers ever share a temp name (atomic_io), in any module;
  · the ledger keeps every row when many threads append at once;
  · an unreadable ledger is set aside, never silently overwritten;
  · the settler's slow price fetches never erase rows appended meanwhile.
"""
import glob
import json
import os
import re
import threading
import time

import atomic_io
import followthrough as F

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_every_temp_name_is_unique():
    names = {atomic_io.tmp_path("/x/state.json") for _ in range(200)}
    assert len(names) == 200
    seen = []
    ts = [threading.Thread(target=lambda: seen.append(atomic_io.tmp_path("/x/s.json"))) for _ in range(20)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(set(seen)) == 20


def test_no_module_writes_through_a_shared_temp_name():
    """`<file>.tmp` is shared by every process, `<file>.<pid>.tmp` by every
    thread of one — both are how the ledger was wiped."""
    bad = []
    for p in glob.glob(os.path.join(APP_DIR, "*.py")):
        src = open(p, encoding="utf-8").read()
        for m in re.finditer(r'\+\s*"\.tmp"|\{os\.getpid\(\)\}\.tmp"', src):
            bad.append(f"{os.path.basename(p)}:{src[:m.start()].count(chr(10)) + 1}")
    assert not bad, f"shared temp names: {bad}"


def test_stale_temp_files_are_collected(tmp_path):
    old, new = tmp_path / "a.json.1.2.x.tmp", tmp_path / "b.json.1.2.y.tmp"
    old.write_text("{")
    new.write_text("{")
    os.utime(old, (time.time() - 3 * 86400,) * 2)
    gone = atomic_io.sweep_stale([str(tmp_path)])
    assert gone == [str(old)] and new.exists()


def test_many_threads_appending_keep_every_row(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "STORE_FILE", str(tmp_path / "ft.json"))
    base = time.time()

    def worker(k):
        for i in range(25):
            F.note("oi_radar", f"C{k}_{i}USDT", 1.0 + i, 1, ts=base + i)
    ts = [threading.Thread(target=worker, args=(k,)) for k in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    rows = json.load(open(tmp_path / "ft.json"))["rows"]
    assert len(rows) == 150 and len({r["key"] for r in rows}) == 150
    assert not list(tmp_path.glob("*.tmp"))


def test_an_unreadable_ledger_is_set_aside_not_overwritten(tmp_path, monkeypatch):
    p = tmp_path / "ft.json"
    monkeypatch.setattr(F, "STORE_FILE", str(p))
    p.write_text('{"rows": [{"key": "k1", "ts": 1')           # a half-written file
    st = F.load()
    assert st["rows"] == []
    aside = list(tmp_path.glob("ft.json.corrupt-*"))
    assert aside and aside[0].read_text().startswith('{"rows"')  # the evidence is kept


def test_a_ledger_that_could_not_be_read_is_never_saved_over(tmp_path, monkeypatch):
    p = tmp_path / "ft.json"
    p.write_text(json.dumps({"rows": [{"key": "keep"}], "since": 1}))
    monkeypatch.setattr(F, "STORE_FILE", str(p))
    F.save({"rows": [], "since": 2, "_unreadable": True})
    assert json.loads(p.read_text())["rows"] == [{"key": "keep"}]


def test_the_settler_keeps_rows_appended_while_it_fetched(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "STORE_FILE", str(tmp_path / "ft.json"))
    now = time.time()
    F.note("oi_radar", "AAA/USDT:USDT", 100.0, 1, ts=now - 5 * 3600)

    class Client:
        def fetch_ohlcv(self, sym, tf, limit=None):
            # while "the network" answers, another thread records an alert
            F.note("oi_radar", "BBB/USDT:USDT", 50.0, 1, ts=now)
            t0 = int((now - 200 * 3600) // 900 * 900)
            return [[(t0 + i * 900) * 1000, 1, 1, 1, 100.0 + i * 0.01, 1] for i in range(800)]
    monkeypatch.setattr(F, "PACE_S", 0)
    out = F.settle(client=Client(), now_ts=now)
    rows = {r["symbol"]: r for r in F.load()["rows"]}
    assert set(rows) == {"AAA/USDT:USDT", "BBB/USDT:USDT"}       # the new alert survived
    assert out["checked"] == 1 and "r_1h_raw" in rows["AAA/USDT:USDT"]


def test_an_unlisted_coin_is_not_counted_as_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "STORE_FILE", str(tmp_path / "ft.json"))
    now = time.time()
    F.note("whale", "NOTLISTED", 1.0, 1, ts=now - 2 * 3600)

    class Client:
        markets, markets_by_id = {"X/USDT:USDT": {}}, {}

        def load_markets(self):
            return self.markets
    out = F.settle(client=Client(), now_ts=now)
    assert out["unlisted"] == 1 and out["errors"] == 0


def test_the_board_carries_the_gaps():
    b = F.board(store={"rows": [], "since": 1.0, "gaps": [{"from": 1, "to": 2, "hours": 0.1, "cause": "lost"}]})
    assert b["gaps"][0]["cause"] == "lost"


def test_a_unified_symbol_this_venue_does_not_list_is_settled_once(tmp_path, monkeypatch):
    """SPELL/USDT:USDT is Binance-only. It used to be returned unchecked,
    failed its fetch every pass and stayed open forever at the head of the
    oldest-first queue."""
    monkeypatch.setattr(F, "STORE_FILE", str(tmp_path / "ft.json"))
    now = time.time()
    F.note("oi_radar", "SPELL/USDT:USDT", 1.0, 1, ts=now - 5 * 3600)
    calls = []

    class Client:
        markets, markets_by_id = {"BTC/USDT:USDT": {}}, {}

        def load_markets(self):
            return self.markets

        def fetch_ohlcv(self, *a, **k):
            calls.append(a)
            raise RuntimeError("bybit does not have market symbol SPELL/USDT:USDT")
    out = F.settle(client=Client(), now_ts=now)
    assert out["unlisted"] == 1 and out["errors"] == 0 and not calls
    row = F.load()["rows"][0]
    assert row["done"] and row["unlisted"]
    assert F.settle(client=Client(), now_ts=now + 60)["pending"] == 0     # never retried


def test_the_ledger_appends_when_its_tail_window_starts_inside_a_character(tmp_path, monkeypatch):
    """2026-10-01 12:50: the 64 KB tail window began in the middle of a
    Chinese character, the text-mode read raised, nothing could be appended,
    the file never grew — and every later alert failed the same way."""
    import alert_ledger as L
    p = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(L, "LEDGER_FILE", str(p))
    assert L.append("alert", book="s6", key="k0", note="供需區")
    # grow the file with multi-byte text until size - 65536 lands mid-character
    i = 1
    while True:
        assert L.append("alert", book="zone", key=f"k{i}", note="壓力翻支撐" * 7), i
        i += 1
        size = p.stat().st_size
        if size > 70_000:
            with open(p, "rb") as f:
                f.seek(size - 65536)
                first = f.read(1)[0]
            if 0x80 <= first <= 0xBF:                  # a UTF-8 continuation byte
                break
    rec = L.append("outcome", book="zone", key="k1", net_r=0.5)
    assert rec and rec["seq"] == i + 2                  # genesis + i alerts + this
    assert L.verify(L.read())["ok"]


def test_a_gap_can_be_written_into_the_chain(tmp_path, monkeypatch):
    import alert_ledger as L
    monkeypatch.setattr(L, "LEDGER_FILE", str(tmp_path / "ledger.jsonl"))
    L.append("alert", book="s6", key="k0")
    assert L.append("gap", **{"from": 1.0, "to": 2.0, "failed": 32, "why": "x"})
    assert L.verify(L.read())["ok"]
