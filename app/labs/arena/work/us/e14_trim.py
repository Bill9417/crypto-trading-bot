from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']; M = P['M']
s200 = sma_m(200); s5 = sma_m(5); r2 = P['rsi2']
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])
v20 = vol_m(20)
st = sorted(stocks(), key=lambda j: names[j])
def ann(j):
    c = C[:, j]; c = c[~np.isnan(c)]; return (c[-1] / c[0]) ** (252 / len(c)) - 1
rets = sorted([(ann(j), j) for j in st], reverse=True)
trim = sorted([j for r, j in rets[15:-15]], key=lambda j: names[j])
phigh = C > np.vstack([np.full(C.shape[1], np.nan), M['h'][:-1]])
def go(label, thr=10, K=10, exit_='s5', rank='r2', tv=0.15, mh=10):
    B = np.minimum(1, np.nan_to_num(tv / v20[:, spy]))
    ent = (C > s200) & (r2 < thr) & reg[:, None]
    ex = {'s5': C > s5, 'phigh': phigh, 'r50': r2 > 50}[exit_]
    rk = {'r2': r2, 'depth': C / s5, 'name': None}[rank]
    out = []
    for uname, u in (('FULL', st), ('TRIM', trim)):
        W = mr_sim(u, K, ent, ex, mh, rank=rk)
        W[:, spy] += np.minimum(np.clip(1 - np.abs(W).sum(1), 0, 1), B)
        o = evaluate(to_dict(names, T, W), f'{uname} {label}', quiet=True)
        out.append(f"{uname} {o['sh']:.2f} ({o['h1s']:.2f}/{o['h2s']:.2f}) {o['cagr']:+.1f}% {o['mdd']:.0f}")
    print(f'{label:30}', ' | '.join(out), flush=True)
go('base thr10 K10 s5 r2')
for thr in (5, 20): go(f'thr{thr}', thr=thr)
for K in (5, 20): go(f'K{K}', K=K)
for e in ('phigh', 'r50'): go(f'exit {e}', exit_=e)
for r in ('depth', 'name'): go(f'rank {r}', rank=r)
