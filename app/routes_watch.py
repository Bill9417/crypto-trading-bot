"""🎯 每日觀察清單 — the S7 trigger board (watch_setups.board).

Its own module from the start rather than another 100 lines in app.py; see
web_routes for why a route module never imports app.
"""
from flask import jsonify
from flask_login import login_required

from web_routes import RouteSet

routes = RouteSet()


@routes.route("/api/setups")
@login_required
def api_setups():
    """Every large cap placed against S7's trigger, live.

    Costs one Bybit ticker call per 30 s at most (cached in watch_setups), and
    otherwise reads the S7 sweep's own state file."""
    try:
        import watch_setups
        return jsonify(watch_setups.board())
    except Exception as e:  # noqa: BLE001 — a board must never 500 a page
        print(f"[setups] failed: {e}")
        return jsonify({"rows": [], "error": str(e)[:150]}), 200
