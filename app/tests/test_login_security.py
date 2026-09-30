"""🔐 Login security — owner, 2026-10-01: 「improve also the security for
attempting login by greedy approach」.

What must hold:
  · guessing is counted per address, per account and per remembered device,
    and a block is served BEFORE the password hash runs;
  · no stranger's guessing can lock the owner out of a device they have
    signed in with (the remembered-device cookie);
  · a guessable password is refused from a new device, and from a known one
    is accepted exactly long enough to be changed;
  · a new password signs out every other device and forgets them;
  · visitors through the Funnel are seen at their own address (waitress
    trusts the loopback proxy — every login in app.log read 127.0.0.1);
  · the suite never reads or writes the real guard file.
"""
import re

import pytest
from werkzeug.security import generate_password_hash

import app as APP
import login_guard as G
import set_password as SP

STRONG = "Tr4ding-Moon-88"


# ── the rules for passwords ─────────────────────────────────────────────────
@pytest.mark.parametrize("user,pw", [("2", "2"), ("22", "22"), ("2", "2222"), ("wolfman", "wolfman123"),
                                     ("x", "123456789012"), ("x", "qwertyuiopas"), ("x", "abcd1234"),
                                     ("x", "password123"), ("x", "aaaaaaaaaaaa")])
def test_guessable_passwords_are_named(user, pw):
    assert SP.guessable(user, pw) and SP.problem(user, pw)


@pytest.mark.parametrize("user,pw", [("2", "2Wolf!rainbow-7"), ("x", STRONG), ("x", "correct horse battery")])
def test_real_passwords_pass(user, pw):
    assert SP.guessable(user, pw) is None and SP.problem(user, pw) is None


def test_the_new_password_rule_is_stricter_than_the_login_check():
    """A decent 10-character password is not a reason to lock anyone out,
    but it is below the bar for a NEW password."""
    assert SP.guessable("x", "Zq8#pLm2vK") is None
    assert SP.problem("x", "Zq8#pLm2vK")["code"] == "short"
    assert SP.problem("x", "123498761234") is not None           # digits only, < 16


def test_the_audit_never_prints_the_password():
    h = generate_password_hash("22", method="pbkdf2:sha256:1000")
    why = SP.weak_reason("22", h)
    assert why and "'22'" not in why and "same as the username" in why


# ── the guard ───────────────────────────────────────────────────────────────
def test_an_address_is_blocked_and_the_block_doubles():
    for i in range(G.IP_MAX):
        G.failure("203.0.113.9", f"name{i}", now=1000.0 + i)
    c = G.check("203.0.113.9", "someone-else", now=1100.0)
    assert not c["ok"] and c["why"] == "ip" and 800 < c["wait"] <= G.BASE_BLOCK
    t = 1000.0 + G.BASE_BLOCK + 60                               # block over, strike 2
    for i in range(G.IP_MAX):
        G.failure("203.0.113.9", f"again{i}", now=t + i)
    assert G.check("203.0.113.9", "x", now=t + 20)["wait"] > G.BASE_BLOCK


def test_an_account_closes_to_new_devices_but_never_to_a_remembered_one():
    for i in range(G.ACCT_MAX):
        G.failure(f"198.51.100.{i}", "owner", now=2000.0 + i)       # many addresses
    assert G.check("198.51.100.200", "owner", now=2010.0)["why"] == "account"
    assert G.check("198.51.100.200", "owner", device="dev-abc", now=2010.0)["ok"]


def test_a_remembered_device_is_judged_only_on_its_own_failures():
    for i in range(G.IP_MAX):
        G.failure("127.0.0.1", f"n{i}", now=3000.0 + i)             # the shared address
    assert G.check("127.0.0.1", "owner", device="phone", now=3020.0)["ok"]
    for i in range(G.DEVICE_MAX):
        G.failure("127.0.0.1", "owner", device="phone", now=3030.0 + i)
    assert G.check("127.0.0.1", "owner", device="phone", now=3050.0)["why"] == "device"


