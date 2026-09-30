"""📊 LINE push budget — spend the 200/month where it actually matters.

THE NUMBER IS NOT 200 MESSAGES. LINE counts a push **per recipient**, and a
group counts as every member in it. 爸爸's family group has 4 members, so one
push costs 4. The real budget is 200 / 4 = 50 pushes a month, and the old code
— which treated a push as 1 and only *warned* at 80% — was structurally over:

    08:00 美股 digest   22 × 4 =  88
    14:00 台股 digest   22 × 4 =  88
    週日 scorecard       4 × 4 =  16
    盤中 價位提醒       ~10 × 4 =  40
    網址公告             3 × 4 =  12
                                ----
                                 244  of 200   (122%)

which is why it hit 192/200 on the 22nd every month and then went silent for
the last week — silently, because LINE answers an over-quota push with a 4xx
that the sender logs and swallows. The week that goes missing is the week
爸爸 is holding positions and the SL/TP alerts stop arriving.

This module is the accountant. It knows the true cost, it PACES, and when it
refuses it says so out loud (see `skipped_note`) — a dropped message must
never look like a quiet market.

Priority, highest first. A tier may borrow allocation a LOWER tier has not
spent; it may never touch a higher tier's. So a volatile week of stop-loss
alerts can eat the URL announcements, and no amount of chatter can eat the
alerts:

    alert   價位提醒 — 爸爸 is holding; this is the one that must get through
    daily   the pre-open brief
    weekly  Sunday scorecard
    ops     網址/開機 notices — first to be dropped, nobody asked for them

Everything is failure-safe: an unreadable ledger means "spend nothing extra",
never a crash, and never a silent send.
"""
import atomic_io
import json
import os
import time
from datetime import datetime, timedelta

LEDGER_FILE = os.path.join(os.path.dirname(__file__), "line_budget_state.json")

# LINE free plan. `limit` is re-read from LINE's own quota API by
# line_push.quota_tick() — this is only the value we assume until it answers.
DEFAULT_LIMIT = 200

# Units per tier, out of DEFAULT_LIMIT. Re-scaled automatically if the real
# limit differs. They deliberately sum to LESS than the limit: the remainder
# is a shared buffer any tier may draw on once its own share is gone.
TIERS = ("alert", "daily", "weekly", "ops")

# RESERVED units per tier, out of DEFAULT_LIMIT, re-scaled to the real limit.
# These are FLOORS no other tier can touch — not a priority hierarchy. The
# first simulation of this module used "higher tiers may borrow from lower"
# and a volatile month let 價位提醒 eat 7 of the 22 morning briefs; a
# stop-loss alert is more urgent than the brief, but that does not make it
# worth MORE than the brief, and starving a scheduled daily message is not a
# tradeoff anyone asked for. Each tier gets its own need guaranteed:
#
#   daily   22 trading days × 4 members = 88   the morning brief, one a day
#   alert   15 pushes                   = 60   paced; bursts draw on the pool
#   weekly   4 Sundays                  = 16
#   ops      2 notices                  =  8
#                                        ---
#                                        172   leaving a 28-unit shared pool
RESERVE = {"alert": 60, "daily": 88, "weekly": 16, "ops": 8}

# A single burst must not spend a whole tier. Cap PUSHES per local day (cost
# is per push, so this bounds units too).
DAILY_CAP = {"alert": 2, "daily": 1, "weekly": 1, "ops": 1}

# The shared pool is released gradually across the month rather than all at
# once, so a volatile first week cannot spend October on the 3rd. Never less
# than this fraction, or the pool would be unreachable on the 1st.
MIN_POOL_RELEASE = 0.15

# The last sliver of a spent month belongs to 價位提醒 and nothing else. Once
# the plan is down to roughly one push, a scheduled digest arriving at 08:00
# would take it purely because it asks first — and then a stop-loss hit at
# 11:30 finds nothing left. Measured in units so it survives a group resize.
LAST_RESORT_UNITS = 8


def _month(now=None) -> str:
    return (now or datetime.now()).strftime("%Y-%m")


def _day(now=None) -> str:
    return (now or datetime.now()).strftime("%Y-%m-%d")


def _blank(now=None) -> dict:
    return {"month": _month(now), "spent": {}, "day": _day(now), "day_pushes": {},
            "skipped": {}, "deferred": [], "last_sent": {},
            "limit": DEFAULT_LIMIT, "members": 0}


def load(now=None) -> dict:
    """The ledger, rolled over if the month or day turned."""
    try:
        with open(LEDGER_FILE, "r", encoding="utf-8") as f:
            st = json.load(f) or {}
    except Exception:  # noqa: BLE001 — missing/corrupt ledger = start clean
        return _blank(now)
    if st.get("month") != _month(now):          # LINE resets on the 1st
        # The month's SPEND resets; what we know about the channel does not.
        # last_sent especially: forgetting it on the 1st would make the 14:00
        # catch-up below think the morning brief had never run.
        keep = {k: st.get(k) for k in ("limit", "members", "last_sent")}
        st = _blank(now)
        for k, v in keep.items():
            if v:
                st[k] = v
    if st.get("day") != _day(now):
        st["day"] = _day(now)
        st["day_pushes"] = {}
    return st


