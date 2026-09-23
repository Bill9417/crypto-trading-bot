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
KIND_RE = re.compile(r'[(,]\s*kind\s*=\s*"([a-z0-9_]+)"')
# The two functions whose `kind=` is the MUTE vocabulary. Narrowed to these
# call sites twice now, both times for the same reason: `kind` is an ordinary
# word and other things legitimately use it.
#   · daily_watch._edge_from_book computes a local `kind = "neg"` — fixed by
#     requiring a keyword argument rather than any assignment;
#   · followthrough has its OWN kind vocabulary (oi_radar, whale, mover,
#     watch) which is a detector name and has nothing to do with muting, and
#     `best_horizon(store, kind="watch")` read as a sender passing an
#     unregistered alert kind.
# Matching the CALL, not the keyword, is what the docstring above always meant.
SENDERS = ("send_message(", "is_muted(")


def _call_args(src: str) -> str:
    """Every SENDERS call's argument text, concatenated.

    Paren-depth matched, because these calls run to a dozen lines and a
    line-based window silently misses the ones that do not fit it — the same
    failure the bilingual guard had with its four-line lookback.
    """
    out = []
    for fn in SENDERS:
        at = src.find(fn)
        while at >= 0:
            i, depth = at + len(fn) - 1, 0
            while i < len(src):
                if src[i] == "(":
                    depth += 1
                elif src[i] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                i += 1
            out.append(src[at:i])
            at = src.find(fn, i)
    return "\n".join(out)


def _used():
    used = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "*.py"))):
        name = os.path.basename(path)
        if name in ("alert_prefs.py", "telegram_utils.py"):
            continue
        src = open(path, encoding="utf-8").read()
        for k in KIND_RE.findall(_call_args(src)):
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


def test_the_defaults_rest_on_evidence():
    """Muted-by-default is a claim about evidence, so it is pinned to the kinds
    whose measurements justify it.

    mover joined on 2026-09-05 for the opposite reason to the other three: not
    a measured loss but NO MEASUREMENT AT ALL — there is no mover outcome book
    anywhere in this repo — combined with 90 to 268 alerts a day, more than
    every other kind put together. Unmeasured and loudest.
    """
    assert set(AP.MUTED_BY_DEFAULT) == {"rsi", "flip", "s2", "mover"}
    for k in AP.MUTED_BY_DEFAULT:
        assert k in AP.KINDS


def test_adding_a_default_bumps_the_migration_version():
    """The migration only re-applies defaults when defaults_v changes, so a
    kind added to the tuple without a bump reaches nobody who already has a
    store — the default would be true only for new users."""
    assert AP._DEFAULTS_V >= 2, (
        "MUTED_BY_DEFAULT has four entries but the version was never bumped "
        "past its three-entry value")


def test_a_new_default_reaches_an_existing_store(tmp_path):
    """Behavioural: an old store on the previous version must pick up the new
    mute, while a kind the user explicitly un-muted stays un-muted."""
    import json
    f = str(tmp_path / "prefs.json")
    with open(f, "w", encoding="utf-8") as fh:
        json.dump({"muted": ["rsi", "flip", "s2"], "defaults_v": 1}, fh)
    assert "mover" in AP.load(f)["muted"], \
        "an existing store never receives the new default"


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
