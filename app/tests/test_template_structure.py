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


def test_page_max_is_only_used_where_it_is_defined():
    """`max-width: var(--page-max)` where the variable is undefined is not
    merely unset — the whole declaration is INVALID, so the element gets
    `max-width: none` and stretches to the viewport.

    /markets is public and deliberately skips app.css, where the token used to
    be defined only: on a 2000px monitor the board ran edge to edge with a line
    length nobody can read. /tw and /us escaped only because their 620px came
    from the shared public stylesheet rather than from an override.

    The rule is NOT "load app.css" — the public pages have their own sheet that
    defines the same token now. The rule is that wherever the variable is USED,
    something in that page's chain DEFINES it.
    """
    def defines(src):
        return "--page-max:" in src

    def loads_app_css(src):
        return "static/app.css" in src

    bad = []
    for path in FILES:
        src = open(path, encoding="utf-8").read()
        # Strip CSS/HTML comments FIRST. A previous version matched the prose
        # in markets.html explaining why it stopped using the variable, and
        # reported the file it had just been fixed in — a test failing on its
        # own documentation.
        code = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
        code = re.sub(r"<!--.*?-->", "", code, flags=re.S)
        if "var(--page-max)" not in code:
            continue
        ok = defines(code) or loads_app_css(code)
        if not ok:
            for inc in re.findall(r"{%\s*include\s+'([^']+)'", src):
                p2 = os.path.join(TEMPLATES, os.path.basename(inc))
                if not os.path.exists(p2):
                    continue
                isrc = open(p2, encoding="utf-8").read()
                if defines(isrc) or loads_app_css(isrc):
                    ok = True
                    break
        if not ok:
            bad.append(os.path.basename(path))
    assert not bad, (
        f"{bad} use var(--page-max) but nothing in their chain defines it — "
        "the declaration is invalid and the element gets no cap at all")
