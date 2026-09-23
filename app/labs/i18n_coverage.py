"""Render every bilingual page in EN mode and count the 中文 still on screen.

i18n_table.py has promised this in its own docstring since it was written —
"coverage() renders the real pages, collects every Chinese string still on
screen, and reports what is missing" — and it never existed. Without it "the
page looks mixed" is an opinion. With it "/market has 100 untranslated
strings" is a number, and the number is what makes finishing possible.

WHAT IS DELIBERATELY NOT COUNTED

  /tw, /us, /markets — the PUBLIC pages, written in 中文 for a Taiwanese
    audience who open them from a LINE link. They are not half-translated;
    they are Chinese on purpose, and "fixing" them would break the only
    audience they exist for.

  Taiwanese company names (台泥, 富邦金, 技嘉 …) — proper nouns. An "English"
    version would be a different company to anyone checking a ticker, which is
    the rule i18n_table.py already states and this tool must not contradict.

  中文 itself — the language toggle names the language it switches TO, so in
    English mode it has to read 中文.

  Dates and bare numbers — they carry no language.

Run:  ./run_all.sh bg && python labs/i18n_coverage.py
"""
import asyncio
import collections
import json
import os
import re
import sys

_APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _APP)

# Pages that must read as ONE language in whichever mode is active.
BILINGUAL = ["/", "/market", "/flow", "/coin", "/universe", "/strategies",
             "/funnel", "/performance", "/reality", "/desk", "/receipts", "/stocks",
             "/copy", "/account", "/bybit", "/health"]
# Chinese by design — see the module docstring.
CHINESE_ONLY = ["/tw", "/us", "/markets"]

_DYNAMIC = re.compile(r"20\d\d-\d\d-\d\d|^[\d\s.\-/:·%+]*$")

SCAN = """() => {
  const out=[]; const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
  let n; while((n=w.nextNode())){
    const t=(n.nodeValue||'').trim();
    if(!t || !/[\\u4e00-\\u9fff]/.test(t)) continue;
    const p=n.parentNode; if(!p||p.nodeName==='SCRIPT'||p.nodeName==='STYLE') continue;
    if(p.closest('[data-i18n-skip]')) continue;
    const r=p.getBoundingClientRect(); if(!r.width&&!r.height) continue;
    out.push(t);
  } return out; }"""


def _cookie():
    os.chdir(_APP)
    from app import User, app
    with app.test_client() as c:
        with app.app_context():
            u = User.query.first()
        with c.session_transaction() as s:
            s["_user_id"] = str(u.id)
            s["_fresh"] = True
        c.get("/")
        return c.get_cookie("session").value


async def measure(paths, cookie, base="http://127.0.0.1:4000"):
    from playwright.async_api import async_playwright
    per_page, corpus = {}, collections.Counter()
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": 1440, "height": 1400})
        await ctx.add_init_script(
            "try{localStorage.setItem('wolfLang','en')}catch(e){}")
        await ctx.add_cookies([{"name": "session", "value": cookie,
                                "domain": "127.0.0.1", "path": "/"}])
        for path in paths:
            pg = await ctx.new_page()
            try:
                await pg.goto(base + path, wait_until="domcontentloaded",
                              timeout=45000)
                await pg.wait_for_timeout(4500)
                left = [t for t in await pg.evaluate(SCAN) if t != "中文"]
            except Exception as exc:  # noqa: BLE001
                per_page[path] = None
                print(f"  {path}: FAILED {str(exc)[:60]}")
                await pg.close()
                continue
            per_page[path] = left
            corpus.update(t for t in left if not _DYNAMIC.search(t))
            await pg.close()
        await b.close()
    return per_page, corpus


def main():
    cookie = _cookie()
    per_page, corpus = asyncio.run(measure(BILINGUAL, cookie))
    print(f"\n{'page':<16}{'untranslated':>12}")
    print("-" * 32)
    total = 0
    for path, left in sorted(per_page.items(),
                             key=lambda kv: -(len(kv[1]) if kv[1] else 0)):
        n = len(left) if left is not None else -1
        total += max(n, 0)
        print(f"{path:<16}{('ERR' if n < 0 else n):>10}  {'█' * min(30, n // 3)}")
    print("-" * 32)
    print(f"{'TOTAL':<16}{total:>10}")
    print("\ntop untranslated:")
    for t, n in corpus.most_common(20):
        print(f"  x{n:<3} {t[:68]}")
    json.dump(per_page, open("/tmp/i18n_coverage.json", "w"),
              ensure_ascii=False, indent=1)
    return total


if __name__ == "__main__":
    main()
