"""Funding is not in any book's R — and the cards now say how big that
omission measured, instead of a bare 「尚未計入」 that leaves the size to the
imagination (2026-09-28: last 70 settled trades per book, Binance's real
funding history)."""
import trade_costs as T


def test_each_card_states_its_own_measured_funding_effect():
    import flip_outcomes
    import thrust_outcomes
    import vegas_outcomes
    import zone_outcomes
    got = {
        "flip": flip_outcomes.basis()["not_modelled"],
        "zone": zone_outcomes.basis()["not_modelled"],
        "vegas": vegas_outcomes.web_view()["basis"]["not_modelled"],
        "thrust": thrust_outcomes.web_view()["basis"]["not_modelled"],
    }
    for book, text in got.items():
        m = T.FUNDING_MEASURED[book]
        assert "資金費率" in text and f"{m['mean_r']:+.4f}R" in text, (book, text)


def test_an_unmeasured_book_still_says_it_is_not_included():
    assert "尚未計入" in T.funding_note("s7")
