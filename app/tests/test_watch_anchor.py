"""👀 每日觀察清單 — the anchor has to match the claim, and the claim has to
be recorded.

TWO PROPERTIES, and they are the same property twice.

1. The row's headline is "N 個引擎" and the percentage beside it used to be
   measured from `first_px` — the price at the coin's FIRST sighting of the
   day, when ONE engine had spoken and the headline did not yet exist. A coin
   that ran 6% on one engine's word and then picked up a second was crediting
   "2 個引擎" with a move that happened before the second engine arrived.
   Each tier now carries its own anchor and the row reads the one that matches
   the count it is displaying.

2. Nothing survived the day. `KEEP_DAYS` is 3, so every anchor and every
   crossing was deleted before anyone could ask whether coins several engines
   named did better than coins one engine named — which is the only claim this
   list makes that is its own rather than borrowed from an engine. Each
   crossing now goes to the follow-through ledger with its breadth attached.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import daily_watch as W  # noqa: E402
import followthrough as F  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    """Both stores redirected. A test that writes the real ledger would be the
    bug this repo already paid for once, in the other direction."""
    monkeypatch.setattr(W, "STATE_FILE", str(tmp_path / "watch.json"))
    monkeypatch.setattr(F, "STORE_FILE", str(tmp_path / "ft.json"))


def _sight(**srcs):
    return {k: (v if isinstance(v, dict) else {"note": "x", "side": v})
            for k, v in srcs.items()}


def _run(monkeypatch, steps):
    """steps = [(sightings, prices)] — one refresh per step."""
    for sightings, prices in steps:
        monkeypatch.setattr(W, "_sightings", lambda s=sightings: s)
        W.refresh(force=True, price_of=lambda b, p=prices: p.get(b))


def _rows(kind="watch"):
    return [r for r in F.load()["rows"] if r.get("kind") == kind]


# ── 1. the anchor is the moment the headline became true ───────────────────

def test_the_anchor_is_the_price_when_the_count_became_true(monkeypatch):
    """The whole point. One engine at 100, a second at 110, now 121: the row
    says "2 個引擎" and must report +10%, not +21%."""
    _run(monkeypatch, [
        ({"AAA": _sight(s2="long")}, {"AAA": 100.0}),
        ({"AAA": _sight(s2="long", zone="long")}, {"AAA": 110.0}),
    ])
    r = W.top(do_refresh=False)["top"][0]
    assert r["engines"] == 2
    assert r["anchor_px"] == 110.0, "measured from the coin's first sighting"
    assert r["anchor_kind"] == "tier"
    assert r["first_px"] == 100.0, "the first sighting is still recorded"


def test_each_tier_keeps_its_own_anchor(monkeypatch):
    _run(monkeypatch, [
        ({"AAA": _sight(s2="long")}, {"AAA": 100.0}),
        ({"AAA": _sight(s2="long", zone="long")}, {"AAA": 110.0}),
        ({"AAA": _sight(s2="long", zone="long", flip="long")}, {"AAA": 121.0}),
    ])
    r = W.top(do_refresh=False)["top"][0]
    assert r["engines"] == 3 and r["anchor_px"] == 121.0


def test_an_anchor_is_stamped_once_and_never_moves(monkeypatch):
    """Restamping on a later refresh would silently move the reference to now
    and make every row read '+0.00% since'."""
    _run(monkeypatch, [
        ({"AAA": _sight(s2="long", zone="long")}, {"AAA": 100.0}),
        ({"AAA": _sight(s2="long", zone="long")}, {"AAA": 999.0}),
        ({"AAA": _sight(s2="long", zone="long")}, {"AAA": 555.0}),
    ])
    assert W.top(do_refresh=False)["top"][0]["anchor_px"] == 100.0


def test_a_row_says_when_its_anchor_is_not_its_own_tier(monkeypatch):
    """A percentage whose starting point is a fallback must not look like one
    whose starting point is the claim."""
    _run(monkeypatch, [
        ({"AAA": _sight(s2="long", zone="long")}, {"AAA": 100.0}),
        # the third engine arrives while no price is available
        ({"AAA": _sight(s2="long", zone="long", flip="long")}, {}),
    ])
    r = W.top(do_refresh=False)["top"][0]
    assert r["engines"] == 3
    assert r["anchor_px"] == 100.0 and r["anchor_kind"] == "lower"


def test_a_priceless_crossing_still_records_when_it_happened(monkeypatch):
    """`at` is the crossing, `ts` is the price. A card that showed the price's
    timestamp as the crossing would be off by however long the price took."""
    _run(monkeypatch, [({"AAA": _sight(s2="long", zone="long")}, {})])
    r = W.top(do_refresh=False)["top"][0]
    assert r["anchor_px"] is None and r["anchor_at"], \
        "the crossing itself was not recorded when no price was available"
    assert r["anchor_kind"] == "pending"
    _run(monkeypatch, [({"AAA": _sight(s2="long", zone="long")}, {"AAA": 7.0})])
    r = W.top(do_refresh=False)["top"][0]
    assert r["anchor_px"] == 7.0, "a later refresh never filled the anchor in"
    assert r["anchor_at"] <= r["anchor_ts"]


def test_a_single_engine_is_not_this_list_making_a_claim(monkeypatch):
    """One engine flagging a coin is that engine's own alert and that engine's
    own book. Two is the first moment this list says anything of its own."""
    _run(monkeypatch, [({"AAA": _sight(s2="long")}, {"AAA": 100.0})])
    r = W.top(do_refresh=False)["top"][0]
    assert r["anchor_kind"] == "first", "a 1-engine row claimed a tier anchor"
    assert not _rows(), "a single engine was recorded as watchlist agreement"


# ── 2. the crossing reaches the ledger ─────────────────────────────────────

def test_every_crossing_is_recorded_with_its_breadth(monkeypatch):
    """`engines` travels with the row, because breadth is what the list is
    RANKED by — a record that cannot be split by it cannot check the ranking."""
    _run(monkeypatch, [
        ({"AAA": _sight(s2="long", zone="long")}, {"AAA": 100.0}),
        ({"AAA": _sight(s2="long", zone="long", flip="long")}, {"AAA": 110.0}),
    ])
    got = {r["meta"]["engines"]: r for r in _rows()}
    assert set(got) == {2, 3}, f"crossings lost: {sorted(got)}"
    assert got[2]["px"] == 100.0 and got[3]["px"] == 110.0
    assert got[2]["dir"] == 1 and got[3]["dir"] == 1


def test_two_crossings_in_one_hour_are_two_rows(monkeypatch):
    """followthrough's cooldown key is one row per coin per kind per HOUR, and
    reaching two engines at 10:05 and three at 10:40 lands in one bucket. They
    are two different claims about two different prices; without the tag the
    second is dropped as a repeat and the breadth the card ranks by never
    appears in the record."""
    _run(monkeypatch, [
        ({"AAA": _sight(s2="long", zone="long")}, {"AAA": 100.0}),
        ({"AAA": _sight(s2="long", zone="long", flip="long")}, {"AAA": 110.0}),
    ])
    rows = _rows()
    assert len(rows) == 2, "the second crossing was deduped away"
    assert len({r["key"] for r in rows}) == 2
    # same hour, so this is genuinely the case the tag exists for
    assert int(rows[0]["ts"] // F.COOLDOWN_S) == int(rows[1]["ts"] // F.COOLDOWN_S)


def test_engines_that_disagree_are_recorded_and_never_scored(monkeypatch):
    """Direction 0 is not a third opinion. Scoring 'we did not say' as a 0.0%
    return asserts the price stayed still — this repo's most-repeated bug."""
    _run(monkeypatch, [
        ({"AAA": _sight(s2="long", zone="short")}, {"AAA": 100.0})])
    row = _rows()[0]
    assert row["dir"] == 0 and row["meta"]["side"] is None
    assert F.stats("watch")["n_no_direction"] == 1


