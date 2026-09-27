"""🔍 幣種分析 search in the dashboard header.

Types a ticker, opens the SAME pop-out the OI and flip cards already use. The
value of it is entirely in NOT being a second implementation: suggestions come
from /api/coin_search (what the /coin page uses) and the analysis is the
existing iframe, so neither can drift from the page it mirrors.
"""
import app as APP


def _client():
    APP.app.config["TESTING"] = True
    c = APP.app.test_client()
    with c.session_transaction() as s:
        s["_user_id"] = "1"
        s["_fresh"] = True
    return c


def _dash():
    r = _client().get("/")
    assert r.status_code == 200
    return r.get_data(as_text=True)


def test_there_is_one_search_box_and_it_sits_above_the_boards():
    """Two boxes shared the first screen until 2026-09-27 — 分析幣種 in the
    header (navigates) and 在這頁篩選幣種 in the dock (filters) — with nothing
    but a placeholder to say which was which. They are one box now: typing
    filters the boards, the list under it opens a coin's analysis."""
    h = _dash()
    assert 'id="pgs-q"' not in h, "the second search box is back"
    dock = h[h.index('id="zn-dock"'):h.index('id="zones-nav"')]
    assert 'id="zn-q"' in dock and 'id="pgs-sugg"' in dock
    # the suggestion script binds the dock's box, not a box that is gone
    assert "var Q = document.getElementById('zn-q')" in h


def test_enter_and_escape_belong_to_the_open_suggestion_list():
    """Both scripts listen on one input. While the list is open its keys win
    (open the coin / close the list); the board filter must stand aside or
    one Enter both scrolls the page and opens the pop-out."""
    h = _dash()
    assert "if ((e.key === 'Escape' || e.key === 'Enter') && suggOpen()) return;" in h


def test_it_reuses_the_existing_search_endpoint():
    h = _dash()
    assert "/api/coin_search?q=" in h, "a second autocomplete would drift from /coin"


def test_it_opens_the_existing_popout_rather_than_a_new_window():
    h = _dash()
    assert "window.wolfCoinPopout = show" in h, "the pop-out is not exposed"
    assert "window.wolfCoinPopout(b)" in h, "the search does not use it"
    # …and still degrades to a normal navigation if the modal is ever absent.
    assert "window.location.href = '/coin/'" in h


def test_the_search_endpoint_answers():
    d = _client().get("/api/coin_search?q=bt").get_json()
    assert "matches" in d and isinstance(d["matches"], list)


def test_a_blank_query_is_not_a_search():
    """An empty box must not fire a request per keystroke while it clears."""
    h = _dash()
    assert "if (!v) { close(); return; }" in h
