# Exit-rule lab — 波段 / zone exits

Run in order. `fetch_hist.py` caches 180 days of 15m per symbol to disk so the
grid can be re-run for free; `extract.py` turns those into signals WITH their
forward path, so any exit rule settles offline without another API call.

    SP=/some/scratch python fetch_hist.py    # ~5 min, 40 symbols
    SP=/some/scratch python extract.py       # ~4 min  → signals.json (108MB)
    SP=/some/scratch python g1.py            # the target grid
    SP=/some/scratch python g2.py            # gross vs net, coin-flip null
    SP=/some/scratch python g3.py            # positive control
    SP=/some/scratch python g4.py            # stop-width bands, gates
    SP=/some/scratch python g5.py            # cross-check + 30-day windows

`lab.py` holds the settle function and a **day-clustered bootstrap**. The
clustering is the point: when BTC drops, thirty symbols fire and all lose, and
a naive standard error counts that afternoon as thirty observations.

## What it found (2026-08-24)

10,411 signals · 180 days · 40 Bybit perps.

    GROSS, before any fee or slippage
      the real detector, 2R          -0.010R   wr 34%
      same bars, side by COIN FLIP   -0.010R   wr 34%

Identical. The direction this detector picks carries no information, so no
exit rule can rescue it — stretching the target from 0.75R to 4R moves the win
rate 56% → 23% and leaves the gross flat, which is the shape of a fair coin.

`g3.py` is the reason to believe that: an injected edge (15% of sides peeking
at the future) reads +0.070R with the interval clear of zero, so the lab can
see an edge of that size. There is none here to see.

## Zone parameter sweep (2026-08-25)

`zonelab.py` + `z1..z6.py`. Question: is there a zone SETTING that makes
只做多 + 上方無壓 positive on Bybit? Search on the top 40 coins, validate on
41-120, coin-flip null throughout.

**The owner's rule is the best filter found.** All zone signals pooled are
gross -0.010R; longs-only with clear overhead is gross **+0.170R**.

**Nothing is left to tune.** Every axis peaks at the shipped .pine defaults —
zone height 0.5x ATR50, min strength 4, SR_LEN 15, max breaks 2, 15m bars.
Higher timeframes are worse, not better: gross goes negative by 30m.

**The limit entry is the one real lever**, and it is what this trade already
is — you are bidding at a support level, not chasing:

    taker entry           cost 0.31R    net ~-0.14R
    resting limit         cost 0.196R   net  -0.039R   fill 88-91%
    + maker TP on wins    cost 0.161R   net  +0.009R   CI [-0.18,+0.20]

The orders that do NOT fill are zone breaks — losses avoided, not winners
missed, because the order is pulled when the level closes through.

**It still is not positive.** In-sample +0.109R was the best of ~30 settings;
out-of-sample it is -0.122R; pooled -0.039R. Under the most favourable honest
cost model the ceiling is break-even, CI straddling zero either way.

## 終極反指標 — inverting a losing rule (2026-08-25)

`inverse.py`, `inverse2.py`. Asked because most rules here measure negative:
if the signal is wrong, do the opposite.

**The arithmetic decides it before the data does.** A trade's net is
`gross - cost`, and cost is paid whichever way you face:

    net_normal  =  gross - cost
    net_inverse = -gross - cost

Inverting flips gross, never cost. So the inverse pays only where
`gross < -cost` — i.e. only where the rule is actively WRONG, not merely
unprofitable.

Measured on 33,046 trades, every slice that had 100+:

    most negative gross found anywhere   -0.044R   (US hours)
    cost at a 1% stop                     0.310R
    best possible inverted net           -0.266R

Nothing is anywhere near wrong enough. Gross sits between -0.044R and +0.047R
across every cut — noise around zero — while cost is 0.31R. Both directions
lose, and they lose the same amount, for the same reason: the rake.

And inverting the one slice with real gross edge (上方無壓) gives the WORST
result of all, -0.357R, because it throws the edge away and keeps the cost.

## 反指標 on 幣種分析 (2026-08-25)

`fade.py`. The owner's actual request: if the coin analysis reads bullish,
SHORT it. Three of its eight factors are reconstructible from candles —
momentum 1H, momentum 24H, RS vs BTC — so a vote of those is a backtestable
proxy for the whole read. 24h hold, one entry per coin per day, costs charged.

                              in-sample      out-of-sample
    bullish -> FOLLOW (buy)     +0.051%          +0.024%
    bullish -> FADE (short)     -0.671%          -0.644%   <- the request
    bearish -> FOLLOW (short)   -0.368%          -0.274%
    bearish -> FADE (buy)       -0.252%          -0.346%

