import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zonelab as Z
SP = os.environ["SP"]
D = Z.load(f"{SP}/hist")
print(f"search set: {len(D)} coins · 只做多 + 上方無壓 · 15m\n")
print("── zone HEIGHT (a taller zone = a wider stop = less cost per R)")
for h in (0.35, 0.5, 0.75, 1.0, 1.5, 2.0):
    Z.rep(Z.run(D, {"height": h}, tf=1), f"  height {h}x ATR50")
print("\n── minimum zone STRENGTH (fewer, better-tested levels)")
for m in (2, 3, 4, 6, 8):
    Z.rep(Z.run(D, {"min_str": m}, tf=1), f"  min strength {m}")
print("\n── pivot length (what counts as a swing)")
for L in (8, 10, 15, 20, 30):
    Z.rep(Z.run(D, {"sr_len": L}, tf=1), f"  SR_LEN {L}")
print("\n── how many breaks a zone survives")
for b in (1, 2, 3):
    Z.rep(Z.run(D, {"max_breaks": b}, tf=1), f"  max breaks {b}")
