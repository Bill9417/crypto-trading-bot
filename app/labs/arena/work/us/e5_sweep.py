from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']; M = P['M']
s200 = sma_m(200); s5 = sma_m(5); r2 = P['rsi2']
allu = sorted(range(len(names)), key=lambda j: names[j])
st = list(stocks()); etf = list(idx(ETF_EQ))
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])
v20 = vol_m(20)
def fill(W, tv=0.15):
    W = W.copy()
    free = np.clip(1 - np.abs(W).sum(1), 0, 1)
    W[:, spy] += np.minimum(free, np.nan_to_num(tv / v20[:, spy]))
    return W
def go(label, univ=allu, slots=10, thr=10, rank='r2', mh=10, exit_='s5', regime=True, tv=0.15):
    ent = (C > s200) & (r2 < thr)
    if regime: ent &= reg[:, None]
    ex = {'s5': C > s5, 'r50': r2 > 50, 'r70': r2 > 70, 'phigh': C > np.vstack([np.full(C.shape[1], np.nan), M['h'][:-1]]),
          's10': C > sma_m(10), 's3': C > sma_m(3)}[exit_]
    rk = {'r2': r2, 'name': None, 'lowvol': v20, 'highvol': -v20, 'depth': C / s5}[rank]
    W = mr_sim(univ, slots, ent, ex, mh, rank=rk)
    return evaluate(to_dict(names, T, fill(W, tv)), f'MR+vt {label}')
go('base thr10 s10 r2 s5 mh10')
for thr in (5, 15, 20): go(f'thr {thr}', thr=thr)
for sl in (5, 8, 15, 20): go(f'slots {sl}', slots=sl)
for rk in ('name', 'lowvol', 'highvol', 'depth'): go(f'rank {rk}', rank=rk)
for e in ('r50', 'r70', 'phigh', 's10', 's3'): go(f'exit {e}', exit_=e)
for mh in (5, 7, 15, 20): go(f'maxhold {mh}', mh=mh)
go('univ stocks', univ=st); go('univ etf-eq', univ=etf)
