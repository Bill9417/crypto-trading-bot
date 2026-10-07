import lab
us=lambda s:["us:"+x for x in s.split()]
ck=["spot:BTC","spot:ETH"]
for eqn, EQ in [("SPY",us("SPY")),("SPY+QQQ",us("SPY QQQ"))]:
    for c in (0.3,0.4,0.5):
        C = lab.sleeve(ck,"don",55,scheme="eq",budget=c)
        for tv in (0.10,0.15,0.20):
            E = lab.sleeve(EQ,"one",1,scheme="tv",tv=tv,volwin=20,budget=1-c)
            lab.ev(lab.combine(C,E), f"S9 c{c} + {eqn} tv{tv} vw20")
print("variants total", sum(1 for _ in open('variants.log')))
