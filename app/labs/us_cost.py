"""What survives once the cost is BYBIT'S, not a US broker's.

The edge measured on real US closes is +0.353% GROSS per trade. Whether it is
tradeable depends entirely on what it costs to get in and out, and this is the
arithmetic that killed every crypto rule in this project — so it is done first,
not last.

Bybit stock perps: maker 0.010%, taker 0.060%. Slippage is the unknown and it
is stated as an assumption, not measured: these books are thinner than BTC.
"""
import os, sys, datetime as dt
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from us_lab import run, rep, COST

T = run(2, 10, "sma5")
gross = float(np.mean([t[1] for t in T])) + COST
print(f"{len(T)} trades · GROSS +{gross:.3f}% per trade "
      f"(hold {np.mean([t[2] for t in T]):.1f} days)\n")

MAKER, TAKER = 0.010, 0.060
print(f"{'how it is traded':<40}{'cost':>8}{'net/trade':>12}")
print("-" * 60)
for label, cost in (
        ("US broker, ~0 commission (slip 0.05%)", 0.05),
        ("Bybit: maker in, maker out", 2 * MAKER + 0.04),
        ("Bybit: maker in, taker out", MAKER + TAKER + 0.08),
        ("Bybit: taker both ways", 2 * TAKER + 0.12),
        ("Bybit taker + thin-book slippage 0.15%/side", 2 * TAKER + 0.30)):
    net = gross - cost
    flag = "  ✅" if net > 0.15 else ("  ⚠️ thin" if net > 0 else "  ❌")
    print(f"  {label:<38}{cost:>7.3f}%{net:>+11.3f}%{flag}")

print("\n── the 51 names that exist on BOTH sides, in-sample and out")
BY = set("""CL MU NVDA TSLA AAPL INTC QQQ GOOGL MSFT META AMZN SPY INTU MRK
SOXX AVGO ADI XLK COST AMD ORCL CRM NFLX DIS BA JPM V WMT PG KO PEP XOM CVX
UNH JNJ HD MA ABBV LLY BAC C GS MS T VZ PFE MRNA GM F DAL SMH""".split())
sub = [t for t in T if t[3] in BY]
rep(sub, "  Bybit-listed names only")
cut = dt.datetime(2021, 1, 1).timestamp()
rep([t for t in sub if t[0] >= cut], "  ...2021 onwards")
