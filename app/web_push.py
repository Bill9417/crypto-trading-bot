"""
📲 Phone notifications — Web Push to the installed PWA.

Asked for 2026-09-29: 「高品質訊號 請幫我送給 phone notification — I have
added wolfscanner on my iPhone (PWA)」. iOS 16.4+ delivers real push to a
home-screen web app: the page asks permission once (from a tap), the browser
hands back a subscription, and the server sends through the phone vendor's
push service (web.push.apple.com on iPhone) signed with a VAPID key.

WHAT IS SENT is decided by phone_gate, not here: only alerts from an engine
whose own forward record has earned it (plus the ops alerts from watchdog and
autoheal). Until 2026-09-30 this module pushed each board's ⭐ row; those
tiers measured flat or losing forward, so they were removed — see phone_gate.
Each alert once: a sent-key file keeps a restart from buzzing the phone twice.

Files live in instance/ (git-ignored): the VAPID key pair, the subscriptions,
the sent keys. The suite can never write them, and never sends.

Sending runs in a background thread: a slow push service must not stall the
sweep that found the signal.
"""
import atomic_io
import base64
import json
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
INSTANCE = os.path.join(HERE, "instance")
KEYS_FILE = os.path.join(INSTANCE, "vapid_keys.json")
SUBS_FILE = os.path.join(INSTANCE, "push_subs.json")
SENT_FILE = os.path.join(INSTANCE, "push_sent.json")
LOG_FILE = os.path.join(INSTANCE, "push_log.json")
_DEFAULTS = (KEYS_FILE, SUBS_FILE, SENT_FILE)
_DEFAULT_LOG_FILE = LOG_FILE
LOG_KEEP = 100
DEDUPE_SEC = float(os.getenv("PUSH_DEDUPE_SEC", str(6 * 3600)))
TTL_SEC = int(os.getenv("PUSH_TTL_SEC", "3600"))   # a signal an hour late is noise
_LOCK = threading.Lock()


def _live() -> bool:
    """False under pytest unless a test pointed every file somewhere else —
    the suite has written production files before (tests-destroyed-the-record)."""
    if "pytest" not in sys.modules:
        return True
    return all(a != b for a, b in zip((KEYS_FILE, SUBS_FILE, SENT_FILE), _DEFAULTS, strict=True))


