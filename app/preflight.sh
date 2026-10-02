#!/bin/bash
# Pre-flight gate: run the strategy test suite before launching the bot or web.
# If the tests are RED, abort the launch (exit non-zero) so broken strategy/cost
# math never reaches live trading.
#
# Bypass (only when you know why):  SKIP_TESTS=1 ./scripts/run_bot.sh
#
# ── WHY THERE IS A CACHE ─────────────────────────────────────────────────────
# The full suite takes about six minutes, and a restart that changed nothing —
# /restart from Telegram, the watchdog bringing a dead process back, a launch
# after editing only a data file — re-proved the same code every time. Six
# minutes of downtime to re-answer a question already answered.
#
# So the suite is SKIPPED when every file it depends on is byte-identical to
# the last GREEN run. The fingerprint covers ~400 files: every .py outside
# backups, every template, every .js and .css, every .pine (test_cvd reads
# those directly), and ruff.toml. If any one of them differs, the fingerprint
# differs and the full suite runs.
#
# ── WHAT IS NEVER CACHED ─────────────────────────────────────────────────────
# Some tests read PRODUCTION DATA, not code — the paper books, the live-feed
# state files. Those change constantly while the code sits still, so caching
# on a code fingerprint would skip exactly the checks that catch a book that
# stopped settling. That was this project's most damaging bug class and it is
# not going behind a cache. They run on EVERY launch, cached or not, and they
# take seconds.
#
# The lint always runs too: it is fast, and it is what catches an undefined
# name before it reaches a live account.
cd "$(dirname "$0")"

PY=/Users/wolfman/miniforge3/bin/python
STAMP=".preflight_green"
# Tests that read live data rather than code. Never skipped.
DATA_TESTS="tests/test_book_liveness.py tests/test_paper_book.py tests/test_live_feed.py tests/test_watchdog_phone.py"

if [ "${SKIP_TESTS:-0}" = "1" ]; then
  echo "⚠  SKIP_TESTS=1 — skipping the test suite (launching unchecked)."
  exit 0
fi

# Lint first (fast): catches undefined names / dead code before they run live.
# Only blocks when ruff is installed — a machine without it still launches.
if $PY -m ruff --version >/dev/null 2>&1; then
  echo "Pre-flight: lint (ruff)…"
  if ! $PY -m ruff check ..; then
    echo "✗  LINT FAILED — launch aborted. Fix the finding above, or bypass with SKIP_TESTS=1." >&2
    exit 1
  fi
fi

# Fingerprint everything the suite depends on. Sorted so the order of `find`
# cannot change the hash, and content-based so a touch alone does not bust it.
fingerprint() {
  {
    find . -name "*.py" -not -path "./backups/*" -not -path "*/__pycache__/*"
    find ./templates -name "*.html" 2>/dev/null
    find ./static \( -name "*.js" -o -name "*.css" \) 2>/dev/null
    find ../pine -name "*.pine" 2>/dev/null
    echo ../ruff.toml
  } 2>/dev/null | sort | xargs shasum -a 256 2>/dev/null | shasum -a 256 | cut -d' ' -f1
}

NOW="$(fingerprint)"
WAS="$(cat "$STAMP" 2>/dev/null | head -1)"

if [ -n "$NOW" ] && [ "$NOW" = "$WAS" ]; then
  echo "Pre-flight: code unchanged since the last green run — running the"
  echo "            live-data checks only (the rest was already proved)."
  if $PY -m pytest -q $DATA_TESTS; then
    echo "✓  live-data checks green; full suite skipped (cache $NOW)."
    exit 0
  fi
  echo "✗  LIVE-DATA CHECKS FAILED — launch aborted. The code is unchanged, so" >&2
  echo "   this is a data problem: a book that stopped settling, or a feed" >&2
  echo "   pointing at a file nothing writes." >&2
  exit 1
fi

echo "Pre-flight: running strategy tests…"
# `-m "not live_site"`: those tests drive the RUNNING stack on :4000. Preflight
# runs BEFORE the old stack is stopped, so they measured the code being
# replaced, not the code being launched — ~4 minutes of the old six, proving
# nothing about this launch. Run them after the restart: pytest -m live_site
if $PY -m pytest -q -m "not live_site"; then
  echo "✓  tests green — continuing launch."
  # Record only on GREEN, and record the fingerprint taken BEFORE the run, so
  # an edit made while the suite was running is not marked as proved.
  printf '%s\n' "$NOW" > "$STAMP"
  exit 0
else
  echo "✗  TESTS FAILED — launch aborted. Fix the failure above, or bypass with SKIP_TESTS=1." >&2
  rm -f "$STAMP"
  exit 1
fi
