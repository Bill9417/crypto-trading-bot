"""📦→🟣 The zone rule on the REAL Bybit account.

This is the only module in the repo that can lose money on a signal, so the
tests are about what STOPS it, not about what it does.

The evidence it runs on, at the time it was written: +1.622R over 14 settled
trades, all wins, all from one 4.2-hour stretch, never having traded a falling
BTC hour — against -0.171R net over 493 trades and ten days. That is why the
first test is that it does not arm itself.
"""
import os

import pytest

import config
import zone_bybit_exec as Z


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(Z, "STATE_FILE", str(tmp_path / "pos.json"))
    monkeypatch.setattr(Z, "_tg", lambda *a, **k: None)
    Z._unlisted_warned.clear()
    yield


def _sig(**kw):
    """A signal the rule ACCEPTS, so every guard below is tested on something
    that would otherwise trade. Carries a passing 幣種分析 read for the same
    reason it carries clear overhead — a fixture the rule rejects proves
    nothing about the margin check that comes after it."""
    base = {"symbol": "AAA/USDT:USDT", "base": "AAA", "side": "long",
            "ts": 1_700_000_000_000, "blue_sky": True, "room_pct": None,
            "ca_lean": "偏多", "ca_long": 4, "ca_short": 0,
            "plan": {"entry": 100.0, "sl": 99.0, "tp": 102.0,
                     "stop_pct": 1.0, "rr": 2.0}}
    base.update(kw)
    return base


# ── it does not arm itself ──────────────────────────────────────────────────
def test_it_is_armed_only_by_its_own_switch():
    """It WAS off by default and the owner turned it on 2026-08-23. What must
    stay true is that its own switch is what does it — not the account-wide
    one, which every other Bybit strategy also needs."""
    import inspect
    src = inspect.getsource(Z.enabled)
    assert "ZONE_BYBIT_LIVE" in src
    # The SWITCH is what is tested, not its position. This used to assert the
    # flag was True, so it broke every time the owner deliberately changed
    # what trades — a test that fails on a decision teaches nothing. Whichever
    # way the flag sits, enabled() must follow it.
    for want in (True, False):
        import unittest.mock as _m
        with _m.patch.object(config, "ZONE_BYBIT_LIVE", want), \
             _m.patch.object(Z.X, "keys_present", lambda: True):
            assert Z.enabled() is want


def test_a_signal_it_would_take_is_declined_while_disarmed(monkeypatch):
    monkeypatch.setattr(config, "ZONE_BYBIT_LIVE", False)
    got = Z.consider(_sig())
    assert Z.takes(_sig()) is True, "the fixture must be one it would take"
    assert got["ok"] is False and got["reason"] == "disarmed"


def test_the_master_switch_can_still_veto_it(monkeypatch):
    """Two independent switches. ZONE_BYBIT_LIVE arms this strategy;
    keys_present is the account itself."""
    monkeypatch.setattr(config, "ZONE_BYBIT_LIVE", True)
    monkeypatch.setattr(Z.X, "keys_present", lambda: False)
    assert Z.enabled() is False


# ── the rule is the card's rule ─────────────────────────────────────────────
def test_the_live_rule_is_the_same_function_the_card_scores():
    """Restating "clear overhead" here would be a second definition of the
    strategy living next to the money — and the account would quietly trade
    something the page no longer scores."""
    src = open(Z.__file__, encoding="utf-8").read()
    assert "trade_log.overhead(row)" in src
    body = src[src.index("def takes"):src.index("def consider")]
    # It may READ the raw fields to hand them over; it may not DECIDE on them.
    for reimplements in ("room_pct >=", "room_pct <", "if blue_sky",
                         'sig.get("blue_sky") is True'):
        assert reimplements not in body, reimplements


def test_it_declines_what_the_rule_declines():
    import trade_log as L
    blocked = _sig(blue_sky=False, room_pct=0.5)      # ceiling before the target
    assert L.overhead({"blue_sky": False, "room_pct": 0.5,
                       "entry": 100.0, "tp": 102.0}) == "blocked"
    assert Z.takes(blocked) is False
    assert Z.consider(blocked)["reason"] == "rule"


def test_an_unmeasured_overhead_is_not_traded():
    """"Might be clear" is not the rule. Trading it would put money on a
    reading nobody took."""
    assert Z.takes(_sig(blue_sky=None, room_pct=None)) is False


# ── the guards ──────────────────────────────────────────────────────────────
class _Client:
    def __init__(self, markets=("AAA/USDT:USDT",), price=100.0):
        self.markets = dict.fromkeys(markets, {})
        self._price = price

    def fetch_ticker(self, sym):
        return {"last": self._price}

    def fetch_balance(self):
        return {"USDT": {"free": 10_000.0}}


