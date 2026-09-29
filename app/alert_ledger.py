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
import fcntl
import hashlib
import json
import os
import sys
import time

LEDGER_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "alert_ledger.jsonl")
_DEFAULT_LEDGER_FILE = LEDGER_FILE
GENESIS = "0" * 64
KINDS = ("genesis", "alert", "entry", "outcome")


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
    """(seq, hash) of the last line, or (0, GENESIS) for an empty file."""
    f.seek(0, os.SEEK_END)
    size = f.tell()
    if size == 0:
        return 0, GENESIS
    back = min(size, 65536)
    f.seek(size - back)
    lines = [ln for ln in f.read().splitlines() if ln.strip()]
    rec = json.loads(lines[-1])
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
        return rec
    except Exception as exc:  # noqa: BLE001 — a ledger line, never a trade
        print(f"[ledger] append failed: {exc}")
        return None


def _write(f, seq: int, prev: str, data: str) -> dict:
    rec = {"seq": seq, "prev": prev, "hash": link(prev, data), "data": data}
    f.seek(0, os.SEEK_END)
    f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
    f.flush()
    os.fsync(f.fileno())
    return rec


# ── what the genesis line commits to ────────────────────────────────────────
BOOK_DIR = os.path.dirname(os.path.abspath(__file__))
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
            with open(os.path.join(BOOK_DIR, fn), encoding="utf-8") as f:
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
            with open(os.path.join(BOOK_DIR, BOOKS[name]), encoding="utf-8") as f:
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
