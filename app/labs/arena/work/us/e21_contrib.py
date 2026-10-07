from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']; M = P['M']; O = M['o']
s200 = sma_m(200); r2 = P['rsi2']
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])
st = sorted(stocks(), key=lambda j: names[j])
phigh = C > np.vstack([np.full(C.shape[1], np.nan), M['h'][:-1]])
ent = (C > s200) & (r2 < 10) & reg[:, None]
W = mr_sim(st, 10, ent, phigh, 10, rank=r2)
# per-asset P&L contribution (simple sum of weight * open-to-open next return), excess over SPY
Tn = len(T)
R = np.full_like(C, np.nan); R[:Tn - 2] = O[2:] / O[1:Tn - 1] - 1
R = np.nan_to_num(R)
pnl = (W * (R - R[:, spy:spy + 1]))  # excess over SPY (what MR adds vs core)
yr = np.array([time.gmtime(t / 1000).tm_year for t in T])
tot = pnl.sum(0)
order = np.argsort(-tot)
print('total excess-vs-SPY P&L (sum, % of capital):', round(tot.sum() * 100, 1))
print('top 10:', [(names[j][3:], round(tot[j] * 100, 1)) for j in order[:10]])
print('bottom 5:', [(names[j][3:], round(tot[j] * 100, 1)) for j in order[-5:]])
for y in range(2012, 2024):
    s = pnl[yr == y].sum(0); o2 = np.argsort(-s)
    print(y, f'{s.sum()*100:+.1f}', [(names[j][3:], round(s[j] * 100, 1)) for j in o2[:3]])
# share of excess from top-10 winners (by design CAGR)
def ann(j):
    c = C[:, j]; c = c[~np.isnan(c)]; return (c[-1] / c[0]) ** (252 / len(c)) - 1
win = sorted(st, key=ann, reverse=True)[:15]
print('excess from top-15 CAGR names', round(tot[win].sum() * 100, 1), 'of', round(tot.sum() * 100, 1))