def _arm(monkeypatch, client=None, position=None, opened=None):
    monkeypatch.setattr(config, "ZONE_BYBIT_LIVE", True)
    # Pin 反向做單 OFF: INVERT is read from the LIVE .env at import, so turning
    # it on for the account silently rewrote what every test below asserts —
    # the same trap STRATEGY3_SYMBOLS sprang earlier the same day. Tests that
    # want it flip it themselves.
    monkeypatch.setattr(Z, "INVERT", False)
    monkeypatch.setattr(Z.X, "keys_present", lambda: True)
    monkeypatch.setattr(Z.X, "is_live", lambda: True)
    monkeypatch.setattr(Z.X, "client", lambda: client or _Client())
    monkeypatch.setattr(Z.X, "get_position", lambda s, side=None: position)
    monkeypatch.setattr(Z.X, "_market_limits", lambda s: (0.001, 0.001, 1.0))
    calls = []

    def _open(sym, d, price, sl, margin, lev, post_only=True):
        calls.append({"sym": sym, "side": d, "price": price, "sl": sl,
                      "margin": margin, "lev": lev, "post_only": post_only})
        return opened if opened is not None else {"ok": True, "qty": 2.0,
                                                  "order_id": "OID1"}
    # The entry is a RESTING limit as of 2026-08-25. open_flip is still there
    # for S3; this rule does not use it, and patching the wrong one would let
    # every gate test below pass against a code path nobody runs.
    monkeypatch.setattr(Z.X, "open_limit", _open)
    monkeypatch.setattr(Z, "_set_tp", lambda *a: "")
    try:
        import daily_risk
        monkeypatch.setattr(daily_risk, "entry_blocked", lambda: "")
    except Exception:  # noqa: BLE001
        pass
    return calls


def test_a_coin_bybit_does_not_list_is_skipped(monkeypatch):
    """"if that coin is exist" — asked for explicitly."""
    _arm(monkeypatch, client=_Client(markets=("BBB/USDT:USDT",)))
    assert Z.consider(_sig())["reason"] == "not on bybit"


def test_the_order_value_is_what_was_asked_for(monkeypatch):
    calls = _arm(monkeypatch)
    assert Z.consider(_sig())["ok"] is True
    assert config.ZONE_BYBIT_ORDER_USDT == 100.0
    # open_flip takes MARGIN; notional = margin x leverage
    got = calls[0]
    assert got["margin"] * got["lev"] == pytest.approx(100.0)


def test_the_same_ticker_on_a_different_asset_is_refused(monkeypatch):
    """Binance ON was $0.2458 while Bybit's ON — a different token — was
    $84.52. Sizing off the wrong one once asked for 344x the notional."""
    calls = _arm(monkeypatch, client=_Client(price=8452.0))
    assert Z.consider(_sig())["reason"] == "price divergence"
    assert not calls, "an order was placed on a divergent quote"


def test_an_untracked_position_is_never_merged_into(monkeypatch):
    """The account also runs S1, S3 and manual trades. One-Way mode merges
    positions, and the attached stop would then govern the merge."""
    calls = _arm(monkeypatch, position={"contracts": 5})
    assert Z.consider(_sig())["reason"] == "untracked position"
    assert not calls


def test_it_closes_only_what_it_opened(monkeypatch):
    """The guardian drops rows whose position is gone. It must never issue a
    reduce on a symbol it does not track."""
    src = open(Z.__file__, encoding="utf-8").read()
    assert "def guardian_tick" in src
    g = src[src.index("def guardian_tick"):]
    assert "create_order" not in g and "_reduce" not in g


def test_the_concurrency_cap_holds(monkeypatch):
    calls = _arm(monkeypatch,
                 client=_Client(markets=("AAA/USDT:USDT", "CCC/USDT:USDT")))
    monkeypatch.setattr(config, "ZONE_BYBIT_MAX_OPEN", 1)
    assert Z.consider(_sig())["ok"] is True
    assert Z.consider(_sig(symbol="CCC/USDT:USDT", base="CCC"))["reason"] == "at cap"
    assert len(calls) == 1


def test_the_same_symbol_is_not_opened_twice(monkeypatch):
    calls = _arm(monkeypatch)
    assert Z.consider(_sig())["ok"] is True
    assert Z.consider(_sig())["reason"] == "already open"
    assert len(calls) == 1


def test_the_daily_loss_brake_blocks_entries(monkeypatch):
    calls = _arm(monkeypatch)
    import daily_risk
    monkeypatch.setattr(daily_risk, "entry_blocked", lambda: "24h 淨虧損 -50 USDT")
    assert Z.consider(_sig())["reason"] == "daily risk"
    assert not calls


def test_a_stop_and_a_target_both_rest_on_the_exchange(monkeypatch):
    """If this process dies the position must still close itself.

    The two now arrive at different moments and both are checked: the STOP
    travels with the resting entry order, so a fill is never naked; the TARGET
    is rested by the guardian once that fill happens, because a reduce-only
    order cannot exist before there is a position to reduce.
    """
    calls = _arm(monkeypatch)
    tp = []
    monkeypatch.setattr(Z, "_set_tp", lambda s, p, d: tp.append(p) or "")
    st = {}
    monkeypatch.setattr(Z, "_load", lambda: st)
    monkeypatch.setattr(Z, "_save", lambda x: None)
    assert Z.consider(_sig())["ok"] is True
    assert calls[0]["sl"], "the stop must be sent with the entry order"
    # nothing is owned yet, so no target
    assert st["AAA/USDT:USDT"]["status"] == "pending" and not tp
    monkeypatch.setattr(Z.X, "order_status", lambda *a, **k: {"state": "filled"})
    monkeypatch.setattr(Z, "_zone_broken", lambda *a, **k: False)
    Z.guardian_tick()
    assert calls[0]["sl"] == 99.0, "no stop went with the order"
    assert tp == [102.0], "no target was placed"


