"""The live-write guard (tests/live_guard.py) is not vacuous.

It must see each kind of write into the live state, ignore reads and every
other folder, and be ACTIVE in this process — proven with a real write into a
folder the test points it at, never into the real one."""
import os

import live_guard


def _probe(event, args):
    n = len(live_guard.writes)
    live_guard.hook(event, args)
    got = live_guard.writes[n:]
    del live_guard.writes[n:]            # a probe, not a write: never fail this test for it
    return got


def test_each_kind_of_write_into_the_live_state_is_seen(tmp_path):
    p = os.path.join(live_guard.APP_DIR, "data", "x.json")
    for mode in ("w", "a", "x", "r+", "wb"):
        assert _probe("open", (p, mode, 0)), mode
    assert _probe("open", (p, None, os.O_WRONLY | os.O_CREAT))
    assert _probe("os.rename", (str(tmp_path / "t"), p, None, None))       # into it
    assert _probe("os.rename", (p, str(tmp_path / "t"), None, None))       # out of it
    assert _probe("os.remove", (p, None))
    assert _probe("os.utime", (p, None, None, None))
    assert _probe("sqlite3.connect", (os.path.join(live_guard.APP_DIR, "instance", "users.db"),))


def test_reads_and_other_folders_are_not_writes(tmp_path):
    p = os.path.join(live_guard.APP_DIR, "data", "x.json")
    for mode in ("r", "rb"):
        assert not _probe("open", (p, mode, 0)), mode
    assert not _probe("open", (p, None, os.O_RDONLY))
    assert not _probe("open", (str(tmp_path / "x.json"), "w", 0))
    assert not _probe("os.rename", (str(tmp_path / "a"), str(tmp_path / "b"), None, None))
    assert not _probe("open", (3, "w", 0))                                  # an fd
    assert not _probe("open", (os.path.join(live_guard.APP_DIR, "logs", "x.log"), "a", 0))


def test_the_hook_is_installed_and_sees_a_real_write(tmp_path, monkeypatch):
    monkeypatch.setattr(live_guard, "LIVE_DIRS", (str(tmp_path) + os.sep,))
    n = len(live_guard.writes)
    with open(tmp_path / "real.json", "w", encoding="utf-8") as fh:
        fh.write("{}")
    got = live_guard.writes[n:]
    del live_guard.writes[n:]
    assert any("real.json" in w for w in got), "the audit hook is not active in this process"
