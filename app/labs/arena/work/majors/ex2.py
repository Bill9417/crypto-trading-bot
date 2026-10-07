from sig import *
sigs = {
  "d55/20": lambda c: donch(c, 55, 20),
  "ENSd.4": lambda c: ens_donch(c),
  "ENS>sma": lambda c: ens([above_sma(c, L) for L in (20, 40, 60, 90, 120)]),
}
for sn, sf in sigs.items():
    S_ = {k: sf(D[k]["c"]) for k in KEYS}
    for tv in (0.3, 0.4, 0.5, 0.7):
        for band in (0.0, 0.1):
            W = finalize({k: size(S_[k], D[k]["c"], tv=tv, hl=20) for k in KEYS}, band)
            evaluate(W, f"{sn} tv{tv} hl20 band{band}")
