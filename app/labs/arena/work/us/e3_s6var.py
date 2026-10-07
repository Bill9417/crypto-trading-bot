from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']
s200 = sma_m(200); s5 = sma_m(5); r2 = P['rsi2']
allu = sorted(range(len(names)), key=lambda j: names[j])
st = list(stocks()); etf = list(idx(ETF_EQ))
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])[:, None]
ex = C > s5
def go(label, univ=allu, slots=10, thr=10, rank=None, regime=False, mh=10, exit_=None):
    ent = (C > s200) & (r2 < thr)
    if regime: ent = ent & reg
    W = mr_sim(univ, slots, ent, ex if exit_ is None else exit_, mh, rank=rank)
    o = evaluate(to_dict(names, T, W), label)
    return o
o = go('S6 base yrs')
print({k: round(v) for k, v in o['years'].items()})
go('S6 stocks only', univ=st)
go('S6 ETF-eq only 10 slots', univ=etf)
go('S6 ETF-eq only 5 slots', univ=etf, slots=5)
go('S6 rank rsi2', rank=r2)
go('S6 SPY>SMA200 regime', regime=True)
go('S6 rank rsi2 + regime', rank=r2, regime=True)
for k in (5, 20):
    go(f'S6 slots {k}', slots=k)
for thr in (5, 20):
    go(f'S6 thr {thr}', thr=thr)
