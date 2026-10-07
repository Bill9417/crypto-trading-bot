"""Shared helpers for the post-hoc verification of majors_final (judge mode)."""
import calendar
import importlib.util
import os
import sys

os.environ["ARENA_JUDGE"] = "1"
sys.path.insert(0, "/Users/wolfman/wolfscanner/app/labs")
import numpy as np  # noqa: E402

from arena import baselines, data, engine, ind  # noqa: E402

DAY = data.DAY
CUT = data.CUT


def ms(y, m, d):
    return calendar.timegm((y, m, d, 0, 0, 0)) * 1000


def load_sub(path="/Users/wolfman/wolfscanner/app/labs/arena/submissions/majors_final.py"):
    spec = importlib.util.spec_from_file_location("mf", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


D = data.load_all()
MF = load_sub()
KEYS = ("spot:BTC", "spot:ETH")
WIN = {"DESIGN": (None, CUT), "HOLDOUT": (CUT, None)}


def st(W, a=None, b=None, res=None):
    res = res or engine.run(W, D)
    return engine.stats(res, a, b)


def row(name, W=None, res=None, wins=("DESIGN", "HOLDOUT")):
    res = res or engine.run(W, D)
    out = [f"{name:40}"]
    for w in wins:
        a, b = WIN[w]
        s = engine.stats(res, a, b)
        out.append(f"{w[:3]} C{s['cagr']:+6.1f} M{s['mdd']:6.1f} S{s['sharpe']:5.2f} exp{s['exposure']:3.0f}%")
    print(" | ".join(out))
    return res


def shift(W, k=1):
    return {a: np.concatenate([np.zeros(k), np.asarray(w, float)[:-k]]) for a, w in W.items()}


def scale(W, f):
    return {a: f * np.asarray(w, float) for a, w in W.items()}


def merge(*Ws):
    out = {}
    for W in Ws:
        for k, w in W.items():
            out[k] = out.get(k, 0) + np.asarray(w, float)
    return out


def with_cost(mult, fn):
    old = dict(engine.COST)
    try:
        for k in engine.COST:
            engine.COST[k] = old[k] * mult
        return fn()
    finally:
        engine.COST.update(old)
