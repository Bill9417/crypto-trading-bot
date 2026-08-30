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
