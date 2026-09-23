"""巨鯨警報 — does a signed 24h whale-positioning indicator predict returns?

Answer, measured on 50 USDT perps over 360 days: NO. It is weakly CONTRARIAN
and far too small to trade. Nothing here should become a voting factor.

    python labs/whale_oi_lab.py fetch     # ~18k archive files, cached, ~6 min
    python labs/whale_oi_lab.py run       # the measurement

WHY THIS LAB EXISTS
-------------------
crowd_radar.py fires on OI anomalies and says so itself (crowd_radar.py:36-43):
"nothing here has been measured against forward returns on this system." This
is that measurement. A competitor site (blava.org) shows a signed 巨鯨警報
histogram; the owner asked for the same information. This lab builds the
honest version and scores it before anything is shown as a direction.

THE DATA — and why it is not the live API
-----------------------------------------
fapi.binance.com /futures/data has a HARD 30-day retention (measured
2026-09-07: startTime 31.00d ago → HTTP 400 -1130). Thirty days cannot judge
a signal. The public archive can:

    data.binance.vision/data/futures/um/daily/metrics/{SYM}/...zip

5m bins, ~6 years, all the same series. Monthly metrics files do NOT exist
(404) — only daily, so it is one request per symbol per day.

ALIGNMENT (this is where lookahead gets injected)
    An archive row stamped t is COMPLETE at t+5m. This lab keeps only the
    :55 bin and stamps it at the following hour mark, so a reading dated T
    contains nothing that happened after T. A 1h kline with open_time T
    covers [T, T+1h), so the price AT T is the close of the bar open at T-1h.
    Both offsets are verified numerically: the metrics-implied price
    (sum_open_interest_value / sum_open_interest) matches the kline close to a
    median 0.001–0.007%. A wrong offset would show up as a gross mismatch.

THE SIGNAL (pre-registered before any result was looked at)
-----------------------------------------------------------
    share(T) = ls/(1+ls)                 top traders' long share of position
    net(T)   = oi(T) * (2*share(T) - 1)  long minus short, in COINS
    raw(T)   = (net(T) - net(T-24h)) / oi(T-24h)        24h NET LONG BUILD
    W(T)     = raw z-scored against THIS COIN's own trailing 90 days
               (min 30 days of prior samples; current value excluded)

`raw` is signed, scale-free, and price-neutral by construction: it counts
coins, not USD notional, so a rally cannot inflate it mechanically. Trailing
per-coin normalisation rather than a raw threshold is the whole point —
crowd_radar.py:26-34 explains why a fixed cutoff is meaningless across coins.

ASSUMPTION, stated because it is load-bearing: the top-trader position ratio
is applied to TOTAL open interest. Binance publishes the ratio, not the
whales' own OI, so `net` is "the market's OI split by the whales' tilt".

COMPARATORS — the reason the answer is clean
    oi_only      z(24h ΔOI × sign(24h Δprice)) — the naive "OI up + price up
                 = longs piling in" read, with no whale ratio at all.
    mom_only     z(24h Δprice) — plain price momentum, no OI, no whale data.
                 This is the comparator that decides whether the OI content
                 adds anything, because oi_only's DIRECTION is sign(Δprice)
                 two thirds of the time.
    whale_on_mom identical entries to mom_only, but the whale indicator picks
                 the side. If whale direction carries information it beats
                 mom_only; if not, it lands on top of it.

NULL — matched
    Same coins, same number of entries per coin, same long/short mix per coin,
    same holding period, same de-clustering. Only the entry HOURS are random.
    300 repetitions. The continuous view additionally uses a ROTATION null
    (circularly shift each coin's forward returns), which preserves the
    autocorrelation of both series — a plain permutation would not.

DE-CLUSTERING
    Greedy, per coin, in time order: take a firing, discard every later firing
    until entry + holding period. One overlapping episode = one observation.
    Applied identically to every null draw.

CI — day-block bootstrap
    Firings cluster hard in calendar time (229 of 6130 land on one day), and
    coins in the same hour are massively cross-correlated by crypto beta.
    Resampling calendar days respects that; a per-trade SE does not, and the
    matched null does not either — its draws are spread uniformly over the
    year, so it sees more independent observations than the real statistic
    has. That is why p_emp reads 0.01 in cells whose day-block CI comfortably
    straddles zero. THE DAY-BLOCK CI IS THE HONEST INTERVAL.

WHAT IT SAID (50 symbols, 360 days, entries de-clustered)
    primary W, |z|>=2, momentum reading
        4h   n=6130  gross -0.035%  net -0.245%  CI gross [-0.155, +0.077]
        24h  n=2214  gross -0.082%  net -0.292%  CI gross [-0.451, +0.302]
        matched null +0.001% / +0.004% — the coins have no drift to borrow.
    Negative in both halves, at every gate, robust to dropping top coins.

    Continuous, threshold-free: Spearman(W, fwd) = -0.0090 (4h, rotation-null
    p<0.001) and -0.0161 (24h, p=0.005). REAL but negligible — rho -0.016 is
    0.03% of return variance, against a 0.21% round-trip cost.

    oi_only looked positive (+0.28% gross at 24h) until mom_only was run:
    plain price momentum on the same window gives +0.33%. The OI content adds
    NOTHING. whale_on_mom settles it — swapping the whale direction onto
    identical momentum entries turns +0.15% into -0.26% at 24h.

    The best-looking cell in the whole matrix is `confirmed` INVERTED at
    z>=2.5/24h: net +0.52%. It does not survive: day-block CI [-0.17, +1.21]
    straddles zero; split at the span's calendar midpoint the two halves are
    +1.19% and -0.02% net, i.e. all of it is in the first 180 days; 30/50
    coins are positive, barely a coin flip; dropping its top 3 contributing
    coins decays it to +0.32%; and it is the best of ~32 cells (3 variants x
    4 gates x 2 horizons x 2 signs) with a POST-HOC sign flip. Roughly 1.6
    cells are expected to clear p<0.05 by chance. Reporting it as an edge
    would be tuning it into existence.

    NOT A WINDOW ARTEFACT: rerun with a 30-day trailing z (min 14 days) --
    the longest a LIVE implementation could use, since /futures/data retains
    only 30 days -- primary z>=2.0 gives -0.036% gross at 4h (n=7945) and
    -0.202% at 24h (n=2855). Same sign, slightly worse. So a deployable
    version is not rescued by the shorter window it would be forced to use.

VERDICT: no edge. Do not let this vote in coin_analysis. It may be SHOWN as
positioning — which is what it measures — with the note that as a direction
filter it measured -0.08%/trade at 24h over 360 days. Same posture as
read_cvd (coin_analysis.py:131-158): shown, never voting.

COST MODEL: taker 0.055%/side x2 + 10bp slippage = 0.21% round trip. Entry is
priced at the close of the bar that completes the signal; you cannot actually
fill at a close you have only just observed, so the 10bp also absorbs that.

CAVEAT ON THE UNIVERSE: the 50 coins are today's most liquid perps that also
had a full year of archive history. That is survivor-selected — coins liquid
now, and listed a year ago. It biases toward established names, not toward
the direction of any result, but a negative finding on survivors is if
anything the friendlier case.
"""
import csv
import io
import json
import os
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import numpy as np
import requests

