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
