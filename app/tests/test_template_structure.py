"""Templates must have balanced <div> tags.

An extra </div> does not break a page — the browser's parser silently drops it
and carries on, so nothing errors, nothing logs, and the page still renders.
What changes is WHERE the rest of the document sits.

On /strategies a duplicated </div> closed .wrap three hundred lines early, so
every strategy panel rendered as a SIBLING of the wrapper instead of a child.
The header, the lineup table and the tabs sat inside .wrap's 20px padding at
1172px; the seven panels below them sat outside it at 1212px. Reported as "why
is the information down below so wide" — which is exactly what it looked like,
and nothing else about the page was wrong.

Balance is checkable, and one stray tag is the whole failure, so it is checked.

WHAT IS STRIPPED FIRST: <script> bodies (they build markup as strings, and a
'</div>' inside a JS string is not a tag) and comments. Every template in the
repo balances to zero after that, so this has no baseline to grandfather.
"""
import glob
import os
import re

import pytest

TEMPLATES = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates")
FILES = sorted(glob.glob(os.path.join(TEMPLATES, "*.html")))

# Tags worth balancing: block containers whose mis-nesting silently moves
# content. Void and self-closing elements are not in this list on purpose.
TAGS = ("div", "section")


def _body(src):
    """The rendered structure only — no scripts, no comments."""
    if "<body" in src:
        src = src[src.index("<body"):]
    src = re.sub(r"<script\b.*?</script>", "", src, flags=re.S)
    src = re.sub(r"<style\b.*?</style>", "", src, flags=re.S)
    return re.sub(r"<!--.*?-->", "", src, flags=re.S)


@pytest.mark.parametrize("path", FILES, ids=[os.path.basename(f) for f in FILES])
@pytest.mark.parametrize("tag", TAGS)
def test_block_tags_balance(path, tag):
    src = open(path, encoding="utf-8").read()
    if "<body" not in src:
        pytest.skip("partial, not a document")
    body = _body(src)
    opens = len(re.findall(rf"<{tag}\b", body))
    closes = len(re.findall(rf"</{tag}>", body))
    assert opens == closes, (
        f"{os.path.basename(path)}: {opens} <{tag}> vs {closes} </{tag}> "
        f"({closes - opens:+d}). An extra close tag is dropped by the browser "
        "and silently moves everything after it out of its container.")


def test_the_scan_is_not_vacuous():
    """A regex that matched nothing would pass every case above."""
    idx = os.path.join(TEMPLATES, "index.html")
    body = _body(open(idx, encoding="utf-8").read())
    assert len(re.findall(r"<div\b", body)) > 100


def test_strategy_panels_live_inside_the_page_wrapper():
    """The specific regression: panels must be INSIDE .wrap, or they render at
    the wrapper's border width instead of its content width and every card
    below the tabs is 40px wider than everything above them."""
    src = open(os.path.join(TEMPLATES, "strategies.html"), encoding="utf-8").read()
    body = _body(src)
    # from the "<div" that OWNS the class, not from the attribute — slicing at
    # the attribute drops that opening tag and reports a depth one too low.
    wrap = body.rindex("<div", 0, body.index('class="wrap"'))
    first_panel = body.index('class="panel')
    between = body[wrap:first_panel]
    depth = len(re.findall(r"<div\b", between)) - len(re.findall(r"</div>", between))
    assert depth >= 1, (
        "the first strategy panel is not inside .wrap — a stray </div> above "
        "it closed the wrapper early")
