import paths
import atomic_io
import gzip
import json
import os
import sys
import threading
import re
import secrets
import time
from collections import OrderedDict
from datetime import datetime, timezone, timedelta


def _default_json_encoder(obj):
    """Custom JSON encoder to handle numpy types and other non-serializable objects."""
    import numpy as np
    if isinstance(obj, (np.integer, np.int32, np.int64)):
        return int(obj)
    if isinstance(obj, (np.floating, np.float32, np.float64)):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, np.bool_):
        return bool(obj)
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

from flask import (Flask, render_template, jsonify, request, redirect, url_for,
                   flash, session, abort, Response, stream_with_context, has_request_context)
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix
from config import (
    TOP_SYMBOL_LIMIT, SCAN_SYMBOL_LIMIT, CHECK_INTERVAL_MINUTES, RSI_UPPER_THRESHOLD, RSI_LOWER_THRESHOLD,
    MIN_LIGHTS_FOR_ALERT, MIN_LIGHTS_FOR_RECORD,
    REST_API_MAX_RETRIES, REST_API_MIN_INTERVAL_SEC, QUOTE_ASSET,
    DAILY_MAX_LOSSES, DAILY_MAX_DRAWDOWN_PCT,
    VOLUME_GATE_MULTIPLIER, MIN_BASE_LIGHTS,
    LEVERAGE, FIXED_MARGIN_USDT, MAX_MARGIN_USDT, MAX_CONCURRENT_POSITIONS,
    LIVE_PARTIAL_TP, LIVE_TP_TARGET,
)
from market_data import SafeBinanceClient, TickerSnapshot, RateLimitCooldownError
import liquidations
import liq_alerts
import market_intel
import executor
import price_alerts
import pulse
import restart_ctl
import strategy3_exec
import strategy3_scanner

def _resolve_secret_key() -> str:
    """A strong, persistent session key with zero manual setup.
    Order: FLASK_SECRET_KEY env → local .secret_key file → freshly generated
    (then saved). This guarantees the key is never the shared default, so nobody
    can forge a session cookie / admin login against the public domain."""
    env_key = os.getenv('FLASK_SECRET_KEY')
    if env_key and env_key != 'change-me-before-public-release':
        return env_key
    key_path = os.path.join(os.path.dirname(__file__), '.secret_key')
    try:
        with open(key_path, 'r', encoding='utf-8') as f:
            saved = f.read().strip()
            if saved:
                return saved
    except FileNotFoundError:
        pass
    new_key = secrets.token_hex(32)
    try:
        with open(key_path, 'w', encoding='utf-8') as f:
            f.write(new_key)
        os.chmod(key_path, 0o600)
    except OSError as e:
        print(f"[security] could not persist .secret_key ({e}); using an in-memory key (sessions reset on restart)")
    return new_key


app = Flask(__name__)
app.config['SECRET_KEY'] = _resolve_secret_key()
# The auth DB and the signal DB live in instance/. The two env overrides exist
# for the test suite ONLY: page tests sign in as user 1, and on a clean checkout
# (CI, a fresh clone) there is no instance DB at all — every signed-in page
# test died with "no such table: user". tests/conftest.py points both at a
# throwaway directory before this module is imported, so a test can never open
# the real users.db.
#
# "Production never sets them" was an assumption, and on 2026-09-28 it was
# false: a restart spawned while the suite ran inherited both, restart_ctl hands
# its caller's environment to every restart after it, and the live site ran on
# the suite's throwaway DB — every real account read as "no such user" and the
# owner was locked out for a day. So the override is now honoured ONLY inside a
# pytest process; anywhere else it is refused, loudly, and instance/ is used.
TEST_DB_ENV = ("WOLF_USERS_DB_URI", "WOLF_SIGNALS_DB_URI")


def _test_db_override(key: str):
    v = os.getenv(key)
    if v and "pytest" not in sys.modules:
        print(f"[security] {key} is set outside the test suite — ignored; using instance/",
              flush=True)
        return None
    return v


app.config['SQLALCHEMY_DATABASE_URI'] = _test_db_override("WOLF_USERS_DB_URI") or 'sqlite:///users.db'
app.config['SQLALCHEMY_BINDS'] = {
    'signals': _test_db_override("WOLF_SIGNALS_DB_URI") or 'sqlite:///signals.db'
}
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
# Re-read templates from disk on each request so HTML/CSS/JS edits show up on a
# plain browser refresh — no server restart needed (cheap; this app is local).
app.config['TEMPLATES_AUTO_RELOAD'] = True
# Static assets cache for 7 days in the browser — safe because every template
# links them with ?v=ASSET_VER (bump it on any css/js edit). Without this the
# browser revalidates each file per page load, which drags over the tunnel.
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 7 * 24 * 3600
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = os.getenv('FLASK_SESSION_COOKIE_SECURE', 'false').lower() == 'true'
app.config['PREFERRED_URL_SCHEME'] = os.getenv('FLASK_PREFERRED_URL_SCHEME', 'https')
# Idle timeout: this dashboard shows real account balances/positions, so a
# browser tab left open indefinitely shouldn't stay authenticated forever.
# session.permanent=True (set at login) + this lifetime makes the cookie
# expire after N idle hours; Flask re-stamps the expiry on every request by
# default (SESSION_REFRESH_EACH_REQUEST), so active use is never interrupted
# — only genuine inactivity times out.
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(
    hours=float(os.getenv('SESSION_IDLE_HOURS', '24')))

app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
# …and waitress must be told to LET THOSE HEADERS THROUGH. By default it
# deletes X-Forwarded-* from any peer it has not been told to trust, before
# ProxyFix ever sees them — so every visitor through the Tailscale Funnel
# (which proxies from 127.0.0.1) arrived as ip=127.0.0.1, and the login
# limiter counted the whole internet as one address (found 2026-10-01).
# Trusted from loopback ONLY: anything that reaches this port from elsewhere
# has its X-Forwarded-* removed by waitress and cannot pose as another client.
WAITRESS_PROXY = {"trusted_proxy": "127.0.0.1", "trusted_proxy_count": 1,
                  "trusted_proxy_headers": {"x-forwarded-for", "x-forwarded-proto", "x-forwarded-host"},
                  "clear_untrusted_proxy_headers": True}


# The session cookie was never marked Secure: FLASK_SESSION_COOKIE_SECURE is
# false in .env, because local http://127.0.0.1 access has to keep working.
# But every outside visitor arrives over HTTPS through the Funnel — so decide
# per REQUEST: Secure when this request came in over HTTPS (waitress now
# trusts the Funnel's X-Forwarded-Proto), plain on local http.
from flask.sessions import SecureCookieSessionInterface  # noqa: E402


class _SessionInterface(SecureCookieSessionInterface):
    def get_cookie_secure(self, app_):
        if app_.config.get("SESSION_COOKIE_SECURE"):
            return True
        try:
            return request.is_secure
        except RuntimeError:              # outside a request
            return False


app.session_interface = _SessionInterface()

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# User Model
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(150), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    # ── ONE ACCOUNT, ONE ACTIVE LOGIN (2026-08-11) ──────────────────────────
    # Rotated on every successful login. The value is baked into the session
    # cookie by get_id(), so the moment it changes every OTHER device holding
    # a cookie for this account is carrying a stale token and is signed out on
    # its next request. That is what stops one login being passed around.
    session_token = db.Column(db.String(64))
    # Purely so the owner can see a takeover happened and from where. Never
    # used to ALLOW or DENY — see the note in load_user about why IP is the
    # wrong lever.
    last_login_at = db.Column(db.DateTime)
    last_login_ip = db.Column(db.String(64))

    def get_id(self):
        """flask-login stores this string in the cookie and hands it back to
        load_user(). Embedding the token is what makes the cookie *versioned*
        rather than a permanent bearer of the account."""
        return f"{self.id}|{self.session_token or ''}"

    def new_session_token(self) -> str:
        self.session_token = secrets.token_urlsafe(32)
        return self.session_token

# Signal Record Model for Performance Tracking
class SignalRecord(db.Model):
    __bind_key__ = 'signals'
    id = db.Column(db.Integer, primary_key=True)
    symbol = db.Column(db.String(50), nullable=False)
    direction = db.Column(db.String(10), nullable=False)
    entry_price = db.Column(db.Float, nullable=False)
    tp1_price = db.Column(db.Float, nullable=False)
    tp2_price = db.Column(db.Float, nullable=False)
    sl_price = db.Column(db.Float, nullable=False)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None))
    status = db.Column(db.String(20), default='PENDING')  # PENDING, TP1_PARTIAL, TP, TP2, SL, MANUAL_CLOSE
    exit_price = db.Column(db.Float, nullable=True)
    exit_timestamp = db.Column(db.DateTime, nullable=True)
    pnl_pct = db.Column(db.Float, nullable=True)
    lights_count = db.Column(db.Integer, default=0)
    # New columns for v2 analytics
    atr_value = db.Column(db.Float, nullable=True)
    rsi_value = db.Column(db.Float, nullable=True)
    trend_aligned = db.Column(db.Boolean, nullable=True)
    smc_zone = db.Column(db.String(20), nullable=True)
    rr_ratio = db.Column(db.Float, nullable=True)
    # New column for partial take profit
    partial_tp1 = db.Column(db.Boolean, default=False)
    # Best price reached after TP1 — drives the trailing-runner stop.
    runner_peak = db.Column(db.Float, nullable=True)
    # ── Strategy management model + live trailing-stop state (S3/S4) ──
    # Which backtest.STRATEGIES key produced this trade (default/trend_breakout/
    # trend_trailing/adaptive_trend). NULL on legacy rows = the original S1 ('default').
    strategy = db.Column(db.String(20), default='default')
    # 'bracket' (S1/S2: fixed SL + TP1/TP2) or 'trailing' (S3/S4: ratcheted stop,
    # no TP). Existing rows default to 'bracket' since they were all Strategy 1.
    manage = db.Column(db.String(10), default='bracket')
    trail_dist = db.Column(db.Float, nullable=True)   # Chandelier ATR distance
    peak = db.Column(db.Float, nullable=True)         # high-water mark (long)
    trough = db.Column(db.Float, nullable=True)       # low-water mark (short)
    cur_stop = db.Column(db.Float, nullable=True)     # current ratcheted stop price
    last_bar_ts = db.Column(db.BigInteger, nullable=True)  # last 1h bar ts managed (ms)

# admin_required lives in web_routes so route modules split out of this file
# can share it without importing app (see web_routes' docstring).
from web_routes import admin_required  # noqa: E402

# Safer Binance REST client for web-side price refreshes
rest_client = SafeBinanceClient(
    min_rest_interval=REST_API_MIN_INTERVAL_SEC,
    max_retries=REST_API_MAX_RETRIES,
)

# Data file path (shared with bot.py)
DATA_FILE = paths.data("scan_results.json")
CLEAR_QUEUE_REQUEST_FILE = os.path.join(os.path.dirname(__file__), "clear_queue.request")
ALLOW_PUBLIC_REGISTRATION = os.getenv('ALLOW_PUBLIC_REGISTRATION', 'false').lower() == 'true'


def scan_age_seconds(last_update: str):
    """Seconds since the last scan, parsed from the bot's local-time stamp
    ("YYYY-MM-DD HH:MM:SS"). Returns None if it can't be parsed. The bot and web
    run on the same machine/timezone, so a naive local comparison is correct."""
    if not last_update or last_update in ("Never", "Error loading"):
        return None
    try:
        when = datetime.strptime(last_update, "%Y-%m-%d %H:%M:%S")
        return max(0, int((datetime.now() - when).total_seconds()))
    except (ValueError, TypeError):
        return None


def default_scan_data(last_update: str = "Never") -> dict:
    return {
        "last_update": last_update,
        "status": "idle",
        "signals": [],
        "scanned_symbols": 0,
        "scanned_symbols_list": [],
    }


def load_data():
    if not os.path.exists(DATA_FILE):
        return default_scan_data()
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default_scan_data("Error loading")

# --- Signal funnel -------------------------------------------------------
# Ordered gates a setup must clear before it can queue. Each entry is
# (key, human label, substring that appears in record_status_reason when the
# gate FAILS). The order mirrors the bot's logical screening so the funnel is a
# genuine "survivors after each stage" view, not an arbitrary ranking.
FUNNEL_GATES = [
    ("tradeable",   "Tradeable (top-N by volume)",      "watch-only"),
    ("lights",      "Enough effective lights",          "effective lights below"),
    ("base_lights", "Enough base strategy lights",      "base strategy lights"),
    ("ema50",       "EMA50 trend aligned",              "EMA50 trend not aligned"),
    ("ema200",      "EMA200 trend aligned",             "EMA200 trend not aligned"),
    ("trend_4h",    "4H trend aligned",                 "4H trend not aligned"),
    ("rsi_mom",     "RSI momentum aligned",             "RSI momentum not aligned"),
    ("score_edge",  "Bull/bear score edge",             "score edge too weak"),
    ("rsi_filter",  "RSI not at an extreme",            "blocked: RSI"),
    ("smc",         "SMC zone allows direction",        "SMC zone blocked"),
    ("btc_regime",  "BTC regime allows direction",      "BTC regime"),
    ("volume",      "Volume gate (≥ multiplier)",       "volume gate failed"),
    ("not_extended","Not over-extended past target",    "too extended"),
    ("trade_plan",  "Trade plan available",             "trade plan not available"),
]


def build_funnel(data: dict) -> dict:
    """Turn the latest scan into a drop-off funnel + a 'which gate blocks most'
    leaderboard, so 'why no trade?' is answerable at a glance."""
    # Fresh setups only: those evaluated and rejected this scan, or currently
    # queued. Signals already in a trade (status "trade active" / "TP target hit"
    # / "SL hit") aren't seeking entry, so they'd distort the screening funnel.
    all_signals = data.get("signals", []) or []
    signals = [s for s in all_signals
               if s.get("trade_queued") or s.get("trade_status") == "rejected"]
    total = len(signals)

    def reason_of(s):
        return s.get("record_status_reason", "") or ""

    # Sequential funnel: survivors that have not yet failed any gate up to stage i.
    survivors = list(signals)
    stages = [{"key": "scanned", "label": "Scanned this pass",
               "survivors": total, "dropped": 0}]
    for key, label, needle in FUNNEL_GATES:
        before = len(survivors)
        survivors = [s for s in survivors if needle not in reason_of(s)]
        stages.append({
            "key": key, "label": label,
            "survivors": len(survivors), "dropped": before - len(survivors),
        })

    queued = sum(1 for s in signals if s.get("trade_queued"))
    stages.append({"key": "queued", "label": "Queued (waiting for entry)",
                   "survivors": queued, "dropped": max(0, len(survivors) - queued)})

    # Independent blocker leaderboard: how many of ALL signals each gate blocks
    # (a signal can fail several). This is the 'which knob matters' view.
    leaderboard = []
    for key, label, needle in FUNNEL_GATES:
        n = sum(1 for s in signals if needle in reason_of(s))
        leaderboard.append({
            "key": key, "label": label, "count": n,
            "pct": round(100 * n / total, 1) if total else 0.0,
        })
    leaderboard.sort(key=lambda r: r["count"], reverse=True)

    # Closest-to-qualifying tradeable setups (fewest failed gates).
    def n_failed(s):
        return sum(1 for _, _, needle in FUNNEL_GATES if needle in reason_of(s))
    tradeable = [s for s in signals if s.get("tradeable")]
    closest = sorted(tradeable, key=n_failed)
    closest_rows = []
    for s in closest[:8]:
        reason = reason_of(s)
        body = reason.split("rejected on latest scan:")[-1].strip() if "rejected" in reason else reason
        closest_rows.append({
            "symbol": s.get("symbol", "?"),
            "direction": (s.get("direction") or "").upper(),
            "lights": s.get("effective_lights"),
            "fails": n_failed(s),
            "reason": body[:160],
            "tv_url": s.get("tv_url"),
        })

    return {
        "last_update": data.get("last_update"),
        "btc_regime": data.get("btc_regime", "unknown"),
        "total": total,
        "tradeable": len(tradeable),
        "queued": queued,
        "stages": stages,
        "leaderboard": leaderboard,
        "closest": closest_rows,
        "thresholds": {
            "volume_mult": VOLUME_GATE_MULTIPLIER,
            "min_lights": MIN_LIGHTS_FOR_RECORD,
            "min_base_lights": MIN_BASE_LIGHTS,
            "top_symbol_limit": TOP_SYMBOL_LIMIT,
        },
    }


def build_top_entries(data: dict, n: int = 5) -> dict:
    """The best entry candidates from the latest scan, ranked by how well they
    fit the strategy. Queued setups (cleared every gate, resting at entry) rank
    first as 'ready'; high-confluence near-misses follow as 'watch', each tagged
    with what still blocks them. Honest: a watch item is NOT a confirmed entry."""
    signals = data.get("signals", []) or []
    cands = []
    for s in signals:
        if not s.get("tradeable"):
            continue
        # Only fresh setups — skip anything already in/through a trade.
        if not (s.get("trade_queued") or s.get("trade_status") == "rejected"):
            continue
        reason = s.get("record_status_reason", "") or ""
        queued = bool(s.get("trade_queued"))
        lights = s.get("effective_lights") or 0
        # Quality bar: ready setups always; watch items need real confluence.
        if not queued and lights < 4:
            continue
        fails = sum(1 for _, _, needle in FUNNEL_GATES if needle in reason)
        blockers = [p.strip() for p in reason.split("rejected on latest scan:")[-1].split(";")
                    if p.strip()] if (not queued and "rejected" in reason) else []
        cands.append({
            "symbol": s.get("symbol", "?"),
            # What the card SHOWS. "MUBARAK/USDT:USDT" is 17 unbreakable
            # characters in a fifth of a row, which is what pushed one card's
            # name across its neighbour. Every other strip already shows the
            # base, so this makes them consistent too.
            "base": (s.get("base") or str(s.get("symbol", "?")).split("/")[0]),
            "direction": (s.get("direction") or "").upper(),
            "lights": lights,
            "conviction": s.get("conviction"),
            "rsi": s.get("rsi"),
            "entry": s.get("entry"),
            "tp": s.get("tp"),
            "sl": s.get("sl"),
            "queued": queued,
            "fails": fails,
            "blockers": blockers[:2],
            "tv_url": s.get("tv_url"),
        })
    # Rank: ready (queued) first, then more lights, then fewer failed gates.
    cands.sort(key=lambda c: (not c["queued"], -c["lights"], c["fails"]))
    return {
        "last_update": data.get("last_update"),
        "btc_regime": data.get("btc_regime", "unknown"),
        "ready": sum(1 for c in cands if c["queued"]),
        "entries": cands[:n],
    }


def build_best_s1_trade(data: dict) -> dict:
    """Single best Strategy 1 candidate right now — entry/SL/TP, R:R and a
    plain-English reason. Half of the Funnel page's 'best trade' hero (the
    other half is Strategy 3, see build_best_s3_trade). Ready (queued) setups
    always outrank watch-only near-misses; if nothing is close, best is None
    rather than forcing a pick."""
    signals = data.get("signals", []) or []
    cands = []
    for s in signals:
        if not s.get("tradeable"):
            continue
        if not (s.get("trade_queued") or s.get("trade_status") == "rejected"):
            continue
        reason = s.get("record_status_reason", "") or ""
        queued = bool(s.get("trade_queued"))
        lights = s.get("effective_lights") or 0
        if not queued and lights < 4:
            continue
        fails = sum(1 for _, _, needle in FUNNEL_GATES if needle in reason)
        entry, sl = _parse_price(s.get("entry")), _parse_price(s.get("sl"))
        tp, tp2 = _parse_price(s.get("tp")), _parse_price(s.get("tp2"))
        rr = None
        rr_ref = tp2 or tp
        if entry and sl and rr_ref:
            risk = abs(entry - sl)
            rr = round(abs(rr_ref - entry) / risk, 2) if risk else None
        why = [d for d in (s.get("details") or []) if d][:2]
        smc = s.get("smc") or {}
        if smc.get("summary"):
            why.append(smc["summary"])
        blockers = [p.strip() for p in reason.split("rejected on latest scan:")[-1].split(";")
                    if p.strip()] if (not queued and "rejected" in reason) else []
        cands.append({
            "symbol": s.get("symbol", "?"),
            "direction": (s.get("direction") or "").upper(),
            "lights": lights,
            "conviction": s.get("conviction"),
            "rsi": s.get("rsi"),
            "entry": entry, "sl": sl, "tp": tp, "tp2": tp2,
            "rr": rr,
            "queued": queued,
            "fails": fails,
            "why": why[:3],
            "blockers": blockers[:2],
            "tv_url": s.get("tv_url"),
        })
    cands.sort(key=lambda c: (not c["queued"], -c["lights"], c["fails"]))
    return {
        "best": cands[0] if cands else None,
        "runner_up": cands[1] if len(cands) > 1 else None,
        "considered": len(cands),
    }


def build_best_s3_trade() -> dict:
    """Best Strategy 3 (Vegas Flag Flip) candidate right now, across
    config.STRATEGY3_SYMBOLS — the S3 half of the Funnel page's 'best trade'
    hero. 'Armed' (the MSB flip already fired, waiting only on Vegas
    agreement) ranks above a plain score-distance guess, since it reflects
    the real arm-and-fire state machine (strategy3_scanner.decide), not a
    heuristic reconstruction of it."""
    import config
    state = strategy3_scanner.load_state()
    rows = []
    for base in config.STRATEGY3_SYMBOLS:
        sym = f"{base}/{config.QUOTE_ASSET}:{config.QUOTE_ASSET}"
        st = state.get(sym, {})
        score = st.get("last_score")
        vegas = st.get("last_vegas")
        holding = st.get("pos_dir")
        armed = bool(st.get("last_flag")) and not st.get("consumed") and not holding
        params = config.strategy3_params(base)

        if params.get("engine") == "occ":
            # OCC symbols have no confluence score/Vegas — describe the
            # open/close-cross state instead of pretending a flag-flip state.
            trend = st.get("last_trend")
            if holding:
                note = f"OCC engine · holding {holding.upper()} until the opposite cross."
            elif trend:
                note = (f"OCC engine · 90m close-MA trend is {trend} — flat until "
                        f"the next open/close cross (stop-and-reverse).")
            else:
                note = "OCC engine · no closed 90m bucket seen yet."
            rows.append({
                "symbol": base, "timeframe": params["timeframe"],
                "notional": params["margin"] * params["leverage"], "leverage": params["leverage"],
                "score": None, "vegas": None, "msb": None,
                "armed_flag": st.get("last_flag"), "holding": holding,
                "lean": None, "dist_to_threshold": None,
                "vegas_agrees": False, "note": note, "seen": st.get("last_seen"),
            })
            continue

        lean = dist = None
        if score is not None:
            long_gap = config.STRATEGY3_SCORE_TH - score
            short_gap = score - (100 - config.STRATEGY3_SCORE_TH)
            lean, dist = ("long", long_gap) if long_gap <= short_gap else ("short", short_gap)
        vegas_agrees = bool(vegas is not None and lean and
                            ((lean == "long" and vegas > 0) or (lean == "short" and vegas < 0)))

        # IMPORTANT: score crossing the threshold does NOT by itself predict a
        # flag — a flag only fires when the MSB trend structure FLIPS while
        # score/ADX/direction line up on that same bar. So only the "armed"
        # state (a flag already fired and is waiting on Vegas) is a genuine
        # "about to trade" signal; anything else is descriptive context only,
        # never phrased as an imminent trade.
        if holding:
            note = f"Already holding {holding.upper()} — a running position, not a new entry."
        elif armed:
            want_color = "green" if st["last_flag"] == "long" else "red"
            note = (f"Flag armed {st['last_flag'].upper()} — waiting ONLY on the Vegas line "
                    f"to turn {want_color} to enter.")
        elif lean:
            bias = f"Current bias {lean} (score {score:.0f}/100), Vegas {'agrees' if vegas_agrees else 'disagrees'}"
            note = (f"{bias} — but no flag is armed right now; one needs the MSB trend "
                    f"structure to flip {lean} first.")
        else:
            note = "No signal history yet — waiting for the next closed candle."

        rows.append({
            "symbol": base, "timeframe": params["timeframe"],
            "notional": params["margin"] * params["leverage"], "leverage": params["leverage"],
            "score": score, "vegas": vegas, "msb": st.get("last_msb"),
            "armed_flag": st.get("last_flag"), "holding": holding,
            "lean": lean, "dist_to_threshold": round(dist, 1) if dist is not None else None,
            "vegas_agrees": vegas_agrees, "note": note, "seen": st.get("last_seen"),
        })

    def rank_key(r):
        return (
            r["holding"] is not None,                       # holding sorts LAST (not a new opportunity)
            not (r["armed_flag"] and not r["holding"]),      # armed-and-unconsumed sorts first
            not r["vegas_agrees"],
            r["dist_to_threshold"] if r["dist_to_threshold"] is not None else 999,
        )
    rows.sort(key=rank_key)
    return {"best": rows[0] if rows else None, "all": rows}


def format_price(val: float) -> str:
    if val is None: return "N/A"
    if val < 0.0001: return f"{val:.8f}"
    if val < 0.01: return f"{val:.6f}"
    if val < 1.0: return f"{val:.4f}"
    return f"{val:.2f}"


def safe_float(value, default=0.0):
    try:
        if value in (None, ""):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


# ONE shared ticker snapshot for the whole web process. Every /api/live_prices
# request used to call the exchange itself: 2.08s measured, polled every 10s by
# the dashboard, so a single open tab held a worker thread for 2 seconds out of
# every 10 and fired a real Binance call each time. Two tabs, two calls.
# Binance has no multi-symbol ticker endpoint — ccxt fetches all of them and
# filters — so asking for 5 symbols costs exactly what asking for 500 does, and
# one shared snapshot is strictly better than N filtered ones.
_ticker_snapshot = TickerSnapshot(rest_client,
                                  ttl=float(os.getenv("LIVE_PRICE_TTL", "8")),
                                  max_stale=float(os.getenv("LIVE_PRICE_MAX_STALE", "60")))


def attach_live(view, keys, anchor="entry", sym="symbol"):
    """Hang a live price and a signed since-alert move on every signal row.

    ONE implementation for all five boards. Each of them fires at a price and
    then goes quiet, so without this a signal found two minutes ago and one
    found six hours ago — with the whole move already spent — render
    identically. That was the owner's actual complaint: "OI fires and price
    already flew".

    `since_pct` is SIGNED BY SIDE so positive always means "it went the way the
    signal pointed". A short that pays is price falling, and printing that as
    -8% next to a bearish read makes the reader do sign arithmetic per card.

    A row missing either leg gets None, never 0.0 — a zero here would assert
    "it has not moved" on precisely the rows that cannot know, which is the
    fabricated-zero shape this codebase has shipped four times.
    """
    # LISTS OF ROWS ONLY, and the caller names them explicitly.
    #
    # The first cut of this accepted a dict too, walking its values as rows.
    # That looked tolerant and was destructive: thrust's `live` key is not a
    # map of rows, it is a nested sub-board whose values are `basis`,
    # `measured`, `horizons` … so the overlay wrote live_px and since_pct INTO
    # the basis block and the payload came back describing prices for objects
    # that are not signals. A sibling key, `confirmed`, is the integer 40 —
    # iterating that just raised and took the board's whole overlay down.
    #
    # Guessing the shape is what broke it, so nothing is guessed: a key that
    # does not hold a list is skipped, and picking the right keys is the
    # caller's job because only the caller knows which of them are signals.
    rows = []
    for k in keys:
        v = view.get(k)
        if isinstance(v, list):
            rows.extend(r for r in v if isinstance(r, dict))
    if not rows:
        return view
    px, age = live_prices_for([r.get(sym) for r in rows])
    for r in rows:
        live = px.get(r.get(sym))
        a = r.get(anchor)
        r["live_px"] = live
        if live and a:
            raw = (live - a) / a * 100.0
            r["since_pct"] = round(raw if r.get("side") != "short" else -raw, 2)
        else:
            r["since_pct"] = None
    view["px_age"] = round(age, 1) if age is not None else None
    return view


def live_prices_for(symbols):
    """{ccxt symbol: last price} from the shared snapshot, plus its age.

    Split out because two boards now need the same thing for the same reason:
    a signal card that shows the price it FIRED at, with no price beside it,
    cannot answer the only question the reader has — is this still there, or
    has it already gone. Never raises; a board without live prices degrades to
    the anchor alone rather than to an error.
    """
    want = [x for x in dict.fromkeys(symbols) if x]
    if not want:
        return {}, None
    try:
        tickers, age = _ticker_snapshot.get(want)
        return ({k: (v or {}).get("last") for k, v in (tickers or {}).items()},
                age)
    except Exception as exc:  # noqa: BLE001
        print(f"[live] snapshot failed: {exc}")
        return {}, None


def fetch_live_tickers(symbols):
    """Prices for `symbols` from the shared snapshot. Never blocks on the
    exchange unless the snapshot is older than max_stale."""
    unique_symbols = []
    seen = set()
    for symbol in symbols:
        if not symbol or symbol in seen:
            continue
        unique_symbols.append(symbol)
        seen.add(symbol)

    if not unique_symbols:
        return {}

    try:
        tickers, _age = _ticker_snapshot.get(unique_symbols)
        return tickers
    except RateLimitCooldownError as exc:
        print(f"Live-price refresh skipped during REST cooldown: {exc}")
        return {}
    except Exception as exc:  # noqa: BLE001 — a price board must never 500
        print(f"Live-price refresh failed: {exc}")
        return {}


def csrf_token():
    token = session.get('_csrf_token')
    if not token:
        token = secrets.token_hex(16)
        session['_csrf_token'] = token
    return token


def validate_csrf():
    expected = session.get('_csrf_token')
    supplied = request.form.get('csrf_token') or request.headers.get('X-CSRFToken')
    if not expected or expected != supplied:
        abort(400, description="Invalid CSRF token")


def request_queue_clear():
    try:
        with open(CLEAR_QUEUE_REQUEST_FILE, "w", encoding="utf-8") as f:
            f.write(str(datetime.now().timestamp()))
    except OSError as exc:
        print(f"Error writing queue-clear request: {exc}")


def clear_queued_signals_from_scan_data():
    data = load_data()
    signals = data.get("signals", [])
    if not isinstance(signals, list):
        return
    data["signals"] = [
        s for s in signals
        if not (
            isinstance(s, dict)
            and (s.get("trade_status") == "queued" or (s.get("trade_queued") and not s.get("trade_recorded")))
        )
    ]
    temp_path = atomic_io.tmp_path(DATA_FILE)
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, default=_default_json_encoder)
    os.replace(temp_path, DATA_FILE)


def scan_record_trade_status(record) -> str | None:
    status = (getattr(record, "status", "") or "").upper()
    if status == "PENDING":
        return "active"
    if status == "TP1_PARTIAL":
        return "tp1_partial"
    if status in {"TP", "TP1", "TP2"}:
        return "tp"
    if status == "SL":
        return "sl"
    if status == "MANUAL_CLOSE":
        return "manual_close"
    return None


def scan_record_trade_reason(record) -> str:
    status = (getattr(record, "status", "") or "").upper()
    pnl = getattr(record, "pnl_pct", None)
    if status == "TP1_PARTIAL":
        booked = f"+{pnl:.1f}% banked" if pnl is not None else "50% closed"
        return f"Partial take profit at TP1 ({booked}), trailing rest to TP2"
    if status == "PENDING":
        return "trade active"
    trade_status = scan_record_trade_status(record)
    if trade_status == "tp":
        return f"TP hit ({'+' if pnl and pnl > 0 else ''}{pnl:.1f}%)" if pnl is not None else "TP target hit"
    if trade_status == "sl":
        return f"SL hit ({pnl:.1f}%)" if pnl is not None else "SL stop hit"
    if trade_status == "manual_close":
        return "Trade manually closed by user"
    return "trade recorded"


def load_recent_record_states(max_closed_hours: int = 24) -> dict[tuple[str, str], dict]:
    state_map: dict[tuple[str, str], dict] = {}
    now = datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None)
    cutoff = now - timedelta(hours=max_closed_hours)

    records = SignalRecord.query.order_by(SignalRecord.timestamp.desc()).all()
    for record in records:
        trade_status = scan_record_trade_status(record)
        if not trade_status:
            continue

        if trade_status != "active" and trade_status != "tp1_partial":
            closed_at = record.exit_timestamp or record.timestamp
            if not closed_at or closed_at < cutoff:
                continue

        key = (record.symbol, record.direction)
        if key in state_map:
            continue

        # Determine which TP/SL to show
        status = (getattr(record, "status", "") or "").upper()
        if status == "TP1_PARTIAL":
            # Show TP2 as target and entry as stop
            tp_price = record.tp2_price
            sl_price = record.entry_price
        else:
            tp_price = record.tp1_price
            sl_price = record.sl_price

        state_map[key] = {
            "trade_status": trade_status,
            "record_status_reason": scan_record_trade_reason(record),
            "entry": format_price(record.entry_price) if record.entry_price is not None else None,
            "tp": format_price(tp_price) if tp_price is not None else None,
            "tp2": format_price(record.tp2_price) if record.tp2_price is not None else None,
            "sl": format_price(sl_price) if sl_price is not None else None,
            "exit_price": format_price(record.exit_price) if record.exit_price is not None else None,
        }

    return state_map


def sync_record_states_in_scan_data() -> None:
    data = load_data()
    signals = data.get("signals", [])
    if not isinstance(signals, list):
        return

    state_map = load_recent_record_states()
    for item in signals:
        if not isinstance(item, dict):
            continue

        key = (item.get("symbol"), item.get("direction"))
        state = state_map.get(key)
        if state:
            item["trade_status"] = state["trade_status"]
            item["trade_queued"] = False
            item["trade_recorded"] = True
            item["record_status_reason"] = state["record_status_reason"]
            item["entry"] = state["entry"]
            item["tp"] = state["tp"]
            item["tp2"] = state.get("tp2")
            item["sl"] = state["sl"]
            if state.get("exit_price") is not None:
                item["exit_price"] = state["exit_price"]
            else:
                item.pop("exit_price", None)
            continue

        if (item.get("trade_status") or "").lower() not in {"active", "pending", "tp", "sl", "manual_close", "tp1_partial"}:
            continue

        item.pop("trade_status", None)
        item["trade_queued"] = False
        item["trade_recorded"] = False
        item.pop("record_status_reason", None)
        item.pop("entry", None)
        item.pop("tp", None)
        item.pop("sl", None)
        item.pop("exit_price", None)

    temp_path = atomic_io.tmp_path(DATA_FILE)
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, default=_default_json_encoder)
    os.replace(temp_path, DATA_FILE)


# Single source of truth for the static-asset cache-bust query (?v=...). Bump
# this ONE value whenever app.css / i18n.js change and every template busts its
# cache — no more hunting down 10 hardcoded copies (which once shipped an
# unstyled page to users). Templates reference it as ?v={{ asset_ver }}.
ASSET_VER = "20261218"   # 🐺 Lobo the mascot (mascot.js + .lobo styles) · 👑 ultimate card + push-title phrases (i18n table) · ⭐ = 最佳篩選 + evidence badges (i18n table) · 🕐 ↻ dashboard clock+refresh (poll.js wolfPollNow, feedhealth mark/since) · UX pass · two-way i18n · strategy2 explainer i18n · [hidden] wins site-wide, dashboard header gap, performance labels


@app.context_processor
def inject_csrf_token():
    return {"csrf_token": csrf_token, "asset_ver": ASSET_VER, "page_build": page_build}


# ↻ on the dashboard reloads every board in place. That brings new DATA but not
# a new PAGE: an iPhone home-screen app has no reload button, and it kept a
# dashboard open for days across deploys. The page carries the build it was
# rendered from, and ↻ does a full reload only when the server's differs.
# Templates hot-reload and ASSET_VER is bumped by hand, so the build is the
# newest mtime of the files the page is made of, not ASSET_VER.
_PAGE_BUILD = {"at": 0.0, "v": ""}