def test_a_directionless_engine_pair_is_also_direction_zero(monkeypatch):
    """OI expresses no side. Two engines where only one names a direction is
    still a direction; none naming one is not."""
    _run(monkeypatch, [
        ({"AAA": {"oi": {"note": "持倉 +5%", "side": None},
                  "zone": {"note": "做多", "side": "long"}}}, {"AAA": 100.0})])
    assert _rows()[0]["dir"] == 1
    _run(monkeypatch, [
        ({"BBB": {"oi": {"note": "持倉 +5%", "side": None},
                  "s2": {"note": "x", "side": None}}}, {"BBB": 50.0})])
    assert [r for r in _rows() if r["symbol"] == "BBB"][0]["dir"] == 0


def test_a_short_side_records_as_minus_one(monkeypatch):
    _run(monkeypatch, [
        ({"AAA": _sight(s2="short", zone="short")}, {"AAA": 100.0})])
    assert _rows()[0]["dir"] == -1


def test_no_price_means_no_row_rather_than_a_row_with_no_anchor(monkeypatch):
    """A ledger row with no anchor price cannot be settled against anything,
    and it would still be counted in `n_alerts` — inflating the denominator
    with rows that can never reach the numerator."""
    _run(monkeypatch, [({"AAA": _sight(s2="long", zone="long")}, {})])
    assert not _rows()