def test_success_clears_the_address_but_not_the_account():
    for i in range(G.ACCT_MAX - 1):
        G.failure("192.0.2.1", "owner", now=4000.0 + i)
    G.success("192.0.2.1", "owner", now=4010.0)
    G.failure("192.0.2.2", "owner", now=4011.0)                    # one more elsewhere
    assert G.check("192.0.2.3", "owner", now=4012.0)["why"] == "account"


def test_a_spray_pauses_new_devices_and_is_reported_once():
    events = []
    for i in range(G.SPRAY_MAX):
        events += G.failure(f"10.0.{i // 250}.{i % 250}", f"u{i}", now=5000.0 + i * 0.1)
    assert [e["kind"] for e in events].count("spray") == 1
    assert G.check("10.9.9.9", "fresh", now=5010.0)["why"] == "spray"


def test_the_suite_never_touches_the_real_file(tmp_path, monkeypatch):
    import os
    assert not G._live()
    before = os.path.getmtime(G.STATE_FILE) if os.path.exists(G.STATE_FILE) else None
    G.failure("1.2.3.4", "x")
    G.password_changed(1)
    after = os.path.getmtime(G.STATE_FILE) if os.path.exists(G.STATE_FILE) else None
    assert before == after, "the suite wrote the production login-guard file"
    monkeypatch.setattr(G, "STATE_FILE", str(tmp_path / "g.json"))
    G.reset_for_tests()
    G.failure("1.2.3.4", "x")
    assert (tmp_path / "g.json").exists()                          # a chosen path is written
    G.reset_for_tests()
    assert G._load()["recent"][-1]["ip"] == "1.2.3.4"              # …and survives a restart


# ── remembered devices ──────────────────────────────────────────────────────
def test_a_device_cookie_is_bound_to_the_account_and_forgotten_on_password_change():
    secret = "s3cret"
    c = G.remember(None, secret, 5)
    dev = G.device_for(c, secret, 5)
    assert dev and G.device_for(c, secret, 6) is None               # not another account
    assert G.device_for(c + "x", secret, 5) is None                 # tampered
    assert G.device_for(c, "other-secret", 5) is None               # forged
    c2 = G.remember(c, secret, 6)
    assert G.device_for(c2, secret, 5) == G.device_for(c2, secret, 6) == dev
    G.password_changed(5)
    assert G.device_for(c2, secret, 5) is None and G.device_for(c2, secret, 6) == dev


# ── through the real routes ─────────────────────────────────────────────────
def _user(name, pw, admin=False):
    with APP.app.app_context():
        u = APP.User.query.filter_by(username=name).first()
        h = generate_password_hash(pw, method="pbkdf2:sha256:1000")
        if u is None:
            u = APP.User(username=name, password=h, is_admin=admin)
            APP.db.session.add(u)
        else:
            u.password, u.is_admin, u.session_token = h, admin, None
        APP.db.session.commit()
        return u.id


def _client():
    APP.app.config["TESTING"] = True
    return APP.app.test_client()


def _post(c, username, password, **kw):
    html = c.get("/login").get_data(as_text=True)
    tok = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    return c.post("/login", data={"username": username, "password": password, "csrf_token": tok}, **kw)


@pytest.fixture
def quiet_alerts(monkeypatch):
    sent = []
    monkeypatch.setattr(APP, "_security_alert", lambda ev, **f: sent.append((ev, f)))
    return sent


def test_a_block_is_served_before_the_hash(monkeypatch, quiet_alerts):
    _user("sec-a", STRONG)
    for i in range(G.IP_MAX):
        G.failure("127.0.0.1", f"x{i}")
    calls = []
    monkeypatch.setattr(APP, "check_password_hash", lambda *a: calls.append(1) or True)
    r = _post(_client(), "sec-a", STRONG)
    assert r.status_code == 429 and not calls


def test_an_unknown_username_still_costs_one_hash(monkeypatch, quiet_alerts):
    calls = []
    real = APP.check_password_hash
    monkeypatch.setattr(APP, "check_password_hash", lambda h, p: calls.append(h) or real(h, p))
    _post(_client(), "no-such-person", STRONG)
    assert len(calls) == 1 and calls[0].startswith("pbkdf2:")