def page_build() -> str:
    if time.time() - _PAGE_BUILD["at"] > 5:
        here = os.path.dirname(os.path.abspath(__file__))
        paths = [os.path.join(here, "templates", n) for n in ("index.html", "_nav.html", "_dash_now.html")]
        sdir = os.path.join(here, "static")
        try:
            paths += [os.path.join(sdir, n) for n in os.listdir(sdir) if n.endswith((".js", ".css"))]
        except OSError:
            pass
        m = 0
        for p in paths:
            try:
                m = max(m, int(os.path.getmtime(p)))
            except OSError:
                pass
        _PAGE_BUILD.update(at=time.time(), v=f"{ASSET_VER}.{m}")
    return _PAGE_BUILD["v"]


@app.route("/api/page_ver")
@login_required
def api_page_ver():
    return jsonify({"ver": page_build()})


# ── gzip responses ──────────────────────────────────────────────────────────
# The dashboard renders ~500KB of HTML (signal tables + inline CSS/JS) and was
# being shipped raw over the Cloudflare tunnel on every load. Text compresses
# ~80-87%, so this is the single biggest latency win available and it costs a
# few ms of CPU. Implemented with the stdlib rather than flask-compress on
# purpose: requirements.txt is deliberately pinned ("a live-money bot must not
# absorb surprise upgrades") and this is ~30 lines we fully control.
#
# Fail-soft by design: any error compressing returns the original response, so
# a bad edge case degrades to today's behaviour instead of a 500.
_GZIP_MIN_BYTES = 1024          # below this, framing overhead outweighs the win
_GZIP_TYPES = (
    "text/html", "text/css", "text/plain", "text/xml", "text/javascript",
    "application/json", "application/javascript", "application/manifest+json",
    "image/svg+xml",
)


@app.after_request
def compress_response(response):
    try:
        if "gzip" not in request.headers.get("Accept-Encoding", "").lower():
            return response
        # Never touch an already-encoded body, a streamed feed, or an empty one.
        if response.headers.get("Content-Encoding"):
            return response
        if response.mimetype == "text/event-stream" or response.status_code < 200 or response.status_code in (204, 304):
            return response
        if response.mimetype not in _GZIP_TYPES:
            return response
        # Static files come back in passthrough mode (a file wrapper); reading
        # them requires opting out of it first. The wrapper then has to be
        # closed by hand — get_data() drains it into memory but never releases
        # the descriptor, so without this every /static hit leaks an open file
        # until GC. CI's `-W error::Warning` surfaced it as an unraisable
        # ResourceWarning; on the live server it would have been a slow FD leak.
        source = response.response if response.direct_passthrough else None
        if source is not None:
            response.direct_passthrough = False
        data = response.get_data()          # materialises the body, drains source
        if source is not None:
            closer = getattr(source, "close", None)
            if callable(closer):
                closer()
        if len(data) < _GZIP_MIN_BYTES:
            return response
        packed = gzip.compress(data, 6)
        if len(packed) >= len(data):    # already-compressed payload (e.g. a png)
            return response
        response.set_data(packed)
        response.headers["Content-Encoding"] = "gzip"
        response.headers["Content-Length"] = str(len(packed))
        # Critical for any cache in front of us (the tunnel, a browser, a proxy):
        # without this a gzipped body can be replayed to a client that can't read
        # it. Flask already varies on Cookie, so add rather than overwrite.
        response.vary.add("Accept-Encoding")
    except Exception as e:  # noqa: BLE001 — compression must never break a page
        print(f"gzip skipped: {e}")
    return response


@app.after_request
def security_headers(response):
    """The browser-side half of login security. None of these change what a
    page does; each closes one way of abusing it:
      · X-Frame-Options / frame-ancestors — no other site can load this one
        in a frame and trick a tap onto its buttons (clickjacking);
      · nosniff — a JSON or text reply is never run as a script;
      · Referrer-Policy — a link out never carries a page address with a query;
      · HSTS, over HTTPS only — once seen, the browser never tries plain http."""
    h = response.headers
    h.setdefault("X-Frame-Options", "SAMEORIGIN")
    h.setdefault("Content-Security-Policy", "frame-ancestors 'self'")
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    try:
        if request.is_secure:
            h.setdefault("Strict-Transport-Security", "max-age=15552000")
    except RuntimeError:
        pass
    return response


@app.after_request
def remember_signed_in_device(response):
    """A browser already signed in to an account is a device the owner uses:
    give it the remembered-device cookie now, not at its next login. That is
    what keeps a stranger's password guessing from ever locking the owner's
    own phone out (login_guard) — and it has to cover the phones that were
    signed in before this existed."""
    try:
        if (request.method == "GET" and response.status_code == 200
                and response.mimetype == "text/html" and current_user.is_authenticated
                and not _device_id_for(current_user)):
            _remember_device(response, current_user)
    except Exception as exc:  # noqa: BLE001 — never break a page over a cookie
        print(f"[login] remember-device failed: {exc}")
    return response


@app.before_request
def require_password_change():
    """An account whose password was found guessable at sign-in goes to
    /password until it is changed. Pages only: the API keeps answering, so a
    dashboard already open does not break mid-read."""
    try:
        if not current_user.is_authenticated or not login_guard.weak(current_user.id):
            return None
    except Exception:  # noqa: BLE001
        return None
    p = request.path or ""
    if (p.startswith(("/api/", "/static/")) or p in ("/sw.js", "/manifest.webmanifest", "/favicon.ico")
            or request.endpoint in ("password_page", "logout", "login")):
        return None
    return redirect(url_for("password_page"))


@app.before_request
def protect_post_requests():
    # /line/webhook is POSTed by LINE's servers (no session): it authenticates
    # with the channel-secret signature inside the route, not a CSRF token.
    if request.method == "POST" and request.endpoint != "line_webhook":
        validate_csrf()


def is_win_record(record) -> bool:
    return record.status in ['TP', 'TP1', 'TP2']


def is_loss_record(record) -> bool:
    return record.status == 'SL'


def generate_tradingview_url(symbol: str) -> str:
    base_symbol = symbol.split("/")[0].split(":")[0]
    return f"https://www.tradingview.com/chart/?symbol=BINANCE:{base_symbol}{QUOTE_ASSET}.P"


def build_win_rate_stats(records):
    wins = sum(1 for r in records if is_win_record(r))
    losses = sum(1 for r in records if is_loss_record(r))
    closed = wins + losses
    return {
        "wins": wins,
        "losses": losses,
        "closed": closed,
        "win_rate": round((wins / closed * 100), 2) if closed > 0 else 0.0,
    }


def get_qualified_records(records):
    return [r for r in records if (r.lights_count or 0) >= MIN_LIGHTS_FOR_RECORD]


def _edge_block(group):
    """Win-rate + expectancy summary for a list of closed records."""
    wins = sum(1 for r in group if is_win_record(r))
    losses = sum(1 for r in group if is_loss_record(r))
    decided = wins + losses
    pnls = [r.pnl_pct for r in group if r.pnl_pct is not None]
    expectancy = (sum(pnls) / len(pnls)) if pnls else 0.0
    return {
        "total": decided,
        "wins": wins,
        "losses": losses,
        "win_rate": round(wins / decided * 100, 1) if decided else 0.0,
        "expectancy": round(expectancy, 2),
        "total_pnl": round(sum(pnls), 2),
    }


def build_circuit_state(records):
    """Daily circuit-breaker state, mirroring bot.py's enforced logic exactly:
    the bot halts NEW trades when, for the current day (Taiwan time), the count
    of LOSING (SL) trades reaches DAILY_MAX_LOSSES, OR the summed PnL of those
    losing trades falls to DAILY_MAX_DRAWDOWN_PCT. (Wins do NOT offset the
    drawdown trigger — it tracks loss magnitude only, like record_daily_loss.)
    """
    closed = [r for r in records if is_win_record(r) or is_loss_record(r)]
    now_tw = datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None)
    today = now_tw.date()
    todays = [r for r in closed if (r.exit_timestamp or r.timestamp)
              and (r.exit_timestamp or r.timestamp).date() == today]

    todays_losses = [r for r in todays if is_loss_record(r)]
    losses_today = len(todays_losses)
    # Sum of losing-trade PnL only (negative) — matches the bot's drawdown_pct.
    loss_drawdown = round(sum((r.pnl_pct or 0.0) for r in todays_losses), 2)
    # Net P&L of all closed trades today (wins + losses) — shown for context.
    today_net_pnl = round(sum((r.pnl_pct or 0.0) for r in todays), 2)

    halted_losses = losses_today >= DAILY_MAX_LOSSES
    halted_dd = loss_drawdown <= DAILY_MAX_DRAWDOWN_PCT
    return {
        "today_trades": len(todays),
        "today_net_pnl": today_net_pnl,
        "losses_today": losses_today,
        "loss_drawdown": loss_drawdown,
        "max_losses": DAILY_MAX_LOSSES,
        "max_drawdown_pct": DAILY_MAX_DRAWDOWN_PCT,
        "halted": bool(halted_losses or halted_dd),
        "halt_reason": ("loss limit reached" if halted_losses
                        else "daily drawdown hit" if halted_dd else ""),
    }


def build_performance_analytics(records):
    """Compute drawdown, edge breakdowns, calendar P&L, time-of-day and the
    daily circuit-breaker state from the qualified records. Pure read-only —
    everything is derived from existing SignalRecord fields."""
    closed = [r for r in records if is_win_record(r) or is_loss_record(r)]
    closed.sort(key=lambda r: (r.exit_timestamp or r.timestamp))

    # ── Equity curve + drawdown (underwater) ────────────────────────────
    equity = 0.0
    peak = 0.0
    max_dd = 0.0
    peak_date = None
    curve = []
    for r in closed:
        equity += (r.pnl_pct or 0.0)
        if equity >= peak:
            peak = equity
            peak_date = r.exit_timestamp or r.timestamp
        dd = equity - peak  # <= 0
        max_dd = min(max_dd, dd)
        when = (r.exit_timestamp or r.timestamp)
        curve.append({
            "t": when.strftime("%Y-%m-%d %H:%M") if when else "",
            "equity": round(equity, 2),
            "drawdown": round(dd, 2),
        })
    current_dd = curve[-1]["drawdown"] if curve else 0.0
    # Days underwater = since the equity last printed a new high.
    dd_duration_days = 0.0
    if current_dd < 0 and peak_date and closed:
        last_date = closed[-1].exit_timestamp or closed[-1].timestamp
        if last_date:
            dd_duration_days = round((last_date - peak_date).total_seconds() / 86400, 1)

    # ── Edge breakdowns ─────────────────────────────────────────────────
    zones = {}
    for r in closed:
        zones.setdefault(r.smc_zone or "None", []).append(r)
    edge_by_smc = {k: _edge_block(v) for k, v in zones.items()}

    edge_by_trend = {
        "Aligned": _edge_block([r for r in closed if r.trend_aligned is True]),
        "Contrary": _edge_block([r for r in closed if r.trend_aligned is False]),
    }

    # ── LONG vs SHORT split (includes still-open trades so you can see shorts
    #    firing before they close) ─────────────────────────────────────────
    def _dir_block(direction):
        rs = [r for r in records if r.direction == direction]
        decided = [r for r in rs if is_win_record(r) or is_loss_record(r)]
        wins = sum(1 for r in decided if is_win_record(r))
        losses = sum(1 for r in decided if is_loss_record(r))
        open_n = len(rs) - len(decided)
        pnl = sum(r.pnl_pct for r in rs if r.pnl_pct is not None)
        block = _edge_block(decided)  # win_rate + expectancy over closed
        block.update({
            "signals": len(rs),
            "open": open_n,
            "wins": wins,
            "losses": losses,
            "total_pnl": round(pnl, 2),
        })
        return block
    direction_split = {"LONG": _dir_block("LONG"), "SHORT": _dir_block("SHORT")}

    # ── Calendar P&L (by realised/exit date) ────────────────────────────
    calendar = {}
    for r in closed:
        when = r.exit_timestamp or r.timestamp
        if not when:
            continue
        key = when.strftime("%Y-%m-%d")
        calendar[key] = round(calendar.get(key, 0.0) + (r.pnl_pct or 0.0), 2)

    # ── Time-of-day / day-of-week edge (by entry time) ──────────────────
    dow_labels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    by_dow = {i: [] for i in range(7)}
    by_hour = {i: [] for i in range(24)}
    for r in closed:
        if not r.timestamp:
            continue
        by_dow[r.timestamp.weekday()].append(r)
        by_hour[r.timestamp.hour].append(r)
    weekday_stats = [{"label": dow_labels[i], **_edge_block(by_dow[i])} for i in range(7)]
    hour_stats = [{"label": f"{i:02d}", **_edge_block(by_hour[i])} for i in range(24)]

    circuit = build_circuit_state(records)

    # ── Total-PnL breakdown (every record that contributes to the number) ──
    contributors = []
    for r in records:
        if r.pnl_pct is None:
            continue
        contributors.append({
            "symbol": r.symbol.split("/")[0],
            "direction": r.direction,
            "status": r.status,
            "partial": r.status == "TP1_PARTIAL",
            "pnl": round(r.pnl_pct, 2),
        })
    contributors.sort(key=lambda x: x["pnl"], reverse=True)
    pnl_realized = round(sum(c["pnl"] for c in contributors if not c["partial"]), 2)
    pnl_open = round(sum(c["pnl"] for c in contributors if c["partial"]), 2)
    pnl_total = round(pnl_realized + pnl_open, 2)

    # ── Per conviction-tier breakdown (which trades won / lost / still in) ──
    def _outcome(r):
        if r.status in ("TP", "TP1", "TP2"):
            return "WIN"
        if r.status == "SL":
            return "LOSS"
        if r.status == "TP1_PARTIAL":
            return "PARTIAL"
        if r.status == "MANUAL_CLOSE":
            return "CLOSED"
        return "PENDING"

    def _tier_list(predicate):
        # ordered: open/in-trade first, then wins, then losses; newest first within
        order = {"PARTIAL": 0, "PENDING": 1, "WIN": 2, "CLOSED": 3, "LOSS": 4}
        items = []
        for r in records:
            if not predicate(r.lights_count or 0):
                continue
            items.append({
                "symbol": r.symbol.split("/")[0],
                "direction": r.direction,
                "status": r.status,
                "outcome": _outcome(r),
                "pnl": round(r.pnl_pct, 2) if r.pnl_pct is not None else None,
                "ts": r.timestamp.timestamp() if r.timestamp else 0,
            })
        items.sort(key=lambda x: (order.get(x["outcome"], 9), -x["ts"]))
        return items

    tier_breakdown = {
        "4": _tier_list(lambda n: n == 4),
        "5": _tier_list(lambda n: n == 5),
        "6": _tier_list(lambda n: n >= 6),
    }

    return {
        "curve": curve,
        "max_drawdown": round(max_dd, 2),
        "current_drawdown": round(current_dd, 2),
        "dd_duration_days": dd_duration_days,
        "edge_by_smc": edge_by_smc,
        "edge_by_trend": edge_by_trend,
        "direction_split": direction_split,
        "calendar": calendar,
        "weekday_stats": weekday_stats,
        "hour_stats": hour_stats,
        "circuit": circuit,
        "pnl_contributors": contributors,
        "pnl_realized": pnl_realized,
        "pnl_open": pnl_open,
        "pnl_total": pnl_total,
        "tier_breakdown": tier_breakdown,
    }


def build_dashboard_summary(scan_data=None):
    if scan_data is None:
        scan_data = load_data()

    signals = [s for s in scan_data.get("signals", []) if isinstance(s, dict)]
    total_signals = len(signals)
    long_signals = sum(1 for s in signals if s.get("direction") == "LONG")
    short_signals = sum(1 for s in signals if s.get("direction") == "SHORT")
    queued_count = sum(1 for s in signals if (s.get("trade_status") or "").lower() == "queued")
    active_signal_count = sum(1 for s in signals if (s.get("trade_status") or "").lower() in {"active", "pending", "tp1_partial"})
    rejected_count = sum(1 for s in signals if (s.get("trade_status") or "").lower() == "rejected")
    tp_count = sum(1 for s in signals if (s.get("trade_status") or "").lower() == "tp")
    sl_count = sum(1 for s in signals if (s.get("trade_status") or "").lower() == "sl")
    max_conviction_count = sum(1 for s in signals if safe_float(s.get("effective_lights"), 0) >= 5)
    high_conviction_count = sum(1 for s in signals if safe_float(s.get("effective_lights"), 0) >= 4)

    rsi_values = [safe_float(s.get("rsi"), None) for s in signals if s.get("rsi") not in (None, "")]
    rsi_values = [r for r in rsi_values if r is not None]
    # None, not 0.0. An RSI of 0 is the most oversold reading that exists, and
    # printing it for "we have no readings" puts the strongest bearish number
    # on the dashboard precisely when the scan came back empty.
    avg_rsi = round(sum(rsi_values) / len(rsi_values), 1) if rsi_values else None
    overbought_count = sum(1 for r in rsi_values if r >= RSI_UPPER_THRESHOLD)
    oversold_count = sum(1 for r in rsi_values if r <= RSI_LOWER_THRESHOLD)

    total_bias = long_signals + short_signals
    long_signal_pct = round((long_signals / total_bias) * 100, 1) if total_bias else 0.0
    short_signal_pct = round((short_signals / total_bias) * 100, 1) if total_bias else 0.0
    if long_signals > short_signals:
        signal_bias = "LONG lean"
    elif short_signals > long_signals:
        signal_bias = "SHORT lean"
    else:
        signal_bias = "Balanced"

    records = get_qualified_records(SignalRecord.query.order_by(SignalRecord.timestamp.desc()).all())
    pending_records = [r for r in records if r.status in ('PENDING', 'TP1_PARTIAL')]
    closed_records = [r for r in records if is_win_record(r) or is_loss_record(r)]
    recent_closed = sorted(closed_records, key=lambda r: r.exit_timestamp or r.timestamp, reverse=True)[:20]
    recent_stats = build_win_rate_stats(recent_closed)

    avg_win = round(
        sum(r.pnl_pct for r in closed_records if is_win_record(r) and r.pnl_pct is not None) / max(1, sum(1 for r in closed_records if is_win_record(r))),
        2,
    ) if any(is_win_record(r) and r.pnl_pct is not None for r in closed_records) else 0.0
    avg_loss = round(
        sum(r.pnl_pct for r in closed_records if is_loss_record(r) and r.pnl_pct is not None) / max(1, sum(1 for r in closed_records if is_loss_record(r))),
        2,
    ) if any(is_loss_record(r) and r.pnl_pct is not None for r in closed_records) else 0.0

    def build_subset_stats(subset):
        stats = build_win_rate_stats(subset)
        return {
            "wins": stats["wins"],
            "losses": stats["losses"],
            "closed": stats["closed"],
            "win_rate": round(stats["win_rate"], 1),
        }

    long_records = [r for r in closed_records if r.direction == "LONG"]
    short_records = [r for r in closed_records if r.direction == "SHORT"]
    lights_4_records = [r for r in closed_records if (r.lights_count or 0) == 4]
    lights_5_records = [r for r in closed_records if (r.lights_count or 0) == 5]
    lights_6plus_records = [r for r in closed_records if (r.lights_count or 0) >= 6]

    direction_stats = {
        "long": build_subset_stats(long_records),
        "short": build_subset_stats(short_records),
    }
    conviction_stats = {
        "lights_4": build_subset_stats(lights_4_records),
        "lights_5": build_subset_stats(lights_5_records),
        "lights_6plus": build_subset_stats(lights_6plus_records),
    }

    best_edge_label = "No closed trades yet"
    best_edge_note = "Need more history"
    candidates = []
    if direction_stats["long"]["closed"] > 0:
        candidates.append(("LONG side", direction_stats["long"]["win_rate"], direction_stats["long"]["closed"]))
    if direction_stats["short"]["closed"] > 0:
        candidates.append(("SHORT side", direction_stats["short"]["win_rate"], direction_stats["short"]["closed"]))
    if conviction_stats["lights_4"]["closed"] > 0:
        candidates.append(("4-light setups", conviction_stats["lights_4"]["win_rate"], conviction_stats["lights_4"]["closed"]))
    if conviction_stats["lights_5"]["closed"] > 0:
        candidates.append(("5-light setups", conviction_stats["lights_5"]["win_rate"], conviction_stats["lights_5"]["closed"]))
    if conviction_stats["lights_6plus"]["closed"] > 0:
        candidates.append(("6+ light setups", conviction_stats["lights_6plus"]["win_rate"], conviction_stats["lights_6plus"]["closed"]))
    if candidates:
        best_name, best_wr, best_closed = max(candidates, key=lambda item: (item[1], item[2]))
        best_edge_label = best_name
        best_edge_note = f"{best_wr:.1f}% win rate over {best_closed} closed trades"

    return {
        "btc_regime": scan_data.get("btc_regime", "neutral"),
        "signals": {
            "total": total_signals,
            "long": long_signals,
            "short": short_signals,
            "queued": queued_count,
            "active": active_signal_count,
            "rejected": rejected_count,
            "tp": tp_count,
            "sl": sl_count,
            "avg_rsi": avg_rsi,
            "overbought": overbought_count,
            "oversold": oversold_count,
            "max_conviction": max_conviction_count,
            "high_conviction": high_conviction_count,
            "long_pct": long_signal_pct,
            "short_pct": short_signal_pct,
            "bias": signal_bias,
        },
        # THE SCAN'S OWN CLOCK. Every number in this payload comes from
        # scan_results.json, which is written ONCE AN HOUR, and the panel
        # refreshes on a far shorter cycle — so without this it can only be
        # read as "now". /api/top_entries has always shipped it; this one was
        # the last board reading that file with no way to say how old it is.
        "last_update": scan_data.get("last_update"),
        "trades": {
            "qualified_total": len(records),
            "pending": len(pending_records),
            "closed": len(closed_records),
            "recent_closed": recent_stats["closed"],
            "recent_win_rate": round(recent_stats["win_rate"], 1),
            "recent_wins": recent_stats["wins"],
            "recent_losses": recent_stats["losses"],
            "avg_win": avg_win,
            "avg_loss": avg_loss,
            "best_edge_label": best_edge_label,
            "best_edge_note": best_edge_note,
        },
        "direction": direction_stats,
        "conviction": conviction_stats,
    }

def clean_signals(signals, records):
    # Collect symbols that already have active/pending records
    active_symbols = set()
    for rec in records:
        if rec.status in ["PENDING", "TP1_PARTIAL"]:
            active_symbols.add(rec.symbol)
    
    cleaned_signals = []
    for signal in signals:
        if not isinstance(signal, dict):
            continue
        
        is_queued = signal.get("trade_status") == "queued" or (
            not signal.get("trade_status") and signal.get("trade_queued") and not signal.get("trade_recorded")
        )
        
        # Skip queued signals if symbol already has active/pending record
        if is_queued and signal.get("symbol") in active_symbols:
            continue
            
        cleaned_signals.append(signal)
    
    return cleaned_signals

@login_manager.user_loader
def load_user(user_id):
    """Resolve the cookie to a user — and reject it if the login was superseded.

    ONE ACCOUNT, ONE ACTIVE LOGIN. The cookie carries "<id>|<session_token>".
    A fresh login rotates the token on the row, so every cookie minted earlier
    now disagrees and resolves to None: those devices are signed out on their
    very next request. Sharing one account across people stops working, which
    is the whole point.

    NOT DONE BY IP, deliberately. "One address" is the obvious reading, but IP
    is both too strict and too loose here: a phone on mobile data changes IP
    constantly (the real owner would be logged out at random), while two people
    sharing a home or behind the same CGNAT would both pass. Binding to the
    LOGIN EVENT instead targets exactly the thing being prevented — the same
    credentials in use in two places at once — and never punishes one person
    moving between networks. last_login_ip is recorded for visibility only.

    Legacy cookies (issued before this column existed) have no "|" and are
    accepted once, so nobody is force-logged-out by the upgrade itself; the
    next login gives them a versioned one.
    """
    raw = str(user_id or "")
    uid, sep, token = raw.partition("|")
    try:
        user = db.session.get(User, int(uid))
    except (TypeError, ValueError):
        return None
    if user is None:
        return None
    if not sep:
        return user                      # pre-upgrade cookie — honoured once
    if not user.session_token:
        return user                      # never logged in since the upgrade
    # constant-time: this token is a credential like any other
    return user if secrets.compare_digest(token, user.session_token) else None

@app.route("/register", methods=['GET', 'POST'])
def register():
    if not ALLOW_PUBLIC_REGISTRATION:
        if request.method == 'POST':
            flash('Public registration is disabled. Please contact the admin.', 'danger')
            return redirect(url_for('login'))
        return render_template("register.html", registration_enabled=False)

    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        user_exists = User.query.filter_by(username=username).first()
        if user_exists:
            flash('Username already exists.', 'danger')
            return redirect(url_for('register'))
        
        hashed_password = generate_password_hash(password, method='pbkdf2:sha256')
        
        # The first user registered becomes an admin automatically
        is_first_user = User.query.count() == 0
        new_user = User(username=username, password=hashed_password, is_admin=is_first_user)
        
        db.session.add(new_user)
        db.session.commit()
        
        flash('Registration successful! Please login.', 'success')
        return redirect(url_for('login'))
    
    return render_template("register.html", registration_enabled=True)

@app.route("/admin/users")
@admin_required
def admin_users():
    users = User.query.all()
    now = time.time()
    sec = {}
    for u in users:
        why = None
        try:
            why = _pwrules.weak_reason(u.username, u.password)
        except Exception:  # noqa: BLE001
            pass
        flagged = login_guard.weak(u.id)
        sec[u.id] = {"weak": why or ("guessable — found at sign-in" if flagged else None),
                     "locked_until": login_guard.locked_until(u.username, now)}
    return render_template("admin_users.html", users=users, sec=sec, guard=login_guard.status(now),
                           min_len=_pwrules.MIN_LEN, now=now)

@app.route("/admin/create_user", methods=['POST'])
@admin_required
def create_user():
    username = (request.form.get('username') or '').strip()
    password = request.form.get('password') or ''
    is_admin = request.form.get('is_admin') == 'on'

    if not username or not password:
        flash("Username and password are required.", "danger")
        return redirect(url_for('admin_users'))
    if User.query.filter_by(username=username).first():
        flash("Username already exists.", "danger")
        return redirect(url_for('admin_users'))

    bad = _pwrules.problem(username, password)
    if bad:
        # The two guessable accounts found on 2026-09-28 were made here, when
        # this form took any password at all.
        flash(f"Password not accepted: {bad['en']}.", "danger")
        return redirect(url_for('admin_users'))
    hashed_password = generate_password_hash(password, method='pbkdf2:sha256')
    db.session.add(User(username=username, password=hashed_password, is_admin=is_admin))
    db.session.commit()
    flash(f"User {username} created successfully.", "success")
    return redirect(url_for('admin_users'))


@app.route("/admin/reset_password/<int:user_id>", methods=["POST"])
@admin_required
def admin_reset_password(user_id):
    """Set someone's password for them — the way back in for an account whose
    guessable password is refused on new devices. Signs that account out
    everywhere and forgets its remembered devices."""
    user = db.session.get(User, user_id)
    pw = request.form.get("password") or ""
    if user is None:
        flash("User not found.", "danger")
        return redirect(url_for("admin_users"))
    bad = _pwrules.problem(user.username, pw)
    if bad:
        flash(f"Password not accepted: {bad['en']}.", "danger")
        return redirect(url_for("admin_users"))
    user.password = generate_password_hash(pw, method="pbkdf2:sha256")
    user.new_session_token()
    db.session.commit()
    login_guard.password_changed(user.id)
    login_guard.unlock(user.username)
    _log_login("PASSWORD RESET", user.username, request.remote_addr or "unknown", "by an admin")
    resp = redirect(url_for("admin_users"))
    if user.id == current_user.id:
        # Your own account: every OTHER device is out; this one stays in.
        login_user(user)
        _remember_device(resp, user)
        flash("Your password was reset; every other device is signed out.", "success")
    else:
        flash(f"Password for {user.username} reset; every device on that account is signed out.", "success")
    return resp


@app.route("/admin/signout/<int:user_id>", methods=["POST"])
@admin_required
def admin_signout(user_id):
    """Sign an account out of every device (and forget them), password unchanged."""
    user = db.session.get(User, user_id)
    if user is None:
        flash("User not found.", "danger")
        return redirect(url_for("admin_users"))
    user.new_session_token()
    db.session.commit()
    login_guard.password_changed(user.id)
    if user.id == current_user.id:
        return redirect(url_for("login"))
    flash(f"{user.username} is signed out on every device.", "success")
    return redirect(url_for("admin_users"))


@app.route("/admin/unlock/<int:user_id>", methods=["POST"])
@admin_required
def admin_unlock(user_id):
    user = db.session.get(User, user_id)
    if user is not None and login_guard.unlock(user.username):
        flash(f"{user.username} is open to new devices again.", "success")
    return redirect(url_for("admin_users"))


@app.route("/admin/delete_user/<int:user_id>", methods=['POST'])
@admin_required
def delete_user(user_id):
    if user_id == current_user.id:
        flash("You cannot delete yourself!", "danger")
        return redirect(url_for('admin_users'))
    
    user = db.session.get(User, user_id)
    if user:
        username = user.username
        db.session.delete(user)
        db.session.commit()
        flash(f"User {username} has been deleted.", "success")
    else:
        flash("User not found.", "danger")

    return redirect(url_for('admin_users'))

def _perf_selected_strategy():
    """Which strategy the Performance page scopes its stats to: ?strategy=<key|all>,
    defaulting to the strategy the S1 bot recorded at startup."""
    import backtest as BT
    arg = (request.args.get("strategy") or "").strip()
    if arg == "all" or arg in BT.STRATEGIES:
        return arg
    cand = _s1_runtime().get("strategy") or "default"
    # A marker key that NO SignalRecord is tagged with would silently scope the
    # page to zero trades. Clamp to a real records strategy so the page always
    # shows the tracked track record.
    return cand if cand in BT.STRATEGIES else "all"


def _filter_records_by_strategy(records, strategy):
    """Scope SignalRecords to one strategy. Legacy rows (NULL strategy) count as
    'default' (S1), since the live bot only ran S1 before strategy tagging existed."""
    if not strategy or strategy == "all":
        return records
    return [r for r in records if (getattr(r, "strategy", None) or "default") == strategy]


def _perf_strategy_context(selected):
    import backtest as BT
    return {
        "selected": selected,
        "name": ("All strategies" if selected == "all"
                 else BT.STRATEGIES.get(selected, {}).get("name", selected)),
        "strategies": [{"key": k, "name": v["name"]} for k, v in BT.STRATEGIES.items()],
    }


@app.route("/performance")
@admin_required
def performance():
    try:
        strategy = _perf_selected_strategy()
        all_records = SignalRecord.query.order_by(SignalRecord.timestamp.desc()).all()
        all_records = _filter_records_by_strategy(all_records, strategy)
        records = sorted(
            get_qualified_records(all_records),
            key=lambda r: ((r.lights_count or 0), r.timestamp),
            reverse=True,
        )
        # Add TradingView URL to each record
        for r in records:
            r.tv_url = generate_tradingview_url(r.symbol)

        # Calculate stats for qualified 4/5-light records only
        total = len(records)
        win_records = [r for r in records if is_win_record(r)]
        loss_records = [r for r in records if is_loss_record(r)]
        wins = len(win_records)
        losses = len(loss_records)
        pending = len([r for r in records if r.status in ('PENDING', 'TP1_PARTIAL')])
        
        win_rate = (wins / (wins + losses) * 100) if (wins + losses) > 0 else 0
        total_pnl = sum([r.pnl_pct for r in records if r.pnl_pct is not None])
        
        # Advanced stats
        avg_win = sum([r.pnl_pct for r in win_records if r.pnl_pct is not None]) / wins if wins > 0 else 0
        avg_loss = sum([r.pnl_pct for r in loss_records if r.pnl_pct is not None]) / losses if losses > 0 else 0

        # R-multiple metrics: realised reward measured in units of risk (R), where
        # R = the stop distance |entry - SL|. This is the true health of the edge.
        def _realized_r(r):
            if r.entry_price and r.sl_price and r.pnl_pct is not None:
                risk_pct = abs(r.entry_price - r.sl_price) / r.entry_price * 100
                if risk_pct > 0:
                    return r.pnl_pct / risk_pct
            return None
        win_rs = [v for v in (_realized_r(r) for r in win_records) if v is not None]
        loss_rs = [v for v in (_realized_r(r) for r in loss_records) if v is not None]
        avg_win_r = (sum(win_rs) / len(win_rs)) if win_rs else 0
        avg_loss_r = (sum(loss_rs) / len(loss_rs)) if loss_rs else 0
        decided_n = len(win_rs) + len(loss_rs)
        # Expectancy in R = average R you make per trade. Positive = real edge.
        expectancy_r = ((sum(win_rs) + sum(loss_rs)) / decided_n) if decided_n else 0
        gross_wins = sum([r.pnl_pct for r in win_records if r.pnl_pct is not None and r.pnl_pct > 0])
        gross_losses = abs(sum([r.pnl_pct for r in loss_records if r.pnl_pct is not None and r.pnl_pct < 0]))
        if gross_losses > 0:
            profit_factor = gross_wins / gross_losses
            profit_factor_display = f"{profit_factor:.2f}"
        elif gross_wins > 0:
            profit_factor = float('inf')
            profit_factor_display = "INF"
        else:
            profit_factor = 0
            profit_factor_display = "0.00"
        
        # Best/worst trade
        closed_records = [r for r in records if r.pnl_pct is not None]
        best_trade = max(closed_records, key=lambda r: r.pnl_pct).pnl_pct if closed_records else 0
        worst_trade = min(closed_records, key=lambda r: r.pnl_pct).pnl_pct if closed_records else 0
        
        # Average duration
        durations = []
        for r in closed_records:
            if r.exit_timestamp and r.timestamp:
                try:
                    dur = (r.exit_timestamp - r.timestamp).total_seconds() / 3600
                    durations.append(dur)
                except Exception as e:
                    print(f"Error calculating duration for record {r.id}: {e}")
        avg_duration = sum(durations) / len(durations) if durations else 0
        
        # Current streak
        streak = 0
        streak_type = ""
        # Sort by exit_timestamp if available, otherwise timestamp
        sorted_closed = sorted(closed_records, key=lambda x: x.exit_timestamp or x.timestamp, reverse=True)
        for r in sorted_closed:
            if is_win_record(r):
                if streak_type == "" or streak_type == "win":
                    streak += 1
                    streak_type = "win"
                else:
                    break
            elif is_loss_record(r):
                if streak_type == "" or streak_type == "loss":
                    streak += 1
                    streak_type = "loss"
                else:
                    break
            else:
                # A closed record that is neither a clean win nor a loss (e.g. a
                # MANUAL_CLOSE that kept its booked PnL) ENDS the current streak
                # rather than being silently stepped over (which would let a run
                # of wins/losses incorrectly span across it).
                break

        # Expectancy = average PnL the strategy returns per closed trade.
        # A positive number means each trade is, on average, profitable.
        decided = wins + losses
        expectancy = ((wins * avg_win) + (losses * avg_loss)) / decided if decided > 0 else 0
        # Average realised reward-to-risk across trades that recorded an RR.
        rr_vals = [r.rr_ratio for r in records if getattr(r, "rr_ratio", None)]
        avg_rr = sum(rr_vals) / len(rr_vals) if rr_vals else 0

        lights_4_records = [r for r in records if (r.lights_count or 0) == 4]
        lights_5_records = [r for r in records if (r.lights_count or 0) == 5]
        lights_6plus_records = [r for r in records if (r.lights_count or 0) >= 6]
        tier_stats = {
            "lights_4": {
                "total": len(lights_4_records),
                **build_win_rate_stats(lights_4_records),
            },
            "lights_5": {
                "total": len(lights_5_records),
                **build_win_rate_stats(lights_5_records),
            },
            "lights_6plus": {
                "total": len(lights_6plus_records),
                **build_win_rate_stats(lights_6plus_records),
            },
            "combined": {
                "total": len(records),
                **build_win_rate_stats(records),
            },
        }
        
        scan_data = load_data()
        
        # Clean queued signals
        cleaned_scan_signals = clean_signals(scan_data.get("signals", []), records)
        
        queued_signals = []
        for signal in cleaned_scan_signals:
            if not isinstance(signal, dict):
                continue
            is_queued = signal.get("trade_status") == "queued" or (
                not signal.get("trade_status") and signal.get("trade_queued") and not signal.get("trade_recorded")
            )
            if not is_queued:
                continue
            normalized = dict(signal)
            normalized["rsi"] = safe_float(signal.get("rsi"), 0.0)
            normalized["current_price"] = safe_float(signal.get("current_price"), 0.0)
            normalized["entry"] = safe_float(signal.get("entry"), 0.0)
            normalized["tp"] = safe_float(signal.get("tp"), 0.0)
            normalized["sl"] = safe_float(signal.get("sl"), 0.0)
            queued_signals.append(normalized)

        stats = {
            "total": total,
            "wins": wins,
            "losses": losses,
            "pending": pending,
            "win_rate": round(win_rate, 2),
            "total_pnl": round(total_pnl or 0, 2),
            "avg_win": round(avg_win, 2),
            "avg_loss": round(avg_loss, 2),
            "profit_factor": round(profit_factor, 2) if profit_factor != float('inf') else profit_factor,
            "profit_factor_display": profit_factor_display,
            "best_trade": round(best_trade, 2),
            "worst_trade": round(worst_trade, 2),
            "avg_duration_hrs": round(avg_duration, 1),
            "streak": streak,
            "streak_type": streak_type,
            "expectancy": round(expectancy, 2),
            "avg_rr": round(avg_rr, 2),
            "avg_win_r": round(avg_win_r, 2),
            "avg_loss_r": round(avg_loss_r, 2),
            "expectancy_r": round(expectancy_r, 2),
            "decided": decided_n,
        }
        
        analytics = build_performance_analytics(records)

        # The engine whose trades this page scores. S1 is the only engine that
        # writes SignalRecords — the S2 live layer was retired (measured
        # −0.081R over 22,631 signals, interval clear of zero).
        live_engine = {
            "key": "default",
            "name": "Strategy 1 — Wolf Confluence (1h)",
            "tp": "TP1 1R · TP2 2R",
            "sl": "SL: ATR (≤4%)",
            "note": "5+ light confluence + BTC regime",
        }

        # Reconciliation against the exchanges' own records. Computed here
        # (not in the browser) so the page states the gap rather than leaving
        # the reader to compare two tabs. Fail-soft: an API blip must never
        # take the page down, and "cannot tell" is not "discrepancy".
        try:
            import executor as _ex
            import strategy3_exec as _s3
            reconcile = perf_reconcile(
                wins + losses, wins,
                _ex.realized_pnl_summary(), _s3.closed_pnl_summary(limit=400))
        except Exception as exc:  # noqa: BLE001
            print(f"[perf] reconcile unavailable: {exc}")
            reconcile = {"verdict": None, "note": "", "tracked_closed": wins + losses}

        return render_template(
            "performance.html",
            records=records,
            reconcile=reconcile,
            stats=stats,
            tier_stats=tier_stats,
            queued_signals=queued_signals,
            analytics=analytics,
            user=current_user,
            perf_strategy=_perf_strategy_context(strategy),
            live_engine=live_engine,
            # The master switch every executor checks first. The page said
            # "Trading Allowed" and "Live engines" with it off for weeks.
            live_master=bool(getattr(__import__("config"), "LIVE_TRADING", False)),
        )
    except Exception as e:
        print(f"Error in performance route: {e}")
        import traceback
        traceback.print_exc()
        return f"Error loading performance page: {e}", 500

