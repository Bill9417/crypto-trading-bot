"""
Process watchdog — a dead stack process becomes a Telegram alert, not silence.

The S2 and S3 scanners each call tick() every sweep, so they watch each
other (and the web app + S1 bot): if any expected process disappears from
the process table, a 🚨 alert goes to the Alerts topic (once per hour per
process), and a ✅ recovery note when it comes back. If BOTH scanners die at
once nobody is left to bark — that residual risk is accepted; the /health
page still shows it.
"""
import paths
import atomic_io
import contextlib
import fcntl
import json
import os
import shutil
import subprocess
import time

import proc_util

EXPECTED = {
    "app.py": "web dashboard",
    "bot.py": "S1 bot",
    "strategy2_scanner.py": "S2 scanner",
    "strategy3_scanner.py": "S3 scanner",
}
# The tunnel isn't a python script EXPECTED matches on (parse_running only
# looks at "python" lines) — it gets its own pseudo-entry so the alert loop
# can share the same down/last_alert/recovery machinery.
TUNNEL_KEY = "cloudflared"
TUNNEL_LABEL = "Cloudflare 通道（對外網址）"
TUNNEL_FIX = "./scripts/tunnel.sh start"
# The public URL moved to a Tailscale Funnel, which is a system service and not
# a cloudflared process — so this check found "cloudflared tunnel" missing and
# fired a 🚨 alert every hour for a component that was retired on purpose.
# Opt-in now: set WATCHDOG_WATCH_TUNNEL=true only while a quick-tunnel is the
# public URL again.
WATCH_TUNNEL = os.getenv("WATCHDOG_WATCH_TUNNEL", "false").strip().lower() \
    in ("1", "true", "yes")

# ── the public URL, checked the only way that tells the truth ────────────────
# 2026-08-05: the Tailscale Funnel was registered, the ACL granted funnel, the
# HTTPS cert was valid and `tailscale funnel status` said "Funnel on" — and the
# public relays served nothing. LINE could not reach its webhook, so every 指令
# silently did nothing and the Quick Reply buttons never came back; /tw, /us and
# /welcome were dead for everyone off the tailnet. Nothing noticed, because the
# process watchdog only watches processes.
#
# It must NOT be checked over localhost or by hostname. MagicDNS resolves
# *.ts.net to the 100.x tailnet address from this Mac, so both answer 200 while
# the public path is down — which is exactly why a browser here looked fine.
# Public DNS gives the relay IPs; each is forced with --resolve.
PUBLIC_KEY = "public_url"
PUBLIC_LABEL = "對外網址（Tailscale Funnel）"
# 🔑 The Bybit API key (2026-10-05): it expired at 14:43 and nothing said so —
# the owner found out eight hours later, from a board that looked broken. Its
# account call is checked every KEY_CHECK_SEC; only a refusal OF THE KEY counts.
BYBIT_KEY = "bybit_key"
BYBIT_LABEL = "Bybit API 金鑰"
WATCH_BYBIT_KEY = bool(os.getenv("BYBIT_API_KEY")) and os.getenv(
    "WATCHDOG_WATCH_BYBIT_KEY", "true").strip().lower() not in ("0", "false", "no")
KEY_CHECK_SEC = int(os.getenv("WATCHDOG_KEY_CHECK_SEC", "1800"))
# A key only the owner can renew does not need an hourly Telegram: 2026-10-05
# → 10-07 it sent 33 of them. Twice a day is a reminder; the phone hears once.
KEY_ALERT_COOLDOWN_SEC = int(os.getenv("WATCHDOG_KEY_ALERT_COOLDOWN_SEC", str(12 * 3600)))
# A result checked by an EARLIER process may be about an old key: the owner
# renews the key and restarts — exactly when he wants to hear it works.
# 2026-10-07: last check 12:34:32 with the old key, restart at 12:35:31, and
# the recovery would have waited until 13:04.
_STARTED = time.time()
_KEY_REFUSALS = (("33004", "已過期"), ("expired", "已過期"), ("10003", "無效"),
                 ("10004", "簽章被拒"), ("10005", "權限不足"))
