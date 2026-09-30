"""Every login attempt leaves one line in app.log — and never the password.

2026-09-28, owner: 「why can't I login with my account」. The route wrote
nothing, so a lockout, a wrong password, an account that only exists on the
other copy's user DB and a signed-out device were indistinguishable here.
"""
import re

import app as APP
from werkzeug.security import generate_password_hash

PW = "probe-pass-7f3k"


def _client():
    APP.app.config["TESTING"] = True
    with APP.app.app_context():
        if not APP.User.query.filter_by(username="probe-login").first():
            APP.db.session.add(APP.User(username="probe-login",
                                        password=generate_password_hash(PW), is_admin=False))
            APP.db.session.commit()
    return APP.app.test_client()


def _post(c, username, password):
    html = c.get("/login").get_data(as_text=True)
    tok = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    return c.post("/login", data={"username": username, "password": password, "csrf_token": tok})


def test_each_outcome_is_logged_with_its_reason_and_never_the_password(capsys):
    c = _client()
    assert _post(c, "probe-login", PW).status_code == 302
    _post(_client(), "probe-login", "nope-" + PW)
    _post(_client(), "nobody-here", PW)
    out = capsys.readouterr().out
    assert "[login] ok user=pr***" in out
    assert "[login] FAILED user=pr***" in out and "(wrong password)" in out
    assert "[login] FAILED user=no***" in out and "(no such user)" in out
    assert PW not in out, "a password reached the log"
    assert "probe-login" not in out and "nobody-here" not in out, "a username was logged unmasked"


def test_a_lockout_says_so(capsys):
    import login_guard
    c = _client()
    for i in range(login_guard.IP_MAX):                 # this address, many names
        login_guard.failure("127.0.0.1", f"someone-{i}")
    r = _post(c, "probe-login", PW)
    assert r.status_code == 429 and r.headers.get("Retry-After")
    assert "[login] BLOCKED" in capsys.readouterr().out
