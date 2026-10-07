from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']; M = P['M']
s200 = sma_m(200); s5 = sma_m(5); r2 = P['rsi2']
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])
st = sorted(stocks(), key=lambda j: names[j])
phigh = C > np.vstack([np.full(C.shape[1], np.nan), M['h'][:-1]])
B = np.minimum(1, np.nan_to_num(0.15 / vol_m(20)[:, spy]))
ent = (C > s200) & (r2 < 10) & reg[:, None]
W = mr_sim(st, 10, ent, phigh, 10, rank=r2)
mr = np.abs(W).sum(1)
print('MR book mean', mr.mean().round(3), 'share days full', (mr > 0.99).mean().round(3), 'share days empty', (mr < 0.01).mean().round(3))
print('B mean', B.mean().round(3), 'B<1 share', (B < 0.999).mean().round(3))
W[:, spy] += np.minimum(np.clip(1 - mr, 0, 1), B)
o = evaluate(to_dict(names, T, W), 'cand phigh thr10 K10 tv.15 rv20', log=False)
sp = evaluate(baselines.hold(D(), 'us:SPY'), 'SPY', log=False)
s6 = evaluate(baselines.s6(D()), 'S6', log=False)
for y in o['years']:
    print(y, f"cand {o['years'][y]:+6.1f}  SPY {sp['years'][y]:+6.1f}  S6 {s6['years'][y]:+6.1f}")
