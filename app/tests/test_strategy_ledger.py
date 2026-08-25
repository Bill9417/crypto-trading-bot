"""Strategy attribution: which engine owned which Bybit position.

S1, S3 and the operator's manual trades share one Bybit sub-account, so an
account-wide P&L total measures none of them. These tests pin the recording
and the attribution, including the cases where attribution must admit it is
guessing.
"""
import pytest

import config
import strategy_ledger as L

T = 1_784_900_000.0


def _tr(symbol, pnl, ts, notional=0.0, lev=0.0):
    return {"symbol": symbol, "pnl": pnl, "time": int(ts * 1000),
            "notional": notional, "lev": lev}


# ── symbol normalisation ─────────────────────────────────────────────────────
def test_norm_accepts_every_symbol_spelling():
    for s in ("PENGU/USDT:USDT", "PENGU/USDT", "PENGUUSDT", "pengu/usdt:usdt"):
        assert L.norm(s) == "PENGUUSDT"
    assert L.norm(None) == "" and L.norm("") == ""


# ── recording ────────────────────────────────────────────────────────────────
def test_open_then_close_is_recorded_as_one_interval():
    L.record_open("S1", "PENGU/USDT:USDT", "short", ts=T)
    L.record_close("S1", "PENGUUSDT", ts=T + 3600)
    rows = L._load()["rows"]
    assert len(rows) == 1
    assert rows[0]["strategy"] == "S1" and rows[0]["symbol"] == "PENGUUSDT"
    assert rows[0]["opened"] == T and rows[0]["closed"] == T + 3600


def test_double_open_does_not_duplicate_the_interval():
    L.record_open("S3", "XAUT/USDT:USDT", "long", ts=T)
    L.record_open("S3", "XAUT/USDT:USDT", "long", ts=T + 60)
    assert len(L._load()["rows"]) == 1


def test_reopening_after_a_close_starts_a_new_interval():
    L.record_open("S1", "ETHUSDT", "long", ts=T)
    L.record_close("S1", "ETHUSDT", ts=T + 100)
    L.record_open("S1", "ETHUSDT", "short", ts=T + 200)
    rows = L._load()["rows"]
    assert len(rows) == 2 and rows[1]["closed"] is None


def test_recording_never_raises_on_a_broken_ledger(monkeypatch, capsys):
    """Bookkeeping must not be able to break a live order."""
    def boom(_state):
        raise OSError("disk full")
    monkeypatch.setattr(L, "_save", boom)
    L.record_open("S1", "ETHUSDT", "long", ts=T)      # must not raise
    L.record_close("S1", "ETHUSDT", ts=T)
    assert "record_open failed" in capsys.readouterr().out


# ── attribution ──────────────────────────────────────────────────────────────
def test_owner_of_matches_inside_the_interval():
    L.record_open("S3", "XAUTUSDT", "long", ts=T)
    L.record_close("S3", "XAUTUSDT", ts=T + 7200)
    assert L.owner_of("XAUTUSDT", T + 3600) == "S3"
    assert L.owner_of("XAUTUSDT", T - 4 * L.GRACE_S) is None   # before it opened
    assert L.owner_of("ETHUSDT", T + 3600) is None             # different symbol


def test_owner_of_tolerates_exchange_clock_skew():
    """Bybit's close time and ours differ by seconds — a trade must not fall
    out of its own interval over that."""
    L.record_open("S1", "ETHUSDT", "long", ts=T)
    L.record_close("S1", "ETHUSDT", ts=T + 100)
    assert L.owner_of("ETHUSDT", T + 100 + L.GRACE_S / 2) == "S1"
    assert L.owner_of("ETHUSDT", T + 100 + L.GRACE_S * 3) is None


def test_still_open_position_is_attributable():
    L.record_open("S1", "PENGUUSDT", "short", ts=T)
    assert L.owner_of("PENGUUSDT", T + 86400) == "S1"


def test_attribute_prefers_the_record_over_the_guess():
    """PENGU mid-scale-out looks nothing like a 100-USDT mirror order — the
    size heuristic files it as manual, the ledger knows better."""
    L.record_open("S1", "PENGUUSDT", "short", ts=T)
    out = L.attribute([_tr("PENGUUSDT", 0.34, T + 60, notional=32.4, lev=10)])
    assert out[0]["strategy"] == "S1" and out[0]["attrib"] == "recorded"


