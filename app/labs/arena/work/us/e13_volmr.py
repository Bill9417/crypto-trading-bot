from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']
s200 = sma_m(200); s5 = sma_m(5); r2 = P['rsi2']
st = sorted(stocks(), key=lambda j: names[j])
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])
v20 = vol_m(20)
for tv in (0.12, 0.15):
    B = np.minimum(1, np.nan_to_num(tv / v20[:, spy]))
    ent = (C > s200) & (r2 < 10) & reg[:, None]
    for K in (5, 10):
        W = mr_sim_cap(st, K, ent, C > s5, 10, r2, 1 - B)
        W[:, spy] += np.minimum(B, 1 - np.abs(W).sum(1))
        evaluate(to_dict(names, T, W), f'vt{tv} + MR only in freed cash K{K}')
