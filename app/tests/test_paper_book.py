"""The three forward books must share ONE implementation.

They used to be three copies of the same 385-line file, differing mostly in
their docstrings — and that duplication caused two real defects, both found on
2026-08-30 and both invisible to the tests that existed then:

  · strategy7_outcomes.key_of returned "s6|", a copy from S6 with the prefix
    left behind. paper_settle skips rows whose key belongs to a live executor,
    so two books minting one key for the same ticker on the same bar makes a
    book skip a row it owns.
  · strategy8_scan.py, derived from S7's sweep, carried
    strategy7_exec.consider() verbatim — a paper strategy's signals would have
    opened S7's positions on the real account.

Both are one failure: a copy inherits everything, including the parts that had
to change. These tests keep the shared base shared.
"""
import inspect

import pytest

import paper_book
import strategy6_outcomes as S6O
import strategy7_outcomes as S7O
import strategy8_outcomes as S8O

BOOKS = {"s6": S6O, "s7": S7O, "s8": S8O}


@pytest.mark.parametrize("name,mod", BOOKS.items())
def test_each_book_delegates_to_the_shared_base(name, mod):
    """Not a reimplementation that happens to agree today."""
    assert isinstance(mod._BOOK, paper_book.Book)
    for fn in ("load", "save", "key_of", "note", "open_at", "close_at",
               "settle", "tick", "stats"):
        bound = getattr(mod, fn)
        assert getattr(bound, "__self__", None) is mod._BOOK, \
            f"{name}.{fn} is not the shared implementation"


def test_prefixes_are_unique():
    keys = {n: m.key_of({"ts": 1}, "BTC") for n, m in BOOKS.items()}
    assert len(set(keys.values())) == len(keys), keys
    for name, k in keys.items():
        assert k.startswith(name + "|"), f"{name} mints {k}"


def test_a_book_cannot_be_built_without_naming_its_own_prefix():
    """The whole point: identity is a constructor argument, so a new book
    cannot silently inherit the last one's."""
    for bad in ("", None, "s6|x"):
        with pytest.raises((ValueError, TypeError)):
            paper_book.Book(prefix=bad, store_file="/tmp/x.json", cost_pct=0.1,
                            should_exit=lambda *_a: "", bars_for=lambda *_a: {})
    with pytest.raises(TypeError):
        paper_book.Book(store_file="/tmp/x.json", cost_pct=0.1,      # no prefix
                        should_exit=lambda *_a: "", bars_for=lambda *_a: {})


def test_the_paper_only_book_has_no_executor_hook():
    """S8 passes live_keys=None — the honest value when no executor exists, as
    against an empty lambda that would read as 'one exists but is idle'."""
    assert S8O._BOOK._live_keys is None
    assert S6O._BOOK._live_keys is not None
    assert S7O._BOOK._live_keys is not None


@pytest.mark.parametrize("name,mod", BOOKS.items())
def test_no_book_reimplements_the_machinery(name, mod):
    """A future edit that pastes a local `def note(...)` back in would shadow
    the shared one and silently reintroduce the drift."""
    src = inspect.getsource(mod)
    for fn in ("def load(", "def save(", "def note(", "def key_of(",
               "def open_at(", "def close_at(", "def stats(", "def tick("):
        assert fn not in src, f"{name} redefines {fn.strip('def (')} locally"


def test_cost_is_charged_and_median_reported():
    """The two properties every book must have: cost comes off every closed
    row, and the median is reported beside the mean — most rules here have a
    positive mean and a negative median, and one number cannot tell them
    apart."""
    b = paper_book.Book(prefix="t", store_file="/tmp/t.json", cost_pct=0.5,
                        should_exit=lambda *_a: "", bars_for=lambda *_a: {})
    store = {"rows": []}
    assert b.note({"close": 100.0, "ts": 7}, "BTC", store=store, now_ts=1)
    k = b.key_of({"ts": 7}, "BTC")
    assert b.open_at(store, k, 100.0, 2)
    assert b.close_at(store, k, 110.0, 3, "test", 2)
    r = store["rows"][0]
    assert r["gross_pct"] == 10.0
    assert r["net_pct"] == 9.5, "cost was not charged"
    st = b.stats(store)
    assert st["mean"] == 9.5 and st["median"] == 9.5 and st["n"] == 1


