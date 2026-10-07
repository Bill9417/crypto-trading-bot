import lab, numpy as np
us=lambda s:["us:"+x for x in s.split()]
ck=["spot:BTC","spot:ETH"]; EQ=us("SPY QQQ")
c=0.4
E = lab.sleeve(EQ,"one",1,scheme="tvb",tv=0.15,volwin=20,budget=1-c)
print("--- Donchian neighbours in the vol-targeted crypto sleeve (c0.4 tvc0.6 vw30, eq tve0.15)")
for nin,nout in [(55,20),(40,15),(70,25),(100,30),(30,10),(55,30),(55,10)]:
    sig=lambda k,cc,a=nin,b=nout: lab.ind.donchian_state(cc,a,b)
    C = lab.sleeve(ck,scheme="tvb",tv=0.6,volwin=30,budget=c,sigfn=sig)
    lab.ev(lab.combine(C,E), f"don{nin}/{nout}")
print("--- vol windows unified")
for vw in (10,20,30,60,90):
    C = lab.sleeve(ck,"don",55,scheme="tvb",tv=0.6,volwin=vw,budget=c)
    E2 = lab.sleeve(EQ,"one",1,scheme="tvb",tv=0.15,volwin=vw,budget=1-c)
    lab.ev(lab.combine(C,E2), f"vw{vw} both")
print("variants total", sum(1 for _ in open('variants.log')))