Fading is the WORST of the four, in both samples. Following the bullish read
is the only non-negative cell anywhere in the table.

WATCH THE WIN RATE. Fading wins 51-54% of the time and still loses most: it
wins slightly more often and loses much bigger, which is the same shape as the
48 high-win-rate MR configs that were 46/48 net negative.

WHY THE FEATURE SCAN LOOKED CONTRARIAN AND THIS DOES NOT: scan.py measured
forward returns in ATR units, so it reports that strong coins UNDERPERFORM
weak ones. Underperforming is not falling. High-momentum coins are also
high-volatility, so they can look worse per unit of ATR while still going up
in percent — and a short only pays if price actually falls.

## Funding / crowded-positioning fade (2026-08-25)

`fetch_funding.py`, `funding_fade.py`, `carry.py`. The last version of 反指標
with an actual mechanism: funding is what longs pay shorts, so shorting a
high-funding coin EARNS the carry rather than paying it. 120 coins, 180 days,
93,520 funding stamps, carry credited to the short.

                                        in-sample   out-of-sample
    highest funding -> SHORT (fade)       -0.515%      -0.093%
    highest funding -> BUY   (follow)     -0.105%      -0.527%
    lowest  funding -> BUY   (fade)       -0.099%      -0.225%
    own funding 90th pct -> SHORT         -0.571%      -0.455%

Everything negative, and the two samples FLIP on which direction is worst —
in-sample the short loses most, out-of-sample the buy does. That is what noise
looks like.

AND THE ARITHMETIC KILLS IT INDEPENDENTLY OF DIRECTION:

    top-decile carry over a 24h short   +0.023% to +0.031%
    round-trip trading cost                      0.310%
    -> you pay 10-14x the carry to collect it

Bybit funding is 0.005% a stamp at the median and caps around 0.01% for most
of these coins. To collect carry you would have to hold for weeks so the round
trip is paid once — which is a delta-neutral basis trade (short perp + long
spot), not a directional short, and at 127 USDT it earns single-digit USDT a
year. Not viable at this size.

## The inversion threshold (2026-08-25)

`threshold.py`. The claim: "some strategy has the worst expectancy, so do the
opposite and earn." True if cost were zero. With cost:

    net         =  gross - cost
    inverse net = -gross - cost
    -------------------------------
    sum         =        -2 x cost

The two directions ALWAYS sum to minus twice the cost, so inverting pays only
for a slice that loses MORE than 2x its own cost. Checked on 33,046 trades:

    slice                  n      net    cost   must beat   inverted
    EVERYTHING         33046   -0.400   0.383     -0.767     -0.367
    stop 0.5-1%        22511   -0.474   0.459     -0.918     -0.444
    stop 1-2%           8721   -0.261   0.243     -0.486     -0.225
    stop 2-3%           1286   -0.150   0.132     -0.264     -0.114
    stop >3%             528   -0.145   0.082     -0.164     -0.020
    上方無壓               427   -0.286   0.333     -0.666     -0.380

    slices where inverting turns a profit: 0

Look down the net and cost columns: in EVERY slice the loss is almost exactly
ONE cost. That is what gross ~ 0 looks like — the detector carries no
directional information and the whole loss is the rake. A losing strategy is
invertible only when it is WRONG; this one is merely TAXED.

## 只做多＋站上隧道, inverted (2026-08-26)

`tunnel_inv.py`. This variant is the ONLY one that ever cleared the inversion
bar. On the live book: net -0.713R, 15% win, 327 trades — against a threshold
of -2 x cost = -0.625R. Flipping it computes to +0.088R.

Then the span: those 327 trades came from 24.2 HOURS across 208 coins, on a
day the card itself labels BTC 下跌, 3 wins to 36 losses. That is one market
moment counted 327 times.

Over 180 days, the same rule and the same flip:

                                   n      net       gross
    in-sample   as-is           4,129   -0.393R    -0.014R
    in-sample   INVERTED        4,129   -0.314R    +0.064R
    OOS 41-120  as-is           8,129   -0.427R    -0.058R
    OOS 41-120  INVERTED        8,125   -0.294R    +0.075R

The gross does flip, almost exactly, which is the arithmetic working. The net
does not clear zero because cost (0.37R here) is charged both ways. A day when
longs lost because the market fell inverts to a day when shorts won because
the market fell — that is the market, not the rule.

## 壓力翻支撐 against its null, forward (2026-10-03)