@app.route("/admin/delete_signal/<int:signal_id>", methods=['POST'])
@admin_required
def delete_signal(signal_id):
    signal = db.session.get(SignalRecord, signal_id)
    if signal:
        db.session.delete(signal)
        db.session.commit()
        sync_record_states_in_scan_data()
        flash("Signal record deleted.", "success")
    else:
        flash("Signal not found.", "danger")
    return redirect(url_for('performance'))

@app.route("/admin/clear_all_signals", methods=['POST'])
@admin_required
def clear_all_signals():
    try:
        num_deleted = SignalRecord.query.delete()
        db.session.commit()
        request_queue_clear()
        clear_queued_signals_from_scan_data()
        sync_record_states_in_scan_data()
        flash(f"Successfully cleared {num_deleted} signal records.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Error clearing signals: {e}", "danger")
    return redirect(url_for('performance'))


@app.route("/admin/manual_close_signal/<int:signal_id>", methods=['POST'])
@admin_required
def manual_close_signal(signal_id):
    try:
        signal = db.session.get(SignalRecord, signal_id)
        if not signal:
            flash("Signal not found.", "danger")
            return redirect(url_for('performance'))
        original_status = signal.status
        if original_status not in ('PENDING', 'TP1_PARTIAL'):
            flash("Only pending or partial signals can be manually closed.", "danger")
            return redirect(url_for('performance'))
        
        # Get current live price if possible
        current_price = None
        try:
            tickers = fetch_live_tickers([signal.symbol])
            if tickers and signal.symbol in tickers:
                current_price = tickers[signal.symbol].get('last')
        except Exception:
            pass
        
        signal.status = 'MANUAL_CLOSE'
        signal.exit_timestamp = datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None)
        signal.exit_price = current_price
        if original_status != 'TP1_PARTIAL':
            signal.pnl_pct = None  # Manual close is neutral: no win/loss AND no PnL contribution (unless partial TP was already hit)
        # If TP1_PARTIAL, keep the existing partial PnL
        db.session.commit()
        sync_record_states_in_scan_data()
        flash(f"Signal {signal_id} manually closed successfully.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Error closing signal: {e}", "danger")
    return redirect(url_for('performance'))


@app.route("/admin/remove_queued_signal", methods=['POST'])
@admin_required
def remove_queued_signal():
    try:
        symbol = request.form.get('symbol')
        direction = request.form.get('direction')
        
        if not symbol or not direction:
            flash("Missing required parameters.", "danger")
            return redirect(url_for('performance'))
        
        # Update scan data to remove queued signal
        data = load_data()
        if 'signals' in data and isinstance(data['signals'], list):
            updated_signals = []
            for s in data['signals']:
                if isinstance(s, dict):
                    if s.get('symbol') == symbol and s.get('direction') == direction and s.get('trade_status') == 'queued':
                        continue
                updated_signals.append(s)
            data['signals'] = updated_signals
            
            # Write updated data
            temp_path = atomic_io.tmp_path(DATA_FILE)
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, default=_default_json_encoder)
            os.replace(temp_path, DATA_FILE)
        
        flash(f"Queued signal for {symbol} {direction} removed successfully.", "success")
    except Exception as e:
        flash(f"Error removing queued signal: {e}", "danger")
    return redirect(url_for('performance'))

@app.route("/api/performance_stats")
@admin_required
def get_performance_stats():
    """Return aggregate analytics data for charts (scoped to the selected strategy)."""
    records = _filter_records_by_strategy(
        SignalRecord.query.order_by(SignalRecord.timestamp.asc()).all(),
        _perf_selected_strategy())
    records = get_qualified_records(records)
    
    # Cumulative PnL over time — accumulate in EXIT-time order (the same axis the
    # points are labelled with). The query is ordered by ENTRY time, so with
    # overlapping/concurrent trades a late-exiting early entry would otherwise be
    # summed before an earlier-exiting later entry, making the curve zig-zag in time.
    cumulative_pnl = []
    running_pnl = 0
    closed_in_exit_order = sorted(
        (r for r in records if r.pnl_pct is not None),
        key=lambda r: r.exit_timestamp or r.timestamp,
    )
    for r in closed_in_exit_order:
        running_pnl += r.pnl_pct
        cumulative_pnl.append({
            "timestamp": r.exit_timestamp.strftime("%m/%d %H:%M") if r.exit_timestamp else r.timestamp.strftime("%m/%d %H:%M"),
            "pnl": round(running_pnl, 2)
        })
    
    # Win rate by lights count
    lights_stats = {}
    for r in records:
        lc = r.lights_count or 0
        if lc not in lights_stats:
            lights_stats[lc] = {"wins": 0, "losses": 0, "total": 0}
        lights_stats[lc]["total"] += 1
        if is_win_record(r):
            lights_stats[lc]["wins"] += 1
        elif is_loss_record(r):
            lights_stats[lc]["losses"] += 1
    
    lights_chart = []
    for lc in sorted(lights_stats.keys()):
        s = lights_stats[lc]
        wr = (s["wins"] / (s["wins"] + s["losses"]) * 100) if (s["wins"] + s["losses"]) > 0 else 0
        lights_chart.append({"lights": lc, "win_rate": round(wr, 1), "total": s["total"]})
    
    # Direction breakdown
    dir_stats = {"LONG": {"wins": 0, "losses": 0}, "SHORT": {"wins": 0, "losses": 0}}
    for r in records:
        d = r.direction
        if d in dir_stats:
            if is_win_record(r):
                dir_stats[d]["wins"] += 1
            elif is_loss_record(r):
                dir_stats[d]["losses"] += 1
    
    # PnL distribution
    pnl_values = [round(r.pnl_pct, 2) for r in records if r.pnl_pct is not None]

    # Win rate by SMC zone
    smc_stats = {}
    for r in records:
        zone = r.smc_zone or "unknown"
        if zone not in smc_stats:
            smc_stats[zone] = {"wins": 0, "losses": 0}
        if is_win_record(r):
            smc_stats[zone]["wins"] += 1
        elif is_loss_record(r):
            smc_stats[zone]["losses"] += 1
    
    smc_chart = []
    for zone, s in smc_stats.items():
        wr = (s["wins"] / (s["wins"] + s["losses"]) * 100) if (s["wins"] + s["losses"]) > 0 else 0
        smc_chart.append({"zone": zone, "win_rate": round(wr, 1), "total": s["wins"] + s["losses"]})

    return jsonify({
        "cumulative_pnl": cumulative_pnl,
        "lights_chart": lights_chart,
        "direction": dir_stats,
        "pnl_distribution": pnl_values,
        "smc_chart": smc_chart,
    })

@app.route("/api/performance_live")
@admin_required
def get_performance_live():
    scoped = _filter_records_by_strategy(
        SignalRecord.query.order_by(SignalRecord.timestamp.desc()).all(),
        _perf_selected_strategy())
    records = sorted(
        get_qualified_records(scoped),
        key=lambda r: ((r.lights_count or 0), r.timestamp),
        reverse=True,
    )
    if not records:
        return jsonify([])

    pending_records = [r for r in records if r.status in ('PENDING', 'TP1_PARTIAL')]
    symbols = list({r.symbol for r in pending_records})
    try:
        tickers = fetch_live_tickers(symbols) if symbols else {}
        live_data = []

        for r in records:
            if r.status in ('PENDING', 'TP1_PARTIAL'):
                ticker = tickers.get(r.symbol)
                if not ticker or ticker.get("last") is None:
                    live_data.append({
                        "id": r.id,
                        "symbol": r.symbol,
                        "live_price": None,
                        "pnl_pct": round(r.pnl_pct, 2) if r.pnl_pct is not None else None,
                        "exit_price": format_price(r.exit_price) if r.exit_price is not None else None,
                        "is_closed": False,
                        "status": r.status,
                    })
                    continue

                current_price = ticker["last"]
                entry = r.entry_price
                
                # Calculate live PnL: for TP1_PARTIAL, we already have partial PnL, but show live for remaining
                if r.status == 'PENDING':
                    if r.direction == 'LONG':
                        live_pnl = ((current_price - entry) / entry) * 100
                    else:
                        live_pnl = ((entry - current_price) / entry) * 100
                else:  # TP1_PARTIAL
                    # For partial TP, we show the partial PnL as base
                    live_pnl = r.pnl_pct or 0

                live_data.append({
                    "id": r.id,
                    "symbol": r.symbol,
                    "live_price": format_price(current_price),
                    "pnl_pct": round(live_pnl, 2),
                    "exit_price": None,
                    "is_closed": False,
                    "status": r.status,
                })
                continue

            live_data.append({
                "id": r.id,
                "symbol": r.symbol,
                "live_price": None,
                "pnl_pct": round(r.pnl_pct, 2) if r.pnl_pct is not None else None,
                "exit_price": format_price(r.exit_price) if r.exit_price is not None else None,
                "is_closed": True,
                "status": r.status,
            })

        return jsonify(live_data)
    except Exception as e:
        print(f"Error fetching performance live prices: {e}")
        return jsonify([]), 500

# ── brute-force protection: login_guard ─────────────────────────────────────
# Per address, per account, per remembered device and site-wide, persisted
# across restarts — see login_guard's docstring for what the old in-memory
# per-IP counter got wrong (every Funnel visitor had the same IP).
import login_guard  # noqa: E402
import set_password as _pwrules  # noqa: E402

_DUMMY_HASH = {"v": None}


def _dummy_hash() -> str:
    """A real hash to check when the username does not exist, so a wrong
    username costs the same time as a wrong password — the answer time must
    not say which usernames are real. Made once, lazily (it is slow on
    purpose)."""
    if _DUMMY_HASH["v"] is None:
        _DUMMY_HASH["v"] = generate_password_hash(secrets.token_urlsafe(16), method="pbkdf2:sha256")
    return _DUMMY_HASH["v"]


def _device_id_for(user) -> str:
    """This browser's remembered-device id for `user`, or None."""
    if user is None:
        return None
    return login_guard.device_for(request.cookies.get(login_guard.DEVICE_COOKIE),
                                  app.config["SECRET_KEY"], user.id)


def _remember_device(resp, user) -> None:
    resp.set_cookie(login_guard.DEVICE_COOKIE,
                    login_guard.remember(request.cookies.get(login_guard.DEVICE_COOKIE),
                                         app.config["SECRET_KEY"], user.id),
                    max_age=login_guard.DEVICE_MAX_AGE, httponly=True, samesite="Lax",
                    secure=request.is_secure, path="/")


def _security_alert(event: str, **f) -> None:
    """📲 A login-security event to the owner's phone — once per event and
    subject per hour (an attack is one fact, not a hundred buzzes)."""
    key = f"{event}:{f.get('user') or ''}:{f.get('ip') or ''}"
    if not login_guard.should_alert(key):
        return
    try:
        import threading as _th
        import phone_notes
        _th.Thread(target=phone_notes.security, args=(event,), kwargs=f,
                   name="security-push", daemon=True).start()
    except Exception as exc:  # noqa: BLE001 — an alert never breaks a login
        print(f"[login] security alert failed: {exc}")


def _wait_text(sec: int) -> str:
    m = max(1, (int(sec) + 59) // 60)
    return (f"嘗試太多次，請 {m} 分鐘後再試；登入過的裝置不受影響。\n"
            f"Too many attempts. Try again in {m} minute{'s' if m != 1 else ''}. "
            "Devices you have signed in with before are not affected.")


def _mask_user(name) -> str:
    """Enough of a username to tell accounts apart in a log, not to reuse."""
    n = str(name or "")
    return (n[:2] + "***") if n else "(blank)"


def _log_login(outcome: str, username, ip: str, reason: str = "") -> None:
    """One line per login attempt, to app.log.

    2026-09-28, owner: 「why can't I login with my account」. The login route
    wrote nothing anywhere, so a lockout, a wrong password, an account that
    only exists on the OTHER copy's user DB and a signed-out device all looked
    the same from here. The password is never logged; the username is masked;
    the IP is the one the limiter counts, so the log also shows whether the
    Funnel's clients arrive as themselves or all as 127.0.0.1."""
    print(f"[login] {outcome} user={_mask_user(username)} ip={ip}" + (f" ({reason})" if reason else ""),
          flush=True)


# ── public landing page (the promo surface — NO login) ──────────────────────
# Everything else on this site is behind auth, so a shared link used to dump
# visitors on a bare login form. /welcome is the shareable front door: what
# the system is, LIVE honest numbers (the same outcome stats the Telegram
# scorecard publishes — evidence next to the claim), and the group-join CTA.
# PUBLIC-SAFE BY CONSTRUCTION: only aggregated signal stats ever appear here —
# never balances, positions or per-account P&L (enforced by test).
_public_stats_cache = {"ts": 0.0, "data": None}
PUBLIC_STATS_TTL = 300


def _invite_url() -> str:
    """The group's CURRENT invite link for every public join button.

    Was `config.TELEGRAM_INVITE_URL` read straight from .env. On 2026-08-11
    that value turned out to be a REVOKED link — the group's invite had been
    regenerated and .env never caught up, so every join button on /welcome,
    /tw and /us pointed at a dead invite. telegram_utils.group_invite_link()
    asks Telegram for the live one (cached 15 min) and falls back to the env
    value only when the API cannot answer.
    """
    try:
        import telegram_utils
        return telegram_utils.group_invite_link()
    except Exception:  # noqa: BLE001 — a join button must never 500 a page
        import config as _c
        return getattr(_c, "TELEGRAM_INVITE_URL", "") or ""


@app.route("/join")
def join_group():
    """Public 302 → the group's live Telegram invite.

    WHY THIS EXISTS. A private-group invite is `t.me/+HASH`, and the `+` does
    not survive being passed around. Threads' in-app browser strips it, and
    `t.me/HASH` without the plus is not an invite at all — t.me treats it as a
    username, finds nothing, and redirects to telegram.org's homepage. The
    reader gets "a new era of messaging" instead of a Join button and assumes
    the group is dead. Measured 2026-08-11:

        t.me/+EXAMPLEINVITEHASH  → 200, Join Group Chat     ✅
        t.me/EXAMPLEINVITEHASH   → 302 telegram.org         ❌  (same link, no +)

    A plain path with no reserved characters cannot be mangled by anything, so
    this is what gets published. It also means the invite can be rotated
    without touching a single post that is already live.
    """
    target = _invite_url()
    if not target:
        return redirect(url_for("welcome"))
    # 302, not 301: browsers cache a 301 forever, which would pin the redirect
    # to whichever invite happened to be live the first time someone tapped it.
    return redirect(target, code=302)


def _public_stats() -> dict:
    """Aggregated, account-free stats for the landing page. Cached; every
    branch fail-safe — a missing state file renders as absence, never a 500."""
    now = time.time()
    if _public_stats_cache["data"] is not None \
            and now - _public_stats_cache["ts"] < PUBLIC_STATS_TTL:
        return _public_stats_cache["data"]
    import morning_brief
    out = {"outcomes": {}, "signals": {}}
    try:
        out["outcomes"] = morning_brief._outcome_stat(now) or {}
    except Exception as e:  # noqa: BLE001 — stats are decoration on this page
        print(f"[welcome] outcome stat unavailable: {e}")
    try:
        out["signals"] = morning_brief._signal_tally(now) or {}
    except Exception as e:  # noqa: BLE001
        print(f"[welcome] signal tally unavailable: {e}")
    _public_stats_cache.update(ts=now, data=out)
    return out


@app.route("/welcome")
def welcome():
    return render_template("welcome.html", stats=_public_stats(),
                           invite_url=_invite_url(),
                           registration_enabled=ALLOW_PUBLIC_REGISTRATION)


@app.route("/login", methods=['GET', 'POST'])
def login():
    def form(code=200):
        return render_template("login.html", registration_enabled=ALLOW_PUBLIC_REGISTRATION,
                               invite_url=_invite_url()), code

    if request.method != 'POST':
        return form()
    ip = request.remote_addr or "unknown"
    username = (request.form.get('username') or '').strip()
    password = request.form.get('password') or ''
    user = User.query.filter_by(username=username).first() if username else None
    device = _device_id_for(user)

    # Refused BEFORE the hash runs: a flood of blocked attempts costs nothing.
    gate = login_guard.check(ip, username, device)
    if not gate["ok"]:
        login_guard.refused(ip, username, gate["why"])
        _log_login("BLOCKED", username, ip, f"{gate['why']} · {gate['wait']}s left")
        flash(_wait_text(gate["wait"]), 'danger')
        resp = app.make_response(form(429))
        resp.headers["Retry-After"] = str(gate["wait"])
        return resp

    # Exactly one hash per attempt, real or dummy: the answer time must not
    # reveal whether the username exists.
    ok = check_password_hash(user.password if user else _dummy_hash(), password)
    if not (user and ok):
        for ev in login_guard.failure(ip, username, device, exists=user is not None):
            if ev["kind"] in ("account", "ip", "spray"):
                _security_alert(ev["kind"], **{k: v for k, v in ev.items() if k != "kind"})
        _log_login("FAILED", username, ip, "no such user" if user is None else "wrong password")
        flash('登入失敗，請檢查帳號和密碼。\nLogin failed. Check your username and password.', 'danger')
        return form()

    # The right password. Is it one a stranger would guess in a few tries?
    weak = _pwrules.guessable(user.username, password)
    if weak and not device:
        # From a NEW device a guessable password is not accepted at all: the
        # right answer to "22"/"22" is exactly what a guessing script sends.
        # A device that has signed in before may still use it — once — and
        # is sent straight to change it.
        _log_login("REFUSED", username, ip, f"guessable password ({weak['code']}) from a new device")
        _security_alert("weak_blocked", user=login_guard.mask(username), ip=ip)
        flash("這個帳號的密碼太容易被猜到，不能在新裝置上使用。請在登入過的裝置上登入並更改密碼，"
              "或請管理員重設。\nThis account's password is too easy to guess to use on a new device. "
              "Sign in from a device you have used before and change it, "
              "or ask an admin to reset it.", 'danger')
        return form(403)

    session.permanent = True            # enrolls the idle-timeout above
    # ONE ACCOUNT, ONE ACTIVE LOGIN: rotating the token here is what
    # signs out every other device holding this account's cookie. It
    # must happen BEFORE login_user(), because login_user() reads
    # get_id() to build the new cookie — rotate afterwards and the
    # fresh cookie would carry the OLD token and lock the new session
    # out instead of the old one.
    user.new_session_token()
    user.last_login_at = datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None)
    user.last_login_ip = ip
    db.session.commit()
    login_user(user)
    login_guard.success(ip, username, device)
    if weak:
        login_guard.flag_weak(user.id, weak["code"])
    _log_login("ok", username, ip, "" if device else "new device")
    if not device and getattr(user, "is_admin", False):
        _security_alert("new_device", user=login_guard.mask(username), ip=ip,
                        ua=request.headers.get("User-Agent", ""))
    resp = redirect(url_for('password_page') if weak else url_for('index'))
    _remember_device(resp, user)
    return resp


@app.route("/password", methods=["GET", "POST"])
@login_required
def password_page():
    """Change your own password. Forced when the current one was found
    guessable at sign-in (require_password_change). A new password signs out
    every other device and forgets every remembered one."""
    forced = login_guard.weak(current_user.id)
    error, done = None, request.args.get("done") == "1"
    if request.method == "POST":
        ip = request.remote_addr or "unknown"
        cur = request.form.get("current") or ""
        new = request.form.get("new") or ""
        again = request.form.get("again") or ""
        device = _device_id_for(current_user)
        gate = login_guard.check(ip, current_user.username, device)
        if not gate["ok"]:
            error = {"zh": "嘗試太多次，請稍後再試。", "en": "Too many attempts — try again later."}
        elif not check_password_hash(current_user.password, cur):
            login_guard.failure(ip, current_user.username, device, exists=True)
            error = {"zh": "目前的密碼不對。", "en": "The current password is wrong."}
        elif new != again:
            error = {"zh": "兩次輸入的新密碼不一樣。", "en": "The two new passwords do not match."}
        elif new == cur:
            error = {"zh": "新密碼不能跟目前的一樣。", "en": "The new password must differ from the current one."}
        else:
            bad = _pwrules.problem(current_user.username, new)
            if bad:
                error = {"zh": "新密碼" + bad["zh"] + "。", "en": "New password: " + bad["en"] + "."}
            else:
                user = db.session.get(User, current_user.id)
                user.password = generate_password_hash(new, method="pbkdf2:sha256")
                user.new_session_token()              # every other device is signed out
                db.session.commit()
                login_guard.password_changed(user.id)  # …and no longer remembered
                login_user(user)                       # this one stays, with the new token
                _log_login("PASSWORD CHANGED", user.username, ip)
                _security_alert("password_changed", user=login_guard.mask(user.username))
                resp = redirect(url_for("password_page", done="1"))
                _remember_device(resp, user)
                return resp
    return render_template("password.html", forced=forced and not done, done=done, error=error,
                           rules=_pwrules.MIN_LEN, username=current_user.username)


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route("/")
@login_required
def index():
    data = load_data()

    # Funnel summary for the dashboard tile (computed from raw signals, before
    # clean_signals mutates data["signals"] below).
    try:
        _f = build_funnel(data)
        funnel_summary = {
            "queued": _f["queued"],
            "total": _f["total"],
            "top_blocker": _f["leaderboard"][0] if _f["leaderboard"] else None,
        }
    except Exception as e:
        print(f"Error building funnel summary: {e}")
        funnel_summary = {"queued": 0, "total": 0, "top_blocker": None}

    # Best entry candidates for the dashboard panel (from raw signals).
    try:
        top_entries = build_top_entries(data)
    except Exception as e:
        print(f"Error building top entries: {e}")
        top_entries = {"last_update": data.get("last_update"), "btc_regime": "unknown", "ready": 0, "entries": []}

    # Calculate quick stats for live banner
    try:
        records = get_qualified_records(SignalRecord.query.all())
        quick_stats = build_win_rate_stats(records)
        total_pnl = sum(r.pnl_pct for r in records if r.pnl_pct is not None)
        # Trades that hit TP1 and banked 50% but are still running the other
        # half toward TP2. Their booked profit IS in total_pnl but they are not
        # yet "closed", so surface the count to explain the number.
        open_partials = sum(1 for r in records if r.status == 'TP1_PARTIAL')

        # Clean signals
        cleaned_signals = clean_signals(data.get("signals", []), records)
        data["signals"] = cleaned_signals

        dashboard_summary = build_dashboard_summary(data)

        perf_stats = {
            "win_rate": round(quick_stats["win_rate"], 1),
            "total_pnl": round(total_pnl, 1),
            "open_partials": open_partials
        }
        circuit = build_circuit_state(records)
    except Exception as e:
        print(f"Error calculating dashboard stats: {e}")
        perf_stats = {"win_rate": 0.0, "total_pnl": 0.0, "open_partials": 0}
        circuit = build_circuit_state([])
        dashboard_summary = build_dashboard_summary({"signals": []})
        data["signals"] = []

    # 🧩 Per-user row order. Rendered into the page (not fetched after load)
    # so the saved layout is correct in the first paint instead of shuffling.
    try:
        import dashboard_layout
        _lay = dashboard_layout.load(current_user.get_id())
        layout_css = dashboard_layout.style_block(_lay)
        layout_cards = dashboard_layout.cards_for_editor(_lay)
        # Only the panels this user actually has. A navigator offering a tab
        # for a card someone hid in the layout editor sends them to a blank
        # screen, which reads as a broken page rather than a hidden panel.
        _visible = set(_lay.get("order") or []) - set(_lay.get("hidden") or [])
        # The cards the page must not build at all — see wolfCardOff().
        hidden_cards = sorted(set(_lay.get("hidden") or []))
        nav_groups = [
            (title, [(cid, lab) for cid, lab in items if cid in _visible])
            for title, items in dashboard_layout.GROUPS]
        nav_groups = [(t, i) for t, i in nav_groups if i]
        nav_links = [(t, list(i)) for t, i in dashboard_layout.GROUP_LINKS]
    except Exception as e:  # noqa: BLE001 — a layout must never break the page
        print(f"Dashboard layout error: {e}")
        layout_css, layout_cards, nav_groups, nav_links = "", [], [], []
        hidden_cards = []

    # The Pump Radar draws down-movers exactly like up-movers — same flame,
    # same coloured border — and the SHORT side is the one signal in this repo
    # measured confidently negative (-0.211R, CI clear of zero). The sentence
    # already exists once, in top_picks, so it is imported rather than retyped:
    # a caveat maintained in two places is a caveat that will disagree with
    # itself.
    try:
        import top_picks
        mover_short_note = top_picks.MOVER_SHORT_NOTE
    except Exception:  # noqa: BLE001 — a footnote must never break the page
        mover_short_note = ""

    # The flips card tags an OI build as extreme; it must use the SAME floor
    # the radar uses, not a second copy of the number.
    try:
        import crowd_radar as _cr
        crowd_min_oi_pct = _cr.MIN_OI_PCT
    except Exception:  # noqa: BLE001
        crowd_min_oi_pct = 5.0

    # ⭐ by evidence (star_evidence) — the dashboard's ⭐ rows say what each cut
    # has actually done going forward, from the same numbers the phone uses —
    # and the engines whose record is positive so far (phone_gate's trial/pass).
    try:
        import star_evidence
        star_ev = star_evidence.all_boards()
    except Exception as e:  # noqa: BLE001 — a badge must never break the page
        print(f"[dash] star evidence unavailable: {e}")
        star_ev = {}
    try:
        import phone_gate
        evidence_best = [{k: r.get(k) for k in ("key", "zh", "en", "n", "per_trade", "unit", "ci", "ok", "trial")}
                         for r in phone_gate.status()["engines"] if r.get("ok") or r.get("trial")]
    except Exception as e:  # noqa: BLE001
        print(f"[dash] phone gate status unavailable: {e}")
        evidence_best = []

    return render_template(
        "index.html", 
        star_evidence=star_ev,
        evidence_best=evidence_best,
        crowd_min_oi_pct=crowd_min_oi_pct,
        mover_short_note=mover_short_note,
        layout_css=layout_css,
        layout_cards=layout_cards,
        hidden_cards=hidden_cards,
        nav_groups=nav_groups,
        nav_links=nav_links,
        signals=data["signals"], 
        last_update=data["last_update"],
        symbol_limit=TOP_SYMBOL_LIMIT,
        scan_limit=SCAN_SYMBOL_LIMIT,
        trade_limit=TOP_SYMBOL_LIMIT,
        interval=CHECK_INTERVAL_MINUTES,
        rsi_upper=RSI_UPPER_THRESHOLD,
        rsi_lower=RSI_LOWER_THRESHOLD,
        min_alert_lights=MIN_LIGHTS_FOR_ALERT,
        user=current_user,
        perf_stats=perf_stats,
        dashboard_summary=dashboard_summary,
        circuit=circuit,
        funnel_summary=funnel_summary,
        top_entries=top_entries,
    )

@app.route("/api/dashboard_layout", methods=["GET", "POST", "DELETE"])
@admin_required
def api_dashboard_layout():
    """Read / save / reset the dashboard row order. ADMIN ONLY.

    Keyed on the session user, never on anything the client sends: a layout is
    trivial data, but accepting a user id from the body would let one account
    rewrite another's page.

    admin_required rather than login_required (2026-08-14, owner's request).
    The editor UI is hidden from non-admins in the template, but hiding a
    button is a suggestion, not a control — the route is what actually decides,
    and a hidden button plus an open endpoint is the shape of most access-
    control bugs. Non-admins keep READING their own layout because the
    dashboard renders it server-side and never calls this.
    """
    import dashboard_layout
    uid = current_user.get_id()
    # An admin's save also publishes the site default that every non-admin
    # reads (owner's decision, 2026-08-15). Taken from the SESSION, never from
    # the request body — the same rule as uid above.
    is_admin = bool(getattr(current_user, "is_admin", False))
    try:
        if request.method == "DELETE":
            lay = dashboard_layout.reset(uid, is_admin=is_admin)
        elif request.method == "POST":
            lay = dashboard_layout.save(uid, request.get_json(silent=True) or {},
                                        is_admin=is_admin)
        else:
            lay = dashboard_layout.load(uid)
        return jsonify({"ok": True, **lay,
                        "cards": dashboard_layout.cards_for_editor(lay)})
    except Exception as e:  # noqa: BLE001
        print(f"Dashboard layout API error: {e}")
        return jsonify({"ok": False, "error": str(e)[:150]}), 200


@app.route("/api/scan_data")
@login_required
def get_scan_data():
    data = load_data()
    data["age_sec"] = scan_age_seconds(data.get("last_update"))
    data["interval_min"] = CHECK_INTERVAL_MINUTES
    # Freshness poll: when the dashboard already holds this scan (?since= matches
    # last_update) it only needs status/age, so skip the DB sweep and drop the
    # ~300 KB signals payload. The client re-renders only on a NEW scan anyway,
    # so this turns the frequent poll into a ~1 KB no-op.
    since = request.args.get("since")
    # ?lite=1 — the dashboard's signal list is HIDDEN in this user's layout.
    # The poll still owns the header's status pill and 更新 age, but a new
    # scan's ~300 KB of signals (and the DB sweep that cleans them) would be
    # rendered into a card nobody can see.
    if (since and since == data.get("last_update")) or request.args.get("lite"):
        data.pop("signals", None)
        return jsonify(data)
    records = get_qualified_records(SignalRecord.query.all())
    cleaned_signals = clean_signals(data.get("signals", []), records)
    data["signals"] = cleaned_signals
    return jsonify(data)


# BTC daily-ATR volatility regime, cached 30 min (daily bars barely move).
# DEAD vol is the confluence killer — the chip warns when signals fire into chop.
_vol_regime_cache = {"ts": 0.0, "data": None}


def _btc_vol_regime():
    now = time.time()
    if _vol_regime_cache["data"] is not None and now - _vol_regime_cache["ts"] < 1800:
        return _vol_regime_cache["data"]
    data = {"vol_regime": "unknown", "vol_atr_pct": None, "vol_ratio": None}
    try:
        ohlcv = rest_client.call("fetch_ohlcv", "BTC/USDT:USDT", "1d", None, 46)
        if ohlcv and len(ohlcv) >= 30:
            trs = []
            for i in range(1, len(ohlcv)):
                h, l = float(ohlcv[i][2]), float(ohlcv[i][3])
                pc = float(ohlcv[i - 1][4])
                trs.append(max(h - l, abs(h - pc), abs(l - pc)))
            closes = [float(c[4]) for c in ohlcv[1:]]
            # ATR% series (14-bar simple rolling mean of TR, as % of close)
            atr_pct = [sum(trs[i - 13:i + 1]) / 14 / closes[i] * 100
                       for i in range(13, len(trs))]
            cur = atr_pct[-1]
            base = sum(atr_pct[:-1]) / len(atr_pct[:-1])
            ratio = cur / base if base > 0 else 1.0
            data = {
                "vol_regime": "high" if ratio > 1.25 else ("dead" if ratio < 0.75 else "normal"),
                "vol_atr_pct": round(cur, 2),
                "vol_ratio": round(ratio, 2),
            }
    except Exception as exc:  # noqa: BLE001 — the chip just shows unknown
        print(f"[web] vol regime note: {exc}")
    _vol_regime_cache["ts"] = now
    _vol_regime_cache["data"] = data
    return data


@app.route("/api/dashboard_summary")
@login_required
def get_dashboard_summary():
    summary = build_dashboard_summary(load_data())
    summary.update(_btc_vol_regime())
    return jsonify(summary)


