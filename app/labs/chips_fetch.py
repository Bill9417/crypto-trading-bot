"""籌碼集中度 data pull — whale vs retail positioning, from the public archive.

The live /futures/data endpoints keep only 30 days (measured 2026-09-07:
startTime older than ~31d returns HTTP 400 -1130), which is not enough window
to say anything. The same series exist for ~6 years at 5m resolution in the
Binance public archive, which nothing else in this repo uses:

    data.binance.vision/data/futures/um/daily/metrics/{SYM}/{SYM}-metrics-Y-M-D.zip
      create_time, symbol, sum_open_interest, sum_open_interest_value,
      count_toptrader_long_short_ratio, sum_toptrader_long_short_ratio,
      count_long_short_ratio, sum_taker_long_short_vol_ratio

Two columns matter here:
    sum_toptrader_long_short_ratio  = topLongShortPositionRatio   ("whales",
                                      top traders weighted BY POSITION SIZE)
    count_long_short_ratio          = globalLongShortAccountRatio ("the crowd",
                                      every account weighted equally)

ALIGNMENT, and it is load-bearing: an archive row stamped t is complete at
t+5m. The reading used for a decision at hour H is therefore the row stamped
H-5m. Getting this wrong injects exactly one bin of lookahead. Verified against
the live API in-window: whale/crowd long shares match to 5e-5 (the archive
carries 8 dp, the API 4).

Prices are 1h kline OPENs, so entry and exit are prices that existed at the
instant of the decision, not closes of the bar the decision was made in.

Writes $CHIPS_DIR/panel.npz — per symbol, columns:
    ts(ms) | whale_long_share | crowd_long_share | spread | fwd4h | fwd24h

Re-running does not refetch: every archive file is cached on disk.
"""
import datetime as dt
import glob
import io
import json
import os
import sys
import tempfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import requests

DIR = os.getenv("CHIPS_DIR", os.path.join(tempfile.gettempdir(), "chips"))
RAW = os.path.join(DIR, "raw")
PANEL = os.path.join(DIR, "panel.npz")
BASE = "https://data.binance.vision/data/futures/um"
HOUR = 3600_000
HOLDS = (4, 24)

DAYS = int(os.getenv("CHIP_DAYS", "240"))
NSYM = int(os.getenv("CHIP_NSYM", "40"))
END = dt.date.fromisoformat(os.getenv("CHIP_END", "2026-09-06"))
START = END - dt.timedelta(days=DAYS - 1)

_lock = threading.Lock()
_n = [0, 0]


# ── universe ────────────────────────────────────────────────────────────────
def universe() -> list:
    """Top NSYM USDT perps by 24h quote volume, listed >=30d before START.

    This is picked on TODAY's volume, so it is survivor-selected: a coin that
    died is not here. That bias is real and is exactly what the matched null in
    chips_lab.py absorbs — the null draws random hours from these same coins.
    """
    p = os.path.join(DIR, "universe.json")
    if os.path.exists(p):
        return json.load(open(p))
    os.makedirs(DIR, exist_ok=True)
    t = requests.get("https://fapi.binance.com/fapi/v1/ticker/24hr", timeout=20).json()
    ei = requests.get("https://fapi.binance.com/fapi/v1/exchangeInfo", timeout=20).json()
    info = {s["symbol"]: s for s in ei["symbols"]}
    cutoff = dt.datetime.combine(START, dt.time(), dt.UTC).timestamp() * 1000
    rows = []
    for r in t:
        s = r["symbol"]
        i = info.get(s)
        if not s.endswith("USDT") or not i:
            continue
        if i.get("status") != "TRADING" or i.get("contractType") != "PERPETUAL":
            continue
        od = i.get("onboardDate")
        if not od or od > cutoff - 30 * 86400_000:
            continue
        rows.append((float(r["quoteVolume"]), s))
    rows.sort(reverse=True)
    syms = [s for _, s in rows[:NSYM]]
    json.dump(syms, open(p, "w"))
    return syms


# ── download ────────────────────────────────────────────────────────────────
def _grab(url: str, dest: str) -> bool:
    for _ in range(3):
        try:
            r = requests.get(url, timeout=30)
        except Exception:                     # noqa: BLE001
            time.sleep(1.0)
            continue
        if r.status_code == 404:
            open(dest + ".404", "w").close()  # remembered, so it is not retried
            return False
        if r.status_code == 200:
            try:
                z = zipfile.ZipFile(io.BytesIO(r.content))
            except zipfile.BadZipFile:
                time.sleep(0.5)
                continue
            with open(dest, "wb") as f:
                f.write(z.read(z.namelist()[0]))
            return True
        time.sleep(0.8)
    return False


def _job(args):
    url, dest = args
    if os.path.exists(dest) or os.path.exists(dest + ".404"):
        with _lock:
            _n[0] += 1
        return
    ok = _grab(url, dest)
    with _lock:
        _n[0] += 1
        _n[1] += 0 if ok else 1
        if _n[0] % 500 == 0:
            print(f"  {_n[0]} files ({_n[1]} missing)", flush=True)
    time.sleep(0.02)