# ONE command on purpose. The two-step form was pasted as
# "./tailscale.sh off && on" on 2026-08-05 — the second half was not a command,
# so the public URL went from intermittently down to fully down. An alert that
# can be half-followed is an alert that can make things worse.
PUBLIC_FIX = "./tailscale.sh rearm"
# ── and then run that fix ourselves ─────────────────────────────────────────
# 2026-08-05: the Funnel registration went stale THREE times in one evening.
# Each time `tailscale funnel status` said "Funnel on", the cert was valid, the
# node was online, the Mac was awake (sleep is pinned by caffeinate) and no
# process of ours touches tailscale — the ingress simply stopped forwarding.
# `./tailscale.sh rearm` cured it every time. A fault we can detect every five
# minutes, with a remedy known to work, should not be waiting on a human to
# read a message: telling the owner their public site is down is worth much
# less than the site not being down.
#
# Spawned DETACHED rather than run inline: rearm takes up to a minute waiting
# on relays, and tick() is called from inside a scanner sweep — blocking there
# would delay signal detection to fix a web page. The next tick (5 min) sees
# the result and the existing recovery path announces it.
PUBLIC_AUTOFIX = os.getenv("PUBLIC_AUTOFIX", "true").strip().lower() \
    in ("1", "true", "yes")
# Capped per hour. If rearm is not curing it, the fault is something else and
# re-running it forever would bury that fact under its own noise.
PUBLIC_AUTOFIX_MAX = int(os.getenv("PUBLIC_AUTOFIX_MAX", "4"))
PUBLIC_AUTOFIX_WINDOW_SEC = 3600
# Consecutive failed checks before the URL counts as down. See the long note at
# the call site: the repair itself causes 30-60s of downtime, so acting on one
# flaky probe let the watchdog manufacture the outages it then reported.
PUBLIC_STRIKES = int(os.getenv("PUBLIC_STRIKES", "2"))
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WATCH_PUBLIC = os.getenv("WATCHDOG_WATCH_PUBLIC", "true").strip().lower() \
    in ("1", "true", "yes")
PUBLIC_PATH = os.getenv("WATCHDOG_PUBLIC_PATH", "/welcome")
PUBLIC_TIMEOUT = float(os.getenv("WATCHDOG_PUBLIC_TIMEOUT", "15"))
# ── new code that isn't running yet ─────────────────────────────────────────
# A stale process is not a broken one, so this is a nudge, not a 🚨: the code
# on disk moved after the process started, and nothing will pick it up until
# someone restarts. Two gates keep it from nagging mid-session:
#   • QUIET_SEC — the changed files must have stopped changing. Otherwise it
#     fires in the middle of a multi-file edit, when half the change is saved.
#   • a dirty git tree suppresses it entirely. Work in progress is not a
#     release; a clean tree is the closest honest signal that a batch is done.
# WATCH_STALE=false turns it off; RESTART_AUTO=true makes it act instead of ask.
WATCH_STALE = os.getenv("WATCHDOG_WATCH_STALE", "true").strip().lower() \
    in ("1", "true", "yes")
RESTART_AUTO = os.getenv("RESTART_AUTO", "false").strip().lower() \
    in ("1", "true", "yes")
STALE_QUIET_SEC = float(os.getenv("RESTART_QUIET_SEC", "600"))
STALE_COOLDOWN_SEC = float(os.getenv("RESTART_NOTICE_COOLDOWN_SEC", "21600"))  # 6h

STATE_FILE = paths.data("watchdog_state.json")
CHECK_SEC = 300
ALERT_COOLDOWN_SEC = 3600
# 📲 The public URL reaches the phone only when it is STILL down this long
# after the outage was confirmed — the auto-repair has had its chance.
PUBLIC_PHONE_AFTER_SEC = int(os.getenv("PUBLIC_PHONE_AFTER_SEC", str(15 * 60)))
LOG_DIR = os.path.join(os.path.dirname(__file__), "logs")
MAX_LOG_BYTES = 10 * 1024 * 1024


