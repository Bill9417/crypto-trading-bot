import lab, numpy as np, warnings
warnings.filterwarnings("ignore")
us=lambda s:["us:"+x for x in s.split()]
ck=["spot:BTC","spot:ETH"]; EQ=us("SPY QQQ"); DV=us("GLD TLT IEF DBC UUP")
C=lab.sleeve(ck,"don",55,scheme="tvb",tv=0.6,volwin=20,budget=0.4)
E=lab.sleeve(EQ,"one",1,scheme="tvb",tv=0.15,volwin=20,budget=0.45)
G=lab.sleeve(DV,"blend",252,scheme="tvb",tv=0.10,volwin=20,budget=0.15)
lab.ev(lab.combine(C,E), "c0.4 e0.45 + 0.15 CASH")
lab.ev(lab.sleeve(DV,"blend",252,scheme="tvb",tv=0.10,volwin=20,budget=1.0), "DIV sleeve alone (budget 1)")
lab.ev(lab.sleeve(DV,"blend",252,scheme="tvbiv",tv=0.10,volwin=20,budget=1.0), "DIV sleeve alone iv split")
lab.ev(lab.sleeve(us("GLD TLT DBC"),"blend",252,scheme="tvb",tv=0.10,volwin=20,budget=1.0), "DIV GLD TLT DBC alone")
lab.ev(lab.sleeve(DV,"one",1,scheme="tvb",tv=0.10,volwin=20,budget=1.0), "DIV no trend alone")
# correlations of sleeve daily returns
from arena import engine
rs={}
for nm,W in (("C",C),("E",E),("G",G)):
    rs[nm]=engine.run(W,lab.D())
d0=max(r['days'][0] for r in rs.values())
al={nm:r['ret'][r['days']>=d0][:2000] for nm,r in rs.items()}
import itertools
for a,b in itertools.combinations(al,2):
    x,y=al[a],al[b]; m=(x!=0)|(y!=0)
    print(a,b,"corr %.2f"%np.corrcoef(x[m],y[m])[0,1])
print("variants total", sum(1 for _ in open('variants.log')))
