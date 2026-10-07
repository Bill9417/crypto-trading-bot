"""Ladder S6 -> FINAL one design choice at a time (dips book + the same vt-SPY core).
Which choice carries the design edge, and which carries 2026?"""
import numpy as np
from common import CUT, data, engine, fmt
from arena import ind
import importlib.util, os  # noqa: E401

spec = importlib.util.spec_from_file_location("usf", os.path.join(os.path.dirname(__file__), "../../submissions/us_final.py"))
usf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(usf)

D = data.load_all()
Y26 = 1767225600000


def book(D, universe="stocks", rsi_max=5.0, exit_="phigh", rank="rsi", regime=True, core=True,
         slots=10, max_hold=10):
    alln = sorted(k for k in D if k.startswith("us:"))
    names = [k for k in alln if k[3:] not in usf.ETFS] if universe == "stocks" else alln
    spy = D["us:SPY"]
    days = sorted({int(t) for k in names + ["us:SPY"] for t in D[k]["t"]})
    W = {k: np.zeros(len(D[k]["t"])) for k in set(names) | {"us:SPY"}}
    pre = {}
    for k in names:
        c = np.asarray(D[k]["c"], float)
        h = np.asarray(D[k]["h"], float)
        ph = np.full(len(c), np.nan)
        ph[1:] = h[:-1]
        pre[k] = {"c": c, "ph": ph, "s5": ind.sma(c, 5), "s200": ind.sma(c, 200), "r": ind.rsi(c, 2),
                  "pos": {int(t): i for i, t in enumerate(D[k]["t"])}}
    sc = np.asarray(spy["c"], float)
    ss = ind.sma(sc, 200)
    rv = usf._rv(sc, 20)
    sp = {int(t): i for i, t in enumerate(spy["t"])}
    held = {}
    dipw = {}
    for d in days:
        for k in list(held):
            i = pre[k]["pos"].get(d)
            if i is None:
                continue
            held[k] += 1
            p = pre[k]
            ex = p["c"][i] > (p["ph"][i] if exit_ == "phigh" else p["s5"][i])
            if ex or held[k] >= max_hold:
                del held[k]
            else:
                dipw[(k, i)] = 1.0 / slots
        si = sp.get(d)
        reg = (si is not None and sc[si] > ss[si]) if regime else True
        if reg and len(held) < slots:
            cand = []
            for k in names:
                if k in held:
                    continue
                i = pre[k]["pos"].get(d)
                if i is None or i < 210:
                    continue
                p = pre[k]
                if p["c"][i] > p["s200"][i] and p["r"][i] < rsi_max:
                    cand.append(((p["r"][i] if rank == "rsi" else 0.0), k, i))
            cand.sort()
            for _r, k, i in cand:
                if len(held) >= slots:
                    break
                held[k] = 0
                dipw[(k, i)] = 1.0 / slots
        if core and si is not None:
            free = max(0.0, 1.0 - len(held) / slots)
            v = rv[si]
            tgt = 0.0 if not np.isfinite(v) else min(1.0, 0.15 / v)
            W["us:SPY"][si] += min(free, tgt)
    for (k, i), w in dipw.items():
        W[k][i] += w
    return W


steps = [
    ("S6 (all us:, RSI<10, SMA5 exit, by name, no regime)", dict(universe="all", rsi_max=10, exit_="sma5", rank="name", regime=False)),
    (" +stocks only", dict(universe="stocks", rsi_max=10, exit_="sma5", rank="name", regime=False)),
    (" +prior-high exit", dict(universe="stocks", rsi_max=10, exit_="phigh", rank="name", regime=False)),
    (" +rank by RSI", dict(universe="stocks", rsi_max=10, exit_="phigh", rank="rsi", regime=False)),
    (" +SPY regime", dict(universe="stocks", rsi_max=10, exit_="phigh", rank="rsi", regime=True)),
    (" +RSI<5  (= FINAL)", dict(universe="stocks", rsi_max=5, exit_="phigh", rank="rsi", regime=True)),
    ("FINAL but SMA5 exit", dict(exit_="sma5")),
    ("FINAL but rank by name", dict(rank="name")),
    ("FINAL but no regime", dict(regime=False)),
    ("FINAL but all us: incl ETFs", dict(universe="all")),
]
ref = usf.weights(D)
chk = book(D)
diff = max(float(np.abs(ref[k] - chk[k]).max()) for k in ref)
print(f"ladder reproduces FINAL: max |dw| = {diff:.2e}")
wins = [("DESIGN", None, CUT), ("H 24-25", CUT, Y26), ("H 2026", Y26, None), ("HOLDOUT", CUT, None)]
for lab, kw in steps:
    for core in (True, False):
        res = engine.run(book(D, core=core, **kw), D)
        tag = "with vt core" if core else "dips only   "
        print(f"{lab:52} {tag} " + " | ".join(f"{w} Sh {engine.stats(res, a, b)['sharpe']:5.2f} CAGR {engine.stats(res, a, b)['cagr']:+5.1f}" for w, a, b in wins))