def rotate_logs(log_dir: str = None, max_bytes: int = MAX_LOG_BYTES) -> list:
    """Copy-truncate any oversized log so multi-week runs stay bounded
    (run_all.sh only rotates at restart). A plain mv would orphan the >>
    append fds the running processes hold — so copy to .1, then truncate in
    place; O_APPEND writers continue cleanly at the new EOF. The handful of
    lines written between copy and truncate can be lost — acceptable."""
    rotated = []
    d = log_dir or LOG_DIR
    try:
        names = [n for n in os.listdir(d) if n.endswith(".log")]
    except OSError:
        return rotated
    for name in sorted(names):
        path = os.path.join(d, name)
        try:
            if os.path.getsize(path) <= max_bytes:
                continue
            shutil.copyfile(path, path + ".1")
            with open(path, "r+") as f:
                f.truncate(0)
            rotated.append(name)
            print(f"[watchdog] rotated {name} (was over {max_bytes >> 20}MB)")
        except OSError as exc:  # noqa: PERF203 — per-file failure must not stop the rest
            print(f"[watchdog] rotate failed {name}: {exc}")
    return rotated


def _load_state() -> dict:
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:  # noqa: BLE001 — missing/corrupt state = fresh start
        return {}


def _save_state(state: dict) -> None:
    # The temp name carries the PID. BOTH scanners call tick(), and with a
    # shared "<file>.tmp" they raced: each wrote the same temp path, the first
    # os.replace consumed it, and the second died with ENOENT — twice in the
    # S2 log. Harmless in itself (the state is rewritten 5 minutes later), but
    # it aborted the rest of that sweep's watchdog pass, so an alert could be
    # skipped by a coin flip. A per-process temp file cannot collide, and
    # os.replace stays atomic.
    tmp = atomic_io.tmp_path(STATE_FILE)
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(tmp, STATE_FILE)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ── pure helpers (unit-tested) ───────────────────────────────────────────────
def parse_running(ps_output: str, expected=None) -> set:
    """Which EXPECTED script names appear as python processes in ps output."""
    expected = expected or EXPECTED
    found = set()
    for line in ps_output.splitlines():
        if "python" not in line:
            continue
        for name in expected:
            if line.rstrip().endswith(name):
                found.add(name)
    return found


def missing(running: set, expected=None) -> list:
    expected = expected or EXPECTED
    return sorted(n for n in expected if n not in running)


def public_host() -> str:
    """Hostname of the public URL, or '' when none is configured."""
    import config
    base = (os.getenv("PUBLIC_BASE_URL")
            or getattr(config, "PUBLIC_BASE_URL", "") or "").strip()
    return base.split("://")[-1].split("/")[0] if base else ""


def public_ips(host: str) -> list:
    """Relay IPs from PUBLIC DNS. The system resolver returns the 100.x tailnet
    address on this machine, which is the whole reason a local check lies."""
    try:
        out = subprocess.run(["dig", "+short", "@1.1.1.1", host],
                             capture_output=True, text=True, timeout=10).stdout
    except Exception:  # noqa: BLE001
        return []
    return [l.strip() for l in out.splitlines()
            if l.strip() and l.strip()[0].isdigit()][:3]


def _relay_serves(host: str, ip: str, attempts: int = 2) -> bool:
    """One relay, retried once — a single timeout is a blip, not an outage."""
    for _ in range(attempts):
        try:
            r = subprocess.run(
                ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
                 "--max-time", str(int(PUBLIC_TIMEOUT)),
                 "--resolve", f"{host}:443:{ip}",
                 f"https://{host}{PUBLIC_PATH}"],
                capture_output=True, text=True, timeout=PUBLIC_TIMEOUT + 5)
            if r.stdout.strip().startswith("2"):
                return True
        except Exception:  # noqa: BLE001 — retry, then give up on this relay
            continue
    return False


