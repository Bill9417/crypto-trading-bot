"""verify_multi helpers — post-hoc verification (judge mode)."""
import importlib.util
import os
import sys
import time

import numpy as np

sys.path.insert(0, "/Users/wolfman/wolfscanner/app/labs")
os.environ["ARENA_JUDGE"] = "1"
from arena import baselines, data, engine, ind  # noqa: E402

CUT = data.CUT
DAY = data.DAY
_D = None


def D():
    global _D
    if _D is None:
        _D = data.load_all()
    return _D


def load(path="/Users/wolfman/wolfscanner/app/labs/arena/submissions/multi_final.py"):
    spec = importlib.util.spec_from_file_location("mf_" + str(time.time_ns()), path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def run(W, cost_mult=1.0):
    old = dict(engine.COST)
    try:
        for k in engine.COST:
            engine.COST[k] = old[k] * cost_mult
        return engine.run(W, D())
    finally:
        engine.COST.update(old)


def st(res, a=None, b=None):
    return engine.stats(res, a, b)


def row(name, res):
    de, ho = st(res, None, CUT), st(res, CUT, None)
    def f(s):
        return f"{s['cagr']:+6.1f}% {s['mdd']:6.1f}% S{s['sharpe']:5.2f} ex{s['exposure']:3.0f}%"
    return f"{name:46} DESIGN {f(de)} | HOLDOUT {f(ho)}"


def shift(W, k=1):
    """execute k bars later (per asset's own bars)."""
    out = {}
    for a, w in W.items():
        w = np.nan_to_num(np.asarray(w, float))
        s = np.zeros_like(w)
        s[k:] = w[:-k]
        out[a] = s
    return out


def scale(W, x):
    return {a: x * np.asarray(w, float) for a, w in W.items()}


def merge(*Ws):
    out = {}
    for W in Ws:
        for a, w in W.items():
            out[a] = out.get(a, 0) + np.asarray(w, float)
    return out


def sub(W, keys):
    return {a: w for a, w in W.items() if a in keys}


def mean_w(W, key, a=None, b=None):
    t = D()[key]["t"]
    sel = np.ones(len(t), bool)
    if a is not None:
        sel &= t >= a
    if b is not None:
        sel &= t < b
    return float(np.nan_to_num(np.asarray(W[key], float))[sel].mean())
