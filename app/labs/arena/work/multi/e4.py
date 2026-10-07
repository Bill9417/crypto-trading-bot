import lab
us=lambda s:["us:"+x for x in s.split()]
SEC=us("XLB XLE XLF XLI XLK XLP XLU XLV XLY")
ASSET=us("SPY EFA EEM TLT GLD DBC VNQ")
GEM=us("SPY EFA TLT")
for nm,keys in [("GEM",GEM),("ASSET",ASSET),("SEC",SEC)]:
    for look in (126,252):
        for top in ((1,) if nm=="GEM" else (1,3)):
            for ev in (21,):
                lab.ev(lab.rotation(keys,look,top,True,ev), f"rot {nm} L{look} top{top} every{ev}")
print('--- broad equity ivol, voltgt')
EQ=us("SPY QQQ IWM EFA EEM")
lab.ev(lab.sleeve(EQ,"one",1,scheme="iv"), "EQ5 iv hold")
lab.ev(lab.sleeve(us("SPY QQQ"),"one",1,scheme="eq"), "SPY+QQQ eq hold")
lab.ev(lab.sleeve(us("SPY QQQ"),"one",1,scheme="tv",tv=0.15,volwin=20), "SPY+QQQ tv15 vw20")
lab.ev(lab.sleeve(SEC,"one",1,scheme="iv"), "SEC iv hold")
lab.ev(lab.sleeve(SEC,"one",1,scheme="tv",tv=0.15,volwin=20), "SEC tv15 vw20")
print("variants total", sum(1 for _ in open('variants.log')))
