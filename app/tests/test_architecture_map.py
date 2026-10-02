"""🗺 ARCHITECTURE.md stays a complete map.

Owner, 2026-10-02: 「make my project have a perfect structure」. A map that
silently drops the modules added after it was written stops being one, so
every module in app/ must be named in it, and every script it lists must
exist where it says.
"""
import glob
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _doc():
    return open(os.path.join(ROOT, "ARCHITECTURE.md"), encoding="utf-8").read()


def test_every_module_is_on_the_map():
    doc = _doc()
    mods = sorted(os.path.basename(p)[:-3] for p in glob.glob(os.path.join(ROOT, "app", "*.py")))
    missing = [m for m in mods if not re.search(r"`" + re.escape(m) + r"`", doc)]
    assert not missing, f"add these to ARCHITECTURE.md §4: {missing}"


def test_the_scripts_it_lists_are_where_it_says():
    for rel in ("run_all.sh", "restart.sh", "autoheal.sh", "tailscale.sh", "scripts/dev.sh", "scripts/sync.sh",
                "scripts/run_bot.sh", "scripts/run_web.sh", "scripts/run_strategy2.sh",
                "scripts/migrate_data_dir.py", "scripts/tunnel.sh", "scripts/migrate_off_desktop.sh",
                "app/preflight.sh", "launchd"):
        assert os.path.exists(os.path.join(ROOT, rel)), rel
    # once migrated (scripts/migrate_data_dir.py moves keys out of the repo)
    if os.path.exists(os.path.join(ROOT, "app", "data", ".migrated")):
        assert not glob.glob(os.path.join(ROOT, "*.key")), "a private key sits in the repo folder"
