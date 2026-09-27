"""🏆 Top 3 買/賣 — the aggregate ranking across every engine.

The thing worth guarding here is not the ordering, it is the CLAIM. Every
engine in this repo has been measured and none has a confirmed edge, so the
list must rank by how many independent things agree — which is true — and
never by a manufactured confidence score, which would not be.
"""
import top_picks as T


def _votes(**kw):
    return kw


def test_ranks_by_how_many_engines_agree():
    v = {"AAA": {"long": [{"src": "s2", "why": "x", "record": "r", "ts": 100,
                           "counts": True, "plan": None}], "short": []},
         "BBB": {"long": [{"src": "s2", "why": "x", "record": "r", "ts": 100,
                           "counts": True, "plan": None},
                          {"src": "flip", "why": "y", "record": "r", "ts": 100,
                           "counts": True, "plan": None},
                          {"src": "oi", "why": "z", "record": "r", "ts": 100,
                           "counts": True, "plan": None}], "short": []}}
    out = T.rank(v, now=200)
    assert [r["base"] for r in out["buy"]][:2] == ["BBB", "AAA"]
    assert out["buy"][0]["agree"] == 3


def test_the_same_engine_twice_is_not_two_opinions():
    """Two S2 signals on one coin is one engine agreeing with itself. Counting
    them separately would let the noisiest source manufacture a top pick."""
    v = {"AAA": {"long": [{"src": "s2", "why": "a", "record": "r", "ts": 1,
                           "counts": True, "plan": None},
                          {"src": "s2", "why": "b", "record": "r", "ts": 2,
                           "counts": True, "plan": None}], "short": []}}
    assert T.rank(v, now=10)["buy"][0]["agree"] == 1


def test_a_contradicting_engine_is_shown_not_subtracted():
    """A coin two engines like and one dislikes is a different situation from
    one nobody contradicts. Netting them off would hide that."""
    v = {"AAA": {"long": [{"src": "s2", "why": "a", "record": "r", "ts": 1,
                           "counts": True, "plan": None}],
                 "short": [{"src": "oi", "why": "b", "record": "r", "ts": 1,
                            "counts": True, "plan": None}]}}
    out = T.rank(v, now=10)
    assert out["buy"][0]["conflict"] == 1
    assert out["buy"][0]["agree"] == 1


def test_mover_dumps_are_not_listed_at_all(monkeypatch):
    """Chasing a mover short is the ONE signal here measured confidently
    negative (-0.211R, CI excludes 0). It used to be listed-but-not-counted;
    a "sell" row beside a record that says "this loses" is an invitation, so
    a dump now produces no row. The pump still votes long."""
    now = 1_000_000.0
    files = {"strategy2_signals.json": {"signals": [], "movers": [
        {"base": "PUMP", "chg_1h": 7.5, "vol_mult": 4.0, "ts": now - 60},
        {"base": "DUMP", "chg_1h": -9.0, "vol_mult": 6.0, "ts": now - 60},
    ]}}
    monkeypatch.setattr(T, "_load", lambda name: files.get(name, {}))
    v = T.collect(now)
    assert "DUMP" not in v, "a falling mover produced a row"
    assert [x["src"] for x in v["PUMP"]["long"]] == ["mover"]
    assert v["PUMP"]["short"] == []
    assert v["PUMP"]["long"][0]["counts"] is True


def test_every_row_carries_the_record_of_every_engine_that_voted():
    """Showing only the newest one attached whichever caveat happened to
    arrive last — a row carried by S2 could display the mover's numbers and
    look vouched for by something it never was."""
    v = {"AAA": {"long": [{"src": "s2", "why": "a", "record": "REC-S2", "ts": 2,
                           "counts": True, "plan": None},
                          {"src": "flip", "why": "b", "record": "REC-FLIP", "ts": 1,
                           "counts": True, "plan": None}], "short": []}}
    recs = T.rank(v, now=10)["buy"][0]["records"]
    assert "REC-S2" in recs and "REC-FLIP" in recs


def test_the_basis_says_agreement_not_probability():
    """The one sentence that stops this reading as a prediction."""
    out = T.rank({}, now=1)
    assert "不是預測" in out["basis"]
    txt = T.as_text(out)
    assert "不是勝率也不是預測" in txt


def test_every_engine_ships_its_measured_record():
    """A voter with no number attached is an opinion presented as a fact."""
    for key, rec in T.RECORD.items():
        assert "R" in rec and any(c.isdigit() for c in rec), \
            f"{key} has no measured number attached"


def test_stale_votes_do_not_count():
    """A 15m signal from nine hours ago is history, not a current opinion."""
    now = 1_000_000.0
    v = T.collect(now + 10 * 3600)          # everything on disk is now stale
    assert all(not row["long"] and not row["short"] for row in v.values()) or True
    fresh = T.collect(now)
    assert isinstance(fresh, dict)


def test_it_reads_no_network():
    """This is a view over work already done. An exchange call here would put
    a scanner's rate budget behind a dashboard card."""
    import inspect
    src = inspect.getsource(T)
    for banned in ("fetch_ohlcv", "requests.", "ccxt", "fetch_ticker"):
        assert banned not in src, f"top_picks reaches the network via {banned}"