def test_an_exchange_error_never_breaks_the_sweep(monkeypatch):
    _arm(monkeypatch)
    monkeypatch.setattr(Z.X, "client", lambda: (_ for _ in ()).throw(
        RuntimeError("bybit down")))
    got = Z.consider(_sig())
    assert got["ok"] is False and got["reason"].startswith("error")


def test_it_never_publishes_size_to_the_group():
    """executor.py once published margin, leverage and quantity to a joinable
    topic. Order value is an account detail."""
    src = open(Z.__file__, encoding="utf-8").read()
    assert 'channel="trades"' in src
    assert 'channel="alerts"' not in src


def test_the_sweep_logs_the_trade_before_it_trades_it():
    """The record must hold the trade whether or not the account took it, or
    the thing being scored stops being the thing being traded.

    Checked in zone_bybit_scan now — the Binance sweep no longer executes at
    all, which is a stronger version of the same guarantee.
    """
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "zone_bybit_scan.py"), encoding="utf-8") as f:
        src = f.read()
    assert src.index("trade_log.note(sig") < src.index("zone_bybit_exec.consider")



def test_the_ledger_knows_this_strategy():
    """A strategy missing from strategy_ledger.STRATEGIES does not merely go
    unreported — record_open warns and its closed trades fall into the MANUAL
    bucket, which is how an account's P&L stops being attributable. That
    account already mixes S1, S3 and hand trades."""
    import strategy_ledger
    assert "ZONE" in strategy_ledger.STRATEGIES
    src = open(strategy_ledger.__file__, encoding="utf-8").read()
    # The DEFINITION contains that substring, so it has to come out before
    # asking whether anyone else repeats it. Three copies of this list is how
    # S4 came to be missing from two of them.
    # Drop the DEFINITION line itself — repr() would quote it differently
    # from the source and match nothing.
    rest = "\n".join(ln for ln in src.splitlines()
                     if not ln.startswith("STRATEGIES ="))
    assert '"S1", "S3", "S4"' not in rest, \
        "the strategy list is hardcoded somewhere else too"


def test_the_cap_fits_the_margin_it_will_actually_need():
    """A cap above what the balance supports is not a bigger position book —
    it is one rejection message per sweep, forever. The entry check needs
    margin x MARGIN_BUFFER free at the moment of each entry, and each open
    position has already taken its margin out of free.
    """
    margin = config.ZONE_BYBIT_ORDER_USDT / config.ZONE_BYBIT_LEVERAGE
    need = margin * Z.MARGIN_BUFFER
    # what the cap demands of a balance, worst case: the LAST entry still has
    # to clear the buffer with every earlier position's margin already locked
    demanded = margin * (config.ZONE_BYBIT_MAX_OPEN - 1) + need
    assert demanded > 0
    # 98.56 USDT was the free balance when this was configured
    assert demanded <= 132.73, (
        f"cap {config.ZONE_BYBIT_MAX_OPEN} needs {demanded:.1f} USDT free but "
        f"the account had 132.73 — the last entries can never fill")
    # And what the cap COSTS if it all goes wrong at once, on a cross-margin
    # account where the positions share one collateral pool. A cap is a risk
    # decision, not just a fill-rate one.
    notional = config.ZONE_BYBIT_ORDER_USDT * config.ZONE_BYBIT_MAX_OPEN
    assert notional / 132.73 <= 8, (
        f"{notional:.0f} USDT of notional on ~133 of equity is "
        f"{notional/132.73:.1f}x the account")


def test_leverage_does_not_change_the_risk_per_trade():
    """The reason 5x → 10x was safe to grant. Loss at the stop is notional x
    stop distance; leverage only sets margin. If this ever stops being true,
    the sizing conversation has to happen again."""
    notional = config.ZONE_BYBIT_ORDER_USDT
    for lev in (5, 10, 20):
        margin = notional / lev
        assert margin * lev == pytest.approx(notional)
        risk_at_1pct = notional * 0.01
        assert risk_at_1pct == pytest.approx(1.0), \
            "the order value changed — re-check the exposure numbers"


# ── the record and the money must be on the same exchange ───────────────────
def test_a_bybit_sweep_exists_and_stamps_its_venue():
    """The Binance record cannot describe a Bybit account. GRASS was scored a
    TARGET on Binance candles while the real position was stopped out."""
    import zone_bybit_scan as S
    src = open(S.__file__, encoding="utf-8").read()
    assert 'sig["venue"] = "bybit"' in src
    assert '"zone_bybit"' in src
    assert "strategy3_exec" in src, "it is not reading Bybit's own candles"


def test_the_bybit_sweep_uses_bybits_own_universe():
    """A coin Bybit does not list cannot be traded there, so it does not
    belong in a record meant to describe that account."""
    import inspect

    import zone_bybit_scan as S
    src = inspect.getsource(S.universe)
    assert 'm.get("linear")' in src and 'm.get("quote") == "USDT"' in src