def test_five_wrong_passwords_close_the_account_to_new_devices_only(quiet_alerts):
    _user("sec-b", STRONG)
    known = _client()
    assert _post(known, "sec-b", STRONG).status_code == 302          # remembered from here on
    assert known.get_cookie(G.DEVICE_COOKIE)
    known.get("/logout")
    for _ in range(G.ACCT_MAX):
        _post(_client(), "sec-b", "wrong-" + STRONG)
    assert [e for e, _f in quiet_alerts] == ["account"]
    assert _post(_client(), "sec-b", STRONG).status_code == 429       # a stranger, even with the password
    assert _post(known, "sec-b", STRONG).status_code == 302           # the owner's device: fine


def test_a_guessable_password_is_refused_from_a_new_device(quiet_alerts):
    uid = _user("sec-c", "sec-c")
    r = _post(_client(), "sec-c", "sec-c")
    assert r.status_code == 403 and "太容易被猜到" in r.get_data(as_text=True)
    assert quiet_alerts[-1][0] == "weak_blocked" and G.weak(uid) is None


def test_from_a_known_device_it_is_accepted_only_to_be_changed(quiet_alerts):
    uid = _user("sec-d", STRONG)
    c = _client()
    assert _post(c, "sec-d", STRONG).status_code == 302              # the device is remembered
    c.get("/logout")
    _user("sec-d", "sec-d")                                          # now a guessable one
    r = _post(c, "sec-d", "sec-d")
    assert r.status_code == 302 and r.headers["Location"].endswith("/password")
    assert G.weak(uid) in ("tiny", "username")
    assert c.get("/").status_code == 302                             # every page → /password
    assert c.get("/api/push/key").status_code == 200                 # the API still answers
    html = c.get("/password").get_data(as_text=True)
    tok = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    bad = c.post("/password", data={"csrf_token": tok, "current": "sec-d", "new": "sec-d-1", "again": "sec-d-1"})
    assert "新密碼" in bad.get_data(as_text=True) and G.weak(uid)
    ok = c.post("/password", data={"csrf_token": tok, "current": "sec-d", "new": STRONG + "x", "again": STRONG + "x"})
    assert ok.status_code == 302 and G.weak(uid) is None
    assert c.get("/").status_code == 200                              # free again
    assert quiet_alerts[-1][0] == "password_changed"


def test_a_new_password_signs_every_other_device_out(quiet_alerts):
    _user("sec-e", STRONG)
    a, b = _client(), _client()
    assert _post(a, "sec-e", STRONG).status_code == 302
    old_cookie = a.get_cookie(G.DEVICE_COOKIE).value
    tok = re.search(r'name="csrf_token" value="([^"]+)"', a.get("/password").get_data(as_text=True)).group(1)
    assert _post(b, "sec-e", STRONG).status_code == 302              # b signs in: a is out (one login)
    tok_b = re.search(r'name="csrf_token" value="([^"]+)"', b.get("/password").get_data(as_text=True)).group(1)
    r = b.post("/password", data={"csrf_token": tok_b, "current": STRONG, "new": STRONG + "!", "again": STRONG + "!"})
    assert r.status_code == 302
    with APP.app.app_context():
        uid = APP.User.query.filter_by(username="sec-e").first().id
    assert G.device_for(old_cookie, APP.app.config["SECRET_KEY"], uid) is None
    assert tok                                                        # (a's form is stale now)


def test_admin_create_and_reset_follow_the_rule(quiet_alerts):
    _user("sec-admin", STRONG, admin=True)
    c = _client()
    assert _post(c, "sec-admin", STRONG).status_code == 302
    tok = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/admin/users").get_data(as_text=True)).group(1)
    r = c.post("/admin/create_user", data={"csrf_token": tok, "username": "sec-new", "password": "sec-new"},
               follow_redirects=True)
    assert "Password not accepted" in r.get_data(as_text=True)
    with APP.app.app_context():
        assert APP.User.query.filter_by(username="sec-new").first() is None
    uid = _user("sec-f", "sec-f")
    G.flag_weak(uid, "username")
    r = c.post(f"/admin/reset_password/{uid}", data={"csrf_token": tok, "password": STRONG + "#"},
               follow_redirects=True)
    assert "reset" in r.get_data(as_text=True) and G.weak(uid) is None


