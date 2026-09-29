"""One language per mode, both ways (owner, 2026-09-29: 「make sure the all
pages will be full English or Chinese base on the mode」).

A two-way audit of 17 logged-in pages found 571 English strings in 中文 mode
and 149 中文 strings in English mode; after this change the only ones left
are proper nouns and identifiers kept on purpose. These pin the mechanisms
that got it there, run under node against the real files.
"""
import json
import os
import shutil
import subprocess

import pytest

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="node not available")


def _read(*p):
    return open(os.path.join(APP, *p), encoding="utf-8").read()


def _run(js):
    out = subprocess.run([NODE, "-e", js], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().split("\n")[-1])


def _patterns_js():
    return "global.window = global;\n" + _read("static", "i18n_en_zh.js")


def test_number_bearing_english_translates_in_chinese_mode():
    js = _patterns_js() + r"""
function tr(t){ var L = window.WOLF_EN_ZH_PATTERNS; for (var i=0;i<L.length;i++) if (L[i][0].test(t)) return t.replace(L[i][0], L[i][1]); return null; }
console.log(JSON.stringify([
  tr("updated 5:46:17 PM"), tr("across 15 pairs"), tr("BTC · score 58/100"),
  tr("lost 1,006R over 35,617 trades · PF 0.96 · ~9,471 trades to settle"),
  tr("Core PCE Price Index MoM · Wed 08:30 PM"), tr("Some Unknown Release · Tue 10:00 PM"),
  tr("S1 bot is running OLD code — app.py changed after it started.")]));"""
    got = _run(js)
    assert got[0] == "更新於 5:46:17 PM" and got[1] == "共 15 個交易對"
    assert got[2] == "BTC · 分數 58/100"
    assert got[3] == "虧 1,006R，共 35,617 筆 · PF 0.96 · 約需 9,471 筆才能定論"
    assert got[4] == "核心 PCE 物價指數月增率 · 週三 08:30 下午"
    assert got[5] == "Some Unknown Release · 週二 10:00 下午"      # unknown names are not guessed
    assert got[6] == "S1 機器人 還在跑舊程式 —— app.py 在它啟動後改過。"


def _to_english_js():
    src = _read("static", "i18n.js")
    i = src.index("  var WHOLE_MAX")
    j = src.index("\n  }\n", src.index("  function toEnglish")) + 4
    return ("global.window = global;\n" + _read("static", "i18n_zh_en.js") + "\n" +
            _read("static", "i18n_en_zh.js") + "\n" + src[i:j])


def test_chinese_number_sentences_and_nbsp_translate_in_english_mode():
    js = _to_english_js() + r"""
console.log(JSON.stringify([
  toEnglish("持有中 +3.4%"), toEnglish("跟隨 Strategy 3 · Bybit 自動交易（XAUT）"),
  toEnglish("主動買賣接近均衡（買 50.4%）"),
  toEnglish("資金費率未計入 R —— 實測影響很小：最近 70 筆平均 -0.0018R／筆，最差一筆 -0.14R（2026-09-28，Binance 真實資金費率）"),
  toEnglish("台化")]));"""
    got = _run(js)
    assert got[0] == "holding +3.4%"
    assert got[1] == "Follow Strategy 3 · automatic Bybit trading (XAUT)"
    assert got[2] == "taker buying and selling roughly balanced (buy 50.4%)"
    assert "Funding is not in R" in got[3] and "worst single trade -0.14R" in got[3]
    assert not any("一" <= c <= "鿿" for c in "".join(got[:4]))
    assert got[4] == "台化"                                     # a company name stays


def test_the_engine_matches_across_line_breaks_and_watches_tooltips():
    src = _read("static", "i18n.js")
    assert 'key.replace(/\\s+/g, " ")' in src                  # 中文 mode: multi-line template text
    assert 'attributeFilter: ["title", "placeholder", "aria-label"]' in src
    assert src.count("observer.observe(document.body, OBSERVE)") == 3
    assert src.count("[data-i18n-skip],[data-i18n-content]") >= 2   # quoted content untouched


def test_every_page_loads_the_new_table_before_the_engine():
    for name in ("_nav.html", "funnel.html", "universe.html"):
        t = _read("templates", name)
        import re
        engine = re.search(r"i18n\.js['?]", t).start()
        assert t.index("i18n_en_zh.js") < engine, name


def test_headlines_are_content_and_labels_are_not():
    m = _read("templates", "market.html")
    assert 'rel="noopener" data-i18n-content>' in m               # the article title
    assert '<div id="news" class="news-list">' in m                # not the whole list
    assert "wolfT('背離', 'Diverge')" in m and "wolfT('連結', 'link')" in m


def test_strategies_shows_one_language_per_mode():
    s = _read("templates", "strategies.html")
    assert ".lu .lu-en { display: none;" in s
    assert ".rlist:not(.en) small { display: none; }" in s
    assert "'策略 $1'" in s
