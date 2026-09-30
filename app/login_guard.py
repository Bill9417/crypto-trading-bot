"""
🔐 Login guard — password guessing made slow and loud, without letting a
stranger lock the owner out of their own phone.

WHAT WAS THERE until 2026-10-01: 8 failures per IP in 15 minutes, in memory.
It was weaker than it looked, for three reasons.
  · EVERY VISITOR HAD THE SAME IP. The site is reached through the Tailscale
    Funnel, which puts the visitor's address in X-Forwarded-For, and waitress
    throws that header away unless it is told the proxy is trusted. So every
    login in app.log read ip=127.0.0.1, and the "per-IP" limit was one shared
    counter: eight wrong guesses from anyone locked EVERYONE out, the owner
    included, and one attacker looked the same as all visitors together.
    (Fixed where waitress starts: trusted_proxy.)
  · It forgot everything on restart, and this stack restarts several times a
    day. Each restart handed an attacker a fresh allowance.
  · Nothing counted per ACCOUNT, so many addresses could keep working one
    username.

WHAT IT DOES NOW. Four counters over a 15-minute window:
  · per address   IP_MAX failures → that address waits 15 min, doubling on
                  each repeat within a day, at most 24 h;
  · per account   ACCT_MAX failures from devices that have never signed in to
                  it → the account is closed to NEW devices, same backoff;
  · per device    a device that HAS signed in holds a signed "remembered
                  device" cookie for that account, and is judged only on its
                  own failures (DEVICE_MAX). No stranger's guessing can lock
                  the owner out of their own phone — OWASP's device-cookie
                  scheme. A password change forgets every remembered device.
  · everything    SPRAY_MAX failures in the window, from anywhere, is a spray:
                  new devices wait 15 minutes and the owner is told once.
A blocked attempt is refused BEFORE the password hash runs, so a flood costs
almost nothing. Every other attempt runs exactly one hash, real or dummy, so
the answer time does not reveal whether a username exists, and the lock
applies to unknown usernames too, so the lock does not reveal it either.

State lives in instance/login_guard.json, so it survives restarts. The suite
never reads or writes that file.
"""
import json
import os
import secrets
import sys
import threading
import time

import atomic_io

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "instance", "login_guard.json")
_DEFAULT_STATE_FILE = STATE_FILE

WINDOW = 15 * 60
IP_MAX = int(os.getenv("LOGIN_IP_MAX", "10"))
ACCT_MAX = int(os.getenv("LOGIN_ACCOUNT_MAX", "5"))
DEVICE_MAX = int(os.getenv("LOGIN_DEVICE_MAX", "10"))
SPRAY_MAX = int(os.getenv("LOGIN_SPRAY_MAX", "60"))
BASE_BLOCK = 15 * 60
MAX_BLOCK = 24 * 3600
STRIKE_MEMORY = 24 * 3600          # a clean day forgets the doubling
MAX_KEYS = 5000                    # per map; a spray of random names is bounded
RECENT_KEEP = 200
DEVICE_COOKIE = "wolf_dev"
DEVICE_MAX_AGE = 180 * 86400
_DEVICE_SALT = "wolf-remembered-device"

_LOCK = threading.RLock()
_state = None


def _live() -> bool:
    """False under pytest unless a test pointed STATE_FILE somewhere else."""
    return "pytest" not in sys.modules or STATE_FILE != _DEFAULT_STATE_FILE


def _blank() -> dict:
    return {"ip": {}, "acct": {}, "dev": {}, "spray": {"f": [], "until": 0},
            "epoch": {}, "weak": {}, "alerts": {}, "recent": []}


def _mtime() -> float:
    try:
        return os.path.getmtime(STATE_FILE)
    except OSError:
        return 0.0


def _load() -> dict:
    """The state, re-read whenever the file changed under us. The web
    process holds it in memory, but set_password.py is a SEPARATE process: a
    password reset from the command line must reach the running site (forget
    the account's remembered devices, lift its must-change flag) instead of
    being overwritten by the site's next save."""
    global _state
    if (_state is not None and _state.get("_path") == STATE_FILE
            and (not _live() or _state.get("_mtime") == _mtime())):
        return _state
    st = _blank()
    if _live():
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                d = json.load(f)
            for k, v in st.items():
                if isinstance(d, dict) and isinstance(d.get(k), type(v)):
                    st[k] = d[k]
        except (OSError, ValueError):
            pass
    st["_path"] = STATE_FILE
    st["_mtime"] = _mtime()
    _state = st
    return st


def _save() -> None:
    if not _live() or _state is None:
        return
    data = {k: v for k, v in _state.items() if not k.startswith("_")}
    try:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        tmp = atomic_io.tmp_path(STATE_FILE)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, STATE_FILE)
        _state["_mtime"] = _mtime()
    except OSError as exc:
        print(f"[login-guard] save failed: {exc}")


def reset_for_tests() -> None:
    global _state
    _state = None


def _ukey(username) -> str:
    return str(username or "").strip().lower()[:64]


def mask(username) -> str:
    n = str(username or "")
    return (n[:2] + "***") if n else "(blank)"