@app.route("/api/pulse")
@login_required
def api_pulse():
    """Market Pulse — the dashboard's headline composite plus breadth, sector
    rotation, movers and the BTC trend window. pulse.compute() is disk-cached
    at the feed level, so this route is cheap enough to poll."""
    try:
        return jsonify(pulse.compute())
    except Exception as e:  # noqa: BLE001 — the board degrades, it never 500s
        return jsonify({"score": None, "label": "無法計算", "tone": "off",
                        "components": [], "confidence": {"pct": 0, "ok": 0, "total": 5,
                                                         "missing": []},
                        "breadth": {}, "sectors": [], "movers": {"up": [], "down": []},
                        "btc": {"ok": False, "series": []}, "errors": [str(e)]}), 200


# Main-coin hero tiles (BTC + ETH): price/24h + funding + OI Δ + meter score +
# a 24h sparkline in ONE payload, cached 60s so the tile refresh stays cheap.
_main_coins_cache = {"ts": 0.0, "data": None}


@app.route("/api/main_coins")
@login_required
def api_main_coins():
    import strategy2_meter
    now = time.time()
    if _main_coins_cache["data"] is not None and now - _main_coins_cache["ts"] < 60:
        return jsonify(_main_coins_cache["data"])
    coins = []
    for sym in ("BTC/USDT:USDT", "ETH/USDT:USDT"):
        try:
            # Derived too: this feeds compute_meter, so a literal here is the
            # same stale-threshold trap that disarmed the S2 scanner for three
            # days. Two symbols, so the extra bars cost nothing.
            ohlcv = rest_client.call("fetch_ohlcv", sym, "1h", None, chart_candles())
            t = rest_client.call("fetch_ticker", sym)
            meter = strategy2_meter.compute_meter(ohlcv)
            funding = None
            try:
                fr = rest_client.call("fetch_funding_rate", sym)
                funding = (fr or {}).get("fundingRate")
            except Exception:  # noqa: BLE001 — funding is decoration here
                pass
            coins.append({
                "base": sym.split("/")[0],
                "symbol": sym,
                "price": t.get("last"),
                "change_pct": t.get("percentage"),
                "high": t.get("high"),
                "low": t.get("low"),
                "volume_usdt": t.get("quoteVolume"),
                "funding": funding,
                "score": meter.get("score"),
                "bias": meter.get("bias"),
                "spark": [float(c[4]) for c in (ohlcv or [])[-25:]],   # last 24h of 1h closes
            })
        except Exception as exc:  # noqa: BLE001 — a dead tile beats a dead page
            print(f"[web] main_coins note {sym}: {exc}")
    try:
        oi = market_intel.oi_change(("BTC/USDT:USDT", "ETH/USDT:USDT"))
        for c in coins:
            c["oi_change_24h_pct"] = oi["rows"].get(c["symbol"])
    except Exception:  # noqa: BLE001
        pass
    payload = _json_safe({"generated_at": int(now), "coins": coins})
    _main_coins_cache["ts"] = now
    _main_coins_cache["data"] = payload
    return jsonify(payload)


@app.route("/funnel")
@login_required
def funnel():
    data = load_data()
    return render_template(
        "funnel.html", funnel=build_funnel(data), user=current_user,
        best_s1=build_best_s1_trade(data), best_s3=build_best_s3_trade(),
    )


@app.route("/api/funnel")
@login_required
def get_funnel():
    """Why nothing fired — per rule, with what each rule is worth.

    WHAT THIS REPLACED. The old payload was the S1 pipeline: 199 symbols down
    through sixteen stages to a leaderboard and a "best pick". S1 is switched
    off and failed its walk-forward at -0.097R per trade, so the page handed
    out a dead strategy's picks — and the owner followed them and got exactly
    what that measurement predicts.

    A funnel is a DIAGNOSTIC, not a recommendation. It answers "is the scanner
    alive, and which gate is stopping everything today" — a real question on a
    quiet day, and the one the picks were obscuring. So nothing here returns a
    pick, every rule carries its measured verdict, and the rule that actually
    pays is listed first.

    Reads the state files the sweeps already wrote. No exchange call.
    """
    import strategy6 as S6
    import strategy7 as S7

    def daily_rule(mod, state_file, key, name, verdict, name_en=None):
        """universe -> in trend -> oversold, counted from the readings the
        daily sweep stores for every symbol it checks. Same data the rule was
        applied to, not a re-derivation that could disagree with it."""
        try:
            with open(paths.data(state_file), encoding="utf-8") as f:
                st = json.load(f) or {}
        except Exception:  # noqa: BLE001
            st = {}
        rd = st.get("readings") or []
        if not rd:
            return {"key": key, "name": name, "name_en": name_en or name,
                    "verdict": verdict, "ready": False, "stages": [], "closest": []}
        trend = [r for r in rd if (r.get("above_pct") or 0) > 0]
        fired = [r for r in rd if r.get("qualifies")]
        stages = [
            {"label": "掃描的幣", "label_en": "universe", "n": len(rd)},
            {"label": f"站上 {mod.SMA_TREND} 日均", "n": len(trend),
             "label_en": f"above {mod.SMA_TREND}d SMA"},
            {"label": f"RSI({mod.RSI_LEN}) < {mod.RSI_MAX:g}", "n": len(fired),
             "label_en": f"RSI({mod.RSI_LEN}) < {mod.RSI_MAX:g}"},
        ]
        # THE BINDING GATE — the one that removed the most. Without naming it a
        # funnel is a column of numbers the reader has to diff by eye.
        drops = sorted(((stages[i - 1]["n"] - stages[i]["n"], i)
                        for i in range(1, len(stages))), reverse=True)
        b = stages[drops[0][1]] if drops else None
        return {
            "key": key, "name": name, "name_en": name_en or name,
            "verdict": verdict, "ready": True,
            "stages": stages, "fired": len(fired),
            "binding": {"n": drops[0][0], "label": b["label"],
                        "label_en": b["label_en"]} if b else None,
            "ts": st.get("readings_ts"), "day": st.get("last_day"),
            # ⚠️ TWO BOOKS, TWO ID KEYS. One helper serves both daily rules,
            # but the sweeps do not agree on what a row is called: S7 stores
            # `base` ("BTC") and S6 stores `ticker` ("MSFT"). Reading only
            # `base` gave every S6 row base=None, so /funnel rendered six
            # nameless entries linking to /coin/null while the names — META,
            # MSFT, CRWD — sat in the file unread. Fall back rather than
            # branch, so a third rule with either key works.
            "closest": [{"base": r.get("base") or r.get("ticker"),
                         "rsi": r.get("rsi"),
                         "above_pct": r.get("above_pct"),
                         "need": round(max(0.0, (r.get("rsi") or 0) - mod.RSI_MAX), 1)}
                        for r in sorted(trend, key=lambda r: r.get("rsi", 999))[:6]],
        }

    rules = [
        daily_rule(S7, "s7_scan_state.json", "s7", "S7 大幣波段",
                   {"kind": "pos",
                    "note": "+3.097%／筆（已扣手續費與資金費率），中位數 "
                            "+4.769%，對照隨機進場 +0.858%",
                    "note_en": "+3.097%/trade net of fees and funding, median "
                               "+4.769%, against +0.858% for random entries"},
                   name_en="S7 Large-cap Swing"),
        daily_rule(S6, "s6_scan_state.json", "s6", "S6 美股回檔",
                   {"kind": "pos", "note": "+0.413%／筆，信賴區間不含 0",
                    "note_en": "+0.413%/trade, interval clear of zero"},
                   name_en="S6 US Pullback"),
    ]

    # Observe-only engines, as DIAGNOSTICS only: their funnels say whether the
    # scanner is alive, their verdicts say why nothing here is a pick.
    diag = []
    for key, name, name_en, mod_name, note, note_en in (
            ("vegas", "🌊 隧道翻多", "🌊 Tunnel Reclaim", "vegas_scan",
             "-0.094R／小時，區間不含 0", "-0.094R/hour, interval clear of zero"),
            ("thrust", "⚡ 隧道上方爆量", "⚡ Volume Above Tunnel", "vol_thrust",
             "-0.202R／小時，區間不含 0", "-0.202R/hour, interval clear of zero")):
        row = {"key": key, "name": name, "name_en": name_en,
               "verdict": {"kind": "neg", "note": note, "note_en": note_en},
               "stages": []}
        try:
            v = __import__(mod_name).web_view() or {}
            row["scanned"] = v.get("scanned")
            row["stages"] = [{"label": k, "n": n}
                             for k, n in (v.get("funnel") or {}).items()]
        except Exception as exc:  # noqa: BLE001 — a dead feed is not a 500
            row["error"] = str(exc)[:80]
        diag.append(row)

    return jsonify({"rules": rules, "diagnostics": diag})


@app.route("/api/top_entries")
@login_required
def get_top_entries():
    return jsonify(build_top_entries(load_data()))


def _s1_runtime() -> dict:
    """What the S1 bot process recorded about ITSELF at startup —
    {'exec': 'binance'|'bybit'|'scan_only', 'strategy': key}. Empty when the
    marker is missing (an old bot that predates the field, or never started)."""
    try:
        with open(paths.data("bot_strategy.json")) as f:
            return json.load(f) or {}
    except Exception:  # noqa: BLE001 — no marker = nothing claimed
        return {}


def _s1_mode() -> str:
    """'binance' | 'bybit' | 'scan_only' — how the running S1 bot executes.

    The bot records this at startup. A marker without the field (any bot
    started before it existed) falls back to the bot LOCK, which is the one
    unambiguous signal available: bot.py acquires it ONLY in Binance-trading
    mode — SCAN_ONLY and S1_EXEC=bybit both skip it deliberately. Defaulting a
    missing field to 'binance' instead would keep printing the exact false
    claim this replaced."""
    mode = (_s1_runtime().get("exec") or "").strip()
    if mode in ("binance", "bybit", "scan_only"):
        return mode
    try:
        import proc_util
        if proc_util.bot_lock_held():
            return "binance"          # holding the lock means Binance, always
    except Exception:  # noqa: BLE001
        pass
    # No lock → a companion. Which kind is whatever run_all.sh read at launch;
    # an .env edited since is itself flagged by the restart-needed check.
    import config as _config
    mirror = (_config.read_env_var("S1_BYBIT_MIRROR", "false") or "false") \
        .strip().lower() in ("1", "true", "yes", "on")
    return "bybit" if mirror else "scan_only"


# The set of things ACTUALLY placing real orders, across BOTH accounts.
#
# Process ground truth, not the .env. The old admin switcher answered "S1 or
# S2, on the Binance account" and said "none" when neither was armed; /health
# printed that under the heading "live engine", so with STRATEGY3_LIVE=true and
# the S1 Bybit mirror on, the page said "no live engine detected" directly
# above a process list that marked S1 LIVE and S3 "LIVE on BYBIT". The real
# answer is that S3 and S1-via-mirror are both trading, on Bybit, and Binance
# is not being traded at all.
def _live_engines(running: set = None) -> list:
    """[{key, name, venue}] — every engine placing real orders right now.
    `running` is the set of process keys known to be alive (from /health's own
    ps pass); a configured-but-dead engine trades nothing."""
    out = []
    running = running if running is not None else set()

    if "bot" in running:
        import backtest as BT
        mode = _s1_mode()
        name = (BT.STRATEGIES.get(_s1_runtime().get("strategy")) or
                BT.STRATEGIES.get("default") or {}).get("name") or "Strategy 1"
        if mode == "binance":
            out.append({"key": "bot", "name": name, "venue": "Binance"})
        elif mode == "bybit":
            try:
                import s1_bybit_mirror
                armed = s1_bybit_mirror.enabled()
            except Exception:  # noqa: BLE001
                armed = False
            if armed:
                out.append({"key": "bot", "name": f"{name} 🪞", "venue": "Bybit"})

    if "s3" in running:
        try:
            if strategy3_scanner.mode_string() == "LIVE on BYBIT":
                out.append({"key": "s3", "name": "Strategy 3 — Vegas Flag Flip",
                            "venue": "Bybit"})
        except Exception:  # noqa: BLE001 — /health must never 500 on this
            pass
    return out


@app.route("/account")
@admin_required
def account():
    """Live Binance USD-M futures account page — balance, positions, open orders,
    so you never need to open the Binance app."""
    return render_template(
        "account.html",
        user=current_user,
        status_line=executor.status_line(),
        cfg={
            "leverage": LEVERAGE,
            "margin": FIXED_MARGIN_USDT,
            "max_margin": MAX_MARGIN_USDT,
            "max_concurrent": MAX_CONCURRENT_POSITIONS,
            "partial_tp": LIVE_PARTIAL_TP,
            "tp_target": LIVE_TP_TARGET,
        },
    )


@app.route("/api/account")
@admin_required
def api_account():
    """Read-only JSON snapshot of the live futures account (cached ~5s), enriched
    with each position's bot-DB status so the page can flag divergence — a live
    position the bot believes is already closed (the exact EVAA failure mode)."""
    snap = executor.account_snapshot()
    try:
        positions = snap.get("positions") or []
        if positions:
            symbols = {p.get("symbol") for p in positions if p.get("symbol")}
            # Newest record per (symbol, DIRECTION). Keying on symbol alone let an
            # old closed or opposite-direction trade on the same coin flag a
            # perfectly-healthy live position as 'diverged'; matching the side too
            # removes that whole class of false warnings on the live-money screen.
            latest = {}
            for rec in (SignalRecord.query
                        .filter(SignalRecord.symbol.in_(symbols))
                        .order_by(SignalRecord.timestamp.desc()).all()):
                latest.setdefault((rec.symbol, (rec.direction or "").upper()), rec)
            for p in positions:
                rec = latest.get((p.get("symbol"), (p.get("side") or "").upper()))
                status = (rec.status if rec else None)
                p["db_status"] = status
                # Bot thinks this is closed (or never tracked it) but it's live.
                p["db_diverged"] = bool(status and status not in ("PENDING", "TP1_PARTIAL"))
    except Exception as exc:  # noqa: BLE001 — enrichment must never break the snapshot
        print(f"[account] db-status enrichment note: {exc}")
    return jsonify(_json_safe(snap))


@app.route("/api/account/history")
@admin_required
def api_account_history():
    """Realized-P&L history (bot + manual trades) straight from Binance."""
    return jsonify(_json_safe(executor.realized_pnl_history(limit=80)))


@app.route("/api/performance/real")
@admin_required
def api_performance_real():
    """Real Binance account P&L (realized + fees + funding) for the performance
    page's 'Live Binance' panel — the ground truth the simulated stats reconcile
    against. Distinct from the DB-record analytics on the same page."""
    return jsonify(_json_safe(executor.realized_pnl_summary()))


@app.route("/api/forward_record")
@admin_required
def api_forward_record():
    """📒 實盤紀錄 — every dry-run engine's forward record, and the trades.

    Reads the outcome books only: no exchange call, no recomputation. The
    numbers are each book's own stats(), and the verdict words come from
    reality's vocabulary, so this page cannot disagree with /strategies about
    what an engine did — it can only show a DIFFERENT thing, which is the
    record since, rather than the study before.
    """
    try:
        import forward_record
        return jsonify(_json_safe(forward_record.board()))
    except Exception as e:  # noqa: BLE001 — a dead book must not 500 the page
        print(f"[forward] {e}")
        return jsonify({"engines": [], "trades": [], "error": str(e)[:150]}), 200


@app.route("/api/performance/bybit")
@admin_required
def api_performance_bybit():
    """Real Bybit sub-account P&L (Strategy 3 flips only) for the performance
    page's Bybit panel — the exchange-side counterpart to /api/performance/real,
    same shape so both panels share frontend rendering code."""
    return jsonify(_json_safe(strategy3_exec.closed_pnl_summary()))


# MAE/MFE excursions are immutable once a trade closes, so each record is
# computed once and kept for the process lifetime. First load walks the klines
# for every uncached trade (~0.3s each); later loads are instant.
#
# "Instant" was only ever true for trades that SUCCEEDED. A record that could
# not be computed cached nothing, so every load re-walked the klines for it and
# failed again the same way: 3 unusable trades cost 6.6s on every single load,
# permanently, while the docstring promised a warm cache. A closed trade is
# immutable — a verdict of "cannot compute this" is exactly as final as a
# number, and must be remembered with the same confidence.
#
# Transient failures are the one thing that must NOT be remembered forever, so
# only decisions taken from data we actually hold become permanent skips;
# exceptions get a bounded number of retries instead of an infinite one.
_excursion_cache: dict = {}
_excursion_fail: dict = {}          # record id -> attempts (None = permanent)
_EXCURSION_MAX_TRIES = 3


def _permanent_symbol_errors():
    """ccxt errors that mean 'this market does not exist', not 'try later'."""
    try:
        import ccxt
        return (ccxt.BadSymbol,)
    except Exception:  # noqa: BLE001 — degrade to the bounded-retry path
        return ()


_PERMANENT_SYMBOL_ERRORS = _permanent_symbol_errors()


@app.route("/api/performance/excursions")
@admin_required
def api_performance_excursions():
    """Trade autopsy: for each closed bot-tracked trade, replay the 15m candles
    between entry and exit and measure the Max Adverse / Max Favorable Excursion
    (worst drawdown vs best unrealized profit, % from entry). Answers THE tuning
    question — do losers die instantly (bad entries) or nearly win first (stop
    and target placement)? DB-tracked trades, not the exchange income records."""
    tz8 = timezone(timedelta(hours=8))      # SignalRecord times are naive GMT+8
    rows = (SignalRecord.query
            .filter(SignalRecord.exit_timestamp.isnot(None),
                    SignalRecord.entry_price.isnot(None))
            .order_by(SignalRecord.exit_timestamp.desc())
            .limit(80).all())
    points, skipped = [], 0
    for r in rows:
        cached = _excursion_cache.get(r.id)
        if cached is not None:
            points.append(cached)
            continue
        if _excursion_fail.get(r.id, 0) is None or \
                _excursion_fail.get(r.id, 0) >= _EXCURSION_MAX_TRIES:
            skipped += 1                       # already settled — do not refetch
            continue
        try:
            t0 = int(r.timestamp.replace(tzinfo=tz8).timestamp() * 1000)
            t1 = int(r.exit_timestamp.replace(tzinfo=tz8).timestamp() * 1000)
            entry = float(r.entry_price)
            if t1 <= t0 or entry <= 0:
                _excursion_fail[r.id] = None   # a property of the row itself
                skipped += 1
                continue
            bars = min(int((t1 - t0) / 900_000) + 3, 500)
            ohlcv = rest_client.call("fetch_ohlcv", r.symbol, "15m", t0, bars)
            window = [c for c in (ohlcv or []) if t0 <= c[0] <= t1]
            if not window:
                # The fetch worked; the exchange simply has no candles covering
                # this closed trade. That will not change tomorrow.
                _excursion_fail[r.id] = None
                skipped += 1
                continue
            hi = max(float(c[2]) for c in window)
            lo = min(float(c[3]) for c in window)
            if (r.direction or "").upper() == "LONG":
                mae = max(0.0, (entry - lo) / entry * 100)
                mfe = max(0.0, (hi - entry) / entry * 100)
            else:
                mae = max(0.0, (hi - entry) / entry * 100)
                mfe = max(0.0, (entry - lo) / entry * 100)
            sl_pct = abs(entry - float(r.sl_price)) / entry * 100 if r.sl_price else None
            tp_ref = r.tp2_price or r.tp1_price
            tp_pct = abs(float(tp_ref) - entry) / entry * 100 if tp_ref else None
            p = {"symbol": r.symbol, "direction": r.direction, "status": r.status,
                 "pnl_pct": r.pnl_pct, "mae": round(mae, 2), "mfe": round(mfe, 2),
                 "sl_pct": round(sl_pct, 2) if sl_pct is not None else None,
                 "tp_pct": round(tp_pct, 2) if tp_pct is not None else None,
                 "held_min": int(round((t1 - t0) / 60_000))}
            _excursion_cache[r.id] = p
            points.append(p)
        except RateLimitCooldownError:
            # Return what we have — the page shows a partial set and the next
            # auto-refresh finishes the rest from cache.
            return jsonify(_json_safe({"ok": True, "partial": True,
                                       "points": points, "skipped": skipped}))
        except _PERMANENT_SYMBOL_ERRORS:
            # The symbol is gone from the exchange (AERGO was delisted, and its
            # two closed trades are still in the DB forever). No amount of
            # retrying brings a delisted market back.
            _excursion_fail[r.id] = None
            skipped += 1
        except Exception:  # noqa: BLE001 — one bad record must not kill the panel
            # Might be a network blip, so this one gets retried — but a bounded
            # number of times. An unbounded retry is what made the panel slow.
            _excursion_fail[r.id] = _excursion_fail.get(r.id, 0) + 1
            skipped += 1
    return jsonify(_json_safe({"ok": True, "partial": False,
                               "points": points, "skipped": skipped}))


def _json_safe(obj):
    """Recursively replace non-finite floats (inf/-inf/nan) with None. jsonify
    otherwise emits the bare tokens `Infinity`/`NaN`, which are invalid JSON and
    make the browser's response.json() throw — silently breaking whichever panel
    consumed the endpoint (e.g. profit_factor=inf after an all-green run)."""
    import math
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return obj


def _parse_price(raw):
    try:
        return float(raw) if raw not in (None, "", "null") else None
    except (TypeError, ValueError):
        return None


@app.route("/api/account/close", methods=["POST"])
@admin_required
def api_account_close():
    """MANUAL: close an open position at market (reduce-only)."""
    symbol = request.form.get("symbol")
    if not symbol:
        return jsonify({"ok": False, "error": "missing symbol"}), 400
    return jsonify(executor.close_position_market(symbol))


@app.route("/api/account/protect", methods=["POST"])
@admin_required
def api_account_protect():
    """MANUAL: set/replace stop-loss and/or take-profit for a position."""
    symbol = request.form.get("symbol")
    if not symbol:
        return jsonify({"ok": False, "error": "missing symbol"}), 400
    return jsonify(executor.set_protection(
        symbol,
        sl=_parse_price(request.form.get("sl")),
        tp=_parse_price(request.form.get("tp")),
    ))


@app.route("/api/account/cancel_protection", methods=["POST"])
@admin_required
def api_account_cancel_protection():
    """MANUAL: cancel ALL stop-loss / take-profit orders for a position (Reset),
    so a fresh Set doesn't stack a duplicate conditional record on Binance."""
    symbol = request.form.get("symbol")
    if not symbol:
        return jsonify({"ok": False, "error": "missing symbol"}), 400
    return jsonify(executor.cancel_protection(symbol))


@app.route("/bybit")
@admin_required
def bybit_page():
    """Live Bybit account page for Strategy 3 (Vegas Flag Flip) — balance,
    positions and per-symbol signal status, so you never need to open the
    Bybit app to see what the flip engine is doing with real money."""
    import config
    per_symbol = {}
    for base in config.STRATEGY3_SYMBOLS:
        p = config.strategy3_params(base)
        p["notional"] = p["margin"] * p["leverage"]
        per_symbol[base] = p
    return render_template(
        "bybit.html",
        user=current_user,
        status_line=strategy3_scanner.status_line(),
        cfg={
            "symbols": config.STRATEGY3_SYMBOLS,
            "per_symbol": per_symbol,
            "score_th": config.STRATEGY3_SCORE_TH,
            "adx_th": config.STRATEGY3_ADX_TH,
            "emergency_sl_pct": config.STRATEGY3_EMERGENCY_SL_PCT,
        },
    )


@app.route("/api/bybit")
@admin_required
def api_bybit():
    """Read-only JSON snapshot of the live Bybit account + each symbol's last
    known signal state (flag/vegas/msb/score), so the page can explain WHY a
    position is or isn't open without recomputing the strategy itself."""
    snap = strategy3_exec.account_snapshot()
    state = strategy3_scanner.load_state()
    status = []
    for sym in strategy3_scanner.symbols():
        st = state.get(sym, {})
        status.append({
            "symbol": sym,
            "base": sym.split("/")[0],
            "engine": st.get("engine") or "flagflip",
            "last_flag": st.get("last_flag"),
            "pos_dir": st.get("pos_dir"),
            "score": st.get("last_score"),
            "vegas": st.get("last_vegas"),
            "msb": st.get("last_msb"),
            "trend": st.get("last_trend"),
            "seen": st.get("last_seen"),
        })
    snap["status"] = status
    snap["blocked"] = strategy3_scanner.live_blocked()
    return jsonify(_json_safe(snap))


@app.route("/api/bybit/close", methods=["POST"])
@admin_required
def api_bybit_close():
    """MANUAL: close an open Bybit flip position at market (reduce-only). The
    scanner notices the position is gone on its next poll (~45s) and stands
    down for that symbol until the next flag — same as an SL hit or a close
    made directly on Bybit."""
    symbol = request.form.get("symbol")
    if symbol not in set(strategy3_scanner.symbols()):
        return jsonify({"ok": False, "error": "unknown symbol"}), 400
    return jsonify(strategy3_exec.close_flip(symbol))


# --- System health (/health ops page) ---------------------------------------
# Answers, at a glance, the three questions that otherwise need a terminal:
# is every process alive, does anything need a RESTART to pick up new code,
# and what did the logs last complain about. The page itself is READ-ONLY —
# one `ps` and some file reads. The single exception is the explicit 重啟 button
# (POST /api/restart), which hands the job to restart.sh; nothing here ever
# stops the stack without being asked.

# autoheal.log is here deliberately: the launchd auto-restart agent failed on
# EVERY run for 16 days (macOS blocks launchd-spawned bash from reading anything
# under ~/Desktop) and nobody saw it, because the one log that would have said so
# was the one log /health never opened. A watchdog nobody watches is not a
# watchdog.
_HEALTH_LOGS = ("app.log", "bot.log", "strategy2.log", "strategy3.log", "autoheal.log")

# (key, command regex, entry module). Which files make a process stale is
# DERIVED from the entry module's import closure (restart_ctl.sources) rather
# than hand-listed. The hand list this replaced had drifted both ways: it never
# mentioned strategy3_risk.py or strategy_ledger.py, so editing the S3 circuit
# breaker left /health saying S3 was up to date — and it DID list
# strategy2_meter.py and indicators.py, which strategy3_scanner never imports,
# so unrelated edits raised a restart flag that meant nothing.
_HEALTH_PROCS = tuple((key, pattern, entry)
                      for key, pattern, entry in restart_ctl.PROCS)


def _build_pipeline(base, now) -> dict:
    """LINE quota + site link + backup freshness — the family notification
    pipeline. Unlike a crashed process, these fail SILENTLY (a message just
    never arrives), so /health has to surface them explicitly."""
    import glob

    import backup_state
    import line_push
    import site_link

    q = line_push.quota_cached()
    import line_budget
    b = line_budget.status()
    line_info = {
        "enabled": line_push.enabled(),
        "used": q.get("used"),
        "limit": q.get("limit"),
        "checked_ago_sec": (int(now.timestamp() - q["checked_at"])
                            if q.get("checked_at") else None),
        # "192/200 messages" reads as plenty; what it actually means is 2 more
        # pushes, because the group of 4 is billed 4 per message. /health
        # shows the number the owner can act on.
        "members": b.get("members"),
        "pushes_left": b.get("pushes_left"),
        "feasible": line_budget.feasible(),
        "per_tier": b.get("per_tier"),
        "held": len(line_budget.load().get("deferred") or []),
    }

    link_info = {"url": site_link.current_url()}

    zips = sorted(glob.glob(os.path.join(backup_state.BACKUP_DIR, "state-*.zip")))
    backup_info = {"exists": False, "age_hours": None, "size_bytes": None,
                   "offsite_configured": bool(backup_state.OFFSITE_DIR
                                              and os.path.isdir(os.path.dirname(
                                                  backup_state.OFFSITE_DIR.rstrip("/")))),
                   "offsite_ok": False}
    if zips:
        latest = zips[-1]
        st = os.stat(latest)
        backup_info.update(
            exists=True,
            age_hours=round((now.timestamp() - st.st_mtime) / 3600, 1),
            size_bytes=st.st_size,
            offsite_ok=os.path.exists(os.path.join(backup_state.OFFSITE_DIR,
                                                    os.path.basename(latest))),
        )
    return {"line": line_info, "site_link": link_info, "backup": backup_info}


def _ps_snapshot():
    """One `ps` pass → [{pid, started, rss_kb, cmd}] for every process."""
    import restart_ctl
    return restart_ctl.ps_snapshot()


_SECRET_RE = re.compile(
    r"(bot)\d{6,}:[A-Za-z0-9_\-]{20,}"            # Telegram bot token in a URL
    r"|(?i:(api[_-]?key|secret|token|password)=)[^\s&\"']+")


def _scrub(line: str) -> str:
    """Remove credentials from a log line before it is rendered in a browser.

    This page tails raw logs, and requests embeds the full request URL in its
    exception messages — so a Telegram error printed by any process put a LIVE
    bot token into last_error, 220 chars being ample for a whole one. The
    emitters redact at the source now, but this is the layer that also covers
    lines already on disk and any future module that forgets.
    """
    return _SECRET_RE.sub(lambda m: (m.group(1) + "***") if m.group(1) else "***", line)


def _log_health(base):
    """Size / last write / error lines per stack log (tail ~64 KB each).

    NOTE ON THE WINDOW: these lines carry no timestamps, so "errors" means
    "inside the last 64 KB", not "in the last hour". On a chatty log that is
    roughly the last few minutes; on a quiet one it can reach back weeks — the
    strategy3 rate-limit errors kept showing here for 13 days after they
    stopped. Read the count next to written_ago_sec, never on its own.

    The pattern matches whole-word `error` plus the shell/OS failures that a
    launchd agent produces, which the old regex missed entirely: 4550 copies of
    "Operation not permitted" scored zero. Verified against all five live logs —
    the added alternatives introduce no false positives on trading output such
    as "volume gate failed".
    """
    import re
    err_re = re.compile(
        r"traceback|exception|critical|fatal|"
        r"operation not permitted|permission denied|command not found|"
        r"no such file|cannot execute|\berror\b",
        re.IGNORECASE,
    )
    logs = []
    for name in _HEALTH_LOGS:
        path = os.path.join(base, "logs", name)
        entry = {"name": name, "exists": os.path.exists(path), "size": 0,
                 "written_ago_sec": None, "last_line": None,
                 "recent_errors": 0, "last_error": None}
        if entry["exists"]:
            try:
                st = os.stat(path)
                entry["size"] = st.st_size
                entry["written_ago_sec"] = max(0, int(time.time() - st.st_mtime))
                with open(path, "rb") as f:
                    f.seek(max(0, st.st_size - 65536))
                    tail = f.read().decode("utf-8", "replace")
                lines = [ln.strip() for ln in tail.splitlines() if ln.strip()]
                if lines:
                    entry["last_line"] = _scrub(lines[-1])[:220]
                errs = [ln for ln in lines if err_re.search(ln)]
                entry["recent_errors"] = len(errs)
                if errs:
                    entry["last_error"] = _scrub(errs[-1])[:220]
            except Exception:  # noqa: BLE001
                pass
        logs.append(entry)
    return logs


def perf_reconcile(tracked_closed: int, tracked_wins: int,
                   real: dict, bybit: dict) -> dict:
    """Compare the tracked signal record against the exchanges' own records.

    /performance shows both and says they "differ on purpose" — true, but it
    left the reader to spot the size of the gap. The tracked record contains
    PHANTOM entries: signals the bot recorded and then scored even though the
    order skipped, failed, or closed differently in reality. Stating the gap
    makes those visible instead of merely disclosed.

    Pure and total: takes already-fetched summaries, never raises, and returns
    verdict=None when it genuinely cannot tell (an API error is not evidence
    of a discrepancy).
    """
    real_ok = bool((real or {}).get("ok"))
    by_ok = bool((bybit or {}).get("ok"))
    real_n = int((real or {}).get("n_trades") or 0) if real_ok else 0
    by_n = int((bybit or {}).get("n_trades") or 0) if by_ok else 0
    exch_n = real_n + by_n
    out = {
        "tracked_closed": tracked_closed,
        "tracked_wins": tracked_wins,
        "exchange_trades": exch_n if (real_ok or by_ok) else None,
        "exchange_net": (round(float((real or {}).get("net") or 0.0)
                               + float((bybit or {}).get("net") or 0.0), 2)
                         if (real_ok or by_ok) else None),
        "verdict": None, "note": "",
    }
    if not (real_ok or by_ok):
        out["note"] = "無法讀取交易所紀錄，暫時無法對帳。"
        return out
    if tracked_closed and exch_n == 0:
        out["verdict"] = "phantom"
        out["note"] = (f"追蹤紀錄有 {tracked_closed} 筆已結束訊號，"
                       f"但交易所同期沒有任何成交 — 這些是<b>紙上紀錄</b>，"
                       f"不是真實損益。")
    elif tracked_closed > exch_n * 2 and exch_n:
        out["verdict"] = "diverged"
        out["note"] = (f"追蹤紀錄 {tracked_closed} 筆 vs 交易所 {exch_n} 筆成交 — "
                       f"多數訊號沒有真的下單（跳過或失敗），"
                       f"勝率請以交易所分頁為準。")
    else:
        out["verdict"] = "ok"
        out["note"] = (f"追蹤 {tracked_closed} 筆 · 交易所 {exch_n} 筆成交 — "
                       f"兩者本來就不同（追蹤的是策略，交易所是真錢）。")
    return out


def _daily_risk_status() -> dict:
    """Account-wide daily loss brake, for the /health panel. Never raises —
    this page must render even when the exchange is unreachable."""
    try:
        import daily_risk
        return daily_risk.status()
    except Exception as exc:  # noqa: BLE001
        return {"enabled": False, "error": str(exc)[:150]}


def _auth_health() -> dict:
    """🔒 Guessable logins + the two settings that decide who can get in.

    The dashboard used to hide behind a Cloudflare quick-tunnel URL that
    rotated on every restart; it now has a permanent public address, so
    "nobody knows the link" stopped being a control. An audit on 2026-08-02
    found an ADMIN account whose username and password were both "1".
    Surfaced on /health so it cannot quietly go unnoticed again.
    """
    weak = []
    try:
        import set_password as _sp
        for u in User.query.all():
            why = _sp.weak_reason(u.username, u.password)
            if why:
                weak.append({"username": u.username, "is_admin": bool(u.is_admin),
                             "why": why})
    except Exception as e:  # noqa: BLE001 — never take the ops page down over this
        print(f"[health] credential audit failed: {e}")
    guard = {}
    try:
        guard = login_guard.status()
    except Exception as e:  # noqa: BLE001
        print(f"[health] login guard status failed: {e}")
    return {"weak_accounts": weak,
            "public_registration": ALLOW_PUBLIC_REGISTRATION,
            # what an outside visitor actually gets (per request, over HTTPS)
            "cookie_secure": (bool(app.config.get("SESSION_COOKIE_SECURE"))
                              or (has_request_context() and request.is_secure)),
            "client_ip_seen": request.remote_addr if has_request_context() else None,
            "guard": guard}