def public_status(host: str = None, ips: list = None) -> dict:
    """{'ok': [ip…], 'bad': [ip…]} for every relay in public DNS."""
    host = public_host() if host is None else host
    if not host:
        return {"ok": [], "bad": []}
    ips = public_ips(host) if ips is None else ips
    out = {"ok": [], "bad": []}
    for ip in ips:
        out["ok" if _relay_serves(host, ip) else "bad"].append(ip)
    return out


def public_reachable(host: str = None, ips: list = None) -> bool:
    """True only when EVERY published relay serves the site.

    This used to accept one relay answering, on the reasoning that Tailscale
    publishes several and a single dead one is not an outage. That reasoning is
    wrong: public DNS hands the client all the A records and it picks whichever
    it likes, so one dead ingress is a coin-flip failure for real visitors, not
    a spare tyre. On 2026-08-05 one of two relays was persistently dead — the
    watchdog reported healthy while a phone off the tailnet got "cannot
    establish a secure connection" about half the time.

    Unknown (no host, no DNS) still returns True: a watchdog that alerts
    because it could not measure is worse than useless.
    """
    host = public_host() if host is None else host
    if not host:
        return True
    ips = public_ips(host) if ips is None else ips
    if not ips:
        return True
    st = public_status(host, ips)
    return not st["bad"]


def stale_due(entries: list, newest_change: float, dirty: bool,
              last_notice: float, now: float) -> bool:
    """Pure gate for the 'new code is waiting' nudge. Split out from the
    sending so the four conditions can be tested without a Telegram token."""
    if not entries:
        return False
    if dirty:                                   # mid-batch — not a release
        return False
    if newest_change and now - newest_change < STALE_QUIET_SEC:
        return False                            # still being edited
    return now - last_notice >= STALE_COOLDOWN_SEC


def stale_tick(state: dict, now: float) -> str:
    """Notice (or auto-restart) for processes running old code. Returns what
    it did, for the log — '' when there was nothing to do."""
    import restart_ctl
    if restart_ctl.in_flight(now=now):
        return ""
    entries = restart_ctl.stale()
    if not stale_due(entries, restart_ctl.newest_change_ts(entries),
                     restart_ctl.tree_dirty(), state.get("stale_notice", 0), now):
        return ""
    state["stale_notice"] = now

    import telegram_utils
    if RESTART_AUTO:
        ok, note = restart_ctl.request("watchdog auto (new code settled)")
        telegram_utils.send_message(f"🔄 偵測到新程式碼，自動重啟中\n\n{note}",
                                    force=True, channel="private")
        return f"auto-restart requested (ok={ok})"

    import tg_commands
    telegram_utils.send_message(
        tg_commands.fmt_stale(entries), force=True, channel="private",
        reply_markup=tg_commands.action_keyboard("restart"))
    return f"stale notice sent ({len(entries)} process(es))"


def autofix_allowed(attempts: list, now: float) -> bool:
    """True while we are still inside this hour's repair budget."""
    if not PUBLIC_AUTOFIX:
        return False
    recent = [t for t in attempts if now - t < PUBLIC_AUTOFIX_WINDOW_SEC]
    return len(recent) < PUBLIC_AUTOFIX_MAX


def prune_attempts(attempts: list, now: float) -> list:
    return [t for t in attempts if now - t < PUBLIC_AUTOFIX_WINDOW_SEC]


