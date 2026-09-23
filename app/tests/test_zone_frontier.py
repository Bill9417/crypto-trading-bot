"""📦 The win-rate dial on the zone card (2026-09-23).

The owner asked for a higher win rate. On 1,215 forward trades a nearer target
bought win rate (25% → 65%) and gave it straight back per trade, so the card
shows the dial instead of turning it. These pin the replay that draws it."""
import zone_outcomes as Z


def _row(mfe, outcome, r_gross, day, rr=3.0, cost=0.3):
    return {"mfe": mfe, "outcome": outcome, "r_gross": r_gross, "rr": rr,
            "cost_r": cost, "fired_ts": 1_790_000_000 + day * 86400}


def test_a_nearer_target_raises_win_rate_from_the_same_rows():
    rows = [_row(0.6, "sl", -1.0, d) for d in range(6)] + \
           [_row(3.1, "tp", 3.0, d) for d in range(6, 8)] + \
           [_row(0.2, "sl", -1.0, d) for d in range(8, 12)]
    f = Z.target_frontier({"closed": rows})
    by = {t["t"]: t for t in f["targets"]}
    assert by[0.5]["wr"] > by[3.0]["wr"]
    assert by[3.0]["wr"] == round(2 / 12 * 100, 1)       # the book's own result
    assert by[0.5]["wr"] == round(8 / 12 * 100, 1)       # 6 reached 0.5R first


def test_net_charges_each_rows_own_cost():
    rows = [_row(3.1, "tp", 3.0, d, cost=0.5) for d in range(6)]
    f = Z.target_frontier({"closed": rows})
    assert {t["t"]: t["net"] for t in f["targets"]}[1.0] == 0.5    # 1R − 0.5


def test_targets_beyond_a_rows_own_rr_are_not_replayed():
    """Tracking ended at the row's target, so what it would have done beyond
    it is unknown — not guessed."""
    rows = [_row(2.1, "tp", 2.0, d, rr=2.0) for d in range(6)]
    f = Z.target_frontier({"closed": rows})
    assert max(t["t"] for t in f["targets"]) == 2.0
    assert f["current_rr"] == 2.0


def test_an_empty_book_draws_no_dial():
    f = Z.target_frontier({"closed": []})
    assert f["n"] == 0 and f["targets"] == []


def test_the_api_carries_the_frontier():
    assert "frontier" in Z.web_view()
