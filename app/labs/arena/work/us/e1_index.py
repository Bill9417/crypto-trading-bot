from h import *
d = D()
names, T, M = mat()
j = names.index('us:SPY')
c = M['c'][:, j]
lr = np.diff(np.log(c), prepend=np.nan)
def rv(n):
    import pandas as pd
    return pd.Series(lr).rolling(n).std().values * np.sqrt(252)
def run_w(w, label):
    Wm = np.zeros_like(M['c']); Wm[:, j] = np.nan_to_num(w)
    return evaluate(to_dict(names, T, Wm), label)
for n in (100, 150, 200, 250):
    s = ind.sma(c, n)
    run_w((c > s).astype(float), f'SPY >SMA{n}')
for n in (10, 20, 40):
    v = rv(n)
    for tv in (0.10, 0.15, 0.20):
        run_w(np.minimum(1, tv / v), f'SPY voltgt rv{n} tv{tv}')
