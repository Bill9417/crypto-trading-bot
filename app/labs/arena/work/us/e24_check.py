# compare the standalone submission to the harness version of the same rule
from h import *
import importlib.util
spec = importlib.util.spec_from_file_location('usf', '/Users/wolfman/wolfscanner/app/labs/arena/submissions/us_final.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
import time as _t
t0 = _t.time(); W = m.weights(D()); print('runtime', round(_t.time() - t0, 2))
o = evaluate(W, 'FINAL us_final.py (phigh thr5 K10 tv.15 rv20)')
P = pre(); C = P['C']; names = P['names']; T = P['T']; M = P['M']
s200 = sma_m(200); r2 = P['rsi2']; spy = names.index('us:SPY')
reg = (C[:, spy] > s200[:, spy]); st = sorted(stocks(), key=lambda j: names[j])
phigh = C > np.vstack([np.full(C.shape[1], np.nan), M['h'][:-1]])
Wm = mr_sim(st, 10, (C > s200) & (r2 < 5) & reg[:, None], phigh, 10, rank=r2)
Wm[:, spy] += np.minimum(np.clip(1 - np.abs(Wm).sum(1), 0, 1), np.minimum(1, np.nan_to_num(0.15 / vol_m(20)[:, spy])))
o2 = evaluate(to_dict(names, T, Wm), 'harness replica of final', log=False)