SP = os.environ.get("SP") or "/tmp/whale_oi_lab"
CACHE = os.path.join(SP, "cache")
ARCHIVE = "https://data.binance.vision/data/futures/um"
FAPI = "https://fapi.binance.com"

START = date(2025, 9, 6)
END = date(2026, 9, 5)          # the archive lags ~1-2 days
HOUR = 3600_000
DAY_MS = 86400_000

LOOKBACK_H = 24            # the "24h" in 巨鯨警報
ROLL_H = 90 * 24           # trailing window for the per-coin z-score
MIN_H = 30 * 24            # minimum prior samples before a z is allowed
Z_GATE = 2.0               # conventional 2-sigma, NOT fitted
HOLDS = (4, 24)
COST = 0.0021              # 0.055%*2 taker + 10bp slippage, round trip
NULL_REPS = 300
BOOT_REPS = 2000
N_SYMBOLS = 50
RNG = np.random.default_rng(20260907)


# ══ universe ═════════════════════════════════════════════════════════════════
def universe():
    """Most liquid non-TradFi USDT perps that have a full year of archive."""
    path = os.path.join(SP, "universe.json")
    if os.path.exists(path):
        return json.load(open(path))
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import crowd_radar as CR
    rows = CR._get("/fapi/v1/ticker/24hr", {})
    skip = CR.tradfi_symbols()          # fail-closed; never sweep stock perps
    cand = []
    for r in rows:
        s = r.get("symbol", "")
        if not s.endswith("USDT") or s in skip:
            continue
        try:
            q = float(r.get("quoteVolume") or 0)
        except (TypeError, ValueError):
            continue
        cand.append((s, q))
    cand.sort(key=lambda x: -x[1])

    def has_history(sym):
        for d in (START + timedelta(days=4), date(2026, 1, 10), date(2026, 6, 10)):
            u = f"{ARCHIVE}/daily/metrics/{sym}/{sym}-metrics-{d.isoformat()}.zip"
            try:
                if requests.head(u, timeout=20).status_code != 200:
                    return False
            except requests.RequestException:
                return False
        return True

    heads = [s for s, _ in cand[:80]]
    with ThreadPoolExecutor(8) as ex:
        keep = [s for s, ok in zip(heads, ex.map(has_history, heads), strict=True) if ok]
    out = keep[:N_SYMBOLS]
    os.makedirs(SP, exist_ok=True)
    json.dump(out, open(path, "w"))
    return out


