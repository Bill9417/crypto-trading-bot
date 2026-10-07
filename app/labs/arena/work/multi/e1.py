import lab
U = {
 "G6":  "SPY EFA IEF TLT DBC VNQ GLD".split(),
 "B10": "SPY QQQ IWM EFA EEM TLT IEF GLD DBC VNQ".split(),
 "B13": "SPY QQQ IWM EFA EEM TLT IEF GLD DBC VNQ SLV UUP DIA".split(),
 "SEC": "XLB XLE XLF XLI XLK XLP XLU XLV XLY SMH TLT IEF GLD".split(),
}
lab.ev(lab.sleeve(["us:SPY"], "one", 1, scheme="eq"), "SPY hold")
for un, u in U.items():
    keys = ["us:"+k for k in u]
    lab.ev(lab.sleeve(keys, "one", 1, scheme="iv"), f"{un} invvol hold (no trend)")
    for kind, n in [("sma",200),("sma",100),("mom",252),("mom",126),("blend",252)]:
        for sch in ("iv","ivon"):
            lab.ev(lab.sleeve(keys, kind, n, scheme=sch), f"{un} {kind}{n} {sch}")
print("variants", lab.COUNT[0])