def _read(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write(path, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = atomic_io.tmp_path(path)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


# ── the VAPID key pair (created once) ───────────────────────────────────────
def _b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def keys() -> dict:
    """{"public": base64url uncompressed P-256 point, "private": base64url
    raw scalar}. Created on first use and kept in instance/."""
    k = _read(KEYS_FILE, None)
    if isinstance(k, dict) and k.get("public") and k.get("private"):
        return k
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    priv = ec.generate_private_key(ec.SECP256R1())
    raw = priv.private_numbers().private_value.to_bytes(32, "big")
    pub = priv.public_key().public_bytes(serialization.Encoding.X962,
                                         serialization.PublicFormat.UncompressedPoint)
    k = {"public": _b64u(pub), "private": _b64u(raw), "created": time.time()}
    if _live():
        _write(KEYS_FILE, k)
    return k


# ── subscriptions ───────────────────────────────────────────────────────────
def subscribe(sub: dict, user_id=None, ua: str = "", lang: str = None) -> bool:
    """Add or refresh one phone. `lang` is the site language that phone is
    using ("zh"/"en"): its notifications are written in it, as every page is
    (i18n-two-way). A refresh without one keeps what was stored."""
    ep = (sub or {}).get("endpoint")
    k = (sub or {}).get("keys") or {}
    if not (isinstance(ep, str) and ep.startswith("https://") and k.get("p256dh") and k.get("auth")):
        return False
    with _LOCK:
        old = _read(SUBS_FILE, [])
        prev = next((s for s in old if s.get("endpoint") == ep), {})
        subs = [s for s in old if s.get("endpoint") != ep]
        subs.append({"endpoint": ep, "keys": {"p256dh": k["p256dh"], "auth": k["auth"]},
                     "user_id": user_id, "ua": (ua or "")[:120],
                     "lang": lang if lang in ("zh", "en") else (prev.get("lang") or "zh"),
                     "stars": prev.get("stars") or {},
                     "created": prev.get("created") or time.time()})
        if _live():
            _write(SUBS_FILE, subs)
    return True


def unsubscribe(endpoint: str) -> bool:
    with _LOCK:
        subs = _read(SUBS_FILE, [])
        keep = [s for s in subs if s.get("endpoint") != endpoint]
        if len(keep) != len(subs) and _live():
            _write(SUBS_FILE, keep)
        return len(keep) != len(subs)


def prefs_of(endpoint: str) -> dict:
    """Which ⭐ boards this phone receives: {board: bool}; unset = on."""
    sub = next((s for s in _read(SUBS_FILE, []) if s.get("endpoint") == endpoint), None)
    return dict((sub or {}).get("stars") or {})


def set_prefs(endpoint: str, stars: dict) -> bool:
    """Turn ⭐ boards on or off for one phone. Unknown endpoint → False."""
    with _LOCK:
        subs = _read(SUBS_FILE, [])
        hit = False
        for s in subs:
            if s.get("endpoint") == endpoint:
                cur = dict(s.get("stars") or {})
                cur.update({str(k): bool(v) for k, v in (stars or {}).items()})
                s["stars"] = cur
                hit = True
        if hit and _live():
            _write(SUBS_FILE, subs)
        return hit


def subscribed(endpoint: str) -> bool:
    return any(s.get("endpoint") == endpoint for s in _read(SUBS_FILE, []))


def count() -> int:
    return len(_read(SUBS_FILE, []))


# ── sending ─────────────────────────────────────────────────────────────────
def _claims_sub() -> str:
    # Apple requires `sub` to be a mailto: or https: URL — a real one: the
    # placeholder below is what Apple answered 403 BadJwtToken to on
    # 2026-09-29, so .env is read here too in case the caller never loaded it.
    base = (os.getenv("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    if not base:
        try:
            from dotenv import dotenv_values
            base = (dotenv_values(os.path.join(HERE, ".env")).get("PUBLIC_BASE_URL")
                    or "").strip().rstrip("/")
        except Exception:  # noqa: BLE001
            base = ""
    return base if base.startswith("https://") else "https://wolfscanner.local"


# ── how each kind of message travels ───────────────────────────────────────
# urgency  Web Push "Urgency": "high" is delivered to a sleeping phone at once;
#          "normal" may wait for the phone to wake.
# ttl      how long the push service holds it for a phone that is off. A
#          trade alert an hour late is noise; "the site went down" is still
#          worth reading at breakfast.
# Messages with a `topic` REPLACE an undelivered one with the same topic, so a
# phone that was off through "down → back up" wakes to the latest state, not
# to a stale alarm followed by its all-clear.
KINDS = {
    "trade":    {"urgency": "high", "ttl": TTL_SEC},
    "star":     {"urgency": "high", "ttl": TTL_SEC},       # a dashboard ⭐ (star_push)
    # an engine ON TRIAL (phone_gate): positive so far, not yet 30 trades. Its
    # entries are next-close, so it can wait for the phone to wake up.
    "trial":    {"urgency": "normal", "ttl": 12 * 3600},
    "gate":     {"urgency": "normal", "ttl": 24 * 3600},
    # 👑 the Ultimate portfolio's two legs (phone_gate's one exception); daily
    # rules acting on the next close or open, so half a day is plenty
    "ultimate": {"urgency": "high", "ttl": 12 * 3600},
    "outage":   {"urgency": "high", "ttl": 12 * 3600},
    "recovery": {"urgency": "normal", "ttl": 12 * 3600},
    "security": {"urgency": "high", "ttl": 24 * 3600},
    "test":     {"urgency": "high", "ttl": 600},
    "info":     {"urgency": "normal", "ttl": TTL_SEC},
}


def _send_one(sub: dict, payload: str, k: dict, webpush=None, ttl: int = None,
              headers: dict = None) -> str:
    """'ok' | 'gone' (the phone unsubscribed or reinstalled) | 'error'."""
    if webpush is None:
        from pywebpush import webpush as _wp, WebPushException
    else:
        _wp, WebPushException = webpush, Exception
    try:
        _wp(subscription_info={"endpoint": sub["endpoint"], "keys": sub["keys"]},
            data=payload, vapid_private_key=k["private"],
            # exp one hour out, explicitly: pywebpush defaults to 12h, and
            # Apple's first send here was refused (403 BadJwtToken) until
            # both this and a real `sub` were set.
            vapid_claims={"sub": _claims_sub(), "exp": int(time.time()) + 3600},
            ttl=TTL_SEC if ttl is None else ttl, timeout=10,
            **({"headers": headers} if headers else {}))
        return "ok"
    except WebPushException as exc:
        code = getattr(getattr(exc, "response", None), "status_code", None)
        if code in (404, 410):
            return "gone"
        print(f"[push] send failed ({code}): {str(exc)[:160]}")
        return "error"
    except Exception as exc:  # noqa: BLE001 — one phone never stops the others
        print(f"[push] send failed: {str(exc)[:160]}")
        return "error"


def _payload(sub: dict, title, body, url, tag, texts, kind, ts) -> str:
    lang = sub.get("lang") if sub.get("lang") in ("zh", "en") else "zh"
    t, b = (texts or {}).get(lang) or (texts or {}).get("zh") or (title, body)
    return json.dumps({"title": t, "body": b, "url": url, "tag": tag or url,
                       "kind": kind, "ts": int((ts or time.time()) * 1000)},
                      ensure_ascii=False)


def topic_token(topic: str) -> str:
    """The Topic header for one event name: 24 characters of the URL-safe
    base64 alphabet, the same for the same name.

    RFC 8030 allows up to 32 such characters — and Apple DECODES them. From
    2026-10-01 to 10-05 every outage and recovery notice (29 of 29) came back
    400 {"reason": "BadWebPushTopic"}: their topic "wd-public_url" is 13
    characters, and a length of 1 mod 4 is not valid base64, while the
    20-character "sec-password_changed" went through. Stripping characters
    (the old rule) cannot fix a length. A digest always decodes, and being
    deterministic, "a newer notice replaces the undelivered one" still works."""
    import base64
    import hashlib
    return base64.urlsafe_b64encode(hashlib.sha256(str(topic).encode()).digest()).decode()[:24]


def _headers(kind: str, topic: str = None) -> dict:
    h = {"Urgency": KINDS.get(kind, KINDS["info"])["urgency"]}
    if topic:
        h["Topic"] = topic_token(topic)
    return h


def send_all(title: str = "", body: str = "", url: str = "/", tag: str = None,
             webpush=None, *, texts: dict = None, kind: str = "info",
             ts: float = None, topic: str = None, pref: str = None,
             pref_default: bool = True) -> dict:
    """Synchronous fan-out to every subscription. Drops the ones the push
    service says are gone.

    `texts` = {"zh": (title, body), "en": (title, body)}: each phone gets the
    language it uses; `title`/`body` are the fallback. `ts` is WHEN THE EVENT
    HAPPENED, shown as the notification's time — a push held for a phone that
    was off must not look as if it just happened."""
    out = {"ok": 0, "gone": 0, "error": 0}
    if not _live():
        return out
    subs = _read(SUBS_FILE, [])
    if pref:
        # a ⭐ board: the phone's own switch when it set one, else the
        # default the caller passes (star_evidence: on only when proven)
        subs = [s for s in subs if (s.get("stars") or {}).get(pref, pref_default)]
    if not subs:
        return out
    k = keys()
    cfg = KINDS.get(kind, KINDS["info"])
    gone = []
    for s in subs:
        r = _send_one(s, _payload(s, title, body, url, tag, texts, kind, ts), k, webpush,
                      ttl=cfg["ttl"], headers=_headers(kind, topic))
        out[r] += 1
        if r == "gone":
            gone.append(s["endpoint"])
    for ep in gone:
        unsubscribe(ep)
    _log(kind, (texts or {}).get("zh", (title, body))[0] or title, out, url)
    return out


# ── what was sent, and whether it arrived ───────────────────────────────────
# A notification that never shows up and one that was never sent look the same
# from the phone. The last LOG_KEEP sends, with what the push service answered
# for each, are listed on /health.
def _log_path():
    if "pytest" in sys.modules and LOG_FILE == _DEFAULT_LOG_FILE:
        return None
    return LOG_FILE


def _log(kind: str, title: str, result: dict, url: str = "/") -> None:
    p = _log_path()
    if not p:
        return
    with _LOCK:
        rows = _read(p, [])
        rows = (rows if isinstance(rows, list) else [])[-(LOG_KEEP - 1):]
        rows.append({"ts": round(time.time(), 1), "kind": kind, "title": (title or "")[:80],
                     "url": url, **result})
        try:
            _write(p, rows)
        except OSError:
            pass


def recent_log(limit: int = 20) -> list:
    p = _log_path()
    rows = _read(p, []) if p else []
    return list(reversed(rows[-limit:])) if isinstance(rows, list) else []


def _seen(key: str, now: float) -> bool:
    """True when this key was already pushed inside DEDUPE_SEC; records it
    otherwise."""
    with _LOCK:
        sent = {k: t for k, t in _read(SENT_FILE, {}).items() if now - t < DEDUPE_SEC}
        if key in sent:
            return True
        sent[key] = now
        if _live():
            _write(SENT_FILE, sent)
        return False


def notify_once(key: str, title: str, body: str, url: str = "/",
                now: float = None, background: bool = True, *,
                texts: dict = None, kind: str = "trade", pref: str = None,
                pref_default: bool = True) -> bool:
    """One signal to every subscribed phone, once. Never raises."""
    try:
        if not _live() or not count():
            return False
        now = now if now is not None else time.time()
        if _seen(key, now):
            return False
        kw = {"texts": texts, "kind": kind, "ts": now, "pref": pref, "pref_default": pref_default}
        if background:
            threading.Thread(target=send_all, args=(title, body, url, key), kwargs=kw,
                             name="web-push", daemon=True).start()
        else:
            send_all(title, body, url, key, **kw)
        return True
    except Exception as exc:  # noqa: BLE001 — a push never costs a signal
        print(f"[push] notify failed: {exc}")
        return False


def send_to(endpoint: str, title: str = "", body: str = "", url: str = "/", webpush=None, *,
            texts: dict = None, kind: str = "test") -> str:
    """One notification to one subscription — the 「測試」 button. 'ok' |
    'gone' | 'error' | 'unknown' (not subscribed)."""
    sub = next((s for s in _read(SUBS_FILE, []) if s.get("endpoint") == endpoint), None)
    if not sub or not _live():
        return "unknown"
    r = _send_one(sub, _payload(sub, title, body, url, "wolf-test", texts, kind, None), keys(),
                  webpush, ttl=KINDS.get(kind, KINDS["info"])["ttl"], headers=_headers(kind))
    if r == "gone":
        unsubscribe(endpoint)
    _log(kind, (texts or {}).get("zh", (title, body))[0] or title,
         {"ok": int(r == "ok"), "gone": int(r == "gone"), "error": int(r == "error")}, url)
    return r


def language_of(endpoint: str) -> str:
    sub = next((s for s in _read(SUBS_FILE, []) if s.get("endpoint") == endpoint), None)
    return (sub or {}).get("lang") or "zh"
