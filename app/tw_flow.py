"""🇹🇼 台股資金流向 — the one market where "money moved" is a RECORD, not a proxy.

flow_board measures three markets and they are not the same quantity, which is
why each one says what it is:

    crypto   Δ(open-interest contracts) × price. Real, derived — positions that
             demonstrably opened or closed, valued where they did.
    US       the Chaikin Money Flow numerator in dollars. A PROXY built from
             tape, because no free feed of US fund flows exists.
    台股     三大法人買賣超股數 × 收盤價. Not derived and not a proxy: the TWSE
             files, every trading day, exactly how many shares the foreign
             institutions, the investment trusts and the dealers bought and
             sold in each stock. This is the number the other two are trying
             to estimate.

So this is the only board here entitled to the words 法人買超, and flow_board's
own docstring says as much — "the Taiwanese board this design borrows from can
only show it because the TWSE files it daily".

── WHAT IS JOINED ──────────────────────────────────────────────────────────
    T86       per stock, 三大法人買賣超股數 (SHARES, signed)
    MI_INDEX  per stock, that day's 收盤價 and 漲跌價差
    t187ap03_L  per company, 產業別 (a TWSE industry code)

Shares × close, because the filing is in shares and a share count is not money:
a million shares of a 20 dollar stock and a million of a 2,000 dollar stock are
two orders of magnitude apart, and summing the raw counts would rank the
cheapest sector first every single day.

── WHY IT CACHES PER DAY ───────────────────────────────────────────────────
Both TWSE endpoints are per-date and the past does not change, so a day once
fetched is never fetched again. A cold build costs two requests per trading
day; from then on it is two requests when a new session closes and none
otherwise. The alternative — refetching a month every half hour — is how a
polite public endpoint starts refusing.

⚠️ ONLY CLOSED SESSIONS. TWSE publishes T86 after the close, and asking for
today before then returns 很抱歉，沒有符合條件的資料 rather than a partial
figure — which is the right behaviour and the reason this never reads a
half-finished day.
"""
import paths
import atomic_io
import datetime as dt
import json
import os
import time
import urllib.request

_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_FILE = paths.data("tw_flow_cache.json")

DAYS = int(os.getenv("TW_FLOW_DAYS", "30"))
MIN_MEMBERS = int(os.getenv("TW_FLOW_MIN_MEMBERS", "3"))
PACE_SEC = float(os.getenv("TW_FLOW_PACE_SEC", "0.6"))
TIMEOUT = float(os.getenv("TW_FLOW_TIMEOUT", "25"))
_UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
       "Referer": "https://www.twse.com.tw/"}

T86_URL = ("https://www.twse.com.tw/rwd/zh/fund/T86"
           "?date={d}&selectType=ALL&response=json")
PRICE_URL = ("https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
             "?date={d}&type=ALLBUT0999&response=json")
# 除權除息, so an ex-dividend day is measured from the right price. See the
# block in fetch_day — this is the difference between "did not move" and
# "fell 1%" on every dividend-paying ETF in Taiwan.
EXRIGHT_URL = ("https://www.twse.com.tw/rwd/zh/exRight/TWT49U"
               "?startDate={d}&endDate={d}&response=json")
INFO_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"

