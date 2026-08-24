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
