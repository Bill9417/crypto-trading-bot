"""
Put back the follow-through rows the save race erased — dry run by default.

    python labs/restore_followthrough.py            # say what would change
    python labs/restore_followthrough.py --write    # do it

WHAT HAPPENED. followthrough.json was written from four threads through one
shared temp name; overlapping saves interleaved inside it, the unreadable
result read back as "empty", and the next save made empty permanent. The
ledger was wiped on 2026-09-21 20:40, 09-23 22:15 and 09-28 08:14 (the fix is
atomic_io + followthrough.locked).

WHERE THE ROWS STILL ARE. The nightly state backups (backups/state-*.zip) and
two git snapshots each hold the ledger as it was at that moment. Every row is
keyed, so the copies merge without duplication; where two copies of one row
differ, the one with more answered horizons wins (the settler only ever ADDS
fields, so that copy is strictly newer).

WHAT CANNOT COME BACK is whatever was recorded between a wipe and the backup
before it. Those spans are written into the ledger as `gaps`, and /receipts
prints them — a restored record that hid its holes would claim a completeness
it does not have.

ROWS STILL OPEN IN A BACKUP are scored from real candles fetched at the ROW'S
OWN time, through the same _score_row the live settler uses. The live settler
reads only the latest bars, which no longer reach back far enough for them.

Writes under followthrough.locked(), so it is safe while the scanner (running
the locked code) keeps appending.
"""
import glob
import json
import os
import subprocess
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import followthrough as F  # noqa: E402

REPO = os.path.dirname(HERE)


def _answered(r: dict) -> int:
    return sum(1 for k in r if k.startswith("r_") and (k.endswith("_raw") or k.endswith("_x"))) \
        + (1 if r.get("done") else 0)


def sources() -> list:
    """[(label, store)] from every copy that still exists, oldest first."""
    out = []
    for z in sorted(glob.glob(os.path.join(HERE, "backups", "state-*.zip"))):
        try:
            with zipfile.ZipFile(z) as f:
                names = [n for n in f.namelist() if n.endswith("followthrough.json")]
                if names:
                    out.append((os.path.basename(z), json.loads(f.read(names[0]))))
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            print(f"  skip {os.path.basename(z)}: {exc}")
    commits = subprocess.run(["git", "-C", REPO, "log", "--format=%h", "--", "app/followthrough.json"],
                             capture_output=True, text=True).stdout.split()
    for c in reversed(commits):
        blob = subprocess.run(["git", "-C", REPO, "show", f"{c}:app/followthrough.json"],
                              capture_output=True, text=True).stdout
        try:
            out.append((f"git {c}", json.loads(blob)))
        except ValueError:
            pass
    out.append(("live", F.load()))
    return out


def merge(stores: list) -> dict:
    rows = {}
    for _label, st in stores:
        for r in st.get("rows") or []:
            k = r.get("key")
            if k and (k not in rows or _answered(r) > _answered(rows[k])):
                rows[k] = r
    return rows


def gaps(stores: list, rows: dict, min_h: float = 2.0) -> list:
    """Every silence longer than `min_h` in the merged record, with its cause.

    Found by DENSITY, not by comparing `since` values: a row's ts is the
    event's time, and rows written just after a wipe carry times from just
    before it, which hid the holes from the first version of this. The ledger
    takes a median ~38 rows an hour, so two silent hours are not a quiet market.
    A silence that ends within minutes of a reset is the race; any other is
    the scanners not running (nothing recorded, so nothing lost)."""
    resets = sorted({float(st.get("since") or 0) for _l, st in stores if st.get("since")})[1:]
    ts = sorted(r["ts"] for r in rows.values())
    out = []
    for a, b in zip(ts, ts[1:], strict=False):
        if b - a <= min_h * 3600:
            continue
        race = any(a < s <= b + 900 for s in resets)
        out.append({"from": round(a, 3), "to": round(b, 3), "hours": round((b - a) / 3600, 1),
                    "cause": "lost" if race else "down",
                    "why": ("lost to a save race (two writers, one temp file); the rows around it were "
                            "restored from backups on 2026-10-01, this span could not be")
                           if race else "the scanners were not running; nothing was recorded, nothing lost"})
    return out


