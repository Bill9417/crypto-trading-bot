from h import *
import importlib.util
spec = importlib.util.spec_from_file_location('usf', '/Users/wolfman/wolfscanner/app/labs/arena/submissions/us_final.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
W = m.weights(D())
yrs = 12.25
tot_st = sum(np.abs(np.diff(np.r_[0, w])).sum() for k, w in W.items() if k != 'us:SPY')
tot_spy = np.abs(np.diff(np.r_[0, W['us:SPY']])).sum()
print('turnover/yr stocks', round(tot_st / yrs, 1), 'SPY', round(tot_spy / yrs, 1), '-> cost/yr %', round((tot_st + tot_spy) / yrs * 0.03, 2))
# SPY turnover from vol-target drift alone
P = pre(); C = P['C']; names = P['names']; spy = names.index('us:SPY')
B = np.minimum(1, np.nan_to_num(0.15 / vol_m(20)[:, spy]))
print('vt-only SPY turnover/yr', round(np.abs(np.diff(B)).sum() / yrs, 1))
