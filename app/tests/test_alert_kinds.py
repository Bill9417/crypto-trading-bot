"""Every mutable alert kind must be passed by a real sender.

/mute listed nine kinds. Exactly ONE of them — "mover" — was ever passed as
kind= by a send site, so the other eight were switches attached to nothing: the
owner could mute 清算瀑布 or OI 異常, see it confirmed, and keep receiving them
with no way to tell why. That is worse than not offering the switch, because it
spends the user's trust as well as their attention.

This file pins both directions:
  · every registered kind is passed by some module (no dead switches);
  · every kind passed by a module is registered (no typo that silently
    disables an alert nobody knows is off).
"""
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import alert_prefs as AP  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# A keyword ARGUMENT at a call site, not any assignment named `kind`.
# daily_watch._edge_from_book computes a local `kind = "neg"`, which the
# looser pattern read as a sender passing an unregistered kind.
KIND_RE = re.compile(r'[(,]\s*kind\s*=\s*"([a-z0-9_]+)"')


def _used():
    used = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "*.py"))):
        name = os.path.basename(path)
        if name in ("alert_prefs.py", "telegram_utils.py"):
            continue
        for k in KIND_RE.findall(open(path, encoding="utf-8").read()):
            used.setdefault(k, []).append(name)
    return used


def test_no_registered_kind_is_a_dead_switch():
    used = _used()
    dead = sorted(k for k in AP.KINDS if k not in used)
    assert not dead, (
        f"/mute offers {dead} but no sender passes kind= for them, so muting "
        "them does nothing and the user is never told")


def test_no_sender_uses_an_unregistered_kind():
    """is_muted() returns False for anything unregistered, so a typo here
    means an alert that can never be muted — silently."""
    unknown = sorted(k for k in _used() if k not in AP.KINDS)
    assert not unknown, f"senders pass unregistered kinds: {unknown}"


def test_the_defaults_are_the_measured_losers():
    """Muted-by-default is a claim about evidence, so it is pinned to the
    kinds whose measurements justify it."""
    assert set(AP.MUTED_BY_DEFAULT) == {"rsi", "flip", "s2"}
    for k in AP.MUTED_BY_DEFAULT:
        assert k in AP.KINDS


def test_a_user_choice_survives_the_migration(tmp_path):
    """The defaults must be a starting point, not a policy. An early version
    returned a blank store WITHOUT the version stamp, so the first write had no
    marker and the next load re-muted what the user had just turned back on."""
    f = str(tmp_path / "prefs.json")
    assert "rsi" in AP.load(f)["muted"]
    st = AP.load(f)
    st["muted"].remove("rsi")
    AP.save(st, f)
    assert "rsi" not in AP.load(f)["muted"]
    assert "rsi" not in AP.load(f)["muted"], "the migration undid a user choice"


def test_muting_never_stops_the_data():
    """Muting is a NOTIFICATION setting. The scans, boards and forward records
    must be untouched — the mute is applied at the send, not at the detector."""
    src = open(os.path.join(ROOT, "telegram_utils.py"), encoding="utf-8").read()
    i = src.index("def send_message(")
    assert "alert_prefs" in src[i:i + 1200], \
        "the mute check has moved out of send_message()"
