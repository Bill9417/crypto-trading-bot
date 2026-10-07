from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']
s200 = sma_m(200); s5 = sma_m(5); r2 = P['rsi2']
spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy])
v20 = vol_m(20)
Tn, N = C.shape
st = sorted(stocks(), key=lambda j: names[j])
# annualized total return per stock over its life in the design data
def ann(j):
    c = C[:, j]; ok = ~np.isnan(c); c = c[ok]; return (c[-1] / c[0]) ** (252 / len(c)) - 1
rets = sorted([(ann(j), j) for j in st], reverse=True)
print('top winners', [(names[j][3:], round(r * 100)) for r, j in rets[:15]])
print('median stock CAGR', np.median([r for r, j in rets]) * 100, 'n', len(rets))
def run(univ, label, K=10, tv=0.15):
    B = np.minimum(1, np.nan_to_num(tv / v20[:, spy]))
    ent = (C > s200) & (r2 < 10) & reg[:, None]
    W = mr_sim(univ, K, ent, C > s5, 10, rank=r2)
    W[:, spy] += np.minimum(np.clip(1 - np.abs(W).sum(1), 0, 1), B)
    return evaluate(to_dict(names, T, W), label)
run(st, 'DIAG MR all stocks')
run([j for r, j in rets[15:]], 'DIAG MR excl top15 winners')
run([j for r, j in rets[30:]], 'DIAG MR excl top30 winners')
run([j for r, j in rets[15:-15]], 'DIAG MR excl top15 + bottom15')
mid = [j for r, j in rets[len(rets)//2:]]
run(mid, 'DIAG MR bottom half by return only')