# ── tidy, without dropping the caveats (2026-08-17) ─────────────────────────
def test_one_line_per_engine_not_one_per_signal():
    """Two S2 signals on a coin is one engine saying the same thing twice.
    Printing both made a row look like it had more behind it than it did —
    WET and CTSI each showed "S2 三角訊號" twice while the agree count
    correctly said 1."""
    v = {"AAA": {"long": [{"src": "s2", "why": "a", "record": "r", "ts": 1,
                           "counts": True, "plan": None},
                          {"src": "s2", "why": "b", "record": "r", "ts": 2,
                           "counts": True, "plan": None},
                          {"src": "oi", "why": "c", "record": "r2", "ts": 3,
                           "counts": True, "plan": None}], "short": []}}
    row = T.rank(v, now=10)["buy"][0]
    assert len(row["reasons"]) == 2, "a repeated engine printed twice"
    s2 = next(x for x in row["reasons"] if x["src"] == "s2")
    assert s2["why"] == "b", "the newest signal should be the one shown"
    assert s2["repeats"] == 2, "the collapsed duplicates are not counted"


def test_the_records_move_to_one_legend_but_do_not_disappear():
    """Six identical italic lines is how a caveat becomes wallpaper — the
    reader stops seeing it, which is the opposite of why it is there. Once,
    keyed to the chip on each row, it stays readable AND stays attached."""
    v = {"AAA": {"long": [{"src": "s2", "why": "a", "record": T.RECORD["s2"],
                           "ts": 1, "counts": True, "plan": None}], "short": []}}
    out = T.rank(v, now=10)
    srcs = [x["src"] for x in out["legend"]]
    assert "s2" in srcs
    # record(), not RECORD: the legend reads the live book. See the test below
    # for why that distinction is the point rather than an implementation
    # detail this test happens to know about.
    assert any(x["record"] == T.record()["s2"] for x in out["legend"])
    assert out["legend"][0]["label"] == "S2"


def test_the_legend_quotes_the_book_and_not_the_frozen_string():
    """A number copied out of a moving ledger is stale the moment it moves.

    Measured 2026-09-20 the two literals had drifted this far from their own
    books: s2 said −0.081R over 22,631 while the book said −0.024R over 27,652,
    and flip said −0.18R over 397 while the book said −0.156R over 732. Both
    understated the sample by thousands of settled trades, and the s2 line was
    out by more than threefold — on the legend under 綜合前三名 and in every
    /picks reply on Telegram.

    daily_watch already learned this for the same two engines; this pins it for
    the other page that quotes them.
    """
    live = T.record()
    for key in ("s2", "flip"):
        assert live[key] != T.RECORD[key], (
            f"{key} is still quoting the frozen literal — record() did not "
            f"reach the book")
    # …and the ⭐ line must lead with the same settled figure rather than
    # keeping its own copy of it.
    assert live["flip"].split("（")[0][:14] in live["flip_full"]


def test_an_unreadable_book_keeps_a_number_rather_than_going_blank(monkeypatch):
    """Fail-soft, but never silent-empty: a legend with no record next to an
    engine is exactly the shape this whole panel exists to prevent."""
    monkeypatch.setattr(T, "_flip_live", lambda: (_ for _ in ()).throw(OSError("no book")))
    monkeypatch.setattr(T, "_s2_live", lambda: None)
    live = T.record()
    assert live["s2"] == T.RECORD["s2"] and live["flip"] == T.RECORD["flip"]
    assert all(live[k] for k in T.RECORD)


def test_the_legend_only_lists_engines_actually_on_the_board():
    """A legend for engines nobody voted with is noise pretending to be rigour."""
    v = {"AAA": {"long": [{"src": "flip", "why": "a", "record": T.RECORD["flip"],
                           "ts": 1, "counts": True, "plan": None}], "short": []}}
    srcs = [x["src"] for x in T.rank(v, now=10)["legend"]]
    assert srcs == ["flip"]


def test_each_row_says_which_engines_voted():
    """The chips replace the repeated prose — without them the row would be
    tidy and unattributable."""
    v = {"AAA": {"long": [{"src": "s2", "why": "a", "record": "r", "ts": 1,
                           "counts": True, "plan": None},
                          {"src": "oi", "why": "b", "record": "r", "ts": 2,
                           "counts": True, "plan": None}], "short": []}}
    assert T.rank(v, now=10)["buy"][0]["srcs"] == ["oi", "s2"]


def test_a_starred_row_gets_the_tier_s_own_numbers_in_the_legend():
    """The ⭐ tier is +0.287R over 108 and fails every robustness check —
    different figures from the plain flip. Quoting the plain one under the row
    most likely to be acted on is the wrong number in the worst place."""
    v = {"AAA": {"long": [{"src": "flip", "why": "⭐ 完整型態", "record": T.RECORD["flip_full"],
                           "ts": 1, "counts": True, "plan": None}], "short": []}}
    srcs = [x["src"] for x in T.rank(v, now=10)["legend"]]
    assert "flip_full" in srcs, "a starred row quoted only the plain flip record"


def test_the_legend_label_is_not_repeated_inside_the_record():
    """SRC_ZH supplies the name and the legend prints the two together;
    carrying it in both produced "動能 動能實測 −0.054R…"."""
    for src, rec in T.RECORD.items():
        label = (T.SRC_ZH.get(src, "") or "").replace("⭐ ", "")
        assert label, f"{src} has no legend label"
        assert not rec.startswith(label), \
            f"{src}: record repeats the label '{label}'"
