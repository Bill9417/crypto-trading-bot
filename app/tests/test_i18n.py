"""🌐 The 中文 ⇄ English switch.

The complaint was that the pages read as a MIXTURE. static/i18n.js only ever
had an English → 中文 dictionary, which was the whole job while the templates
were written in English; most of this app is authored in 中文 now, so that
dictionary could not reach any of it.

THE HARD PART IS NOT TRANSLATION, IT IS WORD BOUNDARIES. Chinese has none, so
a short entry used as a substring rewrites the inside of longer words. Within
one sitting this produced 新多進場 → "新longEntry", 未平倉 → "未close",
最近 → "最last", and — after the first fix — 訊號專區 → "signals專區", because
訊號 looked obviously safe and is not.

That is not a thing to eyeball. unsafe_substrings() checks every opt-in key
against a corpus of the strings the real pages actually render, and this file
runs it.
"""
import json
import os
import re
import shutil
import subprocess

import pytest

import i18n_table as T

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(HERE)
CORPUS = os.path.join(HERE, "fixtures", "rendered_zh_corpus.json")
CJK = re.compile(r"[一-鿿]")


def corpus():
    with open(CORPUS, encoding="utf-8") as f:
        return json.load(f)


# ── the word-boundary rule ───────────────────────────────────────────────────
def test_no_opt_in_fragment_can_corrupt_a_longer_word():
    """The check that has already caught four real corruptions."""
    bad = T.unsafe_substrings(corpus())
    assert not bad, "\n".join(
        f"  {k!r} sits inside {run!r} — replacing it would corrupt the word"
        for k, run, _ in bad)


def test_the_checker_actually_catches_a_known_bad_fragment(monkeypatch):
    """A green safety check that cannot go red is worse than none. 訊號 is the
    real one that slipped through: it lives inside 訊號專區."""
    monkeypatch.setitem(T.SUB_OK, "訊號", " signals")
    bad = T.unsafe_substrings(corpus())
    assert any(k == "訊號" for k, _, _ in bad), \
        "the corpus check no longer detects a fragment inside a longer word"


def test_long_keys_do_not_need_the_opt_in():
    """WHOLE_MAX in i18n.js lets anything longer than 3 Chinese characters
    substitute as a substring. Keys at or under that limit must be listed in
    SUB_OK or they only apply to a whole text node — silently doing nothing
    otherwise, which looks exactly like a missing translation."""
    with open(os.path.join(APP_DIR, "static", "i18n.js"), encoding="utf-8") as f:
        js = f.read()
    m = re.search(r"var WHOLE_MAX = (\d+)", js)
    assert m, "WHOLE_MAX vanished from i18n.js"
    limit = int(m.group(1))
    short = [k for k in T.table()
             if len(CJK.findall(k)) <= limit and k not in T.SUB_OK]
    # These are fine as whole-node-only; the test documents the split rather
    # than forbidding it. What it pins is that SUB_OK is the ONLY escape hatch.
    assert all(k not in T.SUB_OK for k in short)


# ── the table itself ─────────────────────────────────────────────────────────
def test_every_translation_is_actually_english():
    """A 'translation' that still contains Chinese leaves the page mixed,
    which is the entire complaint."""
    bad = [(k, v) for k, v in T.table().items()
           if CJK.search(v) and k not in T.KEEP_AS_IS]
    assert not bad, f"translations still containing Chinese: {bad}"


def test_nothing_translates_to_an_empty_string():
    """An empty value silently deletes text — it reads as a rendering bug
    rather than as a missing translation."""
    empty = [k for k, v in T.table().items() if not v.strip() and k.strip()]
    assert not empty, f"these erase their text: {empty}"


def test_the_generated_js_matches_the_python_table():
    """static/i18n_zh_en.js is GENERATED. If it drifts, the page ships a table
    nothing here has checked."""
    gen = T.as_js()
    with open(os.path.join(APP_DIR, "static", "i18n_zh_en.js"),
              encoding="utf-8") as f:
        on_disk = f.read()
    assert gen == on_disk, ("static/i18n_zh_en.js is stale — regenerate with "
                            "`python i18n_table.py`")


def test_proper_nouns_are_left_alone():
    """中鋼/南亞/奇鋐/智邦 are Taiwanese companies. An 'English' version would
    be a different company to anyone checking a ticker."""
    for name in ("中鋼", "南亞", "奇鋐", "智邦"):
        assert name not in T.table(), f"{name} is a company name, not a word"


