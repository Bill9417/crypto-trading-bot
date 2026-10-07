from common import *
import itertools
m = load()
d = D()

def build(c=0.40, g=0.15, tvc=0.60, tve=0.15, vw=20, don=(55, 20), eq=("us:SPY", "us:QQQ"), hz=(63, 126, 189, 252)):
    e = 1 - c - g
    W = {}
    def vs(x, target, ann):
        v = m._vol(x, vw) * np.sqrt(ann)
        s = np.zeros(len(x)); ok = np.isfinite(v) & (v > 0)
        s[ok] = np.minimum(1.0, target / v[ok]); return s
    for k in m.CRYPTO:
        x = d[k]["c"]; W[k] = c / 2 * ind.donchian_state(x, *don) * vs(x, tvc, 365)
    for k in eq:
        W[k] = e / len(eq) * vs(d[k]["c"], tve, 252)
    for k in m.DIVERS:
        x = np.asarray(d[k]["c"], float); s = np.zeros(len(x))
        for h in hz:
            s[h:] += (x[h:] > x[:-h]) / len(hz)
        W[k] = g / len(m.DIVERS) * s
    return W

# sanity: build() == final
W0 = m.weights(d); W1 = build()
print("rebuild matches final:", all(np.allclose(W0[k], W1[k]) for k in W0))
crown = run(baselines.crown(d)); cd, ch = st(crown, None, CUT), st(crown, CUT, None)
print(f"crown design S{cd['sharpe']:.2f} CAGR{cd['cagr']:+.1f} | holdout S{ch['sharpe']:.2f} CAGR{ch['cagr']:+.1f} MDD{ch['mdd']:.1f}")
rows = []
for c, g, tvc, tve in itertools.product((0.3, 0.4, 0.5), (0.0, 0.15, 0.3), (0.45, 0.6, 0.8), (0.12, 0.15, 0.2)):
    r = run(build(c, g, tvc, tve))
    a, b = st(r, None, CUT), st(r, CUT, None)
    rows.append((c, g, tvc, tve, a["sharpe"], a["cagr"], a["mdd"], b["sharpe"], b["cagr"], b["mdd"]))
R = np.array(rows)
print(f"81-cell grid: design Sharpe {R[:,4].min():.2f}..{R[:,4].max():.2f} (median {np.median(R[:,4]):.2f}); "
      f"holdout Sharpe {R[:,7].min():.2f}..{R[:,7].max():.2f} (median {np.median(R[:,7]):.2f}); "
      f"holdout CAGR {R[:,8].min():+.1f}..{R[:,8].max():+.1f}; holdout MDD {R[:,9].min():.1f}..{R[:,9].max():.1f}")
print("cells with holdout Sharpe > crown 0.93:", int((R[:,7] > ch['sharpe']).sum()), "/ 81;  holdout CAGR > crown:", int((R[:,8] > ch['cagr']).sum()))
print("rank corr design-vs-holdout Sharpe across cells:", round(float(np.corrcoef(np.argsort(np.argsort(R[:,4])), np.argsort(np.argsort(R[:,7])))[0,1]), 2))
for col, name in ((0, "crypto c"), (1, "divers g"), (2, "tv crypto"), (3, "tv equity")):
    for v in sorted(set(R[:, col])):
        s = R[R[:, col] == v]
        print(f"  {name}={v}: design S {s[:,4].mean():.2f}  holdout S {s[:,7].mean():.2f}  holdout CAGR {s[:,8].mean():+.1f}")
print("\n--- one-at-a-time neighbours ---")
for lab, kw in (("final", {}), ("don 40/15", {"don": (40, 15)}), ("don 100/30", {"don": (100, 30)}), ("don 30/10", {"don": (30, 10)}),
                ("vol win 10", {"vw": 10}), ("vol win 60", {"vw": 60}), ("equity SPY only", {"eq": ("us:SPY",)}),
                ("equity SPY/QQQ/IWM/DIA", {"eq": ("us:SPY", "us:QQQ", "us:IWM", "us:DIA")}), ("equity SPY/IWM/DIA (no QQQ)", {"eq": ("us:SPY", "us:IWM", "us:DIA")}),
                ("equity EFA/EEM/SPY", {"eq": ("us:SPY", "us:EFA", "us:EEM")}),
                ("divers horizon 252 only", {"hz": (252,)}), ("tve 1.0 (=no equity vol cap)", {"tve": 10.0}), ("tvc 10 (no crypto vol cap)", {"tvc": 10.0}),
                ("no vol caps at all", {"tve": 10.0, "tvc": 10.0}), ("c .5 g 0 (crown-like split)", {"c": 0.5, "g": 0.0})):
    print(row(lab, run(build(**kw))))
