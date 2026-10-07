from common import *
m = load()
d = D()
W = m.weights(d)
CR, EQ, DV = m.CRYPTO, m.EQUITY, m.DIVERS
sleeves = {"crypto": sub(W, CR), "equity": sub(W, EQ), "divers": sub(W, DV)}
full = run(W)
print(row("multi (all)", full))
for name, Ws in sleeves.items():
    print(row("  sleeve " + name + " (at budget)", run(Ws)))
# average weights per asset, design vs holdout
print("\naverage weight per asset (on that asset's own bars):")
for a in list(CR) + list(EQ) + list(DV):
    print(f"  {a:10} design {mean_w(W, a, None, CUT):.3f}  holdout {mean_w(W, a, CUT, None):.3f}  (crypto from 2017-08)")
# additive contributions: sum of daily arithmetic returns per sleeve, by period and by year
def contrib(res, a, b):
    dd, r = res["days"], res["ret"]
    sel = np.ones(len(dd), bool)
    if a is not None: sel &= dd >= a
    if b is not None: sel &= dd < b
    return r[sel].sum() * 365 / sel.sum() * 100, r[sel].var(ddof=1)
print("\nannualised arithmetic contribution (sum of daily ret *365/n), % / share of variance:")
rs = {n: run(Ws) for n, Ws in sleeves.items()}
# align on the full calendar
def on_cal(res, cal):
    mp = dict(zip(res["days"].tolist(), res["ret"].tolist()))
    return np.array([mp.get(x, 0.0) for x in cal])
cal = full["days"]
R = {n: on_cal(r, cal) for n, r in rs.items()}
tot = full["ret"]
for lab, a, b in (("DESIGN", None, CUT), ("DESIGN 2017-08+", 1501545600000, CUT), ("HOLDOUT", CUT, None)):
    sel = np.ones(len(cal), bool)
    if a is not None: sel &= cal >= a
    if b is not None: sel &= cal < b
    vt = tot[sel].var()
    parts = []
    for n in R:
        x = R[n][sel]
        cov = np.cov(x, tot[sel], bias=True)[0, 1]
        parts.append(f"{n} {x.mean()*365*100:+5.1f}%/yr var-share {cov/vt*100:4.0f}%")
    print(f"  {lab:16}", " | ".join(parts), f"| total {tot[sel].mean()*365*100:+.1f}%/yr")
# correlations between sleeves (daily, holdout and design)
for lab, a, b in (("DESIGN 2017-08+", 1501545600000, CUT), ("HOLDOUT", CUT, None)):
    sel = np.ones(len(cal), bool)
    if a is not None: sel &= cal >= a
    if b is not None: sel &= cal < b
    c = np.corrcoef([R["crypto"][sel], R["equity"][sel], R["divers"][sel]])
    print(f"  daily corr {lab}: crypto-equity {c[0,1]:+.2f} crypto-div {c[0,2]:+.2f} equity-div {c[1,2]:+.2f}")
# per year per sleeve
print("\nper-year % by sleeve (compounded standalone at budget) and total:")
yrs = sorted(set(st(full)["years"]))
ss = {n: st(r)["years"] for n, r in rs.items()}
tt = st(full)["years"]
for y in yrs:
    print(f"  {y}: total {tt[y]:+6.1f}%  " + "  ".join(f"{n} {ss[n].get(y, 0):+6.1f}%" for n in ss))