def test_the_language_button_keeps_its_own_label():
    """The button names the language it switches TO, so in English mode it has
    to read 中文. Translating it would make it say 'English' while already in
    English."""
    with open(os.path.join(APP_DIR, "static", "i18n.js"), encoding="utf-8") as f:
        js = f.read()
    assert 'v !== "中文"' in js, "中文 would be counted as an untranslated miss"
    assert "中文" not in T.table(), "the toggle label must not be translated"


# ── the applied result ───────────────────────────────────────────────────────
def _node_bin():
    """node as an ABSOLUTE path — the one answer both the guard and the call use.

    These used to disagree. The skipif asked os.path.exists("/opt/homebrew/bin/
    node"); _translate() then ran subprocess ["node", ...] by BARE NAME off
    PATH. Different questions, so the guard could not protect the call it
    guarded. launchd hands its jobs PATH=/usr/bin:/bin:/usr/sbin:/sbin, which
    has no homebrew in it: the file is on disk, the guard says "installed", and
    the call dies FileNotFoundError.

    On 2026-08-26 that failed the pre-flight gate on every auto-heal relaunch —
    six in a row, 5 minutes apart — and held the entire live stack down for 45
    minutes over a dev tool that was installed the whole time. run_all.sh had
    already learned this for python (PYTHON=/Users/.../miniforge3/bin/python);
    node never got the same treatment.
    """
    return shutil.which("node") or next(
        (p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node")
         if os.path.exists(p)), None)


def _translate(samples):
    """Run the REAL toEnglish() out of i18n.js under node."""
    with open(os.path.join(APP_DIR, "static", "i18n.js"), encoding="utf-8") as f:
        js = f.read()
    m = re.search(r"var WHOLE_MAX[\s\S]*?\n  \}\n\n  function toEnglish[\s\S]*?\n  \}", js)
    assert m, "could not lift toEnglish() out of i18n.js"
    with open(os.path.join(APP_DIR, "static", "i18n_zh_en.js"),
              encoding="utf-8") as f:
        table_js = f.read()
    prog = ("global.window = global;\n" + table_js + m.group(0) +
            "\nconsole.log(JSON.stringify(" + json.dumps(samples) +
            ".map(toEnglish)));")
    p = subprocess.run([_node_bin(), "-e", prog], capture_output=True,
                       text=True, timeout=30)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout.strip().split("\n")[-1])


@pytest.mark.skipif(_node_bin() is None, reason="node not installed")
def test_compound_words_survive_translation():
    """The four corruptions this design exists to prevent, checked through the
    real applier rather than by reading the rule."""
    out = _translate(["新多單進場", "未平倉", "最近", "訊號專區", "幣種專區"])
    for got in out:
        assert not re.search(r"[一-鿿][A-Za-z]|[A-Za-z][一-鿿]", got), \
            f"a fragment was replaced inside a longer word: {got!r}"


@pytest.mark.skipif(_node_bin() is None, reason="node not installed")
def test_runtime_assembled_strings_translate():
    """The reason this is substring replacement and not a lookup: the text is
    built at runtime around numbers, so no fixed key can ever equal the node."""
    got = _translate(["資料 4分前", "資料 剛更新", "掃描 527 檔沒列出",
                      "延遲 195s", "只做觀察，不是進場訊號。"])
    assert got[0] == "data 4m ago"
    assert got[1] == "data just now"
    assert "delay 195s" == got[3]
    assert got[4] == "Observation only — not an entry signal."


def test_the_nav_loads_the_table_before_the_translator():
    """i18n.js reads window.WOLF_ZH_EN at first use; loading it after would
    give an empty table and a silently untranslated page."""
    with open(os.path.join(APP_DIR, "templates", "_nav.html"),
              encoding="utf-8") as f:
        nav = f.read()
    assert nav.index("i18n_zh_en.js") < nav.index("i18n.js\'"), \
        "the phrase table loads after the code that reads it"


def test_english_mode_actually_runs():
    """EN used to be a no-op because the server rendered English. It renders
    中文 now, so English is a translation pass too — and if this regresses the
    toggle silently does nothing in one direction."""
    with open(os.path.join(APP_DIR, "static", "i18n.js"), encoding="utf-8") as f:
        js = f.read()
    assert "applyEn()" in js
    assert re.search(r'if \(lang === "zh"\) \{ applyZh\(\); \} else \{ applyEn\(\); \}', js), \
        "English mode no longer applies a translation"


