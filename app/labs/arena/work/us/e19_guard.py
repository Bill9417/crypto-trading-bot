from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']; M = P['M']
s200 = sma_m(200); s5 = sma_m(5); r2 = P['rsi2']
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])
st = sorted(stocks(), key=lambda j: names[j])
phigh = C > np.vstack([np.full(C.shape[1], np.nan), M['h'][:-1]])
v = vol_m(20)[:, spy]
B = np.minimum(1, np.nan_to_num(0.15 / v))
def fin(W, label):
    W = W.copy(); W[:, spy] += np.minimum(np.clip(1 - np.abs(W).sum(1), 0, 1), B)
    return evaluate(to_dict(names, T, W), label)
for exit_ in ('s5', 'phigh'):
    ex = C > s5 if exit_ == 's5' else phigh
    ent = (C > s200) & (r2 < 10) & reg[:, None]
    fin(mr_sim(st, 10, ent, ex | ~reg[:, None], 10, rank=r2), f'MR+vt {exit_} exit-on-regime-off')
    for vmax in (0.20, 0.25):
        fin(mr_sim(st, 10, ent & (v < vmax)[:, None], ex, 10, rank=r2), f'MR+vt {exit_} entries only spy vol<{vmax}')
