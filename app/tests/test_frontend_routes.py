"""Every URL the front end fetches must exist on the server.

The dashboard called /api/s4 for four days after S4 was deleted. The card
failed soft, so the page looked fine — but the feed-health monitor counted a
dead source on every load and told the owner "1 個資料來源載入失敗 · 需要重啟",
which was doubly wrong: restarting could not fix it, because the route was
gone on purpose.

That is the shape of this whole class of bug. Deleting a feature is easy to do
in the backend and easy to half-do in a 6,000-line template, and nothing fails
loudly enough to notice. So the two sides are compared here instead.
"""
import glob
import os
import re

import pytest

from app import app

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(APP_DIR, "templates")

# Declared by the server, any method — a POST-only endpoint is not an orphan.
RULES = {str(r.rule) for r in app.url_map.iter_rules()}
# Rules with a <param>; matched by prefix rather than exactly.
PREFIXES = tuple(r.split("<")[0] for r in RULES if "<" in r)


def _fetched():
    """(url, template) for every literal fetch() target in the templates."""
    out = []
    for fn in sorted(glob.glob(os.path.join(TEMPLATES, "*.html"))):
        src = open(fn, encoding="utf-8").read()
        for m in re.finditer(r"""fetch\(\s*['"`](/[^'"`?\s]*)""", src):
            out.append((m.group(1), os.path.basename(fn)))
    return out


def test_every_fetched_url_has_a_route():
    missing = sorted({
        f"{u}  (from {t})" for u, t in _fetched()
        if u not in RULES and not u.startswith(PREFIXES)
        and not u.startswith("/static/")
    })
    assert not missing, (
        "the front end fetches URLs the server does not serve — these 404 on "
        "every page load and trip the feed-health monitor:\n  "
        + "\n  ".join(missing))


def test_the_fetch_scan_actually_finds_things():
    """A regex that matched nothing would make the test above vacuously pass —
    which is exactly how the S6 settle tripwire stayed green for three days
    while doing nothing ([[paper-books-settled-only-when-live]])."""
    found = _fetched()
    assert len(found) > 30, f"only {len(found)} fetches found; the scan is broken"
    assert any(u == "/api/flow" for u, _t in found)


@pytest.mark.parametrize("dead", ["s4"])
def test_deleted_features_leave_nothing_behind(dead):
    """S4 was deleted in 74de7d1 but its card, script, CSS and two registry
    entries stayed. Named explicitly so re-adding one is a decision."""
    import dashboard_layout
    assert dead not in dashboard_layout.CARD_IDS
    for fn in glob.glob(os.path.join(TEMPLATES, "*.html")):
        src = open(fn, encoding="utf-8").read()
        assert f'data-card="{dead}"' not in src, os.path.basename(fn)
        assert f"/api/{dead}'" not in src, os.path.basename(fn)


def test_every_dashboard_card_id_exists_in_the_template():
    """The mirror of the above: a card registered in the layout editor but not
    rendered is a row the user can reorder and never see."""
    import dashboard_layout
    src = open(os.path.join(TEMPLATES, "index.html"), encoding="utf-8").read()
    rendered = set(re.findall(r'data-card="([a-z0-9_]+)"', src))
    missing = sorted(set(dashboard_layout.CARD_IDS) - rendered)
    assert not missing, f"registered but never rendered: {missing}"
