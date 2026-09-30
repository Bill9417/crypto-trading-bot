"""
🔕 Which alert types are muted.

Asked for the 急拉 MOVER alerts to be switchable off. Built as a general
mechanism rather than a MOVER_ALERTS flag, because there are nine alert types
firing into Telegram and the next one to become annoying would otherwise get
its own env var, its own restart, and its own way of being spelled.

MUTING HAPPENS AT THE SEND, NOT AT THE DETECTOR. A muted MOVER is still
detected, still logged, and still appears on the dashboard — only the Telegram
message is skipped. That distinction matters: turning the detector off would
silently stop the pump radar feeding the dashboard strip, and "I muted a
notification" should never mean "I stopped collecting the data".

Runtime, not env. An env var needs a file edit and a restart to silence
something that is annoying you right now; /mute takes effect on the next alert.
"""
import atomic_io
import json
import os
import time

STORE_FILE = os.path.join(os.path.dirname(__file__), "alert_prefs.json")

# The registry is what /mute lists, so an unregistered kind cannot be muted by
# a typo that silently matches nothing.
KINDS = {
    "rsi":    "📊 RSI 極端值（1h RSI ≥90／≤10）",
    "mover":  "🚀 急拉 / 急殺 MOVER（幣價一小時異動）",
    "crowd":  "🐋 OI 異常（未平倉異常堆積）",
    "flip":   "🚀 壓力翻支撐",
    "s2":     "🎯 S2 信心量表訊號",
    "liq":    "💥 清算瀑布",
    "whale":  "🐳 巨鯨動向",
    "event":  "🌍 大事件雷達",
    "tech":   "💻 科技新聞",
    "price":  "🔔 價格提醒",
}

# MUTED UNLESS YOU TURN THEM ON, because they were the volume and the
# measurement says they are not worth it:
#
#   rsi   10-33 messages a DAY to the group, each listing up to 20 coins, on
#         1h RSI >=90/<=10 and labelled 可能反彈 / 可能回落. That is the
#         mean-reversion family this project tested 48 configurations of, of
#         which 46 lost money — the single biggest source of noise, suggesting
#         the single most thoroughly disproven idea here.
#   flip  NO MEASURABLE EDGE, and it was the volume: 176 messages in one day.
#         When this was written the book read -0.180R with CI [-0.350, -0.010]
#         and this comment called it proven-to-lose. A day later, with more
#         trades settled, it read -0.163R with CI [-0.332, +0.007] — an
#         interval that CONTAINS zero. The number moved; the reason to mute did
#         not. A hundred-plus messages a day for a shape with no demonstrated
#         edge is not worth the attention either way. daily_watch now reads
#         this verdict off the LIVE book instead of freezing it, so the label
#         cannot outlive the data again.
#   s2    gross +0.164 ATR against a 0.772 ATR round trip; net negative.
#
# S4 掃描 was removed from this list on 2026-09-03: there is no strategy4
# scanner any more and nothing passes kind="s4", so the switch could never do
# anything. If it comes back, the sender and the entry come back together —
# tests/test_alert_kinds.py fails on either one alone.
#
# 供需區 is NOT here: it only ever posts to the private trades channel, so
# registering it would put a switch in /mute attached to nothing — which is the
# exact bug this change exists to fix.
#
# Nothing stops collecting. The scans still run, the boards still fill and the
# forward records still accrue — only the Telegram message is skipped, and
# /unmute <kind> turns any of them back on.
#   mover ADDED 2026-09-05, and on the plainest evidence of the four: it has
#         NO FORWARD RECORD AT ALL. There is no mover outcome book anywhere in
#         this repo, so nothing has ever measured what happens after one. It
#         was also by far the loudest thing in the group — 90 to 268 alerts a
#         day, measured from the log across a week, more than every other kind
#         combined. Unmeasured and loudest is the worst pair to hold.
#         The 🚀 Pump Radar strip on the dashboard is untouched: the detection
#         still runs and still ranks, it just stops messaging.
MUTED_BY_DEFAULT = ("rsi", "flip", "s2", "mover")
# Bumped with the tuple: the migration only re-applies defaults when this
# changes, so adding a kind without bumping leaves every existing store on the
# old set and the new default reaches nobody.
_DEFAULTS_V = 2


def _blank() -> dict:
    return {"muted": list(MUTED_BY_DEFAULT), "changed": None}


def load(path: str = None) -> dict:
    try:
        with open(path or STORE_FILE, encoding="utf-8") as f:
            d = json.load(f) or {}
    except (OSError, ValueError):
        # NOT an early return. Returning _blank() here skipped the stamp below,
        # so the first store ever written had no defaults_v — and the next
        # load() re-ran the migration and silently re-muted a kind the user had
        # just turned back on. A default the user cannot overrule is not a
        # default, it is a policy.
        d = {}
    for k, v in _blank().items():
        d.setdefault(k, v)
    # ONE-TIME migration, and only once. An existing store already has
    # muted: [], so setdefault above would never apply a new default — the
    # noisy kinds would keep sending on every install that predates them.
    # Stamped so a later /unmute is never undone by this running again: the
    # defaults are a starting point, not a policy the user has to keep
    # fighting.
    if d.get("defaults_v") != _DEFAULTS_V:
        for k in MUTED_BY_DEFAULT:
            if k not in d["muted"]:
                d["muted"].append(k)
        d["defaults_v"] = _DEFAULTS_V
        try:
            save(d, path)
        except Exception:  # noqa: BLE001 — a read must not fail on a bad write
            pass
    d["muted"] = [k for k in d["muted"] if k in KINDS]
    return d


def save(store: dict, path: str = None) -> None:
    p = path or STORE_FILE
    tmp = atomic_io.tmp_path(p)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(store, f)
    os.replace(tmp, p)


def is_muted(kind: str) -> bool:
    """False for anything unregistered — an unknown kind must still be
    delivered. Failing silent here would mean a typo in a call site quietly
    disables an alert nobody knows is off."""
    if not kind or kind not in KINDS:
        return False
    return kind in load()["muted"]


def mute(kind: str) -> bool:
    if kind not in KINDS:
        return False
    st = load()
    if kind not in st["muted"]:
        st["muted"].append(kind)
        st["changed"] = time.time()
        save(st)
    return True


def unmute(kind: str) -> bool:
    if kind not in KINDS:
        return False
    st = load()
    if kind in st["muted"]:
        st["muted"].remove(kind)
        st["changed"] = time.time()
        save(st)
    return True


def status_text() -> str:
    """What /mute prints with no argument."""
    st = load()
    muted = set(st["muted"])
    lines = ["🔕 <b>通知開關</b>", ""]
    for k, label in KINDS.items():
        mark = "🔕 靜音" if k in muted else "🔔 開啟"
        lines.append(f"{mark}  <code>{k}</code>  {label}")
    lines += ["", "用法：<code>/mute mover</code> 關閉、<code>/unmute mover</code> 開啟。",
              "靜音只擋 Telegram 通知 —— 偵測、紀錄和網頁都照常。"]
    return "\n".join(lines)