def save(st: dict) -> None:
    tmp = atomic_io.tmp_path(LEDGER_FILE)
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False)
        os.replace(tmp, LEDGER_FILE)
    except Exception as exc:  # noqa: BLE001 — a ledger write must never kill a sweep
        print(f"[budget] ledger write failed: {exc}")


def reserve_for(tier: str, limit: int) -> int:
    """This tier's guaranteed unit floor, scaled to the real plan limit."""
    return int(round(RESERVE.get(tier, 0) * (limit or DEFAULT_LIMIT) / DEFAULT_LIMIT))


def spent(st: dict, tier: str = None) -> int:
    s = st.get("spent") or {}
    if tier:
        return int(s.get(tier) or 0)
    return sum(int(v or 0) for v in s.values())


def _month_elapsed(now=None) -> float:
    """How far through the month we are, 0..1 — the pool release schedule."""
    now = now or datetime.now()
    nxt = (now.replace(day=28) + timedelta(days=4)).replace(day=1)
    days = (nxt.date() - now.replace(day=1).date()).days
    return min(1.0, max(MIN_POOL_RELEASE, now.day / max(1, days)))


def pool_total(limit: int) -> int:
    return max(0, (limit or DEFAULT_LIMIT) - sum(reserve_for(t, limit) for t in TIERS))


def pool_left(st: dict) -> int:
    """Unreserved units still unspent. A tier that overran its own floor has
    been drawing on this, so charge those overruns against it."""
    limit = int(st.get("limit") or DEFAULT_LIMIT)
    over = sum(max(0, spent(st, t) - reserve_for(t, limit)) for t in TIERS)
    return max(0, pool_total(limit) - over)


def available(st: dict, tier: str, now=None) -> int:
    """Units this tier may spend right now: whatever is left of its OWN
    reserve, plus the share of the shared pool released so far. No tier can
    reach into another's reserve — that is the whole point."""
    limit = int(st.get("limit") or DEFAULT_LIMIT)
    own = max(0, reserve_for(tier, limit) - spent(st, tier))
    released = int(pool_total(limit) * _month_elapsed(now))
    over = sum(max(0, spent(st, t) - reserve_for(t, limit)) for t in TIERS)
    pool = max(0, min(pool_left(st), released - over))
    return max(0, min(own + pool, limit - spent(st)))


def members(st: dict = None) -> int:
    """How many people a single push is billed to. 0 = not yet measured."""
    return int((st or load()).get("members") or 0)


def cost(n_msgs: int, st: dict = None) -> int:
    """What `n_msgs` message objects will cost. Unknown member count bills the
    most pessimistic thing we have seen rather than pretending a push is 1."""
    return max(1, int(n_msgs)) * max(1, members(st))


def allow(tier: str, n_msgs: int = 1, now=None):
    """(ok, reason, cost). Read-only — call record() after a push succeeds."""
    st = load(now)
    c = cost(n_msgs, st)
    used = int((st.get("day_pushes") or {}).get(tier) or 0)
    cap = DAILY_CAP.get(tier, 1)
    if used >= cap:
        return False, f"{tier} 今日已送 {used}/{cap} 則", c
    limit = int(st.get("limit") or DEFAULT_LIMIT)
    own_left = max(0, reserve_for(tier, limit) - spent(st, tier))
    if (tier != "alert" and own_left < c
            and limit - spent(st) <= LAST_RESORT_UNITS):
        # Only money that was never yours. A tier spending inside its own
        # guaranteed floor takes nothing from 價位提醒, so the last morning
        # brief of the month still goes out; what yields here is a tier
        # reaching for the shared pool after its own share is gone.
        return False, f"{tier} 讓位:僅剩 {limit - spent(st)} 單位,保留給價位提醒", c
    avail = available(st, tier, now)     # the CALLER's clock paces the pool
    if c > avail:
        return False, f"{tier} 額度不足({avail} < {c} 單位)", c
    return True, "", c


def record(tier: str, n_msgs: int = 1, now=None) -> dict:
    """Commit a push that actually went out."""
    st = load(now)
    c = cost(n_msgs, st)
    st.setdefault("spent", {})[tier] = spent(st, tier) + c
    st.setdefault("day_pushes", {})[tier] = \
        int((st.get("day_pushes") or {}).get(tier) or 0) + 1
    st.setdefault("last_sent", {})[tier] = _day(now)
    st["updated_at"] = time.time()
    save(st)
    return st


