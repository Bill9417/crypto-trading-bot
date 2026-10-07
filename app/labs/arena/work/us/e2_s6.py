from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']
s200 = sma_m(200); s5 = sma_m(5); r2 = P['rsi2']
allu = sorted(range(len(names)), key=lambda j: names[j])
ent = (C > s200) & (r2 < 10)
ex = C > s5
W = mr_sim(allu, 10, ent, ex, 10, minbars=210)
o = evaluate(to_dict(names, T, W), 'S6 replica (all us, by name)')
