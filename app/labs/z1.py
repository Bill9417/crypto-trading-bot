import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zonelab as Z
SP = os.environ["SP"]
D = Z.load(f"{SP}/hist")          # top 40 — the SEARCH set
print(f"search set: {len(D)} coins · 只做多 + 上方無壓\n")
print("── bar size (cost is fixed per trade; a bigger bar is a bigger R)")
for tf, name in ((1, "15m"), (2, "30m"), (4, "1h"), (8, "2h"), (16, "4h")):
    Z.rep(Z.run(D, {}, tf=tf), f"  {name}  default params")
print("\n── target, on 15m")
for r in (1.0, 1.5, 2.0, 3.0, 4.0):
    Z.rep(Z.run(D, {"tp_r": r}, tf=1), f"  15m  target {r}R")
print("\n── target, on 1h")
for r in (1.0, 1.5, 2.0, 3.0, 4.0):
    Z.rep(Z.run(D, {"tp_r": r}, tf=4), f"  1h   target {r}R")
