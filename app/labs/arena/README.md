# 🏟 The strategy arena — rules for designers (2026-10-07)

The owner asked: *"maybe can redesign a strategy and backtest and will get the
best result"*. A backtest you can iterate on forever always finds something
that fits the past and fails live (S1 did; the ⭐ cuts did). So:

1. **You design on data before 2024-01-01 only.** `arena.data.load_all()`
   reads a sealed copy that ends 2023-12-31. **Do NOT read
   `app/research_cache/ultimate/`, do NOT set `ARENA_JUDGE`, do NOT fetch new
   data from the internet.** Everything after 2023 is the holdout.
2. **You submit ONE final rule.** The judge scores it once on 2024-01-01 → now.
3. **No leverage.** Sum of |weights| ≤ 1.0 on every day (the engine scales
   anything above down and flags it).

## Data (`arena/data.py`)

`D = data.load_all()` → `{"spot:BTC": series, "perp:SOL": series, "us:SPY": series, …, "_funding": {...}}`
- series = dict of numpy arrays `t o h l c v`, oldest first; `t` = day, ms UTC; `v` = QUOTE volume.
- `spot:BTC`, `spot:ETH` — Binance spot daily, 2017-08 →.
- `perp:*` — ~395 Bybit linear perps, daily, 2021-09 → (only coins listed TODAY:
  delisted coins are missing, so long-only alt rules read optimistic). Use
  `data.pit_members(D, day_ms, n=40)` for the point-in-time top-n by turnover
  (what you could have known that morning) — never "today's top coins".
- `_funding` — `{"SOL": {day_ms: summed daily rate}}` for 40 perps; long pays.
- `us:*` — Yahoo daily 2011-10 →: S&P 100 + SPY QQQ IWM DIA + sector ETFs
  (XLF XLE XLK XLV XLI XLP XLU XLY XLB XLRE SMH SOXX ARKK) + GLD TLT IEF SHY
  DBC SLV UUP EFA EEM VNQ. Today's members — same survivor caveat.
- **Cross-market timing:** a US bar dated D closes 21:00 UTC; a crypto bar
  dated D closes 24:00 UTC. If a US weight uses crypto data (or the reverse),
  use the other market's bar from the PREVIOUS date.

## The contract (`arena/engine.py`)

```python
NAME = "short name"
def weights(D) -> dict:                 # {asset_key: np.array, len == len(D[key]["t"])}
```
`W[k][i]` = the share of capital in asset `k` decided at the CLOSE of bar `i`
(+ long, − short). Held from the next open. Costs per side on every weight
change: spot 0.15%, perp 0.105% (+ real funding on the held weight), us 0.03%.
Cash earns 0. Indicators: `arena/ind.py` (sma, ema, rsi (Wilder; n=2 = S6/S7),
atr, rolling_max/min (prior n bars), donchian_state (S9)).

**Your weights at bar i may use only bars ≤ i.** The judge re-runs your
function on data truncated at several dates; if a past weight changes, you
looked ahead and the submission is void.

## Check your work (design data only)

```bash
cd app/labs && python -m arena.judge arena/submissions/<you>.py
```
Prints your DESIGN stats, a rotation null (your weights shifted in time — a
real timing edge beats them; report the p), the lookahead test, and these
baselines (DESIGN, to 2023-12-31):

| baseline | CAGR | MDD | Sharpe |
|---|---|---|---|
| S9 BTC/ETH Donchian 55/20 | +66.3% | −43.9% | 1.43 |
| 👑 S9 + S6 | +20.4% | −31.2% | 1.21 |
| S6 US RSI(2) dips | +8.4% | −31.7% | 0.67 |
| SPY held | +12.8% | −32.4% | 0.83 |
| BTC+ETH held | +46.0% | −87.9% | 0.88 |

## Already measured here — do not resubmit these as new

- Every 15m crypto board (zones, flips, S2 meter, vegas, thrust, OI radar,
  whales, movers): no edge vs a random coin at the same moment; agreement
  between them (共振) is WORSE. Short-term crypto costs (0.21% + funding) eat
  small edges.
- S7 (RSI(2)<5 dips on large caps): today's-top-40 +3.9%/trade, point-in-time
  +1.27% CI incl. 0; gating it by BTC's trend made it worse.
- Turtle 55/20 on the PIT top-40 alts: −15%/yr. Weekly 28d momentum top-5 on
  PIT alts: −40%/yr. Shorting crypto trend: loses.
- S9 × S7 hybrids (dip-in-trend, quick exits): none beat S9.
- An IC-weighted composite of 10 indicators on PIT alts: unstable, fails.
- Gold (GLD) with S9's rule as a third 👑 leg cuts drawdown (−22.5% → −16.6%)
  but gold alone lost 2011-2018.
- Leverage raises CAGR a little and the crash odds a lot.

## Protocol — what makes a submission credible

- Try as many variants as you like **on the design data**, but count them and
  report the count.
- Split the design period in two (e.g. halves); prefer a rule that is good in
  BOTH halves to one that is great in one.
- Choose the final from a **plateau** (neighbouring parameters also good),
  never the single best cell. Fewer parameters beat more.
- Report: the rule in plain words, parameters and how they were chosen, the
  variant count, DESIGN stats for each half, the rotation-null p, the
  lookahead result, and what could make it fail.
- Put scratch scripts in `arena/work/<family>/`; the final in
  `arena/submissions/<family>_final.py` with that report as its docstring.

## RESULTS — the 2026-10-07 competition

Four designers, one family each, 815 variants in total on the sealed data;
one final each, scored ONCE on the holdout (2024-01-01 → 2026-10), then
attacked by three adversarial verifiers (`work/verify_*`).

| final | variants | design Sharpe | HOLDOUT CAGR / MDD / Sharpe | verdict |
|---|---|---|---|---|
| majors: Donchian 20-160 ensemble + vol target | 115 | 1.55 | +18.8% / −32.3% / 0.73 | FRAGILE — ≈ S9 (corr 0.93), gain is extra beta |
| xsec: funding-carry long/short | 165 | 1.44 | **−9.0% / −35.6% / −0.37** | failed out of sample |
| us: vol-targeted SPY + RSI(2)<5 dips | 189 | 1.06 | +19.6% / −19.2% / 1.27 | FRAGILE — = SPY held in holdout; dies at +1 day or >0.05%/side |
| multi: crypto trend + SPY/QQQ + diversifiers | 346 | 1.40 | +14.1% / −13.7% / 1.14 | FRAGILE — = a static mix; the gain is dropping S6 |

Holdout baselines: 👑 +14.6% / −16.4% / 0.93 · S9 0.66 · S6 0.75 · SPY held
+19.4% / −20.0% / 1.20 · crypto top-40 basket −42.6%/yr.

No final beat its simple "dumb twin" out of sample. The one finding that
held in BOTH periods (found by the verifiers, so a hypothesis, not a result):
S6 is 👑's weak leg — ~0.58× SPY/QQQ beta, no out-of-sample alpha, 49x/yr
turnover, and the part of 👑 that breaks with a one-day delay (holdout 0.93 →
0.70). With S6 swapped for plain SPY held: design 1.20 → 1.28, holdout 0.93 →
1.13 (SPY+QQQ: 1.32 / 1.17). Next step is a forward paper record, not a switch.
