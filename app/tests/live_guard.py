"""No test writes the LIVE state — enforced by watching, not by a list.

conftest redirects state files one at a time, and a list is only as complete
as the memory of whoever wrote it. 2026-10-02: an audit of every write the
whole suite makes found two test_strategy2_meter tests saving the LIVE
thrust_state.json from a fake 40-symbol sweep (ran_ts, scanned=40, a fake
funnel) on every gate run — and run_all.sh runs the gate BEFORE it stops the
old stack, so the board showed test numbers and a real hit saved mid-test
could be overwritten.

An audit hook sees every open-for-write, rename (either end), remove,
truncate, utime and sqlite connect the test process makes inside app/data/ or
app/instance/, whichever module makes it; conftest fails the test that made
it. Reading the live state stays allowed — the data tests do it on purpose.
"""
import os
import sys

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE_DIRS = tuple(os.path.join(APP_DIR, d) + os.sep for d in ("data", "instance"))
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
writes: list = []
_installed = [False]


def live(path):
    """The absolute path when it is inside the live state, else None."""
    if isinstance(path, int):                     # an open fd, not a name
        return None
    try:
        p = os.path.abspath(os.fsdecode(os.fspath(path)))
    except (TypeError, ValueError):
        return None
    return p if p.startswith(LIVE_DIRS) else None


def hook(event, args):
    # An exception here would surface in the audited call itself — in
    # whatever the test was doing — so the hook can never raise.
    try:
        if event == "open":
            path, mode, flags = args
            if (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
                    (mode is None and (flags or 0) & WRITE_FLAGS):
                p = live(path)
                if p:
                    writes.append(f"open({mode or flags}) {p}")
        elif event == "os.rename":                # os.replace raises this too
            for end in args[:2]:
                p = live(end)
                if p:
                    writes.append(f"{event} {p}")
        elif event in ("os.remove", "os.truncate", "os.utime", "sqlite3.connect"):
            p = live(args[0]) if args else None
            if p:
                writes.append(f"{event} {p}")
    except Exception:  # noqa: BLE001 — see above
        pass


def install():
    if not _installed[0]:
        sys.addaudithook(hook)                    # cannot be removed; once per process
        _installed[0] = True