# TWSE's published industry classification. A curated map, like sectors.py's —
# the filing carries the CODE only. tests/test_tw_flow.py checks it against
# live bellwethers (2330 半導體, 2603 航運, 2882 金融保險, 1101 水泥), so a
# wrong or drifted entry fails loudly rather than quietly filing TSMC under
# cement.
INDUSTRY = {
    "01": ("水泥工業", "Cement"), "02": ("食品工業", "Food"),
    "03": ("塑膠工業", "Plastics"), "04": ("紡織纖維", "Textiles"),
    "05": ("電機機械", "Electrical Machinery"),
    "06": ("電器電纜", "Electrical & Cable"),
    "08": ("玻璃陶瓷", "Glass & Ceramics"), "09": ("造紙工業", "Paper"),
    "10": ("鋼鐵工業", "Steel"), "11": ("橡膠工業", "Rubber"),
    "12": ("汽車工業", "Automobile"), "14": ("建材營造", "Construction"),
    "15": ("航運業", "Shipping"), "16": ("觀光餐旅", "Tourism"),
    "17": ("金融保險", "Financials"), "18": ("貿易百貨", "Retail & Trading"),
    "19": ("綜合", "Conglomerates"), "20": ("其他", "Other"),
    "21": ("化學工業", "Chemicals"), "22": ("生技醫療", "Biotech & Medical"),
    "23": ("油電燃氣", "Oil, Gas & Electricity"),
    "24": ("半導體業", "Semiconductors"),
    "25": ("電腦及週邊", "Computers & Peripherals"),
    "26": ("光電業", "Optoelectronics"),
    "27": ("通信網路", "Communications"),
    "28": ("電子零組件", "Electronic Components"),
    "29": ("電子通路", "Electronics Distribution"),
    "30": ("資訊服務", "Information Services"),
    "31": ("其他電子", "Other Electronics"),
    "32": ("文化創意", "Cultural & Creative"),
    "33": ("農業科技", "Agricultural Technology"),
    "34": ("電子商務", "E-commerce"),
    "35": ("綠能環保", "Green Energy & Environment"),
    "36": ("數位雲端", "Digital & Cloud"),
    "37": ("運動休閒", "Sports & Leisure"),
    "38": ("居家生活", "Home & Living"),
    "80": ("管理股票", "Managed Stocks"),
}


def _get(url: str):
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.load(r)


def _num(s):
    """TWSE prints thousands separators, em dashes and empty cells."""
    if s is None:
        return None
    t = str(s).replace(",", "").replace("+", "").strip()
    if t in ("", "--", "---", "X", "N/A"):
        return None
    try:
        return float(t)
    except ValueError:
        return None


def load_cache(path: str = None) -> dict:
    try:
        with open(path or CACHE_FILE, encoding="utf-8") as f:
            d = json.load(f) or {}
    except Exception:  # noqa: BLE001 — a missing cache is an empty one
        return {"days": {}, "industry": {}, "industry_ts": 0}
    d.setdefault("days", {})
    d.setdefault("industry", {})
    d.setdefault("industry_ts", 0)
    return d


def save_cache(cache: dict, path: str = None) -> None:
    p = path or CACHE_FILE
    tmp = atomic_io.tmp_path(p)
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
        os.replace(tmp, p)
    except Exception as exc:  # noqa: BLE001 — a cache write never breaks a board
        print(f"[tw_flow] cache save failed: {exc}")


def industry_map(cache: dict = None, now: float = None, force: bool = False) -> dict:
    """{code: industry_code}. Refreshed weekly — listings change slowly."""
    now = now if now is not None else time.time()
    cache = load_cache() if cache is None else cache
    if (not force and cache.get("industry")
            and now - float(cache.get("industry_ts") or 0) < 7 * 86400):
        return cache["industry"]
    rows = _get(INFO_URL)
    out = {}
    for r in rows or []:
        code = str(r.get("公司代號") or "").strip()
        ind = str(r.get("產業別") or "").strip()
        if code and ind:
            out[code] = ind
    if out:
        cache["industry"] = out
        cache["industry_ts"] = now
    return cache.get("industry") or {}


