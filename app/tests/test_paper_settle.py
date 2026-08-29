"""📒 The paper books must settle from candles, or paper mode records nothing.

S6 and S7 filled in entry and exit ONLY from strategy*_exec.guardian_tick(),
which begins `if not enabled() or not X.is_live(): return 0`. So the moment
everything went dry — 2026-08-29, at the owner's request — both books kept
appending signals that could never be scored. S6 already had 9 such rows.

The failure is invisible from outside and invisible while armed, which is why
these tests drive the real settler over synthetic candles and check the NUMBERS
against the convention in labs/us_lab.py, the backtest the live record exists
to be compared with:

    entry = c[i+1]           exit = first k≥i+2 with c[k] > SMA5[k]
    held  = k - (i+1)        SESSIONS, not wall-clock days
"""
import paper_settle
import strategy6 as S6
import strategy6_outcomes as S6O

DAY = 86400
COST = S6O.COST_PCT

# closes chosen so the 5-day SMA is not crossed until bar 8:
#   bar 7  close 93  vs SMA5 95.0   → hold
#   bar 8  close 120 vs SMA5 99.6   → exit
CLOSES = [100, 99, 98, 97, 96, 95, 94, 93, 120, 121]


def _bars(closes=None, gap_after=None, scale=1):
    """[ts, o, h, l, c, v]. gap_after inserts a weekend after that index."""
    closes = CLOSES if closes is None else closes
    out, t = [], 1_700_000_000
    for i, c in enumerate(closes):
        out.append([t * scale, c, c, c, c, 0])
        t += DAY * (3 if gap_after is not None and i == gap_after else 1)
    return out


def _store(bar_ts, ticker="AAA", close=95.0):
    st = {"rows": [], "since": None}
    assert S6O.note({"close": close, "ts": int(bar_ts), "rsi": 5.0},
                    ticker, store=st, now_ts=1.0)
    return st


def _settle(store, bars, **kw):
    return paper_settle.settle_daily(store, lambda _t: bars, S6.should_exit,
                                     now_ts=2_000_000_000, **kw)


def test_entry_is_the_next_session_close_not_the_signal_close():
    """Storing the signal price as the entry flatters every trade by a day's
    move — which is why note() leaves entry None in the first place."""
    bars = _bars()
    st = _store(bars[5][0], close=95.0)
    _settle(st, bars)
    assert st["rows"][0]["entry"] == 94, "entry must be c[i+1], not c[i]"


def test_exit_is_the_first_close_above_the_five_day_sma():
    bars = _bars()
    st = _store(bars[5][0])
    assert _settle(st, bars) == 2          # one entry + one exit
    r = st["rows"][0]
    assert r["exit_price"] == 120
    assert r["held_days"] == 2, "held is measured in sessions from the entry"
    assert r["gross_pct"] == round((120 - 94) / 94 * 100, 4)
    assert r["net_pct"] == round(r["gross_pct"] - COST, 4)


def test_a_weekend_does_not_inflate_the_hold():
    """The live guardian counts int((now-opened)//86400), which calls one
    session three days across a weekend. The backtest counts sessions, so the
    record has to as well or the two are not comparable."""
    bars = _bars(gap_after=6)              # a weekend right after the entry bar
    st = _store(bars[5][0])
    _settle(st, bars)
    assert st["rows"][0]["held_days"] == 2, "wall-clock days leaked in"


def test_a_signal_whose_entry_session_has_not_closed_stays_open():
    """The entry bar does not exist yet — the row must wait, not guess."""
    bars = _bars()
    st = _store(bars[-1][0])               # signal on the very last bar
    assert _settle(st, bars) == 0
    assert st["rows"][0]["entry"] is None


def test_millisecond_and_second_stamps_both_match():
    """S6's bars come from Yahoo in seconds, S7's from ccxt in milliseconds.
    A mismatch matches nothing, and 'matched nothing' looks exactly like 'no
    history yet': the row simply stays open forever."""
    bars = _bars(scale=1000)               # ccxt-style ms bars
    st = _store(bars[5][0] // 1000)        # book wrote a seconds stamp
    _settle(st, bars)
    assert st["rows"][0]["entry"] == 94


def test_rows_the_live_executor_owns_are_left_alone():
    """One row, one owner. If both priced it, close_at() would silently no-op
    on whichever ran second and the book would keep the wrong exit."""
    bars = _bars()
    st = _store(bars[5][0])
    key = st["rows"][0]["key"]
    assert _settle(st, bars, skip_keys={key}) == 0
    assert st["rows"][0]["entry"] is None


def test_a_settled_row_is_never_resettled():
    bars = _bars()
    st = _store(bars[5][0])
    _settle(st, bars)
    before = dict(st["rows"][0])
    assert _settle(st, bars) == 0
    assert st["rows"][0] == before


# ── the dry-run path end to end, with no exchange and no network ────────────
def test_s6_settles_with_the_executor_disarmed(tmp_path, monkeypatch):
    """The actual bug. entry/exit were reachable only from guardian_tick(),
    which returns 0 unless the engine is live — so turning trading OFF turned
    RECORDING off with it, silently, while signals kept accumulating."""
    import strategy6_exec
    import strategy6_scan as S6S
    bars = _bars()
    monkeypatch.setattr(S6S, "_closed_daily", lambda t, n: bars)
    monkeypatch.setattr(S6S, "PACE_SEC", 0)
    monkeypatch.setattr(strategy6_exec, "enabled", lambda: False)
    monkeypatch.setattr(S6O, "STORE_FILE", str(tmp_path / "s6.json"))

    st = _store(bars[5][0])
    S6O.save(st)
    out = S6O.tick(now_ts=2_000_000_000)
    assert out["settled"] == 2, f"nothing settled while dry: {out}"
    r = S6O.load()["rows"][0]
    assert r["entry"] == 94 and r["exit_price"] == 120
    assert r["net_pct"] == round((120 - 94) / 94 * 100 - COST, 4)


def test_the_settle_is_rate_gated_but_retries(tmp_path, monkeypatch):
    """Hourly, not daily. Yahoo was missing one name's Friday bar while it had
    another's; a once-a-day gate would park that row for a day over a gap that
    clears by itself."""
    import strategy6_exec
    import strategy6_scan as S6S
    calls = []

    def _bars_counting(t, n):
        calls.append(t)
        return _bars()

    monkeypatch.setattr(S6S, "_closed_daily", _bars_counting)
    monkeypatch.setattr(S6S, "PACE_SEC", 0)
    monkeypatch.setattr(strategy6_exec, "enabled", lambda: False)
    monkeypatch.setattr(S6O, "STORE_FILE", str(tmp_path / "s6.json"))

    st = _store(bars_ts := _bars()[-1][0])   # signal on the last bar: waits
    assert bars_ts
    S6O.save(st)
    t0 = 2_000_000_000
    S6O.tick(now_ts=t0)
    S6O.tick(now_ts=t0 + 60)                 # inside the window — no fetch
    assert len(calls) == 1, f"gate leaked: {calls}"
    S6O.tick(now_ts=t0 + S6O.SETTLE_EVERY_SEC + 1)
    assert len(calls) == 2, "an unsettled row must be retried, not parked"
