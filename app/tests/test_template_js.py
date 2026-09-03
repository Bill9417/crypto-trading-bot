"""Inline <script> blocks in templates must be syntactically valid JavaScript.

A broken script does not 500 and does not warn on the server. The page renders,
the markup is fine, and the behaviour silently does not happen — the failure
shows up as an empty panel or a stuck placeholder, hours later, with nothing in
the log. Two shipped in one session:

  · a JS comment containing the literal text "<script>" put the HTML tokenizer
    into double-escaped state, so the block's own </script> stopped closing it
    and every later script on the page died (guarded separately in
    test_script_blocks.py);

  · '…show S1\\'s leaderboard…' — an over-escaped apostrophe that ended the
    string early. The funnel rendered zero cards and said nothing about why.

Node is used as the parser, so this is a real parse, not a regex. Skipped when
node is unavailable rather than pretending to pass.

WHAT IS STRIPPED: Jinja expressions inside script bodies ({{ … }} and {% … %})
are server-rendered before the browser sees them, so they are replaced with a
literal placeholder rather than being fed to the parser as syntax errors.
"""
import glob
import json
import os
import re
import shutil
import subprocess

import pytest

TEMPLATES = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates")
FILES = sorted(glob.glob(os.path.join(TEMPLATES, "*.html")))

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="node not available to parse JS")

BLOCK = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.S)


def _jinja_out(js):
    """Replace server-side template syntax with something parseable.

    {{ x }} becomes a literal, {% … %} a comment. Both are gone by the time a
    browser sees the file, so leaving them in would report syntax errors that
    cannot exist at runtime.
    """
    js = re.sub(r"\{\{.*?\}\}", "0", js, flags=re.S)
    js = re.sub(r"\{%.*?%\}", "", js, flags=re.S)
    return js


@pytest.mark.parametrize("path", FILES, ids=[os.path.basename(f) for f in FILES])
def test_inline_scripts_parse(path):
    src = open(path, encoding="utf-8").read()
    blocks = [_jinja_out(m.group(1)) for m in BLOCK.finditer(src)]
    blocks = [b for b in blocks if b.strip()]
    if not blocks:
        pytest.skip("no inline script")
    for i, js in enumerate(blocks):
        r = subprocess.run(
            [NODE, "--input-type=module", "--check"],
            input=js, capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            # node prints the offending line; keep it, it is the whole value
            msg = (r.stderr or "").strip().split("\n")
            head = "\n  ".join(msg[:8])
            pytest.fail(
                f"{os.path.basename(path)}: inline script #{i + 1} does not "
                f"parse — the page will render and silently do nothing.\n  {head}")


def test_the_parser_actually_rejects_bad_js():
    """A check that passes everything is not a check. This is the exact shape
    that shipped: an over-escaped apostrophe closing the string early."""
    bad = "var s = 'show S1\\\\'s leaderboard';"
    r = subprocess.run([NODE, "--input-type=module", "--check"],
                       input=bad, capture_output=True, text=True, timeout=60)
    assert r.returncode != 0, "node accepted syntax that broke a real page"
    good = "var s = 'show the S1 leaderboard';"
    r2 = subprocess.run([NODE, "--input-type=module", "--check"],
                        input=good, capture_output=True, text=True, timeout=60)
    assert r2.returncode == 0, r2.stderr
    assert json.dumps(good)          # keeps the import used