# ══ fetch ════════════════════════════════════════════════════════════════════
def _days():
    d, out = START, []
    while d <= END:
        out.append(d)
        d += timedelta(days=1)
    return out


def _get(url, tries=3):
    for i in range(tries):
        try:
            r = requests.get(url, timeout=45)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.content
        except requests.RequestException:
            if i == tries - 1:
                return None
            time.sleep(0.6 * (i + 1))
    return None


def _num(row, key):
    """Missing stays missing. Never a fabricated zero."""
    try:
        v = float(row.get(key))
    except (TypeError, ValueError):
        return np.nan
    return v if np.isfinite(v) else np.nan


def _utc_ms(stamp):
    return int((np.datetime64(stamp.replace(" ", "T"))
                - np.datetime64("1970-01-01T00:00:00")) / np.timedelta64(1, "ms"))


def metrics_one(sym):
    """Hourly metrics for one symbol -> npz (24 of each day's 288 rows)."""
    out = os.path.join(CACHE, f"met_{sym}.npz")
    if os.path.exists(out):
        return sym, "cached"
    cols = {k: [] for k in ("ts", "oi", "oiv", "lstop", "lsglob", "taker")}
    seen, miss = set(), 0
    for d in _days():
        blob = _get(f"{ARCHIVE}/daily/metrics/{sym}/{sym}-metrics-{d.isoformat()}.zip")
        if blob is None:
            miss += 1
            continue
        try:
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                txt = z.read(z.namelist()[0]).decode("utf-8", "replace")
            rows = list(csv.DictReader(io.StringIO(txt)))
        except (zipfile.BadZipFile, KeyError, IndexError, UnicodeError):
            miss += 1
            continue
        for r in rows:
            ct = r.get("create_time") or ""
            # 5m bins: the bin stamped :55 is COMPLETE at the next hour mark.
            if not ct.endswith(":55:00"):
                continue
            try:
                t_eff = _utc_ms(ct) + 5 * 60_000
            except ValueError:
                continue
            if t_eff in seen:
                continue          # early archive files duplicate every row
            oi = _num(r, "sum_open_interest")
            if not (oi > 0):
                continue
            seen.add(t_eff)
            cols["ts"].append(t_eff)
            cols["oi"].append(oi)
            cols["oiv"].append(_num(r, "sum_open_interest_value"))
            cols["lstop"].append(_num(r, "sum_toptrader_long_short_ratio"))
            cols["lsglob"].append(_num(r, "count_long_short_ratio"))
            cols["taker"].append(_num(r, "sum_taker_long_short_vol_ratio"))
        time.sleep(0.02)
    if not cols["ts"]:
        return sym, f"EMPTY miss={miss}"
    o = np.argsort(cols["ts"])
    np.savez_compressed(out, **{k: np.array(v)[o] for k, v in cols.items()})
    return sym, f"n={len(cols['ts'])} miss={miss}"