def days_since(tier: str, now=None):
    """Days since this tier last actually sent, or None if it never has.

    The 台股 plan now rides out on the 08:00 brief, which means one failing
    job (a Yahoo outage, a stalled scanner) would silently take the 台股
    messages with it. This is how the 14:00 scan notices and takes over."""
    st = load(now)
    last = (st.get("last_sent") or {}).get(tier)
    if not last:
        return None
    try:
        d0 = datetime.strptime(last, "%Y-%m-%d").date()
    except Exception:  # noqa: BLE001 — unparseable stamp = treat as never
        return None
    return ((now or datetime.now()).date() - d0).days


def note_skipped(tier: str, now=None) -> dict:
    """Remember that a message was WITHHELD. This is the honesty half: the
    next message that does get through reports the count, so 爸爸 can tell
    'the budget stopped it' apart from 'nothing happened today'."""
    st = load(now)
    st.setdefault("skipped", {})[tier] = int((st.get("skipped") or {}).get(tier) or 0) + 1
    save(st)
    return st


MAX_DEFERRED = 12          # a month of held-over alerts, not a transcript

# Only these tiers are worth carrying. A 價位提醒 is still worth reading late —
# 爸爸 holds the position either way. A 「系統已啟動」 notice or yesterday's US
# close is not: delivered a day late it is stale noise in a message whose whole
# job is to be the one thing worth opening.
DEFERRABLE = ("alert",)


def deferrable(tier: str) -> bool:
    return tier in DEFERRABLE


def defer(tier: str, text: str, now=None) -> dict:
    """Hold a refused message for the next ride that is already paid for.

    A stop-loss alert the budget cannot afford must not simply vanish — it
    gets carried into tomorrow's 08:00 brief, which costs nothing extra
    because that push was going out anyway. Late is not lost."""
    st = load(now)
    q = st.setdefault("deferred", [])
    q.append({"tier": tier, "text": (text or "").strip(),
              "at": (now or datetime.now()).strftime("%m-%d %H:%M")})
    del q[:-MAX_DEFERRED]                  # keep the newest only
    st.setdefault("skipped", {})[tier] = int((st.get("skipped") or {}).get(tier) or 0) + 1
    save(st)
    return st


def take_deferred(now=None) -> list:
    """Pop everything held over. Called by the message that carries them."""
    st = load(now)
    q = list(st.get("deferred") or [])
    if q:
        st["deferred"] = []
        save(st)
    return q


def skipped_note(clear: bool = False, now=None) -> str:
    """One line naming what the budget withheld this month, or ''."""
    st = load(now)
    sk = {k: int(v or 0) for k, v in (st.get("skipped") or {}).items() if v}
    if not sk:
        return ""
    label = {"alert": "價位提醒", "daily": "每日摘要",
             "weekly": "週報", "ops": "系統通知"}
    parts = [f"{label.get(k, k)}×{v}" for k, v in sorted(sk.items())]
    if clear:
        st["skipped"] = {}
        save(st)
    return "⚠️ 本月 LINE 額度已滿,略過:" + "、".join(parts)


def sync(limit: int = None, used: int = None, n_members: int = None, now=None) -> dict:
    """Reconcile with LINE's own numbers (the authority) and the measured
    member count. Called by line_push.quota_tick() once a day.

    `used` is taken as a FLOOR, never a ceiling. LINE's counter includes
    everything this ledger never saw — a console send, a push from a build
    predating this module — and the safe error is to believe we have spent
    more than we think, not less. (Reply messages are free and do NOT appear
    in totalUsage, which is why the quick-reply buttons cost nothing.)"""
    st = load(now)
    if limit:
        st["limit"] = int(limit)
    if n_members:
        st["members"] = int(n_members)
    if used is not None and int(used) > spent(st):
        # The discrepancy has to land on some tier; landing it on the one
        # nobody asked for means it eats 系統通知, never 價位提醒.
        st.setdefault("spent", {})
        st["spent"]["ops"] = spent(st, "ops") + (int(used) - spent(st))
    st["synced_at"] = time.time()
    st["feasible"] = feasible(st)
    save(st)
    return st


def feasible(st: dict = None) -> bool:
    """Can the plan still cover the scheduled messages at this group size?

    Every new member raises the price of EVERY message. At 4 the month fits;
    somewhere past that it stops fitting and no allocation policy can fix it —
    the honest answer then is to tell the owner the group outgrew the free
    plan, not to quietly deliver fewer mornings."""
    st = st or load()
    m = max(1, members(st))
    limit = int(st.get("limit") or DEFAULT_LIMIT)
    need = (22 + 4) * m                    # 22 morning briefs + 4 週報
    return need + reserve_for("alert", limit) <= limit


def status(now=None) -> dict:
    """For /health and the web quota card."""
    st = load(now)
    limit = int(st.get("limit") or DEFAULT_LIMIT)
    m = max(1, members(st))
    used = spent(st)
    return {"month": st.get("month"), "limit": limit, "used": used,
            "left": max(0, limit - used), "members": members(st),
            "pushes_left": max(0, limit - used) // m,
            "per_tier": {t: {"reserve": reserve_for(t, limit), "spent": spent(st, t),
                             "available": available(st, t)} for t in TIERS},
            "skipped": st.get("skipped") or {}}
