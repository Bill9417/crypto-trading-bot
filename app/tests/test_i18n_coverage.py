"""A budget per page for untranslated 中文, so coverage can only improve.

"The page looks mixed" is an opinion and nobody can act on it. This turns it
into a number per page, and pins that number: a change that leaves more
Chinese on an English page than the budget allows fails here.

THE BUDGETS ARE A RATCHET, not a target. They are the measured counts on
2026-08-30 and every one of them should be driven toward zero. Lowering a
number here when you fix a page is the point; raising one is the thing this
file exists to make you argue for.

NOT EVERY PAGE IS IN SCOPE. /tw, /us and /markets are written in 中文 for a
Taiwanese audience who open them from a LINE link — they are Chinese on
purpose, and "fixing" them would break the only readers they have. Taiwanese
company names are proper nouns and stay Chinese everywhere, per the rule
i18n_table.py already states.

Needs the dev server up; skipped otherwise, so this never blocks the pre-flight
gate on a machine that is not running one.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Measured 2026-09-04. Drive these DOWN.
# / went 113 -> 60 -> 38 -> 37 -> 20 while the board gained far more labelled
# information, because new strings go into the phrase table as they are
# written. The 37 -> 20 step is the engine-panel footer redesign: replacing
# run-on prose with labelled grid cells made the copy translatable as a side
# effect, because a label glued to a live number ("掃描 412 檔") can never
# match a phrase key while 掃描 + 412 as separate nodes always can.
# /strategies is 4 rather than 0: the S7 exit-change card is prose with live
# numbers in it, and four of its fragments still need English.
BUDGET = {
    "/": 20,
    "/copy": 15,
    "/market": 11,
    "/reality": 8,
    "/coin": 4,
    "/strategies": 4,
    "/health": 2,
    "/performance": 1,
    "/stocks": 1,
    "/bybit": 1,
    # Already clean — these must STAY at zero.
    "/flow": 0,
    "/universe": 0,
    "/funnel": 0,
    "/account": 0,
}


def _server_up():
    import socket
    with socket.socket() as s:
        s.settimeout(0.4)
        try:
            s.connect(("127.0.0.1", 4000))
            return True
        except OSError:
            return False


# live_site: this drives the RUNNING stack on :4000, not the code under test.
# preflight deselects it — during a restart it would measure the OLD process.
# Run it after a restart instead:  pytest -m live_site
pytestmark = [pytest.mark.live_site, pytest.mark.skipif(
    not _server_up(), reason="dev server not running on :4000")]


@pytest.fixture(scope="module")
def measured():
    import asyncio
    pytest.importorskip("playwright")
    from labs import i18n_coverage as cov
    per_page, _corpus = asyncio.run(
        cov.measure(list(BUDGET), cov._cookie()))
    return per_page


def test_the_scan_actually_loaded_the_pages(measured):
    """A scan that failed to load every page reports zero untranslated
    strings and passes every budget below — the vacuous-green shape this
    repo has shipped twice."""
    failed = [p for p, v in measured.items() if v is None]
    assert not failed, f"pages failed to load: {failed}"
    assert sum(len(v) for v in measured.values()) > 0, \
        "no Chinese found anywhere — the scan is broken, not the site perfect"


# Pages whose content is LIVE drift by a string or two between runs — a new
# sector name on the board, a different coin in the movers list. Pinning an
# exact count on those makes the test fail for reasons that have nothing to do
# with translation, which is how a guard gets muted. A budget that is 0 stays
# 0: nothing dynamic can appear on a page that has no Chinese left.
SLACK = 4


@pytest.mark.parametrize("page", list(BUDGET))
def test_untranslated_stays_within_budget(measured, page):
    left = measured[page]
    n = len(left)
    cap = BUDGET[page] + (SLACK if BUDGET[page] else 0)
    assert n <= cap, (
        f"{page}: {n} untranslated strings in EN mode, budget {BUDGET[page]}"
        f" (+{SLACK} slack for live content).\n"
        "  " + "\n  ".join(sorted(set(left))[:12]))


def test_the_pages_that_are_clean_stay_clean(measured):
    """Zero is the only budget that cannot silently rot upward by one."""
    for page in ("/flow", "/universe", "/funnel", "/account"):
        assert not measured[page], f"{page} regressed: {measured[page][:6]}"