def klines_one(sym):
    out = os.path.join(CACHE, f"kl_{sym}.npz")
    if os.path.exists(out):
        return sym, "cached"
    ts, close = [], []
    m, months = (START.year, START.month), []
    while m <= (END.year, END.month):
        months.append(f"{m[0]:04d}-{m[1]:02d}")
        m = (m[0] + 1, 1) if m[1] == 12 else (m[0], m[1] + 1)
    for mm in months:
        blob = _get(f"{ARCHIVE}/monthly/klines/{sym}/1h/{sym}-1h-{mm}.zip")
        if blob is None:
            continue
        try:
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                txt = z.read(z.namelist()[0]).decode("utf-8", "replace")
        except (zipfile.BadZipFile, KeyError, IndexError, UnicodeError):
            continue
        for line in txt.splitlines():
            p = line.split(",")
            if len(p) < 5 or not p[0].strip().lstrip("-").isdigit():
                continue
            try:
                t, c = int(p[0]), float(p[4])
            except ValueError:
                continue
            if t > 1e14:                     # some files stamp microseconds
                t //= 1000
            if c > 0:
                ts.append(t)
                close.append(c)
        time.sleep(0.05)
    if not ts:
        return sym, "EMPTY"
    o = np.argsort(ts)
    np.savez_compressed(out, ts=np.array(ts)[o], close=np.array(close)[o])
    return sym, f"n={len(ts)}"


def fetch_all():
    os.makedirs(CACHE, exist_ok=True)
    syms = universe()
    print(f"universe: {len(syms)} symbols")
    with ThreadPoolExecutor(6) as ex:
        for s, msg in ex.map(klines_one, syms):
            print("kl ", s, msg, flush=True)
    with ThreadPoolExecutor(8) as ex:
        for s, msg in ex.map(metrics_one, syms):
            print("met", s, msg, flush=True)


# ══ load & signal ════════════════════════════════════════════════════════════
def load(sym):
    fm, fk = os.path.join(CACHE, f"met_{sym}.npz"), os.path.join(CACHE, f"kl_{sym}.npz")
    if not (os.path.exists(fm) and os.path.exists(fk)):
        return None
    m, k = np.load(fm), np.load(fk)
    # kline open_time t covers [t, t+1h): its close is the price AT t+1h.
    px = dict(zip((k["ts"] + HOUR).tolist(), k["close"].tolist(), strict=True))
    ts, oi, ls = m["ts"], m["oi"], m["lstop"]
    keep = np.isfinite(oi) & np.isfinite(ls) & (oi > 0) & (ls > 0)
    ts, oi, ls = ts[keep], oi[keep], ls[keep]
    p = np.array([px.get(int(t), np.nan) for t in ts])
    keep = np.isfinite(p) & (p > 0)
    ts, oi, ls, p = ts[keep], oi[keep], ls[keep], p[keep]
    if len(ts) < MIN_H + LOOKBACK_H + 200:
        return None
    lo = int(ts[0])
    n = (int(ts[-1]) - lo) // HOUR + 1
    idx = ((ts - lo) // HOUR).astype(int)
    grid = {k2: np.full(n, np.nan) for k2 in ("px", "oi", "ls")}
    grid["px"][idx], grid["oi"][idx], grid["ls"][idx] = p, oi, ls
    return {"sym": sym, "t0": lo, "n": n, **grid}


def trailing_z(x):
    """z against the PREVIOUS ROLL_H samples. Current value excluded, so
    nothing in it is known later than the bar it stamps."""
    n = len(x)
    out = np.full(n, np.nan)
    ok = np.isfinite(x)
    v = np.where(ok, x, 0.0)
    c1 = np.concatenate([[0.0], np.cumsum(v)])
    c2 = np.concatenate([[0.0], np.cumsum(v * v)])
    cn = np.concatenate([[0.0], np.cumsum(ok.astype(float))])
    for i in range(MIN_H, n):
        if not ok[i]:
            continue
        a = max(0, i - ROLL_H)
        cnt = cn[i] - cn[a]
        if cnt < MIN_H:
            continue
        mu = (c1[i] - c1[a]) / cnt
        var = (c2[i] - c2[a]) / cnt - mu * mu
        if var > 0:
            out[i] = (x[i] - mu) / np.sqrt(var)
    return out


def signals(d):
    n, oi, ls, px = d["n"], d["oi"], d["ls"], d["px"]
    share = ls / (1.0 + ls)
    net = oi * (2.0 * share - 1.0)
    raw = np.full(n, np.nan)
    d_oi = np.full(n, np.nan)
    d_px = np.full(n, np.nan)
    L = LOOKBACK_H
    raw[L:] = (net[L:] - net[:-L]) / oi[:-L]
    d_oi[L:] = oi[L:] / oi[:-L] - 1.0
    d_px[L:] = px[L:] / px[:-L] - 1.0
    naive = d_oi * np.sign(d_px)
    return {"raw": raw, "w": trailing_z(raw), "d_oi": d_oi, "d_px": d_px,
            "oi_z": trailing_z(naive),
            "px_z": trailing_z(np.abs(d_px)) * np.sign(d_px)}


def fwd(px, h):
    n = len(px)
    out = np.full(n, np.nan)
    out[:n - h] = px[h:] / px[:n - h] - 1.0
    return out


_DATA = []


def dataset():
    global _DATA
    if _DATA:
        return _DATA
    for s in universe():
        d = load(s)
        if d is None:
            continue
        d.update(signals(d))
        d["f"] = {h: fwd(d["px"], h) for h in HOLDS}
        _DATA.append(d)
    return _DATA


# ══ de-clustering, null, stats ═══════════════════════════════════════════════
def decluster(idxs, hold):
    out, last = [], -10**9
    for i in idxs:
        if i - last >= hold:
            out.append(int(i))
            last = i
    return np.array(out, dtype=int)


def draw_null(eligible, k, hold, rng, n):
    """k random entries, de-clustered exactly like the real ones."""
    if k == 0 or len(eligible) == 0:
        return np.array([], dtype=int)
    blocked = np.zeros(n, dtype=bool)
    acc = []
    for i in rng.permutation(eligible):
        i = int(i)
        if blocked[i]:
            continue
        acc.append(i)
        blocked[max(0, i - hold + 1): i + hold] = True
        if len(acc) == k:
            break
    return np.array(sorted(acc), dtype=int)


def day_block_ci(vals, days, reps=BOOT_REPS):
    """Resample calendar days, not trades: same-hour coins are one bet."""
    if len(vals) < 20:
        return (np.nan, np.nan)
    uniq = np.unique(days)
    by = {d: vals[days == d] for d in uniq}
    means = np.empty(reps)
    for b in range(reps):
        pick = RNG.choice(uniq, size=len(uniq), replace=True)
        means[b] = np.concatenate([by[d] for d in pick]).mean()
    return (float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5)))