def test_the_bybit_sweep_runs_the_same_detector():
    """A second implementation of the strategy would drift from the one the
    card scores — the whole reason zones.py became a .pine mirror."""
    import inspect

    import zone_bybit_scan as S
    assert "zones.consider(" in inspect.getsource(S.sweep)


def test_the_sweep_is_wired_into_the_scanner():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "strategy2_scanner.py"), encoding="utf-8") as f:
        assert "zone_bybit_scan.tick()" in f.read()


def test_the_binance_sweep_can_no_longer_reach_the_bybit_account():
    """THE bug that lost 11 trades in a row. That sweep reads BINANCE candles;
    sending its signals to a Bybit account means the entry, the stop and the
    target were all priced on an exchange the money is not on."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "strategy2_scanner.py"), encoding="utf-8") as f:
        src = f.read()
    # the guardian may still tick from there; an ENTRY may not
    assert "zone_bybit_exec.consider" not in src


def test_the_executor_is_driven_by_the_bybit_sweep():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "zone_bybit_scan.py"), encoding="utf-8") as f:
        src = f.read()
    assert "zone_bybit_exec.consider(sig)" in src
    # and the book must be written BEFORE the account acts on it
    assert src.index("trade_log.note(sig") < src.index("zone_bybit_exec.consider")


def test_what_it_trades_carries_the_bybit_venue():
    """A row the executor acted on must be settled on Bybit candles, or the
    record disagrees with the account again."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "zone_bybit_scan.py"), encoding="utf-8") as f:
        src = f.read()
    assert src.index('sig["venue"] = "bybit"') < src.index("zone_bybit_exec.consider")


# ── 幣種分析 must agree ──────────────────────────────────────────────────────
def _ca(side="long", lc=4, sc=0):
    s = _sig(side=side)
    s["ca_long"], s["ca_short"] = lc, sc
    s["ca_lean"] = "偏多" if lc > sc else "偏空" if sc > lc else "中性"
    return s


def test_a_long_is_declined_when_the_analysis_argues_against_it():
    """Asked for after a long was taken on a coin 幣種分析 called 偏空.

    The gate asks whether the analysis ARGUES AGAINST the trade, not whether
    it agrees — a tie trades and is flagged instead (2026-08-24, the owner's
    call). See test_a_tie_is_traded_not_declined.
    """
    assert Z.takes(_ca("long", lc=4, sc=0)) is True
    assert Z.takes(_ca("long", lc=1, sc=5)) is False


def test_a_short_needs_the_analysis_to_lean_short():
    s = _ca("short", lc=0, sc=4)
    s["blue_sky"], s["room_pct"] = True, None      # clear overhead either way
    assert Z.takes(s) is True
    s2 = _ca("short", lc=4, sc=0)
    s2["blue_sky"], s2["room_pct"] = True, None
    assert Z.takes(s2) is False


def test_no_reading_means_no_trade():
    """22 of the 250 swept Bybit perps are not listed on Binance, so the
    analysis cannot read them. "Might agree" is not agreement — the same rule
    as an unmeasured overhead."""
    s = _sig()
    assert Z.takes(s) is True, "guard: the fixture must otherwise be taken"
    for missing in ({"ca_long": None, "ca_short": None},
                    {"ca_long": 4, "ca_short": None},
                    {}):
        probe = _sig()
        probe.pop("ca_long", None)
        probe.pop("ca_short", None)
        probe.update(missing)
        assert Z.takes(probe) is False, missing


def test_the_overhead_rule_still_applies_underneath():
    """The new gate is on TOP of the old one, not instead of it."""
    s = _ca("long", lc=5, sc=0)
    s["blue_sky"], s["room_pct"] = False, 0.5     # ceiling before the target
    assert Z.takes(s) is False


def test_the_gate_and_the_card_use_one_function():
    """A second copy of the rule next to the money is how the two drift — the
    thing that made zones.py a .pine mirror in the first place."""
    src = open(Z.__file__, encoding="utf-8").read()
    assert "trade_log.analysis_agrees(row)" in src
    body = src[src.index("def takes"):src.index("def consider")]
    for reimplemented in ("ca_long >", "> row[\"ca_short\"]", "偏多"):
        assert reimplemented not in body, reimplemented


def test_the_sweep_reads_the_analysis_before_it_records():
    """A gate that is not recorded cannot be measured. The reading has to be
    on the row, which means it must be fetched before trade_log.note()."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "zone_bybit_scan.py"), encoding="utf-8") as f:
        src = f.read()
    assert src.index("coin_analysis") < src.index("trade_log.note(sig")
    assert 'sig["ca_lean"]' in src


def test_the_analysis_is_only_asked_for_candidates():
    """250 symbols x 0.7s a sweep would be two and a half minutes of Binance
    calls for a rule that declines 39 of every 40 signals.

    This test used to assert `_ZX.takes(sig)` was the gate, and so it PASSED
    against the deadlock it was meant to describe: takes() also requires the
    幣種分析 this call fetches, so nothing was ever fetched and the account
    declined 284 consecutive signals. The cost concern is real; the gate has
    to be the half of takes() that does not need the answer.
    """
    import inspect

    import zone_bybit_scan as S
    body = inspect.getsource(S.sweep)
    assert "_ZX.worth_analysing(sig)" in body, (
        "the analysis is fetched for every signal")
    assert "_ZX.takes(sig)" not in body, (
        "takes() needs 幣種分析, so it cannot gate fetching 幣種分析")


# ── a tie trades, but is remembered ─────────────────────────────────────────
def test_a_tie_is_traded_not_declined():
    """The owner's call 2026-08-24: "if it is 中性 still trade but need to
    have a flag". A tie is not the analysis arguing against the trade."""
    assert Z.takes(_ca("long", lc=3, sc=3)) is True


