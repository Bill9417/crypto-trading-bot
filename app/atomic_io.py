"""
One temp-file name no other writer can share — for every "write tmp, then
os.replace" save in this app.

WHY. The saves here wrote to `<file>.tmp` or `<file>.<pid>.tmp`. Both names
are shared: the first by every process, the second by every THREAD of one
process. When two writers overlap on one name, the second open() truncates
the file the first is still writing, the two streams interleave in one inode,
and whichever calls os.replace() first moves that interleaved text into place.
The next load() cannot parse it, falls back to "empty", and the next save
makes empty permanent.

That is not hypothetical. followthrough.json — written from four threads of
the S2 scanner — was wiped this way three times in ten days (2026-09-21 20:40,
09-23 22:15, 09-28 08:14), each a few minutes after a logged
"save failed: No such file ... followthrough.json.<pid>.tmp". /receipts lost
days of its record each time and said nothing.

With a unique name the worst case of two overlapping saves is that the last
one wins; a half-written file can never be moved into place.
"""
import glob
import os
import secrets
import threading
import time


def tmp_path(path: str) -> str:
    """`<path>.<pid>.<thread>.<random>.tmp` — unique to this write."""
    return f"{path}.{os.getpid()}.{threading.get_ident()}.{secrets.token_hex(3)}.tmp"


def sweep_stale(dirs, older_than_sec: float = 86400.0, now: float = None) -> list:
    """Delete `*.tmp` left behind by a write that died between open() and
    os.replace() (a crash, a kill -9). A fixed name was overwritten by the
    next save; a unique one is not, so something has to collect them.
    Only files older than a day: a younger one may be a save in progress."""
    now = now if now is not None else time.time()
    gone = []
    for d in dirs:
        for p in glob.glob(os.path.join(d, "*.tmp")):
            try:
                if now - os.path.getmtime(p) > older_than_sec:
                    os.remove(p)
                    gone.append(p)
            except OSError:
                pass
    return gone
