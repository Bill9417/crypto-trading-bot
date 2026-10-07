import lab, numpy as np, warnings
warnings.filterwarnings("ignore")
from arena import engine
us=lambda s:["us:"+x for x in s.split()]
ck=["spot:BTC","spot:ETH"]; EQ=us("SPY QQQ"); DV=us("GLD TLT IEF DBC UUP")
def build(c=0.4,g=0.15,tvc=0.6,tve=0.15,tvg=0.10,vw=20):
    parts=[lab.sleeve(ck,"don",55,scheme="tvb",tv=tvc,volwin=vw,budget=c),
           lab.sleeve(EQ,"one",1,scheme="tvb",tv=tve,volwin=vw,budget=1-c-g)]
    if g>0: parts.append(lab.sleeve(DV,"blend",252,scheme="tvb",tv=tvg,volwin=vw,budget=g))
    return lab.combine(*parts)
W=build()
r=lab.ev(W,"center c.4 g.15 tvc.6 tve.15", count=False)
print("years", {y:round(v,1) for y,v in r['full']['years'].items()})
pre=engine.stats(r['res'], None, 1501545600000)  # to 2017-08-01
print("pre-crypto 2011-10..2017-07: CAGR %.1f MDD %.1f Sharpe %.2f"%(pre['cagr'],pre['mdd'],pre['sharpe']))
# turnover & cost
d=lab.D(); tot_cost=0; 
for k,w in W.items():
    mk=k.split(':')[0]; ch=np.abs(np.diff(np.concatenate([[0],w])))
    cost=ch.sum()*engine.COST[mk]
    tot_cost+=cost
    print(k, "turnover/yr %.2f"%(ch.sum()/ (len(w)/ (365 if mk=='spot' else 252))), "cost total %.3f"%cost)
print("total cost (sum of capital fractions) %.3f over 12.2y = %.2f%%/yr"%(tot_cost, tot_cost/12.2*100))
# drawdown episodes
eq=np.cumprod(1+r['res']['ret']); dd=eq/np.maximum.accumulate(eq)-1
i=np.argmin(dd); j=np.argmax(eq[:i+1]); print("MDD", lab.f(r['res']['days'][j]), "->", lab.f(r['res']['days'][i]), "%.1f%%"%(dd[i]*100))
