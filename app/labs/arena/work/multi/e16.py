import lab, numpy as np, warnings
warnings.filterwarnings("ignore")
us=lambda s:["us:"+x for x in s.split()]
ck=["spot:BTC","spot:ETH"]; EQ=us("SPY QQQ"); DV=us("GLD TLT IEF DBC UUP")
G=lab.sleeve(DV,"blend",252,scheme="tvb",tv=0.10,volwin=20,budget=0.15)
E=lab.sleeve(EQ,"one",1,scheme="tvb",tv=0.15,volwin=20,budget=0.45)
print("--- crypto signal alternatives inside the vol-targeted sleeve")
for kind,n in (("sma",50),("sma",100),("mom",60),("blend",120),("smablend",50)):
    C=lab.sleeve(ck,kind,n,scheme="tvb",tv=0.6,volwin=20,budget=0.4)
    lab.ev(lab.combine(C,E,G), f"crypto {kind}{n}")
C=lab.sleeve(ck,"don",55,scheme="tvb",tv=0.6,volwin=20,budget=0.4)
print("--- equity half-off below SMA200 / below 12m mom")
def half(kind,n):
    return lambda k,c: 0.5+0.5*lab.trend_sig(c,kind,n)
for kind,n in (("sma",200),("mom",252)):
    E2=lab.sleeve(EQ,scheme="tvb",tv=0.15,volwin=20,budget=0.45,sigfn=half(kind,n))
    lab.ev(lab.combine(C,E2,G), f"equity half-off {kind}{n}")
print("--- diversifier without vol scaling (eq x trend)")
G2=lab.sleeve(DV,"blend",252,scheme="eq",budget=0.15)
lab.ev(lab.combine(C,E,G2), "div eq x blend252")
print("variants total", sum(1 for _ in open('variants.log')))