def score_old(rows: list, client) -> dict:
    """Score open rows from candles at their own time. Grouped per symbol."""
    ex = getattr(client, "exchange", client)
    by_sym = {}
    out = {"scored": 0, "unlisted": 0, "failed": 0}
    for r in rows:
        m = r.get("msym") or F.market_symbol(client, r.get("symbol"))
        if not m:
            for h in F.HORIZONS:
                r[f"r_{h:g}h_x"] = True
            r["done"] = r["unlisted"] = True
            out["unlisted"] += 1
            continue
        r["msym"] = m
        by_sym.setdefault(m, []).append(r)
    now = time.time()
    for sym, rs in by_sym.items():
        t0 = min(r["ts"] for r in rs) - (F.ROTATIONS * F.LAG_H + 1) * 3600
        t1 = min(max(r["ts"] for r in rs) + (F.MAX_H + 1) * 3600, now)
        bars, since = [], int(t0 * 1000)
        try:
            while since < t1 * 1000:
                k = ex.fetch_ohlcv(sym, F.TIMEFRAME, since=since, limit=1000)
                if not k:
                    break
                bars += [(int(b[0]) / 1000.0, float(b[4])) for b in k]
                nxt = int(k[-1][0]) + int(F.TF_SEC * 1000)
                if nxt <= since:
                    break
                since = nxt
                time.sleep(F.PACE_S)
        except Exception as exc:  # noqa: BLE001 — one symbol never stops the rest
            print(f"  {sym}: fetch failed: {str(exc)[:100]}")
            out["failed"] += len(rs)
            continue
        bars = sorted(dict(bars).items())
        for r in rs:
            if F._score_row(r, bars, now):
                r["done"] = True
            out["scored"] += 1
    return out


def main(write: bool) -> None:
    stores = sources()
    for label, st in stores:
        ts = [r["ts"] for r in st.get("rows") or []]
        print(f"  {label:22} since {time.strftime('%m-%d %H:%M', time.localtime(st.get('since') or 0))}"
              f"  rows {len(ts):5}")
    rows = merge(stores)
    live = {r["key"] for r in stores[-1][1]["rows"]}
    back = [r for k, r in rows.items() if k not in live]
    holes = gaps(stores, rows)
    first = min(float(st.get("since") or time.time()) for _l, st in stores)
    print(f"\nmerged {len(rows)} rows · {len(back)} not in the live file · since "
          f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(first))}")
    for g in holes:
        print(f"  gap {time.strftime('%m-%d %H:%M', time.localtime(g['from']))} → "
              f"{time.strftime('%m-%d %H:%M', time.localtime(g['to']))}  ({g['hours']} h, {g['cause']})")
    stale = [r for r in back if not r.get("done")]
    print(f"restored rows still open: {len(stale)}")
    if not write:
        print("\n(dry run — nothing written; --write to apply)")
        return
    if stale:
        import strategy3_exec as X
        print("scoring them from their own candles…", score_old(stale, X.client()))
    with F.locked():
        fresh = F.load()
        have = {r.get("key"): r for r in fresh["rows"]}
        added = 0
        for r in back:
            if r["key"] in have:
                if _answered(r) > _answered(have[r["key"]]):
                    have[r["key"]].update(r)
            else:
                fresh["rows"].append(r)
                added += 1
        fresh["rows"].sort(key=lambda r: r.get("ts") or 0)
        fresh["since"] = min(float(fresh.get("since") or time.time()), first)
        fresh["gaps"] = holes
        F.save(fresh)
    print(f"written: +{added} rows, since {time.strftime('%Y-%m-%d %H:%M', time.localtime(fresh['since']))}, "
          f"{len(holes)} gaps recorded")


if __name__ == "__main__":
    main("--write" in sys.argv)