def fetch_day(day: str) -> dict:
    """{"rows": {code: [net_shares, close, change]}, "names": {code: 證券名稱}}
    for one YYYYMMDD. Empty rows if not a trading day — TWSE answers
    沒有符合條件的資料 rather than a partial day."""
    t86 = _get(T86_URL.format(d=day))
    if str(t86.get("stat") or "") != "OK" or not t86.get("data"):
        return {"rows": {}, "names": {}}
    fields = t86.get("fields") or []
    try:
        i_code = fields.index("證券代號")
        i_net = fields.index("三大法人買賣超股數")
    except ValueError:
        # The filing's columns changed. Guessing an index here would attribute
        # one institution's number to another, so this reports nothing.
        return {"rows": {}, "names": {}}
    # 證券名稱 rides along so the board can say 台積電 rather than 2330. A
    # bare code is not a name to anyone who does not already know the market.
    i_name = fields.index("證券名稱") if "證券名稱" in fields else None
    net, names = {}, {}
    for row in t86["data"]:
        code = str(row[i_code]).strip()
        v = _num(row[i_net])
        if code and v is not None:
            net[code] = v
            if i_name is not None:
                nm = str(row[i_name]).strip()
                if nm:
                    names[code] = nm

    time.sleep(PACE_SEC)
    px = _get(PRICE_URL.format(d=day))
    table = None
    for t in (px.get("tables") or []):
        if "收盤價" in (t.get("fields") or []):
            table = t
            break
    if not table:
        return {"rows": {}, "names": {}}
    pf = table["fields"]
    j_code, j_close = pf.index("證券代號"), pf.index("收盤價")
    j_chg = pf.index("漲跌價差") if "漲跌價差" in pf else None
    j_sign = pf.index("漲跌(+/-)") if "漲跌(+/-)" in pf else None

    # ── 除權除息: TWSE PRINTS 0.00 AND MEANS "NOT APPLICABLE" ──────────────
    # On an ex-dividend day the 漲跌(+/-) cell is "X" and 漲跌價差 is filed as
    # 0.00 — a placeholder, not a reading. Passed through it says the stock did
    # not move, on exactly the days it moved for a reason. Measured over one
    # week of the real board: 42 rows, every one a dividend payer, and 00918
    # was the clearest — prev close 36.25, ex-dividend reference 34.50, close
    # 34.15. The honest answer is −1.01% against the reference. Reading the
    # placeholder gives 0.00%; differencing the closes gives −5.79% and calls a
    # dividend a crash. Both are wrong, and this repo has paid for the second
    # one before ([[tw-corporate-action-blind]]).
    ref = {}
    try:
        time.sleep(PACE_SEC)
        xr = _get(EXRIGHT_URL.format(d=day))
        xf = xr.get("fields") or []
        if "股票代號" in xf and "除權息參考價" in xf:
            a, b = xf.index("股票代號"), xf.index("除權息參考價")
            for r in xr.get("data") or []:
                v = _num(r[b])
                if v:
                    ref[str(r[a]).strip()] = v
    except Exception as exc:  # noqa: BLE001 — no filing = report unknown, not 0
        print(f"[tw_flow] {day} ex-rights: {str(exc)[:60]}")

    out = {}
    for row in table.get("data") or []:
        code = str(row[j_code]).strip()
        if code not in net:
            continue
        close = _num(row[j_close])
        if not close:
            continue
        sign = str(row[j_sign]) if j_sign is not None else ""
        chg = _num(row[j_chg]) if j_chg is not None else None
        if "X" in sign:
            # Ex-dividend. Measure from the reference price the exchange itself
            # set; without that filing the move is UNKNOWN, which is a thing
            # this row is allowed to say and 0.00 is not.
            r0 = ref.get(code)
            chg = (close - r0) if r0 else None
        elif chg is not None and "green" in sign:
            # The sign lives in an HTML colour, not the number — and Taiwan
            # colours a rise RED, so this is not the Western convention.
            chg = -chg
        out[code] = [net[code], close, chg]
    return {"rows": out, "names": names}


def trading_days(n: int, now=None) -> list:
    """The last `n` calendar weekdays, newest last. Holidays are not filtered:
    fetch_day returns {} for them and they drop out on their own, which needs
    no calendar to maintain and cannot go stale."""
    now = now or dt.datetime.now()
    days, d = [], now.date()
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d.strftime("%Y%m%d"))
        d -= dt.timedelta(days=1)
    return sorted(days)


