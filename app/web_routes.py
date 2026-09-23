"""Shared pieces for route modules split out of app.py.

⚠️ WHY NOT `import app` FROM A ROUTE MODULE. The web process is started as
`python -u app.py`, so app.py runs as `__main__`. A module that did
`import app` would execute app.py a SECOND time under the name `app` — a second
Flask instance, a second set of background threads, a second liquidation
collector — and register its routes on the copy nobody is serving. So route
modules import only from here and from ordinary modules, and app.py calls
their register(app) at the end.

⚠️ WHY NOT A BLUEPRINT. A Blueprint renames every endpoint to "bp.name", which
breaks url_for('name') in templates and redirects without failing any import.
RouteSet registers the same function name as the endpoint, so the URL map is
byte-identical to the one app.py produced when these routes lived there.
"""
from functools import wraps

from flask import flash, jsonify, redirect, request, url_for
from flask_login import current_user, login_required


# Admin required decorator. Owner-only data (real balances, positions, P&L,
# ops) — registered MEMBERS are welcome on the signal pages but never here.
# API paths answer 403 JSON so a member's fetch() degrades cleanly instead of
# receiving a full dashboard-HTML redirect body.
def admin_required(f):
    @wraps(f)
    @login_required
    def decorated_function(*args, **kwargs):
        if not current_user.is_admin:
            if request.path.startswith('/api/'):
                return jsonify({"error": "admin only"}), 403
            flash("You do not have permission to access this page.", "danger")
            return redirect(url_for('index'))
        return f(*args, **kwargs)
    return decorated_function


class RouteSet:
    """`@routes.route(...)` exactly like `@app.route(...)`, deferred until
    register(app). Order of registration is the order of definition."""

    def __init__(self):
        self._rules = []

    def route(self, rule: str, **options):
        def deco(f):
            self._rules.append((rule, f, options))
            return f
        return deco

    def register(self, app) -> None:
        for rule, f, options in self._rules:
            app.add_url_rule(rule, view_func=f, **options)
