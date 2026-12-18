"""🐺 Lobo, the mascot.

A mascot on a site whose pitch is "we publish the losing trades" has rules a
mascot elsewhere would not:

  · it is never a signal. Its face mirrors chips the page already shows, and
    its tips are the site's own principles — no coin, no direction, no promise;
  · it brings no colours of its own, so the palette stays in app.css;
  · it does not move while idle beyond a blink, and reduced motion stops it;
  · the dead-link page it lives on never prints why something broke.
"""
import os
import re
import shutil

import pytest

import app as APP

APP_DIR = os.path.dirname(os.path.abspath(APP.__file__))


def _read(rel):
    with open(os.path.join(APP_DIR, rel), encoding="utf-8") as f:
        return f.read()


JS = "static/mascot.js"


# ── no colours of its own ────────────────────────────────────────────────────
def test_the_drawing_brings_no_colour_of_its_own():
    """Every fill is a class that app.css resolves from the palette tokens."""
    js = _read(JS)
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b", js), "a raw hex colour in mascot.js"
    assert not re.search(r"\b(fill|stroke)=\"(?!none)", js), \
        "a presentation colour attribute bypasses the stylesheet"


def test_the_pup_colours_derive_from_the_palette():
    css = _read("static/app.css")
    block = css[css.index(".lobo {"):]
    block = block[:block.index("}")]
    for var in re.findall(r"(--pup-[a-z-]+)\s*:\s*([^;]+);", block):
        assert "var(--wolf-" in var[1], f"{var[0]} is not derived from a palette token"
        assert "#" not in var[1], f"{var[0]} carries a raw hex"


# ── every mood is drawable ───────────────────────────────────────────────────
def test_every_mood_has_a_style_that_shows_it():
    js, css = _read(JS), _read("static/app.css")
    moods = re.search(r"var MOODS = \[([^\]]+)\]", js).group(1)
    for m in re.findall(r"'([a-z]+)'", moods):
        assert f'.lobo.m-{m} [data-show~="{m}"]' in css, f"mood {m} can never be shown"
        # a face needs a mouth in every mood
        mouths = [s for s in re.findall(r'data-show="([^"]+)"', js) if m in s.split()]
        assert mouths, f"mood {m} shows nothing of its own"


# ── never a signal ───────────────────────────────────────────────────────────
def test_the_tips_never_name_a_coin_or_a_direction():
    js = _read(JS)
    tips = js[js.index("function tips()"):]
    tips = tips[:tips.index("];")]
    for word in ("BTC", "ETH", "SOL", "USDT", "做多", "做空", "買進", "賣出",
                 " buy", " sell", "moon", "pump", "guarantee", "保證"):
        assert word not in tips, f"a tip says {word!r} — the mascot is not a signal"
    assert "not financial advice" in tips


def test_the_nav_buddy_only_mirrors_the_chips():
    """His mood comes from the regime and session painters, nowhere else —
    the nav must not fetch anything on his behalf."""
    nav = _read("templates/_nav.html")
    s = nav.index("Lobo, the footer buddy")
    e = nav.index("Keep the BTC-regime chip in sync")
    buddy = nav[s:e]
    assert "fetch(" not in buddy
    assert "addEventListener('wolf:regime'" in buddy
    assert "addEventListener('wolf:session'" in buddy
    assert "new CustomEvent('wolf:regime'" in nav[e:]
    assert "new CustomEvent('wolf:session'" in nav[e:]
    # the listener must exist before the first paint fires
    assert s < nav.index("new CustomEvent('wolf:regime'")
    assert "He is not a signal" in nav


def test_the_nav_loads_the_mascot_before_mounting_it():
    nav = _read("templates/_nav.html")
    tag = nav.index("filename='mascot.js'")
    assert tag < nav.index("Lobo.mount(host"), "mounted before the script that defines it"
    assert not re.search(r"<script defer[^>]*mascot\.js", nav), \
        "deferred: the inline mount below would run before Lobo exists"


