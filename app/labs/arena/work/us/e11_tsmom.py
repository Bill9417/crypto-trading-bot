from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']
spy = names.index('us:SPY')
Tn, N = C.shape
v60 = vol_m(60)
assets = idx(['SPY', 'EFA', 'EEM', 'TLT', 'IEF', 'GLD', 'DBC', 'UUP', 'SLV', 'VNQ'])
def ret_lb(lb): return C / np.vstack([np.full((lb, N), np.nan), C[:-lb]]) - 1
def tsmom(lbs, longshort=True, tv_asset=0.10, every=21):
    sig = np.zeros((Tn, N))
    for lb in lbs:
        sig += np.sign(np.nan_to_num(ret_lb(lb)))
    sig /= len(lbs)
    if not longshort: sig = np.clip(sig, 0, None)
    raw = sig * np.nan_to_num(tv_asset / v60)
    W = np.zeros((Tn, N)); cur = np.zeros(N)
    for i in range(Tn):
        if i % every == 0 and i >= 252:
            cur = np.zeros(N); cur[assets] = raw[i, assets]
            g = np.abs(cur).sum()
            if g > 1: cur /= g
        W[i] = cur
    return W
for lbs in ([252], [126], [63], [21, 63, 252]):
    for ls in (True, False):
        W = tsmom(lbs, ls)
        evaluate(to_dict(names, T, W), f'TSMOM {lbs} ls={ls}')
