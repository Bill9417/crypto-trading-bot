import lab
us=lambda s:["us:"+x for x in s.split()]
ck=["spot:BTC","spot:ETH"]; EQ=us("SPY QQQ")
for c in (0.3,0.4,0.5):
    for tvc in (0.6,0.9):
        C = lab.sleeve(ck,"don",55,scheme="tvb",tv=tvc,volwin=30,budget=c)
        for tve in (0.12,0.18):
            E = lab.sleeve(EQ,"one",1,scheme="tvb",tv=tve,volwin=20,budget=1-c)
            lab.ev(lab.combine(C,E), f"S9 c{c} tvc{tvc} + SPY+QQQ tve{tve}")
print("variants total", sum(1 for _ in open('variants.log')))
