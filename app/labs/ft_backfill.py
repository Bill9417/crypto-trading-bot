"""Seed followthrough.json from the alert history already on disk.

crowd_radar_state.json has stored (symbol, px, ts, state) for its last 200
alerts since the span ladder shipped, and nothing has ever read them back.
That is a free head start on the ledger — several hours of real alerts that
are already old enough to score.

Idempotent: note() dedupes on (kind, symbol, hour), so re-running adds only
what is new. Safe to run again whenever the radar's ring buffer has rolled
rows the ledger has not seen.

    python labs/ft_backfill.py [--settle]
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import crowd_radar as CR          # noqa: E402
import followthrough as FT        # noqa: E402


def main() -> None:
    rows = (json.load(open("crowd_radar_state.json", encoding="utf-8"))
            .get("recent") or [])
    store = FT.load()
    added = skipped = 0
    for r in sorted(rows, key=lambda x: x.get("ts") or 0):
        if not r.get("px") or not r.get("ts"):
            skipped += 1
            continue
        ok = FT.note("oi_radar", r["symbol"], r["px"],
                     -1 if r.get("state") in CR.BEARISH else 1,
                     ts=r["ts"],
                     meta={"state": r.get("state"), "oi_pct": r.get("oi_pct"),
                           "pctile": r.get("pctile"), "span_h": r.get("span_h"),
                           "tier": r.get("tier"), "backfilled": True},
                     store=store)
        added += 1 if ok else 0
        skipped += 0 if ok else 1
    FT.save(store)
    print(f"backfilled {added} rows ({skipped} duplicate or unusable) "
          f"from {len(rows)} radar records")

    if "--settle" in sys.argv:
        import strategy3_exec as X
        cl = X.client()
        # Loop: settle() caps itself per call so one pass leaves work behind.
        for i in range(40):
            res = FT.settle(client=cl)
            print(f"  pass {i+1}: settled {res['settled']} · checked "
                  f"{res['checked']} · pending {res['pending']} · "
                  f"errors {res['errors']}")
            if not res["checked"]:
                break
            time.sleep(0.2)
        print(json.dumps(FT.stats("oi_radar", hours=1), ensure_ascii=False))


if __name__ == "__main__":
    main()