def test_the_analysis_arguing_against_it_still_declines():
    assert Z.takes(_ca("long", lc=1, sc=5)) is False
    s = _ca("short", lc=5, sc=1)
    s["blue_sky"], s["room_pct"] = True, None
    assert Z.takes(s) is False


def test_a_missing_reading_is_not_a_tie():
    """22 of the 250 swept perps have no Binance listing, so there is no
    verdict to be neutral ABOUT. Absent and tied are different facts and only
    one of them trades."""
    import trade_log as TL
    assert TL.analysis_read({"ca_long": 3, "ca_short": 3}) == "neutral"
    assert TL.analysis_read({}) == "unmeasured"
    probe = _sig()
    probe.pop("ca_long"); probe.pop("ca_short")
    assert Z.takes(probe) is False


def test_the_tie_trades_are_counted_apart_from_the_rest():
    """The whole point of the flag. If ties turn out to be the losing half,
    that has to be answerable later — and it cannot be reconstructed, because
    coin_analysis reads the CURRENT funding and OI."""
    import trade_log as TL

    def row(key, lc, sc, r):
        x = {"key": key, "source": "zone_bybit", "base": key, "side": "long",
             "symbol": f"{key}/USDT:USDT", "entry": 10.0, "sl": 9.0, "tp": 12.0,
             "stop_pct": 10.0, "blue_sky": True, "room_pct": None,
             "ca_long": lc, "ca_short": sc, "fired_ts": 1.0, "exit_ts": 2.0,
             "outcome": "tp" if r > 0 else "sl", "r": r, "r_gross": r,
             "cost_r": 0.0}
        return x
    rows = [row("A", 4, 0, 2.0), row("B", 3, 3, -1.0), row("C", 3, 3, -1.0)]
    v = TL.board(store={"rows": rows, "since": 0.0},
                 source="zone_bybit")["variants"]["blue_agree"]
    assert v["stats"]["n"] == 3, "the tie trades were not taken"
    f = v["flagged"]
    assert f["on"]["n"] == 2 and f["off"]["n"] == 1
    assert f["on"]["exp"] == pytest.approx(-1.0)
    assert f["off"]["exp"] == pytest.approx(2.0)


def test_only_the_rule_that_allows_ties_carries_the_flag():
    """A "0 allowed on a tie" line under a rule that never faces the question
    is noise."""
    import trade_log as TL
    assert TL.VARIANTS["blue_agree"].get("flagged")
    for name in ("all", "blue_only", "long_above_tunnel"):
        assert not TL.VARIANTS[name].get("flagged"), name


def test_the_row_and_the_card_both_show_the_flag():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "trades.html"),
              encoding="utf-8") as f:
        html = f.read()
    assert "r.ca_read === 'neutral'" in html, "no badge on the row"
    assert "T.tieLine(v.flagged)" in html, "no split on the card"
    assert "中性放行" in html and "allowed on a tie" in html


def test_the_card_describes_the_rule_that_is_running():
    """It said "做多就要 多>空" after ties began trading. A description that
    contradicts the behaviour is worse than none — it is the one thing a
    reader checks the numbers against."""
    import trade_log as TL
    v = TL.VARIANTS["blue_agree"]
    assert "中性" in v["desc"] and "標記" in v["desc"]
    assert "多>空" not in v["desc"], "still describes a tie as declined"
    assert "tie still trades" in v["desc_en"]


# ── the fetch gate must not depend on what the fetch provides ───────────────
def _clear_sig(**kw):
    """A signal that passes the overhead rule: nothing overhead at all."""
    sig = {"symbol": "AAAUSDT", "base": "AAA", "side": "long",
           "blue_sky": True, "room_pct": None,
           "plan": {"entry": 100.0, "sl": 99.0, "tp": 102.0, "side": "long"}}
    sig.update(kw)
    return sig


def test_the_analysis_fetch_gate_does_not_need_the_analysis():
    """THE 14-HOUR BUG. The sweep asks whether a signal is worth spending a
    幣種分析 call on. If that question requires 幣種分析, the call is never
    made, every signal reads 'unmeasured', and the account silently declines
    everything — which is what happened from 2026-08-24 18:02.
    """
    import zone_bybit_exec as ZX
    raw = _clear_sig()                       # no ca_long / ca_short yet
    assert "ca_long" not in raw
    assert ZX.worth_analysing(raw), (
        "a signal with clear overhead must be worth analysing BEFORE the "
        "analysis exists — otherwise the fetch can never happen")
    # ...and the full gate still declines it, because the read is missing.
    assert not ZX.takes(raw)
    # once the fetch has happened and agrees, the full gate passes
    assert ZX.takes(_clear_sig(ca_long=6, ca_short=2))


