"""Scratch harness for the US family (design data only)."""
import os, sys, time, json
sys.path.insert(0, '/Users/wolfman/wolfscanner/app/labs')
import numpy as np
from arena import data, engine, ind, baselines

DAY = data.DAY
CUT = data.CUT
HB = 1509494400000          # 2017-11-01 00:00 UTC — the half boundary
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'variants.log')

_D = None
def D():
    global _D
    if _D is None:
        _D = data.load_all()
    return _D

def mat():
    """Aligned matrices on the SPY calendar: names, T, O,H,L,C,V (NaN before listing)."""
    d = D()
    names = sorted(k for k in d if k.startswith('us:'))
    T = d['us:SPY']['t']
    pos = {int(t): i for i, t in enumerate(T)}
    out = {f: np.full((len(T), len(names)), np.nan) for f in 'ohlcv'}
    for j, k in enumerate(names):
        idx = np.array([pos[int(t)] for t in d[k]['t']])
        for f in 'ohlcv':
            out[f][idx, j] = d[k][f]
    return names, T, out

def to_dict(names, T, Wm):
    """matrix on SPY calendar -> engine dict (each asset's own bars)."""
    d = D()
    pos = {int(t): i for i, t in enumerate(T)}
    W = {}
    for j, k in enumerate(names):
        w = Wm[:, j]
        if not np.any(w != 0):
            continue
        idx = np.array([pos[int(t)] for t in d[k]['t']])
        W[k] = np.nan_to_num(w[idx])
    return W

def evaluate(W, label=None, log=True, quiet=False):
    d = D()
    res = engine.run(W, d)
    full = engine.stats(res, None, CUT)
    h1 = engine.stats(res, None, HB)
    h2 = engine.stats(res, HB, CUT)
    out = dict(cagr=full['cagr'], mdd=full['mdd'], sh=full['sharpe'], h1c=h1['cagr'], h1s=h1['sharpe'], h1m=h1['mdd'],
               h2c=h2['cagr'], h2s=h2['sharpe'], h2m=h2['mdd'], exp=full.get('exposure', 0), n=full.get('n', 0),
               over=res['over_gross'], years=full.get('years', {}))
    if label is not None:
        s = (f"{label:44} CAGR {out['cagr']:+6.1f} MDD {out['mdd']:6.1f} Sh {out['sh']:.2f} | H1 {out['h1c']:+5.1f}/{out['h1s']:.2f}/{out['h1m']:5.1f}"
             f" | H2 {out['h2c']:+5.1f}/{out['h2s']:.2f}/{out['h2m']:5.1f} | exp {out['exp']:3.0f}% n={out['n']}" + (f" OVER{out['over']}" if out['over'] else ''))
        if not quiet:
            print(s, flush=True)
        if log:
            with open(LOG, 'a') as f:
                f.write(time.strftime('%H:%M:%S ') + s + '\n')
    out['res'] = res
    return out

# ---------------------------------------------------------------- MR simulator
import pandas as pd
_PRE = None
def pre():
    global _PRE
    if _PRE is None:
        names, T, M = mat()
        C = M['c']
        P = dict(names=names, T=T, M=M, C=C)
        P['rsi2'] = np.column_stack([np.where(np.isnan(C[:, j]), np.nan, _rsi_nan(C[:, j], 2)) for j in range(C.shape[1])])
        P['sma'] = {}
        P['lr'] = np.vstack([np.full(C.shape[1], np.nan), np.diff(np.log(C), axis=0)])
        _PRE = P
    return _PRE

def _rsi_nan(c, n):
    out = np.full(len(c), np.nan)
    ok = ~np.isnan(c)
    if ok.sum() < 3:
        return out
    i0 = np.argmax(ok)
    out[i0:] = ind.rsi(c[i0:], n)
    return out

def sma_m(n):
    P = pre()
    if n not in P['sma']:
        P['sma'][n] = pd.DataFrame(P['C']).rolling(n).mean().values
    return P['sma'][n]

def rsi_m(n):
    P = pre()
    key = f'rsi{n}'
    if key not in P:
        C = P['C']
        P[key] = np.column_stack([_rsi_nan(C[:, j], n) for j in range(C.shape[1])])
    return P[key]

