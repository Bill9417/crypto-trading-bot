"""Shared fixtures: synthetic OHLCV generators tuned to drive Strategy 4 through
its gates. Each candle is [ts, open, high, low, close, volume].

The shape is deliberate: a choppy base (low/flat ADX) followed by a clean
directional leg (so ADX is high AND *rising* into the last bar), with a decisive
breakout + volume surge on the final candle. This satisfies every S4 filter:
Donchian breakout + ATR buffer, EMA200 side, ADX≥25 & rising, volume gate.
"""
import math
import os
import tempfile
import warnings

import importlib

import pytest

# ── One working directory, whichever way pytest was invoked ─────────────────
# pytest.ini sets testpaths = app/tests, so preflight runs `pytest -q` FROM
# app/ and every relative open("templates/…") in a test resolves. Run the same
# suite from the repo root with an explicit path and those same tests raise
# FileNotFoundError — a green suite and a red one from identical code.
#
# Anchoring each call site works and was done twice before drifting again;
# fixing the cwd fixes the class. app/ is the directory the app itself runs
# from, so this makes the tests match production rather than the shell.
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ── A users DB the tests own ─────────────────────────────────────────────────
# Page tests sign in by writing _user_id = "1" into the session. That only
# resolves where instance/users.db already exists with the owner's admin as
# row 1 — the owner's machine. On a clean checkout (CI, a fresh clone) there is
# no table, every signed-in page test died with "no such table: user", and the
# upstream suite had been red for weeks because of it. app.py honours these
# two overrides; setting them BEFORE any test module imports app keeps every
# test off the real auth database, and _seed_test_user below creates the one
# row they assume. Same directory for the signal DB, for the same reason.
_TEST_DB_DIR = tempfile.mkdtemp(prefix="wolf-tests-")
os.environ["WOLF_USERS_DB_URI"] = "sqlite:///" + os.path.join(_TEST_DB_DIR, "users.db")
os.environ["WOLF_SIGNALS_DB_URI"] = "sqlite:///" + os.path.join(_TEST_DB_DIR, "signals.db")

# ── No test writes the LIVE state (tests/live_guard.py) ──────────────────────
# The redirects in _no_live_side_effects are a list; this watches instead.
# Any write the test process makes into app/data/ or app/instance/ fails the
# test it happened in (or, after the last test, the session).
import live_guard  # noqa: E402

live_guard.install()
_live_seen = [0]


@pytest.fixture(autouse=True)
def _no_write_to_the_live_state():
    yield
    made = sorted(set(live_guard.writes[_live_seen[0]:]))
    _live_seen[0] = len(live_guard.writes)
    if made:
        pytest.fail("wrote the LIVE state — redirect that file to tmp_path in "
                    "_no_live_side_effects:\n  " + "\n  ".join(made[:10]), pytrace=False)


def pytest_sessionfinish(session, exitstatus):
    late = sorted(set(live_guard.writes[_live_seen[0]:]))
    if late:
        print("\n✗ the LIVE state was written after the last test:\n  " + "\n  ".join(late[:10]))
        session.exitstatus = 1


@pytest.fixture(autouse=True)
def _fresh_login_guard():
    """Every test starts from an empty login guard. Its counters live for the
    whole process (in memory under pytest — it never touches the real file),
    so one test's failed logins would otherwise rate-limit the next test."""
    import login_guard
    login_guard.reset_for_tests()
    yield
    login_guard.reset_for_tests()


@pytest.fixture(scope="session", autouse=True)
def _seed_test_user():
    """Tables + the admin row (id 1) that signed-in page tests assume."""
    import app as APP
    with APP.app.app_context():
        APP.db.create_all()
        if APP.db.session.get(APP.User, 1) is None:
            APP.db.session.add(APP.User(id=1, username="test-admin",
                                        password="not-a-real-hash", is_admin=True))
            APP.db.session.commit()
    yield


