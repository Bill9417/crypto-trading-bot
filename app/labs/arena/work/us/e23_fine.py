from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']; M = P['M']
s200 = sma_m(200); r2 = P['rsi2']
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])
st = sorted(stocks(), key=lambda j: names[j])
def ann(j):
    c = C[:, j]; c = c[~np.isnan(c)]; return (c[-1] / c[0]) ** (252 / len(c)) - 1
rets = sorted([(ann(j), j) for j in st], reverse=True)
trim = sorted([j for r, j in rets[15:-15]], key=lambda j: names[j])
phigh = C > np.vstack([np.full(C.shape[1], np.nan), M['h'][:-1]])
for thr in (3, 5, 7, 10):
    ent = (C > s200) & (r2 < thr) & reg[:, None]
    Wf = mr_sim(st, 10, ent, phigh, 10, rank=r2)
    Wt = mr_sim(trim, 10, ent, phigh, 10, rank=r2)
    for rvn in (10, 20):
        B = np.minimum(1, np.nan_to_num(0.15 / vol_m(rvn)[:, spy]))
        row = []
        for nm, W0 in (('FULL', Wf), ('TRIM', Wt)):
            W = W0.copy(); W[:, spy] += np.minimum(np.clip(1 - np.abs(W).sum(1), 0, 1), B)
            o = evaluate(to_dict(names, T, W), f'{nm} phigh thr{thr} K10 tv.15 rv{rvn}', quiet=True)
            row.append(f"{nm} Sh {o['sh']:.2f} ({o['h1s']:.2f}/{o['h2s']:.2f}) CAGR {o['cagr']:+.1f} MDD {o['mdd']:.1f}")
        print(f'thr{thr:2} rv{rvn}', ' | '.join(row), flush=True)
