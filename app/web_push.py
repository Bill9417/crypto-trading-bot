"""
📲 Phone notifications for ⭐ 高品質 signals — Web Push to the installed PWA.

Asked for 2026-09-29: 「高品質訊號 請幫我送給 phone notification — I have
added wolfscanner on my iPhone (PWA)」. iOS 16.4+ delivers real push to a
home-screen web app: the page asks permission once (from a tap), the browser
hands back a subscription, and the server sends through the phone vendor's
push service (web.push.apple.com on iPhone) signed with a VAPID key.

WHAT IS SENT: only the rows each board already stars — the same rule the
dashboard's ⭐ row uses, so the phone and the page can never disagree about
what "high quality" means:
    供需區      做多 + 上方無壓 (blue sky)
    壓力翻支撐  完整型態 (triangle → flip → nothing overhead)
    隧道翻多 / 隧道上方爆量  volume ≥ the best rung of the board's measured dose ladder
    🐋 OI 異常  ⭐ tier: rare + big + persistent, while fresh
Each one once: a sent-key file keeps a repeat (a persistent OI build, a
restart) from buzzing the phone twice for the same thing.

The page's words stay honest here too: ⭐ is the board's best MEASURED cut,
not a win rate, and the notification says 「篩選條件，不是勝率」 nowhere near
as loudly as the page — so the body carries the plan, never a promise.

Files live in instance/ (git-ignored): the VAPID key pair, the subscriptions,
the sent keys. The suite can never write them, and never sends.

Sending runs in a background thread: a slow push service must not stall the
sweep that found the signal.
"""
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
_DEFAULTS = (KEYS_FILE, SUBS_FILE, SENT_FILE)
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
    tmp = f"{path}.{os.getpid()}.tmp"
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
def subscribe(sub: dict, user_id=None, ua: str = "") -> bool:
    ep = (sub or {}).get("endpoint")
    k = (sub or {}).get("keys") or {}
    if not (isinstance(ep, str) and ep.startswith("https://") and k.get("p256dh") and k.get("auth")):
        return False
    with _LOCK:
        subs = [s for s in _read(SUBS_FILE, []) if s.get("endpoint") != ep]
        subs.append({"endpoint": ep, "keys": {"p256dh": k["p256dh"], "auth": k["auth"]},
                     "user_id": user_id, "ua": (ua or "")[:120], "created": time.time()})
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


def _send_one(sub: dict, payload: str, k: dict, webpush=None) -> str:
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
            ttl=TTL_SEC, timeout=10)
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


def send_all(title: str, body: str, url: str = "/", tag: str = None,
             webpush=None) -> dict:
    """Synchronous fan-out to every subscription. Drops the ones the push
    service says are gone."""
    out = {"ok": 0, "gone": 0, "error": 0}
    if not _live():
        return out
    subs = _read(SUBS_FILE, [])
    if not subs:
        return out
    k = keys()
    payload = json.dumps({"title": title, "body": body, "url": url,
                          "tag": tag or url}, ensure_ascii=False)
    gone = []
    for s in subs:
        r = _send_one(s, payload, k, webpush)
        out[r] += 1
        if r == "gone":
            gone.append(s["endpoint"])
    for ep in gone:
        unsubscribe(ep)
    return out


def _seen(key: str, now: float) -> bool:
    """True when this ⭐ was already pushed inside DEDUPE_SEC; records it
    otherwise."""
    with _LOCK:
        sent = {k: t for k, t in _read(SENT_FILE, {}).items() if now - t < DEDUPE_SEC}
        if key in sent:
            return True
        sent[key] = now
        if _live():
            _write(SENT_FILE, sent)
        return False