# ── ResourceWarning is not a test failure here ──────────────────────────────
# CI runs pytest with -W error::Warning so a library deprecation cannot slip
# past. Dozens of tests read a source file or a template with a bare
# open(path).read(), and the Flask test client's static-file responses are
# never closed either; CPython reports each of those as a ResourceWarning
# from __del__, which pytest re-raises as PytestUnraisableExceptionWarning —
# and under -W error that failed ~70 tests upstream for weeks, none of them
# about the code under test. The leak is a one-shot read inside a test
# process; it is not a bug in the application. A marker beats an ini filter
# because marks are applied after the command line and therefore win.
def pytest_collection_modifyitems(items):
    for item in items:
        item.add_marker(pytest.mark.filterwarnings("ignore::ResourceWarning"))


# Between test phases pytest's own filters are not active, so a response
# object collected a moment later would still surface as an unraisable
# warning under the default hooks. Ignore the category process-wide as well.
warnings.simplefilter("ignore", ResourceWarning)

HOUR_MS = 3_600_000


def _uptrend(n=230, base=100.0):
    oh = []
    for i in range(n):
        if i < 190:                                  # choppy base → low ADX
            mid, vol = base + 3.0 * math.sin(i / 3.0), 1000.0
        else:                                        # clean strong climb → ADX rises
            mid, vol = base + 3.0 + 1.6 * (i - 189), 1100.0
        oh.append([i * HOUR_MS, mid - 0.3, mid + 0.5, mid - 0.8, mid, vol])
    prev_close = oh[-2][4]                            # decisive breakout + volume surge
    bo = prev_close + 5.0
    oh[-1] = [oh[-1][0], prev_close, bo + 0.3, prev_close - 0.2, bo, 4000.0]
    return oh


def _downtrend(n=230, base=300.0):
    oh = []
    for i in range(n):
        if i < 190:
            mid, vol = base + 3.0 * math.sin(i / 3.0), 1000.0
        else:
            mid, vol = base + 3.0 - 1.6 * (i - 189), 1100.0
        oh.append([i * HOUR_MS, mid + 0.3, mid + 0.8, mid - 0.5, mid, vol])
    prev_close = oh[-2][4]
    bd = prev_close - 5.0
    oh[-1] = [oh[-1][0], prev_close, prev_close + 0.2, bd - 0.3, bd, 4000.0]
    return oh


def _flat(n=230, base=100.0):
    return [[i * HOUR_MS, base, base + 0.5, base - 0.5, base, 1000.0] for i in range(n)]


@pytest.fixture
def uptrend():
    """OHLCV that produces a qualifying S4 LONG (in a BTC bull regime)."""
    return _uptrend()


@pytest.fixture
def downtrend():
    """OHLCV that would produce a SHORT breakdown (blocked by longs-only)."""
    return _downtrend()


@pytest.fixture
def flat():
    """Sideways OHLCV — no breakout, no signal."""
    return _flat()


# ── one live server per browser-test module ──────────────────────────────────
# The playwright tests used to start app.run() on a HARD-CODED port (5398–5404)
# in a daemon thread that was never stopped, then sleep 2.5s and hope. Two runs
# at once (preflight during a restart beside a manual run) collided on those
# ports — "Address already in use" 18× in restart.log — and a slow start gave
# ERR_CONNECTION_REFUSED. Now: port 0 (the OS picks a free one), a readiness
# poll instead of a fixed sleep, and a real shutdown when the module is done.
@pytest.fixture(scope="module")
def live_port():
    import socket
    import threading
    import time as _time

    from werkzeug.serving import make_server

    import app as APP
    srv = make_server("127.0.0.1", 0, APP.app, threaded=True)
    port = srv.server_port
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    deadline = _time.time() + 10
    while True:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            break
        except OSError:
            if _time.time() > deadline:
                raise
            _time.sleep(0.05)
    yield port
    srv.shutdown()


