"""🎨 One palette, and it cannot quietly grow a seventh green.

MEASURED BEFORE THIS EXISTED (2026-09-11): 119 distinct hex colours in the CSS
across 28 files, and 238 distinct colours actually PAINTED across 17 pages ×
2 viewports. Six greens and five reds for two semantic roles — #4ade80,
#34d399, #16a34a, #86efac, #2ee88a, #22c55e and #f87171, #fca5a5, #dc2626,
#ff4d6d, #ef4444 — plus three greys for "muted", two whites for body text, two
blues, two golds, two card fills and twelve border-radius values.

The cause was structural rather than careless: fourteen pages declared a
private :root re-inventing the palette under a private prefix, so a value
chosen once could never reach the next page anyone built. The fix was to make
those prefixes ALIASES of app.css's tokens. This file stops the next page from
starting a new one.

WHAT IS DELIBERATELY ALLOWED, because a rule nobody can follow gets deleted:
  · an exchange's brand colour (Binance gold, Bybit orange) — not a theme choice
  · /tw, /us and _public_style.html — they never load app.css, so a var() there
    is an INVALID declaration, not an unstyled one. They mirror the palette by
    hand and tests/test_tw_page.py checks the mirror against app.css.
  · a fallback inside var(--token, #hex), which names its own default on
    purpose — but the hex must AGREE with the token it backs up.
"""
import os
import re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSS = os.path.join(HERE, "static", "app.css")
TPL = os.path.join(HERE, "templates")
JS = os.path.join(HERE, "static", "theme.js")

# These pages never load app.css. See the module docstring.
SELF_CONTAINED = {"tw.html", "us.html", "markets.html", "_public_style.html"}
# An exchange is that colour in every product that shows it.
BRAND = {"#f0b90b", "#f7a600"}


def _tokens():
    src = open(CSS, encoding="utf-8").read()
    root = src[src.index(":root {"):src.index("}", src.index(":root {"))]
    out = {}
    for name, val in re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", root):
        val = val.split("/*")[0].strip().lower()
        if val.startswith("#") and len(val) == 7:
            out[val] = name
    return out


def _css_only(src):
    """Template text with <script> blocks removed, so a JS colour map is not
    judged by a CSS rule."""
    return re.sub(r"<script.*?</script>", "", src, flags=re.S)


def test_the_token_table_is_not_empty():
    """A regex that silently matched nothing would make every test below pass
    against any stylesheet at all."""
    t = _tokens()
    assert len(t) >= 10, t
    assert t.get("#4ade80") == "--long" and t.get("#f87171") == "--short"


def test_no_template_repeats_a_colour_the_palette_already_names():
    """The whole point. A raw #4ade80 in a page is a seventh green waiting to
    happen — it cannot be changed from app.css, so the next restyle moves the
    site around it and leaves it behind."""
    tok = _tokens()
    bad = {}
    for name in sorted(os.listdir(TPL)):
        if not name.endswith(".html") or name in SELF_CONTAINED:
            continue
        src = _css_only(open(os.path.join(TPL, name), encoding="utf-8").read())
        # a fallback names its own default on purpose; checked separately below
        src = re.sub(r"var\(\s*--[a-z0-9-]+\s*,\s*#[0-9a-fA-F]{6}\s*\)", " ", src)
        # <meta name="theme-color"> paints the browser chrome and CANNOT take a
        # var() — it is read before any stylesheet. Exempt, and then checked
        # for agreement instead, below.
        src = re.sub(r"<meta[^>]*>", " ", src)
        hits = sorted({h.lower() for h in re.findall(r"#[0-9a-fA-F]{6}", src)
                       if h.lower() in tok})
        if hits:
            bad[name] = [f"{h} = var({tok[h]})" for h in hits]
    assert not bad, (
        "raw hex where the palette already has a name for that colour — use "
        f"the token so app.css stays the one place it can change: {bad}")


def test_a_fallback_never_disagrees_with_the_token_it_backs_up():
    """var(--long, #16a34a) is worse than either alone: it reads as deliberate
    and it renders the OLD colour on any browser that has not defined the
    token yet. Forty-one of these had drifted."""
    tok = {v: k for k, v in _tokens().items()}
    bad = {}
    for name in sorted(os.listdir(TPL)) + ["../static/app.css"]:
        path = os.path.join(TPL, name)
        if not os.path.exists(path) or (name.endswith(".html")
                                        and name in SELF_CONTAINED):
            continue
        if not (name.endswith(".html") or name.endswith(".css")):
            continue
        src = open(path, encoding="utf-8").read()
        for t, hexv in re.findall(
                r"var\(\s*(--[a-z0-9-]+)\s*,\s*(#[0-9a-fA-F]{6})\s*\)", src):
            want = tok.get(t)
            if want and hexv.lower() != want:
                bad.setdefault(name, []).append(f"var({t}, {hexv}) but {t} is {want}")
    assert not bad, f"fallbacks that disagree with their own token: {bad}"


