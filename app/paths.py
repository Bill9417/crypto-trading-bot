"""
Where things live — one place for every runtime path.

    app/            code only
    app/data/       live state: the books, ledgers, scanner state, caches the
                    engines write and the pages read (this module)
    app/instance/   private per-install files: logins, keys, push subscribers
    app/logs/       logs · app/backups/ daily state zips · app/cache/ caches

Until 2026-10-02 every module wrote its state file beside its own source —
76 data files interleaved with 141 modules in one folder, so the code folder
was mostly not code, and a module moved into a subfolder would have silently
relocated its record to an empty new file. Every data path is now built here.

THE FALLBACK, deliberately. `data(name)` returns the old location while a
file still sits there and the new one does not exist yet, so the code runs
correctly before scripts/migrate_data_dir.py has moved the files, on the
machine where that happens, and on any other copy of the project that pulls
this code before its own migration. Once a file is in app/data/ the old
location is never used again.
"""
import os

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(APP_DIR, "data")
INSTANCE_DIR = os.path.join(APP_DIR, "instance")
# Not every save creates its folder first (they never had to: the folder was
# the code's own). An empty directory costs nothing, under tests included.
os.makedirs(DATA_DIR, exist_ok=True)


def data(name: str) -> str:
    """The path of one live state file, e.g. data("zone_outcomes.json")."""
    new = os.path.join(DATA_DIR, name)
    old = os.path.join(APP_DIR, name)
    if not os.path.exists(new) and os.path.exists(old):
        return old                       # not migrated yet — see the module note
    return new


def instance(name: str) -> str:
    """A private per-install file (never committed)."""
    return os.path.join(INSTANCE_DIR, name)
