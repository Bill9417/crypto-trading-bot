"""Neighbour grid for the final (holdout + design), the S9 cell's own neighbourhood, and the crown with each neighbour."""
from common import *
from build import *
import itertools

S6 = baselines.s6(D)
LBS = {"10..113": (10, 14, 20, 28, 40, 56, 80, 113), "20..160": (20, 28, 40, 56, 80, 113, 160),
       "28..226": (28, 40, 56, 80, 113, 160, 226), "lin20..160": (20, 40, 60, 80, 100, 120, 140, 160),
       "3sys 20/55/150": (20, 55, 150)}
rows = []
for (ln, lb), ratio, tv, hl in itertools.product(LBS.items(), (0.3, 0.4, 0.5), (0.3, 0.4, 0.5), (10, 20, 40)):
    W = majors(lb, ratio, tv, hl)
    r = engine.run(W, D)
    de, ho = engine.stats(r, None, CUT), engine.stats(r, CUT, None)
    rc = engine.run(merge(scale(W, 0.5), scale(S6, 0.5)), D)
    cde, cho = engine.stats(rc, None, CUT), engine.stats(rc, CUT, None)
    rows.append((ln, ratio, tv, hl, de["sharpe"], ho["sharpe"], ho["cagr"], ho["mdd"], cde["sharpe"], cho["sharpe"], cho["mdd"]))
A = np.array([x[4:] for x in rows])
print(f"final neighbourhood: {len(rows)} cells (5 lookback sets x ratio .3/.4/.5 x tv .3/.4/.5 x hl 10/20/40)")
for j, nm in enumerate(["design Sh", "holdout Sh", "holdout CAGR", "holdout MDD", "crown' design Sh", "crown' holdout Sh", "crown' holdout MDD"]):
    print(f"  {nm:20} min {A[:, j].min():7.2f}  p25 {np.percentile(A[:, j], 25):7.2f}  median {np.median(A[:, j]):7.2f}  p75 {np.percentile(A[:, j], 75):7.2f}  max {A[:, j].max():7.2f}")
print("  share of cells: holdout Sh > S9's 0.66: %.0f%%   crown' holdout Sh > crown 0.93: %.0f%%   crown' holdout MDD better than -16.4: %.0f%%" % (
    np.mean(A[:, 1] > 0.66) * 100, np.mean(A[:, 5] > 0.93) * 100, np.mean(A[:, 6] > -16.4) * 100))
print("  corr(design Sh, holdout Sh) across cells: %.2f" % np.corrcoef(A[:, 0], A[:, 1])[0, 1])
print("\nby factor (median holdout Sharpe / median holdout MDD):")
for i, nm in ((0, "lookbacks"), (1, "exit ratio"), (2, "vol target"), (3, "halflife")):
    for v in sorted({x[i] for x in rows}, key=str):
        m = np.array([x[i] == v for x in rows])
        print(f"  {nm:10} {str(v):14} design {np.median(A[m, 0]):.2f}  holdout {np.median(A[m, 1]):.2f}  MDD {np.median(A[m, 3]):6.1f}  crown' {np.median(A[m, 5]):.2f}")

print("\nsame lookback/ratio grid WITHOUT vol target (fixed 0.5 each):")
for (ln, lb), ratio in itertools.product(LBS.items(), (0.3, 0.4, 0.5)):
    W = majors(lb, ratio, size="fixed")
    r = engine.run(W, D)
    de, ho = engine.stats(r, None, CUT), engine.stats(r, CUT, None)
    print(f"  {ln:15} r{ratio}  design Sh {de['sharpe']:.2f}  holdout Sh {ho['sharpe']:.2f} C{ho['cagr']:+5.1f} M{ho['mdd']:6.1f}")

print("\nS9 cell neighbourhood (single Donchian, half each):")
S = []
for nin, nout in itertools.product((30, 40, 55, 70, 90, 120), (10, 15, 20, 30, 40)):
    if nout >= nin:
        continue
    W = majors(sig=s9sig(nin, nout), size="fixed")
    r = engine.run(W, D)
    S.append((nin, nout, engine.stats(r, None, CUT)["sharpe"], engine.stats(r, CUT, None)["sharpe"], engine.stats(r, CUT, None)["mdd"]))
S = np.array(S)
print(f"  {len(S)} cells: design Sh median {np.median(S[:, 2]):.2f} [{S[:, 2].min():.2f}..{S[:, 2].max():.2f}]  "
      f"holdout Sh median {np.median(S[:, 3]):.2f} [{S[:, 3].min():.2f}..{S[:, 3].max():.2f}]  holdout MDD median {np.median(S[:, 4]):.1f}")
print("  55/20 holdout rank among cells: %d of %d (1 = best)" % (int((S[:, 3] > 0.6601).sum()) + 1, len(S)))
for x in S:
    print("   %3d/%2d design %.2f holdout %.2f MDD %.1f" % tuple(x))