def test_note_is_idempotent():
    """The sweep re-runs; a signal already recorded must not double-book."""
    b = paper_book.Book(prefix="t", store_file="/tmp/t.json", cost_pct=0.1,
                        should_exit=lambda *_a: "", bars_for=lambda *_a: {})
    store = {"rows": []}
    sig = {"close": 1.0, "ts": 5}
    assert b.note(sig, "ETH", store=store, now_ts=1) is True
    assert b.note(sig, "ETH", store=store, now_ts=2) is False
    assert len(store["rows"]) == 1


def test_note_keeps_what_the_detector_measured():
    b = paper_book.Book(prefix="t", store_file="/tmp/t.json", cost_pct=0.1,
                        should_exit=lambda *_a: "", bars_for=lambda *_a: {})
    store = {"rows": []}
    b.note({"close": 1.0, "ts": 5, "rsi": 62.1, "k": 80.3, "hist": 0.09},
           "UNI", store=store, now_ts=1)
    r = store["rows"][0]
    assert (r["rsi"], r["k"], r["hist"]) == (62.1, 80.3, 0.09)


# ── a stored timestamp is data, not a fact about time ───────────────────────

def _book(PB, tmp_path):
    """Keyword-only constructor; bars_for is a FACTORY, not a function."""
    return PB.Book(prefix="t", store_file=str(tmp_path / "b.json"),
                   cost_pct=0.1, should_exit=lambda bars, held: "",
                   bars_for=lambda now_ts, client: {})


def test_a_settled_stamp_from_the_future_cannot_switch_a_book_off(tmp_path):
    """S6's book carried settled_ts = 2033-05-18 — a test fixture written into
    the production file before the isolation guard existed. now - settled_ts
    was NEGATIVE, which is < settle_every_sec, so tick() returned early every
    time. The book with the best evidence behind it recorded nothing for
    months, silently, and would not have resumed until 2033.

    The gate is clamped to now, so a future stamp costs one wasted settle pass
    instead of switching the book off.
    """
    import time

    import paper_book as PB

    b = _book(PB, tmp_path)
    store = {"rows": [{"key": "k", "entry": 1.0, "exit_price": None}],
             "settled_ts": time.time() + 86400 * 3000}      # ~2033
    b.save(store)
    calls = []
    b.settle = lambda st, cl, nt: (calls.append(nt) or 0)
    b.tick()
    assert calls, "a future settled_ts still disables settling"


def test_an_ordinary_recent_settle_is_still_rate_limited(tmp_path):
    """The clamp must not turn the hourly gate off — that would re-fetch bars
    on every sweep for every book."""
    import time

    import paper_book as PB

    b = _book(PB, tmp_path)
    b.save({"rows": [{"key": "k", "entry": 1.0, "exit_price": None}],
            "settled_ts": time.time() - 5})
    calls = []
    b.settle = lambda st, cl, nt: (calls.append(nt) or 0)
    b.tick()
    assert not calls, "the hourly gate is gone; every sweep would re-fetch bars"


def test_an_impossible_since_is_not_reported_as_history(tmp_path):
    """"Tracking since 1970" overstates the evidence by 56 years. Only clearly
    impossible stamps are replaced — rewriting real history would be worse."""
    import time

    import paper_book as PB

    now = time.time()
    b = _book(PB, tmp_path)
    for bad in (1.0, 0, None, "x", now + 86400 * 400):
        store = {"rows": [], "since": bad}
        b.note({"key": f"k{bad}", "side": "long", "close": 1.0, "ts": 1}, "T", store, now_ts=now)
        assert store["since"] == now, f"{bad!r} survived as a tracking date"

    real = now - 86400 * 30
    store = {"rows": [], "since": real}
    b.note({"key": "k2", "side": "long", "close": 1.0, "ts": 2}, "T", store, now_ts=now)
    assert store["since"] == real, "a real tracking date was overwritten"