def vol_m(n):
    P = pre()
    key = f'vol{n}'
    if key not in P:
        P[key] = pd.DataFrame(P['lr']).rolling(n).std().values * np.sqrt(252)
    return P[key]

def idx(syms):
    names = pre()['names']
    return np.array([names.index('us:' + s) for s in syms])

ETF_EQ = ['SPY', 'QQQ', 'IWM', 'DIA', 'XLF', 'XLE', 'XLK', 'XLV', 'XLI', 'XLP', 'XLU', 'XLY', 'XLB', 'XLRE', 'SMH', 'SOXX', 'ARKK', 'EFA', 'EEM', 'VNQ']
ETF_ALL = ETF_EQ + ['GLD', 'TLT', 'IEF', 'SHY', 'DBC', 'SLV', 'UUP']
def stocks():
    names = pre()['names']
    etf = set('us:' + s for s in ETF_ALL)
    return np.array([j for j, k in enumerate(names) if k not in etf])

def mr_sim(univ, slots=10, entry=None, exit_fn=None, max_hold=10, rank=None, minbars=210, size=None):
    """Generic S6-style slot machine on the aligned matrix.
    entry: bool matrix (T,N) — signal at close i.  exit_fn: bool matrix — exit at close i.
    rank: score matrix, lower = taken first (None = by name like S6).  size: per-slot weight matrix (None=1/slots)."""
    P = pre(); C = P['C']; Tn, N = C.shape
    W = np.zeros((Tn, N))
    held = {}
    univ = list(univ)
    for i in range(Tn):
        for j in list(held):
            if np.isnan(C[i, j]):
                continue
            held[j][0] += 1
            if exit_fn[i, j] or held[j][0] >= max_hold:
                del held[j]
            else:
                W[i, j] = held[j][1]
        if len(held) >= slots:
            continue
        cand = [j for j in univ if j not in held and i >= minbars and entry[i, j] and not np.isnan(C[i - minbars, j])]
        if not cand:
            continue
        if rank is not None:
            cand.sort(key=lambda j: rank[i, j])
        for j in cand:
            if len(held) >= slots:
                break
            wt = 1.0 / slots if size is None else size[i, j]
            held[j] = [0, wt]
            W[i, j] = wt
    return W

def mr_sim_cap(univ, slots, entry, exit_fn, max_hold, rank, cap, minbars=210):
    """Like mr_sim, but a new entry only if the MR book stays <= cap[i] (cap in capital units)."""
    P = pre(); C = P['C']; Tn, N = C.shape
    W = np.zeros((Tn, N)); held = {}; univ = list(univ)
    for i in range(Tn):
        for j in list(held):
            if np.isnan(C[i, j]):
                continue
            held[j][0] += 1
            if exit_fn[i, j] or held[j][0] >= max_hold:
                del held[j]
            else:
                W[i, j] = held[j][1]
        book = sum(v[1] for v in held.values())
        if len(held) >= slots or book + 1.0 / slots > cap[i] + 1e-12:
            continue
        cand = [j for j in univ if j not in held and i >= minbars and entry[i, j] and not np.isnan(C[i - minbars, j])]
        if rank is not None:
            cand.sort(key=lambda j: rank[i, j])
        for j in cand:
            if len(held) >= slots or book + 1.0 / slots > cap[i] + 1e-12:
                break
            held[j] = [0, 1.0 / slots]; book += 1.0 / slots
            W[i, j] = 1.0 / slots
    return W

def rot_p(W, n=60, seed=1, start=None, end=CUT):
    d = D(); rng = np.random.default_rng(seed)
    obs = engine.stats(engine.run(W, d), start, end)['sharpe']
    m = min(len(w) for w in W.values())
    sh = []
    for _ in range(n):
        k = int(rng.integers(60, max(61, m - 60)))
        Wr = {a: np.roll(np.asarray(w, float), k) for a, w in W.items()}
        sh.append(engine.stats(engine.run(Wr, d), start, end)['sharpe'])
    sh = np.array(sh)
    return obs, float((sh >= obs).mean()), float(np.median(sh))
