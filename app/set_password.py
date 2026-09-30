#!/usr/bin/env python
"""
set_password.py — change a web-login password, and audit for weak ones.

WHY THIS EXISTS: the dashboard used to sit behind an obscure Cloudflare
quick-tunnel URL that rotated on every restart, so a guessable password was
survivable through sheer obscurity. It now lives on a PERMANENT public HTTPS
address (Tailscale Funnel). An audit on 2026-08-02 found an admin account
whose username and password were both "1" — anyone who found the URL and
tried the most obvious credential in existence would have got full admin:
real Binance and Bybit balances, open positions, the close-position button,
the live-strategy switch, and other members' encrypted API keys.

    python set_password.py --audit              # list weak accounts
    python set_password.py <username>           # change a password (prompted)
    python set_password.py <username> --demote   # drop admin rights

Nothing here touches trading. It only writes the users table.
"""
import atomic_io
import argparse
import getpass
import hashlib
import json
import os
import re
import sys

# Passwords that make a public login page a formality. Not exhaustive — it is
# the "would a stranger guess this in ten tries" list, which is the bar that
# actually matters for an internet-facing box.
TRIVIAL = {
    "1", "2", "3", "12", "123", "1234", "12345", "123456", "1234567", "12345678",
    "0000", "1111", "2222", "password", "password1", "password123", "passwd",
    "admin", "admin123", "root", "test", "guest", "user", "letmein", "qwerty",
    "abc123", "111111", "000000", "1q2w3e", "iloveyou", "welcome", "monkey",
    "dragon", "wolf", "scanner", "wolfscanner", "wolfman", "trading", "crypto",
}
MIN_LEN = 12


# Answers already paid for, keyed by (username, hash) — see weak_reason.
_WEAK_CACHE: dict = {}
_WEAK_CACHE_MAX = 512

# …and the NEGATIVE answers, kept across restarts. The in-memory cache above
# dies with the process, and the web restarts several times a day, so the
# first /health after each one re-ran the whole audit: measured 2026-09-28,
# 10.9 of an 11.3 s cold load. Only "verified NOT weak" is stored, and only as
# sha256(username, hash): the file holds no password, no hash and no username,
# and a changed password is a new digest that is audited from scratch. A weak
# account is never stored, so it is re-found on every cold start.
NOT_WEAK_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "instance", "not_weak_audit.json")
_DEFAULT_NOT_WEAK_FILE = NOT_WEAK_FILE


def _not_weak_path():
    # A test never writes the production file — only a path it chose itself.
    if "pytest" in sys.modules and NOT_WEAK_FILE == _DEFAULT_NOT_WEAK_FILE:
        return None
    return NOT_WEAK_FILE


def _digest(username: str, password_hash: str) -> str:
    return hashlib.sha256(f"{username}\0{password_hash}".encode("utf-8")).hexdigest()


def _not_weak_load() -> list:
    p = _not_weak_path()
    if not p:
        return []
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    return [x for x in d if isinstance(x, str)] if isinstance(d, list) else []


def _not_weak_add(digest: str) -> None:
    p = _not_weak_path()
    if not p:
        return
    keep = [x for x in _not_weak_load() if x != digest][-(_WEAK_CACHE_MAX - 1):]
    tmp = atomic_io.tmp_path(p)
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(keep + [digest], f)
        os.replace(tmp, p)
    except OSError:
        pass                                   # a cache that cannot write is just slower


def weak_reason(username: str, password_hash: str) -> str | None:
    """Why this account is weak, or None. Checks the hash against the trivial
    list plus username-derived guesses — never needs the plaintext.

    Memoised on (username, hash), because a password hash is deliberately
    expensive to check and this runs ~44 candidates against EVERY user. On
    /health that was 101 scrypt verifications and 7.3 seconds of CPU per page
    load — on a box whose real job is running a live trading engine, and on a
    page built to be refreshed. Membership grows with copy-trading, so the cost
    was linear in users and rising.

    Caching cannot weaken the audit: the hash IS the cache key, so changing a
    password changes the key and the answer is recomputed from scratch. There is
    no staleness window to reason about — a hash that has not changed cannot
    have a different answer.
    """
    from werkzeug.security import check_password_hash
    key = (username or "", password_hash or "")
    if key in _WEAK_CACHE:
        return _WEAK_CACHE[key]
    digest = _digest(*key)
    if password_hash and digest in _not_weak_load():
        _WEAK_CACHE[key] = None
        return None

    u = (username or "").lower()
    candidates = TRIVIAL | {u, u + "1", u + "123", u + u, u + "2026", u + "!"}
    result = None
    for c in candidates:
        try:
            if check_password_hash(password_hash, c):
                # WHAT KIND of guess, never the guess itself: this string is
                # shown on /health and /admin/users, and printing it there put
                # a working password on a web page.
                kind = ("the same as the username" if c == u else
                        "the username plus a suffix" if u and c.startswith(u) else
                        "on the common-password list")
                result = f"password is {kind} — guessable in seconds"
                break
        except Exception:  # noqa: BLE001 — a malformed hash is its own problem
            result = "password hash is unreadable"
            break

    if len(_WEAK_CACHE) >= _WEAK_CACHE_MAX:      # bounded; old hashes are dead keys
        _WEAK_CACHE.clear()
    _WEAK_CACHE[key] = result
    if result is None and password_hash:
        _not_weak_add(digest)
    return result


