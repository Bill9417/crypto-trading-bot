import lab
us=lambda s:["us:"+x for x in s.split()]
ck=["spot:BTC","spot:ETH"]
print('--- crypto sleeve sizing (alone, budget 1)')
lab.ev(lab.sleeve(ck,"don",55,scheme="eq"), "S9 eq")
for tv in (0.4,0.6,0.8):
    for vw in (20,60):
        lab.ev(lab.sleeve(ck,"don",55,scheme="tv",tv=tv,volwin=vw), f"S9 tv{tv} vw{vw}")
print('--- equity sleeve: vol window / inverse variance / trend+vt')
EQ=us("SPY QQQ")
for vw in (10,20,40,60):
    lab.ev(lab.sleeve(EQ,"one",1,scheme="tv",tv=0.12,volwin=vw), f"SPY+QQQ tv0.12 vw{vw}")
for kind,n in (("sma",200),("mom",252)):
    lab.ev(lab.sleeve(EQ,kind,n,scheme="tv",tv=0.12,volwin=20), f"SPY+QQQ {kind}{n} tv0.12 vw20")
print("variants total", sum(1 for _ in open('variants.log')))