def refresh(days: int = None, now=None, cache: dict = None,
            max_fetch: int = None) -> dict:
    """Fill the cache for any missing trading day. The past never changes, so
    a day once fetched is never fetched again."""
    days = DAYS if days is None else days
    cache = load_cache() if cache is None else cache
    want = trading_days(days, now)
    got = cache["days"]
    fetched = 0
    for day in want:
        if day in got:
            continue
        if max_fetch is not None and fetched >= max_fetch:
            break
        try:
            res = fetch_day(day)
            got[day] = res.get("rows") or {}
            # Names live once at the top level, not per day: they do not
            # change daily and repeating them 30× would bloat the cache.
            # Only codes with an industry can ever appear as a member, and
            # T86 lists every warrant on the exchange — keeping all 18,377
            # of them tripled the cache file for names nothing can render.
            if res.get("names"):
                ind = cache.get("industry") or {}
                cache.setdefault("names", {}).update(
                    {c: n for c, n in res["names"].items() if c in ind})
            fetched += 1
        except Exception as exc:  # noqa: BLE001 — one bad day never stops the rest
            print(f"[tw_flow] {day}: {str(exc)[:70]}")
            continue
        time.sleep(PACE_SEC)
    # Forget days that have rolled out of the window, so the file stays bounded.
    for day in list(got):
        if day < want[0]:
            got.pop(day, None)
    if fetched:
        save_cache(cache)
    return cache


def collect_tw(days: int = None, now=None, cache: dict = None) -> dict:
    """The board shape flow_board expects: days + per-industry flow/ret/members.

    FLOW IS A SUM, RETURN IS A MEDIAN — the same split flow_board applies to
    the other two markets. 400 億 into one semiconductor name and 400 億 spread
    over ten of them are the same 400 億 arriving; but one stock limit-up must
    not paint its whole industry green.
    """
    days = DAYS if days is None else days
    cache = load_cache() if cache is None else cache
    ind = cache.get("industry") or {}
    names = cache.get("names") or {}
    have = {d: v for d, v in (cache.get("days") or {}).items() if v}
    dates = sorted(have)[-days:]
    if not dates or not ind:
        return {"days": [], "sectors": {}, "universe": 0, "unmapped": 0,
                "scanned": 0}

    buckets, unmapped, scanned = {}, set(), set()
    for day in dates:
        for code, row in have[day].items():
            scanned.add(code)
            key = ind.get(code)
            if not key or key not in INDUSTRY:
                unmapped.add(code)
                continue
            net, close = row[0], row[1]
            chg = row[2] if len(row) > 2 else None
            prev = close - chg if (chg is not None and close is not None) else None
            ret = (chg / prev * 100.0) if (prev and prev > 0) else None
            buckets.setdefault(key, {}).setdefault(day, []).append(
                (code, net * close, ret))

    def _median(xs):
        s = sorted(x for x in xs if x is not None)
        if not s:
            return None
        n = len(s)
        return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0

    sectors = {}
    for key, by_day in buckets.items():
        members = {c for rows in by_day.values() for c, _f, _r in rows}
        if len(members) < MIN_MEMBERS:
            continue
        zh, en = INDUSTRY[key]
        flow = [round(sum(f for _c, f, _r in by_day[d])) if d in by_day else None
                for d in dates]
        ret = [(round(_median([r for _c, _f, r in by_day[d]]), 3)
                if d in by_day and _median([r for _c, _f, r in by_day[d]]) is not None
                else None) for d in dates]
        last = by_day.get(dates[-1]) or []
        sectors[zh] = {
            "flow": flow, "ret": ret, "n": len(members),
            "sector_en": en, "code": key,
            # The names behind the number, biggest net buy first — the same
            # question 板塊 provoked and did not answer.
            "members": [{"code": c, "name": names.get(c, ""),
                         "flow": round(f), "change_pct": r}
                        for c, f, r in sorted(last, key=lambda x: -x[1])[:25]],
        }
    return {"days": [f"{d[:4]}-{d[4:6]}-{d[6:]}" for d in dates],
            "sectors": sectors, "universe": len(scanned),
            "unmapped": len(unmapped), "scanned": len(scanned)}


def tick(days: int = None, now=None, max_fetch: int = None) -> dict:
    """Refresh the cache, then aggregate. Safe to call on the scanner's loop."""
    cache = load_cache()
    try:
        industry_map(cache, now=now)
    except Exception as exc:  # noqa: BLE001 — a stale map still classifies
        print(f"[tw_flow] industry map: {str(exc)[:70]}")
    cache = refresh(days=days, now=now, cache=cache, max_fetch=max_fetch)
    save_cache(cache)
    return collect_tw(days=days, now=now, cache=cache)
