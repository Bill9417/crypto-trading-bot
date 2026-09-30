"""
📓 The paper book, once — S6, S7 and S8 were three copies of this file.

WHY THIS EXISTS. strategy6/7/8_outcomes.py differed by 63 to 121 lines out of
~385, and almost all of that difference was the docstring. The machinery —
load, save, note, open_at, close_at, tick, stats, web_view — was byte-identical
three times over, and each copy was made by editing the previous one.

That is not a tidiness complaint. The duplication CAUSED two real defects, both
found on 2026-08-30 and both invisible to every test that existed at the time:

  · strategy7_outcomes.key_of returned "s6|". A copy from S6 with the prefix
    left behind. paper_settle skips rows whose key belongs to a live executor,
    so two books minting one key for the same ticker on the same bar makes a
    book skip a row it owns.

  · strategy8_scan.py, derived from S7's sweep, carried
    `strategy7_exec.consider(sig, base, sym)` VERBATIM. A paper strategy's
    signals would have opened S7's positions on the real account.

Both are the same failure: a copy inherits everything, including the parts that
had to change, and nothing tells you which parts those were. Here the varying
parts are CONSTRUCTOR ARGUMENTS, so a new book cannot silently inherit the last
one's identity — it has to name its own prefix, its own store and its own way
of fetching bars, or it does not construct.

WHAT STILL LIVES PER STRATEGY: the docstring carrying that rule's measured
numbers, its cost assumption, and the three callables below. Those are the
things that genuinely differ; everything else is here.
"""
import atomic_io
import json
import os
import statistics
import time


# Nothing in this project was recorded before it existed. A stamp older than
# this is a fixture or a corrupted read, never history — and a book claiming to
# have been tracking since 1970 overstates its own evidence by 56 years.
PROJECT_EPOCH = 1735689600.0        # 2025-01-01 UTC