def test_the_ledger_is_written_once_per_pass_not_once_per_coin(monkeypatch):
    """note() loads and rewrites the WHOLE ledger per call and that ledger runs
    to twelve thousand rows; a busy pass crosses twenty coins at once."""
    saves = []
    real = F.save
    monkeypatch.setattr(F, "save", lambda st, path=None: (saves.append(1),
                                                          real(st, path))[1])
    many = {f"C{i}": _sight(s2="long", zone="long") for i in range(20)}
    _run(monkeypatch, [(many, {f"C{i}": 10.0 + i for i in range(20)})])
    assert len(_rows()) == 20
    assert len(saves) == 1, f"{len(saves)} ledger rewrites for one pass"


# ── 3. the record is the list's own, not an engine's ───────────────────────

def test_the_watch_kind_is_not_a_second_copy_of_an_engine_book(monkeypatch):
    """zones and flips own their own outcome books, and a second,
    differently-computed record of the same firing is the drift this repo keeps
    paying for. What is recorded here is the COMPOUND claim — this coin, at
    this many agreeing engines — which no engine book contains."""
    _run(monkeypatch, [
        ({"AAA": _sight(zone="long")}, {"AAA": 100.0}),
        ({"AAA": _sight(zone="long", flip="long")}, {"AAA": 100.0}),
    ])
    rows = _rows()
    assert len(rows) == 1, "a single-engine firing was recorded as agreement"
    assert rows[0]["meta"]["engines"] == 2
    assert sorted(rows[0]["meta"]["srcs"]) == ["flip", "zone"]


def test_stats_can_be_split_by_breadth_without_recomputing_anything():
    """The slice has to run through the SAME function as the whole — a
    sub-population arrived at by a different route is a second implementation
    of the verdict, and this repo has shipped that drift five times."""
    store = {"rows": [], "since": 0}
    for i in range(4):
        F.note("watch", f"C{i}", 10.0, 1, ts=1000.0 + i * 7200,
               meta={"engines": 2 if i < 2 else 3}, store=store, tag="e")
    whole = F.stats("watch", store=store)
    two = F.stats("watch", store=store,
                  where=lambda r: r["meta"]["engines"] == 2)
    assert whole["n_alerts"] == 4 and two["n_alerts"] == 2
    assert two["tag"] == whole["tag"] == "too few", "a slice invented a verdict"


def test_the_verdict_word_comes_from_the_server_never_the_browser():
    """A verdict written in JavaScript is a claim with no measurement behind
    it, and it drifts the moment the vocabulary changes."""
    tpl = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "templates", "index.html")
    src = open(tpl, encoding="utf-8").read()
    block = src[src.index('data-card="watch"'):src.index('data-card="sectors"')]
    for word in ("偏正", "偏負", "無優勢", "樣本太少", "正期望值", "負期望值"):
        assert word not in block, \
            f"the watch panel writes the verdict {word!r} itself"
    assert "st.zh" in block and "st.en" in block, \
        "the panel no longer reads the verdict the server measured"
    # The English tags DO appear — as the keys of the colour map. That is the
    # allowed use: colour keyed on the tag the server assigned, words taken
    # from the words the server chose for it.
    assert "VC[st.tag]" in block