def test_the_javascript_palette_reads_the_stylesheet_rather_than_copying_it():
    """160 semantic hex literals lived inside <script> blocks, and they are
    half the reason the site had six greens. theme.js resolves them from the
    CSS at load — a second list of hexes here would be the same drift wearing
    a different file extension."""
    src = open(JS, encoding="utf-8").read()
    assert "getComputedStyle" in src and "getPropertyValue" in src
    body = src[src.index("return {"):]
    for role, token in (("long:", "--long"), ("short:", "--short"),
                        ("muted:", "--wolf-muted"), ("gold:", "--wolf-gold")):
        line = [ln for ln in body.split("\n") if ln.strip().startswith(role)]
        assert line and token in line[0], f"{role} does not read {token}"


def test_brand_colours_are_listed_by_name_not_left_as_strays():
    """An exchange's own colour is not a theme choice, and a guard that cannot
    tell the two apart is one people switch off. Exempted deliberately, here,
    where the exemption is visible."""
    tok = _tokens()
    for b in BRAND:
        assert b not in tok, f"{b} is a brand colour and must not be a theme token"


def test_every_page_that_loads_the_stylesheet_also_loads_the_palette():
    """theme.js is what lets a chart use the same green as a number. A page
    that links one without the other is the seam the next drift comes through.

    Matched on the LINK, not on the word: three templates only mention app.css
    in a comment explaining why they deliberately do not load it, and a guard
    that cannot tell a comment from a stylesheet reports the opposite of the
    truth. This repo has shipped four tests that matched their own prose.
    """
    link = re.compile(r"<link[^>]+app\.css")
    missing = []
    for name in sorted(os.listdir(TPL)):
        if not name.endswith(".html") or name.startswith("_"):
            continue
        src = open(os.path.join(TPL, name), encoding="utf-8").read()
        if link.search(src) and "theme.js" not in src:
            missing.append(name)
    assert not missing, f"links app.css but not theme.js: {missing}"


def test_the_browser_chrome_colour_agrees_with_the_page_behind_it():
    """<meta name="theme-color"> is the one colour that cannot be a token —
    the browser reads it before any stylesheet — so it is the one most likely
    to be left behind by a restyle. On a phone it paints the address bar
    directly above the page, where a stale value shows as a seam."""
    ground = _tokens()
    want = [h for h, t in ground.items() if t in ("--wolf-slate", "--wolf-bg")]
    assert want, "the ground colour has no token"
    drift = {}
    for name in sorted(os.listdir(TPL)):
        if not name.endswith(".html"):
            continue
        src = open(os.path.join(TPL, name), encoding="utf-8").read()
        for m in re.findall(r'<meta[^>]+name="theme-color"[^>]+content="([^"]+)"', src):
            if m.lower() not in want:
                drift[name] = m
    assert not drift, (
        f"theme-color does not match the page ground {want}: {drift}")


# ── the seventh green ───────────────────────────────────────────────────────
# The test above catches "you wrote #4ade80 instead of var(--long)". It does
# NOT catch the thing that actually produced six greens: someone reaching for
# #22c55e because it was in their clipboard. Nothing there matches a token
# exactly, so nothing complains, and a year later the site has six of them.
#
# THIS IS A RATCHET, not a target — the same shape as the i18n budget, and for
# the same reason. These are the counts measured on 2026-09-11 AFTER the
# obvious drift was converged; every one of them should go to zero. Lowering a
# number here when you fix a page is the point. Raising one is the thing this
# file exists to make you argue for.
BUDGET = {
    "account.html": 1, "bybit.html": 1, "coin.html": 10, "copy.html": 1,
    "desk.html": 1, "flow.html": 4, "funnel.html": 1, "health.html": 3,
    "index.html": 21, "login.html": 1, "market.html": 1, "performance.html": 7,
    "reality.html": 2, "register.html": 1, "strategies.html": 1,
    "strategy2.html": 0,
}
NEAR = 70          # RGB distance below which a raw hex is almost certainly
                   # meant to be the token it sits next to


def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _dist(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b, strict=True)) ** 0.5


def _near_duplicates(name):
    tok = list(_tokens())
    src = _css_only(open(os.path.join(TPL, name), encoding="utf-8").read())
    src = re.sub(r"var\([^)]*\)|<meta[^>]*>", " ", src)
    out = set()
    for h in {x.lower() for x in re.findall(r"#[0-9a-fA-F]{6}", src)}:
        if h in BRAND:
            continue
        if min(_dist(_rgb(h), _rgb(t)) for t in tok) < NEAR:
            out.add(h)
    return out


def test_no_page_invents_a_colour_the_palette_nearly_already_has():
    over, under = {}, {}
    for name in sorted(os.listdir(TPL)):
        if not name.endswith(".html") or name in SELF_CONTAINED:
            continue
        n = len(_near_duplicates(name))
        budget = BUDGET.get(name, 0)
        if n > budget:
            over[name] = f"{n} > {budget}"
        elif n < budget:
            under[name] = f"{n} < {budget} — lower the budget"
    assert not over, (
        "these pages gained a colour that is within "
        f"{NEAR} of one the palette already names: {over}")
    # Going DOWN is the point, and a budget left high after a fix is how a
    # ratchet quietly stops ratcheting.
    assert not under, f"budgets are now too generous: {under}"