def test_attribute_falls_back_to_inference_and_says_so(monkeypatch):
    # Pin the order size: infer() reads it from the LIVE .env, so without
    # this the test breaks the moment the operator resizes S1 (it did —
    # 100 → 50 on 2026-07-29, which aborted a launch).
    monkeypatch.setattr(config, "S1_BYBIT_ORDER_USDT", 100.0)
    # Same trap, same file, different field: infer() reads the live
    # STRATEGY3_SYMBOLS to recognise an S3 coin, so switching S3 off
    # reclassified XAUT as manual and aborted a launch on 2026-08-25.
    monkeypatch.setattr(config, "STRATEGY3_SYMBOLS", ["XAUT"])
    out = L.attribute([_tr("XAUTUSDT", 1.0, T, notional=1200, lev=50),
                       _tr("AERGOUSDT", 0.7, T, notional=100.3, lev=10),
                       _tr("SKHYNIXUSDT", 8.2, T, notional=260.7, lev=25)])
    assert [o["strategy"] for o in out] == ["S3", "S1", L.MANUAL]
    assert all(o["attrib"] == "inferred" for o in out)


def test_inference_uses_the_configured_s3_symbols(monkeypatch):
    monkeypatch.setattr(config, "STRATEGY3_SYMBOLS", ["XAUT"])
    assert L.infer("XAUTUSDT", 1200, 50) == "S3"
    assert L.infer("BTCUSDT", 1200, 50) == L.MANUAL     # not an S3 symbol today


def test_manual_only_symbols_win_even_inside_s1s_own_window():
    """THE REGRESSION: SPCX is a Bybit stock perp the owner scalps by hand.
    On 2026-07-26 one scalp happened to close at 97.6 USDT notional / 10x —
    squarely inside S1's ~100 USDT/≤10x fingerprint — and got filed as an S1
    loss it never was. config.MANUAL_ONLY_SYMBOLS must win outright, size
    match or not."""
    assert "SPCX" in config.MANUAL_ONLY_SYMBOLS       # ships in the default set
    assert L.infer("SPCXUSDT", 97.6, 10) == L.MANUAL
    assert L.infer("SPCX/USDT:USDT", 100.0, 10) == L.MANUAL   # any symbol spelling


def test_past_order_sizes_still_attribute_to_s1(monkeypatch):
    """THE REGRESSION (2026-07-29): S1's order size was lowered 100 → 50.
    Matching only the CURRENT size silently re-filed every historical ~100
    USDT S1 trade as 'manual' — the precise attribution corruption this
    module exists to prevent. A trade's fingerprint is the size that was
    configured when it was PLACED; that history doesn't change retroactively."""
    monkeypatch.setattr(config, "S1_BYBIT_ORDER_USDT", 50.0)
    assert 100.0 in L.PAST_S1_ORDER_USDT
    assert L.infer("AERGOUSDT", 49.5, 10) == "S1"     # today's size
    assert L.infer("AERGOUSDT", 100.3, 10) == "S1"    # yesterday's size, still S1
    assert L.infer("AERGOUSDT", 260.7, 25) == L.MANUAL  # neither → genuinely manual


def test_manual_only_symbols_beats_the_s3_check_too(monkeypatch):
    """Defence in depth: even if a manual ticker ever collided with
    STRATEGY3_SYMBOLS, the manual override must still win."""
    monkeypatch.setattr(config, "STRATEGY3_SYMBOLS", ["SPCX"])
    assert L.infer("SPCXUSDT", 1200, 50) == L.MANUAL


def test_manual_only_symbols_is_configurable(monkeypatch):
    """The user can add a future manually-traded ticker without a code edit."""
    monkeypatch.setattr(config, "MANUAL_ONLY_SYMBOLS", {"NVDA"})
    monkeypatch.setattr(config, "S1_BYBIT_ORDER_USDT", 100.0)   # pin: reads live .env
    assert L.infer("NVDAUSDT", 100.0, 10) == L.MANUAL
    # and SPCX is no longer special-cased once the set is overridden
    assert L.infer("SPCXUSDT", 97.6, 10) == "S1"


# ── summary + report ─────────────────────────────────────────────────────────
def test_split_summary_keeps_the_strategies_apart():
    L.record_open("S1", "AUSDT", "long", ts=T)
    L.record_close("S1", "AUSDT", ts=T + 10)
    L.record_open("S3", "XAUTUSDT", "long", ts=T)
    L.record_close("S3", "XAUTUSDT", ts=T + 10)
    st = L.split_summary([_tr("AUSDT", -2.0, T + 5),
                          _tr("XAUTUSDT", 3.0, T + 5),
                          _tr("SKHYNIXUSDT", 9.0, T + 5, notional=260, lev=25)])
    assert st["S1"]["net"] == -2.0 and st["S1"]["win_rate"] == 0.0
    assert st["S3"]["net"] == 3.0 and st["S3"]["profit_factor"] is None
    assert st[L.MANUAL]["net"] == 9.0
    # SKHYNIX closes INSIDE the ledger's era with no row of its own, so it is
    # deduced manual rather than guessed from a size fingerprint — a different
    # attrib so the UI never calls a deduction a guess.
    assert st["S1"]["recorded"] == 1 and st[L.MANUAL]["unrecorded"] == 1