def test_no_shipped_book_carries_an_impossible_stamp():
    """The repair, pinned. A fixture in a production book is not a test
    problem once it is written — it is a book that stops working."""
    import glob
    import json
    import os
    import time

    import paper_book as PB

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    now = time.time()
    bad = []
    for f in sorted(glob.glob(os.path.join(root, "s?_outcomes.json"))):
        with open(f, encoding="utf-8") as fh:
            d = json.load(fh)
        name = os.path.basename(f)
        for k in ("settled_ts", "since"):
            v = d.get(k)
            if v is None:
                continue
            if not isinstance(v, (int, float)) or v > now + 86400:
                bad.append(f"{name}:{k}={v} is in the future")
            elif v <= PB.PROJECT_EPOCH:
                bad.append(f"{name}:{k}={v} predates the project")
        for r in d.get("rows") or []:
            if str(r.get("ticker") or "") in ("AAA", "BBB", "TEST"):
                bad.append(f"{name}: fixture row {r.get('key')!r}")
    assert not bad, "poisoned books: " + "; ".join(bad)


# ── no test may write the forward record ────────────────────────────────────

@pytest.mark.parametrize("name", ["strategy5_outcomes", "strategy6_outcomes",
                                  "strategy7_outcomes", "strategy8_outcomes",
                                  "strategy9_outcomes"])
def test_the_production_book_is_unreachable_from_a_test(name):
    """The forward record IS the deliverable here — every engine is paper by
    decision, so the book is the only thing that can ever settle whether a rule
    pays. tests/test_paper_settle.py called S6O.save()/S6O.tick() on the real
    module, and run_all.sh runs this suite as its restart gate, so EVERY
    RESTART wiped S6's record and left settled_ts = 2033 behind, which froze
    the book permanently. S6 had fired 3 signals on 09-02 and 3 on 09-03;
    none survived.

    Both seams are checked. The module constant is what a test patches by
    hand; the Book instance captured that value at IMPORT time, so patching
    only the constant leaves the writer still aimed at the real file — which
    is precisely how this got through.
    """
    import importlib
    import os

    mod = importlib.import_module(name)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    real = os.path.join(root, os.path.basename(
        getattr(mod, "STORE_FILE", "x.json")))
    assert os.path.abspath(mod.STORE_FILE) != os.path.abspath(real), \
        f"{name}.STORE_FILE still points at the production book"

    book = getattr(mod, "_BOOK", None)
    if book is not None:
        assert os.path.abspath(book.store_file) != os.path.abspath(real), \
            f"{name}._BOOK.store_file still points at the production book"


def test_writing_through_the_module_lands_in_the_sandbox():
    """Behavioural, not a path comparison: prove a real save() cannot reach
    the repo. A redirect that only fools a string check is not a redirect."""
    import os

    import strategy6_outcomes as S6O

    import paths
    prod = paths.data("s6_outcomes.json")
    keep = None
    if os.path.exists(prod):
        with open(prod, encoding="utf-8") as fh:
            keep = fh.read()
    before = os.path.getmtime(prod) if os.path.exists(prod) else None
    try:
        S6O.save({"rows": [{"key": "s6|SENTINEL|1", "ticker": "SENTINEL"}],
                  "since": 1.0})
        after = os.path.getmtime(prod) if os.path.exists(prod) else None
        assert before == after, "save() reached the production book"
    finally:
        # If the guard IS broken this probe has just overwritten the real
        # record, so put it back. A test that proves the book is unprotected
        # must not be the thing that destroys it.
        # ONLY then — when its own sentinel is in the file. Until 2026-10-02 it
        # rewrote the book on every run, guard broken or not, and run_all.sh
        # runs this gate BEFORE it stops the old stack: a row the live scanner
        # wrote between the read above and this line was put back to the old
        # copy, through a truncate-then-write a reader could catch half-done.
        if keep is not None and os.path.exists(prod):
            with open(prod, encoding="utf-8") as fh:
                ours = "s6|SENTINEL|1" in fh.read()
            if ours:
                tmp = f"{prod}.{os.getpid()}.probe.tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    fh.write(keep)
                os.replace(tmp, prod)
