import lab, numpy as np, warnings
warnings.filterwarnings("ignore")
us=lambda s:["us:"+x for x in s.split()]
ck=["spot:BTC","spot:ETH"]; EQ=us("SPY QQQ"); DV=us("GLD TLT IEF DBC UUP")
def build(c=0.4,g=0.15,tvc=0.6,tve=0.15,tvg=0.10,vw=20,gk=("blend",252),dv=DV,cr=ck):
    parts=[lab.sleeve(cr,"don",55,scheme="tvb",tv=tvc,volwin=vw,budget=c),
           lab.sleeve(EQ,"one",1,scheme="tvb",tv=tve,volwin=vw,budget=1-c-g)]
    if g>0: parts.append(lab.sleeve(dv,gk[0],gk[1],scheme="tvb",tv=tvg,volwin=vw,budget=g))
    return lab.combine(*parts)
print("--- diversifier sleeve settings (center otherwise)")
for gk in (("blend",252),("sma",200),("mom",252)):
    for tvg in (0.06,0.10,0.15):
        lab.ev(build(gk=gk,tvg=tvg), f"div {gk[0]}{gk[1]} tvg{tvg}")
print("--- finer budget neighbourhood")
for c in (0.35,0.45):
    for g in (0.1,0.2):
        lab.ev(build(c=c,g=g), f"c{c} g{g}")
print("--- crypto BTC only")
lab.ev(build(cr=["spot:BTC"]), "BTC-only crypto sleeve")
print("variants total", sum(1 for _ in open('variants.log')))
