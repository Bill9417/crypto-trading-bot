"""
🔎 The once-a-day Bybit sweep, once — S7 and S8 were two copies of it.

strategy7_scan.py and strategy8_scan.py differed by 60 lines out of ~130, and
the difference was the module names, the env prefix and the log label. The
universe query, the completed-bar filter, the due-once-per-UTC-day gate and
the sweep loop were the same code twice.

THE PART THAT MAKES THIS WORTH EXTRACTING is the last line of the loop. S7's
sweep ends by handing each signal to strategy7_exec.consider(). S8's file was
made by copying S7's, and it carried that call VERBATIM — a paper strategy's
signals would have opened S7's positions on the real Bybit account. The bug
was in the file for as long as the file existed and no test could see it,
because the call was correct code in the module it was copied from.

So `on_fire` is a REQUIRED argument here. A sweep either names a callback or
passes None, and None means nothing is placed. There is no way to inherit
another strategy's executor by not thinking about it — the parameter has no
default, so a new sweep cannot be written without answering the question.
"""
import atomic_io
import datetime as dt
import json
import os
import time


class DailySweep:
    """One strategy's daily scan over Bybit linear USDT perps.

    detector    module exposing signal(daily) -> dict and TIMEFRAME/MIN_BARS.
    book        that strategy's paper_book-backed outcomes module.
    on_fire     (sig, base, symbol) -> None, called AFTER the row is recorded,
                or None for a paper-only strategy. REQUIRED — see the module
                docstring; this is the argument the copy got wrong.
    """

    def __init__(self, *, tag, detector, book, state_file, on_fire,
                 candles=None, pace_sec=None, max_names=40, after_min_utc=20):
        self.tag = tag
        self.detector = detector
        self.book = book
        self.state_file = state_file
        self.on_fire = on_fire
        # Derived from the detector, never a literal: a warm-up raised in the
        # rule and left stale in the fetch is how S2 fired nothing for 3 days.
        self.candles = max(int(candles or 0), detector.MIN_BARS + 40)
        self.pace_sec = 0.12 if pace_sec is None else pace_sec
        self.max_names = max_names
        self.after_min_utc = after_min_utc
        self._universe = {"ts": 0.0, "syms": []}
        # sym -> the live price seen on this sweep's fetch (today's forming
        # bar). Signals read CLOSED days, but they are published now — a board
        # that shows "since alert" must measure from here, not from midnight.
        self._live_px: dict = {}

    # ── universe ────────────────────────────────────────────────────────────
    def client(self):
        import strategy3_exec as X
        return X.client()

    def universe(self, client=None) -> list:
        """Top linear USDT perps by turnover — 體量大. TradFi perps excluded:
        a different asset class, and these rules were measured on crypto."""
        now = time.time()
        if self._universe["syms"] and now - self._universe["ts"] < 3600:
            return self._universe["syms"]
        client = client or self.client()
        mk = client.markets or client.load_markets()
        tk = client.fetch_tickers()
        # symbolType must be FALSY, not merely "not stock/ETF": Bybit also
        # lists commodities and index products, and an allow-by-exclusion list
        # lets every type nobody thought of through. Copied exactly from the
        # S7 original — loosening it here would silently widen a live universe.
        syms = [s for s, m in mk.items()
                if m.get("swap") and m.get("quote") == "USDT" and m.get("active")
                and m.get("linear")
                and not (m.get("info") or {}).get("symbolType")]
        syms.sort(key=lambda s: -(float((tk.get(s) or {}).get("quoteVolume") or 0)))
        self._universe["syms"] = syms[:self.max_names]
        self._universe["ts"] = now
        return self._universe["syms"]

    def closed_daily(self, client, sym: str, now_ts: float) -> list:
        """Completed days only. Bybit's last daily row is TODAY and still
        moving; reading it evaluates a bar that has not closed."""
        rows = client.fetch_ohlcv(sym, self.detector.TIMEFRAME,
                                  limit=self.candles)
        if not rows:
            return []
        day_ms = 86400000
        today = int(now_ts * 1000) // day_ms * day_ms
        try:
            if int(rows[-1][0]) >= today:
                self._live_px[sym] = float(rows[-1][4]) or None
        except (TypeError, ValueError, IndexError):
            pass
        return [r for r in rows if int(r[0]) < today]

    # ── scheduling ──────────────────────────────────────────────────────────
    def is_due(self, state: dict, now_ts: float) -> bool:
        """Once per UTC day, a little after midnight."""
        u = dt.datetime.fromtimestamp(now_ts, dt.timezone.utc)
        if u.hour == 0 and u.minute < self.after_min_utc:
            return False
        return state.get("last_day") != u.strftime("%Y-%m-%d")

    # ── the sweep ───────────────────────────────────────────────────────────
    def sweep(self, client=None, now_ts: float = None) -> dict:
        client = client or self.client()
        now_ts = now_ts if now_ts is not None else time.time()
        store = self.book.load()
        held = {r["ticker"] for r in store["rows"]
                if r.get("exit_price") is None}
        out = {"scanned": 0, "fired": 0, "errors": 0, "held": len(held)}
        readings = []
        for sym in self.universe(client):
            base = sym.split("/")[0]
            try:
                daily = self.closed_daily(client, sym, now_ts)
            except Exception:  # noqa: BLE001 — one dead symbol must not stop it
                out["errors"] += 1
                continue
            finally:
                time.sleep(self.pace_sec)
            out["scanned"] += 1
            # KEEP WHERE EVERY SYMBOL SITS, not only the ones that fire. The
            # bars are already fetched and the detector already computes both
            # numbers; discarding them meant the only view of the whole
            # universe against the only rule that pays had to be rebuilt from
            # scratch, at 40 more exchange calls, by whoever wanted it.
            # Optional: a detector without reading() simply contributes none.
            read = getattr(self.detector, "reading", None)
            if read is not None:
                try:
                    r = read(daily)
                    if r:
                        r["base"] = base
                        r["sym"] = sym
                        readings.append(r)
                except Exception:  # noqa: BLE001 — a reading never breaks a sweep
                    pass
            # One position per coin — checked AFTER the reading, so a coin the
            # book is holding still reports where it sits (its exit level is
            # the most useful number on the watchlist for it).
            if base in held:
                continue
            try:
                sig = self.detector.signal(daily)
            except Exception as exc:  # noqa: BLE001
                print(f"[{self.tag}] {base}: {exc}")
                out["errors"] += 1
                continue
            if not sig:
                continue
            sig["symbol"] = sym
            # The price as this sweep publishes the signal. Books that enter
            # later (paper_book: the next session's close) ignore it.
            sig.setdefault("fire_px", self._live_px.get(sym))
            if not self.book.note(sig, base, store=store, now_ts=now_ts):
                continue
            out["fired"] += 1
            held.add(base)
            yield_line = self.describe(sig, base)
            if yield_line:
                print(f"[{self.tag}] {yield_line}")
            # NOTHING IS PLACED unless this strategy named a callback.
            if self.on_fire is not None:
                try:
                    self.on_fire(sig, base, sym)
                except Exception as exc:  # noqa: BLE001
                    print(f"[{self.tag}] exec error {base}: {exc}")
        if out["fired"]:
            self.book.save(store)
        # Handed back rather than written here: tick() already owns the one
        # atomic write of this file, and a second writer racing it is how a
        # state file loses whichever update lost.
        out["readings"] = readings
        return out

    def readings_only(self, client=None, now_ts: float = None) -> int:
        """Re-read where every symbol sits WITHOUT evaluating signals.

        For a deploy that changed reading(): the sweep runs once a UTC day,
        so without this the new fields would appear tomorrow. It never calls
        signal(), never touches the book and never reaches on_fire, so it
        cannot place or record anything — it only rewrites `readings`."""
        client = client or self.client()
        now_ts = now_ts if now_ts is not None else time.time()
        read = getattr(self.detector, "reading", None)
        if read is None:
            return 0
        readings = []
        for sym in self.universe(client):
            try:
                r = read(self.closed_daily(client, sym, now_ts))
            except Exception:  # noqa: BLE001 — one dead symbol must not stop it
                r = None
            finally:
                time.sleep(self.pace_sec)
            if r:
                r["base"], r["sym"] = sym.split("/")[0], sym
                readings.append(r)
        try:
            with open(self.state_file, encoding="utf-8") as f:
                state = json.load(f)
        except Exception:  # noqa: BLE001
            state = {}
        state["readings"] = readings
        state["readings_ts"] = now_ts
        tmp = atomic_io.tmp_path(self.state_file)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(tmp, self.state_file)
        return len(readings)

    def describe(self, sig: dict, base: str) -> str:
        """One log line per fired signal. Overridden per strategy."""
        return f"{base} {sig.get('rsi')}"

    def tick(self, client=None, now_ts: float = None) -> dict:
        now_ts = now_ts if now_ts is not None else time.time()
        try:
            with open(self.state_file, encoding="utf-8") as f:
                state = json.load(f)
        except Exception:  # noqa: BLE001
            state = {}
        if not self.is_due(state, now_ts):
            return {"skipped": True}
        res = self.sweep(client, now_ts)
        state["last_day"] = dt.datetime.fromtimestamp(
            now_ts, dt.timezone.utc).strftime("%Y-%m-%d")
        # Stored whether or not anything fired. "Nothing qualified today" is a
        # real state for the universe view, and a stale map left over from the
        # last day something DID fire would be worse than an empty one.
        readings = res.pop("readings", None)
        if readings is not None:
            state["readings"] = readings
            state["readings_ts"] = now_ts
        res["readings"] = len(readings or ())
        tmp = atomic_io.tmp_path(self.state_file)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(tmp, self.state_file)
        return res
