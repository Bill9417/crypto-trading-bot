from common import *
import collections
d = D()
def at(k, ds):
    x = d[k]; t0 = int(time.mktime(time.strptime(ds, "%Y-%m-%d")) * 1000)
    t0 = (t0 // DAY) * DAY
    i = np.searchsorted(x["t"], t0)
    i = min(i, len(x["t"]) - 1)
    return time.strftime("%Y-%m-%d", time.gmtime(x["t"][i] / 1000)), round(float(x["c"][i]), 2), round(float(x["o"][i]), 2)
for k in ("us:SPY", "us:QQQ", "us:TLT", "us:GLD", "us:UUP", "us:DBC", "us:IEF"):
    print(k, at(k, "2013-01-02"), at(k, "2019-12-31"), at(k, "2023-12-29"), at(k, "2025-12-31"), d[k]["c"][-1])
# weekday distribution of US bars
for k in ("us:SPY", "us:TLT"):
    wd = collections.Counter(time.gmtime(t / 1000).tm_wday for t in d[k]["t"])
    print(k, "weekday counts", dict(sorted(wd.items())))
# biggest daily jumps (data errors?)
for k in ("us:SPY", "us:QQQ", "us:GLD", "us:TLT", "us:IEF", "us:DBC", "us:UUP", "spot:BTC", "spot:ETH"):
    x = d[k]; c = x["c"]; o = x["o"]
    r = c[1:] / c[:-1] - 1
    ro = o[1:] / o[:-1] - 1
    j = np.argsort(np.abs(r))[-3:]
    jo = np.argsort(np.abs(ro))[-3:]
    print(k, "max |c2c|", [(time.strftime("%Y-%m-%d", time.gmtime(x["t"][i+1]/1000)), round(r[i]*100, 1)) for i in j],
          "max |o2o|", [(time.strftime("%Y-%m-%d", time.gmtime(x["t"][i+1]/1000)), round(ro[i]*100, 1)) for i in jo])
    # gaps
    gaps = np.diff(x["t"]) // DAY
    print("   gaps>4d:", [(time.strftime("%Y-%m-%d", time.gmtime(x["t"][i]/1000)), int(g)) for i, g in enumerate(gaps) if g > 4][:5])
    print("   zero/nan:", int(np.sum(~np.isfinite(c) | (c <= 0))), int(np.sum(~np.isfinite(o) | (o <= 0))))
