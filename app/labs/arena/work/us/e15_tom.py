from h import *
P = pre(); C = P['C']; names = P['names']; T = P['T']; O = P['M']['o']
spy = names.index('us:SPY')
Tn = len(T)
mon = np.array([time.gmtime(t / 1000).tm_mon for t in T])
# trading-day index within month (from start, 1-based) and from end (-1 = last)
first = np.r_[True, mon[1:] != mon[:-1]]
last = np.r_[mon[1:] != mon[:-1], True]
tdm = np.zeros(Tn, int); tde = np.zeros(Tn, int)
k = 0
for i in range(Tn):
    k = 1 if first[i] else k + 1; tdm[i] = k
k = 0
for i in range(Tn - 1, -1, -1):
    k = -1 if last[i] else k - 1; tde[i] = k
# open-to-open return of the bar day i: from open i to open i+1 (what a weight decided at close i-1 earns)
r = np.full(Tn, np.nan); r[:-1] = O[1:, spy] / O[:-1, spy] - 1
for half, sel in (('H1', T < HB), ('H2', T >= HB)):
    print(half, 'all', round(np.nanmean(r[sel]) * 100, 3))
    print('  from end :', ' '.join(f'{d}:{np.nanmean(r[sel & (tde == d)])*100:+.3f}' for d in range(-6, 0)))
    print('  from start:', ' '.join(f'{d}:{np.nanmean(r[sel & (tdm == d)])*100:+.3f}' for d in range(1, 9)))
    dow = np.array([time.gmtime(t / 1000).tm_wday for t in T])
    print('  dow:', ' '.join(f'{d}:{np.nanmean(r[sel & (dow == d)])*100:+.3f}' for d in range(5)))