def build_health():
    """Full stack snapshot for /health — JSON-safe primitives only."""
    import re
    import shutil

    base = os.path.dirname(__file__)
    now = datetime.now()
    # The S1 role comes from what the bot process recorded about itself.
    # Branching on an .env flag had exactly two answers for three modes, so
    # whenever S3 was the armed engine the page described the S1 mirror as
    # "LIVE engine — places real orders", which reads as Binance — the one
    # exchange that mode deliberately never touches.
    s1_mode = _s1_mode()
    s1_role = {
        "scan_only": "scan-only companion — refreshes the dashboard, places NO orders",
        "bybit": "LIVE on BYBIT via the 🪞 mirror — Binance untouched",
        "binance": "LIVE engine on Binance — scans hourly and places real orders",
    }.get(s1_mode, "LIVE engine on Binance — scans hourly and places real orders")

    labels = {
        "web": ("Web dashboard", f"serves this site on :{os.getenv('FLASK_PORT', '4000')}"),
        "bot": ("S1 bot", s1_role),
        "s2": ("S2 scanner", "alert-only companion — feeds /strategy2, places NO orders"),
        "s3": ("S3 flip", f"Vegas Flag Flip on Bybit — {strategy3_scanner.mode_string()}"),
    }

    ps = _ps_snapshot()
    issues, processes = [], []
    for key, pattern, entry in _HEALTH_PROCS:
        matches = [p for p in ps if re.search(pattern, p["cmd"])]
        label, role = labels[key]
        proc = {"key": key, "label": label, "role": role, "live": False,
                "running": bool(matches), "pid": None, "uptime_sec": None,
                "rss_mb": None, "instances": len(matches),
                "restart_needed": False, "changed_files": []}
        if matches:
            m = matches[0]
            proc["pid"] = m["pid"]
            proc["rss_mb"] = round(m["rss_kb"] / 1024, 1)
            if m["started"]:
                proc["uptime_sec"] = max(0, int((now - m["started"]).total_seconds()))
                changed = restart_ctl.changed_since(
                    entry, m["started"].timestamp(), base)
                proc["changed_files"] = changed
                proc["restart_needed"] = bool(changed)
        processes.append(proc)

        if not matches:
            issues.append({"sev": "down",
                           "text": f"{label} is NOT running ({role}).",
                           "fix": "./run_all.sh bg"})
        elif len(matches) > 1:
            issues.append({"sev": "down",
                           "text": f"{label}: {len(matches)} copies are running — "
                                   "duplicates can double-trade.",
                           "fix": "./run_all.sh stop && ./run_all.sh bg"})
        elif proc["restart_needed"]:
            issues.append({"sev": "warn",
                           "text": f"{label} is running OLD code — "
                                   f"{', '.join(proc['changed_files'])} changed after it started.",
                           "fix": "./run_all.sh bg"})

    # Which of them is actually trading. The template used to derive its LIVE
    # badge by regex-matching the role SENTENCE (/LIVE engine/), so rewording a
    # human-readable description silently changed what the page claimed about
    # real money. It is a flag now.
    live_engines = _live_engines({p["key"] for p in processes if p["running"]})
    live_keys = {e["key"] for e in live_engines}
    for p in processes:
        p["live"] = p["key"] in live_keys

    # Scan freshness — S1 writes scan_results.json each sweep, S2 rewrites
    # strategy2_signals.json every ~5 min.
    data = load_data()
    age = scan_age_seconds(data.get("last_update"))
    scan_limit = CHECK_INTERVAL_MINUTES * 60 + 900   # one interval + 15 min grace
    scan = {"last_update": data.get("last_update"), "age_sec": age,
            "interval_min": CHECK_INTERVAL_MINUTES,
            "stale": age is None or age > scan_limit}
    if scan["stale"] and any(p["key"] == "bot" and p["running"] for p in processes):
        issues.append({"sev": "warn",
                       "text": "S1 scan data is stale — the bot is up but hasn't finished "
                               f"a scan in over {CHECK_INTERVAL_MINUTES + 15} minutes.",
                       "fix": "tail -50 app/logs/bot.log"})

    s2 = {"age_sec": None, "live": None, "stale": True}
    try:
        with open(paths.data("strategy2_signals.json")) as f:
            s2_data = json.load(f) or {}
        s2["age_sec"] = max(0, int(time.time() - float(s2_data.get("generated_at", 0))))
        s2["live"] = bool(s2_data.get("live"))
        s2["stale"] = s2["age_sec"] > 1800
    except Exception:  # noqa: BLE001
        pass
    if s2["stale"] and any(p["key"] == "s2" and p["running"] for p in processes):
        issues.append({"sev": "warn",
                       "text": "Strategy-2 signals are stale — the scanner is up but "
                               "hasn't written a sweep in 30+ minutes.",
                       "fix": "tail -50 app/logs/strategy2.log"})
    scan["s2"] = s2

    # Storage / data files.
    db_path = os.path.join(base, "instance", "signals.db")
    try:
        from sqlalchemy import func
        by_status = {(s or "?"): int(c) for s, c in
                     db.session.query(SignalRecord.status, func.count())
                     .group_by(SignalRecord.status).all()}
    except Exception:  # noqa: BLE001
        by_status = {}
    storage = {
        "db_bytes": os.path.getsize(db_path) if os.path.exists(db_path) else 0,
        "records_total": sum(by_status.values()),
        "records_by_status": by_status,
        "scan_file_bytes": os.path.getsize(DATA_FILE) if os.path.exists(DATA_FILE) else 0,
        "disk_free_gb": round(shutil.disk_usage(base).free / 1e9, 1),
        "bot_lock": os.path.exists(os.path.join(base, "bot.lock")),
        "tunnel_running": any("cloudflared" in p["cmd"] for p in ps),
    }
    if storage["disk_free_gb"] < 5:
        issues.append({"sev": "warn",
                       "text": f"Low disk space — {storage['disk_free_gb']} GB free.",
                       "fix": None})

    # 📡 Pipeline — LINE quota, the public site link, backup freshness. These
    # fail silently (a message never arrives, a backup silently stops), so
    # flag them here rather than trusting nothing-looks-wrong.
    auth_info = _auth_health()
    g = auth_info.get("guard") or {}
    if g.get("accounts") or g.get("spray_until"):
        issues.append({"sev": "warn",
                       "text": (f"{len(g.get('accounts') or [])} account(s) closed to new devices after "
                                "repeated wrong passwords" + (" · site-wide spray pause on" if g.get("spray_until") else "")
                                + " — see Login security below."),
                       "fix": None})
    # 📲 what reached the phone, and whether the push service took it
    push_info = {"subscribers": 0, "log": []}
    try:
        import web_push
        push_info = {"subscribers": web_push.count(), "log": web_push.recent_log(15)}
    except Exception as e:  # noqa: BLE001
        print(f"[health] push log unavailable: {e}")

    pipeline = _build_pipeline(base, now)
    s2_running = any(p["key"] == "s2" and p["running"] for p in processes)
    pl = pipeline["line"]
    if pl["enabled"] and pl["limit"] and pl["used"] is not None \
            and pl["used"] >= pl["limit"] * 0.8:
        issues.append({"sev": "warn",
                       "text": f"LINE push quota at {pl['used']}/{pl['limit']} this "
                               "month — messages go silent once it runs out.",
                       "fix": None})
    pb = pipeline["backup"]
    if s2_running:
        if not pb["exists"]:
            issues.append({"sev": "warn", "text": "No state backup has been written yet.",
                           "fix": "tail -50 app/logs/strategy2.log"})
        elif pb["age_hours"] > 30:
            issues.append({"sev": "warn",
                           "text": f"Last state backup was {pb['age_hours']:.0f}h ago "
                                   "— expected a fresh one every ~24h.",
                           "fix": "tail -50 app/logs/strategy2.log"})

    # Everything placing real orders right now, by process ground truth.
    engine = {"live": live_engines}

    overall = "ok"
    for i in issues:
        if i["sev"] == "down":
            overall = "down"
            break
        overall = "warn"

    return {
        "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "overall": overall,
        "issues": issues,
        "engine": engine,
        "processes": processes,
        "scan": scan,
        "logs": _log_health(base),
        "storage": storage,
        "pipeline": pipeline,
        "auth": auth_info,
        "push": push_info,
        "daily_risk": _daily_risk_status(),
    }


@app.route("/health")
@admin_required
def health_page():
    return render_template("health.html", health=build_health(), user=current_user)


# ── 🧵 Meta Threads OAuth ───────────────────────────────────────────────────
# Admin-only on both legs: the callback exchanges whatever `code` it is handed
# for a token that then posts under our name, so an open endpoint would let a
# stranger bind their own Threads account to this bot.
@app.route("/threads/connect")
@admin_required
def threads_connect():
    import threads_post
    if not threads_post.configured():
        return ("THREADS_APP_ID / THREADS_APP_SECRET 還沒設定在 .env。", 400)
    return redirect(threads_post.auth_url())


@app.route("/threads/callback")
@admin_required
def threads_callback():
    import threads_post
    err = request.args.get("error_description") or request.args.get("error")
    if err:
        return (f"❌ Threads 授權被拒絕：{err}", 400)
    code = (request.args.get("code") or "").strip()
    if not code:
        return ("❌ 回呼沒有帶 code。", 400)
    res = threads_post.exchange_code(code)
    if not res.get("ok"):
        return (f"❌ 交換 token 失敗：{res.get('error')}", 400)
    who = res.get("username") or "(帳號名稱讀取失敗，但 token 已存)"
    return (f"✅ Threads 已連結：@{who}<br>接著在 .env 設 "
            f"<code>THREADS_ENABLED=true</code> 並重啟 S2 掃描器。", 200)


@app.route("/api/health")
@admin_required
def api_health():
    return jsonify(build_health())


@app.route("/api/restart", methods=["POST"])
@admin_required
def api_restart():
    """The one write on this page. /health has always been able to SEE that a
    process is running old code while the only cure was a terminal on the Mac;
    this closes that gap. The work is handed to restart.sh, which outlives the
    kill — this request cannot report the outcome because the process serving
    it is one of the things being restarted. Telegram gets the result.

    CSRF is handled by the global protect_post_requests() hook, not here."""
    ok, note = restart_ctl.request("web /health button")
    return jsonify({"ok": ok, "note": note})


@app.route("/favicon.ico")
def favicon():
    """Browsers request this path unprompted; it 404'd on every visit. The
    manifest icons already exist, so point the legacy path at one of them."""
    return redirect(url_for("static", filename="icon-192.png"), code=302)


@app.route("/sw.js")
def service_worker():
    """Serve the service worker from root so its scope covers the whole app."""
    from flask import send_from_directory
    resp = send_from_directory(app.static_folder, "sw.js", mimetype="application/javascript")
    resp.headers["Service-Worker-Allowed"] = "/"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.route("/manifest.webmanifest")
def web_manifest():
    from flask import send_from_directory
    return send_from_directory(app.static_folder, "manifest.webmanifest",
                               mimetype="application/manifest+json")


@app.route("/strategy2")
@login_required
def strategy2():
    """Strategy 2 — live confidence meter that mirrors the TradingView indicator
    (TV.pine). The page renders the gauge + an embedded TradingView chart and polls
    /api/strategy2 for the live 0–100 score. The symbol list reuses the scanner's
    universe so it matches what the dashboard is watching."""
    data = load_data()
    syms = sorted({s.get("symbol") for s in data.get("signals", []) if s.get("symbol")})
    default_symbol = "BTC/USDT:USDT"
    if default_symbol not in syms:
        syms = [default_symbol] + syms
    return render_template("strategy2.html", user=current_user,
                           symbols=syms, default_symbol=default_symbol)


@app.route("/api/strategy2")
@app.route("/api/strategy2/<path:symbol>")
@login_required
def api_strategy2(symbol="BTC/USDT:USDT"):
    """Live confidence-meter JSON for one symbol. Reuses the shared rest_client
    (same throttle/cooldown as the rest of the app) and the pure-compute meter in
    strategy2_meter.py. 750 1h candles cover the outer tunnel EMA676 + Vegas SMA5."""
    import strategy2_meter
    try:
        ohlcv = rest_client.call("fetch_ohlcv", symbol, "1h", None, chart_candles())
    except RateLimitCooldownError as exc:
        return jsonify({"symbol": symbol, "error": str(exc)}), 200
    except Exception as exc:  # noqa: BLE001 — never 500 the dashboard
        return jsonify({"symbol": symbol, "error": f"fetch failed: {exc}"}), 200
    meter = strategy2_meter.compute_meter(ohlcv)
    meter["symbol"] = symbol
    # 近期分數, from the candles already in hand: the score at each of the
    # last 24 CLOSED hourly bars (the forming bar is excluded). The sparkline
    # used to collect only while the page stayed open, so every visit opened
    # on an empty chart. ~60ms for 24, no extra exchange call.
    try:
        rows = ohlcv or []
        meter["recent"] = [{"ts": int(rows[len(rows) - k - 1][0]),
                            "score": strategy2_meter.compute_meter(rows[:len(rows) - k])["score"]}
                           for k in range(24, 0, -1) if len(rows) - k - 1 >= 0]
    except Exception as exc:  # noqa: BLE001 — the live score still renders
        print(f"[strategy2] recent scores failed: {exc}")
        meter["recent"] = []
    return jsonify(meter)


@app.route("/api/strategy2_ohlcv")
@app.route("/api/strategy2_ohlcv/<path:symbol>")
@login_required
def api_strategy2_ohlcv(symbol="BTC/USDT:USDT"):
    """Raw 1h OHLC for the Strategy-2 chart. The Lightweight-Charts mirror draws the
    candles + the full TV.pine EMA stack client-side (each EMA its own colour), so it
    uses the SAME 1h/750 window the meter does — the on-chart EMAs line up exactly with
    the confidence factors. Distinct path so it never collides with the <path:symbol>
    meter route. Volume is dropped to keep the payload small."""
    try:
        ohlcv = rest_client.call("fetch_ohlcv", symbol, "1h", None, chart_candles())
    except RateLimitCooldownError as exc:
        return jsonify({"symbol": symbol, "error": str(exc), "candles": []}), 200
    except Exception as exc:  # noqa: BLE001 — never 500 the dashboard
        return jsonify({"symbol": symbol, "error": f"fetch failed: {exc}", "candles": []}), 200
    candles = [[int(c[0]), float(c[1]), float(c[2]), float(c[3]), float(c[4])]
               for c in (ohlcv or [])]
    preset = request.args.get("lines") or "full"
    if preset not in CHART_PRESETS:
        preset = "full"
    return jsonify({"symbol": symbol, "timeframe": "1h", "candles": candles,
                    "ema_defs": chart_ema_defs(preset),
                    "vegas": preset == "full",
                    "levels": chart_levels(ohlcv)})


# Candles behind the chart panes. 1000 is what Binance actually serves for 1h
# (asking 1500 returns 1000), and the meter needs MIN_CANDLES before it can
# score a single bar — so at the old 750 the score line was a 65-point stub,
# 2.7 days, most of it off the left of a 31-day chart. At 1000 it is 315
# points / 13 days, and the 676 tunnel gets 324 bars instead of 74.
# Costs 0.7s to recompute, behind a 5-minute cache. Derived, not a literal:
# a rise in the meter's requirement must not silently shrink the line again.
def chart_candles():
    import strategy2_meter as M
    return max(1000, M.MIN_CANDLES + 314)


# Which overlay stack a chart asks for. /strategy2 exists to mirror the
# TV.pine indicator, so it needs the whole EMA stack; the 幣種分析 chart is for
# reading a coin at a glance and ten overlapping lines is not a glance. Same
# endpoint, different preset — not a second endpoint that can drift.
CHART_PRESETS = ("full", "tunnel")


def chart_levels(ohlcv, max_each: int = 2) -> list:
    """Support and resistance for the chart, from the SAME pivots the
    壓力翻支撐 alerts use — so a level drawn here means what the alert means.

    Nearest-first on each side of price, because a wall 40% away is true and
    useless. `touches` rides along so the chart can weight a level that has
    rejected price five times differently from one that did it twice.

    Two a side, not three: each line carries an axis label, and at three the
    labels started sitting on top of the price scale's own readings — the
    chart was being decorated past the point where it could be read.
    """
    import breakout_flip as B
    closed = (ohlcv or [])[:-1]
    if len(closed) < 60:
        return []
    highs = [float(c[2]) for c in closed]
    lows = [float(c[3]) for c in closed]
    price = float(closed[-1][4])
    if price <= 0:
        return []
    # Lows are found by the identical pivot rule, negated. Reusing the tested
    # comparison beats a second near-copy of it — but the sign has to come back
    # BEFORE clustering, whose tolerance divides by the price and would treat
    # every negative level as one zone.
    low_pivots = [(i, -v) for i, v in B.swing_highs([-x for x in lows])]
    out = []
    for kind, zones, keep in (("resistance", B.cluster_zones(B.swing_highs(highs)),
                               lambda z: z["price"] > price),
                              ("support", B.cluster_zones(low_pivots),
                               lambda z: z["price"] < price)):
        near = sorted((z for z in zones if keep(z)),
                      key=lambda z: abs(z["price"] - price))[:max_each]
        out += [{"price": round(z["price"], 10), "kind": kind,
                 "touches": z["touches"],
                 "pct": round((z["price"] - price) / price * 100, 2)} for z in near]
    return out


def chart_ema_defs(preset: str = "full"):
    """The lines the chart draws, with the tunnel periods taken FROM THE METER.

    They were hardcoded in the page as 288/338 and stayed there when the outer
    tunnel moved to 576/676 on 2026-08-11, so for five days the chart drew a
    tunnel the score was not using while the legend promised "the on-chart EMAs
    line up exactly with the confidence factors". Nothing failed; the picture
    was just answering a faster question than the number beside it.

    strategy2_meter's periods are themselves pinned to the .pine by
    test_tunnel_periods_match_the_pine_indicator, so serving them from here
    chains chart → meter → chart indicator with no hand-copied number left.
    """
    import strategy2_meter as M
    defs = [
        {"key": "e20",  "len": 20,  "color": "#FFEB3B", "width": 1, "label": "EMA 20"},
        {"key": "e50",  "len": 50,  "color": "#FF9800", "width": 1, "label": "EMA 50"},
        {"key": "e100", "len": 100, "color": "#E040FB", "width": 1, "label": "EMA 100"},
        {"key": "e200", "len": 200, "color": "#2962FF", "width": 2, "label": "EMA 200"},
        {"key": "tia", "len": M.TUNNEL_INNER_A, "color": "#FFB74D", "width": 1,
         "label": f"Tunnel {M.TUNNEL_INNER_A}"},
        {"key": "tib", "len": M.TUNNEL_INNER_B, "color": "#FB8C00", "width": 1,
         "label": f"Tunnel {M.TUNNEL_INNER_B}"},
        {"key": "toa", "len": M.TUNNEL_OUTER_A, "color": "#9CCC65", "width": 1,
         "label": f"Tunnel {M.TUNNEL_OUTER_A}"},
        {"key": "tob", "len": M.TUNNEL_OUTER_B, "color": "#66BB6A", "width": 1,
         "label": f"Tunnel {M.TUNNEL_OUTER_B}"},
    ]
    if preset == "tunnel":
        # The double tunnel only — inner pair + outer pair. Everything else is
        # a different question asked on the same picture.
        return [d for d in defs if d["key"].startswith("t")]
    return defs


# Historical meter scores are pure recompute over the same candles → cache the
# ~100-point series per symbol for 5 min (one 1h bar can't close faster anyway).
_score_hist_cache: dict = {}


@app.route("/api/strategy2_score_history")
@app.route("/api/strategy2_score_history/<path:symbol>")
@login_required
def api_strategy2_score_history(symbol="BTC/USDT:USDT"):
    """Confidence-meter score per closed 1h bar — the same math as the live
    gauge, replayed over history so the chart can show whether high scores
    actually preceded moves (a visual backtest of the meter)."""
    import strategy2_meter
    now = time.time()
    hit = _score_hist_cache.get(symbol)
    if hit and now - hit[0] < 300:
        return jsonify(hit[1])
    try:
        ohlcv = rest_client.call("fetch_ohlcv", symbol, "1h", None, chart_candles())
    except RateLimitCooldownError as exc:
        return jsonify({"symbol": symbol, "error": str(exc), "points": []}), 200
    except Exception as exc:  # noqa: BLE001 — never 500 the dashboard
        return jsonify({"symbol": symbol, "error": f"fetch failed: {exc}", "points": []}), 200
    points = []
    min_n = strategy2_meter.MIN_CANDLES
    for i in range(min_n, len(ohlcv or []) + 1):
        try:
            m = strategy2_meter.compute_meter(ohlcv[:i])
            points.append([int(ohlcv[i - 1][0]), m["score"]])
        except Exception:  # noqa: BLE001 — skip a bad bar, keep the series
            continue
    payload = {"symbol": symbol, "points": points}
    _score_hist_cache[symbol] = (now, payload)
    return jsonify(payload)


@app.route("/api/strategy2_signals")
@login_required
def api_strategy2_signals():
    """Recent fired 15m signals from the stand-alone scanner (strategy2_scanner.py).
    Read-only: returns an idle payload if the scanner isn't running yet. Distinct
    path (not /api/strategy2/...) so it never collides with the <path:symbol> route."""
    path = paths.data("strategy2_signals.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:  # noqa: BLE001
        return jsonify({"generated_at": 0, "scanning": 0, "done": 0,
                        "timeframe": "15m", "signals": []})
    # 🚀 The pump radar's cards carry a detection price and nothing beside it,
    # so a mover found two minutes ago and one found six hours ago with the
    # whole move already spent rendered identically — the complaint that
    # produced attach_live() for the other five boards in the first place.
    #
    # The SIDE is the direction it just moved, because that is the claim a 🚀
    # makes: it keeps going. Same direction followthrough already records the
    # mover with, so the card and the ledger cannot disagree about what was
    # being claimed.
    try:
        for m in (data.get("movers") or []):
            if isinstance(m, dict):
                m["side"] = "long" if (m.get("chg_1h") or 0) >= 0 else "short"
        data = attach_live(data, ["movers"], anchor="price")
    except Exception as exc:  # noqa: BLE001 — the board degrades to no live price
        print(f"[radar] live price overlay failed: {exc}")
    return jsonify(data)


# ── Strategies hub (📊 one page, three tabs: S1/S2/S3 rules + live状況) ────────
def _lineup_row(m: dict, per_key: str, lo_key: str, hi_key: str,
                med_key: str = None) -> dict:
    """One row of the /strategies overview table, READ FROM `measured`.

    ⚠️ THIS TABLE USED TO HARDCODE ITS OWN COPIES. On 2026-09-08 the overview
    headlined S7 at +2.320% [+1.36, +3.28] median +2.395% while S7's own panel
    on the same page said +3.097% [+0.87, +5.09] median +4.769 — the two
    halves of one page 33% apart, because the S7 evidence block was corrected
    on 2026-09-06 and the JS literal was not. Exactly the s2rec incident this
    file already documents at _strategies_params.

    A row now cannot disagree with the panel it summarises, because there is
    only one copy. A key that does not exist comes back None and renders as
    「—」 rather than as a number nobody measured.
    """
    m = m or {}
    return {"per": m.get(per_key), "lo": m.get(lo_key), "hi": m.get(hi_key),
            "med": m.get(med_key) if med_key else None}


def _strategies_params() -> dict:
    """Live rule NUMBERS pulled from config so the /strategies rules stay honest
    when a threshold is retuned (the prose lives in the template, the digits here)."""
    import config
    import strategy2_meter
    # ⭐-tier vs the rest, READ FROM THE LEDGER. The template stated
    # "⭐ 那層 −0.254R、勝率 25%，其他 −0.006R" as a literal, and by 2026-09-05
    # the ledger said −0.100R / 30% and −0.030R. The CONCLUSION held — the ⭐
    # layer is still the worse one — but the digits were 2.5x out, and a page
    # that quotes a live ledger has to read it. Third time in this project.
    s2rec = {}
    try:
        import json as _json
        import signal_outcomes as _SO
        with open(paths.data("signal_outcomes.json"), encoding="utf-8") as _f:
            _tot = (_json.load(_f) or {}).get("totals") or {}
        # totals[cohort][rule] = {n, sum, wins, ...} — the same shape
        # cohort_table() reads, so the page and the Telegram table cannot
        # disagree about the same cohort.
        for _key, _name in (("premium", "star"), ("all", "all")):
            _t = (_tot.get(_key) or {}).get(_SO.BASE_RULE) or {}
            _n = _t.get("n") or 0
            if _n > 0:
                s2rec[_name] = {
                    "n": _n,
                    "exp": (_t.get("sum") or 0.0) / _n,
                    "wr": 100.0 * (_t.get("wins") or 0) / _n,
                }
    except Exception:  # noqa: BLE001 — a missing ledger leaves the claim unstated
        s2rec = {}
    s3syms = []
    for base in config.STRATEGY3_SYMBOLS:
        p = config.strategy3_params(base)
        s3syms.append({"base": base, "engine": p.get("engine"),
                       "tf": p.get("timeframe"), "leverage": p.get("leverage")})
    out = {
        "s2rec": s2rec,
        "s1": {
            "tf": ", ".join(config.TIMEFRAMES),
            "lights_long": config.MIN_LIGHTS_FOR_ENTRY,
            "lights_short": config.MIN_LIGHTS_SHORT,
            "leverage": config.LEVERAGE,
            "margin": config.FIXED_MARGIN_USDT,
            "notional": round(config.FIXED_MARGIN_USDT * config.LEVERAGE, 1),
            "mirror_usdt": config.S1_BYBIT_ORDER_USDT,
            "mirror_on": bool(config.S1_BYBIT_MIRROR),
            "vol_ceiling": config.S1_MAX_ATR_PCT,
            "macd_gate": bool(config.S1_MACD_GATE),
            "sl_mult": config.ATR_SL_MULTIPLIER,
            "max_sl_pct": round(config.MAX_SL_PCT * 100, 1),
            "tp1_r": config.ATR_TP1_MULTIPLIER,
            "tp2_r": config.ATR_TP_MULTIPLIER,
            "rsi_hi": int(config.RSI_UPPER_THRESHOLD),
            "rsi_lo": int(config.RSI_LOWER_THRESHOLD),
            "max_concurrent": config.MAX_CONCURRENT_POSITIONS,
        },
        "s2": {
            "tf": os.getenv("STRATEGY2_TIMEFRAME", "15m"),
            "long_th": strategy2_meter.LONG_THRESHOLD,
            "short_th": strategy2_meter.SHORT_THRESHOLD,
            "premium_score": config.STRATEGY2_PREMIUM_MIN_SCORE,
            "premium_adx": int(config.STRATEGY2_PREMIUM_MIN_ADX),
            "sl_mult": config.STRATEGY2_PREMIUM_SL_MULT,
            "tp1_r": config.STRATEGY2_PREMIUM_TP1_R,
            "tp2_r": config.STRATEGY2_PREMIUM_TP2_R,
            "require_aligned": config.STRATEGY2_PREMIUM_REQUIRE_ALIGNED,
            # Measured 2026-08-30, labs/meter_lab.py: 25 Binance perps, 15m,
            # 2025-12 → 2026-08, 582,204 readings over 264 days, MARKET-NEUTRAL
            # (forward return minus what every other coin did the same minute).
            # S2 read "未量測" on this page for months; it is measured now, and
            # what it measured is that the read is real and far too small to
            # pay for a 15m round trip.
            "measured": {
                "n": 582204, "days": 264, "symbols": 25,
                "gross_atr": 0.121, "cost_atr": 0.772, "net_atr": -0.651,
                "wr": 49.3,
                "factors": [
                    {"k": "ema_stack", "w": 20, "edge": 0.146},
                    {"k": "price_ema200", "w": 15, "edge": 0.095},
                    {"k": "smc", "w": 25, "edge": 0.031},
                    {"k": "vegas", "w": 15, "edge": 0.094},
                    {"k": "tunnel", "w": 10, "edge": 0.119},
                    {"k": "volume", "w": 10, "edge": 0.106},
                ],
                "holds": [{"h": 12, "g": 0.121, "n": -0.651},
                          {"h": 48, "g": 0.234, "n": -0.538},
                          {"h": 96, "g": 0.591, "n": -0.181},
                          {"h": 192, "g": 0.761, "n": -0.011}],
                "gates": [{"k": "conviction", "g": 0.1188},
                          {"k": "adx", "g": 0.1258},
                          {"k": "aligned", "g": 0.0911},
                          {"k": "premium", "g": 0.0981},
                          {"k": "against", "g": 0.1972}],
                "refit_in": 0.1153, "refit_out": 0.1148,
                "lab": "labs/meter_lab.py"},
        },
        "s3": {
            "adx_th": config.STRATEGY3_ADX_TH,
            "emergency_sl": round(config.STRATEGY3_EMERGENCY_SL_PCT * 100, 1),
            "be_trigger": round(config.STRATEGY3_BE_TRIGGER_PCT * 100, 2),
            "symbols": s3syms,
        },
        # S4 reads its numbers from the MODULES, not from a second copy here.
        # Its thresholds are env-driven and several were retuned this month; a
        # rules page quoting a literal is a rules page that lies the first time
        # one moves.
        "s5": _s5_params(),
        "s6": _s6_params(),
        "s7": _s7_params(),
        "s8": _s8_params(),
    }

    # ONE SOURCE for the overview table. See _lineup_row.
    out["lineup"] = {
        "s7": _lineup_row(out["s7"].get("measured"), "per", "ci_lo", "ci_hi", "median"),
        "s6": _lineup_row(out["s6"].get("measured"), "bybit", "b_lo", "b_hi"),
        "s5": _lineup_row(out["s5"].get("measured"), "oos", "ci_lo", "ci_hi",
                          "median_trade"),
    }
    return out




def _s8_params() -> dict:
    """S8 三線動能 — the owner's KD/RSI/MACD notebook, PAPER ONLY.

    `measured` carries the negative verdict, not a flattering subset of it.
    This is the one card on the hub whose backtest says do not trade it, and
    the page has to say so as plainly as the others say the opposite.
    """
    try:
        import strategy8 as S8
        import strategy8_outcomes as O
        return {
            "rsi": S8.RSI_LEN, "rsi_floor": int(S8.RSI_FLOOR),
            "sma": S8.SMA_TREND, "kd": S8.KD_LEN, "dull_bars": S8.DULL_BARS,
            "dull_high": int(S8.DULL_HIGH), "dull_low": int(S8.DULL_LOW),
            "shrink": S8.SHRINK_BARS, "max_hold": S8.MAX_HOLD_DAYS,
            "live": False, "paper_only": True,
            "measured": {
                "verdict": "negative",
                "us_null": 0.445, "us_rule": 0.341, "us_edge": -0.104,
                "us_n": 17570, "us_median": -0.540,
                "cx_null": 0.234, "cx_rule": 2.098, "cx_edge": 1.864,
                "cx_n": 761, "cx_median": -1.973, "cx_wr": 35,
                "lab": "labs/s8_lab.py"},
            "record": O.stats(),
        }
    except Exception as exc:  # noqa: BLE001 — a missing book must not 500 the hub
        return {"error": str(exc)[:150]}


def _s6_params() -> dict:
    """S6 美股回檔 — its rule, its measurement and its live record together."""
    try:
        import strategy6 as S6
        import strategy6_exec as X
        import strategy6_outcomes as O
        return {
            "rsi": S6.RSI_LEN, "rsi_max": int(S6.RSI_MAX), "sma": S6.SMA_TREND,
            "exit_sma": S6.SMA_EXIT, "max_hold": S6.MAX_HOLD_DAYS,
            "live": bool(X.enabled()), "slots": X.MAX_OPEN,
            "usdt": X.ORDER_USDT, "lev": X.LEVERAGE,
            "measured": {"pooled": 0.303, "n": 11907, "wr": 67,
                         "hold": 3.1, "ci_lo": 0.212, "ci_hi": 0.390,
                         "bybit": 0.413, "bybit_n": 4728,
                         "b_lo": 0.294, "b_hi": 0.524,
                         "years_pos": 13, "years": 15, "recent": 0.546},
            "record": O.stats(),
        }
    except Exception as exc:  # noqa: BLE001 — a missing book must not 500 the hub
        return {"error": str(exc)[:200]}


def _s7_params() -> dict:
    """S7 大幣波段 — the only rule here with a positive MEDIAN trade."""
    try:
        import strategy7 as S7
        import strategy7_exec as X
        import strategy7_outcomes as O
        return {
            "rsi": S7.RSI_LEN, "rsi_max": int(S7.RSI_MAX), "sma": S7.SMA_TREND,
            "exit_sma": S7.SMA_EXIT, "max_hold": S7.MAX_HOLD_DAYS,
            "live": bool(X.enabled()), "slots": X.MAX_OPEN,
            "usdt": X.ORDER_USDT, "lev": X.LEVERAGE,
            "stop": round(X.CATASTROPHE_STOP * 100),
            # RE-MEASURED 2026-09-06 on the exit this rule ACTUALLY RUNS
            # (SMA20 / 20 days), over every daily bar available. What was here
            # before was the original study on the OLD exit (SMA5 / 10 days),
            # so the headline card described a rule the engine stopped running
            # on 2026-09-03. The old study now lives inside exit_ab, which is
            # where a superseded number belongs.
            #
            # Net of the 0.08% maker round trip AND real Bybit funding.
            "measured": {"per": 3.097, "n": 282, "wr": 75, "hold": 9.8,
                         "ci_lo": 0.871, "ci_hi": 5.093,
                         "median": 4.769,
                         # Worst SINGLE trade, which needs no assumption about
                         # account size or leverage — unlike the -27.2% "max
                         # drawdown" this replaces, which was a compounded
                         # full-allocation curve on the old exit.
                         "worst": -65.0,
                         "halves_pos": 7, "halves": 8,
                         # SURVIVORSHIP, and it got worse. The old study said
                         # the weaker half still paid +1.918% "with the
                         # interval clear of zero". On the full span it does
                         # not: the MEAN collapses because the large losers
                         # cluster in the coins that were falling. The MEDIAN
                         # trade barely moves, so the central tendency is not
                         # a survivorship artifact — the tail is.
                         "weak_half": 1.382, "weak_lo": -1.456,
                         "weak_hi": 4.166, "weak_median": 4.847,
                         "strong_half": 4.938,
                         "loose_per": 1.378, "loose_median": 2.963,
                         "loose_lo": -0.234, "coins": 38,
                         "funding": 0.153,
                         "exit_sma": 20, "max_hold": 20},
            # THE CATASTROPHE STOP, walked bar by bar on the real daily path
            # (a stop fires on the first LOW that breaches it, and fills at
            # the stop — optimistic on a gap-through, which is stated rather
            # than hidden).
            #
            # The page used to justify this stop by saying it sat OUTSIDE the
            # worst measured trade. That was true of the old 10-day exit, where
            # the worst trade was -19.6% and NOTHING breached -20%. Under the
            # 20-day exit the worst is -65.0% and 6.4% of trades breach -20%,
            # so it is not a backstop any more — it is part of the rule, and
            # it has a price.
            "stop_ab": {"none": 3.097, "s15": 1.580, "s20": 2.562,
                        "s25": 2.394, "s30": 2.595,
                        "worst_none": -65.0, "worst_25": -26.0,
                        "breach20_pct": 6.4,
                        # It does not pay for itself even on the weaker coins,
                        # where the tail risk actually lives: +1.382% -> +0.912%.
                        "weak_none": 1.382, "weak_25": 0.912},
            # THE EXIT CHANGE. The 2026-09-03 A/B ran on ~654 usable days
            # and its headline (+4.910%) did not survive the full history.
            # RE-RUN 2026-09-06 over every daily bar available — 38 coins, up
            # to 1,460 each — same harness, same 0.08% round trip, and real
            # Bybit funding charged over each trade's own holding window.
            # The improvement is real; it is smaller than was published.
            "exit_ab": {
                "coins": 38, "bars": 1460, "n": 282, "funding": 0.153,
                "old": {"per": 2.416, "median": 2.377, "wr": 74, "hold": 3.1,
                        "sma": 5, "hold_cap": 10},
                "new": {"per": 3.097, "median": 4.769, "wr": 75, "hold": 9.8,
                        # Split by signal date on the FULL span. The first half
                        # straddles zero — the earlier claim that both halves
                        # were up came from splitting the short window, which
                        # compared two halves of one regime.
                        "wf1": 1.007, "wf2": 4.936, "wf1_lo": -2.135,
                        "null": 0.858,
                        "ci_lo": 0.800, "ci_hi": 5.038,
                        "minus_top3": 2.749, "coins_pos": 23, "coins_n": 34,
                        "sma": 20, "hold_cap": 20},
                # The control that decides it: holding longer captures more
                # drift on its own, so a matched-duration hold with NO exit
                # logic is the thing the new exit has to beat. It does — on the
                # MEDIAN, which is the shape that matters.
                "flat10": {"per": 2.415, "median": 0.595, "wr": 52, "hold": 10.0},
            },
            "record": O.stats(),
        }
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:200]}


