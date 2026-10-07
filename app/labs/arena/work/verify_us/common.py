"""Shared helpers for the adversarial verification of us_final (judge mode, post-hoc)."""
import contextlib
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
from arena import baselines, data, engine, judge  # noqa: E402

SUB = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                   "submissions", "us_final.py")
CUT = data.CUT
WIN = {"DESIGN": (None, CUT), "HOLDOUT": (CUT, None)}


def load_sub(**params):
    mod = judge.load(SUB)
    for k, v in params.items():
        assert hasattr(mod, k), k
        setattr(mod, k, v)
    return mod


@contextlib.contextmanager
def cost_mult(m):
    old = dict(engine.COST)
    for k in engine.COST:
        engine.COST[k] = old[k] * m
    try:
        yield
    finally:
        engine.COST.clear()
        engine.COST.update(old)


def delay(W, n=1):
    out = {}
    for k, w in W.items():
        w = np.nan_to_num(np.asarray(w, dtype=float))
        out[k] = np.concatenate([np.zeros(n), w[:-n]]) if len(w) > n else np.zeros(len(w))
    return out


def scale(W, a):
    return {k: a * np.asarray(w, dtype=float) for k, w in W.items()}


def merge(*Ws):
    out = {}
    for W in Ws:
        for k, w in W.items():
            w = np.nan_to_num(np.asarray(w, dtype=float))
            out[k] = out[k] + w if k in out else w.copy()
    return out


def st(W, D, win):
    a, b = WIN[win]
    return engine.stats(engine.run(W, D), a, b)


def fmt(s):
    if not s.get("n_years"):
        return "(no data)"
    return (f"CAGR {s['cagr']:+6.1f}%  MDD {s['mdd']:6.1f}%  Sh {s['sharpe']:5.2f}  "
            f"exp {s['exposure']:3.0f}%")


def daily(res, a, b):
    d, r = res["days"], res["ret"]
    sel = np.ones(len(d), bool)
    if a is not None:
        sel &= d >= a
    if b is not None:
        sel &= d < b
    return d[sel], r[sel]


def years(s):
    return " ".join(f"{y[2:]}:{v:+.0f}" for y, v in s.get("years", {}).items())
