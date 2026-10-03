"""
🔐 The alert ledger — a tamper-evident record of every signal the books took
and what happened to it.

Asked for 2026-09-28 ("make my project the best … no fake, be real"). Every
number on this site comes from books this project writes itself, so until now
the only evidence that a record was never edited — a loss quietly dropped, an
entry nudged, a bad week pruned — was the operator's word. Serious signal
services close that gap with a hash chain, and so does this:

    hash = sha256(prev_hash + "\n" + data)

one JSON line per event, each carrying the previous line's hash, so changing
ANY past line breaks every hash after it. Anyone holding an earlier head hash
can prove the history in front of them is the one that existed then.

THE HASH IS OVER THE STORED TEXT, NOT OVER RE-SERIALISED NUMBERS. `data` is
the canonical JSON string itself, written once. The known pitfall of these
chains is float formatting — Python writes 1e-07 where JavaScript writes 1e-7
— and a verifier that re-serialises would call an honest record broken. Here
the browser hashes exactly the bytes on disk.

WHAT GOES IN: an "alert" when a book records a trade, an "outcome" when it
settles, an "entry" when a paper book fills later. Nothing a book refuses (no
slot, void at alert time) — the ledger mirrors what the pages score. The first
line is a "genesis" commitment to each book's totals at the moment the ledger
started, so a later count can be checked against it: totals then + outcomes
logged since = totals now.

WHAT IT CANNOT PROVE ALONE: that the operator did not rewrite the whole chain.
That needs the head hash published somewhere the operator cannot edit — the
daily report carries it (daily_report), which Telegram timestamps.

Never raises into a book: a ledger failure costs a ledger line, not a trade.
"""
import paths
import fcntl
import hashlib
import json
import os
import sys
import time

LEDGER_FILE = paths.data("alert_ledger.jsonl")
_DEFAULT_LEDGER_FILE = LEDGER_FILE
GENESIS = "0" * 64
# "gap": a span in which appends FAILED, written into the chain itself once
# found — a hole that looks like "nothing happened" would be a false record.
KINDS = ("genesis", "alert", "entry", "outcome", "gap")


def _path():
    # The suite never writes the production ledger — only a path it chose.
    if "pytest" in sys.modules and LEDGER_FILE == _DEFAULT_LEDGER_FILE:
        return None
    return LEDGER_FILE


def _num(v):
    """Ten significant digits: every price here fits, and no line ever reads
    0.30000000000000004."""
    if isinstance(v, float):
        return float(format(v, ".10g"))
    return v


def canonical(payload: dict) -> str:
    return json.dumps({k: _num(v) for k, v in payload.items() if v is not None},
                      sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def link(prev: str, data: str) -> str:
    return hashlib.sha256(f"{prev}\n{data}".encode("utf-8")).hexdigest()


def _tail(f) -> tuple:
    """(seq, hash) of the last line, or (0, GENESIS) for an empty file.

    Read as BYTES. The 64 KB window starts at an arbitrary byte and the
    ledger is UTF-8 with Chinese in it; read as text, a window that began in
    the middle of a character raised UnicodeDecodeError — on EVERY append,
    because nothing could be appended, so the file never grew and the window
    never moved. The chain stalled from 2026-10-01 12:50 until this was
    found. Only the LAST line is decoded, and it starts after a newline, so
    it is always whole."""
    f.flush()
    with open(f.name, "rb") as b:
        b.seek(0, os.SEEK_END)
        size = b.tell()
        if size == 0:
            return 0, GENESIS
        back = min(size, 65536)
        b.seek(size - back)
        lines = [ln for ln in b.read().split(b"\n") if ln.strip()]
    rec = json.loads(lines[-1].decode("utf-8"))
    return int(rec["seq"]), rec["hash"]


def append(kind: str, **fields):
    """One event onto the chain. Returns the record, or None when the ledger
    is off (tests) or the write failed — never an exception."""
    p = _path()
    if not p or kind not in KINDS:
        return None
    data = canonical({"kind": kind, "t": round(time.time(), 3), **fields})
    try:
        with open(p, "a+", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)          # one writer at a time
            try:
                seq, prev = _tail(f)
                if seq == 0 and kind != "genesis":
                    _write(f, 1, GENESIS, canonical(
                        {"kind": "genesis", "t": round(time.time(), 3),
                         "books": _book_totals()}))
                    seq, prev = _tail(f)
                rec = _write(f, seq + 1, prev, data)
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)
    except Exception as exc:  # noqa: BLE001 — a ledger line, never a trade
        print(f"[ledger] append failed: {exc}")
        rec = None
    if kind == "alert":
        _to_phone(fields)
    elif kind == "outcome":
        _exit_to_phone(fields)
    return rec


