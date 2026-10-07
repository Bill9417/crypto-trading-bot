from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']
s200 = sma_m(200); s5 = sma_m(5); r2 = P['rsi2']
st = sorted(stocks(), key=lambda j: names[j])
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])
v20 = vol_m(20)
Tn, N = C.shape
def run(K=10, tv=0.15, mode='i', thr=10, label=''):
    B = np.minimum(1, np.nan_to_num(tv / v20[:, spy]))
    ent = (C > s200) & (r2 < thr) & reg[:, None]
    size = None
    if mode == 'iii':
        size = np.repeat(B[:, None] / K, N, axis=1)
    if mode == 'iv':
        size = np.minimum(1.0 / K, np.nan_to_num(tv / v20) / K)
    W = mr_sim(st, K, ent, C > s5, 10, rank=r2, size=size)
    mr = np.abs(W).sum(1)
    if mode in ('i', 'iv'):
        core = np.minimum(np.clip(1 - mr, 0, 1), B)
    else:
        core = np.clip(B - mr, 0, 1)
    W[:, spy] += core
    return evaluate(to_dict(names, T, W), f'MRstk K{K} tv{tv} budget-{mode} thr{thr} {label}')
for mode in ('i', 'ii', 'iii', 'iv'):
    for K in (5, 10):
        run(K, 0.15, mode)