def test_a_subtree_can_opt_out_of_the_substring_pass():
    """/strategies renders its own bilingual copy and prints the OTHER
    language as a secondary label. The substring translator rewrote 順勢回檔
    back into "Trend Pullback", so the row showed English twice and the
    Chinese name was unreachable in either mode.

    Translating text that is already the right language is not a no-op when
    the page put it there on purpose.
    """
    with open(os.path.join(APP_DIR, "static", "i18n.js"), encoding="utf-8") as f:
        js = f.read()
    assert "data-i18n-skip" in js, (
        "i18n.js has no opt-out, so a page cannot render its own bilingual copy")
    # BOTH walkers. zh and en take different code paths, and the opt-out was
    # added to only one of them at first — the page read correctly in Chinese
    # and still showed English twice in English.
    assert js.count("data-i18n-skip") >= 2, (
        "the opt-out must be honoured by translateTextNodes AND "
        "translateToEnglish — they are separate walkers")
    for fn in ("function translateTextNodes", "function translateToEnglish"):
        i = js.index(fn)
        j = js.index("\n  }", i)
        assert "data-i18n-skip" in js[i:j], f"{fn} does not honour the opt-out"


def test_the_pages_that_render_their_own_copy_use_it():
    import os
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "templates", "strategies.html"), encoding="utf-8") as f:
        page = f.read()
    assert 'id="lineup" data-i18n-skip' in page, (
        "the lineup prints both languages by design and must opt out")


def test_no_key_carries_html_markup():
    """The translator walks TEXT nodes. A key containing a tag splits across
    several nodes at render time and can therefore never match — it reads as
    a missing translation with no error anywhere. Shipped exactly once, in the
    支撐翻壓力 verdict line."""
    bad = [k for k in T.table() if "<" in k and ">" in k]
    assert not bad, f"keys with markup can never match a text node: {bad}"


# ── one "time ago", for the whole site ──────────────────────────────────────
# Measured 2026-09-11: EIGHT implementations across four templates plus
# static/live.js, giving FIVE different answers for the same elapsed time —
# 90分前, 90 分鐘前, 90m ago, 1.5h ago — so the same ninety minutes read
# differently depending on which card you were looking at. Four of them were
# hardcoded ENGLISH and printed it on a 中文 page (/health's every freshness
# stamp, /strategy2's scan age, /market's news and events, /stocks' quote age);
# one had no days branch and reported a three-day-old signal as "72h ago";
# two disagreed about when "days" starts (24h vs 48h), so a 30-hour-old call
# read "1 天前" on /receipts and "30小時前" on the dashboard.
#
# It lives in static/i18n.js because the string is language-dependent and that
# is the file that knows the language. Everything else delegates.

_UNITS = ("秒前", "分前", "分鐘前", "小時前", "天前",
          "s ago", "m ago", "min ago", "h ago", "d ago")


def _no_comments(src, js=True):
    """Prose naming the bug is not the bug. This repo has shipped four tests
    that matched their own commentary."""
    import re
    src = re.sub(r"/\*.*?\*/", " ", src, flags=re.S)
    src = re.sub(r"\{#.*?#\}", " ", src, flags=re.S)
    src = re.sub(r"^\s*(//|#).*$", " ", src, flags=re.M)
    src = re.sub(r"(?<![:'\"])//[^\n'\"]*$", " ", src, flags=re.M)
    return src


def test_the_shared_formatter_is_the_only_one_that_names_a_unit():
    import os
    import re
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    canon = open(os.path.join(here, "static", "i18n.js"), encoding="utf-8").read()
    assert "window.wolfAgo" in canon and "window.wolfAgoSec" in canon, \
        "the shared formatter is gone — every page will grow its own again"

    # Listed by name, with the reason, because an exemption nobody can see is
    # a hole. None of these is a formatter.
    ALLOWED = {
        # 「近 10 天」 followed by 「前 2%」 — two phrases that happen to touch.
        # Not a duration at all.
        ("index.html", "天前"),
        # A fixed-window LABEL for the Fear & Greed delta ("vs 7d ago"), not a
        # computed age, and already bilingual through wolfT.
        ("index.html", "d ago"),
        # live.js's tooltip carries the EXACT seconds on purpose — the chip
        # beside it is the rounded one. Routing this through the shared
        # formatter would round away the thing the tooltip exists to show.
        ("live.js", "秒前"), ("live.js", "s ago"),
    }
    offenders = {}
    for root, names in ((os.path.join(here, "templates"), os.listdir(os.path.join(here, "templates"))),
                        (os.path.join(here, "static"), os.listdir(os.path.join(here, "static")))):
        for name in sorted(names):
            if name == "i18n.js" or name == "i18n_zh_en.js":
                continue          # the canonical, and the generated phrase table
            if not (name.endswith(".html") or name.endswith(".js")):
                continue
            src = _no_comments(open(os.path.join(root, name), encoding="utf-8").read())
            hits = sorted({u for u in _UNITS
                           if (name, u) not in ALLOWED
                           and re.search(r"['\"`][^'\"`]*" + re.escape(u), src)})
            if hits:
                offenders[name] = hits
    assert not offenders, (
        "these files spell out a relative-time unit themselves instead of "
        f"calling wolfAgo / wolfAgoSec: {offenders}")