def _exit_to_phone(fields: dict) -> None:
    """👑 A portfolio is followed both ways: an exit is offered to the phone
    as well, and phone_gate.offer_exit keeps only the Ultimate legs'."""
    try:
        import phone_gate
        phone_gate.offer_exit(fields.get("book"), fields)
    except Exception as exc:  # noqa: BLE001 — a push never costs a record
        print(f"[ledger] phone exit offer failed: {exc}")


def _to_phone(fields: dict) -> None:
    """📲 Every book's alert passes here, so this is where the phone hears of
    it — phone_gate decides whether the engine has earned it. After the lock
    is released, and whether or not the line was written: the book recorded
    the trade either way, and the record is what the gate vouches for."""
    try:
        import phone_gate
        phone_gate.offer(fields.get("book"), fields)
    except Exception as exc:  # noqa: BLE001 — a push never costs a record
        print(f"[ledger] phone offer failed: {exc}")


def _write(f, seq: int, prev: str, data: str) -> dict:
    rec = {"seq": seq, "prev": prev, "hash": link(prev, data), "data": data}
    f.seek(0, os.SEEK_END)
    f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
    f.flush()
    os.fsync(f.fileno())
    return rec


# ── what the genesis line commits to ────────────────────────────────────────
BOOK_DIR = None          # a test points this at its own folder; None = the live data (paths)
BOOKS = {"flip": "flip_outcomes.json", "zone": "zone_outcomes.json",
         "vegas": "vegas_outcomes.json", "thrust": "thrust_outcomes.json",
         "s5": "s5_outcomes.json", "s6": "s6_outcomes.json",
         "s7": "s7_outcomes.json", "s8": "s8_outcomes.json",
         "s9": "s9_outcomes.json"}


def book_counts(name: str, store: dict) -> dict:
    """Closed trades a book holds, and its lifetime tally where it keeps one.
    The tally is the headline; the closed list is pruned."""
    closed = store.get("closed")
    if isinstance(closed, list):
        n_closed = len(closed)
    else:
        n_closed = sum(1 for r in store.get("rows") or []
                       if r.get("exit_price") is not None)
    out = {"closed": n_closed}
    t = (store.get("tally") or {}).get("all")
    if isinstance(t, dict) and t.get("n") is not None:
        out["tally_n"], out["tally_sum"] = int(t["n"]), round(float(t.get("sum") or 0), 4)
    return out


def _book_totals() -> dict:
    out = {}
    for name, fn in BOOKS.items():
        try:
            with open((os.path.join(BOOK_DIR, fn) if BOOK_DIR else paths.data(fn)), encoding="utf-8") as f:
                out[name] = book_counts(name, json.load(f) or {})
        except (OSError, ValueError):
            continue
    return out


# ── reading and verifying ───────────────────────────────────────────────────
def read(path: str = None) -> list:
    p = path or LEDGER_FILE
    try:
        with open(p, encoding="utf-8") as f:
            return [json.loads(ln) for ln in f if ln.strip()]
    except (OSError, ValueError):
        return []


def verify(records: list) -> dict:
    """Walk the chain. ok=False names the first line that does not follow."""
    prev, n = GENESIS, 0
    for i, rec in enumerate(records):
        try:
            good = (rec["seq"] == i + 1 and rec["prev"] == prev
                    and link(rec["prev"], rec["data"]) == rec["hash"])
        except (KeyError, TypeError):
            good = False
        if not good:
            return {"ok": False, "n": n, "broken_at": i + 1, "head": prev}
        prev, n = rec["hash"], n + 1
    return {"ok": True, "n": n, "broken_at": None, "head": prev}


def head(path: str = None) -> dict:
    """The fingerprint to publish: sequence number and hash of the last line."""
    recs = read(path)
    if not recs:
        return {"seq": 0, "hash": None, "since": None}
    first = json.loads(recs[0]["data"])
    return {"seq": recs[-1]["seq"], "hash": recs[-1]["hash"], "since": first.get("t")}


def web_view(path: str = None, limit: int = 12) -> dict:
    recs = read(path)
    v = verify(recs)
    counts, per_book = {}, {}
    genesis = None
    for r in recs:
        d = json.loads(r["data"])
        counts[d.get("kind")] = counts.get(d.get("kind"), 0) + 1
        if d.get("kind") == "genesis":
            genesis = d
        elif d.get("kind") == "outcome" and d.get("book"):
            per_book[d["book"]] = per_book.get(d["book"], 0) + 1
    # Totals then + outcomes logged since = totals now, for every book that
    # keeps a lifetime tally. A mismatch means a book's headline moved without
    # a logged outcome — the one edit a chain alone would never show.
    consistency = {}
    for name, g in ((genesis or {}).get("books") or {}).items():
        if "tally_n" not in g:
            continue
        try:
            with open((os.path.join(BOOK_DIR, BOOKS[name]) if BOOK_DIR else paths.data(BOOKS[name])), encoding="utf-8") as f:
                now = book_counts(name, json.load(f) or {})
        except (OSError, ValueError, KeyError):
            continue
        want = g["tally_n"] + per_book.get(name, 0)
        consistency[name] = {"genesis": g["tally_n"], "logged": per_book.get(name, 0),
                             "now": now.get("tally_n"), "ok": now.get("tally_n") == want}
    last = [dict(json.loads(r["data"]), seq=r["seq"], hash=r["hash"][:12])
            for r in recs[-limit:]][::-1]
    return {"verify": v, "counts": counts, "since": (json.loads(recs[0]["data"]).get("t")
                                                      if recs else None),
            "consistency": consistency, "last": last}


