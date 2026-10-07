from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']; O = P['M']['o']
s200 = sma_m(200); r2 = P['rsi2']
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])
st = stocks(); Tn = len(T)
v20 = vol_m(20)[:, spy]
N = 4
fwd = np.full_like(C, np.nan); fwd[:Tn - N - 1] = O[N + 1:] / O[1:Tn - N] - 1
ex = fwd - fwd[:, spy:spy + 1]
sig = (C > s200) & (r2 < 10) & reg[:, None]
for lo, hi in ((0, .10), (.10, .15), (.15, .20), (.20, .30), (.30, 2)):
    vb = (v20 >= lo) & (v20 < hi)
    row = []
    for half, sel in (('H1', T < HB), ('H2', T >= HB)):
        m = sig[:, st] & (sel & vb)[:, None] & ~np.isnan(fwd[:, st])
        days = np.where(m.any(1))[0]
        dm = np.array([np.nanmean(np.where(m[i], fwd[i, st], np.nan)) for i in days])
        dx = np.array([np.nanmean(np.where(m[i], ex[i, st], np.nan)) for i in days])
        spyf = fwd[(sel & vb & ~np.isnan(fwd[:, spy])), spy].mean()
        row.append(f'{half} days={len(days):4d} abs {dm.mean()*100:+.3f} rel {dx.mean()*100:+.3f} (spy all-days in bucket {spyf*100:+.3f})')
    print(f'spy vol {lo:.2f}-{hi:.2f}:', ' | '.join(row))