class Book:
    """One strategy's forward record. Percent per trade, entry to exit.

    prefix        row-key namespace ("s6"). MUST be unique per book.
    store_file    absolute path to this book's JSON.
    cost_pct      round-trip cost charged to every closed row.
    should_exit   the strategy's own exit rule, (bars, held_days) -> reason|''.
    bars_for      factory: (now_ts, client) -> (ticker -> daily bars). A
                  factory rather than a plain function because S7 and S8 need
                  to build a base→symbol map once per settle, not once per row.
    live_keys     () -> set of row keys a LIVE executor owns, so the candle
                  settler leaves them alone. None for a paper-only book — and
                  None is the honest value there, not an empty lambda, because
                  it says no executor exists rather than that one is idle.
    """

    def __init__(self, *, prefix, store_file, cost_pct, should_exit, bars_for,
                 live_keys=None, settle_every_sec=3600.0):
        if not prefix or "|" in prefix:
            raise ValueError(f"bad book prefix: {prefix!r}")
        self.prefix = prefix
        self.store_file = store_file
        self.cost_pct = cost_pct
        self.should_exit = should_exit
        self._bars_for = bars_for
        self._live_keys = live_keys
        self.settle_every_sec = settle_every_sec

    # ── storage ─────────────────────────────────────────────────────────────
    def load(self, path: str = None) -> dict:
        try:
            with open(path or self.store_file, encoding="utf-8") as f:
                d = json.load(f)
            d.setdefault("rows", [])
            return d
        except Exception:  # noqa: BLE001 — a missing book is an empty book
            return {"rows": [], "since": None}

    def save(self, store: dict, path: str = None) -> None:
        p = path or self.store_file
        tmp = atomic_io.tmp_path(p)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(store, f)
        os.replace(tmp, p)      # atomic: a crash mid-write cannot truncate it

    # ── rows ────────────────────────────────────────────────────────────────
    def key_of(self, sig: dict, ticker: str) -> str:
        return f"{self.prefix}|{ticker}|{int(sig.get('ts') or 0)}"

    def note(self, sig: dict, ticker: str, store: dict = None,
             now_ts: float = None, path: str = None) -> bool:
        store = self.load(path) if store is None else store
        now_ts = now_ts if now_ts is not None else time.time()
        if not sig.get("close") or not sig.get("ts"):
            return False
        k = self.key_of(sig, ticker)
        if any(r.get("key") == k for r in store["rows"]):
            return False
        row = {
            "key": k, "ticker": ticker, "side": "long",
            "signal_close": float(sig["close"]),
            "bar_ts": int(sig["ts"]), "fired_ts": now_ts,
            # Filled when the trade actually opens: the rule enters at the NEXT
            # session's close, so the signal price is not the entry price and
            # storing one as the other flatters every trade by a day's move.
            "entry": None, "entry_ts": None,
            "exit_price": None, "exit_ts": None, "held_days": None,
            "exit_reason": None, "gross_pct": None, "net_pct": None,
            "cost_pct": self.cost_pct,
        }
        # Whatever the detector measured, kept verbatim. A record holding only
        # the outcome cannot answer "did it lose on the trades where KD was
        # already high?", which is the first question any of these provoke.
        # (size/vol/high_in/low_out: S9's sizing and channel at the signal.)
        for f in ("rsi", "k", "hist", "above_pct", "sma_trend", "symbol",
                  "size", "vol", "high_in", "low_out"):
            if sig.get(f) is not None:
                row[f] = sig[f]
        store["rows"].append(row)
        # `since` is the page's "tracking since" claim, so an impossible value
        # is a false statement about how long this has been measured — S6's
        # book said 1970 because a fixture wrote fired_ts=1.0. Only clearly
        # impossible stamps are replaced; a merely surprising one is left
        # alone, because silently rewriting real history is the worse failure.
        _since = store.get("since")
        if not isinstance(_since, (int, float)) or not (PROJECT_EPOCH < _since <= now_ts):
            store["since"] = now_ts
        self._ledger("alert", row)
        return True

    # ── the tamper-evident ledger (alert_ledger) ────────────────────────────
    _LEDGER_FIELDS = {
        "alert": ("key", "ticker", "side", "signal_close", "bar_ts", "fired_ts"),
        "entry": ("key", "entry", "entry_ts"),
        "outcome": ("key", "exit_price", "exit_ts", "exit_reason", "held_days",
                    "gross_pct", "net_pct"),
    }

    def _ledger(self, kind: str, row: dict) -> None:
        import alert_ledger
        alert_ledger.append(kind, book=self.prefix,
                            **{k: row.get(k) for k in self._LEDGER_FIELDS[kind]})

    def open_at(self, store: dict, key: str, price: float, ts: float) -> bool:
        for r in store["rows"]:
            if r.get("key") == key and r.get("entry") is None:
                r["entry"], r["entry_ts"] = float(price), float(ts)
                self._ledger("entry", r)
                return True
        return False

    def close_at(self, store: dict, key: str, price: float, ts: float,
                 reason: str, held: int) -> bool:
        for r in store["rows"]:
            if r.get("key") == key and r.get("entry") \
                    and r.get("exit_price") is None:
                g = (float(price) - r["entry"]) / r["entry"] * 100
                r.update(exit_price=float(price), exit_ts=float(ts),
                         exit_reason=reason, held_days=int(held),
                         gross_pct=round(g, 4),
                         net_pct=round(g - r["cost_pct"], 4))
                self._ledger("outcome", r)
                return True
        return False

    # ── settling ────────────────────────────────────────────────────────────
    def settle(self, store: dict, client=None, now_ts: float = None) -> int:
        import paper_settle
        now_ts = now_ts if now_ts is not None else time.time()
        skip = self._live_keys() if self._live_keys else frozenset()
        return paper_settle.settle_daily(
            store, self._bars_for(now_ts, client), self.should_exit,
            skip_keys=skip, now_ts=now_ts)

    def tick(self, client=None, now_ts: float = None) -> dict:
        """Settle what can be settled, at most once an hour.

        An HOUR, not a calendar day. Yahoo was missing AMZN's Friday bar while
        it had MRVL's, and a daily gate parks that row for a day over a gap
        that clears itself within the hour.
        """
        now_ts = now_ts if now_ts is not None else time.time()
        store = self.load()
        waiting = [r for r in store["rows"] if r.get("exit_price") is None]
        if not waiting:
            return {"settled": 0, "open": 0, "rows": len(store["rows"])}
        # CLAMPED TO NOW. A stamp AHEAD of the clock makes this difference
        # negative, which is < settle_every_sec, so the book stops settling —
        # silently, and for as long as the stamp says. S6's book carried
        # settled_ts = 2033-05-18 (a test fixture written into the production
        # file before the isolation guard existed) and had therefore recorded
        # nothing for months, on the strategy with the best evidence behind it.
        #
        # A stored timestamp is data, not a fact about time. Bounding it here
        # makes the whole class impossible rather than repairing one file:
        # a clock jump, a bad restore, or another stray write can no longer
        # switch a book off.
        # A future stamp means UNKNOWN, not "just settled". Clamping it to
        # now would read as a settle that had happened this instant and skip
        # the pass anyway — the same freeze with a shorter fuse.
        _stamp = float(store.get("settled_ts") or 0)
        last_settle = _stamp if _stamp <= now_ts else 0.0
        if now_ts - last_settle < self.settle_every_sec:
            return {"settled": 0, "open": len(waiting),
                    "rows": len(store["rows"])}
        # paper_settle writes rows directly, not through open_at/close_at, so
        # what it filled or closed is found by comparing before and after.
        before = {r.get("key"): (r.get("entry"), r.get("exit_price"))
                  for r in store["rows"]}
        n = self.settle(store, client, now_ts)
        for r in store["rows"]:
            was = before.get(r.get("key"), (None, None))
            if was[0] is None and r.get("entry") is not None:
                self._ledger("entry", r)
            if was[1] is None and r.get("exit_price") is not None:
                self._ledger("outcome", r)
        store["settled_ts"] = now_ts
        self.save(store)
        open_n = sum(1 for r in store["rows"] if r.get("exit_price") is None)
        return {"settled": n, "open": open_n, "rows": len(store["rows"])}

    # ── reporting ───────────────────────────────────────────────────────────
    def stats(self, store: dict = None) -> dict:
        """MEDIAN BESIDE THE MEAN, always. Two lucky trades drag a mean
        positive; the median says whether the typical trade paid. Most rules
        measured in this project have a positive mean and a negative median,
        and a book reporting one number cannot tell those apart."""
        store = self.load() if store is None else store
        rows = store["rows"]
        done = [r for r in rows if r.get("net_pct") is not None]
        waiting = [r for r in rows if r.get("entry") is None]
        out = {"n": len(done), "open": len(rows) - len(done) - len(waiting),
               "waiting": len(waiting), "since": store.get("since"),
               "cost_pct": self.cost_pct, "mean": None, "median": None,
               "gross_mean": None, "wr": None, "hold": None, "total": None}
        if not done:
            return out
        net = [r["net_pct"] for r in done]
        out["mean"] = round(statistics.fmean(net), 4)
        out["median"] = round(statistics.median(net), 4)
        out["gross_mean"] = round(
            statistics.fmean([r["gross_pct"] for r in done]), 4)
        out["wr"] = round(sum(1 for x in net if x > 0) / len(net) * 100, 1)
        out["hold"] = round(
            statistics.fmean([r["held_days"] or 0 for r in done]), 1)
        out["total"] = round(sum(net), 3)
        return out

    def web_view(self, limit: int = 40, rule: dict = None,
                 extra: dict = None) -> dict:
        store = self.load()
        out = {"stats": self.stats(store),
               "rows": sorted(store["rows"],
                              key=lambda r: -(r.get("fired_ts") or 0))[:limit],
               "rule": rule or {}}
        if extra:
            out.update(extra)
        return out
