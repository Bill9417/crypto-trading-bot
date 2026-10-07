from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']; O = P['M']['o']
s200 = sma_m(200); r2 = P['rsi2']
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])
st = stocks()
Tn = len(T)
N = 4
fwd = np.full_like(C, np.nan); fwd[:Tn - N - 1] = O[N + 1:] / O[1:Tn - N] - 1
ex = fwd - fwd[:, spy:spy + 1]
r3 = C / np.vstack([np.full((3, C.shape[1]), np.nan), C[:-3]]) - 1
rel3 = r3 - r3[:, spy:spy + 1]
v20 = vol_m(20)
z3 = rel3 / (v20 * np.sqrt(3 / 252))
base = (C > s200) & reg[:, None]
def show(name, cond):
    row = []
    for half, sel in (('H1', T < HB), ('H2', T >= HB)):
        m = cond[:, st] & sel[:, None] & ~np.isnan(ex[:, st])
        mb = base[:, st] & sel[:, None] & ~np.isnan(ex[:, st])
        x = ex[:, st][m]; xb = ex[:, st][mb]
        # cluster-robust-ish: average per day first
        dm = np.array([np.nanmean(np.where(m[i], ex[i, st], np.nan)) for i in np.where(m.any(1))[0]])
        row.append(f'{half} n={len(x):5d} days={len(dm):4d} ex {x.mean()*100:+.3f}% (base {xb.mean()*100:+.3f}) dayT={dm.mean()/dm.std()*np.sqrt(len(dm)):.1f}')
    print(f'{name:28}', ' | '.join(row))
for thr in (5, 10, 20, 30):
    show(f'rsi2<{thr}', base & (r2 < thr))
for z in (-1.0, -1.5, -2.0, -2.5):
    show(f'rel3 z<{z}', base & (z3 < z))
for thr in (10,):
    spr = P['rsi2'][:, spy:spy + 1]
    show(f'rsi2<{thr} & spy r2>50', base & (r2 < thr) & (spr > 50))
    show(f'rsi2<{thr} & spy r2<=50', base & (r2 < thr) & (spr <= 50))
    show(f'rsi2<{thr} & z<-1.5', base & (r2 < thr) & (z3 < -1.5))
