"""🕐 ↻ The dashboard's clock and refresh.

Owner, 2026-09-30: 「add a clock and a refresh on the dashboard」. What must hold:
  · both copies render on the dashboard (phone top bar, desktop header) and
    the top-bar copy on no other page;
  · ↻ reaches EVERY board: it fires wolfPoll's registry, so a board that
    polls with a bare setInterval is a board the ↻ silently skips;
  · the old header "↻ 更新" (the signal list only, relabelled to English
    'Updating...'/'Refresh' every 15s in 中文 mode) is gone;
  · the page's build is compared with the server's, so a home-screen app open
    across a deploy reloads into the new page;
  · the template never calls a helper app.py might not have yet — templates
    hot-reload, app.py does not, and doing so 500'd the live dashboard for
    two minutes while this was being written.
"""
import json
import os
import re
import shutil
import subprocess
import time

import pytest

import app as APP

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TPL = os.path.join(APP_DIR, "templates")


def _src(name):
    with open(os.path.join(TPL, name), encoding="utf-8") as f:
        return f.read()


def _client():
    APP.app.config["TESTING"] = True
    c = APP.app.test_client()
    with c.session_transaction() as s:
        s["_user_id"] = "1"
        s["_fresh"] = True
    return c


def test_both_copies_render_on_the_dashboard_and_the_top_bar_copy_nowhere_else():
    c = _client()
    h = c.get("/").get_data(as_text=True)
    assert h.count("data-dash-now>") == 2
    assert 'class="dash-now in-top"' in h and 'class="dash-now in-head"' in h
    assert h.index('class="dash-now in-top"') < h.index('class="wsb-scrim"')   # inside the bar
    r = c.get("/performance")
    assert r.status_code == 200 and "data-dash-now>" not in r.get_data(as_text=True)


def test_the_page_carries_its_build_and_the_server_says_the_current_one():
    c = _client()
    h = c.get("/").get_data(as_text=True)
    m = re.search(r"var PAGE_BUILD = (\"[^\"]*\");", h)
    assert m and json.loads(m.group(1)) == APP.page_build() != ""
    assert c.get("/api/page_ver").get_json() == {"ver": APP.page_build()}
    APP.app.config["TESTING"] = True
    anon = APP.app.test_client().get("/api/page_ver")
    assert anon.status_code in (302, 401)


def test_the_build_moves_when_a_file_the_page_is_made_of_changes(monkeypatch, tmp_path):
    before = APP.page_build()
    real = os.path.getmtime
    bump = os.path.join(TPL, "_dash_now.html")
    # far enough ahead to be the newest file whatever else was edited today
    monkeypatch.setattr(os.path, "getmtime",
                        lambda p: real(p) + 10**8 if p == bump else real(p))
    monkeypatch.setitem(APP._PAGE_BUILD, "at", 0.0)
    assert APP.page_build() != before
    monkeypatch.setattr(os.path, "getmtime", real)
    APP._PAGE_BUILD["at"] = 0.0
    assert APP.page_build() == before


def test_the_template_guards_every_call_into_app_py_it_just_learned():
    """`{{ page_build() }}` against a process started before page_build
    existed raised UndefinedError, and the whole dashboard 500'd."""
    idx = _src("index.html")
    calls = re.findall(r"\{\{[^}]*page_build\(\)[^}]*\}\}", idx)
    assert calls and all("page_build is defined" in c for c in calls), calls


def test_the_old_signal_list_only_refresh_is_gone():
    idx = _src("index.html")
    assert "refresh-btn" not in idx
    assert "btn.innerText = 'Updating...'" not in idx and "btn.innerText = 'Refresh'" not in idx


# Every data loader on the dashboard that used to run on a bare setInterval.
LOADERS = ("checkProtection", "fetchLivePrices", "loadHeadlines", "loadBriefing",
           "loadAccountStrip", "loadBybitStrip", "loadAccountSpark", "loadMainCoins")


def test_every_board_is_reachable_by_the_refresh():
    """↻ calls wolfPollNow(), which runs wolfPoll's registry. A loader on a
    bare setInterval is not in it, and would be the one board that stays
    stale while the button says ✓."""
    idx = _src("index.html")
    for name in LOADERS:
        assert f"setInterval({name}," not in idx.replace("setInterval.bind(window))(", "X"), name
        assert f"(window.wolfPoll || setInterval.bind(window))({name}," in idx, name
    # and nothing new crept in: every other bare setInterval is a wolfPoll
    # fallback, the 1s scan-age tick or the S7 countdown
    bare = [ln.strip() for ln in idx.splitlines()
            if re.search(r"(?<![.\w])setInterval\(", ln)
            and not re.search(r"else\s+setInterval|else \{|setInterval\(tick, 1000\)|setInterval\(\(\) => \{", ln)]
    fallbacks = {"setInterval(checkForUpdates, 10000);", "setInterval(fetchDashboardSummary, 30000);",
                 "setInterval(refreshTopEntries, 15000);"}
    assert set(bare) <= fallbacks, set(bare) - fallbacks


def test_the_refresh_fires_the_registry_and_waits_for_the_answers():
    js = _src("index.html")
    i = js.index("THE REFRESH updates every board IN PLACE")
    block = js[i:js.index("</script>", i)]
    assert "window.wolfPollNow()" in block and "FH.since(mark)" in block
    assert "location.reload()" in block and "PAGE_BUILD" in block


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_poll_now_runs_every_registered_poller_once_and_survives_a_bad_one():
    src = open(os.path.join(APP_DIR, "static", "poll.js"), encoding="utf-8").read()
    prog = """
global.window = global;
global.document = { hidden: false, addEventListener() {} };
let ids = 0; global.setInterval = () => ++ids; global.clearInterval = () => {};
""" + src + """
const hits = [];
wolfPoll(() => hits.push('a'), 1000);
wolfPoll(() => { throw new Error('bad board'); }, 1000);
const c = wolfPoll(() => hits.push('c'), 1000);
wolfPoll(() => hits.push('d'), 60000);
c.stop();
const ran = wolfPollNow();
console.log(JSON.stringify({ran, hits}));
"""
    p = subprocess.run(["node", "-e", prog], capture_output=True, text=True, timeout=30)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout.strip().splitlines()[-1])
    assert out == {"ran": 2, "hits": ["a", "d"]}


def test_the_clock_uses_the_one_clock_format_and_names_its_zone():
    js = _src("index.html")
    i = js.index("THE CLOCK is this device's clock")
    block = js[i:js.index("</script>", i)]
    assert "window.wolfClock" in block
    assert "'Asia/Taipei'" in block and "本機時間" in block and "UTC" in block


def test_the_widget_meets_the_touch_and_type_floors():
    """32px taps, 10.8px type (tests/test_touch_and_type.py measures pages
    live; this pins the source so the floor holds before a restart)."""
    idx = _src("index.html")
    css = idx[idx.index(".dash-now {"):idx.index("@keyframes dash-spin")]
    assert re.search(r"\.dash-refresh \{[^}]*width: 3[2-9]px; height: 3[2-9]px", css)
    sizes = [float(x) for x in re.findall(r"font-size: ([\d.]+)rem", css)]
    assert sizes and min(sizes) * 16 >= 10.8


def test_page_build_is_cheap_between_checks(monkeypatch):
    APP.page_build()
    calls = []
    real = os.path.getmtime
    monkeypatch.setattr(os.path, "getmtime", lambda p: calls.append(p) or real(p))
    for _ in range(50):
        APP.page_build()
    assert calls == [] and time.time() - APP._PAGE_BUILD["at"] < 5
