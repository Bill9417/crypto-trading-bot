"""
🏟 Arena judge — score a submission the same way every time.

    cd app/labs && python -m arena.judge arena/submissions/mine.py

DESIGN MODE (default): only the sealed data before 2024-01-01 exists. Prints
the submission's design-period stats beside the baselines, a LOOKAHEAD test
(the strategy re-run on data truncated at several dates must give the same
weight it gave on the full set — a rule that changes its past used the
future), and a ROTATION null (the same weights shifted in time; a timing
skill must beat its own shifted copies).

JUDGE MODE (ARENA_JUDGE=1, the judge only): the same, plus the HOLDOUT,
2024-01-01 → now, which no designer saw. Each final submission is scored on
it once.

A submission is a .py file with:
    NAME = "short name"
    def weights(D) -> {asset_key: np.array}   # see engine.py for the contract
"""
import importlib.util
import os
import sys

import numpy as np

from . import baselines, data, engine

RNG = np.random.default_rng(20261007)


def load(path):
    spec = importlib.util.spec_from_file_location(os.path.basename(path)[:-3], path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def truncate(D, T):
    out = {}
    for k, x in D.items():
        if k == "_funding":
            out[k] = {b: {d: r for d, r in per.items() if d <= T} for b, per in x.items()}
            continue
        n = int(np.searchsorted(x["t"], T, side="right"))
        if n:
            out[k] = {f: a[:n] for f, a in x.items()}
    return out


def lookahead(fn, D, W, dates):
    """Weights at T computed on data ending at T must equal the full run's."""
    bad = []
    for T in dates:
        Wt = fn(truncate(D, T))
        for k, wt in (Wt or {}).items():
            if k not in W or wt is None or len(wt) == 0:
                continue
            i = len(wt) - 1
            full = np.nan_to_num(np.asarray(W[k], dtype=float))
            if i < len(full) and abs(float(np.nan_to_num(wt[i])) - float(full[i])) > 1e-9:
                bad.append((k, int(D[k]["t"][i]), float(wt[i]), float(full[i])))
    return bad


def rotation_p(W, D, start, end, obs, n=100):
    """Share of time-shifted copies of the SAME weights with a Sharpe >= obs."""
    lens = [len(w) for w in W.values() if w is not None and len(w)]
    if not lens:
        return None
    m = min(lens)
    hits = 0
    for _ in range(n):
        k = int(RNG.integers(60, max(61, m - 60)))
        Wr = {a: np.roll(np.nan_to_num(np.asarray(w, dtype=float)), k) for a, w in W.items() if w is not None}
        s = engine.stats(engine.run(Wr, D), start, end)
        hits += s.get("sharpe", 0.0) >= obs
    return hits / n


def evaluate(path, nulls=True, show_baselines=True):
    mod = load(path)
    D = data.load_all()
    judge = data.judging()
    W = mod.weights(D)
    res = engine.run(W, D)
    windows = [("DESIGN", None, data.CUT)] + ([("HOLDOUT", data.CUT, None)] if judge else [])
    print(f"\n════ {getattr(mod, 'NAME', os.path.basename(path))} · {'JUDGE' if judge else 'design'} mode ════")
    if res["over_gross"]:
        print(f"  ⚠ {res['over_gross']} days above 1x gross were scaled down — fix the weights")
    out = {}
    for label, a, b in windows:
        s = engine.stats(res, a, b)
        out[label] = s
        print(f"  {label:8} " + engine.line("", s))
        yrs = " ".join(f"{y[2:]}:{v:+.0f}%" for y, v in s.get("years", {}).items())
        print(f"           years {yrs}")
        if nulls and s.get("n_years"):
            p = rotation_p(W, D, a, b, s["sharpe"])
            out[label]["null_p"] = p
            print(f"           rotation null p={p:.2f} (timing skill if small)")
    days = res["days"]
    if len(days):
        span = days[(days > days[0] + 400 * data.DAY)]
        dates = [int(span[int(q * (len(span) - 1))]) for q in (0.2, 0.45, 0.7, 0.95)] if len(span) else []
        bad = lookahead(mod.weights, D, W, dates)
        out["lookahead"] = len(bad)
        print(f"  lookahead test on {len(dates)} cut dates: " + ("CLEAN" if not bad else f"✗ {len(bad)} weights changed: {bad[:3]}"))
    if show_baselines:
        print("  baselines, same windows:")
        for name, fn in baselines.ALL.items():
            r = engine.run(fn(D), D)
            for label, a, b in windows:
                print(f"    {label:8} " + engine.line(name, engine.stats(r, a, b)))
    return out


if __name__ == "__main__":
    for p in sys.argv[1:]:
        evaluate(p)