`flip_null.py` (and `flip_null.py book` for the earlier, disjoint week).
Question: does the coin the board picks beat a random coin at the same
moment? Every recorded long is re-simulated from Binance 15m candles and
settled by `strategy4_outcomes.settle()` (the record's own), against the same
bracket on a random coin (×20), the same coin at a random moment (×20), and a
positive control (15% of draws peek at the best 4h coin). Day-clustered 95%.

    window              n    pick gross   pick − random coin       control − null
    09-16 → 09-24 book  208   +0.098R     -0.374R [-0.580,-0.084]   +0.080R [+0.009,+0.138]
    09-24 → 10-01 log   713   -0.370R     -0.077R [-0.327,+0.062]   +0.205R [+0.182,+0.228]

The pick did WORSE than a random coin both weeks; the harness sees an
injected edge both weeks. The same coins at random moments did better still —
the board fires in bursts (310 signals on 09-27) that were followed by
pullbacks. Target 0.5R → 2R: win 59% → 23%, net -0.29R → -0.47R, negative at
every setting. Mirror short: +0.095R net one week, -0.148R the other.
Verdict recorded in `breakout_flip.MEASURED_LONG_NULL`; the board now says it
is not an entry signal.

## "Combine everything into one ultimate signal" (2026-10-03)

`ultimate_20261003.py`, pre-registered (H1–H4 written before the data had
finished downloading; results appended under them). Data: Bybit daily for
every listed perp (point-in-time top 40), Binance spot BTC/ETH since 2017,
118 US names × 15 years.

    H1  S7 dips only while BTC's S9 trend is on      FAILS  (-1.05%/trade vs its null)
    H2  S6 dips only while SPY > 200-day             passes, adds ~nothing (+0.009%/trade)
    H3  50% S9 (BTC/ETH trend) + 50% S6 (US dips)    PASSES  CAGR +21.3%, MDD -22.5%,
                                                      Sharpe 1.07, 7/9 years, corr +0.08
    H4  10 indicators, IC-weighted, walk-forward     FAILS  (halves -0.59% / +0.93%)

Stacking indicators on one entry fails again; combining two INDEPENDENT edges
that fail at different times is what works. S9 was chosen on the same BTC/ETH
history, so its share of the number is in-sample.

## S9 × S7 hybrids — profit AND win rate? (2026-10-03)

`hybrid_20261003.py`, pre-registered. BTC+ETH spot since 2018 and the PIT
top-40 perps. Four ways to give S9's profit S7's win rate; none beat S9:

    S9 baseline   +36.3%/yr  MDD -37%  Sharpe 1.05  win 55%
    S7 on majors   +4.3%/yr  MDD -46%  Sharpe 0.32  win 79%   (no edge)
    H5 dip in trend → ride     +10.8%  win 30%   H6 core+dips  +18.7%  Sharpe 1.02
    H8 breakout + quick exit    +2.3%  win 70%   H7 alts  -43%/yr  win 19%

Win rate and profit trade against each other through the exit; S9's money is
a few long trends. The improvement that worked was another market (👑 S9+S6).

## 共振 — do agreeing strategies make a precise signal? (2026-10-05)

`resonance_20261005.py`, pre-registered. 11 engines on one timeline, 9,691
signals, 2026-09-24 → 10-04, each measured against what a random coin did in
the same hours, net of a 0.31% round trip:

    agreeing engines   1: -0.49%   2: -0.89%   >=3: -1.32%   (24h)
    win rate             42.6%      38.9%       29.9%

More agreement is WORSE — every engine fires after a move, so agreement marks
a coin that already ran. 共振 is lateness, not confirmation.

## A third leg for 👑: gold (2026-10-07)

`third_leg_20261007.py`, pre-registered. S9 + S6 + gold, 1/3 each, monthly:

    👑 now (S9 + S6)        +21.3%/yr  MDD -22.5%  Sharpe 1.07
    + gold, S9's trend rule +17.1%/yr  MDD -16.6%  Sharpe 1.17   PASSES
    + gold held             +19.5%/yr  MDD -18.8%  Sharpe 1.27   PASSES

Gold moves with neither leg (correlation 0.00-0.17), so drawdowns fall — but
gold alone LOST 2011-2018 (trend -4.8%/yr, held -4.1%/yr, MDD -42%). It is a
diversifier whose return is the gold regime's, not an edge.

## "Can it earn a lot?" — size vs risk on 👑 (2026-10-07)

`sizing_20261007.py`: leverage 1/1.5/2/3x on 👑, financing 8%/yr on the
borrowed part, 5,000 five-year futures from its own 3-month blocks.

    1.0x  +21%/yr  MDD -23%  P(-50% in 5y)  0%  bad-10% path x1.31
    1.5x  +26%     -36%                       7%                x1.15
    2.0x  +30%     -48%                      34%                x0.99
    3.0x  +34%     -68%                      89%                x0.65

Size buys a few % a year and multiplies the crash odds.