def test_the_move_column_says_what_it_is_measured_from():
    """A bare percentage next to a price reads as a 24h change — it is the
    universal convention — and this one is 'since we flagged it, signed by the
    side that was flagged'. An unlabelled column is the misread."""
    tpl = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "templates", "index.html")
    src = open(tpl, encoding="utf-8").read()
    block = src[src.index('data-card="watch"'):src.index('data-card="sectors"')]
    assert "watch-head" in block, "the list has no column header"
    assert "點名後" in block and "Since flagged" in block
    assert "依方向" in block and "signed by side" in block


def test_the_record_uses_this_kind_s_own_best_horizon():
    """The ledger-wide answer is dominated by whichever detector fires most —
    the OI radar, by an order of magnitude. Handing the watchlist that horizon
    prints "nothing has settled yet" under a heading naming an hour none of its
    own rows ever reached."""
    store = {"rows": [], "since": 0}
    for i in range(50):                      # a loud kind, settled at 1h only
        store["rows"].append({"kind": "oi_radar", "r_1h": 0.1, "ts": i})
    for i in range(5):                       # a quiet kind, settled at 24h
        store["rows"].append({"kind": "watch", "r_24h": 0.1, "ts": i})
    assert F.best_horizon(store) == 1.0
    assert F.best_horizon(store, kind="watch") == 24.0


def test_a_tier_that_was_already_true_is_not_recorded_as_a_crossing(monkeypatch):
    """The first pass after this shipped sees every coin on the board already
    at its final engine count. Stamping those anchors the card at "now" and
    books a crossing that happened hours ago, with the move it is being asked
    about already spent.

    Simulated the way it actually happens: a tally that exists with engine
    counts above 1 before the first priced refresh.
    """
    import json
    _run(monkeypatch, [({"AAA": _sight(s2="long", zone="long")}, {})] * 2)
    # The shipped situation exactly: a tally on disk from before this code
    # existed, so the engine counts are up but no tier was ever marked.
    with open(W.STATE_FILE, encoding="utf-8") as f:
        st = json.load(f)
    for day in st.values():
        for rec in day["coins"].values():
            rec.pop("marks", None)
    with open(W.STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(st, f)
    # now a price arrives — the crossing itself was never witnessed
    _run(monkeypatch, [({"AAA": _sight(s2="long", zone="long")}, {"AAA": 100.0})])
    assert not _rows(), "an already-true tier was booked as a crossing"
    r = W.top(do_refresh=False)["top"][0]
    assert r["anchor_kind"] == "first", \
        "the row claims a tier anchor it never observed"


def test_a_witnessed_crossing_still_records_when_the_price_arrives_late(monkeypatch):
    """Witnessing and pricing are separate. A crossing seen while no price
    source was attached must still be recorded once one is."""
    _run(monkeypatch, [
        ({"AAA": _sight(s2="long")}, {"AAA": 90.0}),
        ({"AAA": _sight(s2="long", zone="long")}, {}),        # witnessed, unpriced
        ({"AAA": _sight(s2="long", zone="long")}, {"AAA": 100.0}),
    ])
    rows = _rows()
    assert len(rows) == 1 and rows[0]["px"] == 100.0
    r = W.top(do_refresh=False)["top"][0]
    assert r["anchor_kind"] == "tier" and r["anchor_at"] <= r["anchor_ts"]


def test_a_mark_written_before_the_witness_rule_is_dropped_not_honoured(monkeypatch):
    """Thirty-six of these existed for ten minutes on 2026-09-11, on coins
    whose engines had been agreeing for ten refreshes. `at` records when the
    code first LOOKED, not when the coin crossed, so honouring one would
    anchor the card at that moment and book a crossing that never happened."""
    import json
    _run(monkeypatch, [({"AAA": _sight(s2="long", zone="long")}, {})] * 2)
    with open(W.STATE_FILE, encoding="utf-8") as f:
        st = json.load(f)
    for day in st.values():
        for rec in day["coins"].values():
            rec["marks"] = {"2": {"at": 1}}          # the shape the old code left
    with open(W.STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(st, f)
    _run(monkeypatch, [({"AAA": _sight(s2="long", zone="long")}, {"AAA": 100.0})])
    assert not _rows(), "a pre-rule mark was completed and booked"
    r = W.top(do_refresh=False)["top"][0]
    assert r["anchor_kind"] == "first"
