"""The restart gate may skip work, but never the checks that catch live rot.

The full suite takes ~6 minutes, and a restart that changed nothing — /restart
from Telegram, the watchdog reviving a dead process, a launch after editing
only a data file — re-proved the same code every time. Six minutes of downtime
to re-answer an answered question. It is now ~2 seconds when the code is
byte-identical to the last GREEN run.

A cache on a safety gate is only safe if it is wrong in the safe direction, so
this file pins the four properties that make it so:

  · the fingerprint is CONTENT-based, so `touch` does not bust it and an edit
    always does;
  · tests that read PRODUCTION DATA are never cached — the books change while
    the code sits still, and a book that stops settling was this project's
    most damaging bug;
  · the stamp is written only on green, and removed on red;
  · the lint always runs.
"""
import os
import re
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SH = os.path.join(APP, "preflight.sh")


def _script():
    with open(SH, encoding="utf-8") as f:
        return f.read()


def _fingerprint():
    """Run the script's own fingerprint function, so this cannot drift from it."""
    body = _script()
    i = body.index("fingerprint() {")
    j = body.index("}", body.index("cut -d' ' -f1"))
    fn = body[i:j + 1]
    out = subprocess.run(["bash", "-c", f"cd {APP!r}\n{fn}\nfingerprint"],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-500:]
    return out.stdout.strip()


# ── the fingerprint tracks content, not timestamps ─────────────────────────

def test_a_touch_does_not_bust_the_cache():
    before = _fingerprint()
    assert before, "the fingerprint is empty — everything would always be cold"
    os.utime(os.path.join(APP, "strategy7.py"), None)
    assert _fingerprint() == before, \
        "mtime alone changes the fingerprint; every restart would run cold"


def test_a_content_change_busts_the_cache():
    before = _fingerprint()
    probe = os.path.join(APP, "_preflight_probe.py")
    try:
        with open(probe, "w", encoding="utf-8") as f:
            f.write("# transient probe\n")
        assert _fingerprint() != before, \
            "a new source file did not change the fingerprint"
    finally:
        os.unlink(probe)
    assert _fingerprint() == before, "the fingerprint did not return to normal"


@pytest.mark.parametrize("pattern", ['name "*.py"', 'name "*.html"',
                                     'name "*.js"', 'name "*.css"',
                                     'name "*.pine"', "ruff.toml"])
def test_the_fingerprint_covers_every_input_the_suite_reads(pattern):
    """A file type left out of the hash is a file type that can change without
    re-running the tests. .pine is in here because test_cvd reads those files
    directly for parity."""
    assert pattern in _script(), f"the fingerprint ignores {pattern}"


def test_backups_are_excluded():
    """app/backups holds deleted engines. Hashing them would make the cache
    depend on history that no test reads."""
    assert 'not -path "./backups/*"' in _script()


# ── what may never be cached ───────────────────────────────────────────────

def test_every_test_that_reads_live_data_runs_on_every_launch():
    """Derived from the tests themselves, not a hand-kept list. A new test that
    reads a production file must be added to DATA_TESTS, and this fails until
    it is."""
    m = re.search(r'DATA_TESTS="([^"]+)"', _script())
    assert m, "the script no longer names the always-run tests"
    always = set(m.group(1).split())

    reads_live = set()
    tests_dir = os.path.join(APP, "tests")
    for name in sorted(os.listdir(tests_dir)):
        if not name.startswith("test_") or not name.endswith(".py"):
            continue
        if name == os.path.basename(__file__):
            continue          # names those files in a regex, does not read them
        with open(os.path.join(tests_dir, name), encoding="utf-8") as f:
            src = f.read()
        # a test reading the repo root AND naming a live json file
        if re.search(r"ROOT|APP_DIR|dirname\(dirname", src) and \
           re.search(r"_outcomes\.json|daily_watch\.json|FEEDS|s\?_outcomes", src):
            reads_live.add(f"tests/{name}")

    missing = sorted(reads_live - always)
    assert not missing, (
        f"these read production data but are cached away on an unchanged "
        f"restart: {missing}")


def test_the_stamp_is_written_only_on_green():
    """A stamp written before or regardless of the result would cache a RED
    tree as proved."""
    s = _script()
    green = s.index("tests green — continuing launch")
    write = s.index('> "$STAMP"')
    fail = s.index("TESTS FAILED")
    assert green < write < fail, \
        "the fingerprint is recorded outside the green branch"
    assert 'rm -f "$STAMP"' in s, "a red run leaves the old stamp in place"


def test_the_fingerprint_is_taken_before_the_suite_runs():
    """An edit made WHILE the suite runs must not be marked proved by it."""
    s = _script()
    assert s.index('NOW="$(fingerprint)"') < s.index("running strategy tests")


def test_the_lint_always_runs():
    """It is seconds, and it is what catches an undefined name before a live
    account sees it."""
    s = _script()
    assert s.index("ruff check") < s.index('if [ -n "$NOW" ]'), \
        "the cache can skip the lint"


def test_skip_tests_still_works():
    assert "SKIP_TESTS" in _script()