def test_report_warns_that_old_trades_are_only_guessed():
    txt = L.report([_tr("SKHYNIXUSDT", 9.0, T, notional=260, lev=25)])
    assert "推測" in txt
    assert "手動交易" in txt


def test_report_flags_thin_strategy_samples():
    L.record_open("S3", "XAUTUSDT", "long", ts=T)
    L.record_close("S3", "XAUTUSDT", ts=T + 10)
    txt = L.report([_tr("XAUTUSDT", 3.0, T + 5)])
    assert "樣本太少" in txt          # 1 trade must never read as a track record


def test_report_survives_an_empty_account():
    assert "尚無已平倉" in L.report([])


def test_the_50_usdt_era_survives_the_raise_to_75(monkeypatch):
    """2026-08-04: the size went 50 → 75. Same regression shape as 07-29 — the
    ~50 USDT trades placed between those dates must keep their S1 tag, and the
    ~100 USDT ones from before 07-29 too. Three eras, all still S1."""
    monkeypatch.setattr(config, "S1_BYBIT_ORDER_USDT", 75.0)
    assert 50.0 in L.PAST_S1_ORDER_USDT and 100.0 in L.PAST_S1_ORDER_USDT
    assert L.infer("AERGOUSDT", 74.2, 10) == "S1"      # today
    assert L.infer("AERGOUSDT", 50.4, 10) == "S1"      # the 50 era
    assert L.infer("AERGOUSDT", 99.1, 10) == "S1"      # the 100 era
    assert L.infer("AERGOUSDT", 63.0, 10) == L.MANUAL  # between the windows
    assert L.infer("AERGOUSDT", 300.0, 10) == L.MANUAL


def test_the_size_windows_do_not_overlap():
    """±10% around 50 / 75 / 100 must stay disjoint, or one era's trades would
    match another's and attribution would be ambiguous rather than wrong-but-
    detectable."""
    sizes = sorted({75.0, *L.PAST_S1_ORDER_USDT})
    for a, b in zip(sizes, sizes[1:], strict=False):
        assert a * 1.1 < b * 0.9, f"{a} and {b} windows overlap"


# ── the ledger's era: after it starts recording, silence means manual ────────
# 2026-08-04: a MANUAL NVDA stock perp at 71.2 USDT / 10x landed inside S1's
# ~75 USDT window and was filed as an S1 trade — on a day bot.py had not
# mentioned NVDA once. Raising the order size 50 → 75 made that collision more
# likely, because 75 USDT is a natural manual size for a ~$210 share.
#
# Both engines call record_open() the moment they enter, so past that first
# recorded open an UNRECORDED trade is not S1 and not S3. Guessing there can
# only be wrong. MANUAL_ONLY_SYMBOLS is a hand-kept list and cannot fix this:
# adding every equity ticker would mis-file genuine S1 crypto trades on DASH,
# CVX, T and C, which are real coins that share an equity's ticker.
def test_a_manual_trade_in_s1s_size_window_is_not_filed_as_s1():
    L.record_open("S1", "ATOMUSDT", "long", ts=T)
    L.record_close("S1", "ATOMUSDT", ts=T + 10)
    got = L.attribute([_tr("NVDAUSDT", 5.0, T + 5, notional=71.2, lev=10)])[0]
    assert got["strategy"] == L.MANUAL
    assert got["attrib"] == "unrecorded"


def test_trades_predating_the_ledger_are_still_inferred():
    """The fingerprint fallback is not deleted — it is confined to the era it
    was written for, before anything was recording."""
    L.record_open("S1", "ATOMUSDT", "long", ts=T)
    got = L.attribute([_tr("ATOMUSDT", 5.0, T - 86400, notional=100.0, lev=10)])[0]
    assert got["attrib"] == "inferred" and got["strategy"] == "S1"


def test_an_empty_ledger_infers_everything():
    """A fresh install has no era yet; the old behaviour must survive."""
    assert L.epoch([]) == 0.0
    got = L.attribute([_tr("ATOMUSDT", 5.0, T, notional=100.0, lev=10)])[0]
    assert got["attrib"] == "inferred"


def test_epoch_is_the_oldest_open():
    L.record_open("S3", "XAUTUSDT", "long", ts=T + 500)
    L.record_open("S1", "ATOMUSDT", "long", ts=T)
    assert L.epoch() == pytest.approx(T, abs=1)


def test_a_recorded_trade_still_wins_over_everything():
    L.record_open("S1", "ATOMUSDT", "long", ts=T)
    L.record_close("S1", "ATOMUSDT", ts=T + 10)
    got = L.attribute([_tr("ATOMUSDT", 5.0, T + 5)])[0]
    assert got["strategy"] == "S1" and got["attrib"] == "recorded"
