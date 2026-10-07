# signal-level edge: return from next open to open after N bars, minus SPY same window
from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']; O = P['M']['o']
s200 = sma_m(200); r2 = P['rsi2']
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])
st = stocks(); etf = idx(ETF_EQ); oth = idx(['GLD','TLT','IEF','DBC','SLV','UUP'])
Tn = len(T)
for N in (3, 5):
    fwd = np.full_like(C, np.nan)
    fwd[:Tn - N - 1] = O[N + 1:] / O[1:Tn - N] - 1
    fs = fwd[:, spy:spy + 1]
    for uname, u in (('stocks', st), ('etf-eq', etf), ('other', oth)):
        for half, sel in (('H1', T < HB), ('H2', T >= HB)):
            for cond_name, cond in (('r2<10 >s200 reg', (C > s200) & (r2 < 10) & reg[:, None]),
                                    ('r2<10 >s200 noreg', (C > s200) & (r2 < 10) & ~reg[:, None]),
                                    ('r2<10 <s200', (C < s200) & (r2 < 10)),
                                    ('all days', ~np.isnan(C))):
                m = cond[:, u] & sel[:, None] & ~np.isnan(fwd[:, u])
                x = fwd[:, u][m]; xs = (fwd[:, u] - fs)[m]
                if len(x) < 20: continue
                print(f'N={N} {uname:7} {half} {cond_name:20} n={len(x):6d} mean {x.mean()*100:+.3f}% excess {xs.mean()*100:+.3f}% t={xs.mean()/xs.std()*np.sqrt(len(x)):.1f}')
