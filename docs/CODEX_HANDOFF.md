# UI polish handoff — 2026-10-07

This note is for resuming the current UI task from another Codex/ChatGPT account.

## User request

Improve the project's UI carefully. Preserve the existing dark Wolf Scanner design,
do not change trading/data behaviour, and do not disturb unrelated work already in
the worktree.

## What was inspected

- The Flask dashboard was rendered using an isolated temporary server and temporary
  test database at desktop (`1440×1100`) and phone (`390×844`) sizes.
- The existing visual system is already strong. The work intentionally targets only
  phone friction rather than replacing the design.
- The login page was inspected and intentionally left unchanged.

## Current changes (not yet committed)

### `app/templates/index.html`

1. The phone-only dashboard section strip now has scroll snapping and contained
   horizontal overscroll, so long filter/navigation groups feel deliberate while
   keeping the compact one-row layout.
2. The Ultimate Portfolio card now gives the dynamically injected freshness stamp
   (`.wolf-age`) a defined surface and a separate compact line on very narrow
   screens. This prevents the stamp from fighting the long English portfolio badge.
3. On phone screens, the data-source failure banner is placed above the floating
   “Today’s read” control. The two controls now have distinct visual/tap lanes.
   Desktop positioning is unchanged.

### `app/tests/test_fab_sheet.py`

- The existing Playwright regression test now asserts an 8px visual gap between
  the failure banner and floating button, in addition to asserting no overlap and
  that the button remains tappable.

## Validation already completed

Passed:

```bash
/Users/wolfman/miniforge3/bin/python -m pytest \
  app/tests/test_fab_sheet.py::test_the_button_does_not_share_a_corner_with_the_failure_banner -q
```

The isolated mobile preview measured a **12px gap** between the warning banner and
the floating control; the freshness chip stayed inside its card (`ageRight: 369`,
`cardRight: 382`).

## Recommended next steps

1. Re-render the phone dashboard after the latest Ultimate header adjustment and
   visually confirm that the long English badge and freshness chip are separated.
2. Run the focused browser suite:

   ```bash
   /Users/wolfman/miniforge3/bin/python -m pytest app/tests/test_fab_sheet.py -q
   ```

3. Run relevant lightweight checks before handoff:

   ```bash
   git diff --check
   /Users/wolfman/miniforge3/bin/python -m pytest app/tests/test_ultimate.py -q
   ```

4. Do not restart the live app or touch bot/executor/trading configuration for
   this UI-only task.

## Important worktree safety

Before this task, the repository already had unrelated live-data, Pine, and test
changes. In particular, `app/data/*`, `app/tests/test_cvd.py`, and two Pine indicator
files were already modified, and several `app/data/*.json` / `.jsonl` files were
untracked. Preserve all of those changes; this UI task should only touch:

- `app/templates/index.html`
- `app/tests/test_fab_sheet.py`
- this handoff file