# ── the counters ────────────────────────────────────────────────────────────
def _recent_fails(e: dict, now: float) -> list:
    return [t for t in (e.get("f") or []) if now - t < WINDOW]


def _fail(m: dict, key: str, limit: int, now: float):
    """Count one failure; returns the block end when this one set a block."""
    e = m.setdefault(key, {"f": [], "until": 0, "strikes": 0, "last_block": 0})
    e["f"] = _recent_fails(e, now) + [now]
    e["last"] = now
    if len(e["f"]) >= limit and e.get("until", 0) <= now:
        if now - float(e.get("last_block") or 0) > STRIKE_MEMORY:
            e["strikes"] = 0
        e["strikes"] = int(e.get("strikes") or 0) + 1
        e["until"] = now + min(MAX_BLOCK, BASE_BLOCK * 2 ** (e["strikes"] - 1))
        e["last_block"] = now
        e["f"] = []
        return e["until"]
    return None


def _prune(st: dict, now: float) -> None:
    for name in ("ip", "acct", "dev"):
        m = st[name]
        for k in [k for k, e in m.items()
                  if e.get("until", 0) <= now and not _recent_fails(e, now)
                  and now - float(e.get("last_block") or 0) > STRIKE_MEMORY]:
            del m[k]
        if len(m) > MAX_KEYS:                       # oldest activity goes first
            for k in sorted(m, key=lambda k: m[k].get("last") or 0)[:len(m) - MAX_KEYS]:
                del m[k]
    st["recent"] = st["recent"][-RECENT_KEEP:]


def _note(st, now, ip, username, outcome, why="") -> None:
    st["recent"].append({"ts": round(now, 1), "ip": ip, "u": mask(username),
                         "outcome": outcome, "why": why})


def check(ip: str, username, device: str = None, now: float = None) -> dict:
    """May this attempt run the password check at all? {"ok"} or
    {"ok": False, "wait": seconds, "why": "device|ip|account|spray"}."""
    now = now if now is not None else time.time()
    with _LOCK:
        st = _load()
        if device:
            e = st["dev"].get(device) or {}
            if e.get("until", 0) > now:
                return {"ok": False, "wait": int(e["until"] - now), "why": "device"}
            return {"ok": True}
        for name, key in (("ip", ip), ("acct", _ukey(username))):
            e = st[name].get(key) or {}
            if e.get("until", 0) > now:
                return {"ok": False, "wait": int(e["until"] - now),
                        "why": "ip" if name == "ip" else "account"}
        if st["spray"].get("until", 0) > now:
            return {"ok": False, "wait": int(st["spray"]["until"] - now), "why": "spray"}
        return {"ok": True}


_last_refused_save = {"t": 0.0}


def refused(ip: str, username, why: str, now: float = None) -> None:
    """Log an attempt that check() turned away (no counter moves).

    Cheap by design, because this is the path a flood takes: repeats from the
    same address and name collapse into one counted line, and the file is
    written at most every 5 seconds."""
    now = now if now is not None else time.time()
    with _LOCK:
        st = _load()
        last = st["recent"][-1] if st["recent"] else {}
        if last.get("outcome") == "blocked" and last.get("ip") == ip and last.get("u") == mask(username):
            last["n"] = int(last.get("n") or 1) + 1
            last["ts"] = round(now, 1)
        else:
            _note(st, now, ip, username, "blocked", why)
        if now - _last_refused_save["t"] >= 5:
            _last_refused_save["t"] = now
            _prune(st, now)
            _save()


def failure(ip: str, username, device: str = None, exists: bool = False,
            now: float = None) -> list:
    """Count a wrong password. Returns the events it set off:
    [{"kind": "ip"|"account"|"device"|"spray", "until": ts, ...}]."""
    now = now if now is not None else time.time()
    events = []
    with _LOCK:
        st = _load()
        if device:
            until = _fail(st["dev"], device, DEVICE_MAX, now)
            if until:
                events.append({"kind": "device", "until": until, "user": mask(username)})
        else:
            until = _fail(st["ip"], ip, IP_MAX, now)
            if until:
                events.append({"kind": "ip", "until": until, "ip": ip})
            until = _fail(st["acct"], _ukey(username), ACCT_MAX, now)
            if until:
                events.append({"kind": "account", "until": until, "user": mask(username),
                               "exists": bool(exists), "ip": ip})
        sp = st["spray"]
        sp["f"] = [t for t in sp.get("f") or [] if now - t < WINDOW] + [now]
        if len(sp["f"]) >= SPRAY_MAX and sp.get("until", 0) <= now:
            ips = {r.get("ip") for r in st["recent"][-SPRAY_MAX:]}
            sp["until"] = now + BASE_BLOCK
            sp["f"] = []
            events.append({"kind": "spray", "until": sp["until"], "n": SPRAY_MAX, "ips": len(ips)})
        _note(st, now, ip, username, "fail",
              ("known device" if device else "") + (" · no such user" if not exists else ""))
        _prune(st, now)
        _save()
    return events


