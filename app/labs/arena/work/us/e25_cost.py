from h import *
import importlib.util
spec = importlib.util.spec_from_file_location('usf', '/Users/wolfman/wolfscanner/app/labs/arena/submissions/us_final.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
W = m.weights(D())
evaluate(W, 'FINAL (cleaned) recheck', log=False)
for c in (0.0006, 0.001):
    engine.COST['us'] = c          # in-memory only, diagnostic
    evaluate(W, f'FINAL cost {c*100:.2f}%/side', log=False)
    evaluate(baselines.hold(D(), 'us:SPY'), f'SPY cost {c*100:.2f}%/side', log=False)
engine.COST['us'] = 0.0003
