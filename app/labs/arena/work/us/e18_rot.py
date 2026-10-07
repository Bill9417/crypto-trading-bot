from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']; M = P['M']
s200 = sma_m(200); s5 = sma_m(5); r2 = P['rsi2']
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])
st = sorted(stocks(), key=lambda j: names[j])
phigh = C > np.vstack([np.full(C.shape[1], np.nan), M['h'][:-1]])
B = np.minimum(1, np.nan_to_num(0.15 / vol_m(20)[:, spy]))
Wv = np.zeros_like(C); Wv[:, spy] = B
print('vt only', rot_p(to_dict(names, T, Wv), n=40))
for exit_ in ('s5', 'phigh'):
    ent = (C > s200) & (r2 < 10) & reg[:, None]
    W = mr_sim(st, 10, ent, C > s5 if exit_ == 's5' else phigh, 10, rank=r2)
    print('MR alone', exit_, rot_p(to_dict(names, T, W), n=40))
    W[:, spy] += np.minimum(np.clip(1 - np.abs(W).sum(1), 0, 1), B)
    print('MR+vt', exit_, rot_p(to_dict(names, T, W), n=40))
