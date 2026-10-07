from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']; O = P['M']['o']
s200 = sma_m(200); r2 = P['rsi2']
Tn = len(T)
for sym in ('SPY', 'QQQ', 'IWM', 'DIA'):
    j = names.index('us:' + sym)
    for N in (1, 3, 5):
        fwd = np.full(Tn, np.nan); fwd[:Tn - N - 1] = O[N + 1:, j] / O[1:Tn - N, j] - 1
        out = []
        for half, sel in (('H1', T < HB), ('H2', T >= HB)):
            sel = sel & ~np.isnan(fwd)
            allm = fwd[sel].mean()
            parts = [f'{half} all {allm*100:+.3f}']
            for nm, cond in (('r2<10&up', (r2[:, j] < 10) & (C[:, j] > s200[:, j])), ('r2<10&dn', (r2[:, j] < 10) & (C[:, j] <= s200[:, j])),
                             ('r2>90&up', (r2[:, j] > 90) & (C[:, j] > s200[:, j]))):
                m = sel & cond
                parts.append(f'{nm} n={m.sum():3d} {fwd[m].mean()*100:+.3f}')
            out.append(' '.join(parts))
        print(f'{sym} N={N}: ' + ' || '.join(out))
