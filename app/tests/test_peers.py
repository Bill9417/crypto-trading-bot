"""相關幣種 — the co-movement panel, and the measurement that limits it.

The idea came from a competitor's 生態圈 panel and the owner's reading of it:
when one coin in a group runs, its group-mates are about to. That is a lead
claim, so it was measured before anything was drawn.

MEASURED 2026-09-06, 98 perps × 8 groups × 60d of 1h bars. A firing is 3+
members up >=5% over 6h while this coin is under 1%; forward window 24h; costs
charged.

    raw, per (coin, hour)          n=724  +1.63%   <- pseudo-replication
    de-clustered, per coin/24h     n=311  +1.70%
    ONE PER GROUP EPISODE          n= 51  +1.90%  median +0.81%
    same coin, any hour            n=1020 +0.26%  median -0.05%
    same coin, BTC-MATCHED hours   n= 51  +1.11%  median +0.41%

Most of it is market beta. A BTC-matched hour on the same coin already gives
+1.11% of the +1.90%, so the peer-specific residual is +0.79% on 51 episodes —
and the null's mean sits INSIDE the signal's interval [+0.16, +3.64].

So the panel shows WHERE MONEY IS MOVING, which is real, and does not claim
the laggard catches up. These tests exist to keep that distinction on screen.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import peers as PR  # noqa: E402


# ── the grouping ────────────────────────────────────────────────────────────

def test_the_two_axes_are_different_questions():
    """Ecosystem is which chain a coin lives on; sector is what it does. They
    must disagree, or one of them is redundant — JUP and UNI are both DeFi but
    trade on different chains' flows."""
    import pulse
    assert PR.ecosystem_of("JUP") == "SOL 生態"
    assert PR.ecosystem_of("UNI") == "ETH 生態"
    assert pulse.sector_of("JUP") == pulse.sector_of("UNI") == "DeFi"


def test_an_unmapped_coin_gets_no_ecosystem_rather_than_a_guess():
    """Putting a coin in a group whose moves have nothing to do with it is
    worse than leaving the row out."""
    assert PR.ecosystem_of("NOTACOIN") == ""
    assert PR.ecosystem_of("") == ""
    assert PR.ecosystem_of(None) == ""


def test_a_coin_belongs_to_one_ecosystem_only():
    """A bridged coin listed twice would have its moves counted under two
    groups. First listing wins, deliberately."""
    seen = {}
    for name, members in PR.ECOSYSTEMS.items():
        for b in members:
            seen.setdefault(b, []).append(name)
    dupes = {b: g for b, g in seen.items() if len(g) > 1}
    # duplicates in the source map are allowed; the RESOLVED answer must be one
    for b in dupes:
        assert isinstance(PR.ecosystem_of(b), str) and PR.ecosystem_of(b)


# ── the panel never invents ─────────────────────────────────────────────────

def _snap(pairs):
    return {b: {"price": 1.0, "pct": p, "volume": 1e6} for b, p in pairs}


def test_a_group_with_too_few_priced_members_is_dropped():
    """"3 of 5 running" counted out of whatever happened to be listed today is
    not a fact about the group."""
    g = PR._group("AAA", "T", ["AAA", "BBB", "CCC"], _snap([("AAA", 1), ("BBB", 9)]))
    assert g == {}, "a group with one priced peer still produced a row"


def test_hot_needs_the_measured_threshold():
    members = ["ME", "A", "B", "C", "D", "E"]
    cold = PR._group("ME", "T", members,
                     _snap([("ME", 0), ("A", 9), ("B", 9), ("C", 1), ("D", 0), ("E", 0)]))
    assert cold["running"] == 2 and cold["hot"] is False
    hot = PR._group("ME", "T", members,
                    _snap([("ME", 0), ("A", 9), ("B", 9), ("C", 9), ("D", 0), ("E", 0)]))
    assert hot["running"] == 3 and hot["hot"] is True
    assert PR.MIN_RUNNING == 3, \
        "MIN_RUNNING moved away from the value MEASURED was taken at"


def test_the_coin_itself_is_never_counted_as_its_own_peer():
    g = PR._group("ME", "T", ["ME", "A", "B", "C", "D"],
                  _snap([("ME", 99), ("A", 1), ("B", 1), ("C", 1), ("D", 1)]))
    assert all(m["base"] != "ME" for m in g["members"])
    assert g["running"] == 0, "the coin's own move was counted as a peer running"


def test_rank_says_whether_this_coin_leads_or_lags():
    """The question the panel exists to answer."""
    lead = PR._group("ME", "T", ["ME", "A", "B", "C", "D"],
                     _snap([("ME", 20), ("A", 5), ("B", 4), ("C", 3), ("D", 2)]))
    lag = PR._group("ME", "T", ["ME", "A", "B", "C", "D"],
                    _snap([("ME", 0), ("A", 5), ("B", 4), ("C", 3), ("D", 2)]))
    assert lead["rank"] == 1 and lag["rank"] == 5


def test_a_coin_with_no_quote_reports_no_rank_rather_than_last():
    g = PR._group("ME", "T", ["ME", "A", "B", "C", "D"],
                  _snap([("A", 5), ("B", 4), ("C", 3), ("D", 2)]))
    assert g["my_pct"] is None and g["rank"] is None, \
        "a missing quote was rendered as a position in the group"


def test_a_dead_snapshot_returns_nothing_not_an_empty_group(monkeypatch):
    monkeypatch.setattr(PR, "_snapshot", lambda: {})
    assert PR.panel("JUP") == {}


# ── the measurement travels with the panel ──────────────────────────────────

def test_the_panel_cannot_be_rendered_without_its_measurement():
    p = PR.panel("JUP")
    if not p:
        pytest.skip("no live snapshot")
    assert p.get("measured"), "the peers ship with no number saying what they are worth"
    for k in ("fired", "btc_matched", "edge_vs_btc", "episodes"):
        assert k in p["measured"]


def test_the_measurement_says_most_of_it_is_beta():
    """If this ever reads as a clean edge, the honest numbers have been
    replaced by flattering ones."""
    m = PR.MEASURED
    assert m["btc_matched"] > m["fired"] / 2, \
        "the BTC-matched null no longer explains most of the move — re-measure"
    assert m["edge_vs_btc"] < m["edge_vs_plain"], \
        "the BTC control is not reducing the edge, which cannot be right"
    lo, hi = m["fired_ci"]
    assert lo < m["btc_matched"] < hi, \
        "the null's mean is outside the signal's interval — that would be a " \
        "real separation and the copy would need rewriting to match"


def test_the_page_prints_the_beta_caveat():
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "templates", "coin.html"), encoding="utf-8") as f:
        html = f.read()
    # Anchor on the RENDER, not the first mention: the CSS block above it
    # carries the same words in a comment, and slicing from there caught the
    # stylesheet instead of the code.
    i = html.index("var pp = d.peers")
    seg = html[i:i + 4500]
    code = "\n".join(re.sub(r"//.*$", "", ln) for ln in seg.split("\n"))
    assert "大部分是大盤帶的" in code, \
        "the panel draws the peers without saying most of it is market beta"
    assert "M.edge_vs_btc" in code and "M.btc_matched" in code, \
        "the caveat is not reading the measured numbers"
    assert not re.search(r"\+\d\.\d{2}%", code), \
        "a measured percentage is hardcoded in the template"
