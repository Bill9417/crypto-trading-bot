"""🌐 /trades is written in both languages, in the page itself.

The shared ZH→EN phrase table matches whole text nodes. Every sentence on this
page is built around a live number, so covering it there would mean registering
fragments like " 筆訊號（" — and short Chinese fragments are exactly what
corrupted longer words (新多進場 → "新longEntry") the last time. So this page
asks window.wolfLang() and writes its own copy.

The risk that creates is a one-sided string: a t() call with only Chinese in
it, which then survives into English mode looking deliberate. These tests hunt
for exactly that.
"""
import os
import re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(HERE, "templates", "trades.html")
CJK = re.compile(r"[一-鿿]")


def _body():
    """Just the <script>, so a CSS comment in Chinese is not a finding."""
    with open(PAGE, encoding="utf-8") as f:
        html = f.read()
    return html[html.index("<script>"):]


def test_the_page_reads_the_active_language():
    assert "window.wolfLang" in _body()


def test_i18n_exposes_the_language_it_is_asked_for():
    """The page's whole bilingual mechanism is one call. If i18n.js stops
    exporting it, `EN` silently pins to English and the Chinese half of every
    string on the page becomes unreachable."""
    with open(os.path.join(HERE, "static", "i18n.js"), encoding="utf-8") as f:
        assert re.search(r"window\.wolfLang\s*=", f.read())


def test_every_chinese_line_in_the_page_script_sits_inside_a_t_call():
    """A Chinese literal outside the copy table has no English counterpart and
    will render as Chinese in English mode."""
    body = _body()
    # Blank out the copy table, which is where Chinese is supposed to live.
    start = body.index("var T = {")
    depth, i = 0, start + len("var T = ") - 1
    while i < len(body):
        if body[i] == "{":
            depth += 1
        elif body[i] == "}":
            depth -= 1
            if depth == 0:
                break
        i += 1
    rest = body[:start] + body[i:]
    stray = []
    for line in rest.splitlines():
        code = line.split("//")[0]
        if CJK.search(code):
            stray.append(line.strip())
    assert not stray, f"Chinese outside the copy table: {stray}"


def test_no_entry_in_the_copy_table_is_one_sided():
    """t('中文') with no English argument returns undefined in English mode —
    the page would print the word "undefined" and look like a data bug."""
    body = _body()
    calls = re.findall(r"\bt\(", body)
    assert len(calls) > 20, "the copy table shrank — is it still there?"
    # every t( must be followed, before its closing paren, by a second argument
    one_sided = []
    for m in re.finditer(r"\bt\(", body):
        j, depth, args, buf = m.end(), 1, [], ""
        while j < len(body) and depth:
            ch = body[j]
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
                if not depth:
                    break
            elif ch == "," and depth == 1:
                args.append(buf)
                buf = ""
                j += 1
                continue
            buf += ch
            j += 1
        args.append(buf)
        if len(args) < 2 or not args[1].strip():
            one_sided.append(body[m.start():m.start() + 60])
    assert not one_sided, one_sided


def test_the_api_ships_english_for_every_variant():
    """The card titles come from the server, not the page. A variant added
    without label_en/desc_en renders Chinese inside an English page."""
    import trade_log as L
    for name, v in L.VARIANTS.items():
        assert v.get("label_en") and v.get("desc_en"), name
        assert not CJK.search(v["label_en"] + v["desc_en"]), name


def test_the_factor_cuts_ship_english_too():
    import trade_log as L
    rows = [{"key": "A", "source": "flip", "segment": "blue", "stop_pct": 2.0,
             "outcome": "tp", "r": 2.0, "r_gross": 2.0, "cost_r": 0.0,
             "fired_ts": 1, "exit_ts": 2}]
    f = L.factors(rows)
    for c in f["overhead"] + f["stop"]:
        assert c["label_en"] and not CJK.search(c["label_en"]), c
        if c["hint"]:
            assert c["hint_en"] and not CJK.search(c["hint_en"]), c
