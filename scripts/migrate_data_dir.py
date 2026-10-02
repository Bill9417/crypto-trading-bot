#!/usr/bin/env python3
"""
Move the live state out of the code folder — run ONCE, with the stack stopped.

    ./run_all.sh stop
    python3 scripts/migrate_data_dir.py          # --dry-run to only list
    ./run_all.sh bg

What moves (never copied, never overwritten, never deleted):
  app/*.json, app/*.jsonl, app/*.json.lock   →  app/data/          the live state
  app/*.json.<anything else> (hand backups)  →  app/backups/manual/
  app/.env.bak*                              →  app/instance/env_backups/   (secrets)
  <repo>/*.key                               →  ~/.wolfscanner/certs/        (outside the repo)
  <repo>/cloudflared.log                     →  app/logs/                    (retired tunnel)

Every module finds its state through paths.data(), which also still finds a
file that has not been moved, so the code is correct on both sides of this
step. It writes app/data/.migrated when done: from then on the suite fails if
any state file reappears beside the code (tests/test_data_layout.py).
"""
import glob
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
DATA = os.path.join(APP, "data")
PROCS = ("app.py", "bot.py", "strategy2_scanner.py", "strategy3_scanner.py")


def running() -> list:
    ps = subprocess.run(["ps", "-Ao", "command="], capture_output=True, text=True).stdout
    return [p for p in PROCS
            if any("python" in ln and ln.rstrip().endswith(p) for ln in ps.splitlines())]


def plan() -> list:
    moves = []
    state = sorted(set(glob.glob(os.path.join(APP, "*.json")) + glob.glob(os.path.join(APP, "*.jsonl"))
                       + glob.glob(os.path.join(APP, "*.json.lock"))))
    for p in state:
        moves.append((p, os.path.join(DATA, os.path.basename(p))))
    hand = [p for p in glob.glob(os.path.join(APP, "*.json.*")) + glob.glob(os.path.join(APP, "*.jsonl.*"))
            if p not in state and not p.endswith((".lock", ".tmp"))]
    for p in sorted(hand):
        moves.append((p, os.path.join(APP, "backups", "manual", os.path.basename(p))))
    for p in sorted(glob.glob(os.path.join(APP, ".env.bak*"))):
        moves.append((p, os.path.join(APP, "instance", "env_backups", os.path.basename(p))))
    certs = os.path.expanduser("~/.wolfscanner/certs")
    for p in sorted(glob.glob(os.path.join(ROOT, "*.key"))):
        moves.append((p, os.path.join(certs, os.path.basename(p))))
    log = os.path.join(ROOT, "cloudflared.log")
    if os.path.exists(log):
        moves.append((log, os.path.join(APP, "logs", "cloudflared.log")))
    return moves


def main(dry: bool) -> int:
    live = running()
    if live and not dry:
        print(f"✗ stop the stack first (./run_all.sh stop) — still running: {', '.join(live)}")
        return 1
    moves = plan()
    clash = [d for _s, d in moves if os.path.exists(d)]
    if clash:
        print("✗ these already exist at the destination — nothing was moved; resolve by hand:")
        for d in clash:
            print("   ", d)
        return 1
    for src, dst in moves:
        print(f"  {'would move' if dry else 'move'}  {os.path.relpath(src, ROOT)}  →  "
              f"{dst.replace(os.path.expanduser('~'), '~') if dst.startswith(os.path.expanduser('~/.')) else os.path.relpath(dst, ROOT)}")
        if not dry:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.replace(src, dst)
            if dst.endswith(".key") or os.sep + "env_backups" + os.sep in dst:
                os.chmod(dst, 0o600)
    if not dry:
        with open(os.path.join(DATA, ".migrated"), "w", encoding="utf-8") as f:
            f.write("state moved here by scripts/migrate_data_dir.py\n")
    print(f"{'(dry run) ' if dry else ''}{len(moves)} file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main("--dry-run" in sys.argv))