def download(syms: list) -> None:
    jobs = []
    for s in syms:
        d = os.path.join(RAW, "metrics", s)
        os.makedirs(d, exist_ok=True)
        for i in range(DAYS):
            day = START + dt.timedelta(days=i)
            jobs.append((f"{BASE}/daily/metrics/{s}/{s}-metrics-{day}.zip",
                         os.path.join(d, f"{day}.csv")))
        k = os.path.join(RAW, "klines", s)
        os.makedirs(k, exist_ok=True)
        m = dt.date(START.year, START.month, 1)
        while m <= dt.date(END.year, END.month, 1):        # whole months
            jobs.append((f"{BASE}/monthly/klines/{s}/1h/{s}-1h-{m:%Y-%m}.zip",
                         os.path.join(k, f"{m:%Y-%m}.csv")))
            m = dt.date(m.year + (m.month == 12), m.month % 12 + 1, 1)
        d0 = dt.date(END.year, END.month, 1)               # current part-month
        while d0 <= END + dt.timedelta(days=1):
            jobs.append((f"{BASE}/daily/klines/{s}/1h/{s}-1h-{d0}.zip",
                         os.path.join(k, f"d{d0}.csv")))
            d0 += dt.timedelta(days=1)
    print(f"{len(jobs)} archive files")
    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(_job, jobs))
    print(f"  {_n[0]} attempted, {_n[1]} missing")


# ── parse ───────────────────────────────────────────────────────────────────
def _metrics(sym: str) -> pd.DataFrame:
    cols = ["create_time", "sum_toptrader_long_short_ratio",
            "count_long_short_ratio"]
    parts = []
    for p in sorted(glob.glob(os.path.join(RAW, "metrics", sym, "*.csv"))):
        try:
            parts.append(pd.read_csv(p, usecols=cols))
        except Exception:                     # noqa: BLE001
            continue
    if not parts:
        return pd.DataFrame()
    d = pd.concat(parts, ignore_index=True)
    d["ts"] = (pd.to_datetime(d["create_time"], utc=True).dt.tz_localize(None)
               .astype("datetime64[ms]").astype("int64"))
    d = d.rename(columns={"sum_toptrader_long_short_ratio": "w",
                          "count_long_short_ratio": "r"})[["ts", "w", "r"]]
    # A blank or non-positive ratio is a MISSING reading. It is dropped, never
    # filled with a neutral 1.0 — this repo has shipped that bug five times.
    d = d.dropna()
    d = d[(d["w"] > 0) & (d["r"] > 0)]
    # Files before ~2021-06 repeat every row twice; dedupe on the stamp.
    return d.drop_duplicates("ts").sort_values("ts")


def _klines(sym: str) -> pd.DataFrame:
    parts = []
    for p in sorted(glob.glob(os.path.join(RAW, "klines", sym, "*.csv"))):
        try:
            d = pd.read_csv(p, usecols=["open_time", "open"]).rename(
                columns={"open_time": "ts"})
        except Exception:                     # noqa: BLE001
            try:
                d = pd.read_csv(p, header=None, usecols=[0, 1],
                                names=["ts", "open"])
            except Exception:                 # noqa: BLE001
                continue
        parts.append(d)
    if not parts:
        return pd.DataFrame()
    d = pd.concat(parts, ignore_index=True).dropna()
    d["ts"] = d["ts"].astype("int64")
    return d.drop_duplicates("ts").sort_values("ts")


def build(syms: list) -> dict:
    panel = {}
    for sym in syms:
        met, kl = _metrics(sym), _klines(sym)
        if met.empty or kl.empty:
            continue
        kl = kl[kl["ts"] % HOUR == 0]
        px = dict(zip(kl["ts"].to_numpy(), kl["open"].to_numpy(), strict=True))
        mw = dict(zip(met["ts"].to_numpy(), met["w"].to_numpy(), strict=True))
        mr = dict(zip(met["ts"].to_numpy(), met["r"].to_numpy(), strict=True))
        rows = []
        for h in kl["ts"].to_numpy():
            h = int(h)
            key = h - 5 * 60_000              # complete at h — see the header
            w, r, p0 = mw.get(key), mr.get(key), px.get(h)
            fwd = [px.get(h + k * HOUR) for k in HOLDS]
            if w is None or r is None or not p0 or any(f is None for f in fwd):
                continue                      # a gap is skipped, not filled
            ws, rs = w / (1.0 + w), r / (1.0 + r)
            rows.append((h, ws, rs, ws - rs,
                         fwd[0] / p0 - 1.0, fwd[1] / p0 - 1.0))
        if len(rows) > 500:
            panel[sym] = np.array(rows, dtype=np.float64)
        print(f"  {sym:14s} {len(rows):6d} coin-hours", flush=True)
    return panel


def main():
    syms = universe()
    print(f"universe n={len(syms)} · window {START} .. {END} ({DAYS} days)")
    download(syms)
    panel = build(syms)
    if not panel:
        print("no panel built")
        return 1
    np.savez_compressed(PANEL, **panel)
    n = sum(len(v) for v in panel.values())
    t0 = min(v[0, 0] for v in panel.values())
    t1 = max(v[-1, 0] for v in panel.values())
    print(f"{len(panel)} coins · {n} coin-hours · "
          f"{dt.datetime.fromtimestamp(t0/1000, dt.UTC):%Y-%m-%d} .. "
          f"{dt.datetime.fromtimestamp(t1/1000, dt.UTC):%Y-%m-%d} "
          f"({(t1-t0)/86400_000:.0f} days) -> {PANEL}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
