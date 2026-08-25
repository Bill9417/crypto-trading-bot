"""15 years of daily bars for a liquid US universe.

S&P 100 plus the big liquid ETFs. Deliberately NOT today's winners only —
the list is fixed by index membership rather than by recent performance,
which is the cheapest available guard against survivorship on a quick study.
It is NOT a full point-in-time universe, and that limit is stated wherever
the result is.
"""
import os, sys, json, time
sys.path.insert(0, "/Users/wolfman/wolfscanner/app")
os.chdir("/Users/wolfman/wolfscanner/app")
import us_stocks as US
SP = os.environ["SP"]; OUT = f"{SP}/us"; os.makedirs(OUT, exist_ok=True)

TICKERS = """AAPL MSFT AMZN GOOGL META NVDA TSLA BRK-B JPM V UNH XOM JNJ WMT PG
MA HD CVX ABBV MRK PEP KO COST AVGO ADBE CSCO ACN TMO MCD ABT LIN CRM NFLX AMD
DHR TXN NEE PM ORCL WFC DIS INTC VZ BMY UPS RTX QCOM CAT HON T LOW SPGI GS BA
INTU AMGN ELV DE IBM BLK PLD SBUX MDT GILD AXP ADI ISRG SYK MDLZ TJX C VRTX
LMT ADP CVS MMC MO SCHW ZTS SO REGN BSX DUK CB PGR ETN EOG SLB BDX AON ITW
NOC CL EMR APD MU F GM DAL AAL CCL NCLH
SPY QQQ IWM DIA XLF XLE XLK XLV XLI XLP XLU XLY XLB XLRE SMH SOXX ARKK""".split()
print(f"{len(TICKERS)} tickers")
ok = 0
for n, t in enumerate(TICKERS, 1):
    fn = f"{OUT}/{t}.json"
    if os.path.exists(fn):
        ok += 1
        continue
    try:
        rows = US._yahoo_daily(t, rng="15y")
    except Exception as e:
        print(f"  {t}: {e}"); continue
    if len(rows) < 500:
        print(f"  {t}: only {len(rows)} bars, skipped"); continue
    json.dump(rows, open(fn, "w"))
    ok += 1
    if n % 20 == 0:
        print(f"  {n}/{len(TICKERS)} …{t} {len(rows)} bars", flush=True)
    time.sleep(0.25)
print(f"done — {ok} usable")