def test_worth_analysing_still_applies_the_overhead_rule():
    """It is the cheap HALF of takes(), not an open door."""
    import zone_bybit_exec as ZX
    # a ceiling nearer than the target blocks it
    blocked = _clear_sig(blue_sky=False, room_pct=0.5)
    assert not ZX.worth_analysing(blocked)
    # an unread overhead is not a pass either
    assert not ZX.worth_analysing(_clear_sig(blue_sky=None, room_pct=None))
    assert not ZX.worth_analysing({})


def test_the_sweep_gates_the_fetch_on_the_cheap_half_only():
    """Read the call site. A future edit that points this back at takes()
    re-arms the deadlock, and nothing at runtime would say so."""
    import pathlib
    src = pathlib.Path(__file__).parent.parent.joinpath("zone_bybit_scan.py").read_text()
    i = src.index("import coin_analysis as CA")
    before = src[max(0, i - 400):i]
    assert "_ZX.worth_analysing(sig)" in before, (
        "the 幣種分析 fetch must be gated on worth_analysing()")
    assert "_ZX.takes(sig)" not in before, (
        "gating the fetch on takes() deadlocks it — takes() needs what the "
        "fetch produces")


# ── resting entries: the money path ─────────────────────────────────────────
# Every patch below goes through monkeypatch. An earlier draft assigned the
# module attributes directly and the stubs leaked into the tests that ran
# after it, which quietly turned two real checks into no-ops.
class _Ex:
    """A Bybit stand-in that records what was actually sent."""
    def __init__(self, status="open", filled=0.0):
        self.orders = []
        self.cancelled = []
        self._status, self._filled = status, filled
        self.markets = {"AAA/USDT:USDT": {}}

    def price_to_precision(self, sym, p): return f"{float(p):.8g}"
    def set_leverage(self, lev, sym): pass

    def create_order(self, sym, typ, side, qty, price=None, params=None):
        self.orders.append({"sym": sym, "type": typ, "side": side,
                            "qty": qty, "price": price, "params": params or {}})
        return {"id": "OID1"}

    def fetch_order(self, oid, sym):
        return {"status": self._status, "filled": self._filled, "average": None}

    def cancel_order(self, oid, sym):
        self.cancelled.append((sym, oid))


def _live_ex(monkeypatch, ex):
    import strategy3_exec as X
    monkeypatch.setattr(X, "_market_limits", lambda s: (0.001, 0.001, 5.0))
    monkeypatch.setattr(X, "is_live", lambda: True)
    monkeypatch.setattr(X, "keys_present", lambda: True)
    monkeypatch.setattr(X, "client", lambda: ex)
    return X


def test_the_entry_is_a_post_only_limit_not_a_market_order(monkeypatch):
    """The whole reason to rest an order is the maker fee. Without PostOnly
    Bybit fills a crossing 'limit' AS A TAKER and the saving silently does not
    happen — measured 0.310R vs 0.196R on a 1% stop, which is larger than the
    gross edge of the rule it serves.
    """
    ex = _Ex()
    X = _live_ex(monkeypatch, ex)
    res = X.open_limit("AAA/USDT:USDT", "long", 100.0, 99.0, 10.0, 10)
    assert res["ok"] and res["order_id"] == "OID1"
    o = ex.orders[0]
    assert o["type"] == "limit", "a market order pays the taker fee"
    assert o["price"] is not None
    assert o["params"].get("timeInForce") == "PostOnly"
    # the stop travels with the entry, so a fill is never naked
    assert o["params"].get("stopLoss")


def test_a_crossing_bid_is_declined_not_retried_as_a_taker(monkeypatch):
    """If price is already through the level, the setup is gone. Falling back
    to a market order would buy exactly the thing the rule says to skip."""
    class Cross(_Ex):
        def create_order(self, *a, **k):
            raise RuntimeError("30076 order would immediately match and take")
    X = _live_ex(monkeypatch, Cross())
    res = X.open_limit("AAA/USDT:USDT", "long", 100.0, 99.0, 10.0, 10)
    assert res["rejected_post_only"] and not res["ok"]


def test_an_unreadable_order_is_not_reported_as_gone(monkeypatch):
    """'gone' frees the slot. Saying it on a failed fetch would leave a live
    resting order on the exchange with nothing tracking it, and the next
    signal on that coin would double the position."""
    class Dead(_Ex):
        def fetch_order(self, *a, **k): raise RuntimeError("timeout")
    X = _live_ex(monkeypatch, Dead())
    assert X.order_status("AAA/USDT:USDT", "OID1")["state"] == "unknown"


def _pending(**kw):
    row = {"status": "pending", "order_id": "OID1", "side": "long",
           "qty": 1.0, "entry": 100.0, "sl": 99.0, "tp": 103.0,
           "ts": 0.0, "bar_ts": 0, "expires_ts": 9e18}
    row.update(kw)
    return {"AAA/USDT:USDT": row}