def _s5_params() -> dict:
    """S5 順勢回檔 — the rule's live numbers AND its own measurement, together.

    The measured figures are hard-coded HERE rather than recomputed, because
    they describe a 180-day study that is not re-run per request; and they sit
    beside the live record so the page can show the claim and the evidence for
    it failing or holding, on the same screen.
    """
    try:
        import strategy5 as S5
        import strategy5_outcomes as S5O
        import strategy5_exec as S5X
        return {
            "rsi_max": int(S5.RSI_MAX), "ema": S5.EMA_TREND,
            # The lineup row reads these. Without them S5 rendered as PAPER
            # with no margin while it was live and holding three positions —
            # a status row that is wrong is worse than no status row.
            "live": bool(S5X.enabled()), "slots": S5X.MAX_OPEN,
            "usdt": S5X.ORDER_USDT, "lev": S5X.LEVERAGE,
            "hold_h": S5.HOLD_BARS // 4, "tf": S5.TIMEFRAME,
            "measured": {
                "in_sample": 0.381, "in_n": 283,
                "oos": 0.203, "oos_n": 475,
                "pooled": 0.268, "pooled_maker": 0.383, "pooled_n": 751,
                "ci_lo": -0.288, "ci_hi": 0.840,
                "vs_random": 1.509, "vs_lo": 0.587, "vs_hi": 2.579,
                "median_trade": -0.031, "days": 180, "coins": 119,
            },
            "record": S5O.stats(),
        }
    except Exception as exc:  # noqa: BLE001 — a missing book must not 500 the hub
        return {"error": str(exc)[:200]}


# ── What the record says about each engine ──────────────────────────────────
# Every number here is read off disk — state files the engines already write —
# so rendering the hub costs no exchange call. The live Bybit book (which needs
# the network) is fetched separately by /api/strategies/ledger, admin-only.
#
# The hub used to show rules and live status and never the verdict, which is
# the one thing a person deciding whether to trust an engine needs first.
S1_WALK_FORWARD = {
    # walk_forward.py, run twice on S1's locked params (360d, 6 out-of-sample
    # folds); the survivorship-corrected rerun moved the number by 0.013R.
    "exp": -0.086, "exp_pit": -0.099, "folds_positive": 2, "folds": 6,
    "exp_2": -0.097, "n_2": 78, "date_1": "2026-06-22", "date_2": "2026-07-27",
    "verdict": "no durable edge — net negative out of sample both times, positive only in the two most recent folds",
    "verdict_zh": "沒有可持續的優勢 —— 兩次樣本外驗證都是淨負，只有最近兩段是正的",
}

RETIRED_STRATEGIES = [
    {"when": "2026-09-27", "name": "S2 live execution layer", "name_zh": "S2 實盤下單層",
     "why": "S2 triangle: −0.081R ± 0.018 over 22,631 scored outcomes, interval clear of zero; all six replayed exit rules negative",
     "why_zh": "S2 三角訊號 22,631 筆實測 −0.081R ± 0.018，信賴區間不含 0；六種出場規則全部為負"},
    {"when": "2026-09-27", "name": "Momentum-dump shorts (Pump Radar 📉 alerts, top-picks sell rows)",
     "name_zh": "動能急殺做空（📉 警報、綜合前三賣方列）",
     "why": "−0.211R per trade, interval clear of zero — the one signal measured confidently negative",
     "why_zh": "每筆 −0.211R，信賴區間不含 0 —— 本專案唯一「確定會賠」的訊號"},
    {"when": "2026-09-27", "name": "ETH_HighWinRate_RSI2.pine", "name_zh": "RSI-2 高勝率 ETH 策略",
     "why": "~69% win rate and still a net loss after fees (PF 0.87) — the lesson lives in the case study, not in the strategies folder",
     "why_zh": "勝率約 69% 但扣費後淨虧（PF 0.87）—— 教訓寫在 case study，不必留在策略資料夾"},
    {"when": "2026-08-26", "name": "S4 TradFi-perp scanner", "name_zh": "S4 五道關卡（TradFi 永續掃描）",
     "why": "its own book was −0.497R per trade over 207 closed trades (138 stops, 65 targets); replaced by S6 on the same venue's US-stock perps at a fifth of the cost",
     "why_zh": "自己的帳本 207 筆平倉、每筆 −0.497R（138 次停損、65 次停利）；由 S6 取代 —— 同一交易所的美股永續，成本只有五分之一"},
    {"when": "2026-07-09", "name": "TV_strategy_V2 / TV_strategy_TP / ETH_SOL_30min (Pine)",
     "name_zh": "TV_strategy_V2 / TP / ETH_SOL_30min（Pine）",
     "why": "13-month replay: high win rate, net loss; the 78% win-rate backtest was lookahead repainting",
     "why_zh": "13 個月回放：高勝率、淨虧；78% 勝率的回測是未收盤偷看（repaint）"},
    {"when": "2026-06-28", "name": "Backtest-registry strategies 2–5 (Donchian breakout, TTM squeeze, trailing, adaptive trend)",
     "name_zh": "回測登錄表的策略 2–5（唐奇安突破、TTM 擠壓、移動停利、自適應趨勢）",
     "why": "the Donchian breakout lost 201R in 90 days over 760 trades; its squeeze replacement was still net negative; nothing but S1 beat costs and S1 then failed walk-forward",
     "why_zh": "唐奇安突破 90 天 760 筆虧 201R；換成擠壓突破仍是淨負；只有 S1 打敗成本，而 S1 之後沒通過樣本外驗證"},
]


def _s1_record() -> dict:
    """S1: the out-of-sample verdict, the paper variants' forward records, and
    how many of its live closes a human made (a record with many manual
    closes is measuring the operator, not the strategy)."""
    import paper_tracker
    import strategy_ledger
    variants = []
    for v in paper_tracker.VARIANTS:
        try:
            st = paper_tracker.stats(v) or {}
            shape = paper_tracker.exit_shape(v) or {}
        except Exception:  # noqa: BLE001 — one variant's file must not blank the card
            st, shape = {}, {}
        variants.append({"key": v, "n": st.get("total", 0) or 0,
                         "exp": st.get("expectancy_r"), "wr": st.get("win_rate"),
                         "net_r": st.get("total_r"), "payoff": shape.get("payoff")})
    try:
        intervention = strategy_ledger.intervention_stats("S1")
    except Exception:  # noqa: BLE001
        intervention = {}
    return {"walk_forward": S1_WALK_FORWARD, "paper": variants,
            "paper_lowvol_ceiling": paper_tracker.LOWVOL_MAX_ATR_PCT,
            "paper_single_target_r": paper_tracker.SINGLE_TARGET_R,
            "intervention": intervention}


def _s2_record() -> dict:
    """S2: the outcome tally behind /reality — the base rule on every signal,
    and the ⭐ premium cohort, each with the verdict its interval licenses."""
    import reality
    b = reality.board()
    hold = next((r for r in (b.get("rules") or []) if r.get("key") == "hold"), None)
    cohorts = {c["key"]: c for c in (b.get("cohorts") or [])}
    return {"headline": b.get("headline"), "hold": hold,
            "premium": cohorts.get("premium"), "long": cohorts.get("long"),
            "short": cohorts.get("short"), "basis_note": b.get("basis_note")}


def _s3_record() -> dict:
    """S3: what the ledger holds on disk. The realised P&L itself lives in the
    Bybit closed-P&L feed (network) and arrives via /api/strategies/ledger."""
    import strategy_ledger
    try:
        rows = [r for r in (strategy_ledger._load().get("rows") or [])
                if r.get("strategy") == "S3"]
        intervention = strategy_ledger.intervention_stats("S3")
    except Exception:  # noqa: BLE001
        rows, intervention = [], {}
    return {"ledger_rows": len(rows),
            "open_rows": sum(1 for r in rows if not r.get("closed")),
            "intervention": intervention}


def build_strategies_status() -> dict:
    """Consolidated LIVE snapshot of all four strategies for the hub, each
    with its MEASURED RECORD beside it. Every branch is failure-safe — one
    strategy's data source being down must not blank the others or 500 the
    page."""
    import config
    out = {"s1": {}, "s2": {}, "s3": {}}

    # ── S1 — latest scan funnel + best armed/queued setup ──
    try:
        data = load_data()
        funnel = build_funnel(data)
        out["s1"] = {
            "regime": funnel.get("btc_regime", "unknown"),
            # None, not 0. The template's fmt() already renders null as 「—」;
            # a confident 「掃描 0 檔 · 0 可交易 · 0 排隊」 for a funnel that
            # reported nothing reads as a dead scanner rather than as missing
            # data, which is the fabricated-zero shape this repo keeps hitting.
            "scanned": funnel.get("total"),
            "tradeable": funnel.get("tradeable"),
            "queued": funnel.get("queued"),
            "best": build_best_s1_trade(data),
            "last_update": funnel.get("last_update"),
        }
    except Exception as exc:  # noqa: BLE001
        out["s1"] = {"error": str(exc)}
    try:
        out["s1"]["record"] = _s1_record()
    except Exception as exc:  # noqa: BLE001
        out["s1"]["record"] = {"error": str(exc)}

    # ── S2 — the 15m scanner's most recent sweep ──
    try:
        path = paths.data("strategy2_signals.json")
        with open(path, "r", encoding="utf-8") as f:
            sd = json.load(f) or {}
        sigs = sd.get("signals", []) or []

        def _conv(s):
            # A missing score used to become conviction 100 for a SHORT
            # (100 − 0) and 0 for a long — and this is the sort key for the ⭐
            # list, so a row with no score would have led it as the most
            # confident signal on the page. Absent sorts last either way.
            sc = s.get("score")
            if sc is None:
                return -1
            return sc if s.get("direction") == "long" else 100 - sc

        prem = sorted((s for s in sigs if s.get("premium")), key=_conv, reverse=True)
        out["s2"] = {
            "live": bool(sd.get("live")),
            "fresh": (time.time() - float(sd.get("generated_at", 0) or 0)) < 1800,
            "last_scan": sd.get("last_scan_human"),
            "count": len(sigs),
            "premium_count": len(prem),
            "premium": [{
                "base": s.get("base"), "direction": s.get("direction"),
                "score": s.get("score"), "conv": _conv(s), "adx": s.get("adx"),
                "aligned": s.get("aligned"), "entry": s.get("entry"),
                "sl": s.get("sl"), "tp1": s.get("tp1"), "tp2": s.get("tp2"),
            } for s in prem[:5]],
        }
    except Exception as exc:  # noqa: BLE001
        out["s2"] = {"error": str(exc), "count": 0, "premium": []}
    try:
        out["s2"]["record"] = _s2_record()
    except Exception as exc:  # noqa: BLE001
        out["s2"]["record"] = {"error": str(exc)}

    # ── S3 — flag-flip / OCC per-symbol position state ──
    try:
        st = strategy3_scanner.load_state()
        syms = []
        for base in config.STRATEGY3_SYMBOLS:
            sym = f"{base}/{config.QUOTE_ASSET}:{config.QUOTE_ASSET}"
            stt = st.get(sym, {}) or {}
            p = config.strategy3_params(base)
            holding = (stt.get("pos_dir") or "").lower() or None
            armed = bool(stt.get("last_flag")) and not stt.get("consumed") and not holding
            # "armed: —, holding: —, score 97.5" is exactly the display that
            # made the owner ask why nothing had opened. Same explanation the
            # Telegram card gives, so the two can never disagree.
            try:
                import strategy3_status
                why = strategy3_status.explain(base, stt, p)
            except Exception:  # noqa: BLE001 — the pane must still render
                why = {}
            syms.append({
                "base": base, "engine": p.get("engine"), "tf": p.get("timeframe"),
                "leverage": p.get("leverage"),
                "holding": holding.upper() if holding else None,
                "armed": (stt.get("last_flag") or "").upper() if armed else None,
                "score": stt.get("last_score"),
                "why": why.get("headline"), "next": why.get("next_step"),
            })
        out["s3"] = {"symbols": syms}
    except Exception as exc:  # noqa: BLE001
        out["s3"] = {"error": str(exc), "symbols": []}
    try:
        out["s3"]["record"] = _s3_record()
    except Exception as exc:  # noqa: BLE001
        out["s3"]["record"] = {"error": str(exc)}

    return out


@app.route("/strategies")
@login_required
def strategies():
    """One hub for all three strategies — tab buttons switch between S1/S2/S3,
    each showing its RULES (prose in-template, live numbers from config) and its
    CURRENT SITUATION (build_strategies_status). Concludes the separate strategy
    pages into a single overview; each tab links out to its detailed page."""
    return render_template("strategies.html", user=current_user,
                           params=_strategies_params(),
                           status=_json_safe(build_strategies_status()),
                           retired=RETIRED_STRATEGIES)


@app.route("/api/strategies")
@login_required
def api_strategies():
    """Live status for the hub's auto-refresh (rules are static, only状況 moves)."""
    return jsonify(_json_safe(build_strategies_status()))


# The one hub number that needs the network: realised P&L on the shared Bybit
# sub-account, attributed per engine by strategy_ledger. Admin-only (it is the
# owner's money) and cached, because the hub polls.
_LEDGER_CACHE = {"ts": 0.0, "data": None}
LEDGER_CACHE_SEC = 600


@app.route("/api/strategies/ledger")
@admin_required
def api_strategies_ledger():
    import strategy_ledger
    now = time.time()
    if _LEDGER_CACHE["data"] is not None and now - _LEDGER_CACHE["ts"] < LEDGER_CACHE_SEC:
        return jsonify(_LEDGER_CACHE["data"])
    try:
        pnl = strategy3_exec.closed_pnl_summary()
        trades = pnl.get("trades") or []
        data = {"ok": bool(pnl.get("ok")), "error": pnl.get("error"),
                "by_strategy": strategy_ledger.split_summary(trades) if pnl.get("ok") else {},
                "intervention": {k: strategy_ledger.intervention_stats(k)
                                 for k in strategy_ledger.STRATEGIES},
                "fee_drag": strategy_ledger.fee_drag(trades) if pnl.get("ok") else None,
                "ts": now}
    except Exception as exc:  # noqa: BLE001 — the hub degrades, never 500s
        data = {"ok": False, "error": str(exc)[:200], "by_strategy": {}, "ts": now}
    _LEDGER_CACHE.update(ts=now, data=_json_safe(data))
    return jsonify(_LEDGER_CACHE["data"])


@app.route("/api/price_alerts")
@login_required
def api_price_alerts():
    """The dashboard's 🔔 Price Alerts card — user-set levels the S2 scanner
    watches. Active alerts are enriched with a live price so the card can show
    distance-to-target without another endpoint."""
    alerts = sorted(price_alerts.load_alerts(),
                    key=lambda a: a.get("created") or 0, reverse=True)
    active_syms = [a["symbol"] for a in alerts if not a.get("triggered")]
    tickers = fetch_live_tickers(active_syms) if active_syms else {}
    for a in alerts:
        t = tickers.get(a.get("symbol")) or {}
        last = t.get("last") or t.get("close")
        a["last"] = float(last) if last else None
    return jsonify({"alerts": alerts})


@app.route("/api/price_alerts", methods=["POST"])
@login_required
def api_price_alerts_add():
    """Create one alert. Body: {symbol: "ETH" (base or full), price: 3500}.
    Direction (above/below) is fixed from the live price at creation."""
    body = request.get_json(silent=True) or {}
    base = str(body.get("symbol") or "").strip().upper().split("/")[0].split(":")[0]
    if not base or not base.isalnum():
        return jsonify({"ok": False, "error": "bad symbol"}), 400
    try:
        target = float(body.get("price"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "bad price"}), 400
    symbol = f"{base}/{QUOTE_ASSET}:{QUOTE_ASSET}"
    t = fetch_live_tickers([symbol]).get(symbol) or {}
    last = t.get("last") or t.get("close")
    if not last:
        return jsonify({"ok": False, "error": f"no live price for {base} — "
                        "is it a Binance USDT perp?"}), 400
    try:
        alert = price_alerts.add_alert(symbol, target, float(last))
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True, "alert": alert})


@app.route("/api/price_alerts/delete", methods=["POST"])
@login_required
def api_price_alerts_delete():
    body = request.get_json(silent=True) or {}
    return jsonify({"ok": price_alerts.remove_alert(str(body.get("id") or ""))})


# ── Funding-cost tool (/tools) ───────────────────────────────────────────────
# Binance publishes the CURRENT rate but not "what holding this costs me", so
# the tool needs the interval too. ccxt leaves `interval` None on Binance, so
# it is derived from the gaps in the funding-rate HISTORY (real data, not an
# assumed 8h) and the same history gives a recent average — one funding print
# is noisy, the average is what a multi-day hold actually pays.
_funding_cache: dict = {}
FUNDING_TTL = 120


