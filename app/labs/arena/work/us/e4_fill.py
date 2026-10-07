from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']
s200 = sma_m(200); s5 = sma_m(5); r2 = P['rsi2']
allu = sorted(range(len(names)), key=lambda j: names[j])
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])
ex = C > s5
v20 = vol_m(20)[:, spy]
def fill(W, mode):
    W = W.copy()
    free = np.clip(1 - np.abs(W).sum(1), 0, 1)
    if mode == 'spy':
        f = free
    elif mode == 'spy_reg':
        f = free * reg
    elif mode.startswith('spy_vt'):
        tv = float(mode[6:])
        f = np.minimum(free, np.nan_to_num(tv / v20))
    W[:, spy] += f
    return W
for regime in (False, True):
    for thr in (10,):
        ent = (C > s200) & (r2 < thr)
        if regime: ent &= reg[:, None]
        W = mr_sim(allu, 10, ent, ex, 10, rank=r2)
        for mode in ('spy', 'spy_reg', 'spy_vt0.15', 'spy_vt0.2'):
            evaluate(to_dict(names, T, fill(W, mode)), f'MR rank r2 reg={regime} + fill {mode}')