def test_security_headers_and_a_secure_cookie_over_https():
    c = _client()
    r = c.get("/login", base_url="https://example.ts.net")
    assert r.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors 'self'" in r.headers["Content-Security-Policy"]
    assert r.headers["Strict-Transport-Security"].startswith("max-age=")
    assert any("Secure" in h for h in r.headers.getlist("Set-Cookie") if h.startswith("session="))
    local = c.get("/login")
    assert "Strict-Transport-Security" not in local.headers          # never on plain http


def test_waitress_trusts_the_loopback_proxy_only():
    from waitress.proxy_headers import proxy_headers_middleware
    from werkzeug.middleware.proxy_fix import ProxyFix
    cfg = APP.WAITRESS_PROXY
    assert cfg["trusted_proxy"] == "127.0.0.1" and "x-forwarded-for" in cfg["trusted_proxy_headers"]
    seen = {}

    def inner(env, start):
        seen["ip"], seen["scheme"] = env["REMOTE_ADDR"], env["wsgi.url_scheme"]
        start("200 OK", [])
        return [b""]
    wsgi = proxy_headers_middleware(ProxyFix(inner, x_for=1, x_proto=1, x_host=1),
                                    trusted_proxy=cfg["trusted_proxy"], trusted_proxy_count=1,
                                    trusted_proxy_headers=cfg["trusted_proxy_headers"], clear_untrusted=True)
    base = {"wsgi.url_scheme": "http", "HTTP_HOST": "h", "SERVER_NAME": "h", "SERVER_PORT": "4000",
            "HTTP_X_FORWARDED_FOR": "203.0.113.9", "HTTP_X_FORWARDED_PROTO": "https"}
    wsgi({**base, "REMOTE_ADDR": "127.0.0.1"}, lambda *a: None)
    assert seen == {"ip": "203.0.113.9", "scheme": "https"}          # the visitor, over HTTPS
    wsgi({**base, "REMOTE_ADDR": "192.168.1.50"}, lambda *a: None)
    assert seen == {"ip": "192.168.1.50", "scheme": "http"}          # cannot pose as someone else
    src = open(APP.__file__, encoding="utf-8").read()
    assert "serve(app, host=app_host, port=app_port, threads=12, **WAITRESS_PROXY)" in src


def test_the_login_form_submits_once():
    html = _client().get("/login").get_data(as_text=True)
    assert "b.disabled = true" in html and "pageshow" in html


def test_a_change_made_by_another_process_reaches_the_site(tmp_path, monkeypatch):
    """set_password.py runs as its own process. Its reset must reach the web
    process (which holds the guard in memory) instead of being overwritten
    by the site's next save."""
    import json
    import os
    import time
    monkeypatch.setattr(G, "STATE_FILE", str(tmp_path / "g.json"))
    G.reset_for_tests()
    G.flag_weak(7, "tiny")
    assert G.weak(7) == "tiny"
    d = json.load(open(G.STATE_FILE, encoding="utf-8"))
    d["weak"], d["epoch"] = {}, {"7": 3}                     # what the CLI writes
    with open(G.STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f)
    later = time.time() + 5
    os.utime(G.STATE_FILE, (later, later))
    assert G.weak(7) is None and G.epoch(7) == 3
    G.failure("9.9.9.9", "x")                                # the site's next save keeps it
    assert json.load(open(G.STATE_FILE, encoding="utf-8"))["epoch"] == {"7": 3}


def test_a_flood_of_blocked_attempts_is_one_counted_line():
    for i in range(G.IP_MAX):
        G.failure("203.0.113.77", f"n{i}", now=7000.0 + i)
    for i in range(500):
        G.refused("203.0.113.77", "admin", "ip", now=7100.0 + i * 0.01)
    rec = G._load()["recent"]
    assert rec[-1]["outcome"] == "blocked" and rec[-1]["n"] == 500
    assert sum(1 for r in rec if r["outcome"] == "blocked") == 1