def run_autofix(spawn=None) -> bool:
    """Fire ./tailscale.sh rearm and return immediately. start_new_session so
    it is not tied to the scanner's process group — a restart of the stack
    mid-repair must not kill the repair."""
    script = os.path.join(REPO_ROOT, "tailscale.sh")
    if not os.path.isfile(script):
        print(f"[watchdog] autofix skipped — {script} not found")
        return False
    # The repair must not depend on being able to LOG the repair. A missing or
    # unwritable logs/ directory used to abort it entirely — which would leave
    # the public URL dead indefinitely, with the explanation sitting in the one
    # file that could not be opened. Same shape as the auto-heal agent that
    # failed silently for 16 days. Log if we can, run either way.
    log = subprocess.DEVNULL
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        log = open(os.path.join(LOG_DIR, "tailscale_autofix.log"), "a")  # noqa: SIM115
    except OSError as exc:
        print(f"[watchdog] autofix log unavailable ({exc}) — running anyway")
    try:
        runner = spawn or subprocess.Popen
        # Reaped, unlike the restart path's child: this parent ALWAYS survives
        # the repair, so every rearm would otherwise leave a <defunct> child
        # until some later subprocess call in this process happened to sweep it.
        proc_util.reap(
            runner(["/bin/bash", script, "rearm"], cwd=REPO_ROOT,
                   stdout=log, stderr=subprocess.STDOUT,
                   stdin=subprocess.DEVNULL, start_new_session=True))
        return True
    except Exception as exc:  # noqa: BLE001 — a failed repair must not kill the sweep
        print(f"[watchdog] autofix failed to start: {exc}")
        return False


def public_alert_text(pub: dict, fix: str, *, fixing: bool = False,
                      attempts: int = 0) -> str:
    """A half-broken public URL and a dead one need different words.

    "已停止運行" for a partial outage would send the owner looking for a dead
    process while the site is up — and, worse, they would load it, get served
    by the working relay, see it fine and conclude the alert was noise. Say the
    share of visits that fail instead.

    When the repair is already running, the message says so and does NOT print
    a command: handing someone a fix that is executing right now invites them
    to run a second copy of it."""
    bad, ok = pub["bad"], pub["ok"]
    total = len(bad) + len(ok)
    tail = (f"🔧 已自動重新註冊（今天第 {attempts} 次），約 1 分鐘後生效，"
            f"好了會再通知你。" if fixing else f"修復:  {fix}")
    if ok:
        pct = round(100 * len(bad) / total)
        return (f"⚠️ 看門狗: {PUBLIC_LABEL} 只有一半在服務\n"
                f"{len(bad)}/{total} 個中繼沒有回應 ({'、'.join(bad)})。\n"
                f"瀏覽器會自己挑一個，所以大約 {pct}% 的連線會出現「無法建立安全連線」。\n"
                f"你自己開可能是好的 — 那只代表你剛好挑到活的那個。\n"
                f"{tail}")
    return (f"🚨 看門狗: {PUBLIC_LABEL} 完全連不上\n"
            f"{total} 個中繼都沒有回應。對外的網頁和 LINE webhook 現在都是斷的。\n"
            f"{tail}")


def tunnel_running(ps_output: str) -> bool:
    """Is the cloudflared quick-tunnel process alive? Its command line doesn't
    end in a bare script name like the EXPECTED python scripts (it's
    'cloudflared tunnel --url ...'), so this checks its own pattern rather
    than reusing parse_running."""
    return any("cloudflared tunnel" in line for line in ps_output.splitlines())


# ── orchestration ────────────────────────────────────────────────────────────
def _ps() -> str:
    return subprocess.run(["ps", "-ax", "-o", "command"],
                          capture_output=True, text=True, timeout=10).stdout


LOCK_FILE = STATE_FILE + ".lock"


@contextlib.contextmanager
def _tick_lock():
    """Exclusive, non-blocking. Yields True to exactly one process at a time.

    BOTH scanners call tick(), which _save_state already knew — it carries a
    PID in its temp name because they collided there and one died with ENOENT.
    That fixed the file-level symptom and left the transaction-level race: a
    tick is load → probe the relays over the network (tens of seconds) → save,
    so the process that loads first and saves last silently discards everything
    the other one recorded in between.

    What that cost: `public_fix`, the list of repair attempts, is how
    autofix_allowed() enforces an hourly budget on `tailscale.sh rearm`. The
    entries kept being clobbered, so the budget never accumulated — 2026-08-14
    logged "auto-rearm #1" three times in 36 minutes when it should have read
    #1, #2, #3. rearm runs `serve reset`, which takes the site DOWN for 30-60s,
    and two of them racing is a good way to land in the half-registered state
    where one relay serves and the other does not (~50% of visits fail). The
    watchdog was, again, manufacturing a share of the outages it reported.

    Non-blocking on purpose: if the other scanner is mid-tick there is nothing
    useful to add by waiting, and a scanner sweep must never block on one.
    """
    try:
        fh = open(LOCK_FILE, "w")
    except OSError:                    # cannot lock → behave as before
        yield True
        return
    try:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:                # someone else is ticking
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
    finally:
        fh.close()


