"""
🏟 Final scoring — the ONE look at the holdout (judge only).

    cd app/labs && ARENA_JUDGE=1 python -m arena.final arena/submissions/*_final.py

For every final submission: DESIGN and HOLDOUT (2024-01-01 → now) stats, the
rotation null on the holdout, the lookahead test across both periods, the
baselines on the same holdout, and how each final moves with 👑 (monthly
correlation) plus what a 50/50 blend with 👑 would have done — a new rule that
loses at different times from 👑 is worth more than its own Sharpe.
"""
import os
import sys
import time

import numpy as np

from . import baselines, data, engine, judge


def monthly(res, start):
    d, r = res["days"], res["ret"]
    out = {}
    for x, y in zip(d, r, strict=True):
        if x < start:
            continue
        k = time.strftime("%Y-%m", time.gmtime(x / 1000))
        out[k] = out.get(k, 1.0) * (1 + y)
    return {k: v - 1 for k, v in out.items()}


def blend(a, b, wa=0.5):
    """Daily 50/50 blend of two engine results on their common calendar."""
    da = dict(zip(a["days"].tolist(), a["ret"].tolist(), strict=True))
    db = dict(zip(b["days"].tolist(), b["ret"].tolist(), strict=True))
    days = sorted(set(da) | set(db))
    ret = np.array([wa * da.get(x, 0.0) + (1 - wa) * db.get(x, 0.0) for x in days])
    return {"days": np.array(days, dtype=np.int64), "ret": ret, "gross": np.ones(len(days)),
            "trades": [], "over_gross": 0}


def main(paths):
    assert data.judging(), "final scoring is the judge's: run with ARENA_JUDGE=1"
    D = data.load_all()
    crown = engine.run(baselines.crown(D), D)
    s9 = engine.run(baselines.s9(D), D)
    rows = []
    for p in paths:
        mod = judge.load(p)
        W = mod.weights(D)
        res = engine.run(W, D)
        de, ho = engine.stats(res, None, data.CUT), engine.stats(res, data.CUT, None)
        ho["null_p"] = judge.rotation_p(W, D, data.CUT, None, ho["sharpe"]) if ho.get("n_years") else None
        days = res["days"]
        dates = [int(days[int(q * (len(days) - 1))]) for q in (0.3, 0.6, 0.8, 0.9, 0.97)] if len(days) else []
        la = judge.lookahead(mod.weights, D, W, dates)
        mc, mx = monthly(crown, data.CUT), monthly(res, data.CUT)
        ks = sorted(set(mc) & set(mx))
        corr = float(np.corrcoef([mc[k] for k in ks], [mx[k] for k in ks])[0, 1]) if len(ks) > 3 else float("nan")
        bl = engine.stats(blend(crown, res), data.CUT, None)
        rows.append((getattr(mod, "NAME", os.path.basename(p)), de, ho, la, corr, bl, res["over_gross"]))
    print("\n════ HOLDOUT 2024-01-01 → now · the one look ════")
    for name, fn in baselines.ALL.items():
        print("  baseline " + engine.line(name, engine.stats(engine.run(fn(D), D), data.CUT, None)))
    for name, de, ho, la, corr, bl, og in rows:
        print(f"\n▶ {name}")
        print("  DESIGN  " + engine.line("", de))
        print("  HOLDOUT " + engine.line("", ho))
        print("          years " + " ".join(f"{y[2:]}:{v:+.0f}%" for y, v in ho.get("years", {}).items()))
        print(f"          rotation null p={ho.get('null_p')} · lookahead {'CLEAN' if not la else f'✗ {len(la)} changed'}"
              f" · over-gross days {og} · monthly corr with 👑 {corr:+.2f}")
        print("  50/50 with 👑, holdout " + engine.line("", bl))
    print("\n  👑 alone, holdout " + engine.line("", engine.stats(crown, data.CUT, None)))
    print("  S9 alone, holdout " + engine.line("", engine.stats(s9, data.CUT, None)))


if __name__ == "__main__":
    main(sys.argv[1:])