# ── live-side-effect guard ────────────────────────────────────────────────────
# 2026-07-14 incident: a test reached strategy3_scanner.open_flip with the real
# strategy3_risk in place — it called the REAL Bybit closed-P&L endpoint, wrote
# the REAL app/s3_halt.json (halting the live engine until /resume) and sent a
# real 🛑 alert to the Telegram group. This autouse fixture makes that
# impossible for every test, whatever an individual test forgets to patch:
# the halt file is redirected into tmp_path, and telegram_utils' single
# network choke-point is stubbed (send_message still returns True and its
# chunking logic still runs — nothing leaves the process). test_telegram_utils
# is exempt from the stub: it tests _post_one's own retry/ledger behaviour
# against a patched requests layer.
@pytest.fixture(autouse=True)
def _no_live_side_effects(request, monkeypatch, tmp_path):
    import strategy3_risk
    monkeypatch.setattr(strategy3_risk, "HALT_FILE", str(tmp_path / "s3_halt.json"))
    if request.module.__name__ != "test_telegram_utils":
        import telegram_utils
        monkeypatch.setattr(telegram_utils, "_post_one",
                            lambda url, payload, retries: (True, None))
    # bybit_data is the Chinese alerts' price source — its ccxt client would
    # happily reach the real Bybit API from a formatting test. Kill the
    # exchange factory; every helper is failure-safe and degrades to its
    # Binance fallback, which is exactly the offline behaviour tests want.
    import bybit_data
    def _no_exchange():
        raise RuntimeError("no network in tests")
    monkeypatch.setattr(bybit_data, "_exchange", _no_exchange)
    monkeypatch.setattr(bybit_data, "_bases", {})
    monkeypatch.setattr(bybit_data, "_tickers", {})
    # market_intel powers /market from public endpoints — no keys, but its ccxt
    # client and urllib helpers would still reach Binance/DefiLlama/RSS from a
    # plain page test, which is slow, flaky and (for Binance) shares the live
    # bot's IP rate-limit budget. Every producer is fail-soft, so killing the
    # three network seams degrades to empty panels + an errors list: exactly
    # the offline behaviour tests want. The cache is cleared so results never
    # leak between tests. No module exemption here: a test that wants live-ish
    # behaviour monkeypatches its own fake over these, which already wins
    # (this fixture runs first). An exemption would instead silently hand that
    # module the real network — which is how this guard got written.
    import market_intel
    def _no_net(*a, **k):
        raise RuntimeError("no network in tests")
    monkeypatch.setattr(market_intel, "_exchange", _no_exchange)
    monkeypatch.setattr(market_intel, "_get_json", _no_net)
    monkeypatch.setattr(market_intel, "_get_text", _no_net)
    market_intel._CACHE.clear()
    # strategy3_exec.client() is the EXECUTION venue (real Bybit keys live in
    # .env, which the test process loads) — any test path that reaches it
    # unstubbed must die loudly, not silently place/read real orders. Tests
    # that need a client monkeypatch their own fake over this.
    import strategy3_exec
    def _no_bybit_client():
        raise RuntimeError("strategy3_exec.client() called in tests — stub it")
    monkeypatch.setattr(strategy3_exec, "client", _no_bybit_client)
    # Since 2026-10-05 client() is a handle over two connections; the two
    # factories behind it (and the watchdog's key check, which calls keyed()
    # directly) are blocked the same way — tests never reach Bybit.
    monkeypatch.setattr(strategy3_exec, "keyed", _no_bybit_client)
    monkeypatch.setattr(strategy3_exec, "public", _no_bybit_client)
    # …and its 5-second account cache is cleared, because blocking the client
    # is not enough on its own. account_snapshot() caches a SUCCESSFUL snapshot
    # module-wide, and that outlives the test that produced it.
    #
    # 2026-08-21: test_s1_bybit_mirror::test_account_snapshot_includes_mirror_
    # positions began failing at random with a KeyError on its own fixture data
    # — it was reading a REAL Bybit balance (equity 0.0859, not the fake 300).
    # A module-scoped browser fixture elsewhere kept a dashboard page polling
    # /api/bybit for the whole file; this guard is function-scoped, so in the
    # gap between two tests the client was briefly unpatched, one poll got
    # through, and the next test inherited the answer.
    #
    # test_strategy3 had a _reset_account_cache() helper whose own docstring
    # says "every test exercising a fresh fetch must clear it first" — a rule
    # that is one forgotten call away from this, and the very next test file
    # forgot it. Clearing it here removes the rule instead of restating it.
    strategy3_exec._account_cache["ts"] = 0.0
    strategy3_exec._account_cache["data"] = None
    import executor as _exec0
    _exec0._account_cache["ts"] = 0.0
    _exec0._account_cache["data"] = None
    # Copy-trading: redirect the encrypted follower store + runtime status into
    # tmp_path (never touch the real copy_followers.json), keep the master
    # switch OFF, and make the two live-Bybit entry points die loudly so no
    # test can validate against or place orders on a real follower account.
    import config as _cfg0
    import copy_engine
    import copy_store
    monkeypatch.setattr(copy_store, "STORE_FILE", str(tmp_path / "copy_followers.json"))

    # stocks_data refreshes a stale quote cache on a background thread. In a
    # test that thread would outlive the case that spawned it and reach for the
    # real TWSE/Yahoo endpoints after the guard has been torn down, so the
    # whole mechanism is switched off and the fetch stays inline.
    # ── THE FORWARD RECORD IS THE DELIVERABLE, so no test may touch it ────
    # tests/test_paper_settle.py called S6O.save()/S6O.tick() on the real
    # module, which wrote the PRODUCTION book. run_all.sh runs this suite as
    # its pre-flight gate, so EVERY RESTART wiped S6's record and left
    # settled_ts = 2033-05-18 behind — and paper_book.tick() then returned
    # early forever, because now - settled_ts was negative. S6 had fired 3
    # signals on 09-02 and 3 more on 09-03; none of them survived. It is the
    # best-evidenced rule in the project and it had been recording nothing.
    #
    # Redirected per BOOK, not per test: a module-level STORE_FILE plus the
    # Book instance that captured its value at import time. Patching only the
    # module constant leaves the Book still pointing at the real file, which
    # is exactly how this got through.
    for _name in ("strategy5_outcomes", "strategy6_outcomes",
                  "strategy7_outcomes", "strategy8_outcomes",
                  "strategy9_outcomes"):
        try:
            _mod = importlib.import_module(_name)
        except Exception:                       # noqa: BLE001 — absent is fine
            continue
        _tmp = str(tmp_path / f"{_name}.json")
        if hasattr(_mod, "STORE_FILE"):
            monkeypatch.setattr(_mod, "STORE_FILE", _tmp)
        _bk = getattr(_mod, "_BOOK", None)
        if _bk is not None:
            monkeypatch.setattr(_bk, "store_file", _tmp)

    import stocks_data
    monkeypatch.setattr(stocks_data, "BACKGROUND_REFRESH", False)
    monkeypatch.setattr(copy_engine, "STATUS_FILE", str(tmp_path / "copy_status.json"))
    monkeypatch.setattr(_cfg0, "COPY_TRADING_LIVE", False)
    copy_engine._clients.clear()
    def _no_copy_net(*a, **k):
        raise RuntimeError("copy_engine live client called in tests — stub it")
    # Both network seams die loudly by default; validate()'s own logic still
    # runs (it catches the raise and returns a safe {ok:False}), so an unstubbed
    # enroll test degrades to 'invalid key', never a real Bybit call.
    monkeypatch.setattr(copy_engine, "_client", _no_copy_net)
    monkeypatch.setattr(copy_engine, "_probe_client", _no_copy_net)
    # the S1→Bybit mirror must also stay OFF unless a test opts in
    import config as _cfg
    monkeypatch.setattr(_cfg, "S1_BYBIT_MIRROR", False)
    # liquidations.start() is called lazily by THREE web routes, so any test
    # that renders /market, /api/liquidations or the heatmap opened three real
    # WebSockets (Binance/Bybit/OKX) inside the pytest process. Two live side
    # effects followed, both found 2026-08-09:
    #
    #   1. Real liquidation events streamed into the module's shared _events
    #      deque, so test_liquidations' parser tests — which push one fixture
    #      and read _events[-1] — asserted against whatever the market had just
    #      printed. It failed with "expected BTC, got LIT": a real LIT
    #      liquidation had arrived in the microseconds between the two lines.
    #      Intermittent by construction, and this suite is the pre-flight gate
    #      that every restart (including auto-heal) has to pass — a suite that
    #      goes red at random is a stack that stays down at random.
    #
    #   2. start() LOADS the production liquidations_buffer.json, and _push
    #      saves it back. A test run could overwrite real collected data.
    #
    # Both seams are closed: no collector, and the buffer path is redirected
    # into tmp_path so even a direct _push cannot reach the real file.
    import liquidations
    monkeypatch.setattr(liquidations, "BUFFER_FILE",
                        str(tmp_path / "liquidations_buffer.json"))
    monkeypatch.setattr(liquidations, "start", lambda: None)
    # 🐋 Crowd radar: one HTTP seam (_get) and one state file. Both closed for
    # the reason the market_intel note gives, plus a sharper one this module
    # demonstrated on its first test run — a fixture using the plausible-looking
    # ticker "HOTUSDT" reached Binance, and HOTUSDT is REAL (Holo), so the call
    # succeeded and spliced ~10^9 of live open interest onto a fixture series of
    # ~1000. The test did not fail as itself; it failed as whatever Holo was
    # doing that minute. Fake symbols are not isolation.
    import crowd_radar
    monkeypatch.setattr(crowd_radar, "_get", _no_net)
    monkeypatch.setattr(crowd_radar, "STATE_FILE",
                        str(tmp_path / "crowd_radar_state.json"))
    monkeypatch.setattr(crowd_radar, "_tradfi_cache",
                        {"ts": 0.0, "symbols": frozenset()})
    # ⚡ 隧道上方爆量: scan_once reloads and SAVES this store on every sweep.
    # test_strategy2_meter's fake 40-symbol sweeps rewrote the live board's
    # ran_ts / scanned / funnel on every gate run until 2026-10-02.
    import vol_thrust
    monkeypatch.setattr(vol_thrust, "STATE_FILE", str(tmp_path / "thrust_state.json"))
    # 👀 每日觀察清單 and 📮 the follow-through ledger. NEITHER was redirected,
    # and both are written by an ordinary page load: any test that renders the
    # dashboard calls /api/daily_watch, which calls refresh(), which folds
    # today's sightings into the REAL tally — and, since the watchlist started
    # recording its crossings, appends REAL rows to the REAL ledger with
    # whatever prices the test environment happened to hand it.
    #
    # run_all.sh runs this suite as its pre-flight gate, so that is a write to
    # the production record on every restart. That is precisely how the S6 book
    # was destroyed (see the note above); this is the same defect, found before
    # it cost anything rather than after.
    #
    # ⚠️ REDIRECT A PRODUCTION PATH, NEVER A DELIBERATE ONE. This fixture is
    # function-scoped and these stores are read by long-lived MODULE fixtures:
    # test_phone_layout seeds a known watchlist once and keeps one browser page
    # open across thirteen tests. The panel repolls every five minutes, so in a
    # short run it repainted from the seed and in a LONG one it repainted from
    # whatever empty tmp_path the current test happened to own — the same file
    # passing alone and failing in the suite, which is the worst shape a test
    # can have. So: if a caller has already pointed the store somewhere outside
    # the app directory, that is a decision, and it is left alone.
    _app_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def _redirect(mod, attr, name):
        cur = os.path.abspath(getattr(mod, attr, "") or "")
        if cur.startswith(_app_dir + os.sep):         # still the real file
            monkeypatch.setattr(mod, attr, str(tmp_path / name))

    import daily_watch
    _redirect(daily_watch, "STATE_FILE", "daily_watch.json")
    # ── Telegram: no request to the real API, no write to the real ledgers ──
    # 2026-10-01: the command-router test ran /clean as the owner. /clean read
    # the PRODUCTION sent-message ledger and called the REAL deleteMessage for
    # every message 24–48h old, with the real bot token — the send stub above
    # covers _post_one only, and deleting, pinning, getChat and the router's
    # own API calls all went straight out. It hung on the network, rewrote
    # app/tg_sent_log.json, and this gate runs on every restart. Now every
    # request to api.telegram.org fails fast unless a test stubs its own
    # layer (test_telegram_utils patches requests.post itself, which never
    # reaches Session.request), and the ledgers a command can write live in
    # tmp_path.
    import requests as _rq
    _real_session_request = _rq.sessions.Session.request

    # 2026-10-03, the same hole one host over: /whaletop in the command-router
    # test called Hyperliquid for real whenever the 6h cache had expired and
    # wrote the reply into the LIVE whale_candidates.json — caught by the
    # live-write guard (tests/live_guard.py) on its second gate run.
    _BLOCKED_HOSTS = ("api.telegram.org", "hyperliquid.xyz")

    def _no_telegram(self, method, url, *a, **k):
        for host in _BLOCKED_HOSTS:
            if host in str(url):
                raise _rq.ConnectionError(f"{host} is blocked in tests")
        return _real_session_request(self, method, url, *a, **k)
    monkeypatch.setattr(_rq.sessions.Session, "request", _no_telegram)
    import whale_discover as _wd
    _redirect(_wd, "CACHE_FILE", "whale_candidates.json")
    import whale_tracker as _wt
    _redirect(_wt, "STATE_FILE", "whale_state.json")
    import telegram_utils as _tu
    _redirect(_tu, "SENT_LOG", "tg_sent_log.json")
    _redirect(_tu, "_AC_STATE", "tg_autoclean_state.json")
    import tg_commands as _tgc
    _redirect(_tgc, "STATE_FILE", "tg_commands_state.json")
    import alert_prefs as _ap
    _redirect(_ap, "STORE_FILE", "alert_prefs.json")
    import price_alerts as _pa
    _redirect(_pa, "FILE", "price_alerts.json")
    import followthrough
    _redirect(followthrough, "STORE_FILE", "followthrough.json")
    # Learned Bybit position modes: redirect the file AND reset the in-process
    # cache, or a test that trips the hedge-retry would teach the real engines
    # that a live symbol is hedge mode and mis-index the next real order.
    import bybit_mode
    monkeypatch.setattr(bybit_mode, "STATE_FILE", str(tmp_path / "bybit_mode.json"))
    monkeypatch.setattr(bybit_mode, "_cache", {"loaded": False, "modes": {}})
    # LINE push (dad's 台股 messages) — same single-choke-point treatment as
    # telegram: send() logic still runs, nothing leaves the process. The
    # webhook's subscription file is redirected so tests never touch the
    # real app/line_ids.json.
    import line_push
    monkeypatch.setattr(line_push, "_post", lambda path, payload: (200, "stubbed"))
    monkeypatch.setattr(line_push, "_put", lambda url, payload: (200, "stubbed"))
    monkeypatch.setattr(line_push, "_get", lambda url: (200, "{}"))
    monkeypatch.setattr(line_push, "IDS_FILE", str(tmp_path / "line_ids.json"))
    monkeypatch.setattr(line_push, "TUNNEL_LOG", str(tmp_path / "cloudflared.log"))
    monkeypatch.setattr(line_push, "QUOTA_STATE_FILE", str(tmp_path / "line_quota.json"))
    monkeypatch.setattr(line_push, "TW_STATE", str(tmp_path / "tw_stocks_state.json"))
    # The push BUDGET ledger is real spend against a real 200/month plan. A
    # test that records into it burns 爸爸's quota for the month, and one that
    # reads it makes the suite pass or fail on the calendar. Redirect it, and
    # start every test from a clean, fully-funded month.
    import line_budget
    monkeypatch.setattr(line_budget, "LEDGER_FILE", str(tmp_path / "line_budget.json"))
    line_budget.sync(limit=200, n_members=1)
    # real LINE credentials live in .env (which this process loads) — blank
    # them so enabled() is False unless a test opts in with its own fakes
    monkeypatch.setattr(_cfg, "LINE_CHANNEL_ID", "")
    monkeypatch.setattr(_cfg, "LINE_CHANNEL_SECRET", "")
    monkeypatch.setattr(_cfg, "LINE_CHANNEL_ACCESS_TOKEN", "")
    monkeypatch.setattr(_cfg, "LINE_TO", [])
    # 美股收盤 digest: redirect its state file (a test that ran tick() would
    # otherwise mark today as sent and silently suppress the real 08:00 push)
    # and kill its Yahoo seam — fetch_quotes is the module's only network.
    import us_market
    monkeypatch.setattr(us_market, "STATE_FILE", str(tmp_path / "us_market_state.json"))
    monkeypatch.setattr(us_market, "fetch_quotes", _no_net)
    # Account-wide daily loss brake: redirect its state file and reset the
    # cache. It gates EVERY entry path, so a test must never be able to leave
    # a real "already announced today" marker or a stale P&L reading behind.
    import daily_risk
    monkeypatch.setattr(daily_risk, "STATE_FILE", str(tmp_path / "daily_risk.json"))
    monkeypatch.setattr(daily_risk, "_cache", {"ts": 0.0, "pnl": None, "day": ""})
    monkeypatch.setattr(daily_risk, "MAX_DAILY_LOSS_USDT", 0.0)   # off unless opted in
    # site-link announcer + watchdog write real state/log files — redirect
    import site_link
    import watchdog
    monkeypatch.setattr(site_link, "STATE_FILE", str(tmp_path / "site_link.json"))
    # The public-URL overrides are set in the operator's real .env once a
    # permanent link (Tailscale Funnel) is configured. Left alone they beat any
    # tunnel URL a test fakes, so the suite would pass or fail depending on
    # whose machine it ran on. Tests that want them set them explicitly.
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("LINE_WEBHOOK_BASE", raising=False)
    monkeypatch.setattr(watchdog, "STATE_FILE", str(tmp_path / "watchdog.json"))
    monkeypatch.setattr(watchdog, "LOG_DIR", str(tmp_path / "logs"))
    # LOCK_FILE too, and it is not merely tidiness. tick() now takes an
    # exclusive flock so the two scanners cannot clobber each other's state
    # (2026-08-15). Left pointing at the real path, a test calling tick()
    # COMPETES WITH THE LIVE SCANNERS for it: whenever one is mid-sweep the
    # test loses the race, tick() correctly returns [] having done nothing, and
    # the assertion fails. That is a suite whose result depends on what the
    # machine happens to be running — it passed for me and failed inside
    # run_all.sh's preflight, which runs while the stack is still up.
    monkeypatch.setattr(watchdog, "LOCK_FILE", str(tmp_path / "watchdog.lock"))
    # the signal scorecard is months of accumulated measurement — a test that
    # calls tick()/_save_state() must never be able to overwrite the real one
    import signal_outcomes
    monkeypatch.setattr(signal_outcomes, "STATE_FILE",
                        str(tmp_path / "signal_outcomes.json"))
    monkeypatch.setattr(signal_outcomes, "SIGNALS_FILE",
                        str(tmp_path / "strategy2_signals.json"))
    # strategy attribution: the only record of which engine owned a closed
    # trade. A test that overwrote it would erase real P&L history.
    import strategy_ledger
    monkeypatch.setattr(strategy_ledger, "LEDGER_FILE",
                        str(tmp_path / "strategy_ledger.json"))
    # paper_tracker's forward record — a test must never overwrite the real
    # accumulating track record, and its own tick() hits the real Binance
    # API (fetch_ohlcv/top_symbols via backtest.py) with no other guard.
    import paper_tracker
    monkeypatch.setattr(paper_tracker, "STATE_FILE", str(tmp_path / "paper_tracker_state.json"))
    monkeypatch.setattr(paper_tracker, "_last_tick", 0.0)
    if request.module.__name__ != "test_paper_tracker":
        monkeypatch.setattr(paper_tracker, "_fetch_universe", lambda progress=lambda *a: None: ({}, []))
    # tw_financials hits the real TWSE OpenAPI (no key needed = no test guard
    # against it otherwise) every time tw_stocks.web_view() runs its real
    # body. Stub to the safe empty shape; a test that wants real-looking
    # numbers overrides this with its own monkeypatch. test_tw_financials is
    # exempt — same reason as test_telegram_utils above: it tests summary()'s
    # own parsing against a patched requests layer, not through this stub.
    if request.module.__name__ != "test_tw_financials":
        import tw_financials
        monkeypatch.setattr(tw_financials, "summary", lambda code: {
            "rev_yoy": None, "rev_month": None, "eps_cur": None,
            "eps_yoy": None, "eps_season": None, "next_deadline": ""})
    # tw_stocks' 台股 state AND its permanent outcome ledger. The ledger needs
    # the guard more than the state file does: state is rebuilt by the next
    # scan, but the ledger is the track record and is append-only BY DESIGN, so
    # anything a test writes there is indistinguishable from a real result and
    # stays forever. That is not hypothetical — mark_hit() started recording
    # outcomes on 2026-08-11 and a fixture's fake 台積電 +1.57R immediately
    # landed in the live file, where it read as a 100%-win-rate track record on
    # a page whose entire purpose is being honest about results.
    import tw_stocks
    monkeypatch.setattr(tw_stocks, "STATE_FILE", str(tmp_path / "tw_stocks_state.json"))
    monkeypatch.setattr(tw_stocks, "OUTCOMES_FILE", str(tmp_path / "tw_outcomes.json"))