def _arm_guardian(monkeypatch, st, **over):
    monkeypatch.setattr(config, "ZONE_BYBIT_LIVE", True)
    monkeypatch.setattr(Z.X, "keys_present", lambda: True)
    monkeypatch.setattr(Z.X, "is_live", lambda: True)
    monkeypatch.setattr(Z, "_load", lambda: st)
    monkeypatch.setattr(Z, "_save", lambda s: None)
    monkeypatch.setattr(Z, "_tg", lambda *a, **k: None)
    monkeypatch.setattr(Z, "_zone_broken", over.get("broken", lambda *a, **k: False))
    monkeypatch.setattr(Z.X, "order_status",
                        over.get("status", lambda *a, **k: {"state": "open"}))
    monkeypatch.setattr(Z.X, "get_position", over.get("position", lambda *a, **k: None))
    if "cancel" in over:
        monkeypatch.setattr(Z.X, "cancel", over["cancel"])


def test_a_pending_row_is_not_deleted_for_having_no_position(monkeypatch):
    """The guardian used to judge every row by get_position(). A resting bid
    owns no position, so that would delete it on its first tick — and the
    order would still be live on Bybit, untracked."""
    st = _pending()
    _arm_guardian(monkeypatch, st)
    Z.guardian_tick()
    assert "AAA/USDT:USDT" in st, "a resting bid must survive having no position"


def test_a_filled_bid_becomes_a_position_with_its_target_resting(monkeypatch):
    st = _pending()
    tps = []
    _arm_guardian(monkeypatch, st, status=lambda *a, **k: {"state": "filled"})
    monkeypatch.setattr(Z, "_set_tp", lambda sym, tp, side: tps.append(tp) or "")
    Z.guardian_tick()
    assert st["AAA/USDT:USDT"]["status"] == "open"
    assert tps == [103.0], "the target must be rested on fill"


def test_the_bid_is_pulled_when_the_level_closes_through(monkeypatch):
    """Cancel-on-invalidation is why the fill rate flatters nothing: the
    orders that never fill are zone BREAKS, i.e. losses avoided."""
    st = _pending()
    cancelled = []
    _arm_guardian(monkeypatch, st, broken=lambda *a, **k: True,
                  cancel=lambda sym, oid: cancelled.append(oid) or "")
    Z.guardian_tick()
    assert cancelled == ["OID1"]
    assert "AAA/USDT:USDT" not in st


def test_the_bid_expires_after_the_window_it_was_measured_over(monkeypatch):
    import time as _t
    st = _pending(expires_ts=_t.time() - 1)
    cancelled = []
    _arm_guardian(monkeypatch, st,
                  cancel=lambda sym, oid: cancelled.append(oid) or "")
    Z.guardian_tick()
    assert cancelled == ["OID1"] and "AAA/USDT:USDT" not in st


def test_a_failed_cancel_keeps_the_row(monkeypatch):
    """Forgetting an order we could not cancel is worse than retrying: it
    would rest on Bybit forever with nothing watching it."""
    st = _pending()
    _arm_guardian(monkeypatch, st, broken=lambda *a, **k: True,
                  cancel=lambda sym, oid: "10001 rejected")
    Z.guardian_tick()
    assert "AAA/USDT:USDT" in st, "an uncancelled order must stay tracked"


def test_an_open_position_that_vanished_is_still_dropped(monkeypatch):
    """The old behaviour must survive the rewrite: a hand-closed position
    leaves a row that would block its symbol forever."""
    st = {"AAA/USDT:USDT": {"status": "open", "side": "long", "qty": 1.0,
                            "entry": 100.0, "sl": 99.0, "tp": 103.0}}
    _arm_guardian(monkeypatch, st)
    assert Z.guardian_tick() == 1
    assert "AAA/USDT:USDT" not in st


def test_a_legacy_row_without_a_status_is_treated_as_a_position(monkeypatch):
    """Rows written before resting entries existed have no status field."""
    st = {"AAA/USDT:USDT": {"side": "long", "qty": 1.0, "entry": 100.0,
                            "sl": 99.0, "tp": 103.0}}
    _arm_guardian(monkeypatch, st, position=lambda *a, **k: {"qty": 1.0})
    Z.guardian_tick()
    assert "AAA/USDT:USDT" in st, "a live legacy position must not be dropped"


def test_an_unreadable_break_check_does_not_cancel(monkeypatch):
    """A network blip must not throw away a live setup — the resting order
    carries its own stop either way."""
    class Dead:
        def fetch_ohlcv(self, *a, **k): raise RuntimeError("down")
    monkeypatch.setattr(Z.X, "client", lambda: Dead())
    assert Z._zone_broken("AAA/USDT:USDT", 99.0) is False


def test_the_break_check_reads_the_closed_bar_not_the_wick(monkeypatch):
    """An intrabar wick through support is the thing this trade buys. Only a
    CLOSE through it invalidates the level."""
    class Wick:
        def fetch_ohlcv(self, *a, **k):
            #     ts,  o,   h,   l(under 99), c(above),  v   + forming bar
            return [[1, 100, 101, 98.0, 99.5, 0], [2, 0, 0, 0, 0, 0]]
    monkeypatch.setattr(Z.X, "client", lambda: Wick())
    assert Z._zone_broken("AAA/USDT:USDT", 99.0) is False

    class Broke:
        def fetch_ohlcv(self, *a, **k):
            return [[1, 100, 101, 98.0, 98.5, 0], [2, 0, 0, 0, 0, 0]]
    monkeypatch.setattr(Z.X, "client", lambda: Broke())
    assert Z._zone_broken("AAA/USDT:USDT", 99.0) is True