def tick(self_name: str) -> list:
    """Called from a scanner sweep. Returns the names alerted this call."""
    with _tick_lock() as mine:
        if not mine:
            return []
        return _tick(self_name)


# ── stale data: a process that is alive but no longer producing ─────────────
# A hung sweep keeps its process in the table, so the process check above
# calls it healthy. The watchdog runs in BOTH scanners, so S3 can see S2 stop.
# name -> (file, timestamp key, max age seconds, label)
FEEDS = {
    "feed:s2_sweep": ("strategy2_signals.json", "generated_at", 1200.0, "S2 掃描資料停止更新"),
}


def stale_feeds(now: float, base: str = None) -> list:
    # the feeds are data files (paths.data); `base` is for tests' own folder
    out = []
    for name, (fn, key, max_age, _label) in FEEDS.items():
        try:
            with open(os.path.join(base, fn) if base else paths.data(fn), encoding="utf-8") as f:
                ts = float((json.load(f) or {}).get(key) or 0)
        except (OSError, ValueError):
            continue                        # unreadable = unknown, never "stale"
        if ts and now - ts > max_age:
            out.append(name)
    return out


def bybit_key_problem() -> str:
    """'' when the keyed Bybit client answers an account call, else why not, in
    words. A network error or a Bybit outage is NOT "your key expired" and must
    never be reported as one — only Bybit's own refusal codes count."""
    try:
        import strategy3_exec as X
        X.keyed().fetch_balance()
        return ""
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        return next((why for code, why in _KEY_REFUSALS if code in msg), "")


def _phone(stage: str, name: str, since: float = None, **kw) -> None:
    """📲 The same alert to the owner's phone, in words (phone_notes): WHAT
    stopped, WHEN, and what is already being done — and on recovery, for how
    long it was down. A phone that is off or unsubscribed costs nothing; this
    never raises into the watchdog."""
    try:
        import phone_notes
        if stage == "down":
            phone_notes.watchdog_down(name, since, **kw)
        else:
            phone_notes.watchdog_up(name, since)
    except Exception as exc:  # noqa: BLE001
        print(f"[watchdog] phone push failed: {exc}")