@app.route("/api/funding")
@login_required
def api_funding():
    base = (request.args.get("symbol") or "").strip().upper().split("/")[0].split(":")[0]
    if not base or not base.isalnum():
        return jsonify({"ok": False, "error": "bad symbol"}), 400
    symbol = f"{base}/{QUOTE_ASSET}:{QUOTE_ASSET}"
    now = time.time()
    hit = _funding_cache.get(symbol)
    if hit and now - hit[0] < FUNDING_TTL:
        return jsonify(hit[1])

    try:
        cur = rest_client.call("fetch_funding_rate", symbol) or {}
    except Exception as e:  # noqa: BLE001 — unknown symbol / cooldown
        return jsonify({"ok": False, "error": f"no funding data for {base} — "
                        "is it a Binance USDT perp?", "detail": str(e)[:120]}), 400

    rate = cur.get("fundingRate")
    if rate is None:
        return jsonify({"ok": False, "error": f"no funding rate for {base}"}), 400

    # Interval + recent average from history; both are best-effort — the tool
    # stays usable on the current rate alone if this call fails.
    interval_h, avg_rate, samples = None, None, 0
    try:
        hist = rest_client.call("fetch_funding_rate_history", symbol, None, 21) or []
        stamps = [h["timestamp"] for h in hist if h.get("timestamp")]
        gaps = sorted((stamps[i + 1] - stamps[i]) / 3600000.0
                      for i in range(len(stamps) - 1))
        if gaps:  # median gap — robust to a single missed/backfilled print
            interval_h = round(gaps[len(gaps) // 2], 2)
        rates = [h["fundingRate"] for h in hist if h.get("fundingRate") is not None]
        if rates:
            avg_rate, samples = sum(rates) / len(rates), len(rates)
    except Exception as e:  # noqa: BLE001
        print(f"Funding history for {symbol} failed: {e}")

    payload = {
        "ok": True,
        "symbol": symbol,
        "base": base,
        "funding_rate": float(rate),
        "avg_rate": avg_rate,
        "avg_samples": samples,
        "interval_hours": interval_h,
        "mark_price": cur.get("markPrice"),
        "next_funding_ts": cur.get("fundingTimestamp"),
    }
    _funding_cache[symbol] = (now, payload)
    return jsonify(payload)


@app.route("/api/events_feed")
@login_required
def api_events_feed():
    """Recent big-event alerts the 🌍 event radar sent to Telegram — mirrored
    on the /market page. Read-only view over the radar's own state file."""
    import event_radar
    recent = (event_radar._load_state().get("recent") or [])[:30]
    return jsonify({"events": recent})


@app.route("/api/balance_history")
@admin_required
def api_balance_history():
    """Daily real-balance snapshots (both venues) — the equity curve the
    /performance overview draws. Written by daily_report.record_balance.
    ADMIN-ONLY: this is the owner's real money, not member content."""
    import daily_report
    try:
        with open(daily_report.BALANCE_FILE, "r", encoding="utf-8") as f:
            hist = json.load(f) or []
    except Exception:  # noqa: BLE001 — no snapshots yet
        hist = []
    return jsonify({"history": hist})


# ── /market: served from a snapshot, refreshed behind the reader ────────────
# market_intel() waits on seven outside feeds (futures, DeFi, news, calendar…)
# whenever their caches have lapsed, so a cold /market took 4-6 s (measured
# 2026-09-29: 5.7 s, 4.1 s). The page now gets the last snapshot at once and
# a refresh starts in the background when it is older than MARKET_SNAP_TTL;
# the snapshot carries generated_at, which the page already prints, so a
# stale view is labelled, never passed off as live. Warmed at startup, so the
# first visitor after a restart does not pay for it either.
MARKET_SNAP_TTL = 60.0
_MARKET_SNAP = {"data": None, "ts": 0.0, "busy": False}
_MARKET_LOCK = threading.Lock()


def _market_refresh():
    try:
        data = market_intel.market_intel(top_n=15)
        with _MARKET_LOCK:
            _MARKET_SNAP.update(data=data, ts=time.time())
    except Exception as e:  # noqa: BLE001 — the last good snapshot stays
        print(f"[market] refresh failed: {e}")
    finally:
        _MARKET_SNAP["busy"] = False


def market_snapshot() -> dict:
    with _MARKET_LOCK:
        data, age = _MARKET_SNAP["data"], time.time() - _MARKET_SNAP["ts"]
        start = age > MARKET_SNAP_TTL and not _MARKET_SNAP["busy"]
        if start:
            _MARKET_SNAP["busy"] = True
    if data is None:                       # nothing yet: build it now, once
        _market_refresh()
        return _MARKET_SNAP["data"] or market_intel.market_intel(top_n=15)
    if start:
        threading.Thread(target=_market_refresh, name="market-snap", daemon=True).start()
    return data


def warm_market_snapshot() -> None:
    """Started by the server (see __main__), never on import — a CLI that
    imports app must not go fetching seven market feeds."""
    _MARKET_SNAP["busy"] = True
    threading.Thread(target=_market_refresh, name="market-warm", daemon=True).start()


@app.route("/market")
@login_required
def market():
    """Market Intel page — futures stats, on-chain TVL and crypto news.

    Fully isolated from the scanner/bot: all data comes from read-only public
    APIs via market_intel.py. The initial render passes a best-effort snapshot;
    the page then auto-refreshes from /api/market_intel.
    """
    try:
        intel = market_snapshot()
    except Exception as e:  # noqa: BLE001 — never let this page break
        print(f"Market intel error: {e}")
        intel = {"generated_at": 0, "futures": [], "onchain": {"chains": [], "total_tvl": 0.0},
                 "news": [], "errors": [str(e)]}
    try:
        circuit = build_circuit_state(get_qualified_records(SignalRecord.query.all()))
    except Exception as e:  # noqa: BLE001
        print(f"Circuit state error: {e}")
        circuit = build_circuit_state([])
    # 🐋 Crowd radar reads a file the scanner writes; it never fetches here, so
    # a slow or down Binance cannot delay this page.
    try:
        import crowd_radar
        crowd = crowd_radar.web_view()
    except Exception as e:  # noqa: BLE001 — a strip must never break the page
        print(f"Crowd radar view error: {e}")
        crowd = {"recent": [], "ran_ts": 0}
    return render_template("market.html", intel=intel, circuit=circuit, crowd=crowd)


@app.route("/coin")
@app.route("/coin/<base>")
@login_required
def coin_page(base=None):
    """🔍 One-coin analysis. Server-renders nothing but the shell — the search
    box drives /api/coin, so a slow exchange cannot block the page.

    ?embed=1 drops the nav and the search bar for the dashboard's pop-out. The
    pop-out shows THIS page in an iframe rather than a second implementation:
    the analysis is ~200 lines of JS plus its own card CSS, and a copy of that
    on the dashboard is the fourth duplication this repo would be maintaining.
    An iframe cannot drift from the page it embeds.
    """
    return render_template("coin.html", user=current_user, initial=(base or ""),
                           embed=request.args.get("embed") == "1")


@app.route("/api/coin_search")
@login_required
def api_coin_search():
    """Ticker autocomplete over the live perp universe, cached 10 min."""
    import coin_analysis
    q = (request.args.get("q") or "").strip()
    try:
        return jsonify({"matches": coin_analysis.search(q, coin_analysis.universe())})
    except Exception as e:  # noqa: BLE001
        print(f"[coin] search failed: {e}")
        return jsonify({"matches": [], "error": str(e)[:120]}), 200


@app.route("/api/top_picks")
@login_required
def api_top_picks():
    """🏆 Top 3 buy / sell across every engine, with reasons.

    Reads the state files the scanners already write — no exchange calls, so
    this cannot slow the dashboard or add to the rate budget.
    """
    import top_picks
    try:
        return jsonify({"ok": True, **top_picks.rank()})
    except Exception as e:  # noqa: BLE001 — a ranking must never 500 the page
        print(f"Top picks error: {e}")
        return jsonify({"ok": False, "buy": [], "sell": [], "error": str(e)[:150]}), 200


@app.route("/api/coin_overview")
@login_required
def api_coin_overview():
    """The default /coin view — OI-flagged coins plus BTC/ETH. Cheap by design
    (one bulk ticker + the radar's stored numbers), so the page opens fast and
    the full eight-factor analysis stays lazy."""
    import coin_analysis
    try:
        return jsonify(_json_safe(coin_analysis.overview()))
    except Exception as e:  # noqa: BLE001
        print(f"[coin] overview failed: {e}")
        return jsonify({"ok": False, "rows": [], "error": str(e)[:150]}), 200


@app.route("/api/coin")
@login_required
def api_coin():
    import coin_analysis
    try:
        out = coin_analysis.analyse(request.args.get("q") or "")
        out.setdefault("disclaimer", coin_analysis.DISCLAIMER)
        return jsonify(_json_safe(out))
    except Exception as e:  # noqa: BLE001
        print(f"[coin] analyse failed: {e}")
        return jsonify({"ok": False, "error": str(e)[:150]}), 200


@app.route("/api/flips")
@login_required
def api_flips():
    """壓力翻支撐 — live flips plus the forward track record. Reads the
    scanner's state file, so polling costs no exchange call."""
    try:
        import breakout_flip
        import flip_outcomes
        view = _json_safe(flip_outcomes.web_view())
        # 🔻 The breakdown mirror rides along on the same endpoint so the card
        # can show both directions in one poll. It is watch-only: no book, no
        # stats, and its measured verdict travels WITH the rows so the page
        # cannot show the shapes without showing what they are worth.
        _short = breakout_flip.load_short_state()
        view["shorts"] = _json_safe(_short.get("rows") or [])
        view["short_measured"] = breakout_flip.MEASURED_SHORT
        # The long side's dated null result, and what DOES have a forward
        # record — the phone gate's live judgement, never typed into a page.
        view["long_measured"] = breakout_flip.MEASURED_LONG_NULL
        try:
            import phone_gate
            view["evidence_backed"] = _json_safe([
                {k: e.get(k) for k in ("key", "zh", "en", "unit", "n", "per_trade", "ok", "trial")}
                for e in phone_gate.status()["engines"] if e.get("ok") or e.get("trial")])
        except Exception as e:  # noqa: BLE001 — unknown, not "none"
            print(f"[flips] evidence list failed: {e}")
            view["evidence_backed"] = None
        return jsonify(attach_live(view, ("open", "recent", "shorts")))
    except Exception as e:  # noqa: BLE001
        print(f"[flips] view failed: {e}")
        return jsonify({"recent": [], "open": [], "closed": [], "stats": {},
                        "error": str(e)[:150]}), 200


@app.route("/api/zones")
@login_required
def api_zones():
    """📦 SELL / LONG at the box — live zone re-entries plus the forward record.

    Same shape as /api/flips and backed by the same settle logic, so the two
    boards cannot disagree about what a win is. Reads a state file; polling
    costs no exchange call.
    """
    try:
        import zone_outcomes
        view = attach_live(_json_safe(zone_outcomes.web_view()),
                           ("open", "recent"))
        return jsonify(view)
    except Exception as e:  # noqa: BLE001
        print(f"[zones] view failed: {e}")
        return jsonify({"recent": [], "open": [], "closed": [], "stats": {},
                        "error": str(e)[:150]}), 200


@app.route("/api/vegas")
@login_required
def api_vegas():
    """🌊 隧道翻多 — EMA200 turns up + price reclaims the Vegas tunnel + volume.

    Observe-only by measurement, not by caution: net of costs the shape scores
    -0.094R per firing hour with an interval that excludes zero, so it ships no
    entry, stop or target and the payload carries MEASURED so the card cannot
    show the signals without the verdict beside them. Reads state files; a poll
    costs no exchange call.
    """
    try:
        import vegas_scan
        # Anchored on `close` — the bar close the flip was read from. This board
        # ships no entry/stop/target ON PURPOSE (it measured negative), so the
        # live overlay is not a trade aid here: it says how stale the signal is,
        # which for an observe-only shape is the only thing worth knowing.
        return jsonify(attach_live(_json_safe(vegas_scan.web_view()),
                                   ("open", "recent"), anchor="anchor_px"))
    except Exception as e:  # noqa: BLE001
        print(f"[vegas] view failed: {e}")
        return jsonify({"recent": [], "open": [], "live": {}, "measured": {},
                        "error": str(e)[:150]}), 200


@app.route("/api/stream")
@login_required
def api_stream():
    """📡 Server-Sent Events — the browser is TOLD when new data lands.

    Measured: a card's number is (poll interval + upstream cadence) old, and
    only the first half is the browser's fault. /api/zones polls every 120s
    against a scanner writing every 300s, so up to 120 of those seconds are
    just not having asked yet. This removes that half.

    It does NOT make an hourly scanner hourly-fresh, and the payload ships
    per-feed `ages` so a card can say what it actually is rather than looking
    live because it sits on a live-looking page.

    Holds a waitress worker thread for as long as it is open, so the stream is
    capped and self-terminating — see live_feed. A refused stream degrades to
    the polling every card already does.
    """
    import live_feed
    if not live_feed.acquire():
        # 503 rather than a queued connection: queueing would hold a thread
        # while doing nothing, which is the failure this cap exists to prevent.
        return jsonify({"ok": False, "reason": "too many streams",
                        "open": live_feed.open_streams(),
                        "max": live_feed.MAX_STREAMS}), 503

    def gen():
        try:
            yield from live_feed.events()
        finally:
            live_feed.release()

    resp = Response(stream_with_context(gen()), mimetype="text/event-stream")
    resp.headers["Cache-Control"] = "no-cache, no-transform"
    # NO "Connection: keep-alive" here. It is a hop-by-hop header and PEP 3333
    # forbids a WSGI application from setting one — waitress raises
    # AssertionError and the whole endpoint 500s. Flask's dev server and the
    # test client both accept it silently, so this only appears in production:
    # the stream would have been dead on the real server while every test
    # passed. The connection is kept alive by the server anyway.
    # nginx and several reverse proxies buffer a streaming response by default,
    # which turns "instant" into "whenever the buffer flushes". Harmless when
    # nothing is proxying; essential when something is.
    resp.headers["X-Accel-Buffering"] = "no"
    return resp


@app.route("/api/feed_ages")
@login_required
def api_feed_ages():
    """How old each feed's data actually is. The honest half of "live"."""
    import live_feed
    return jsonify({"ages": live_feed.ages(),
                    "streams": live_feed.open_streams(),
                    "max_streams": live_feed.MAX_STREAMS})


@app.route("/desk")
@login_required
def desk_page():
    """🎯 今日作戰室 — one ranked decision list for the whole trading day.

    REPLACES /trades (2026-09-09). That page replayed the zone/flip log under
    five rule-sets and printed five negative expectancies; every number was
    honest and none of it was usable, because it answered "what would five
    robots have done?" rather than "what should I do now". The recording
    engine it read (trade_log) is untouched and still gates live zone orders —
    only the page is gone. See desk.py.
    """
    return render_template("desk.html", user=current_user)


@app.route("/api/desk")
@login_required
def api_desk():
    """The desk board.

    NOT free to poll, though it is cheap: the crypto half is file reads, and
    the stock half goes through stocks_data's shared 30s quote cache — the
    same one /tw and /us use, so two open pages cost one fetch. The page polls
    at 120s and skips hidden tabs.

    THE EVIDENCE IS PASSED IN, not looked up by desk.py. `_s5_params()` and
    friends already hold the one copy of each strategy's measured figures —
    the same objects /strategies renders — so a grade on this page cannot
    drift from the panel it summarises. That drift is not hypothetical: on
    2026-09-08 the strategies overview headlined S7 33% away from S7's own
    panel on the same page, because a second copy existed.
    """
    import desk
    try:
        evidence = {}
        for key, fn in (("s5", _s5_params), ("s6", _s6_params),
                        ("s7", _s7_params)):
            try:
                evidence[key] = (fn() or {}).get("measured")
            except Exception:  # noqa: BLE001 — one missing engine, one missing grade
                evidence[key] = None
        return jsonify(_json_safe(desk.board(evidence=evidence)))
    except Exception as e:  # noqa: BLE001 — the page degrades, never 500s
        print(f"[desk] board failed: {e}")
        return jsonify({"ready": [], "watching": [], "holding": [],
                        "sessions": [], "muted": [],
                        "error": str(e)[:150]}), 200


@app.route("/receipts")
@login_required
def receipts_page():
    """📮 警報追蹤 — what happened after each alert-only detector spoke.

    The one page a competitor selling confidence cannot copy. Every scored
    engine here already has an outcome book; the ALERT detectors (OI radar,
    whale moves, pump radar) never had one, and their own docstrings say so.
    This is their record, with the null they have to beat. See followthrough.
    """
    return render_template("receipts.html", user=current_user)


@app.route("/api/ledger")
@login_required
def api_ledger():
    """🔐 The raw tamper-evident ledger, one JSON line per event — exactly the
    bytes the hashes were computed over, so a reader can re-check every link
    without trusting this server's own verdict. See alert_ledger."""
    import alert_ledger
    try:
        with open(alert_ledger.LEDGER_FILE, encoding="utf-8") as f:
            body = f.read()
    except OSError:
        body = ""
    return app.response_class(body, mimetype="application/x-ndjson")


# ── 📲 phone notifications (web_push; what is sent: phone_gate) ────────────
def _phone_gate_summary() -> dict:
    """The one line saying what reaches the phone now, both languages."""
    try:
        import phone_gate
        return phone_gate.status()["summary"]
    except Exception:  # noqa: BLE001 — the button works without the line
        return {"zh": "", "en": ""}


@app.route("/api/push/key")
@login_required
def api_push_key():
    import web_push
    ep = request.args.get("endpoint") or ""
    import star_evidence
    import star_push
    ev = star_evidence.all_boards()
    prefs = web_push.prefs_of(ep) if ep else {}
    return jsonify({"public": web_push.keys()["public"],
                    "subscribed": bool(ep) and web_push.subscribed(ep),
                    "gate": _phone_gate_summary(),
                    # the dashboard ⭐ boards this phone receives: its own switch
                    # where it set one, else ON ONLY when that ⭐ is proven
                    "stars": {k: prefs.get(k, star_evidence.ok(k)) for k in star_push.BOARDS} if ep else {},
                    # 👑 the Ultimate portfolio's buys and sells: on unless switched off
                    "ultimate": prefs.get("ultimate", True) if ep else None,
                    "boards": {k: {"zh": v[0], "en": v[1], "verdict": (ev.get(k) or {}).get("verdict"),
                                   "why_zh": (ev.get(k) or {}).get("zh"), "why_en": (ev.get(k) or {}).get("en")}
                               for k, v in star_push.BOARDS.items()}})


@app.route("/api/push/prefs", methods=["POST"])
@login_required
def api_push_prefs():
    """Turn one dashboard ⭐ board on or off for this phone."""
    import star_push
    import web_push
    body = request.get_json(silent=True) or {}
    stars = {k: bool(v) for k, v in (body.get("stars") or {}).items()
             if k in star_push.BOARDS or k == "ultimate"}
    ok = web_push.set_prefs(body.get("endpoint") or "", stars)
    return jsonify({"ok": ok}), (200 if ok else 404)


@app.route("/api/push/subscribe", methods=["POST"])
@login_required
def api_push_subscribe():
    import web_push
    body = request.get_json(silent=True) or {}
    ok = web_push.subscribe(body.get("subscription") or {}, getattr(current_user, "id", None),
                            request.headers.get("User-Agent", ""), lang=body.get("lang"))
    return jsonify({"ok": ok}), (200 if ok else 400)


@app.route("/api/push/unsubscribe", methods=["POST"])
@login_required
def api_push_unsubscribe():
    import web_push
    ep = (request.get_json(silent=True) or {}).get("endpoint") or ""
    return jsonify({"ok": web_push.unsubscribe(ep)})


@app.route("/api/push/test", methods=["POST"])
@login_required
def api_push_test():
    import web_push
    import phone_notes
    ep = (request.get_json(silent=True) or {}).get("endpoint") or ""
    r = web_push.send_to(ep, url="/", texts=phone_notes.test_texts(_phone_gate_summary()), kind="test")
    return jsonify({"result": r})


@app.route("/api/ledger/view")
@login_required
def api_ledger_view():
    try:
        import alert_ledger
        return jsonify(_json_safe(alert_ledger.web_view()))
    except Exception as e:  # noqa: BLE001 — the receipts page must still render
        print(f"[ledger] view failed: {e}")
        return jsonify({"verify": None, "error": str(e)[:150]}), 200


@app.route("/api/followthrough")
@login_required
def api_followthrough():
    """The board, plus the individual cards. Reads a file; no exchange call,
    so polling is free — settlement happens in the scanner sweep."""
    import followthrough
    try:
        hours = float(request.args.get("hours") or 0) or None
    except (TypeError, ValueError):
        hours = None
    kind = (request.args.get("kind") or "").strip() or None
    try:
        store = followthrough.load()
        out = _json_safe(followthrough.board(store=store, hours=hours))
        # 20, not 40. The aggregate is the argument and the cards are the
        # illustration; forty cards made the page 9,800px tall and pushed the
        # distribution off the top of it, which is the rival's emphasis.
        out["recent"] = _json_safe(followthrough.recent(kind, 20, store=store))
        out["recent_of"] = sum(1 for r in store.get("rows") or ()
                               if kind is None or r.get("kind") == kind)
        # Every horizon, so the page can show that the answer CHANGES with the
        # question — a detector that looks flat at 1h and negative at 24h is
        # two different findings, and picking one for the reader is the
        # cherry-pick this page exists to refuse.
        out["by_horizon"] = {
            f"{h:g}": _json_safe(followthrough.stats(kind, hours=h, store=store))
            for h in followthrough.HORIZONS}
        return jsonify(out)
    except Exception as e:  # noqa: BLE001 — the page degrades, never 500s
        print(f"[followthrough] board failed: {e}")
        return jsonify({"kinds": [], "recent": [], "by_horizon": {},
                        "error": str(e)[:150]}), 200


@app.route("/api/thrust")
@login_required
def api_thrust():
    """⚡ 隧道上方爆量 — above the middle tunnel with an hour of buying under it.

    Observe-only, and by measurement rather than caution: 1551 signals over 31
    days score -0.125R each and -0.202R per firing hour, both intervals
    entirely BELOW zero. The payload carries MEASURED so the card cannot show
    the coins without the verdict beside them. Reads a state file; polling
    costs no exchange call.
    """
    try:
        import vol_thrust
        # `price` is the price at confirmation. Same reasoning as vegas: this
        # shape measured negative both ways, so the overlay reports decay, not
        # opportunity.
        # `top` and `rest` are the signal lists. NOT `live` — that is a nested
        # forward-record board, and NOT `confirmed`, which is a count.
        return jsonify(attach_live(_json_safe(vol_thrust.web_view()),
                                   ("top", "rest"), anchor="anchor_px"))
    except Exception as e:  # noqa: BLE001
        print(f"[thrust] view failed: {e}")
        return jsonify({"top": [], "measured": {}, "error": str(e)[:150]}), 200


@app.route("/api/czsc")
@login_required
def api_czsc():
    """📐 中樞 — 缠論 structure on daily perps.

    OBSERVATION, and by measurement rather than caution. 1,407 三買/三賣 over
    139 symbols and 175,552 daily bars score -0.60 / -0.41 / -1.30 / -0.99 %
    at 5/10/20/40 days, against a random-day null of +0.36 / -0.41 / -0.58 /
    +0.04 and a coin-flip-side null of -0.41 / -0.58 / -0.23 / -0.41. Every
    interval crosses zero and the positive control separates, so the flat line
    is a result and not a broken harness. MEASURED travels in the payload so
    the card cannot show the coins without it.

    The board's real content is `readings`: where each coin sits relative to
    the range its own market actually overlapped. That is a fact about the
    tape, and no other panel here can state it. Reads two state files; polling
    costs no exchange call.
    """
    try:
        import czsc_crypto
        # `rows` is the fired list. `readings` is every scanned coin, and it
        # carries no entry — a live overlay there would invent an "alert
        # price" for a coin that never alerted.
        return jsonify(attach_live(_json_safe(czsc_crypto.web_view()),
                                   ("rows",), anchor="anchor_px"))
    except Exception as e:  # noqa: BLE001
        print(f"[czsc] view failed: {e}")
        return jsonify({"rows": [], "readings": [], "measured": {},
                        "error": str(e)[:150]}), 200


def _watch_record() -> dict:
    """What actually happened after this list named a coin.

    THE CARD'S OWN CLAIM, not its engines'. Every engine on the card already
    carries its own measured verdict (that is the ▾ / ~ marks), and all of
    them are negative or indistinguishable from zero. What none of them
    answers is the question the card is really making: does a coin SEVERAL of
    them named do better than one only one named? `followthrough` has been
    recording each crossing since it happened, so the answer is a lookup.

    Split by breadth, because that is what the list is ranked by. If more
    agreement does not pay more, the ranking is decoration and the panel
    should say so where the ranking is.
    """
    try:
        import followthrough as F
        store = F.load()
        if not any(r.get("kind") == "watch" for r in store["rows"]):
            return {}
        # This kind's own best horizon, not the ledger's. The ledger-wide
        # answer is dominated by the OI radar, which fires far more often, so
        # the watchlist would be handed an hour none of its rows had reached
        # and report "nothing settled" under a heading naming that hour.
        h = F.best_horizon(store, kind="watch")
        out = {"hours": h, "rotations": F.ROTATIONS,
               "all": F.stats("watch", hours=h, store=store), "tiers": []}
        for lo, hi, name in ((2, 2, "2"), (3, 99, "3+")):
            st = F.stats("watch", hours=h, store=store,
                         where=lambda r, lo=lo, hi=hi:
                         lo <= ((r.get("meta") or {}).get("engines") or 0) <= hi)
            if st.get("n_alerts"):
                st["tier"] = name
                out["tiers"].append(st)
        return out
    except Exception as exc:  # noqa: BLE001 — a missing record is not an error
        print(f"[watch] record failed: {exc}")
        return {}


@app.route("/api/daily_watch")
@login_required
def api_daily_watch():
    """👀 每日觀察清單 — the coins that kept showing up today.

    Reads the engines' state FILES only, so a page load costs no exchange
    call, and the tally advances on a fixed cadence rather than per request.
    """
    try:
        import daily_watch

        # The watchlist speaks BASE names ("MAGMA"); the ticker snapshot is
        # keyed by ccxt symbol. Resolve through the exchange's own market list
        # — a base name is not an asset ID, and building "MAGMA/USDT:USDT" by
        # hand is the shape that mis-mapped a Binance ticker to a different
        # Bybit coin and sized 344x over.
        try:
            markets = rest_client.exchange.markets or {}
            if not markets:
                rest_client.exchange.load_markets()
                markets = rest_client.exchange.markets or {}
            by_base = {m.get("base"): sym for sym, m in markets.items()
                       if m.get("swap") and m.get("quote") == "USDT"}
        except Exception as exc:  # noqa: BLE001 — the list still renders
            print(f"[watch] markets unavailable: {exc}")
            by_base = {}

        snap, _age = _ticker_snapshot.get(list(by_base.values())) if by_base else ({}, None)

        def price_of(base):
            t = snap.get(by_base.get(base))
            return (t or {}).get("last")

        view = _json_safe(daily_watch.top(price_of=price_of))
        rows = view.get("top") or []
        px, age = live_prices_for([by_base.get(r.get("base")) for r in rows])
        now_ts = time.time()
        for r in rows:
            live = px.get(by_base.get(r.get("base")))
            # The anchor that matches the count the row DISPLAYS, not the
            # coin's first sighting of the day. A row headlined "3 個引擎"
            # measured from the price when one engine had spoken was crediting
            # the headline with a move that happened before it was true.
            a = r.get("anchor_px")
            r["live_px"] = live
            # Signed by side so positive always means "went the way the coin
            # was flagged". A row with no side (engines disagreed, or only OI
            # fired, which expresses no direction) gets the RAW move — calling
            # a rise "good" there would invent a direction nobody claimed.
            if live and a:
                raw = (live - a) / a * 100.0
                r["since_pct"] = round(-raw if r.get("side") == "short" else raw, 2)
                r["raw_pct"] = round(raw, 2)
            else:
                r["since_pct"] = None
                r["raw_pct"] = None
            t0 = r.get("anchor_ts")
            r["since_h"] = round((now_ts - t0) / 3600.0, 2) if t0 else None
        # ── WHAT THE MARKET DID OVER THE SAME WINDOW ────────────────────
        # A row saying -0.55% is not a bad call if BTC fell 1.41% over the same
        # hours; a row saying -7.39% while BTC did not move at all is exactly
        # as bad as it looks. The card printed the first number and never the
        # second, so a red board on a red day and a red board on a flat day
        # were indistinguishable — and the two mean opposite things about the
        # engines. Measured on this project's own ledger: at +24h the list
        # averages +2.74% as printed and +1.27% with BTC removed, median
        # +1.80% → -0.03%, win rate 60.3% → 49.9%.
        #
        # Read from btc_context's cached series — the scanner maintains it, so
        # this costs no exchange call — against the live BTC price the ticker
        # snapshot already holds.
        try:
            import btc_context
            _bc = btc_context.load()
            _btc_live = (snap.get(by_base.get("BTC")) or {}).get("last")
            for r in rows:
                t0 = r.get("anchor_ts")
                b = (btc_context.move_since(t0, _btc_live, _bc)
                     if (t0 and _btc_live) else None)
                r["btc_pct"] = round(b, 2) if b is not None else None
                raw = r.get("raw_pct")
                # Signed the same way the headline is, so "beat the market"
                # is always positive whichever side was flagged. A row with no
                # side keeps the raw difference, because inventing a direction
                # to sign it by is the thing this card refuses to do.
                if b is not None and raw is not None:
                    d = -1 if r.get("side") == "short" else 1
                    r["vs_btc"] = round((raw - b) * d, 2)
                else:
                    r["vs_btc"] = None
        except Exception as exc:  # noqa: BLE001 — the list renders without it
            print(f"[watch] btc benchmark unavailable: {exc}")
            for r in rows:
                r.setdefault("btc_pct", None)
                r.setdefault("vs_btc", None)
        view["px_age"] = round(age, 1) if age is not None else None
        view["record"] = _watch_record()
        return jsonify(view)
    except Exception as e:  # noqa: BLE001 — a watchlist must never 500 a page
        print(f"[watch] failed: {e}")
        return jsonify({"top": [], "error": str(e)[:150]}), 200


@app.route("/api/sectors")
@login_required
def api_sectors():
    """🧩 板塊 — median 24h move per crypto sector.

    Restricted to the most-traded names because that is where the curated
    sector map has coverage — reporting a sector from the long tail of
    week-old listings would be a bucket of noise wearing a sector's name.

    Uses binance_TICKERS, not binance_futures. This route used to call
    binance_futures(top_n=300), which fetches open interest with one REST call
    PER SYMBOL: 300 round-trips and a measured 17.65 seconds, holding a
    waitress worker thread for the whole of it, on a card that polls every
    120 seconds against a 45-second cache — so the cache never hit and every
    poll paid in full. The board reads base, change_pct and volume_usdt and
    nothing else, so all 300 of those calls were bought and discarded. The
    docstring here claimed "costs no exchange call", which is how it survived.
    Now one call, cached for longer than the poll interval: 2.1s cold, 0s warm.
    """
    try:
        import market_intel
        import sectors
        rows = (market_intel.binance_tickers(top_n=300) or {}).get("rows") or []
        # The exchange's OWN market list decides what is a stock perp, not a
        # hand-kept ticker list that went 25 days without a writer and knew 40
        # of the venue's 198. ccxt has already loaded this map for other routes,
        # so it costs no call; if it is somehow empty, tradfi_bases() falls back
        # to the static lists exactly as before.
        try:
            markets = rest_client.exchange.markets or {}
        except Exception as exc:  # noqa: BLE001 — the board still renders
            print(f"[sectors] markets unavailable: {exc}")
            markets = {}
        skip = sectors.tradfi_bases(markets)
        crypto = [r for r in rows
                  if sectors.normalise(r.get("base")) not in skip
                  and (r.get("base") or "").upper() not in skip]
        crypto.sort(key=lambda r: -(r.get("volume_usdt") or 0))
        top = crypto[:int(request.args.get("n") or 120)]
        out = sectors.board(top, exclude=skip)
        # The route drops the stock perps BEFORE board() sees them, so board's
        # own counter reads 0 and the page said "已排除 0 檔" while 50 had in
        # fact been removed upstream. Report where the filtering happened.
        out["excluded_tradfi"] = len(rows) - len(crypto)
        out["universe"] = len(top)
        out["coverage_pct"] = (round(out["mapped"] / len(top) * 100)
                               if top else 0)
        return jsonify(_json_safe(out))
    except Exception as e:  # noqa: BLE001 — a board must never 500 the page
        print(f"[sectors] failed: {e}")
        return jsonify({"sectors": [], "error": str(e)[:150]}), 200


@app.route("/api/btc_grip")
@login_required
def api_btc_grip():
    """🧲 BTC 牽引力 — how much of today's board is just BTC.

    Reads the SAME cached ticker snapshot /api/sectors uses, so it costs no
    exchange call: one fetch already paid for, read a second way.

    A READING, never a vote. btc_grip's docstring carries the measurement —
    four years, 1,458 days — and the part that matters here is the null: BTC's
    move has no predictive power over the alts on the next bar (every interval
    contains zero) and adding a BTC or weekday filter to S7, the best-evidenced
    rule in this project, moves it by +0.06% and -1.14% respectively. So
    nothing downstream gates, ranks or scores on this. It says what the tape is
    doing, which is a thing no other panel here can say.
    """
    try:
        import btc_grip
        import market_intel
        import sectors
        rows = (market_intel.binance_tickers(top_n=300) or {}).get("rows") or []
        # Stock perps and stablecoins OUT, for two different reasons that would
        # both push the reading the same way: a stock perp really is decoupled
        # from BTC at the weekend (its own market is shut) and a stablecoin's
        # ±0.02% drift has a sign but no direction. Left in, every day would
        # look like a Saturday.
        try:
            markets = rest_client.exchange.markets or {}
        except Exception:  # noqa: BLE001 — the reading still renders
            markets = {}
        skip = sectors.tradfi_bases(markets)
        view = btc_grip.web_view(rows, skip=skip)
        # How many independent bets today's watchlist really is. Computed
        # against the list's ACTUAL length rather than a round number, and
        # read from disk without advancing the tally (do_refresh=False), so a
        # page load of this card cannot inflate 每日觀察's own counts.
        try:
            import daily_watch
            n = len((daily_watch.top(do_refresh=False) or {}).get("top") or [])
            view["concentration"] = btc_grip.concentration(view, n)
        except Exception:  # noqa: BLE001 — the reading stands without it
            view["concentration"] = {}
        return jsonify(_json_safe(view))
    except Exception as e:  # noqa: BLE001 — a reading must never 500 a page
        print(f"[grip] failed: {e}")
        return jsonify({"state": "unknown", "error": str(e)[:150]}), 200


@app.route("/flow")
@login_required
def flow_page():
    """💧 資金流向 — sector capital flow for crypto perps and US sectors.

    Renders empty and fills from /api/flow, because the board is a file the
    scanner writes: the page must never be the thing that fetches 260 symbols.
    """
    return render_template("flow.html")


@app.route("/api/flow")
@login_required
def api_flow():
    """The flow board, from disk. No exchange call, so polling is free.

    The 大戶異常 line is spliced in here rather than in flow_board: it is the
    crowd radar's own state file, already collected on a different cadence for
    a different page, and duplicating that fetch inside the flow collector
    would double the OI request budget to show the same three coins.
    """
    m = (request.args.get("market") or "").strip()
    market = m if m in ("us", "tw") else "crypto"
    try:
        import flow_board
        out = flow_board.web_view(market)
    except Exception as e:  # noqa: BLE001 — a board must never 500 the page
        print(f"[flow] failed: {e}")
        return jsonify({"sectors": [], "days": [], "counts": {},
                        "review": {"n": 0, "reason": str(e)[:150]},
                        "summary": "", "error": str(e)[:150]}), 200
    if market == "crypto":
        try:
            import crowd_radar
            # Three names for a strip — asking for the whole board here
            # would serialise forty-odd rows to print three.
            recent = (crowd_radar.web_view(limit=3) or {}).get("recent") or []
            out["whales"] = [
                {"base": (r.get("symbol") or "").replace("USDT", ""),
                 "oi_pct": r.get("oi_pct"), "state": r.get("state")}
                for r in recent[:3] if r.get("symbol")]
        except Exception as e:  # noqa: BLE001 — a strip must not break the board
            print(f"[flow] crowd radar strip: {e}")
            out["whales"] = []
    return jsonify(_json_safe(out))


@app.route("/api/live_px")
@login_required
def api_live_px():
    """Last price for a list of symbols. ONE request for every card on the page.

    The signal boards each poll their own endpoint on the scanner's cadence —
    up to three minutes — which is right for the SIGNAL LIST and far too slow
    for the price beside it. Giving each board its own fast poll would mean
    five requests every few seconds, each re-reading a state file and
    re-serialising rows nobody asked to change.

    So the price moves on its own channel: one small request, every symbol on
    screen, no matter which board it came from. Reads the shared ticker
    snapshot that is already refreshed in the background for the whole
    process, so this makes no exchange call of its own.

    ACCEPTS BOTH SYMBOL FORMS. Four boards speak ccxt ("ENA/USDT:USDT") and
    the OI radar speaks raw Binance ("ENAUSDT"), because it talks to fapi
    directly. A raw id is NOT a ccxt symbol and must not be built from one by
    string surgery — the S1 mirror matched a Binance ticker to a different
    Bybit coin that way and sized 344x over — so the mapping comes from the
    exchange's own market list, where market['id'] is authoritative.
    """
    want = [x for x in (request.args.get("syms") or "").split(",") if x][:400]
    if not want:
        return jsonify({"px": {}, "age": None})
    try:
        markets = rest_client.exchange.markets or {}
        if not markets:
            rest_client.exchange.load_markets()
            markets = rest_client.exchange.markets or {}
        by_id = {m.get("id"): sym for sym, m in markets.items()
                 if m.get("swap") and m.get("quote") == "USDT"}
    except Exception as exc:  # noqa: BLE001 — ccxt-form symbols still resolve
        print(f"[live_px] markets unavailable: {exc}")
        by_id = {}
    # asked -> the ccxt symbol the snapshot is keyed by
    resolved = {w: (w if "/" in w else by_id.get(w)) for w in want}
    px, age = live_prices_for([v for v in resolved.values() if v])
    # keyed by what the CALLER asked for, so the browser does no mapping
    out = {w: px.get(v) for w, v in resolved.items() if v and px.get(v) is not None}
    return jsonify({"px": out, "age": age})


@app.route("/api/crowd_radar")
@login_required
def api_crowd_radar():
    """Latest extreme open-interest builds, each with a LIVE price beside the
    price it fired at.

    Reads the scanner's state file, then overlays the shared ticker snapshot —
    still no exchange call of its own (the snapshot is refreshed in the
    background and shared by every board), so polling stays free.

    WHY THE LIVE PRICE IS HERE AND NOT ONLY IN THE BROWSER. The question this
    card exists to answer is "am I early or is this already gone" — and that
    needs the fill price at DETECTION next to the price now. The browser has
    neither; only the store knows the first and only the snapshot knows the
    second, so the join happens where both are.
    """
    try:
        import crowd_radar
        view = crowd_radar.web_view()
    except Exception as e:  # noqa: BLE001
        return jsonify({"recent": [], "ran_ts": 0, "error": str(e)[:150]}), 200

    rows = view.get("recent") or []
    try:
        # A raw Binance id ("TUSDT") is NOT a ccxt symbol ("T/USDT:USDT"), and
        # this project has already paid for building one from the other: the
        # S1 mirror matched a Binance ticker to a different Bybit coin by base
        # name and sized 344x over. So the map comes from the exchange's OWN
        # market list, where market['id'] is the authoritative raw id.
        markets = rest_client.exchange.markets or {}
        if not markets:
            rest_client.exchange.load_markets()
            markets = rest_client.exchange.markets or {}
        by_id = {m.get("id"): sym for sym, m in markets.items()
                 if m.get("swap") and m.get("quote") == "USDT"}
        want = [by_id.get(r.get("symbol")) for r in rows]
        tickers, age = _ticker_snapshot.get([w for w in want if w])
        for r, ccxt_sym in zip(rows, want, strict=True):
            t = tickers.get(ccxt_sym) if ccxt_sym else None
            live = (t or {}).get("last")
            r["live_px"] = live
            first = r.get("first_px")
            # Both legs required. A card that prints a move computed against a
            # price nobody recorded is the fabricated-zero shape: it would read
            # as "it has not moved" on exactly the rows that predate the
            # detection price.
            r["since_pct"] = (round((live - first) / first * 100, 2)
                              if live and first else None)
        view["px_age"] = round(age, 1) if age is not None else None
    except Exception as e:  # noqa: BLE001 — the board degrades to no live price
        print(f"[crowd] live price overlay failed: {e}")
        view["px_age"] = None
    return jsonify(view)


@app.route("/api/market_intel")
@login_required
def api_market_intel():
    try:
        return jsonify(market_snapshot())
    except Exception as e:  # noqa: BLE001
        return jsonify({"generated_at": 0, "futures": [], "onchain": {"chains": [], "total_tvl": 0.0},
                        "news": [], "errors": [str(e)]}), 200

@app.route("/api/news")
@login_required
def api_news():
    """Lightweight headlines for the dashboard. Only the cached RSS feeds —
    skips the heavier futures / positioning / TVL fetches that
    /api/market_intel does — so the home page poll stays cheap."""
    try:
        nw = market_intel.news()
        return jsonify({"items": nw.get("items", []), "errors": nw.get("errors", [])})
    except Exception as e:  # noqa: BLE001
        return jsonify({"items": [], "errors": [str(e)]}), 200


@app.route("/api/liquidations")
@login_required
def api_liquidations():
    """Live futures-liquidation aggregates (Binance + Bybit + OKX WebSockets).
    The collector starts lazily on the first call and accumulates from there —
    there is no free historical source, so the window fills up over time
    (collecting_since tells the UI how much is really behind the numbers)."""
    liquidations.start()
    try:
        window = min(int(request.args.get("window", 86400)), 86400)
    except (TypeError, ValueError):
        window = 86400
    return jsonify(_json_safe(liquidations.snapshot(window)))


@app.route("/stocks")
@login_required
def stocks_page():
    """Stock watch — Taiwan top-50 + US top-100 with Binance-perp comparison.
    Read-only public data via stocks_data.py; isolated from the scanner/bot."""
    return render_template("stocks.html", stocks=_stocks_cached(), user=current_user)


_stocks_cache = {"ts": 0.0, "data": None}
STOCKS_TTL = 60


def _stocks_cached():
    """build_stocks() hits TWSE + Yahoo. /stocks, /markets and the public
    movers endpoint all want it, so cache it briefly rather than fanning out
    three sets of upstream calls per visitor."""
    import stocks_data
    now = time.time()
    if _stocks_cache["data"] is not None and now - _stocks_cache["ts"] < STOCKS_TTL:
        return _stocks_cache["data"]
    try:
        data = stocks_data.build_stocks()
    except Exception as e:  # noqa: BLE001
        if _stocks_cache["data"] is not None:
            return _stocks_cache["data"]          # stale beats nothing
        return stocks_data.empty_payload(str(e))
    _stocks_cache.update(ts=now, data=data)
    return data


@app.route("/api/stocks")
@login_required
def api_stocks():
    return jsonify(_stocks_cached())


@app.route("/api/market_movers")
def api_market_movers():
    """PUBLIC — feeds the /markets board's movers + session clocks.

    Deliberately trimmed: only ticker, name, price and % move, plus each
    market's open/closed state. The full /api/stocks payload also carries the
    Binance tokenised-stock perp columns, which nobody needs here; a public
    endpoint should hand out the minimum that answers the question.
    """
    data = _stocks_cached()
    out = {"generated_at": data.get("generated_at"), "tw": {}, "us": {}}
    for side, key, label in (("tw", "code", "name"), ("us", "ticker", "name")):
        block = data.get(side) or {}
        rows = []
        for r in block.get("rows") or []:
            pct = r.get("change_pct")
            if pct is None:
                continue
            rows.append({"id": r.get(key), "name": r.get(label),
                         "price": r.get("price"), "pct": pct})
        rows.sort(key=lambda r: r["pct"], reverse=True)
        out[side] = {
            "market": block.get("market") or {},
            "up": rows[:5],
            "down": rows[-5:][::-1],
            "advancers": sum(1 for r in rows if r["pct"] > 0),
            "decliners": sum(1 for r in rows if r["pct"] < 0),
            "total": len(rows),
            "error": block.get("error"),
        }
    return jsonify(out)


# ── 3D Market Universe (/universe) ──────────────────────────────────────────
# The scan table is 246 rows deep; the same data plotted in space makes the
# clusters and the outliers obvious. Everything here is already on disk from
# the last sweep — this endpoint reshapes it, it never triggers a scan or a
# network call.
_CONVICTION_RANK = (("MAX", 3), ("HIGH", 2), ("WATCH", 1))

# Only axes with FULL coverage are offered by default. entry/SL/TP are None
# for every signal the engine did not arm (215 of 246 on a typical bear
# sweep), so metrics derived from them are marked optional and the viewer
# drops the points that lack one rather than plotting a fake zero.
UNIVERSE_AXES = [
    {"key": "rsi",    "label": "RSI",                  "unit": "",  "optional": False},
    {"key": "score",  "label": "Confluence score",     "unit": "",  "optional": False},
    {"key": "lights", "label": "Lights passed",        "unit": "",  "optional": False},
    {"key": "dhigh",  "label": "Distance to swing high", "unit": "%", "optional": False},
    {"key": "dlow",   "label": "Distance to swing low",  "unit": "%", "optional": False},
    {"key": "rr",     "label": "Risk : reward",        "unit": "",  "optional": True},
    {"key": "dent",   "label": "Distance to entry",    "unit": "%", "optional": True},
]


def _fnum(v):
    """float() that yields None instead of raising — scan rows carry None for
    every level when a setup was not armed."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and f not in (float("inf"), float("-inf")) else None


@app.route("/universe")
@login_required
def universe_page():
    """3D market map — every scanned symbol as a point in space."""
    return render_template("universe.html", user=current_user)


_liq_px_cache: dict = {}
LIQ_PX_TTL = 300


def _minute_closes(base: str) -> dict:
    """{minute_ts_ms: close} for the last day, from 1m candles.

    Bybit and OKX report the BANKRUPTCY price, which sits past where the tape
    actually printed, so liquidations.py deliberately stores px=0 for them
    (verified 2026-07-14). That is correct — but it leaves ~99% of the feed
    unusable for a PRICE map: four hours of collection produced 1,151
    Bybit/OKX events against 3 Binance ones.

    Those events still carry a trustworthy TIMESTAMP. Pricing them at the
    market close of their own minute uses no bankruptcy figure at all, is
    accurate to one candle — ample for bucketing a price level — and is
    reported separately so the map never claims they were fills.
    """
    now = time.time()
    hit = _liq_px_cache.get(base)
    if hit and now - hit[0] < LIQ_PX_TTL:
        return hit[1]
    out = {}
    try:
        import backtest as _bt
        oh = _bt.fetch_ohlcv(f"{base}/{QUOTE_ASSET}:{QUOTE_ASSET}", "1m", 2)
        out = {int(c[0]): float(c[4]) for c in oh}
    except Exception as e:  # noqa: BLE001 — degrade to Binance-only prints
        print(f"[liq_levels] 1m closes for {base} failed: {e}")
    _liq_px_cache[base] = (now, out)
    return out


# ── 🔥 Projected liquidation heatmap ────────────────────────────────────────
# THIS IS A MODEL, NOT DATA. /api/liq_levels shows liquidations that actually
# happened; this estimates where leverage would GET liquidated if price went
# there. Public heatmaps (Coinglass et al.) do the same thing with a
# proprietary model — this one states its assumptions so the output can be
# argued with:
#
#   1. New positions open in proportion to each bar's OPEN-INTEREST INCREASE.
#      OI falling means positions closed, so no new levels are created.
#      Volume is only a fallback when OI history is unavailable — volume also
#      counts closes and would invent levels that never existed.
#   2. Longs and shorts split 50/50 each bar. The real split is not public.
#      This is the single largest assumption in the model.
#   3. Leverage mix is fixed: 10x/25x/50x/100x weighted .35/.30/.25/.10.
#   4. Liquidation price = entry x (1 -/+ 1/L). Ignores maintenance margin
#      tiers, fees and funding, so real liquidations happen slightly EARLIER
#      than modelled.
#   5. A level is CLEARED once price trades through it — those positions are
#      already gone. Without this the map accumulates ghosts.
#
# Total intensity is scaled to the current OI notional, so the numbers are in
# plausible USD rather than arbitrary units. They remain an estimate.
# ONE assumed leverage mix for the whole project, imported rather than
# retyped. liq_alerts.TIERS was (10,.30)(25,.30)(50,.25)(100,.15) while this
# was (10,.35)(25,.30)(50,.25)(100,.10) — two maps of the same coin drawing
# their clusters in different places, which is the Pine↔Python mirror-drift
# shape this repo has paid for twice. There is no public data on the real
# mix; the point is that the assumption is made once.
_LEV_MIX = liq_alerts.TIERS

# BOUNDED. This was an unbounded dict keyed by (coin, tf), which was fine
# while only BTC/ETH/SOL could reach it from one dashboard card — and stops
# being fine the moment /coin lets a reader type any of 300+ tickers.
_heat_cache: "OrderedDict[tuple, tuple]" = OrderedDict()
HEAT_TTL = 180
HEAT_CACHE_MAX = 64


@app.route("/api/liq_heatmap")
@login_required
def api_liq_heatmap():
    base = (request.args.get("coin") or "BTC").strip().upper()
    if not base.isalnum():
        return jsonify({"ok": False, "error": "bad coin"}), 400
    tf = request.args.get("tf", "15m")
    if tf not in ("5m", "15m", "1h"):
        tf = "15m"
    sym = f"{base}/{QUOTE_ASSET}:{QUOTE_ASSET}"
    key = (base, tf)
    now = time.time()
    hit = _heat_cache.get(key)
    if hit and now - hit[0] < HEAT_TTL:
        return jsonify(hit[1])

    try:
        import backtest as _bt
        days = 2 if tf != "1h" else 4
        oh = _bt.fetch_ohlcv(sym, tf, days)
    except Exception as e:  # noqa: BLE001
        return jsonify({"ok": False, "error": f"no candles for {base}: {str(e)[:90]}"}), 200
    if len(oh) < 20:
        return jsonify({"ok": False, "error": f"only {len(oh)} candles for {base}"}), 200

    NBARS = 96
    oh = oh[-NBARS:]

    # open-interest history, aligned to the same bars where possible
    oi_by_ts, oi_now = {}, None
    try:
        hist = rest_client.call("fetch_open_interest_history", sym, tf, None, NBARS) or []
        for r in hist:
            v = r.get("openInterestValue")
            if r.get("timestamp") and v:
                oi_by_ts[int(r["timestamp"])] = float(v)
        cur = rest_client.call("fetch_open_interest", sym) or {}
        oi_now = _fnum(cur.get("openInterestValue"))
        if oi_now is None and oi_by_ts:
            oi_now = list(oi_by_ts.values())[-1]
    except Exception as e:  # noqa: BLE001 — fall back to volume weighting
        print(f"[heatmap] OI for {base} failed: {e}")

    # weight per bar = positive OI change (new positions), else volume
    weights, used_oi = [], bool(oi_by_ts)
    prev_oi = None
    for c in oh:
        w = 0.0
        if used_oi:
            v = oi_by_ts.get(int(c[0]))
            if v is not None:
                w = max(0.0, v - prev_oi) if prev_oi is not None else 0.0
                prev_oi = v
        if not used_oi or (w == 0.0 and prev_oi is None):
            w = float(c[5]) * float(c[4])
        weights.append(w)
    if sum(weights) <= 0:                       # OI never rose in the window
        weights = [float(c[5]) * float(c[4]) for c in oh]
        used_oi = False

    # Vertical window. Deriving it from the candle range ALONE renders an empty
    # map on any quiet day (fixed 2026-08-09): BTC ranged 1% that session, so a
    # range-derived window spanned ±0.5% of spot while the tightest leverage
    # band — 100x — liquidates at ±1.0%. Every one of the four bands fell
    # outside, every cell came back 0, and the canvas drew nothing at all with
    # no explanation. So the window is now the WIDER of the price range and a
    # band that is guaranteed to contain the two highest-leverage tiers
    # (100x = ±1%, 50x = ±2%), which are also the ones close enough to matter.
    HEAT_MIN_HALF_SPAN = 0.025          # ±2.5% of spot, floor
    lo_p = min(c[3] for c in oh)
    hi_p = max(c[2] for c in oh)
    spot_now = float(oh[-1][4])
    pad = (hi_p - lo_p) * 0.35 or hi_p * 0.02   # room for levels beyond the range
    lo_p = min(lo_p - pad, spot_now * (1 - HEAT_MIN_HALF_SPAN))
    hi_p = max(hi_p + pad, spot_now * (1 + HEAT_MIN_HALF_SPAN))
    NB = 64
    step = (hi_p - lo_p) / NB

    def _bin(px):
        return None if not (lo_p <= px < hi_p) else int((px - lo_p) / step)

    live = [[0.0, 0.0] for _ in range(NB)]      # [long-liq usd, short-liq usd]
    grid = []
    for i, c in enumerate(oh):
        entry, high, low = float(c[4]), float(c[2]), float(c[3])
        w = weights[i]
        for lev, share in _LEV_MIX:
            amt = w * share * 0.5               # assumption 2: 50/50 split
            for side, price in ((0, entry * (1 - 1 / lev)), (1, entry * (1 + 1 / lev))):
                j = _bin(price)
                if j is not None:
                    live[j][side] += amt
        # assumption 5: anything this bar traded through is already liquidated
        jl, jh = _bin(low), _bin(high)
        if jl is not None and jh is not None:
            for j in range(jl, jh + 1):
                live[j][0] = live[j][1] = 0.0
        grid.append([round(a + b, 2) for a, b in live])

    tot = sum(a + b for a, b in live) or 1.0
    scale = (oi_now / tot) if oi_now else 1.0
    grid = [[v * scale for v in row] for row in grid]
    live_usd = [[a * scale, b * scale] for a, b in live]

    levels = [{"lo": lo_p + j * step, "hi": lo_p + (j + 1) * step,
               "long": live_usd[j][0], "short": live_usd[j][1]} for j in range(NB)]
    spot = float(oh[-1][4])
    hot = sorted([lv for lv in levels if (lv["long"] + lv["short"]) > 0],
                 key=lambda lv: -(lv["long"] + lv["short"]))[:6]

    # CUMULATIVE CURVES, outward from spot. Walking down from the spot bucket
    # accumulating long-liq mass, and up accumulating short-liq mass, is what
    # turns a histogram into "how much would be liquidated by the time price
    # reached here". Buckets price has already traded through were zeroed
    # above, so the descending sum is genuinely un-swept longs.
    #
    # It is a REDRAW of the histogram, not new information — and the claim
    # people read into the picture (price is pulled toward the bigger side)
    # was measured on 2026-09-07 and is not there: 41 coins x 250 days,
    # n=5593 de-clustered firings, -0.156%/trade at 24h against a matched
    # random-hour null of -0.015%, every interval straddling zero and the
    # decile curve non-monotone. So the curves are drawn and nothing on the
    # page turns them into a direction.
    spot_i = min(range(NB), key=lambda i: abs((levels[i]["lo"] + levels[i]["hi"]) / 2 - spot))
    cum_long, cum_short, run = [0.0] * NB, [0.0] * NB, 0.0
    for i in range(spot_i, -1, -1):
        run += levels[i]["long"]
        cum_long[i] = run
    run = 0.0
    for i in range(spot_i, NB):
        run += levels[i]["short"]
        cum_short[i] = run

    payload = {
        "ok": True, "coin": base, "tf": tf,
        "candles": [[int(c[0]), float(c[1]), float(c[2]), float(c[3]), float(c[4])] for c in oh],
        "grid": grid, "nb": NB, "lo": lo_p, "hi": hi_p, "spot": spot,
        "levels": levels,
        "cum_long": cum_long, "cum_short": cum_short, "spot_i": spot_i,
        "cum_max": max(max(cum_long), max(cum_short)),
        "below_usd": cum_long[0], "above_usd": cum_short[NB - 1],
        "max_usd": max((max(r) if r else 0) for r in grid) or 0.0,
        "oi_usd": oi_now, "weighted_by": "open-interest growth" if used_oi else "volume",
        # The assumption travels WITH the picture. Retyping "10x/25x/50x/100x"
        # into a template is how the two maps drifted apart in the first place.
        "lev_mix": "/".join(f"{lev}x {int(w * 100)}%" for lev, w in _LEV_MIX),
        "clusters": [{"price": (h["lo"] + h["hi"]) / 2, "usd": h["long"] + h["short"],
                      "side": "long" if h["long"] >= h["short"] else "short",
                      "dist_pct": ((h["lo"] + h["hi"]) / 2 - spot) / spot * 100} for h in hot],
    }
    _heat_cache[key] = (now, payload)
    _heat_cache.move_to_end(key)
    while len(_heat_cache) > HEAT_CACHE_MAX:
        _heat_cache.popitem(last=False)
    return jsonify(payload)


@app.route("/api/liq_levels")
@login_required
def api_liq_levels():
    """2D liquidation map for ONE coin: liquidated USD stacked by PRICE level.

    The 3D terrain answers "when did it happen"; this answers the question you
    actually trade off — "which prices have been eating stops, and where is
    price now relative to them". Same Binance-only rule: Bybit and OKX report
    the BANKRUPTCY price, so including them would draw bars at prices that
    never traded.
    """
    liquidations.start()
    base = (request.args.get("coin") or "BTC").strip().upper()
    if not base.isalnum():
        return jsonify({"ok": False, "error": "bad coin"}), 400
    try:
        window = max(600, min(int(request.args.get("window", 86400)), 86400))
    except (TypeError, ValueError):
        window = 86400

    cutoff = time.time() * 1000 - window * 1000
    mine = [e for e in liquidations.events_copy()
            if e.get("sym") == base and (e.get("ts") or 0) >= cutoff]
    newest = max((e.get("ts") or 0 for e in mine), default=0)

    closes = _minute_closes(base) if any(not e.get("px") for e in mine) else {}
    priced, skipped, n_fill, n_est = [], 0, 0, 0
    for e in mine:
        if e.get("px"):
            priced.append(e); n_fill += 1
            continue
        m = int(e.get("ts", 0)) // 60000 * 60000
        px = closes.get(m) or closes.get(m - 60000)
        if px:
            priced.append({**e, "px": px}); n_est += 1
        else:
            skipped += 1

    snap = liquidations.snapshot(60)
    out = {"ok": True, "coin": base, "window_sec": window, "levels": [],
           "n_priced": len(priced), "n_unpriced": skipped, "last_ts": newest or None,
           "n_fill": 0, "n_est": 0,
           "collecting_since": snap.get("collecting_since"),
           "long_usd": 0.0, "short_usd": 0.0, "max_usd": 0.0, "price": None,
           "lo": None, "hi": None}

    try:
        t = fetch_live_tickers([f"{base}/{QUOTE_ASSET}:{QUOTE_ASSET}"]) or {}
        first = next(iter(t.values()), {}) or {}
        out["price"] = _fnum(first.get("last") or first.get("close"))
    except Exception as e:  # noqa: BLE001 — the map still reads without it
        print(f"[liq_levels] price for {base} failed: {e}")

    out["n_fill"], out["n_est"] = n_fill, n_est
    if not priced:
        return jsonify(out)

    pxs = sorted(e["px"] for e in priced)
    # Anchor the ladder on SPOT, not on the event min/max. Percentiles do not
    # help at these sample sizes (at n=32 the 2nd percentile is still index 0),
    # and one stale print 5% away stretched the scale until 25 of 28 rows
    # rendered empty. A band around spot is also the actionable zone — levels
    # far from price are not what you trade off. Outliers clamp into the end
    # bins and are counted, never dropped silently.
    spot0 = out["price"] or pxs[len(pxs) // 2]
    band = 0.03
    lo, hi = spot0 * (1 - band), spot0 * (1 + band)
    inside = [x for x in pxs if lo <= x <= hi]
    # widen until the band holds most of the activity, so a genuinely volatile
    # window is not squeezed into the two end bins
    while len(inside) < len(pxs) * 0.8 and band < 0.25:
        band *= 1.6
        lo, hi = spot0 * (1 - band), spot0 * (1 + band)
        inside = [x for x in pxs if lo <= x <= hi]
    out["band_pct"] = round(band * 100, 2)
    out["n_outside"] = len(pxs) - len(inside)

    NB = 28
    bins = [[0.0, 0.0] for _ in range(NB)]
    for e in priced:
        # clamp: an outlier belongs in the end bin, not off the chart
        j = min(NB - 1, max(0, int((e["px"] - lo) / (hi - lo) * NB)))
        usd = float(e.get("usd") or 0)
        if str(e.get("side", "")).lower().startswith("l"):
            bins[j][0] += usd
            out["long_usd"] += usd
        else:
            bins[j][1] += usd
            out["short_usd"] += usd

    step = (hi - lo) / NB
    out["levels"] = [{"lo": lo + j * step, "hi": lo + (j + 1) * step,
                      "long": b[0], "short": b[1]} for j, b in enumerate(bins)]
    out["max_usd"] = max((b[0] + b[1]) for b in bins)
    out["lo"], out["hi"] = lo, hi

    # ── the "magnets": the heaviest cluster ABOVE and BELOW spot ─────────────
    # Price tends to reach for where leverage is dying, so the nearest big
    # cluster on each side is the honest read of "what might get run next".
    # Stated as a LEVEL, never as a prediction — it is where stops already
    # died, not where price is going.
    spot = out["price"]
    if spot:
        above = [lv for lv in out["levels"] if lv["lo"] > spot and (lv["long"] + lv["short"]) > 0]
        below = [lv for lv in out["levels"] if lv["hi"] < spot and (lv["long"] + lv["short"]) > 0]
        def _mag(rows):
            if not rows:
                return None
            b = max(rows, key=lambda lv: lv["long"] + lv["short"])
            mid = (b["lo"] + b["hi"]) / 2
            tot = b["long"] + b["short"]
            return {"price": mid, "usd": tot,
                    # which side died there: longs liquidate on the way DOWN,
                    # shorts on the way UP
                    "side": "long" if b["long"] >= b["short"] else "short",
                    "dist_pct": (mid - spot) / spot * 100}
        out["magnet_up"] = _mag(above)
        out["magnet_down"] = _mag(below)
        # net pressure: which side has been bleeding more in this window
        tot = out["long_usd"] + out["short_usd"]
        out["bias"] = None if not tot else {
            "long_share": out["long_usd"] / tot,
            # more LONGS liquidated = downside pressure has been winning
            "label": "downside" if out["long_usd"] > out["short_usd"] else "upside",
        }
    return jsonify(out)


@app.route("/api/whale_3d")
@login_required
def api_whale_3d():
    """🐳 Tracked whales' current positioning in ONE coin.

    Reads whale_tracker's own state file — the snapshot its alert loop
    already maintains — so this endpoint costs no Hyperliquid calls.

    `szi` is in COIN units, which makes whales incomparable: 29 BTC and
    50,000 ETH look like a rounding error next to each other until both are
    priced. Everything is converted to USD notional with one live ticker
    lookup, and a whale whose size cannot be priced is returned with usd=None
    rather than 0 — zero would render as "no position".
    """
    import whale_tracker
    coin = (request.args.get("coin") or "ETH").strip().upper()
    if not coin.isalnum():
        return jsonify({"ok": False, "error": "bad coin"}), 400

    try:
        labels = {a["address"]: (a.get("label") or "") for a in whale_tracker.load_addresses()}
        state = whale_tracker._load_state() or {}
    except Exception as e:  # noqa: BLE001 — never take the dashboard down
        return jsonify({"ok": False, "error": str(e)[:160], "whales": []}), 200

    px = None
    try:
        t = fetch_live_tickers([f"{coin}/{QUOTE_ASSET}:{QUOTE_ASSET}"]) or {}
        first = next(iter(t.values()), {}) or {}
        px = _fnum(first.get("last") or first.get("close"))
    except Exception as e:  # noqa: BLE001 — priced view is better, not required
        print(f"[whale3d] price for {coin} failed: {e}")

    whales, coins = [], set()
    for addr, pos in state.items():
        if not isinstance(pos, dict):
            continue
        coins.update(k for k, v in pos.items() if isinstance(v, dict))
        d = pos.get(coin)
        if not isinstance(d, dict):
            continue
        szi = _fnum(d.get("szi"))
        if szi is None or szi == 0:
            continue
        entry, lev, liq = _fnum(d.get("entry")), _fnum(d.get("lev")), _fnum(d.get("liq"))
        # P&L is COMPUTED from cost basis against the live price, not read from
        # the stored snapshot: the tracker polls every 5 minutes, so a stored
        # figure would be up to that stale. szi carries the sign, so
        # szi*(px-entry) is already correct for a short.
        # Caveat kept honest in the UI: entry comes from Hyperliquid while px is
        # this exchange's perp last — a few bps of cross-venue basis rides along.
        upnl = roi = None
        if entry and px:
            upnl = szi * (px - entry)
            margin = abs(szi) * entry / lev if lev else abs(szi) * entry
            if margin:
                roi = upnl / margin
        whales.append({
            "label": labels.get(addr) or addr[:8],
            "addr": addr[:10] + "…",
            "side": "long" if szi > 0 else "short",
            "szi": szi,
            "usd": None if px is None else abs(szi) * px,
            "entry": entry,
            "lev": lev,
            "liq": liq,
            "upnl": upnl,
            "roi": roi,
            "url": f"https://hypurrscan.io/address/{addr}",
        })
    whales.sort(key=lambda w: -(w["usd"] or abs(w["szi"])))

    longs = [w for w in whales if w["side"] == "long"]
    shorts = [w for w in whales if w["side"] == "short"]
    lu = sum(w["usd"] or 0 for w in longs)
    su = sum(w["usd"] or 0 for w in shorts)
    return jsonify({
        "ok": True, "coin": coin, "price": px, "whales": whales,
        "n_long": len(longs), "n_short": len(shorts),
        "long_usd": lu, "short_usd": su, "net_usd": lu - su,
        "tracked": len(labels),
        "coins": sorted(coins),
    })


def _s7_scan_state() -> dict:
    """The daily sweep's state file. A named seam rather than an inline open()
    so a test can substitute it without patching builtins.open for the whole
    request — which is broad enough to reach Flask's own file access."""
    with open(paths.data("s7_scan_state.json"), encoding="utf-8") as f:
        return json.load(f) or {}


@app.route("/api/universe")
@login_required
def api_universe():
    """Where every liquid coin sits against the ONE rule that measures positive.

    WHAT THIS REPLACED, and why. The old payload plotted 203 coins on RSI /
    confluence score / lights-passed — all S1 metrics. S1 is switched off and
    failed its walk-forward at -0.097R per trade, so the page was a chart of a
    dead strategy's opinions, drawn in 3D where nothing can be read off an axis
    anyway. Nobody could make a decision from it, which is the only thing a
    universe view is for.

    S7 is the exception in this project: +3.097% per trade net of fees and
    funding, median +4.769%, edge over a random-entry null of +2.239%. Its
    later half carries it (+4.936% against +1.007%), which is a real caveat
    and is stated wherever the number is shown.
    Its rule is two numbers per coin — how far above its own 200-day SMA, and
    how stretched RSI(2) is — so the whole universe has a POSITION against it,
    and the sweep already computes both for every symbol it checks once a day.

    Reads the sweep's stored readings. No exchange call, and none is possible
    from here: if the sweep has not run, this says so rather than fetching 40
    symbols on a page load.
    """
    import strategy7 as S7
    out = {"rsi_max": S7.RSI_MAX, "sma": S7.SMA_TREND,
           "exit_sma": S7.SMA_EXIT, "max_hold": S7.MAX_HOLD_DAYS,
           "points": [], "ts": None, "ok": False}
    try:
        st = _s7_scan_state()
    except Exception as exc:  # noqa: BLE001 — an unread map is not a 500
        out["error"] = str(exc)[:120]
        return jsonify(out)

    pts = st.get("readings") or []
    out["ts"] = st.get("readings_ts")
    out["last_day"] = st.get("last_day")
    out["ok"] = bool(pts)
    if not pts:
        # Distinguishable from "the market is empty": the sweep runs once a day
        # after the UTC close, so before the first run there is nothing to draw
        # and saying so is the honest state.
        out["why_empty"] = "尚未跑過每日掃描"
        return jsonify(out)

    # Live price alongside the daily close the reading was taken at, so a map
    # drawn at 00:20 UTC does not silently describe yesterday all day.
    px, age = live_prices_for([p.get("sym") for p in pts])
    for p in pts:
        live = px.get(p.get("sym"))
        p["live_px"] = live
        c = p.get("close")
        p["since_pct"] = round((live - c) / c * 100, 2) if live and c else None
    out["points"] = pts
    out["px_age"] = round(age, 1) if age is not None else None
    return jsonify(out)

@app.route("/reality")
@login_required
def reality_page():
    """What the measured record says — the page that is allowed to say "no".

    Replaced the seven-calculator Toolkit on 2026-08-10. Those calculators were
    generic (expectancy, DCA, drawdown, risk-of-ruin exist on any site) and none
    of them knew a single thing about this account. Meanwhile signal_outcomes
    had quietly scored ~19,000 real outcomes against six exit rules and the only
    way to read them was a Telegram text table.

    Price Alerts moved here intact — it was the one widget on the old page doing
    something an exchange does not.
    """
    return render_template("reality.html", user=current_user)


@app.route("/tools")
@login_required
def tools_page():
    """Permanent redirect — /tools is bookmarked, is in old Telegram messages,
    and was the nav target for a week. Kept as a redirect rather than deleted so
    none of those turn into a 404."""
    return redirect(url_for("reality_page"), code=301)


@app.route("/api/reality")
@login_required
def api_reality():
    """The scoreboard behind /reality. Reads the tally off disk — no exchange
    calls, no evaluation — so it is cheap enough to poll."""
    import reality
    cohort = (request.args.get("cohort") or "all").strip()
    rule = (request.args.get("rule") or "hold").strip()
    if cohort not in reality.COHORT_LABEL:
        cohort = "all"
    if rule not in reality.RULE_LABEL:
        rule = "hold"
    try:
        out = _json_safe(reality.board(cohort=cohort, rule=rule))
        # The weighted-composite study rides along: it is a measurement about
        # this project's own refusal to build a scorecard, so it belongs on the
        # page that is allowed to say "no" rather than in marketing copy.
        out["composite"] = _json_safe(reality.composite_study())
        return jsonify(out)
    except Exception as exc:  # noqa: BLE001 — the page degrades, never 500s
        print(f"[reality] board failed: {exc}")
        return jsonify({"ok": False, "error": str(exc)[:150]}), 200


@app.route("/tw")
def tw_page():
    """台股．好進場點 — dad's plain-Chinese view of the daily TW pullback scan.
    PUBLIC (no login) so it opens straight from the LINE link; shows only the
    same setups already broadcast to the family LINE group, nothing account-
    related. Read-only and fully fail-soft — never 500s."""
    import tw_stocks
    try:
        data = tw_stocks.web_view()
    except Exception as e:  # noqa: BLE001 — never let dad's page break
        print(f"TW page error: {e}")
        data = {"setups": [], "regime": {}, "regime_ok": False,
                "as_of": None, "error": str(e)}
    # 🎯 立即可進場 Top 5. Ranks the setups already in `data` — no second scan
    # and no extra quote fetch.
    try:
        import stock_picks
        picks = stock_picks.picks()["tw"]
    except Exception as e:  # noqa: BLE001 — the ranking never breaks dad's page
        print(f"TW picks error: {e}")
        picks = None
    return render_template("tw.html", tw=data, picks=picks,
                           invite_url=_invite_url())


@app.route("/markets")
def markets_page():
    """股市總覽 — 台股 + 美股 on ONE page.

    /tw and /us stay as they are (dad opens them straight from LINE links);
    this is the combined view, because the two markets are not independent —
    the US close is what sets the tone for the next TW open, and reading them
    on separate pages hides that. PUBLIC like its two halves: market data
    only, nothing account-related. Fail-soft on each side independently, so a
    broken TW scan still leaves the US half readable.
    """
    import tw_stocks
    import us_market
    try:
        tw = tw_stocks.web_view()
    except Exception as e:  # noqa: BLE001
        print(f"Markets page (TW) error: {e}")
        tw = {"setups": [], "regime": {}, "regime_ok": False, "as_of": None}
    try:
        us = us_market.web_view()
    except Exception as e:  # noqa: BLE001
        print(f"Markets page (US) error: {e}")
        us = {"indices": [], "vix": {}, "tnx": {}, "adr": {}, "breadth": {},
              "read": "", "session_label": None, "live": False}
    return render_template("markets.html", tw=tw, us=us,
                           invite_url=_invite_url())


@app.route("/api/s5")
@login_required
def api_s5():
    """The S5 順勢回檔 forward book. Login-gated like the rest: it carries
    entries and open positions, not public market data."""
    try:
        import strategy5_outcomes
        return jsonify(strategy5_outcomes.web_view())
    except Exception as exc:  # noqa: BLE001
        return jsonify({"stats": {"n": 0}, "rows": [], "error": str(exc)[:200]}), 200


@app.route("/api/s6")
@login_required
def api_s6():
    """S6 美股回檔's forward book. Login-gated: entries and open positions,
    not public market data."""
    try:
        import strategy6_outcomes
        return jsonify(strategy6_outcomes.web_view())
    except Exception as exc:  # noqa: BLE001
        return jsonify({"stats": {"n": 0}, "rows": [], "error": str(exc)[:200]}), 200


@app.route("/api/s7")
@login_required
def api_s7():
    """S7 大幣波段's forward book. Login-gated: it carries entries and open
    positions, not public market data."""
    try:
        import strategy7_outcomes
        return jsonify(strategy7_outcomes.web_view())
    except Exception as exc:  # noqa: BLE001
        return jsonify({"stats": {"n": 0}, "rows": [], "error": str(exc)[:200]}), 200


@app.route("/record")
def record_page():
    """🔐 公開紀錄 — the tamper-evident ledger, readable by anyone.

    PUBLIC like /tw and /us, and for the reason the ledger exists: a signal
    service's record is only worth something if an outsider can check it.
    Shows the chain up to alert_ledger.PUBLIC_DELAY_SEC ago (24h) — a prefix
    verifies like the whole, and live signals are not given away. Carries no
    balance, size or account data: only the paper books' trades and results."""
    import alert_ledger
    try:
        view = alert_ledger.public_view()
    except Exception as e:  # noqa: BLE001 — the page still renders, saying so
        print(f"[record] view failed: {e}")
        view = {"verify": None, "books": {}, "outcomes": [], "error": str(e)[:120]}
    return render_template("record.html", v=view)


@app.route("/record/ledger.jsonl")
def record_ledger():
    """The public prefix, byte for byte — what the page's verifier hashes."""
    import alert_ledger
    body = "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n"
                   for r in alert_ledger.public_prefix())
    return app.response_class(body, mimetype="application/x-ndjson")


@app.route("/us")
def us_page():
    """美股．開盤前看盤 — the companion to /tw at the other end of the day.
    PUBLIC for the same reason /tw is: it opens straight from a LINE link and
    carries only public market data, nothing account-related. Read-only and
    fail-soft — web_view() serves its last good snapshot rather than raising."""
    import us_market
    import us_stocks
    try:
        setups = us_stocks.web_view()
    except Exception as e:  # noqa: BLE001 — the close digest must still render
        print(f"[us] setup view failed: {e}")
        setups = None
    try:
        import stock_picks
        us_picks = stock_picks.picks()["us"]
    except Exception as e:  # noqa: BLE001
        print(f"US picks error: {e}")
        us_picks = None
    return render_template("us.html", us=us_market.web_view(), setups=setups,
                           picks=us_picks,
                           invite_url=_invite_url())


@app.route("/api/us")
def api_us():
    import us_market
    return jsonify(us_market.web_view())


@app.route("/api/tw")
def api_tw():
    import tw_stocks
    try:
        return jsonify(tw_stocks.web_view())
    except Exception as e:  # noqa: BLE001
        return jsonify({"setups": [], "regime": {}, "error": str(e)}), 200


# ── Copy trading — followers mirror the live Strategy-3 (Bybit) engine ────────
# The routes live in routes_copy.py. Registered HERE, where they used to be
# defined, so the URL map keeps its order. Re-exported for the tests that call
# the views directly (APP.api_copy_enroll() etc.).
import routes_copy  # noqa: E402
from routes_copy import (  # noqa: E402,F401
    _copy_context, _copy_admin_uid, api_copy_admin_remove, api_copy_admin_toggle,
    api_copy_enroll, api_copy_margin, api_copy_revoke, copy_page)

routes_copy.routes.register(app)

import routes_watch  # noqa: E402
from routes_watch import api_setups  # noqa: E402,F401
routes_watch.routes.register(app)


@app.route("/api/s8")
@login_required
def api_s8():
    """S8 三線動能's paper book. The payload carries the BACKTEST VERDICT
    alongside the live rows on purpose — this rule measured negative, and a
    forward record shown without that context reads as a recommendation."""
    try:
        import strategy8_outcomes
        return jsonify(strategy8_outcomes.web_view())
    except Exception as exc:  # noqa: BLE001
        return jsonify({"stats": {"n": 0}, "rows": [],
                        "error": str(exc)[:200]}), 200


def build_briefing():
    """Computed 'today' briefing — BTC + US indices + altcoin breadth, with a
    short rule-based read. Reuses cached market_intel fetches and the existing
    dashboard summary. Read-only and fully fail-soft."""
    import time as _time
    out = {"generated_at": int(_time.time()), "btc": {}, "stocks": [],
           "alts": {}, "fng": {}, "verdict": "", "errors": []}

    # Crypto regime + altcoin breadth (local DB / scan — cheap).
    regime, sig = "neutral", {}
    try:
        ds = build_dashboard_summary()
        regime = (ds.get("btc_regime") or "neutral").lower()
        sig = ds.get("signals", {})
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"summary: {e}")

    # BTC price / 24h / funding (cached ~45s).
    btc = {"regime": regime}
    try:
        snap = market_intel.btc_snapshot()
        btc["price"], btc["change_pct"], btc["funding"] = (
            snap.get("price"), snap.get("change_pct"), snap.get("funding_rate"))
        out["errors"].extend(snap.get("errors", []))
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"btc: {e}")

    # Whale vs retail positioning for BTC.
    try:
        ls = market_intel.long_short(("BTCUSDT",))
        if ls.get("rows"):
            r0 = ls["rows"][0]
            btc["whale_long"], btc["retail_long"] = r0.get("whale_long"), r0.get("retail_long")
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"positioning: {e}")

    wl, rl = btc.get("whale_long"), btc.get("retail_long")
    if wl is not None and rl is not None:
        if rl - wl >= 0.12:
            btc["note"] = f"crowd {rl*100:.0f}% long vs whales {wl*100:.0f}% — crowd over-eager"
        elif wl - rl >= 0.12:
            btc["note"] = f"whales {wl*100:.0f}% long vs crowd {rl*100:.0f}% — smart money leads"
        else:
            btc["note"] = f"whales {wl*100:.0f}% / crowd {rl*100:.0f}% long — aligned"
    out["btc"] = btc

    # Crypto Fear & Greed sentiment (cached 10 min).
    try:
        fg = market_intel.fear_greed()
        if fg.get("value") is not None:
            out["fng"] = {"value": fg["value"], "label": fg.get("label"),
                          "week_ago": fg.get("week_ago"), "history": fg.get("history", [])}
        out["errors"].extend(fg.get("errors", []))
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"fng: {e}")

    # US indices (cached 10 min).
    stock_rows = []
    try:
        st = market_intel.stocks()
        stock_rows = st.get("rows", [])
        out["errors"].extend(st.get("errors", []))
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"stocks: {e}")
    out["stocks"] = stock_rows

    # Altcoin breadth read.
    longs, shorts = sig.get("long", 0), sig.get("short", 0)
    if shorts > max(1, longs) * 1.5:
        alt_tone = "shorts dominate — weak breadth"
    elif longs > max(1, shorts) * 1.5:
        alt_tone = "longs dominate — strong breadth"
    else:
        alt_tone = "mixed breadth"
    out["alts"] = {"longs": longs, "shorts": shorts,
                   "avg_rsi": sig.get("avg_rsi"),
                   "bias": sig.get("bias", "Balanced"), "tone": alt_tone}

    # Overall verdict from regime + equity tone.
    chgs = [s.get("change_pct") for s in stock_rows if s.get("change_pct") is not None]
    stock_avg = (sum(chgs) / len(chgs)) if chgs else None
    if regime == "bear":
        verdict = "Risk-off crypto — trade with the bear, shorts favored"
        if stock_avg is not None and stock_avg > 0.2:
            verdict += " (equities green but crypto lagging — stay cautious)"
    elif regime == "bull":
        verdict = "Risk-on — longs favored with BTC"
        if stock_avg is not None and stock_avg < -0.2:
            verdict += " (crypto strong despite soft equities)"
    else:
        verdict = "Choppy / neutral — both sides allowed, stay selective"

    # Fear & Greed adds a contrarian nuance — the extremes are the actionable read.
    fng_val = out.get("fng", {}).get("value")
    if fng_val is not None:
        if fng_val < 25:
            verdict += " · extreme fear — capitulation risk, watch for a relief bounce"
        elif fng_val > 75:
            verdict += " · extreme greed — froth, watch for a pullback"
        elif regime == "neutral" and fng_val < 45:
            verdict += " · fearful tape leans defensive"
        elif regime == "neutral" and fng_val > 55:
            verdict += " · greedy tape leans risk-on"

    out["verdict"] = verdict
    return out


