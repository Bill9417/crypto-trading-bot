from sig import *
import pandas as pd
C = {k: D[k]["c"] for k in KEYS}
GEO = (20, 28, 40, 56, 80, 113, 160)
g = {k: ens_donch(C[k], GEO, 0.4) for k in KEYS}
print("--- ETH/BTC relative-trend tilt")
ratio = C["spot:ETH"] / C["spot:BTC"]
rt = ens_donch(ratio, GEO, 0.4)            # 1 = ETH out-trending BTC
for tilt in (0.5, 1.0):
    fe = 1 - tilt / 2 + tilt * (rt - 0.5)   # in [1-tilt, 1]... centred
    fe = (1 - tilt) + tilt * rt
    fb = (1 - tilt) + tilt * (1 - rt)
    W = finalize({"spot:BTC": size(g["spot:BTC"], C["spot:BTC"], tv=0.4) * fb,
                  "spot:ETH": size(g["spot:ETH"], C["spot:ETH"], tv=0.4) * fe})
    evaluate(W, f"A + ETH/BTC tilt {tilt}")
print("--- downside-semivariance vol target")
def down_vol(c, hl=20):
    r = pd.Series(np.diff(np.log(c), prepend=np.nan))
    d = np.minimum(r, 0)
    return np.sqrt(2 * (d ** 2).ewm(halflife=hl, min_periods=20).mean().to_numpy() * 365)
W = finalize({k: size(g[k], C[k], tv=0.4, volfn=down_vol) for k in KEYS})
evaluate(W, "A with downside vol tv0.4")
