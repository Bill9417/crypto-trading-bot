import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import prep, trades, rep
D = prep()
print(f"{len(D)} symbols\n")
print("── trend up + RSI pullback, exit after a fixed hold (taker in and out)")
for hold in (24, 48, 96, 192):
    for lo in (25, 30, 35, 40):
        rep(trades(D, lo, hold, cool=hold, side="long"),
            f"long · RSI<{lo} above EMA200 · hold {hold//4}h")
    print()
print("── the mirror: downtrend + RSI high → short")
for hold in (48, 96):
    for lo in (25, 30, 35):
        rep(trades(D, lo, hold, cool=hold, side="short"),
            f"short · RSI>{100-lo} below EMA200 · hold {hold//4}h")
    print()
print("── NULL: same rule with the trend filter REMOVED (dip alone)")
for hold in (48, 96):
    rep(trades(D, 30, hold, cool=hold, side="long", trend=False),
        f"long · RSI<30 anywhere · hold {hold//4}h")