@app.route("/api/briefing")
@login_required
def api_briefing():
    try:
        return jsonify(build_briefing())
    except Exception as e:  # noqa: BLE001
        return jsonify({"generated_at": 0, "btc": {}, "stocks": [], "alts": {},
                        "verdict": "", "errors": [str(e)]}), 200

@app.route("/api/live_prices")
@login_required
def get_live_prices():
    data = load_data()
    signals = data.get("signals", [])
    if not signals:
        return jsonify([])

    try:
        tickers = fetch_live_tickers([s["symbol"] for s in signals])
        live_data = []
        for s in signals:
            symbol = s["symbol"]
            current_price = tickers[symbol]["last"] if symbol in tickers else None

            live_data.append({
                "symbol": symbol,
                "live_price": format_price(current_price),
            })
        return jsonify(live_data)
    except Exception as e:
        print(f"Error fetching live prices: {e}")
        return jsonify([]), 500

@app.route("/line/webhook", methods=["POST"])
def line_webhook():
    # Called by LINE's servers, not browsers — auth is the channel-secret
    # signature (no session/CSRF). Inviting the Official Account into a LINE
    # group lands a join event here and the group auto-subscribes to the
    # 台股 messages; leaving unsubscribes. See line_push.handle_webhook.
    import line_push
    if not line_push.sig_ok(request.get_data(),
                            request.headers.get("X-Line-Signature", "")):
        return "bad signature", 403
    line_push.handle_webhook(request.get_json(silent=True) or {})
    return "OK"


@app.errorhandler(400)
def bad_request(error):
    # Self-heal stale/cross-origin CSRF failures instead of dropping the user on a
    # dead "Invalid CSRF token" page. This is common when the dashboard is reached
    # through a tunnel (e.g. trycloudflare): the browser's token came from a
    # different origin/session than the one the POST landed in. For a normal browser
    # request we flash + redirect back so the next GET issues a fresh, matching token
    # (CSRF protection itself is unchanged). API/JSON callers still get a hard 400.
    desc = str(getattr(error, "description", "") or "")
    wants_html = "text/html" in request.headers.get("Accept", "")
    used_header_token = request.headers.get("X-CSRFToken") is not None
    if "CSRF" in desc and wants_html and not used_header_token:
        flash(
            "Your session expired or the page was stale (common when opening the "
            "dashboard through a new tunnel URL). Please try again.",
            "warning",
        )
        return redirect(request.referrer or url_for("login"))
    return desc or "400 Bad Request", 400

def _wants_page() -> bool:
    """A browser navigating to a page — not an API caller, not an asset."""
    return (not request.path.startswith(("/api/", "/static/"))
            and "text/html" in request.headers.get("Accept", ""))


@app.errorhandler(404)
def not_found(error):
    # 🐺 A browser that followed a dead link gets Lobo and a way home. API
    # callers and assets keep the plain 404 they always had, so nothing that
    # parses a status code sees a page instead.
    if _wants_page():
        try:
            return render_template("lost.html", code=404), 404
        except Exception:  # noqa: BLE001 — the error page must never error
            pass
    return error.get_response()


@app.errorhandler(500)
def internal_error(error):
    db.session.rollback()
    # Same page, worried pup. It never names the exception: a 500 page that
    # prints the cause is a gift to whoever caused it. The log has it.
    if _wants_page():
        try:
            return render_template("lost.html", code=500), 500
        except Exception:  # noqa: BLE001 — fall back to the plain line below
            pass
    return "500 Internal Server Error - Check console logs", 500

if __name__ == "__main__":
    # Timestamp every line. These logs had none, which made
    # "is this error current?" unanswerable — see log_stamp.
    import log_stamp
    log_stamp.install()
    warm_market_snapshot()

    with app.app_context():
        db.create_all() # Create database tables for all binds
        
        # Manual Migrations and Fixes
        from sqlalchemy import inspect, text
        
        # 1. Promote first user to admin if no admin exists
        first_user = User.query.first()
        if first_user and not User.query.filter_by(is_admin=True).first():
            first_user.is_admin = True
            db.session.commit()
            print(f"Promoted {first_user.username} to Admin")

        # 2. Check User table columns (default engine)
        user_inspector = inspect(db.engine)
        user_columns = [c['name'] for c in user_inspector.get_columns('user')]
        if 'is_admin' not in user_columns:
            with db.engine.connect() as conn:
                conn.execute(text("ALTER TABLE user ADD COLUMN is_admin BOOLEAN DEFAULT 0"))
                conn.commit()
                print("Added is_admin to user table")

        # One account, one active login. Left NULL on existing rows on purpose:
        # load_user() treats "no token yet" as still-valid, so nobody is kicked
        # out merely by deploying this. The first login after the upgrade mints
        # a token and enforcement begins for that account.
        for col, ddl in (("session_token", "VARCHAR(64)"),
                         ("last_login_at", "DATETIME"),
                         ("last_login_ip", "VARCHAR(64)")):
            if col not in user_columns:
                with db.engine.connect() as conn:
                    conn.execute(text(f"ALTER TABLE user ADD COLUMN {col} {ddl}"))
                    conn.commit()
                    print(f"Added {col} to user table")

        # 3. Check SignalRecord table columns (signals bind)
        signals_engine = db.engines['signals']
        sig_inspector = inspect(signals_engine)
        if 'signal_record' in sig_inspector.get_table_names():
            sig_columns = [c['name'] for c in sig_inspector.get_columns('signal_record')]
            with signals_engine.connect() as conn:
                # Existing migrations
                if 'pnl_pct' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN pnl_pct FLOAT"))
                if 'lights_count' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN lights_count INTEGER DEFAULT 0"))
                if 'exit_timestamp' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN exit_timestamp DATETIME"))
                # New v2 migrations
                if 'atr_value' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN atr_value FLOAT"))
                if 'rsi_value' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN rsi_value FLOAT"))
                if 'trend_aligned' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN trend_aligned BOOLEAN"))
                if 'smc_zone' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN smc_zone VARCHAR(20)"))
                if 'rr_ratio' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN rr_ratio FLOAT"))
                if 'partial_tp1' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN partial_tp1 BOOLEAN DEFAULT FALSE"))
                if 'runner_peak' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN runner_peak FLOAT"))
                # Strategy management + live trailing-stop state (S3/S4)
                if 'strategy' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN strategy VARCHAR(20) DEFAULT 'default'"))
                if 'manage' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN manage VARCHAR(10) DEFAULT 'bracket'"))
                if 'trail_dist' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN trail_dist FLOAT"))
                if 'peak' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN peak FLOAT"))
                if 'trough' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN trough FLOAT"))
                if 'cur_stop' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN cur_stop FLOAT"))
                if 'last_bar_ts' not in sig_columns:
                    conn.execute(text("ALTER TABLE signal_record ADD COLUMN last_bar_ts BIGINT"))
                conn.commit()
                print("Migrated signal_record table (v2 + strategy/trailing columns)")
                
    app_host = os.getenv("FLASK_HOST", "127.0.0.1")
    app_port = int(os.getenv("FLASK_PORT", "4000"))
    app_debug = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    # Auto-reload the server when a .py file changes (dev convenience). Enabled by
    # FLASK_RELOAD=true OR full debug. Reload works WITHOUT the debugger so you
    # don't expose the interactive console just to get hot-reload.
    app_reload = app_debug or os.getenv("FLASK_RELOAD", "false").lower() == "true"
    if app_debug or app_reload:
        # dev conveniences (interactive debugger / .py auto-reload) need werkzeug
        app.run(host=app_host, port=app_port, debug=app_debug, use_reloader=app_reload)
    else:
        # Production path: the cloudflare tunnel exposes this app publicly and
        # the single-threaded dev server warns for a reason. Template editing
        # still hot-reloads (TEMPLATES_AUTO_RELOAD is set at app creation
        # above); only .py changes need a restart. Waitress writes no
        # per-request access logs.
        try:
            from waitress import serve
        except ImportError:
            print("waitress not installed — falling back to the Flask dev server")
            app.run(host=app_host, port=app_port)
        else:
            print(f"Serving with waitress on {app_host}:{app_port} (12 threads)")
            serve(app, host=app_host, port=app_port, threads=12, **WAITRESS_PROXY)
