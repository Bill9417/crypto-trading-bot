from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']; lr = P['lr']
spy = names.index('us:SPY')
Tn, N = C.shape
def ev(Wm, label): return evaluate(to_dict(names, T, Wm), label)
# 1. EWMA vol target on SPY
for hl in (10, 20):
    ew = pd.Series(lr[:, spy] ** 2).ewm(halflife=hl, min_periods=20).mean().values
    v = np.sqrt(ew * 252)
    for tv in (0.12, 0.15):
        Wm = np.zeros((Tn, N)); Wm[:, spy] = np.minimum(1, np.nan_to_num(tv / v)); ev(Wm, f'SPY vt ewma hl{hl} tv{tv}')
# 2. sector momentum top-k monthly, equal weight, optional vt
sect = idx(['XLB', 'XLE', 'XLF', 'XLI', 'XLK', 'XLP', 'XLU', 'XLV', 'XLY'])
month = np.array([time.gmtime(t / 1000).tm_mon for t in T])
last_of_month = np.r_[month[1:] != month[:-1], True]
v20 = vol_m(20)
for lb in (126, 252):
    mom = C / np.vstack([np.full((lb, N), np.nan), C[:-lb]]) - 1
    for k in (3, 4):
        Wm = np.zeros((Tn, N)); cur = np.zeros(N)
        for i in range(Tn):
            if last_of_month[i] and not np.isnan(mom[i, sect]).any():
                cur = np.zeros(N); top = sect[np.argsort(-mom[i, sect])[:k]]; cur[top] = 1.0 / k
            Wm[i] = cur
        ev(Wm, f'sector mom lb{lb} top{k}')
        sv = vol_m(20)[:, spy]
        Wv = Wm * np.minimum(1, np.nan_to_num(0.15 / sv))[:, None]
        ev(Wv, f'sector mom lb{lb} top{k} + vt0.15(spy vol)')
# 3. equal weight 9 sectors held (rebalanced daily) and + vt
Wm = np.zeros((Tn, N)); Wm[:, sect] = 1 / 9; ev(Wm, 'EW 9 sectors')
Wv = Wm * np.minimum(1, np.nan_to_num(0.15 / vol_m(20)[:, spy]))[:, None]; ev(Wv, 'EW 9 sectors vt0.15')
# 4. SPY 12m absolute momentum filter
for lb in (126, 252):
    m = C[:, spy] / np.r_[np.full(lb, np.nan), C[:-lb, spy]] - 1
    Wm = np.zeros((Tn, N)); Wm[:, spy] = (m > 0); ev(Wm, f'SPY abs mom {lb}')
