"""🎨 Every --wolf-* token a template uses must actually be defined.

Written 2026-08-23 after four invented tokens shipped into /trades. An
undefined custom property is not an error: `color: var(--wolf-green)` makes
`color` inherit and `background: var(--wolf-panel)` makes the panel
transparent. The page still renders, so it reads as a design choice rather
than a typo — the same silent-failure shape as the CSS specificity traps this
repo has hit three times.
"""
import os
import re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSS = os.path.join(HERE, "static", "app.css")
TPL = os.path.join(HERE, "templates")


def _defined():
    with open(CSS, encoding="utf-8") as f:
        css = f.read()
    return set(re.findall(r"(--wolf-[a-z0-9-]+)\s*:", css))


def _used(path):
    """Only BARE uses. `var(--wolf-dim, #64748b)` names its own default, so an
    undefined token there is deliberate shorthand, not a hole."""
    with open(path, encoding="utf-8") as f:
        return set(re.findall(r"var\(\s*(--wolf-[a-z0-9-]+)\s*\)", f.read()))


def test_the_tokens_the_stylesheet_defines_are_not_empty():
    """A regex that silently matched nothing would make every test below
    pass against any template at all."""
    d = _defined()
    assert len(d) > 8, d
    assert "--wolf-text" in d and "--wolf-gold" in d


def test_a_bare_use_is_what_gets_flagged_not_a_fallback():
    """Guards the guard. A regex that also matched var(--x, #fff) flagged ten
    deliberate shorthands in index.html and would have been loosened away."""
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False,
                                     encoding="utf-8") as f:
        f.write("a{color:var(--wolf-nope)}b{color:var(--wolf-fine,#fff)}")
        path = f.name
    try:
        assert _used(path) == {"--wolf-nope"}
    finally:
        os.unlink(path)


def test_no_template_uses_a_token_that_was_never_defined():
    defined = _defined()
    missing = {}
    for name in sorted(os.listdir(TPL)):
        if not name.endswith(".html"):
            continue
        gap = _used(os.path.join(TPL, name)) - defined
        if gap:
            missing[name] = sorted(gap)
    assert not missing, f"undefined --wolf-* tokens: {missing}"


# ── the same hole, one prefix over ──────────────────────────────────────────
# The check above only ever looked at --wolf-*. Pages also declare PRIVATE
# tokens (--u-gold, --r-card, --d-muted, --t-blue …) and use them bare, and
# those fail in exactly the same silent way. It bit during the 2026-09-11
# palette pass: rewriting a :root dropped the trailing declarations on two
# multi-declaration lines, leaving --u-gold, --u-slate, --u-text, --u-short
# and --u-radius undefined. /universe still rendered — with an invalid
# background, invalid text colour and no radius — which is precisely the
# "reads as a design choice rather than a typo" shape this file exists for.

_ANY_DECL = re.compile(r"(--[a-z0-9-]+)\s*:")
_ANY_BARE = re.compile(r"var\(\s*(--[a-z0-9-]+)\s*\)")
# Set by JS at runtime or by an inline style="--x:…" on an element, so a
# stylesheet declaration is not where they come from.
_RUNTIME = {"--score", "--ring", "--tc", "--ec", "--pk-c", "--wv-c", "--w",
            "--bar", "--pct", "--c", "--h", "--sz", "--deg", "--col", "--fill",
            "--x", "--y", "--n", "--i", "--d", "--v", "--u", "--gap"}


def _page_defines(src):
    return set(_ANY_DECL.findall(src))


def test_no_template_uses_a_private_token_it_never_defines():
    css = open(CSS, encoding="utf-8").read()
    shared = _page_defines(css)
    bad = {}
    for name in sorted(os.listdir(TPL)):
        if not name.endswith(".html"):
            continue
        src = open(os.path.join(TPL, name), encoding="utf-8").read()
        # Partials are included INTO a page, so they legitimately read tokens
        # the including page defines.
        if name.startswith("_"):
            continue
        used = set(_ANY_BARE.findall(src))
        known = shared | _page_defines(src) | _RUNTIME
        # a partial this page includes may define more
        for inc in re.findall(r"include\s+'([^']+)'", src):
            ip = os.path.join(TPL, os.path.basename(inc))
            if os.path.exists(ip):
                known |= _page_defines(open(ip, encoding="utf-8").read())
        gap = sorted(t for t in used - known)
        if gap:
            bad[name] = gap
    assert not bad, (
        "tokens used bare but defined nowhere — every rule that reads one of "
        f"these is INVALID, not merely unstyled: {bad}")


# ── the nav reads in both languages ─────────────────────────────────────────
def test_every_sidebar_label_has_a_chinese_translation():
    """The sidebar is authored in English and translated by i18n.js's DICT.
    A page added without an entry keeps its English label in Chinese mode —
    which is how "Reality Check" and "Trade Log" sat untranslated in an
    otherwise fully Chinese sidebar.

    Proper nouns are exempt by name, not by guesswork: an exchange is called
    Binance in both languages.
    """
    proper = {"Binance", "Bybit"}
    with open(os.path.join(TPL, "_nav.html"), encoding="utf-8") as f:
        nav = f.read()
    with open(os.path.join(HERE, "static", "i18n.js"), encoding="utf-8") as f:
        js = f.read()
    src = js[js.index("var DICT = {"):js.index("var LANG_KEY")]
    keys = set(re.findall(r'"((?:[^"\\]|\\.)*)"\s*:', src))
    labels = re.findall(r'class="wsb-item[^"]*"[^>]*>.*?<span>([^<]+)</span>',
                        nav)
    assert len(labels) > 10, "the sidebar regex stopped matching"
    # A label already written in Chinese needs no EN→ZH entry.
    missing = [x for x in labels
               if x not in keys and x not in proper
               and not re.search(r"[一-鿿]", x)]
    assert not missing, f"sidebar labels with no Chinese: {missing}"


def test_no_page_invents_its_own_content_width():
    """app.css calls --page-max "ONE shared content width for every page + the
    nav". Four pages carried their own number and sat at a different width
    from the sidebar and from each other, which reads as a broken layout
    rather than as a choice. Media queries are exempt — those are breakpoints,
    not content widths.
    """
    bad = {}
    for name in sorted(os.listdir(TPL)):
        if not name.endswith(".html"):
            continue
        with open(os.path.join(TPL, name), encoding="utf-8") as f:
            src = f.read()
        for m in re.finditer(r"max-width:\s*(\d{3,4})px", src):
            line_start = src.rfind("\n", 0, m.start()) + 1
            line = src[line_start:src.find("\n", m.start())]
            if "@media" in line or "min-width" in line:
                continue
            if int(m.group(1)) >= 1000:      # a page container, not a card
                bad.setdefault(name, []).append(line.strip())
    assert not bad, f"pages with their own content width: {bad}"