_ROWS = ("1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm", "qwertyuiopasdfghjklzxcvbnm",
         "1qaz2wsx3edc4rfv5tgb", "abcdefghijklmnopqrstuvwxyz")


def _one_run(seg: str) -> bool:
    if len(seg) <= 2 or len(set(seg)) <= 2:
        return True
    for row in _ROWS:
        for seq in (row * 3, row[::-1] * 3):
            if seg in seq:
                return True
    return False


def _is_run(low: str) -> bool:
    """A straight run (123456…, abcdef…, qwerty…), a repeat (aaaa…), or two
    or three of those glued together (abcd1234, qwerty123, aaa111)."""
    if _one_run(low):
        return True
    segs = re.findall(r"[a-z]+|[0-9]+|[^a-z0-9]+", low)
    return len(segs) <= 3 and all(_one_run(x) for x in segs)


# Reasons, both languages: every caller shows them to a person.
_WHY = {
    "short": ("至少要 {n} 個字元", "use at least {n} characters"),
    "tiny": ("太短，幾秒就猜得到", "too short — guessable in seconds"),
    "common": ("是常見密碼，一定會先被猜", "on the common-password list"),
    "username": ("包含帳號名稱", "contains the username"),
    "run": ("是連續或重複的字元（123456、qwerty、aaaa…）", "a run or a repeat (123456, qwerty, aaaa…)"),
    "digits": ("只有數字時至少要 16 位，或加上英文字母", "digits only — use 16 or more, or add letters"),
}


def _why(code: str) -> dict:
    zh, en = _WHY[code]
    return {"code": code, "zh": zh.format(n=MIN_LEN), "en": en.format(n=MIN_LEN)}


def guessable(username: str, password: str) -> dict | None:
    """Would a stranger get this in a handful of tries? Checked on the
    PLAINTEXT at login (the one moment it exists), and deliberately narrower
    than the rule for new passwords: a decent 10-character password is below
    the new-password bar but is not a reason to lock anyone out."""
    pw = password or ""
    u = (username or "").strip().lower()
    low = pw.lower()
    if len(pw) < 8:
        return _why("tiny")
    if low in TRIVIAL:
        return _why("common")
    if u and (low == u or (low.startswith(u) and re.fullmatch(r"[0-9!@#$%^&*._-]*", low[len(u):]))
              or (len(u) >= 3 and u in low and len(low) < len(u) + 6)):
        return _why("username")            # the name, or the name + a short tail
    if _is_run(low):
        return _why("run")
    return None


def problem(username: str, password: str) -> dict | None:
    """Why this new password is not good enough, or None. ONE rule for the
    CLI, /password, and an admin creating or resetting an account — the two
    guessable accounts found on 2026-09-28 were made through a form with no
    rule at all."""
    g = guessable(username, password)
    if g:
        return g
    pw = password or ""
    u = (username or "").strip().lower()
    if len(u) >= 3 and u in pw.lower():
        return _why("username")
    if len(pw) < MIN_LEN:
        return _why("short")
    if pw.isdigit() and len(pw) < 16:
        return _why("digits")
    return None


def audit(app, User) -> int:
    with app.app_context():
        users = User.query.all()
        bad = []
        for u in users:
            r = weak_reason(u.username, u.password)
            tag = "ADMIN" if u.is_admin else "member"
            if r:
                bad.append(u)
                print(f"  ✗ {u.username!r:<14} [{tag}]  {r}")
            else:
                print(f"  ✓ {u.username!r:<14} [{tag}]  not in the guessable set")
        print()
        if bad:
            print(f"{len(bad)} of {len(users)} accounts are trivially guessable.")
            print("This site is reachable from the public internet — fix now:")
            for u in bad:
                print(f"    python set_password.py {u.username}")
            return 1
        print(f"All {len(users)} accounts cleared the guessable-password check.")
        return 0


def change(app, db, User, username: str, demote: bool) -> int:
    from werkzeug.security import generate_password_hash
    with app.app_context():
        user = User.query.filter_by(username=username).first()
        if not user:
            print(f"No such user: {username!r}")
            return 1
        pw = getpass.getpass(f"New password for {username!r}: ")
        if pw != getpass.getpass("Repeat: "):
            print("Passwords do not match.")
            return 1
        bad = problem(username, pw)
        if bad:
            print(f"Not accepted: {bad['en']}.")
            return 1
        user.password = generate_password_hash(pw, method="pbkdf2:sha256")
        if demote:
            user.is_admin = False
        # A new password ends every existing sign-in: the session token and
        # the remembered devices are both versioned (login_guard).
        user.new_session_token()
        db.session.commit()
        try:
            import login_guard
            login_guard.password_changed(user.id)
        except Exception as exc:  # noqa: BLE001 — the password is already saved
            print(f"(could not forget remembered devices: {exc})")
        print(f"Updated {username!r}" + (" and removed admin rights." if demote else "."))
        print("Every device signed in to this account is now signed out.")
        return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Change or audit dashboard passwords.")
    p.add_argument("username", nargs="?", help="account to change")
    p.add_argument("--audit", action="store_true", help="report weak accounts and exit")
    p.add_argument("--demote", action="store_true", help="also remove admin rights")
    a = p.parse_args(argv)

    import app as A
    if a.audit or not a.username:
        return audit(A.app, A.User)
    return change(A.app, A.db, A.User, a.username, a.demote)


if __name__ == "__main__":
    sys.exit(main())