# ── motion ───────────────────────────────────────────────────────────────────
def test_reduced_motion_stops_the_pup():
    js, css = _read(JS), _read("static/app.css")
    assert "prefers-reduced-motion: reduce" in js
    assert "if (!REDUCED && !opts.still)" in js, "the idle blink ignores reduced motion"
    assert re.search(r"@media \(prefers-reduced-motion: reduce\) \{\s*\.lobo \*, \.lobo "
                     r"\.lobo-svg \{ animation: none !important; transition: none !important; \}",
                     css), "the pup keeps animating under reduced motion"


def test_the_idle_blink_skips_a_hidden_tab():
    js = _read(JS)
    assert "if (!document.hidden) api.blink();" in js
    assert "if (!host.isConnected) return;" in js, "a removed pup keeps its timer forever"


# ── pages ────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("tpl", ["login.html", "welcome.html", "lost.html"])
def test_each_public_page_that_shows_him_loads_him(tpl):
    assert "/static/mascot.js?v={{ asset_ver }}" in _read("templates/" + tpl)


def test_the_login_pup_never_reads_the_password():
    h = _read("templates/login.html")
    s = h.index("Lobo at the door")
    js = h[s:h.index("</script>", s)]
    assert "p.value" not in js and "password.value" not in js
    assert "localStorage" not in js and "fetch(" not in js


def test_the_welcome_sentence_stands_without_javascript():
    c = APP.app.test_client()
    h = c.get("/welcome").get_data(as_text=True)
    assert 'data-lobo="happy"' in h
    assert "我不報明牌" in h


# ── the lost page ────────────────────────────────────────────────────────────
def test_a_dead_link_in_a_browser_gets_lobo_and_a_way_home():
    c = APP.app.test_client()
    r = c.get("/no-such-page-here", headers={"Accept": "text/html"})
    assert r.status_code == 404
    h = r.get_data(as_text=True)
    assert "Lobo lost the scent" in h and 'href="/"' in h


def test_api_and_assets_keep_their_plain_404():
    c = APP.app.test_client()
    for path in ("/api/no-such-endpoint", "/static/no-such-file.js"):
        r = c.get(path, headers={"Accept": "text/html"})
        assert r.status_code == 404
        assert "Lobo" not in r.get_data(as_text=True), f"{path} got the page"
    r = c.get("/no-such-page-here", headers={"Accept": "application/json"})
    assert r.status_code == 404 and "Lobo" not in r.get_data(as_text=True)


def test_the_500_page_never_names_the_exception():
    h = _read("templates/lost.html")
    for leak in ("error", "exception", "traceback", "request.", "config"):
        assert "{{ " + leak not in h and "{{" + leak not in h
    with APP.app.test_request_context("/x", headers={"Accept": "text/html"}):
        body, code = APP.internal_error(RuntimeError("secret detail"))
    assert code == 500
    assert "secret detail" not in body and "Something broke on our side" in body


# ── in a browser ─────────────────────────────────────────────────────────────
@pytest.mark.skipif(shutil.which("node") is None, reason="browser tests need a JS runtime")
def test_each_mood_draws_one_face():
    """Measured, not read: in each mood exactly one mouth is on screen and
    the eyes are either open, arcs or covered — never two sets at once."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as exc:  # noqa: BLE001 — no browser on this machine
            pytest.skip(f"no chromium: {str(exc)[:60]}")
        pg = b.new_page()
        pg.set_content('<!DOCTYPE html><html lang="en"><body></body></html>')
        pg.add_style_tag(path=os.path.join(APP_DIR, "static/app.css"))
        pg.add_script_tag(path=os.path.join(APP_DIR, JS))
        out = pg.evaluate("""() => Lobo.MOODS.map(m => {
            const h = document.createElement('span'); document.body.appendChild(h);
            Lobo.mount(h, {mood: m, still: true});
            const vis = sel => [...h.querySelectorAll(sel)].filter(e => {
                const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; }).length;
            const mouths = vis('.s-mouth') + vis('[data-show="happy"] > .f-tongue')
                         + vis('ellipse.f-ink[data-show="howl"]');
            return [m, mouths, vis('.lb-eo'), vis('.lb-pawsup')];
        })""")
        b.close()
    for m, mouths, open_eyes, paws in out:
        assert mouths == 1, f"{m}: {mouths} mouths"
        assert open_eyes <= 2, f"{m}: {open_eyes} open eyes"
        if m == "shy":
            assert paws == 1 and open_eyes == 0, "shy must cover its eyes"
