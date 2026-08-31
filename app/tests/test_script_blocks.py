"""No template may write a literal `<script` inside a script block.

This one is nasty because nothing reports it. Inside a script element the HTML
tokenizer has a "double escaped" state: once it has seen `<!--` it treats a
following `<script` as an opening tag, and from then on the block's own
`</script>` does NOT close it. Everything after — more script blocks, markup,
the rest of the page's behaviour — is swallowed as script text.

What that looked like in practice: a JS comment reading

    // several independent <script> blocks. The header prints ...

left the page rendering raw JavaScript source as visible text, killed every
later script on the page, and produced ZERO console errors. It surfaced only
as an i18n measurement jumping from 120 untranslated strings to 458, because
the translator was one of the scripts that never ran.

Write "script blocks" in prose, or split the tag as `<` + `script`.
"""
import glob
import os
import re

import pytest

TEMPLATES = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates")
FILES = sorted(glob.glob(os.path.join(TEMPLATES, "*.html")))

SCRIPT_BLOCK = re.compile(r"<script\b[^>]*>(.*?)</script>", re.S)
# a literal opening script tag written INSIDE script text
INNER = re.compile(r"<script\b|<!--")


@pytest.mark.parametrize("path", FILES, ids=[os.path.basename(f) for f in FILES])
def test_no_literal_script_tag_inside_a_script_block(path):
    src = open(path, encoding="utf-8").read()
    offenders = []
    for m in SCRIPT_BLOCK.finditer(src):
        body = m.group(1)
        for hit in INNER.finditer(body):
            line = src.count("\n", 0, m.start(1) + hit.start()) + 1
            frag = body[max(0, hit.start() - 40):hit.start() + 40].strip()
            offenders.append(f"line {line}: …{frag}…")
    assert not offenders, (
        f"{os.path.basename(path)}: a literal '<script' or '<!--' inside a "
        "script block can put the HTML tokenizer into double-escaped state, "
        "where </script> no longer closes the block and every later script on "
        "the page silently stops running.\n  " + "\n  ".join(offenders[:6]))


def test_the_scan_would_actually_catch_it():
    """A regex that never matches would pass every case above."""
    sample = "<head></head><body><script>\n// see <script> blocks\n</script></body>"
    body = SCRIPT_BLOCK.search(sample).group(1)
    assert INNER.search(body), "the detector does not detect the bug it exists for"