def notify_star(key: str, title: str, body: str, url: str = "/",
                now: float = None, background: bool = True) -> bool:
    """One ⭐ signal to every subscribed phone, once. Never raises."""
    try:
        if not _live() or not count():
            return False
        now = now if now is not None else time.time()
        if _seen(key, now):
            return False
        if background:
            threading.Thread(target=send_all, args=(title, body, url, key),
                             name="web-push", daemon=True).start()
        else:
            send_all(title, body, url, key)
        return True
    except Exception as exc:  # noqa: BLE001 — a push never costs a signal
        print(f"[push] notify failed: {exc}")
        return False


# ── the ⭐ rules, one place, the dashboard's words ──────────────────────────
def best_rung(ladder) -> float:
    """The dashboard's wolfBestRung: the threshold of the best rung whose mean
    measured above zero, or None."""
    best = None
    for x in ladder or []:
        if x and x[1] is not None and (best is None or x[1] > best[1]):
            best = x
    return best[0] if best and best[1] > 0 else None


def _px(v) -> str:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "—"
    return f"{v:.6g}"


def _plan_line(pl: dict) -> str:
    pl = pl or {}
    bits = [f"進 {_px(pl.get('entry'))}", f"損 {_px(pl.get('sl'))}", f"目標 {_px(pl.get('tp'))}"]
    if pl.get("rr") is not None:
        bits.append(f"{pl['rr']:g}R")
    return " · ".join(bits)


def star_zone(sig: dict) -> bool:
    if sig.get("side") == "short" or sig.get("blue_sky") is not True:
        return False
    return notify_star(f"zone:{sig.get('symbol')}:{int(sig.get('ts') or 0)}",
                       f"⭐ 供需區 做多 {sig.get('base')}",
                       "做多 + 上方無壓 · " + _plan_line(sig.get("plan")),
                       f"/coin/{sig.get('base')}")


def star_flip(sig: dict) -> bool:
    if not sig.get("full_setup"):
        return False
    return notify_star(f"flip:{sig.get('symbol')}:{int(sig.get('ts') or 0)}",
                       f"⭐ 壓力翻支撐 {sig.get('base')}",
                       "完整型態 · " + _plan_line(sig.get("plan")),
                       f"/coin/{sig.get('base')}")


def star_volume(board: str, sig: dict, ladder) -> bool:
    rung = best_rung(ladder)
    vm = sig.get("vol_mult")
    if rung is None or not isinstance(vm, (int, float)) or vm < rung:
        return False
    name = {"vegas": "隧道翻多", "thrust": "隧道上方爆量"}.get(board, board)
    px = sig.get("fire_px") or sig.get("close") or sig.get("price")
    return notify_star(f"{board}:{sig.get('symbol')}:{int(sig.get('ts') or 0)}",
                       f"⭐ {name} {sig.get('base')}",
                       f"量能 {vm:.1f}×（≥ {rung:g}×）· 發出時 {_px(px)}",
                       f"/coin/{sig.get('base')}")


def star_oi(row: dict) -> bool:
    if ((row.get("quality") or {}).get("tier")) != "top":
        return False
    base = str(row.get("symbol") or "").split("/")[0]
    return notify_star(f"oi:{row.get('symbol')}:{row.get('state')}",
                       f"⭐ OI 異常 {base}",
                       f"{row.get('state') or ''} · OI {row.get('oi_pct') or 0:+.1f}% · "
                       f"罕見 + 大 + 持續",
                       f"/coin/{base}")


def send_to(endpoint: str, title: str, body: str, url: str = "/", webpush=None) -> str:
    """One notification to one subscription — the 「測試」 button. 'ok' |
    'gone' | 'error' | 'unknown' (not subscribed)."""
    sub = next((s for s in _read(SUBS_FILE, []) if s.get("endpoint") == endpoint), None)
    if not sub or not _live():
        return "unknown"
    r = _send_one(sub, json.dumps({"title": title, "body": body, "url": url,
                                   "tag": "wolf-test"}, ensure_ascii=False), keys(), webpush)
    if r == "gone":
        unsubscribe(endpoint)
    return r