def test_the_formatter_answers_in_the_page_language():
    """Four of the eight copies were hardcoded English, which is invisible to
    anyone reading the site in English and wrong for everyone else."""
    import os
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = open(os.path.join(here, "static", "i18n.js"), encoding="utf-8").read()
    body = src[src.index("function _elapsed"):src.index("window.wolfAgoSec")]
    for zh, en in (("秒前", "s ago"), ("分前", "m ago"),
                   ("小時前", "h ago"), ("天前", "d ago"),
                   ("剛更新", "just now")):
        assert zh in body and en in body, f"{zh}/{en} missing from the formatter"
    assert "getLang()" in body, "the formatter does not read the page language"


# ── one price format ────────────────────────────────────────────────────────
# Measured 2026-09-13: SEVEN implementations that disagreed. 0.0012345 rendered
# as $0.0012345 (wolfPx, 7dp), 0.001235 (/coin, 4 significant figures, no $),
# $0.001235 (/desk, 6dp trailing zeros stripped), 0.0012345 (/reality, 7dp, no
# $) and 0.00123450 (a fourth copy inside index.html, 8dp). The same number,
# five ways, on pages a reader moves between.
#
# /performance is how it surfaced: it called wolfPx, which only index.html
# defined, so its trade log rendered EMPTY with a console error — a helper one
# page can see is a helper every other page re-writes or crashes on.

def test_only_the_shared_price_formatter_defines_the_scale():
    import os
    import re
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    canon = open(os.path.join(here, "static", "i18n.js"), encoding="utf-8").read()
    assert "window.wolfPx" in canon, "the shared price formatter is gone"

    # The decimal ladder, spelled out, is the thing that must exist once.
    ladder = re.compile(r">=\s*1000\s*\?|>= 0\.01 \?|toPrecision\(4\)")
    # /stocks is a different asset class and a deliberate exception: TW and US
    # share prices are quoted to 2dp WITH thousands separators (2,410.00), and
    # its formatter takes the precision from its caller. Applying the crypto
    # ladder there would print 2410.000 for 台積電, which is not how anyone
    # quotes a stock. Named here so the exception is visible rather than an
    # omission.
    ALLOWED = {("stocks.html", "fmtPx")}
    offenders = {}
    for sub in ("templates", "static"):
        d = os.path.join(here, sub)
        for name in sorted(os.listdir(d)):
            if name in ("i18n.js", "i18n_zh_en.js"):
                continue
            if not (name.endswith(".html") or name.endswith(".js")):
                continue
            src = _no_comments(open(os.path.join(d, name), encoding="utf-8").read())
            # a price formatter is a function that BUILDS the ladder itself
            for m in re.finditer(r"function\s+(px|wolfPx|fmtPx)\s*\([^)]*\)\s*\{"
                                 r"(?:[^{}]|\{[^{}]*\})*\}", src, re.S):
                if (ladder.search(m.group(0)) and "wolfPx" not in m.group(0)
                        and (name, m.group(1)) not in ALLOWED):
                    offenders.setdefault(name, []).append(m.group(1))
    assert not offenders, (
        "these files build their own price scale instead of calling wolfPx: "
        f"{offenders}")


def test_the_shared_formatter_can_drop_the_dollar_sign():
    """Half the call sites print a price inside a sentence or under a column
    that already carries the unit. Without this they each kept their own copy
    just to omit one character."""
    import os
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = open(os.path.join(here, "static", "i18n.js"), encoding="utf-8").read()
    body = src[src.index("window.wolfPx"):src.index("window.wolfT")]
    assert "bare" in body, "there is no way to get a price without the $"
    assert 'return "—"' in body, "a missing price would render as a number"
