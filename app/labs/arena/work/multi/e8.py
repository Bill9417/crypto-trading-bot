import lab, numpy as np
us=lambda s:["us:"+x for x in s.split()]
ck=["spot:BTC","spot:ETH"]; EQ=us("SPY QQQ")
for c in (0.4,0.5):
  for tvc in (0.6,):
    C = lab.sleeve(ck,"don",55,scheme="tvb",tv=tvc,volwin=30,budget=c)
    for tve in (0.12,0.18):
        Ef = lab.sleeve(EQ,"one",1,scheme="tvb",tv=tve,volwin=20,budget=1.0)
        E = lab.scale(Ef, 1-c)
        lab.ev(lab.combine(C,E), f"FIXED c{c} tvc{tvc} tve{tve}")
        for emax in (1.0, 0.8):
            lab.ev(lab.dyn(C,Ef,emax=emax,strict=False), f"DYN-loose c{c} tvc{tvc} tve{tve} emax{emax}")
            lab.ev(lab.dyn(C,Ef,emax=emax,strict=True), f"DYN-strict c{c} tvc{tvc} tve{tve} emax{emax}")
print("variants total", sum(1 for _ in open('variants.log')))
