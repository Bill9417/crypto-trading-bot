import lab, numpy as np, itertools, warnings
warnings.filterwarnings("ignore")
us=lambda s:["us:"+x for x in s.split()]
ck=["spot:BTC","spot:ETH"]; EQ=us("SPY QQQ"); DV=us("GLD TLT IEF DBC UUP")
print("--- relative-vol scaling, rel window 1y (365 crypto bars / 252 us bars)")
for c,g in itertools.product((0.3,0.4,0.5),(0.0,0.15,0.3)):
    e=1-c-g
    C = lab.sleeve(ck,"don",55,scheme="rel",volwin=20,relwin=365,budget=c)
    E = lab.sleeve(EQ,"one",1,scheme="rel",volwin=20,relwin=252,budget=e)
    parts=[C,E]
    if g>0: parts.append(lab.sleeve(DV,"blend",252,scheme="reliv",volwin=20,relwin=252,budget=g))
    lab.ev(lab.combine(*parts), f"REL c{c} g{g}")
print("variants total", sum(1 for _ in open('variants.log')))
