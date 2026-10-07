import lab, numpy as np
ck=["spot:BTC","spot:ETH"]
C = lab.sleeve(ck,"don",55,scheme="eq")           # S9
# vol-targeted equity sleeves
for a in ["SPY","QQQ"]:
    k=["us:"+a]
    for tv in (0.10,0.15):
        for vw in (20,60):
            lab.ev(lab.sleeve(k,"one",1,scheme="tv",tv=tv,volwin=vw), f"{a} voltgt{tv} vw{vw}")
print('--- combos crypto S9 (c) + equity hold (1-c)')
for eq in ["SPY","QQQ"]:
    E = lab.sleeve(["us:"+eq],"one",1,scheme="eq")
    for c in (0.2,0.3,0.4,0.5):
        lab.ev(lab.combine(lab.scale(C,c), lab.scale(E,1-c)), f"S9*{c} + {eq}*{1-c:.1f}")
print("variants", lab.COUNT[0])
