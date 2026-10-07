from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']; M = P['M']
s200 = sma_m(200); s5 = sma_m(5); r2 = P['rsi2']
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])
st = sorted(stocks(), key=lambda j: names[j])
phigh = C > np.vstack([np.full(C.shape[1], np.nan), M['h'][:-1]])
cache = {}
def go(thr, K, exit_, tv, rvn, label_prefix='G'):
    key = (thr, K, exit_)
    if key not in cache:
        ent = (C > s200) & (r2 < thr) & reg[:, None]
        cache[key] = mr_sim(st, K, ent, C > s5 if exit_ == 's5' else phigh, 10, rank=r2)
    W = cache[key].copy()
    B = np.minimum(1, np.nan_to_num(tv / vol_m(rvn)[:, spy]))
    W[:, spy] += np.minimum(np.clip(1 - np.abs(W).sum(1), 0, 1), B)
    o = evaluate(to_dict(names, T, W), f'{label_prefix} thr{thr} K{K} {exit_} tv{tv} rv{rvn}', quiet=True)
    return o
rows = []
for exit_ in ('s5', 'phigh'):
    for thr in (5, 10, 15):
        for K in (5, 8, 10, 15):
            o = go(thr, K, exit_, 0.15, 20)
            rows.append((exit_, thr, K, o))
            print(f'{exit_:5} thr{thr:2} K{K:2}  Sh {o["sh"]:.2f} H1 {o["h1s"]:.2f} H2 {o["h2s"]:.2f}  CAGR {o["cagr"]:+.1f} MDD {o["mdd"]:.1f}', flush=True)
print('--- vt params at thr10 K10 s5')
for tv in (0.12, 0.15, 0.20):
    for rvn in (10, 20, 40):
        o = go(10, 10, 's5', tv, rvn)
        print(f'tv{tv} rv{rvn}  Sh {o["sh"]:.2f} H1 {o["h1s"]:.2f} H2 {o["h2s"]:.2f}  CAGR {o["cagr"]:+.1f} MDD {o["mdd"]:.1f}', flush=True)
