import sys, warnings, numpy as np
warnings.filterwarnings("ignore")
import lab
from arena import engine
sys.path.insert(0,'/Users/wolfman/wolfscanner/app/labs/arena/submissions')
import importlib.util
spec=importlib.util.spec_from_file_location("mf","/Users/wolfman/wolfscanner/app/labs/arena/submissions/multi_final.py")
mf=importlib.util.module_from_spec(spec); spec.loader.exec_module(mf)
W=mf.weights(lab.D())
r=lab.ev(W,"FINAL file")
print("over_gross", r['over'])
res=r['res']; print("max gross %.4f"%res['gross'].max())
print("years", {y:round(v,1) for y,v in r['full']['years'].items()})
pre=engine.stats(res, None, 1501545600000)
print("pre-crypto: CAGR %.1f MDD %.1f Sharpe %.2f"%(pre['cagr'],pre['mdd'],pre['sharpe']))