def _tick(self_name: str) -> list:
    now = time.time()
    state = _load_state()
    if now - state.get("last_check", 0) < CHECK_SEC:
        return []
    state["last_check"] = now

    rotate_logs()                                # bounded logs, same 5-min cadence
    try:
        # Temp files are uniquely named now (atomic_io), so one orphaned by a
        # write that died mid-way is never overwritten by the next save.
        _here = os.path.dirname(os.path.abspath(__file__))
        import paths
        gone = atomic_io.sweep_stale([_here, paths.DATA_DIR, paths.INSTANCE_DIR])
        if gone:
            print(f"[watchdog] removed {len(gone)} stale temp file(s)")
    except Exception as exc:  # noqa: BLE001 — housekeeping never stops the sweep
        print(f"[watchdog] temp sweep failed: {exc}")

    try:
        ps_text = _ps()
        running = parse_running(ps_text)
    except Exception as exc:  # noqa: BLE001 — a ps failure must not kill the sweep
        print(f"[watchdog] ps failed: {exc}")
        _save_state(state)
        return []
    running.add(self_name)                       # we are obviously alive
    down = missing(running)
    # Only while the producer itself is alive — a dead S2 is already "down",
    # and "its data is stale" on top would be the same fact twice.
    if "strategy2_scanner.py" not in down:
        down = [*down, *stale_feeds(now)]
    if WATCH_TUNNEL and not tunnel_running(ps_text):
        down = [*down, TUNNEL_KEY]
    # Measured ONCE and reused for the message — probing again to describe the
    # fault would double the curl round-trips and could describe a different
    # moment than the one that raised the alert.
    pub = None
    if WATCH_PUBLIC:
        _host = public_host()
        _ips = public_ips(_host) if _host else []
        if _host and _ips:                       # unknown ≠ down
            pub = public_status(_host, _ips)
            # ── CONFIRM BEFORE ACTING (2026-08-13) ──────────────────────────
            # A single failed probe used to be enough to both alert AND
            # re-arm. Both were wrong, and the re-arm was the expensive one:
            # `rearm` runs `serve reset` and takes the site down for 30-60s
            # while the relays re-register. So one flaky probe — a DNS hiccup,
            # a 15s timeout on a loaded Mac, a relay mid-rotation — triggered a
            # repair that CAUSED a real outage, and the owner got a 🚨 for it.
            # The watchdog was manufacturing a share of the events it reported.
            #
            # Two consecutive failed checks (~5 min apart) before anything
            # happens. A genuine outage is still caught within ~10 minutes and
            # still repaired unattended; a blip now costs nothing and says
            # nothing. The strictly-worse alternative is what was there before.
            strikes = int(state.get("public_strikes") or 0)
            if pub["bad"]:
                strikes += 1
                if strikes >= PUBLIC_STRIKES:
                    down = [*down, PUBLIC_KEY]
                else:
                    print(f"[watchdog] public URL failed probe {strikes}/"
                          f"{PUBLIC_STRIKES} — confirming before acting")
            else:
                strikes = 0
            state["public_strikes"] = strikes

    key_why = ""
    if WATCH_BYBIT_KEY:
        ks = state.get("bybit_key") or {}
        if now - float(ks.get("ts") or 0) >= KEY_CHECK_SEC or float(ks.get("ts") or 0) < _STARTED:
            ks = {"ts": now, "why": bybit_key_problem()}
            state["bybit_key"] = ks
        key_why = ks.get("why") or ""
        if key_why:
            down = [*down, BYBIT_KEY]

    import telegram_utils
    alerted = []
    last_alert = state.get("last_alert") or {}
    was_down = set(state.get("down") or [])
    # When each problem STARTED, so the recovery can say how long it lasted.
    down_since = {k: v for k, v in (state.get("down_since") or {}).items() if k in was_down}
    for name in down:
        down_since.setdefault(name, now)

    # Repair BEFORE alerting, so the message can say a fix is already running
    # instead of handing the owner a command we were about to run anyway.
    # Attempted on every tick the URL is down (not on the 1h alert cadence) —
    # five minutes of downtime is the target, not an hour.
    attempts = prune_attempts(state.get("public_fix") or [], now)
    fixing = False
    if PUBLIC_KEY in down and autofix_allowed(attempts, now):
        fixing = run_autofix()
        if fixing:
            attempts.append(now)
            print(f"[watchdog] public URL down — auto-rearm #{len(attempts)} started")
    state["public_fix"] = attempts

    def _label(name):
        if name == BYBIT_KEY:
            return BYBIT_LABEL
        if name in FEEDS:
            return FEEDS[name][3]
        return EXPECTED.get(name, PUBLIC_LABEL if name == PUBLIC_KEY else TUNNEL_LABEL)

    for name in down:
        cooldown = KEY_ALERT_COOLDOWN_SEC if name == BYBIT_KEY else ALERT_COOLDOWN_SEC
        if now - last_alert.get(name, 0) >= cooldown:
            last_alert[name] = now
            alerted.append(name)
            fix = (TUNNEL_FIX if name == TUNNEL_KEY else
               PUBLIC_FIX if name == PUBLIC_KEY else "./run_all.sh bg")
            # channel="private": send_message() defaults to "alerts", which
            # is a PUBLIC group topic. "restart with ./run_all.sh bg" is an
            # instruction only the owner can act on, and it advertises the
            # stack to everyone who joined via the invite link.
            telegram_utils.send_message(
                public_alert_text(pub, fix, fixing=fixing, attempts=len(attempts))
                if name == PUBLIC_KEY and pub else
                (f"🔑 Bybit API 金鑰{key_why}：下單、帳戶頁、跟單都停了 —— 訊號和看板照常"
                 f"（公開行情不需要金鑰）。\n修復：Bybit → API 管理 建新金鑰（綁定這台 Mac 的 IP "
                 f"就不會過期）→ 更新 app/.env 的 BYBIT_API_KEY / BYBIT_API_SECRET → 重啟。")
                if name == BYBIT_KEY else
                f"🚨 看門狗: {name} ({_label(name)}) 已停止運行!\n重啟:  {fix}",
                force=True, channel="private")
            print(f"[watchdog] ALERT: {name} is down")
    # 📲 THE PHONE HEARS ONLY WHAT NEEDS THE OWNER (2026-10-05). The public URL
    # dropped and self-repaired every 1-4 hours — rearm, back within 5 minutes
    # — so the phone was sent 29 outage/recovery notices in 3 days for outages
    # nobody had to touch (Apple refused every one, see web_push.topic_token;
    # fixing that alone would have delivered the noise). A stopped process
    # still goes out at once, once per outage: rare, and real. The public URL
    # goes out only when it is STILL down PUBLIC_PHONE_AFTER_SEC after it was
    # confirmed. A recovery is pushed only for an outage that was. Telegram
    # keeps the full record above.
    phoned = {k for k in (state.get("phoned") or []) if k in was_down}
    for name in down:
        if name in phoned:
            continue
        if name == PUBLIC_KEY and now - down_since.get(name, now) < PUBLIC_PHONE_AFTER_SEC:
            continue
        _phone("down", name, down_since.get(name, now),
               public=pub if name == PUBLIC_KEY else None, fixing=fixing)
        phoned.add(name)
    # Recovery is only claimable for things still being WATCHED. Turning a
    # check off drops its name from `down`, which is indistinguishable from the
    # thing coming back — and on 2026-08-03 that sent a "✅ cloudflared 已恢復
    # 運行" for a tunnel that had been retired, at the moment its check was
    # disabled. Unwatched names leave the state silently.
    watched = (set(EXPECTED) | set(FEEDS) | ({TUNNEL_KEY} if WATCH_TUNNEL else set())
               | ({PUBLIC_KEY} if WATCH_PUBLIC else set())
               | ({BYBIT_KEY} if WATCH_BYBIT_KEY else set()))
    for name in sorted(was_down - set(down)):
        if name not in watched:
            last_alert.pop(name, None)
            print(f"[watchdog] no longer watching {name} — dropped, not announced")
            continue
        telegram_utils.send_message(
            f"✅ 看門狗: {name} ({_label(name)}) 已恢復運行",
            force=True, channel="private")
        if name in phoned:
            _phone("up", name, down_since.pop(name, None))
            phoned.discard(name)
        else:
            down_since.pop(name, None)
        print(f"[watchdog] recovered: {name}")

    # New code waiting to run. Deliberately after the down/recovery pass and
    # skipped while anything is down — "S2 is dead" and "S2 is a version
    # behind" arriving together would bury the one that matters.
    if WATCH_STALE and not down:
        try:
            did = stale_tick(state, now)
            if did:
                print(f"[watchdog] {did}")
        except Exception as exc:  # noqa: BLE001 — a nudge must not kill the sweep
            print(f"[watchdog] stale check failed: {exc}")

    state["down"] = down
    state["down_since"] = {k: v for k, v in down_since.items() if k in down}
    state["phoned"] = sorted(n for n in phoned if n in down)
    state["last_alert"] = last_alert
    _save_state(state)
    return alerted
