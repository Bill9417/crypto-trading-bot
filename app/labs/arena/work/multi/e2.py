import lab
for a in ["SPY","QQQ","IWM","DIA","XLK","SMH","GLD","TLT","EFA"]:
    k=["us:"+a]
    lab.ev(lab.sleeve(k, "one", 1, scheme="eq"), f"{a} hold")
    for kind,n in [("sma",200),("sma",100),("mom",126),("blend",252)]:
        lab.ev(lab.sleeve(k, kind, n, scheme="eq"), f"{a} {kind}{n}")
# crypto
ck=["spot:BTC","spot:ETH"]
lab.ev(lab.sleeve(ck,"one",1,scheme="eq"), "BTC+ETH hold eq")
for kind,n in [("don",55),("sma",100),("sma",50),("mom",60),("blend",120)]:
    for sch in ("eq","iv"):
        lab.ev(lab.sleeve(ck,kind,n,scheme=sch,volwin=30), f"crypto {kind}{n} {sch}")
print("variants", lab.COUNT[0])