# ── the PUBLIC record (/record) ─────────────────────────────────────────────
# Anyone can open it, so it shows the chain only up to PUBLIC_DELAY_SEC ago:
# a prefix of a hash chain verifies exactly like the whole one, so the record
# stays checkable, but a live signal is never handed out for free.
PUBLIC_DELAY_SEC = float(os.getenv("RECORD_PUBLIC_DELAY_SEC", str(24 * 3600)))
BOOK_ZH = {"flip": "壓力翻支撐", "zone": "供需區", "vegas": "隧道翻多", "thrust": "隧道上方爆量",
           "s5": "順勢回檔", "s6": "美股回檔", "s7": "大幣波段", "s8": "三線動能", "s9": "趨勢突破"}


def public_prefix(now: float = None, path: str = None) -> list:
    """The records whose event is older than the public delay — a prefix."""
    now = now if now is not None else time.time()
    cut = now - PUBLIC_DELAY_SEC
    out = []
    for r in read(path):
        if float(json.loads(r["data"]).get("t") or 0) > cut:
            break
        out.append(r)
    return out


def _result(d: dict):
    """(value, unit) of an outcome event: R for bracket books, % otherwise."""
    if isinstance(d.get("r"), (int, float)):
        return d["r"], "R"
    if isinstance(d.get("net_pct"), (int, float)):
        return d["net_pct"], "%"
    return None, None


def _base_of_key(key) -> str:
    """The coin from a book key when the trade's alert predates the ledger.
    Keys differ per book — "SYM/USDT:USDT:ts", "s5|SYM/USDT:USDT|ts",
    "s7|BTC|ts" — so take the part that names the market."""
    parts = [p for p in str(key or "").replace("|", " ").split() if p]
    for p in parts:
        if "/" in p:
            return p.split("/")[0]
    named = [p for p in parts if not p.isdigit() and not p.startswith("s") or p.isupper()]
    return (named[-1] if named else str(key or "")).split(":")[0]


def public_view(now: float = None, path: str = None, limit: int = 60) -> dict:
    recs = public_prefix(now, path)
    v = verify(recs)
    alerts, outcomes, books = {}, [], {}
    for r in recs:
        d = json.loads(r["data"])
        if d.get("kind") in ("alert", "entry") and d.get("key"):
            alerts.setdefault((d.get("book"), d["key"]), {}).update(
                {k: d.get(k) for k in ("symbol", "ticker", "side", "entry", "fire_px", "t")
                 if d.get(k) is not None})
        elif d.get("kind") == "outcome":
            val, unit = _result(d)
            if val is None:
                continue
            a = alerts.get((d.get("book"), d.get("key"))) or {}
            sym = a.get("symbol") or a.get("ticker") or _base_of_key(d.get("key"))
            outcomes.append({"seq": r["seq"], "book": d.get("book"),
                             "zh": BOOK_ZH.get(d.get("book"), d.get("book")),
                             "base": str(sym).split("/")[0], "side": a.get("side"),
                             "entry": a.get("entry"), "exit": d.get("exit_price"),
                             "result": round(val, 4), "unit": unit,
                             "outcome": d.get("outcome"), "t": d.get("t"),
                             "alert_t": a.get("t")})
            b = books.setdefault(d.get("book"), {"zh": BOOK_ZH.get(d.get("book"), d.get("book")),
                                                  "unit": unit, "n": 0, "sum": 0.0, "wins": 0})
            b["n"] += 1
            b["sum"] = round(b["sum"] + val, 4)
            b["wins"] += val > 0
    for b in books.values():
        b["mean"] = round(b["sum"] / b["n"], 4) if b["n"] else None
        b["win_pct"] = round(100.0 * b["wins"] / b["n"], 1) if b["n"] else None
    first = json.loads(recs[0]["data"]).get("t") if recs else None
    return {"verify": v, "since": first, "delay_h": round(PUBLIC_DELAY_SEC / 3600, 1),
            "through": json.loads(recs[-1]["data"]).get("t") if recs else None,
            "books": books, "outcomes": outcomes[::-1][:limit], "n_outcomes": len(outcomes)}
