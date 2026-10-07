from h import *
import calendar
P = pre(); C = P['C']; names = P['names']; T = P['T']; M = P['M']
s200 = sma_m(200); s5 = sma_m(5); r2 = P['rsi2']
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])
st = sorted(stocks(), key=lambda j: names[j])
phigh = C > np.vstack([np.full(C.shape[1], np.nan), M['h'][:-1]])
ms = lambda y, m: calendar.timegm((y, m, 1, 0, 0, 0)) * 1000
Q = [(None, ms(2014, 11)), (ms(2014, 11), ms(2017, 11)), (ms(2017, 11), ms(2020, 11)), (ms(2020, 11), CUT)]
def qs(W):
    res = engine.run(W, D())
    return [engine.stats(res, a, b)['sharpe'] for a, b in Q]
print('SPY      ', np.round(qs(baselines.hold(D(), 'us:SPY')), 2))
B = np.minimum(1, np.nan_to_num(0.15 / vol_m(20)[:, spy]))
Wv = np.zeros_like(C); Wv[:, spy] = B
print('vt only  ', np.round(qs(to_dict(names, T, Wv)), 2))
for exit_ in ('s5', 'phigh'):
    for thr in (5, 10, 15):
        for K in (8, 10, 12):
            ent = (C > s200) & (r2 < thr) & reg[:, None]
            W = mr_sim(st, K, ent, C > s5 if exit_ == 's5' else phigh, 10, rank=r2)
            W[:, spy] += np.minimum(np.clip(1 - np.abs(W).sum(1), 0, 1), B)
            Wd = to_dict(names, T, W)
            q = qs(Wd)
            with open(LOG, 'a') as f: f.write(f'quarters {exit_} thr{thr} K{K} {np.round(q,2)}\n')
            print(f'{exit_:5} thr{thr:2} K{K:2}', np.round(q, 2), 'min', round(min(q), 2))