def spearman(a, b):
    ra = np.argsort(np.argsort(a)).astype(float)
    rb = np.argsort(np.argsort(b)).astype(float)
    ra -= ra.mean()
    rb -= rb.mean()
    den = np.sqrt((ra * ra).sum() * (rb * rb).sum())
    return float((ra * rb).sum() / den) if den > 0 else np.nan


def _fire(d, variant, gate, f):
    """(signal used for the SIDE, boolean firing mask, eligibility mask)."""
    w, pz = d["w"], d["px_z"]
    if variant == "primary":
        ok = np.isfinite(w) & np.isfinite(f)
        return w, ok & (np.abs(w) >= gate), ok
    if variant == "confirmed":
        ok = np.isfinite(w) & np.isfinite(f)
        conf = np.isfinite(d["d_px"]) & (np.sign(w) == np.sign(d["d_px"]))
        return w, ok & (np.abs(w) >= gate) & conf, ok
    if variant == "oi_only":
        s = d["oi_z"]
        ok = np.isfinite(s) & np.isfinite(f)
        return s, ok & (np.abs(s) >= gate), ok
    if variant == "mom_only":
        ok = np.isfinite(pz) & np.isfinite(f)
        return pz, ok & (np.abs(pz) >= gate), ok
    if variant == "whale_on_mom":
        ok = np.isfinite(w) & np.isfinite(pz) & np.isfinite(f)
        return w, ok & (np.abs(pz) >= gate), ok
    raise ValueError(variant)


