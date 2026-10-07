import lab, numpy as np
us=lambda s:["us:"+x for x in s.split()]
ck=["spot:BTC","spot:ETH"]; EQ=us("SPY QQQ")
c=0.4
C = lab.sleeve(ck,"don",55,scheme="tvb",tv=0.6,volwin=20,budget=c)
print("--- equity universe (c0.4, rest equities tve0.15)")
for nm,u in [("SPY","SPY"),("SPY+QQQ","SPY QQQ"),("SPY QQQ IWM DIA","SPY QQQ IWM DIA"),("SPY QQQ EFA EEM","SPY QQQ EFA EEM"),("9 sectors","XLB XLE XLF XLI XLK XLP XLU XLV XLY")]:
    E = lab.sleeve(us(u),"one",1,scheme="tvb",tv=0.15,volwin=20,budget=1-c)
    lab.ev(lab.combine(C,E), f"eq {nm}")
print("--- third sleeve: diversifiers with trend (c0.4, e, g)")
for gnm,gu in [("GLD","GLD"),("GLD TLT","GLD TLT"),("GLD TLT IEF UUP","GLD TLT IEF UUP"),("GLD TLT DBC UUP","GLD TLT DBC UUP")]:
    for kind,n in (("sma",200),("mom",126)):
        for g in (0.15,0.3):
            G = lab.sleeve(us(gu),kind,n,scheme="tvb",tv=0.10,volwin=20,budget=g)
            E = lab.sleeve(EQ,"one",1,scheme="tvb",tv=0.15,volwin=20,budget=1-c-g)
            lab.ev(lab.combine(C,E,G), f"div {gnm} {kind}{n} g{g}")
print("variants total", sum(1 for _ in open('variants.log')))
