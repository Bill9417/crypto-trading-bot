from sig import *
import importlib.util
spec = importlib.util.spec_from_file_location("mf", "/Users/wolfman/wolfscanner/app/labs/arena/submissions/majors_final.py")
mf = importlib.util.module_from_spec(spec); spec.loader.exec_module(mf)
C = {k: D[k]["c"] for k in KEYS}
GEO = (20, 28, 40, 56, 80, 113, 160)
Wl = finalize({k: size(ens_donch(C[k], GEO, 0.4), C[k], tv=0.4, hl=20) for k in KEYS})
Wf = mf.weights(D)
for k in KEYS:
    print(k, "max |diff| vs lab:", np.nanmax(np.abs(Wl[k] - Wf[k])), "max gross", (np.abs(Wf['spot:BTC'])+np.abs(Wf['spot:ETH'])).max())
o = evaluate(Wf, "FINAL (file)", count=False)
print("--- robustness (not design variants): extra 1-day delay, 2x cost")
Wd = {k: np.concatenate([[0.0], Wf[k][:-1]]) for k in KEYS}
evaluate(Wd, "FINAL +1 day delay", count=False)
evaluate({k: np.concatenate([[0.0], v[:-1]]) for k, v in baselines.s9(D).items()}, "S9 +1 day delay", count=False)
old = dict(engine.COST); engine.COST["spot"] = 0.003
evaluate(Wf, "FINAL 2x cost", count=False)
evaluate(baselines.s9(D), "S9 2x cost", count=False)
engine.COST.update(old)