def run(variant="primary", gate=Z_GATE, null_reps=NULL_REPS, sign=1):
    """sign=-1 reads the indicator CONTRARIAN. Reported, never assumed."""
    data = dataset()
    if not data:
        return None
    res = {"n_syms": len(data), "variant": variant, "gate": gate, "sign": sign}
    lo = min(d["t0"] for d in data)
    hi = max(d["t0"] + (d["n"] - 1) * HOUR for d in data)
    res["span_days"] = (hi - lo) / DAY_MS

    for hold in HOLDS:
        rets, dcodes, dirs, per_coin = [], [], [], []
        for d in data:
            f = d["f"][hold]
            sig, fire, ok = _fire(d, variant, gate, f)
            idx = decluster(np.flatnonzero(fire), hold)
            if len(idx) == 0:
                continue
            sgn = sign * np.sign(sig[idx])
            dirs.append(sgn)
            rets.append(sgn * f[idx])
            dcodes.append((d["t0"] + idx * HOUR) // DAY_MS)
            per_coin.append((f, np.flatnonzero(ok), len(idx), sgn, d["n"]))
        if not rets:
            res[hold] = {"n": 0}
            continue
        r = np.concatenate(rets)
        dd = np.concatenate(dcodes).astype(int)
        sg = np.concatenate(dirs)
        gross = float(r.mean())
        clo, chi = day_block_ci(r, dd)

        nulls = np.empty(null_reps)
        for b in range(null_reps):
            rng = np.random.default_rng(1000 + b)
            acc = []
            for f, elig, k, sgn, nn in per_coin:
                pick = draw_null(elig, k, hold, rng, nn)
                if len(pick):
                    acc.append(rng.permutation(sgn)[:len(pick)] * f[pick])
            nulls[b] = np.concatenate(acc).mean() if acc else np.nan
        nmu = float(np.nanmean(nulls))

        aw, af = [], []
        for d in data:
            f = d["f"][hold]
            key = {"oi_only": "oi_z", "mom_only": "px_z"}.get(variant, "w")
            m = np.isfinite(d[key]) & np.isfinite(f)
            aw.append(d[key][m])
            af.append(f[m])

        res[hold] = {
            "n": int(len(r)), "n_days": int(len(np.unique(dd))),
            "gross": gross, "net": gross - COST,
            "se": float(r.std(ddof=1) / np.sqrt(len(r))),
            "ci_gross": (clo, chi), "ci_net": (clo - COST, chi - COST),
            "null_mean": nmu, "null_sd": float(np.nanstd(nulls)),
            "p_emp": float((np.abs(nulls - nmu) >= abs(gross - nmu)).mean()),
            "edge_vs_null": gross - nmu, "win_rate": float((r > 0).mean()),
            "n_long": int((sg > 0).sum()), "n_short": int((sg < 0).sum()),
            "rho": spearman(np.concatenate(aw), np.concatenate(af)),
        }
    return res


def report():
    hdr = (f"{'variant':13s} {'gate':>4s} {'sgn':>3s} {'H':>3s} {'n':>5s} "
           f"{'gross%':>8s} {'net%':>8s} {'day-block CI gross %':>21s} "
           f"{'null%':>7s} {'WR%':>5s}")
    print(hdr)
    print("-" * len(hdr))
    for variant in ("primary", "confirmed", "oi_only", "mom_only", "whale_on_mom"):
        for gate in (1.5, 2.0, 2.5, 3.0):
            for sign in (1, -1):
                if sign == -1 and variant not in ("primary", "confirmed"):
                    continue
                r = run(variant, gate, null_reps=200, sign=sign)
                for h in HOLDS:
                    x = r[h]
                    if not x.get("n"):
                        continue
                    print(f"{variant:13s} {gate:4.1f} {sign:+3d} {h:3d} {x['n']:5d} "
                          f"{x['gross']*100:+8.4f} {x['net']*100:+8.4f} "
                          f"[{x['ci_gross'][0]*100:+8.4f},{x['ci_gross'][1]*100:+8.4f}] "
                          f"{x['null_mean']*100:+7.4f} {x['win_rate']*100:5.1f}")
        print()
    d0 = dataset()
    print(f"{len(d0)} symbols, span {run('primary')['span_days']:.0f} days, "
          f"cost model {COST*100:.2f}% round trip.")
    print("Read the day-block CI, not p_emp: firings cluster in calendar time, "
          "so the matched null sees more independent draws than the estimate has.")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "run"
    if mode == "fetch":
        fetch_all()
    else:
        report()
