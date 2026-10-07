import lab, numpy as np, itertools
us=lambda s:["us:"+x for x in s.split()]
ck=["spot:BTC","spot:ETH"]; EQ=us("SPY QQQ"); DV=us("GLD TLT IEF DBC UUP")
rows=[]
Cc={}; Ec={}; Gc={}
for c,g,tvc,tve,gk in itertools.product((0.3,0.4,0.5),(0.0,0.15,0.3),(0.45,0.6,0.8),(0.12,0.15,0.2),("blend252",)):
    e=1-c-g
    if e<=0.15: continue
    C = lab.sleeve(ck,"don",55,scheme="tvb",tv=tvc,volwin=20,budget=c)
    E = lab.sleeve(EQ,"one",1,scheme="tvb",tv=tve,volwin=20,budget=e)
    parts=[C,E]
    if g>0:
        parts.append(lab.sleeve(DV,"blend",252,scheme="tvb",tv=0.10,volwin=20,budget=g))
    r=lab.ev(lab.combine(*parts), f"c{c} g{g} tvc{tvc} tve{tve}", show=False)
    rows.append((c,g,tvc,tve,r['full']['sharpe'],r['h1']['sharpe'],r['h2']['sharpe'],r['full']['cagr'],r['full']['mdd'],r['h1']['cagr'],r['h2']['cagr']))
import json
json.dump(rows,open('grid11.json','w'))
rows.sort(key=lambda x:-x[4])
for r in rows: print("c%.2f g%.2f tvc%.2f tve%.2f  F S%.2f H1 S%.2f H2 S%.2f  cagr %+.1f mdd %.1f  h1c %+.1f h2c %+.1f"%r)
print("variants total", sum(1 for _ in open('variants.log')))