def success(ip: str, username, device: str = None, now: float = None) -> None:
    """A correct password. Clears the address's and the device's count — NOT
    the account's: an attacker working the account from elsewhere must not
    get a fresh allowance because the owner signed in."""
    now = now if now is not None else time.time()
    with _LOCK:
        st = _load()
        e = st["ip"].get(ip)
        if e and e.get("until", 0) <= now:
            e["f"] = []
        if device and device in st["dev"]:
            st["dev"][device]["f"] = []
        _note(st, now, ip, username, "ok", "known device" if device else "new device")
        _prune(st, now)
        _save()


def unlock(username=None, ip: str = None) -> bool:
    """Admin: lift a block now."""
    with _LOCK:
        st = _load()
        hit = False
        if username is not None and _ukey(username) in st["acct"]:
            del st["acct"][_ukey(username)]
            hit = True
        if ip and ip in st["ip"]:
            del st["ip"][ip]
            hit = True
        if hit:
            _save()
        return hit


def should_alert(key: str, gap: float = 3600, now: float = None) -> bool:
    """At most one phone alert per key per `gap` — an attack is one fact."""
    now = now if now is not None else time.time()
    with _LOCK:
        st = _load()
        if now - float(st["alerts"].get(key) or 0) < gap:
            return False
        st["alerts"][key] = now
        for k in [k for k, t in st["alerts"].items() if now - t > 7 * 86400]:
            del st["alerts"][k]
        _save()
        return True


# ── remembered devices ──────────────────────────────────────────────────────
def _serializer(secret: str):
    from itsdangerous import URLSafeTimedSerializer
    return URLSafeTimedSerializer(secret, salt=_DEVICE_SALT)


def epoch(user_id) -> int:
    with _LOCK:
        return int(_load()["epoch"].get(str(user_id)) or 0)


def read_device(cookie: str, secret: str):
    if not cookie:
        return None
    try:
        d = _serializer(secret).loads(cookie, max_age=DEVICE_MAX_AGE)
    except Exception:  # noqa: BLE001 — forged, expired or old: simply not remembered
        return None
    if not isinstance(d, dict) or not isinstance(d.get("d"), str) or not isinstance(d.get("a"), dict):
        return None
    return d


def device_for(cookie: str, secret: str, user_id) -> str:
    """This device's id when it is remembered for THIS account, else None."""
    d = read_device(cookie, secret)
    if not d or user_id is None:
        return None
    if d["a"].get(str(user_id)) != epoch(user_id):
        return None                           # remembered before a password change
    return d["d"]


def remember(cookie: str, secret: str, user_id) -> str:
    """The cookie value remembering this device for `user_id` (keeps the
    device's other accounts, at most eight)."""
    d = read_device(cookie, secret) or {"d": secrets.token_hex(12), "a": {}}
    d["a"][str(user_id)] = epoch(user_id)
    if len(d["a"]) > 8:
        d["a"] = dict(list(d["a"].items())[-8:])
    return _serializer(secret).dumps(d)


# ── passwords that must change ──────────────────────────────────────────────
def flag_weak(user_id, code: str) -> None:
    with _LOCK:
        st = _load()
        if st["weak"].get(str(user_id)) != code:
            st["weak"][str(user_id)] = code
            _save()


def weak(user_id):
    """The reason code when this account must change its password, else None."""
    with _LOCK:
        return _load()["weak"].get(str(user_id))


def password_changed(user_id) -> None:
    """Forget every remembered device for this account and clear the flag."""
    with _LOCK:
        st = _load()
        st["epoch"][str(user_id)] = int(st["epoch"].get(str(user_id)) or 0) + 1
        st["weak"].pop(str(user_id), None)
        _save()


# ── what /health and /admin/users show ─────────────────────────────────────
def locked_until(username, now: float = None) -> float:
    """When this account opens to new devices again (0 = open now)."""
    now = now if now is not None else time.time()
    with _LOCK:
        e = _load()["acct"].get(_ukey(username)) or {}
        return e["until"] if e.get("until", 0) > now else 0



def status(now: float = None) -> dict:
    now = now if now is not None else time.time()
    with _LOCK:
        st = _load()
        blocks = lambda m: sorted(  # noqa: E731
            ({"key": k, "until": e["until"], "strikes": e.get("strikes", 0)}
             for k, e in m.items() if e.get("until", 0) > now),
            key=lambda x: -x["until"])
        fails = sum(1 for r in st["recent"] if r["outcome"] == "fail" and now - r["ts"] < 86400)
        return {
            "ips": blocks(st["ip"]),
            "accounts": [dict(b, key=mask(b["key"])) for b in blocks(st["acct"])],
            "spray_until": st["spray"].get("until", 0) if st["spray"].get("until", 0) > now else 0,
            "fails_24h": fails,
            "recent": list(reversed(st["recent"][-25:])),
            "weak": dict(st["weak"]),
            "limits": {"ip": IP_MAX, "account": ACCT_MAX, "device": DEVICE_MAX,
                       "spray": SPRAY_MAX, "window_min": WINDOW // 60},
        }