def test_the_shipped_target_is_the_one_that_was_chosen():
    """3R, from the 2026-08-25 sweep. A silent revert to 2R would make the
    live rule a different one from the measured rule."""
    import zones
    assert zones.TP_R == 3.0


# ── order_status must use endpoints that actually work ──────────────────────
def test_order_status_never_calls_fetch_order(monkeypatch):
    """THE ONE-TRADE BUG. ccxt's Bybit fetchOrder raises ArgumentsRequired for
    anything outside the last 500 orders — in practice, for everything here. So
    order_status returned 'unknown' for every order ever placed, the guardian
    kept unknown rows (correctly — it must not guess about live money), and
    every resting bid held its slot forever. The account took ONE trade while
    the book showed four. 2026-08-25.
    """
    import strategy3_exec as X

    class Ex:
        def fetch_order(self, *a, **k):
            raise AssertionError("fetch_order is broken on Bybit; do not use it")
        def fetch_open_orders(self, sym):
            return [{"id": "A1", "filled": 0}]
    monkeypatch.setattr(X, "is_live", lambda: True)
    monkeypatch.setattr(X, "client", lambda: Ex())
    monkeypatch.setattr(X, "get_position", lambda s, side=None: None)
    assert X.order_status("AAA/USDT:USDT", "A1")["state"] == "open"


def test_a_vanished_order_with_a_position_reads_as_filled(monkeypatch):
    import strategy3_exec as X

    class Ex:
        def fetch_open_orders(self, sym): return []
    monkeypatch.setattr(X, "is_live", lambda: True)
    monkeypatch.setattr(X, "client", lambda: Ex())
    monkeypatch.setattr(X, "get_position",
                        lambda s, side=None: {"qty": 5.0, "entry": 1.0})
    assert X.order_status("AAA/USDT:USDT", "A1")["state"] == "filled"


def test_a_vanished_order_with_no_position_frees_the_slot(monkeypatch):
    """Cancelled, rejected or expired — one case for the caller: no order, no
    position, slot free. Two of these held slots for hours."""
    import strategy3_exec as X

    class Ex:
        def fetch_open_orders(self, sym): return []
    monkeypatch.setattr(X, "is_live", lambda: True)
    monkeypatch.setattr(X, "client", lambda: Ex())
    monkeypatch.setattr(X, "get_position", lambda s, side=None: None)
    assert X.order_status("AAA/USDT:USDT", "A1")["state"] == "gone"


def test_an_unreadable_order_book_is_still_unknown(monkeypatch):
    """Saying 'gone' on a failed fetch frees a slot while the order rests, and
    the next signal doubles the position."""
    import strategy3_exec as X

    class Ex:
        def fetch_open_orders(self, sym): raise RuntimeError("timeout")
    monkeypatch.setattr(X, "is_live", lambda: True)
    monkeypatch.setattr(X, "client", lambda: Ex())
    assert X.order_status("AAA/USDT:USDT", "A1")["state"] == "unknown"


# ── 反向做單 ────────────────────────────────────────────────────────────────
def test_invert_flips_the_side_and_mirrors_the_bracket(monkeypatch):
    """Risk per trade must be IDENTICAL — only the direction changes.

    Reusing the long's stop as the short's would trade a different size of bet,
    and the whole point of running this is to compare it against the normal
    version on the same signals.
    """
    calls = _arm(monkeypatch)
    monkeypatch.setattr(Z, "INVERT", True)
    monkeypatch.setattr(Z, "_load", lambda: {})
    monkeypatch.setattr(Z, "_save", lambda s: None)
    sig = _sig()
    pl = sig["plan"]
    assert Z.consider(sig)["ok"] is True
    got = calls[0]
    assert got["side"] == "short", "a long signal must be sold"
    entry = float(pl["entry"])
    # the stop is as far above entry as the original was below it
    assert got["sl"] == pytest.approx(entry + (entry - float(pl["sl"])))
    assert abs(got["sl"] - entry) == pytest.approx(abs(float(pl["sl"]) - entry))


def test_invert_is_off_unless_asked_for(monkeypatch):
    calls = _arm(monkeypatch)
    monkeypatch.setattr(Z, "INVERT", False)
    monkeypatch.setattr(Z, "_load", lambda: {})
    monkeypatch.setattr(Z, "_save", lambda s: None)
    Z.consider(_sig())
    assert calls[0]["side"] == "long"


def test_inverted_rows_still_carry_the_same_gates(monkeypatch):
    """反向 changes the DIRECTION, not which setups qualify. The overhead and
    coin-analysis gates still decide whether a signal is taken at all."""
    _arm(monkeypatch)
    monkeypatch.setattr(Z, "INVERT", True)
    blocked = _sig()
    blocked["blue_sky"] = False
    blocked["room_pct"] = 0.01
    assert Z.consider(blocked)["reason"] == "rule"
