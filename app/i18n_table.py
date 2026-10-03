"""
🌐 中文 → English phrase table for the web UI.

WHY THIS EXISTS IN PYTHON. static/i18n.js already carried an English → 中文
dictionary, which was the whole job while the templates were written in
English. Most of this app is now authored in 中文, so that dictionary cannot
reach any of it — which is exactly why the pages read as a mixture rather than
as either language. This is the other direction.

Python rather than JS because the table needs to be MEASURED, not just
shipped: `coverage()` renders the real pages, collects every Chinese string
still on screen, and reports what is missing. "It looks mixed" is an opinion;
"41 strings on /market are untranslated" is a number, and it is the number
that makes finishing the job possible.

HOW IT IS APPLIED (see static/i18n.js): SUBSTRING replacement over text nodes,
longest key first. Not whole-string lookup — the rendered text is assembled at
runtime from fragments, '· 延遲 ' + 195 + 's', so the Chinese arrives glued to
numbers and an equality match finds none of it. Longest-first is what stops
'隧道' rewriting the inside of '隧道上方爆量'.

WHAT IS DELIBERATELY NOT TRANSLATED:
  · ticker symbols and trading vocabulary that is already English (LONG/SHORT,
    RSI, ATR, EMA, OI, R) — universal, and translating them would be worse
  · Taiwanese company names (中鋼, 南亞, 奇鋐, 智邦) — they are proper nouns,
    and an "English" version would be a different company to anyone checking
  · the 中文 label on the language toggle itself, which must stay 中文 in
    English mode or the button cannot say what it switches TO
"""

# ── card titles and page chrome ──────────────────────────────────────────────
TITLES = {
    "🎯 今日作戰室": "🎯 Today’s Desk", "今日作戰室": "Today’s Desk",
    "🧲 BTC 牽引力": "🧲 BTC’s Grip", "BTC 牽引力": "BTC’s Grip",
    "📮 警報追蹤": "📮 Alert Follow-Through", "警報追蹤": "Alert Follow-Through",
    # S5. Longer keys first is what the generator already guarantees, and it
    # is what stops the SUB entry '順勢' rewriting the inside of '順勢回檔'
    # — which it did, rendering the tab as "with trend回檔".
    "策略五 · 順勢回檔": "Strategy 5 · Trend Pullback",
    "順勢回檔": "Trend Pullback",
    "純紙上．不下單": "Paper only · no orders",
    "量到的數字": "What it measured",
    "實際紀錄": "Forward record",
    "🏆 綜合前三名 · 買 / 賣": "🏆 Top 3 Combined · Buy / Sell",
    "🏆 綜合前三名 買/賣": "🏆 Top 3 Combined Buy/Sell",
    "👀 每日觀察清單": "👀 Daily Watchlist",
    "🌊 隧道翻多": "🌊 Tunnel Reclaim",
    "📐 中樞": "📐 Pivot Range",
    "在這頁篩選幣種…": "Filter this board by coin…",
    "缠論結構 · 日線 · 市場現在站在哪":
        "Chan structure · daily · where the market stands",
    "中樞＝連續三段走勢重疊出來的價格區間，也就是市場真的待過的地方。不是誰挑的均線或回看天數。":
        "A pivot range is the band three consecutive swings overlap in — "
        "the price the market actually spent time at. Not a moving average "
        "or a lookback anyone picked.",
    "⚡ 隧道上方爆量": "⚡ Volume Thrust",
    "📦 供需區進場": "📦 Supply / Demand Zones",
    "🚀 壓力翻支撐": "🚀 Resistance→Support Flip",
    "🧩 板塊": "🧩 Sectors",
    # /strategies panel chrome. These are whole text nodes (a card <h2>, a
    # badge <span>), so they match as whole-node keys despite being short —
    # the 3-CJK substring rule only applies to keys used INSIDE a longer
    # string, and none of these are.
    "規則": "Rules", "即時狀況": "Live now", "執行方式": "How it executes",
    "全自動交易": "Fully automated", "全自動 · 反手": "Automated · reverses",
    "只發訊號": "Signals only", "已關閉": "Switched off",
    "日線": "Daily", "純紙上．永不下單": "Paper only · never trades",
    "Bybit 實盤": "Bybit live", "TV.pine 共振": "TV.pine agreement",
    "Bybit 實盤 · 每筆 100 USDT": "Bybit live · 100 USDT per trade",
    # 💧 資金流向 — the nav label and the page's own title. The page itself
    # writes the rest of its copy through window.wolfLang(): nearly every
    # string on it is assembled around a live number or painted onto a canvas,
    # which is the case i18n.js exposes wolfLang() for.
    "💧 資金流向": "💧 Capital Flow", "資金流向": "Capital Flow",
    "近 5 日板塊資金流": "sector flow, last 5 sessions",
    "實際被開倉或平倉的錢，不是漲跌幅 —— 一個板塊可以在沒人進場的情況下上漲":
        "Money that actually opened or closed positions, not % change — a sector can rise with nobody taking a position",
    "🐋 OI 異常": "🐋 OI Anomaly",
    "🐳 巨鯨持倉": "🐳 Whale Positioning",
    "💥 清算地圖": "💥 Liquidation Map",
    "📡 訊號脈動": "📡 Signal Pulse",
    "🎯 獵捕中": "🎯 Hunting",
    "🚀 動能雷達": "🚀 Pump Radar",
    "📊 S4 · 永續掃描": "📊 S4 · Perp Scan",
    "四大策略 · 規則與即時狀況": "Four strategies · rules and live status",
    "策略一 · 多重共振": "Strategy 1 · Multi-factor Confluence",
    "策略二 · 信心量表": "Strategy 2 · Confidence Meter",
    "策略三 · 旗標翻轉": "Strategy 3 · Flag Flip",
    "策略四 · 永續掃描": "Strategy 4 · Perp Scan",
    "← 返回 Dashboard": "← Back to Dashboard",
    "切換語言 / Switch language": "切換語言 / Switch language",
    "分析幣種… BTC / SOL / PENGU": "Analyse a coin… BTC / SOL / PENGU",
    "搜尋幣種代號，例如 BEAT、SOL、MYX…": "Search a ticker, e.g. BEAT, SOL, MYX…",
    "顯示/隱藏壓力支撐線": "Show/hide support & resistance",
}

# ── subtitles: what each card is ─────────────────────────────────────────────
SUBTITLES = {
    "今天的盤有多少只是 BTC 一個決定":
        "how much of today's board is one BTC decision",
    "EMA200 翻正 · 站回 Vegas 隧道 · 爆量":
        "EMA200 turns up · reclaims the Vegas tunnel · volume surge",
    "1 小時線；EMA200 由紅翻綠、收盤站回 EMA144/169 隧道上方，同時買方爆量":
        "1h chart; EMA200 turns from red to green, close reclaims the "
        "EMA144/169 tunnel, and buyers surge at the same time",
    "站穩隧道上方 · 一小時內買方爆量":
        "Holding above the tunnel · an hour of heavy buying",
    "15m 判隧道位置（免費），5m 確認量能（即時）—— 所以警報不會遲到":
        "15m reads the tunnel (free), 5m confirms the volume (live) — so the "
        "alert is not late",
    "強力區域守住 → 反彈；收盤乾淨穿過 → 突破。區域會隨價格翻轉支撐／壓力。":
        "A strong zone that holds is a bounce; a close clean through it "
        "is a break. A zone flips between support and resistance as price "
        "moves.",
    "突破回踩不破 · 上方無壓": "Broke out, retested, held · nothing overhead",
    "壓力區被站上後回踩沒破 —— 舊壓力變新支撐":
        "Resistance was reclaimed and the retest held — old ceiling, new floor",
    "開倉／平倉的異常量 —— 跟每個幣自己過去": "Unusual open/close volume — against each coin's own past",
    "開倉／平倉的異常量 —— 跟每個幣自己過去 5 天比": "Unusual open/close volume — against each coin's own past 5 days",
    "看的是「典型成員」漲多少 —— 用中位數，一檔暴衝不會拉高整個板塊":
        "Shows what the TYPICAL member did — median, so one spike cannot lift "
        "a whole sector",
    "今天一直被點名的幣": "Coins flagged repeatedly today",
    "看的是「幾個獨立引擎點名、點了幾次」，不是分數 —— 只是觀察名單，沒有進出場":
        "Counts how many INDEPENDENT engines flagged it and how often — not a "
        "score. A watchlist, with no entries or exits",
    "排序看「幾個獨立引擎」，不是加權分數。這是觀察名單，不是進場訊號。":
        "Ranked by how many independent engines agree, not by a weighted "
        "score. A watchlist, not an entry signal.",
    "主動買賣 · 誰在追價": "Aggressive flow · who is lifting",
    "市場結構 · 未平倉": "Market structure · open interest",
    "多空比 · 散戶": "Long/short ratio · retail",
    "相對強弱 vs BTC": "Relative strength vs BTC",
    "近一小時價格方向": "Price direction, last hour",
    "近一日價格方向": "Price direction, last day",
}

# ── verdicts and the honesty lines ───────────────────────────────────────────
VERDICTS = {
    "只做觀察，不是進場訊號。": "Observation only — not an entry signal.",
    "只做觀察 —— 這個型態實測是負的。":
        "Observation only — this shape measures NEGATIVE.",
    "兩個區間都整段在零以下": "both intervals sit entirely below zero",
    "，不是「還沒證明」而是「證明了不賺」。所以不給進場價、停損或目標。":
        " — not \"unproven\" but \"proven not to pay\". So no entry, stop or "
        "target is given.",
    "] —— 區間整段在零以下。所以這張卡不給進場價、停損或目標。":
        "] — the interval is entirely below zero. So this card gives no entry, "
        "stop or target.",
    "平均為正、中位數為負 —— 一半以上的訊號之後是跌的。":
        "Mean positive, median negative — more than half of these are lower "
        "afterwards.",
    "平均為正、中位數為負 —— 代表": "Mean positive, median negative — meaning ",
    "超過一半的訊號隔天是下跌的": "more than half of the signals are down the next day",
    "，平均值是被少數大漲的那幾檔拉起來的。":
        ", and the average is carried by a handful of large winners.",
    "「要買方占多數」這個條件反而讓結果更差":
        "requiring the volume to be mostly BUYING makes the result WORSE",
    "R。你要求的那一關是最貴的一關 —— 條件留著（那是你要的型態），但它沒有在幫忙。":
        "R. The gate you asked for is the most expensive one — it stays "
        "(it is the shape you wanted), but it is not helping.",
    "量能那一關才是關鍵": "the volume gate is the one doing the work",
    "R —— 它是這個「型態」的一部分，不是有效的過濾條件。":
        "R — it is part of the SHAPE, not an effective filter.",
    "沒有穩定正期望值": "no stable positive expectancy",
    "樣本太少，還不能下任何結論": "too small a sample to conclude anything",
    "（分不出來）。": " (indistinguishable).",
    "信賴區間一樣包含": "the confidence interval still contains ",
    "R。前半段時間也測不出來 —— 只有一段行情，還不是結論。":
        "R. The early half of the window is inconclusive too — one regime, "
        "not a verdict.",
    "組在賠錢，所以「圖上看起來對」不等於有優勢。自己判斷，這裡不會自動下單。":
        "configurations lost money, so \"it looks right on the chart\" is not "
        "an edge. Judge for yourself; nothing here places an order.",
    "組在賠錢 —— 圖上看起來對，不等於有優勢。":
        "configurations lost money — looking right on a chart is not an edge.",
    "—— 形態偵測，不是已驗證的策略。":
        " — shape detection, not a validated strategy.",
    "是「掃描通知」，不是已驗證的策略。這些美股永續大多":
        "is a scan alert, not a validated strategy. Most of these equity perps ",
    "這是參考不是保證": "a reference, not a guarantee",
    "這是「持倉位置」不是進場訊號": "this is POSITIONING, not an entry signal",
    "這是模型推估，不是實際資料。": "This is a model estimate, not real data.",
    "— 這是持倉，不是預測；巨鯨也會錯。":
        "— positioning, not prediction; whales are wrong too.",
    "—— 本系統從未驗證過它能預測方向。":
        " — this system has never verified that it predicts direction.",
    "幾個獨立訊號同時指向同一邊": "how many independent signals point the same way",
    "幾個獨立引擎同時指向這一邊": "how many independent engines point this way",
    # 幣種分析 · the composite-lean banner. The whole block is JS-built, so
    # these are the strings the phrase table has to reach after render.
    "綜合傾向 · ": "Composite lean · ",
    "八項因子的方向統計 —— 不是加權分數，也不是預測":
        "Direction tally of eight factors - not a weighted score, not a forecast",
    "偏多 / 偏空（中性 ": "long / short (neutral ",
    # The radar's reference window, which grew from 5 days to 10 with the span
    # ladder. Kept as its own phrase because the sentence in front of it is
    # already an entry and the number is what changed.

    # Tails left behind when a longer neighbouring phrase matched first —
    # each was rendering as a Chinese fragment inside an otherwise English
    # line on the dashboard.
    "5 分線也在同一個區域": "the 5m is in the same zone too",
    "，來回成本 ÷ 停損距離 = 每筆扣掉的 R":
        ", round-trip ÷ stop distance = the R deducted per trade",

    # The emphasis banner on a 3-vote pick. Split so the count stays a number
    # the substring translator does not have to see.
    "個獨立引擎同時指向這一邊": "independent engines point this way",
    "資料僅供參考，不構成投資建議。台股掃描每個交易日更新一次，美股為前一交易日收盤。":
        "For reference only; not investment advice. The TW scan updates once "
        "per trading day; US figures are the previous session's close.",
}

# ── empty / error / loading states ───────────────────────────────────────────
STATES = {
    "這個功能還沒生效 —— 網站程式要重啟才會有（/restart）":
        "Not live yet — the web process needs a restart (/restart)",
    "這個功能還沒生效 —— 需要重啟（/restart）":
        "Not live yet — needs a restart (/restart)",
    "連不上伺服器：": "Cannot reach the server: ",
    "伺服器回應 HTTP": "Server returned HTTP ",
    "—— 稍後再試": " — try again shortly",
    "載入中…": "Loading…",
    "等待掃描…": "Waiting for the scan…",
    "掃描中": "Scanning",
    "待命中": "Idle",
    "排名載入失敗": "Ranking failed to load",
    "目前沒有訊號": "No signals right now",
    "目前沒有價格回到區間": "No coin has returned into a zone",
    "（掃描器剛重啟，等下一輪）": " (scanner just restarted — wait one sweep)",
    "目前沒有翻轉形態 ——": "No flip setups right now —",
    "四個條件（壓力區／站上／回踩不破／上方無壓）要全部成立。空的是常態。":
        "all four conditions (zone / reclaim / retest holds / clear overhead) "
        "must hold. Empty is the normal state.",
    "目前沒有異常堆積 ——": "No unusual build-up right now —",
    "空的是常態。": "Empty is the normal state.",
    "掃描器還沒跑第一輪（每小時一次）": "The scanner has not run yet (hourly)",
    "掃描器還沒跑第一輪": "The scanner has not run its first sweep",
    "小時沒有符合的幣 ——": "hours with no qualifying coin —",
    "小時沒有符合的幣。": "hours with no qualifying coin.",
    "這是一個「穿越」訊號，全市場平均一天約 9 檔。":
        "This is a CROSSING signal — about 9 a day across the whole market.",
    "還沒有結算完成的紀錄 ——": "No settled records yet —",
    "通知過的形態會在這裡累積成績。": "alerted setups accumulate their results here.",
    "尚未累積": "nothing yet",
    "筆已結算（還沒有）": "settled (none yet)",
    "（還沒有）": " (none yet)",
    "今天還沒有累積到 —— 掃描器剛開始跑":
        "Nothing has accumulated today — the scanner has just started",
    "追蹤中的": "Of the ",
    "隻巨鯨目前都沒有": " tracked whales, none currently hold ",
    "部位。": " .",
    "量能不明": "volume unknown",
    "等下次掃描": "next scan",
}

# ── common UI vocabulary ─────────────────────────────────────────────────────
WORDS = {
    # ── 2026-08-31 coverage pass ─────────────────────────────────────────
    # Sector buckets and market-cap tiers, rendered as bare labels in a chip.
    # ── Shared signal card (供需區 / 壓力翻支撐 / 爆量 / 隧道翻多 / OI) ──
    # Whole-node labels: each sits in its own cell, so an exact key is safe.
    "訊號收盤": "signal close", "確認價": "confirm px",
    "目標": "target", "距目標": "to target", "已賺": "earned",
    "OI 變化": "OI change", "觸發時價": "px at trigger", "隧道上緣": "tunnel top", "這小時量": "vol this hour",
    "買方佔比": "buy share", "仍有空間": "room left", "逆行中": "going against", "已到目標": "at target",
    "已破停損": "stop broken", "部分型態": "partial",
    "1 小時線 · EMA200 翻正": "1h · EMA200 turned up",
    "只做觀察 —— 這個型態兩種算法都是負的，不給進場價、停損或目標。":
        "Observe only — this shape measured negative both ways, so no entry, "
        "stop or target is given.",
    "只做觀察 —— 這個形態實測為負，所以不給進場價、停損或目標。":
        "Observe only — this shape measured negative, so no entry, stop or "
        "target is given.",
    # 🐋 OI 異常 card — the alert-age / already-moved read
    "首次警報": "first alert", "即時價格": "live price", "警報後": "since alert",
    # The verdict chip carries a ⚠ prefix when it is a warning, so the WHOLE
    # node is "⚠ 走一半" and the bare key below never matches it.
    "⚠ 走一半": "⚠ half done", "⚠ 已走完": "⚠ mostly done",
    "⚠ 已破停損": "⚠ stop broken",
    "這輪開始前無記錄": "no price before this run",
    "「幾個引擎」不等於幾個證據": "engine count is not evidence count",
    "：目前每一個引擎的實測期望值都不是正的（▾ = 實測為負且區間不含 0，~ = 區間含 0）。多個為負的偵測器同時點名，不會加成出優勢。":
        ": none of these engines has a positive measured expectancy today "
        "(▾ = measured negative, interval clear of zero; ~ = interval contains "
        "zero). Several losing detectors naming the same coin do not add up to "
        "an edge.",
    "尚未記錄": "not recorded", "已走完": "mostly done", "走一半": "half done",
    "仍在起點": "still early", "反向": "went the other way",
    "小型": "small cap", "中型": "mid cap", "大型": "large cap",
    # /strategies panel headings — whole nodes, so an exact key is safe.
    "策略一 · 多重共振": "Strategy 1 · Confluence Lights",
    "策略二 · 信心量表": "Strategy 2 · Confluence Meter",
    "策略三 · 旗標翻轉": "Strategy 3 · Flag Flip",
    "策略五 · 順勢回檔": "Strategy 5 · Trend Pullback",
    "策略六 · 美股回檔": "Strategy 6 · US Pullback",
    "策略七 · 大幣波段": "Strategy 7 · Large-cap Swing",
    "策略八 · 三線動能": "Strategy 8 · Three-line Momentum",
    "尚未結算": "not settled yet", "已結算": "settled",
    # ⚠️ "前" is a ONE-CHARACTER key and Chinese has no word boundaries, so it
    # rewrites the inside of any word starting with it. Live on 2026-09-11 it
    # turned 前值 ("previous value") into "top 值" on the macro-calendar cards —
    # half-translated, and it made a reading look like a rank. unsafe_substrings()
    # exists to catch exactly this and could not: it checks against a corpus of
    # what the pages actually render, and macro events only appear on the days
    # there are any. LONGER KEYS WIN, so the fix is to name the word.
    # The separator has to ride along: "· 前" is a THREE-character key and
    # therefore wins over a two-character 前值 under longest-first. The corpus
    # checker is what said so — eyeballing this is what produced the bug.
    "· 前值 ": "· prev ", "· 前值": "· prev",
    "前值 ": "prev ", "前值": "prev",
    "前": "top", "交易": "trades", "未平倉": "open interest",
    "未平倉額": "OI notional", "罕見度": "rarity", "多空比": "long/short",
    "跟單": "Copy trading", "準備模式": "dry-run mode", "目前為": "currently",
    "合約交易": "derivatives trading", "IP 白名單": "IP allow-list",
    "權限，": "permission,", "① 只開": "1. Enable only",
    "② 建議綁定": "2. Bind an", "建立 API 金鑰前請務必：":
        "Before you create an API key:",
    "務必關閉「提現 / 轉帳」": "and DISABLE withdraw / transfer",
    "⚪ 準備模式": "⚪ Dry-run mode",
    "設定圖": "Setup Map",
    "預言機 / 基建": "Oracles / Infra",
    "迷因": "Memes", "隱私": "Privacy", "L1 公鏈": "L1 Chains",
    "L2 擴容": "L2 Scaling", "新幣 / 話題": "New / Narrative",
    "空單回補": "short covering", "上方爆量": "volume above",
    "基準": "baseline", "代號": "Code", "名稱": "Name",
    "突發劇烈波動 — 留意新聞面／清算連鎖，槓桿部位先檢查。":
        "A sudden violent move — check the news and liquidation cascades, and "
        "review any leveraged position first.",
    "09:00–13:30 台北 · Mon–Fri": "09:00-13:30 Taipei · Mon-Fri",
    "台灣 50 · US 100 · Binance perp gap":
        "Taiwan 50 · US 100 · Binance perp gap",

    "進場價": "Entry", "進場": "Entry", "停損": "Stop", "停利": "Target",
    "期望值": "Expectancy", "勝率": "Win rate", "樣本": "Sample",
    "信賴區間": "CI", "回測": "Backtest", "實測": "Measured",
    "多單": "long", "空單": "short", "做多": "LONG", "做空": "SHORT",
    "偏多": "bullish", "偏空": "bearish", "中性": "neutral",
    "順勢": "with trend", "逆勢": "against trend",
    "壓力": "resistance", "支撐": "support", "回踩": "retest",
    "上方無壓": "clear overhead", "上方壓力": "overhead resistance",
    "翻轉區": "flip zone", "次測試": "tests",
    "板塊": "sector", "全部": "All", "更新": "updated", "時間": "time",
    "價格": "price", "市值": "market cap", "市價": "market",
    "平倉": "close", "持有": "holding", "到期": "expiry", "收盤": "close",
    "判讀": "read", "投票": "votes", "對帳": "reconcile", "專區": "section",
    "同向": "aligned", "加密": "crypto", "台股": "TW stocks",
    "美股": "US stocks", "檔": " coins", "燈": " lights", "多": "long",
    "空": "short", "無": "none", "牛": "bull", "熊": "bear", "近": "last ",
    "上升": "rising", "顯示": "show", "隱藏": "hide",
    "上移": "move up", "下移": "move down",
    "掃描": "scan", "掃描於": "scanned ", "已扣成本": "net of costs",
    "手續費": "fee", "滑價": "slippage", "同時最多": "at most ",
    "沒空位而略過": " skipped for want of a slot",
    "資料": "data", "剛更新": "just now", "秒前": "s ago",
    "分前": "m ago", "小時前": "h ago", "天前": "d ago",
    "個引擎": " engines", "方向分歧": "engines disagree",
    "延遲": "delay ", "買方": "buyers ", "隧道上方": "above tunnel ",
    "這小時": "this hour ", "量": "vol ", "量能": "volume",
    "站回隧道": "reclaimed tunnel", "爆量": "volume surge",
    "翻正": "turned up", "完整型態": "full setup", "精選": "premium",
    "個小時": " hours", "筆": " trades", "每筆": "per trade",
    "觸發小時": "firing hour", "每個觸發小時": "per firing hour",
}


# Keys whose English form legitimately keeps Chinese in it — the language
# toggle's own label is the only one, and it must stay 中文 so the button can
# name what it switches TO.
KEEP_AS_IS = {"切換語言 / Switch language"}


# ── short fragments that ARE safe to replace inside a larger string ──────────
# The general rule (see static/i18n.js) is that a short phrase must BE the
# whole text node, because Chinese has no word boundaries and a 2-character
# entry otherwise rewrites the inside of longer words — 多→"long" turned
# 新多進場 into "新longEntry".
#
# But some short fragments only ever exist glued to a number: "資料 4分前" is
# assembled at runtime and can never be a whole-node match for any fixed key.
# Those need an explicit opt-in, and the opt-in is CHECKED: test_i18n asserts
# that no entry here occurs inside another key of the table, which is exactly
# the 專區-inside-幣種專區 mistake that made this rule necessary.
SUB_OK = {
    # 2026-09-29 audit: short pieces that sit INSIDE number-bearing sentences
    # (coin_analysis notes, the books' basis texts). Each is specific enough
    # that it cannot be the inside of a longer, different word.
    "進場價 − ": "entry − ", "訊號價 ± ": "signal price ± ", "訊號價 + ": "signal price + ",
    "相較 BTC 弱 ": "weaker than BTC by ", "相較 BTC 強 ": "stronger than BTC by ",
    "散戶 ": "retail ", "信心 ≥ ": "confidence ≥ ", "與 BTC 同向": "aligned with BTC", "回測 ": "backtest ",
    " 天・累計 ": " days · cumulative ", " 張 (1 張 = ": " lots (1 lot = ", "volume in 張": "volume in lots", " 有趨勢（≥": " trending (≥", "+DI 領先": "+DI leading", "−DI 領先": "−DI leading",
    "%，在 ": "% of price, under the ", "%，高於 ": "% of price, above the ",
    "資金費 ": "funding ", "%/天": "%/day",
    "資料 ": "data ",
    "分鐘前": " min ago", "小時前": "h ago",
    "分前": "m ago", "秒前": "s ago", "天前": "d ago",
    "剛更新": "just now",
    "檔加密永續": " crypto perps",
    " 次測試": " tests", "第 ": "#", " 個小時": " hours",
    "掃描 ": "scanned ", "掃描於 ": "scanned ",
    "延遲 ": "delay ", "買方 ": "buyers ", "這小時 ": "this hour ",
    "同時最多 ": "at most ", "已扣成本：": "net of costs: ",
    # "區間 " is NOT here: it is "range " further down — on this site 區間 is
    # mostly an interval ("區間 [+0.80, +5.04]"), and one key cannot mean both.
    "中位 ": "median ", "多空比 ": "L/S ratio ", "到期 ": "expired ",
    "上一輪": "last sweep", "全市場平均一天約 ": "about ",
    "停損 ": "stop ", "停利 ": "target ",
    # ── repeated tile patterns (verified by unsafe_substrings) ──────────────
    "· 損 ": "· stop ", "· 前": "· top ", "· 最強 ": "· best ",
    # Longer, unambiguous forms of the ones the corpus check rejected.
    "拆開來看：": "broken down: ", "只有回到隧道上方 ": "reclaim alone ",
    "上方有壓 ": "ceiling nearby ", " · 順勢": " · with trend",
    " · 逆勢": " · against trend", "未平倉異常堆積": "OI build-up",
    "·量 ": "·vol ",
    "檔（依成交量排序，回測用的也是流動性前 ": " coins (by volume; the backtest used the top ",
    " 名）": ")",
    "檔（美股永續已排除 ": " coins (equity perps excluded: ",
    # 檔加密永續 above already consumes the 檔, so the shorter key could never
    # match what is left. This is the whole clause, and it is longer, so
    # longest-first reaches it first.
    "檔加密永續（美股永續已排除 ": "crypto perps (equity perps excluded: ",
    # The 籌碼集中度 factor VALUE is server-built and _factor()'s key set is
    # pinned, so this one has to go through the table. Two CJK characters,
    # hence SUB_OK; the leading " vs " keeps it off the funding note, which
    # also contains 常態.
    " vs 常態": " vs normal",
    # The zones drawer labels its replay cuts 「回測 2R · …」 so they cannot be
    # read against the live 3R row in the same grid.
    "回測 2R · ": "2R backtest · ",
    # ⚠️ TIE-BREAK. 「· 前」 (→ "· top ") and 「前半段」 are BOTH three characters,
    # so longest-first is a tie and the wrong one won: 「回測 2R · 前半段」 came
    # out as "2R backtest · top 半段". A four-character key beats both.
    "· 前半段": "· first half",
    "· 後半段": "· second half",
    "　到期 ": "  expired ",
    "實盤 3R 紀錄": "Live 3R record",
    # 做多/做空 are two characters and only swap as a WHOLE node, so inside
    # 「回測 2R · 做多」 they never matched. Prefixed keys, vetted as substrings.
    "· 做多": "· long", "· 做空": "· short",
    # Phone titles, as /health's push log prints them (2026-10-03: twelve
    # 「⭐ 做多 X · board」 rows put /health over its budget). Emoji-led, so none
    # can be the inside of a longer word.
    "⭐ 做多 ": "⭐ Long ", "⭐ 做空 ": "⭐ Short ",
    "🟢 做多 ": "🟢 Long ", "🔴 做空 ": "🔴 Short ",
    "👑 買進 ": "👑 Buy ", "👑 賣出 ": "👑 Sell ", " · 終極組合 ": " · Ultimate ",
    # These four ablation labels were ALREADY in the table — keyed with a
    # TRAILING SPACE that the strings do not have in this context, so they
    # never matched and the panel rendered 「只有回到above tunnel」. Keys must be
    # exactly what is on screen.
    "只有回到隧道上方": "reclaim alone", "＋EMA200 翻正": "+EMA200 turn",
    "＋量能爆發": "+volume surge", "三個條件全滿足": "all three conditions",
    # trade_costs.cost_note() builds 「手續費 X%/邊 + 滑價 Ybp/邊，…」. 手續費 and
    # 滑價 matched; the unit suffix did not, leaving "0.055%/邊" mid-sentence.
    "%/邊": "%/side", "bp/邊": "bp/side",
    "MACD>訊號": "MACD>sig",
    "停損 −": "stop −",
    # The basis paragraph's connectives. The values between them are engine
    # -specific and carry numbers; these are the scaffolding.
    "🧾 這筆紀錄是這樣算的：進場 ": "🧾 How this record is kept: entry ",
    "｜停損 ": " | stop ", "｜停利 ": " | target ",
    "同一根 K 同時觸發停損與停利": "stop and target hit on the same bar",
    "最多同時 ": "at most ", " 筆（滿了就跳過並計數）": " open (full = skipped and counted)",
    " 小時內沒觸發就用最後收盤價結算": "h with no trigger settles at the last close",
    # The exact tail of that same sentence. NOT a bare 「 檔）」: tw.html ends a
    # different sentence the same way, and this key must not reach into it.
    " 檔），其中 ": "), of which ",
    "已分類；未分類 ": "classified; unclassified ",
    # The crowd radar's reference window, which grew from 5 days to 10 with the
    # span ladder. Two CJK characters, so it needs vetting to be replaced
    # inside the sentence it lives in rather than as a whole node.
    "10 天比": "10 days",
    # 幣種分析 · the two factor rows reworked 2026-09-07. "多空比 · 散戶" already
    # matched and left 帳戶 stranded mid-line, which is what these longer,
    # earlier-matching keys are for.
    #
    # LABELS AND WHOLE NOTES ONLY. The readings that interleave numbers
    # ("大戶 -9%、散戶 -2% …") are NOT here: a substring table cannot assemble a
    # sentence around a number, and trying produced "whales 9%% above normal"
    # and half-translated lines. Those carry a note_en from the server, the
    # same way lean/lean_en does.
    "多空比 · 散戶帳戶": "Long/short · retail accounts",
    "籌碼集中度 · 大戶 vs 散戶": "Positioning · whales vs retail",
    "大戶與散戶都在自己的常態附近": "whales and retail both near their own normal",
    "大戶與散戶都接近中性": "whales and retail both near neutral",
    "沒有基準可比，不判讀": "no baseline to compare against - no read",
    "缺少大戶或散戶多空比，沒有讀數": "whale or retail ratio missing - no reading",
    "只看不投票：36 種背離規則實測，沒有一種贏過隨機進場":
        "shown, never counted: 36 divergence rules measured, none beat random entry",
    "未平倉歷史不足，沒有讀數": "not enough open-interest history - no reading",
    "24 小時資料不足": "not enough 24h data",
    "沒有多空比資料": "no long/short data",
    " 檔不列入。": " left out.",
    "，其中 ": ", of which ",
    # ── the 2026-08-30 coverage pass. Each of these is a FRAGMENT assembled
    #    in JS around a live number, which is why none of them could be
    #    reached by a whole-node key. Ordered longest-first by the generator,
    #    and every one is checked by unsafe_substrings() against the real
    #    rendered corpus before it ships.
    "🌍 重大事件 · ": "🌍 Major event · ",
    "🏛 聯準會 / 總經": "🏛 Fed / Macro", "⚔️ 地緣政治": "⚔️ Geopolitics",
    "🚨 駭客 / 風險": "🚨 Hack / Risk", "⚖️ 監管政策": "⚖️ Regulation",
    "來源 ": "source ",
    "多單平倉": "long closed", "空單平倉": "short closed",
    "多單進場": "long entry", "空單進場": "short entry",
    " 個引擎 ": " engines ",
    "做多·信心 ": "long·conf ", "做空·信心 ": "short·conf ",
    # 持倉 and 測試 were tried here and REJECTED by unsafe_substrings():
    # 持倉 sits inside 帳戶與持倉 ("account and positions") and 測試 inside
    # 前向測試 ("forward test"), so both would have corrupted a longer word on
    # a page neither of them belongs to. Left out rather than forced.
    # ── 2026-08-31 coverage pass. Each is a fragment built in JS around a
    #    live number, so no whole-node key can reach it. unsafe_substrings()
    #    is the gate: anything that turns out to be a fragment of a longer
    #    Chinese word gets dropped rather than forced.
    # 前 and 漲 were tried here and REJECTED: 前 sits inside 分前 ("22分前",
    # minutes ago) and 漲 inside 上漲 ("up 32 / down 16"). Both are handled at
    # the JS source instead, where the surrounding text is known.
    # 進 was tried here and REJECTED: it sits inside 其餘訊號進 ("the rest of
    # the signals go into the 30-minute digest"). Handled at the JS source.
    "量 ": "vol ",
    "持倉 -": "held -",
    # Fragments assembled around live numbers on the signal cards.
    "🔥 爆量": "🔥 volume", "🌊 隧道翻多": "🌊 tunnel reclaim",
    "⚡ 隧道上方": "⚡ above tunnel", "📉 SELL": "📉 SELL", "📈 LONG": "📈 LONG",
    "🚀 上方無壓": "🚀 clear overhead", "⚠️ 上方有壓": "⚠️ ceiling above",
    # ── the shared evidence language (verdict strip + stat grid) ──
    # 🔗 相關幣種. Labels only — every number beside them is its own
    # element, because a label glued to a live value can never match.
    "🔗 相關幣種 · 同組還有誰在動": "🔗 Related coins · who else is moving",
    "鏈上生態": "Chain",
    "產業板塊": "Sector",
    "SOL 生態": "SOL ecosystem",
    "ETH 生態": "ETH ecosystem",
    "BNB 生態": "BNB ecosystem",
    "TON 生態": "TON ecosystem",
    "BTC 生態": "BTC ecosystem",
    "SUI 生態": "SUI ecosystem",
    "APT 生態": "APT ecosystem",
    "AVAX 生態": "AVAX ecosystem",
    "Base 生態": "Base ecosystem",
    "在動": "moving",
    "你在這": "you are here",
    "本幣": "this coin",
    "未列出": "not shown",
    "📐 這個面板量過了": "📐 This panel was measured",
    "同組多檔在漲時，落後那檔之後 24 小時": "when several in the group are up, the laggard over the next 24h",
    "同一檔幣在 BTC 走勢相同的時候": "the same coin at hours when BTC moved the same",
    "扣掉大盤之後剩下": "left after removing the market",
    "大部分是大盤帶的，剩下那點在這個樣本數還分不出跟 0 的差別。這面板是看資金往哪裡跑，不是說落後的那檔會補漲。": "Most of it is the market. What is left cannot be told apart from zero at this sample size. This panel shows where money is moving; it does not say the laggard will catch up.",
    "跌破幅度": "Break depth",
    "下方空間": "Room below",
    "最近支撐": "Nearest support",
    "無支撐": "none",
    "形態本身完全沒有優勢，只畫給你看，不建議照做。": "The shape itself has no edge at all; it is drawn to look at, not to act on.",
    "上方有壓": "ceiling above",
    "平均": "Mean",
    "中位數": "Median",
    "反彈": "Bounce",
    "突破": "Break",
    "累計": "Cumulative",
    "信賴區間含 0": "interval contains 0",
    "沒有可測量的優勢 —— 信賴區間仍然包含 0": "No measurable edge - the confidence interval still contains 0",
    "負期望值，而且區間不含 0": "Negative expectancy, and the interval does not contain 0",
    "實測是負的（不是「還沒證明」）—— 只進觀察清單，不給進出場價": "Measured negative (not merely unproven) - watchlist only, no entry or exit prices",
    "扣掉成本後不賺錢 —— 所以只進觀察清單，不給進出場價": "Not profitable after costs - so watchlist only, no entry or exit prices",
    # Column labels, chip labels and WHOLE SENTENCES. The sentences are here
    # rather than as fragments because substitution runs longest-first: a
    # short vetted key such as 形態 would otherwise eat the middle of a
    # sentence and leave 'shape本身完全沒有優勢' on the page.
    "證據來源": "Source",
    "切法": "Cut",
    "分段": "Segment",
    "判定": "Reads as",
    "回測後續漲跌": "Backtest forward returns",
    "上線後實際追蹤": "Forward record since launch",
    "拆開來看哪一關在做事": "Which gate is doing the work",
    "買方占比門檻": "Buy-share threshold",
    "區間全在 0 以下": "Interval entirely below 0",
    "區間全在 0 以上": "Interval entirely above 0",
    "還沒有量到": "Not measured yet",
    "上線前回測": "Pre-launch backtest",
    "獨立重測": "Independent re-test",
    "實盤紀錄": "Live record",
    "全部（扣成本後）": "All (after costs)",
    "扣除最賺 5 檔": "Best 5 symbols removed",
    "前半段": "First half",
    "後半段": "Second half",
    "突破做多": "Break-long",
    "三角 → 翻轉 → 上方無壓": "triangle -> flip -> clear overhead",
    "沒空位略過": "Skipped, no slot",
    "中位停損": "Median stop",
    "每筆成本": "Cost per trade",
    "趨勢 EMA": "Trend EMA",
    "量能門檻": "Volume gate",
    "冷卻": "Cooldown",
    "警報延遲中位數": "Median alert latency",
    "列出": "Listed",
    "紀錄有跟": "Tracked by the book",
    "配額用完沒確認": "Quota spent, unconfirmed",
    "5m 確認": "5m confirmed",
    "趨勢翻正": "EMA200 turns up",
    "收紅翻綠": "Red bar turns green",
    "過波動門檻": "Passed the ATR gate",
    "實盤已結算": "Settled live",
    "實盤每筆": "Live per trade",
    "回測樣本": "Backtest sample",
    "回測訊號": "Backtest signals",
    "觸發小時數": "Firing hours",
    "跟隨機進場相比": "vs random entry",
    "扣成本後每筆": "After costs, per trade",
    "扣成本前": "Before costs",
    "扣成本後": "After costs",
    "分段成績與記帳方式": "Segment results and how it is scored",
    "完整實測數字與記帳方式": "Full measured figures and how it is scored",
    "形態本身完全沒有優勢，扣掉成本就是純虧損。": "The shape itself has no edge at all; after costs it is a pure loss.",
    "只畫形態給你看：不通知、不記錄成交易、不建議照做。": "This only draws the shape: no alert, no trade record, no suggestion to take it.",
    "這是型態偵測，不是已驗證的策略。": "This is shape detection, not a validated strategy.",
    "還沒有結算完成的紀錄，所以這裡沒有數字。": "Nothing has settled yet, so there is no figure here.",
    "獲利集中在少數幾檔幣，拿掉最好的一檔就掉回原點。": "The profit sits in a handful of coins; drop the best one and it falls back to nothing.",
    "完整型態贏過其他翻轉的幅度，誤差比差距本身還大，還分不出來。": "The full setup's lift over other flips is smaller than its own error bar, so the two cannot be told apart.",
    "停損貼著區間邊緣，所以每一筆都先被手續費和滑價吃掉一大截。": "The stop hugs the zone edge, so fees and slippage take a large bite out of every trade first.",
    "前半段和後半段都是負的，不是某一段時間的問題。": "Both halves of the window are negative, so this is not one bad stretch.",
    "唯一為正的「突破做多」信賴區間含 0，還不算數。": "The one positive cut, break-long, has an interval containing zero, so it does not count yet.",
    "指標看轉折的位置是對的，賠錢的是這裡的停損規則。": "The indicator picks the turn correctly; what loses the money is this book's stop rule.",
    "平均為正、中位數為負 —— 超過一半的訊號隔天是下跌的，平均值是被少數大漲的那幾檔拉起來的。": "Mean positive, median negative - more than half the signals are down the next day, and the average is carried by a few large winners.",
    "量能那一關才是關鍵；EMA200 翻正幾乎沒有動到結果，它是型態的一部分，不是有效的過濾條件。": "The volume gate is the one doing the work; the EMA200 turn barely moves the result - it is part of the shape, not an effective filter.",
    "要求買方占多數反而讓結果更差：你要的那一關是最貴的一關。條件留著，但它沒有在幫忙。": "Requiring buyers to be the majority makes the result worse: the gate you asked for is the most expensive one. It stays, but it is not helping.",
    "上面列出的檔數不等於紀錄有跟的檔數，同時只跟得動幾筆。": "The number listed above is not the number the book is following; it can only track a few at a time.",
    "兩個區間都整段在零以下，不是還沒證明，而是證明了不賺。": "Both intervals sit entirely below zero - not unproven, but proven not to pay.",
    "所以不給進場價、停損或目標。": "So no entry, stop or target is given.",
    "所以這張卡不給進場價、停損或目標。": "So this card gives no entry, stop or target.",
    # 🔻 支撐翻壓力 — the breakdown mirror. Watch-only, so its labels must
    # NOT read like a trade: 偵測價/偵測後, never 進場價/警報後.
    "🔻 下方無撐": "🔻 nothing beneath", "⚠️ 下方有撐": "⚠️ floor below",
    "🔻 支撐翻壓力": "🔻 Support→resistance flip",
    "跌破支撐後反彈不過 —— 舊支撐變新壓力":
        "broke down, bounce failed — old floor, new ceiling",
    "偵測後": "since spotted", "偵測價": "spotted at", "形態": "shape",
    "📐 上線前就先量過 ": "📐 Measured before it shipped: ",
    "）：跟「同一批幣、同樣持有時間的隨機進場」比，多賺 ":
        "): versus random entries on the same coins held the same length, "
        "it earns ",
    "，扣成本後 ": " more; after costs ",
    # No inline markup in a key: the translator walks TEXT nodes, so a <b>
    # inside a sentence splits it into fragments and the key matches nothing.
    "。也就是完全沒有優勢 —— 這裡只畫形態給你看，不通知、不記錄成交易、不建議照做。":
        ". That is no edge whatsoever — this only draws the shape for you. It "
        "never alerts, is never logged as a trade, and is not a suggestion "
        "to take it.",
    # "還有 " was tried here and REJECTED: it sits inside 順勢那半邊還有 on the
    # zone record footer. The card's own phrase is spelled out in full instead,
    # which is unambiguous and needs no fragment.
    "還有 %d 檔未顯示": "%d more not shown",
    " 檔未顯示": " not shown", "翻轉區 ": "flip zone ",
    "區間 ": "range ", "15m 位置": "15m location", "5m 同區": "5m agrees",
    "5m 不同": "5m differs", " 罕見": " rare", "ATR (1h)": "ATR (1h)",
    "ATR (15m)": "ATR (15m)",
    "觸發 ": "fired ", " 則": "x", "觸發時 ": "at trigger ",
    "・掛單中": "· order resting", "筆・持倉": " trades · held", "／筆": "/trade",
    "Vol 張": "Vol lots", "台北 · ": "Taipei · ",
    # ── Longer forms that REPAIR six shipped SUB_OK keys. Each of the six is
    #    a fragment of a longer Chinese word somewhere on the live site, and
    #    the applier works longest-first, so spelling out the containing
    #    phrase consumes the text before the short key can corrupt it. Found
    #    by running unsafe_substrings() against the 1,109 Chinese strings the
    #    pages actually render in ZH mode, rather than against the table.
    "同時碰到停損和停利 ": "hitting stop and target on the same bar ",
    "跳過上方有壓 ": "skip when a ceiling is near ",
    " 次掛單": " orders placed",
    " 檔剩": " coins leaves",
    " 檔已分類": " classified", " 檔未分類": " unclassified",
    "幣種分析同向": "coin analysis aligned",
    "只擋掉幣種分析": "blocks only the ones coin analysis calls",
    "幣種分析讀的是當下的資金費率、未平倉、多空比，沒辦法還原過去某根 K 當時會怎麼判。":
        "Coin analysis reads the CURRENT funding, open interest and long/short "
        "ratio, so there is no way to reconstruct what it would have said on a "
        "past bar.",
    "不要只看勝率 ": "do not read win rate alone ",
    "隧道翻多": "tunnel reclaim",
    # Longer than " 個引擎 " so the generator applies these FIRST — otherwise
    # the short key wins and leaves "4 engines 多" half-translated, which is
    # exactly what the first pass shipped.
    " 個引擎 多": " engines long", " 個引擎 空": " engines short",
    # 持倉 alone was rejected (it sits inside 帳戶與持倉); with the sign it
    # cannot reach that phrase, which ends in an arrow.
    "持倉 +": "position +", "持倉 −": "position −",
    "S2 訊號": "S2 signal",
    "24h 各類別中位漲跌": "median 24h move per sector",
    "隧道上方爆量": "tunnel volume thrust",
    # The dashboard navigator's page links (dashboard_layout.GROUP_LINKS).
    "美股專區": "US markets",
    "美股進場": "US entries", "台股進場": "TW entries",
    "市場看板": "Market board", "3D 宇宙": "3D universe",
    " 有分類；未分類 ": " are classified; unclassified ",
    "取成交額前 ": "Top ", 
    "收紅翻綠 ": "up bar ", "爆量 ": "surge ", "過波動門檻 ": "ATR gate ",
    "每小時掃一次（": "scanned hourly (", " 收線才會變）": " closes only)",
    "隧道 + EMA": "tunnel + EMA", "隧道 EMA": "tunnel EMA",
    "量能看最近 ": "volume over the last ",
    " 分鐘 vs 自己過去 ": " min vs its own past ",
    " 小時的平均（": "h average (", " 即時確認）": " live confirm)",
    "同一檔 ": "same coin ",
    " 小時內只報一次": "h cooldown",
    " 確認 ": " confirmed ", "檔（還有 ": " coins (another ",
    " 檔站上隧道但配額用完，沒確認）": " above the tunnel but out of budget)",
    "警報延遲中位數 ": "median alert delay ", "（最久 ": " (max ",
    "，一根 ": ", one ", " = 300s）": " = 300s)",
    "＋EMA200 翻正 ": "+EMA200 turn ", "＋量能爆發 ": "+volume surge ",
    "三個條件全滿足 ": "all three ",
    "翻正 ": "turn ", "翻正只動了 ": "turn moved it only ",
    "，窗口從 ": ", widening the window from ",
    " 根拉到 ": " bars to ", " 根結果只差 ": " changed it by ",
    "拿掉最賺的 ": "dropping the best ", " 檔後整體只剩 ": " leaves ",
    "（CI含 0）；順勢那半邊還有 ": " (CI contains 0); with-trend still ",
    "每小時只算一次的話，「": "counted once per hour, \u300c",
    " 檔以上同時觸發」從 ": "+ firing together\u300d goes from ",
    " 變成 ": " to ", "那個「優勢」是 ": "that \u300cedge\u300d is ",
    " 個時刻被算成 ": " market moments counted ", " 次": "×",
    "累積 · ": "accumulated · ",
    " 名不是分界，只是列表到此為止": " is not a boundary, just where the list stops",
    "同樣 ": "the same ",
    "上線後實際追蹤：": "live record: ",
    "（每筆都等滿 ": " (each waits the full ",
    " 小時才結算，用的是下一根 K 的開盤價）": "h before settling, entered at the next bar's open)",
    "回測後續漲跌（": "backtest forward returns (",
    "回測後續漲跌：": "backtest forward returns: ",
    " 平均 ": " mean ", "中位數 ": "median ",
    " 檔永續 × ": " perps × ", " 根 ": " bars of ",
    "扣掉手續費與滑價後，": "net of fees and slippage, ",
    "只測過 ": "measured only over ",
    "手續費 ": "fee ", "滑價 ": "slippage ",
    "，來回成本 ÷ 停損距離 = 每筆扣掉的 R｜": ", round-trip ÷ stop distance = R deducted per trade | ",
    "獲利集中在 ": "profit concentrated in ",
    " 檔幣（占 ": " coins (",
    "），拿掉最好的一檔剩 ": "); dropping the best leaves ",
    "修正偵測器後獨立重測 ": "independent re-test after fixing the detector: ",
    "價格走過的價位視為已清算並清空。強度已依目前 OI 名目縮放。":
        "levels price has traded through are treated as liquidated and cleared. "
        "Intensity is scaled to current OI notional.",
    "低 → 高預估清算量 · ": "low → high estimated liquidation volume · ",
    " 根（近 ": " bars (last ", " 天） · 依「未平倉量增加」加權 · 目前 OI $":
        "d) · weighted by OI increase · current OI $",
    " 檔也符合 —— 這裡只列量能最大的 ":
        " also qualify — only the strongest ",
    # 檔 is a COUNTER WORD ("items"), and it only means "shown" in the one
    # phrase above. Mapping the bare counter to " shown" turned "scanned 527
    # coins" into "scanned 527 shown" and "3 檔" into "3 shown" everywhere it
    # appeared. The general form gets the general meaning.
    " 檔": " coins",
    "滑過看進場價與損益": "hover for entry and P&L",
    "都在區間 · 賽克斯": "both in the zone · Sykes",
    # 📦 zone card subtitle (2026-09-23): the 5m read is shown, not required —
    # measured forward, the "5m agree" subset was the worst one.
    "15m 反彈守住 · 5m 同價位（只標示）· 賽克斯": "15m level held · 5m same level (label only) · Sykes",
    "= 5 分線也判斷在同一個區間": "= the 5m read agrees on the same zone",
    "儲存後，所有一般使用者也會看到這個版面":
        "once saved, every ordinary user sees this layout too",
    "編輯版面": "Edit layout", "儲存版面": "Save layout", "回預設": "Reset",
    "幣種分析": "Coin analysis", "首頁": "Home", "新多單進場": "new LONG entry", "新空單進場": "new SHORT entry",
    "小型 $": "small $", "上方最近壓力還有 ": "nearest resistance above is ",
    "幣種專區": "Coins", "訊號專區": "Signals", "供需區": "Zones",
    "主流幣": "Majors", "綜合前三": "Top 3", "每日觀察": "Watchlist",
    "壓力翻支撐": "Flip", "OI 異常": "OI anomaly",
    "期望值 ": "expectancy ", "勝率 ": "win rate ",
    # Re-added as LONGER keys after the corpus check rejected the short forms.
    # " 檔" alone rewrote " 檔站上隧道但配額用完"; the qualified versions cannot.
    " 檔沒列出": " not listed", " 檔加密永續": " crypto perps",
    " 個引擎的還有": " engines, another ",
    "今天追蹤 ": "tracking ", "上線前回測 ": "pre-launch backtest ",
    # 🗓 The macro-calendar cards. Live content — they exist only on the days
    # there are high-impact releases, which is why they were never in the
    # corpus and blew /market's budget from 11 to 27 the first CPI day after
    # the coverage test was written.
    # 🐋 the OI table's own headers and footnote.
    "慣例讀法": "the conventional reading", "期間": "window",
    "🗓 總經數據 · ": "🗓 Macro data · ", "總經數據": "Macro data",
    " 分鐘後 · ": " min from now · ", " 分鐘後": " min from now",
    "預測 ": "forecast ",
    "（美國）": " (US)",
    "高影響數據即將公布 — 有槓桿部位的注意波動。":
        "A high-impact release is due — watch the volatility if you are leveraged.",
    # 🐋 OI 異常 carries TWO times per row — when the run started and when it
    # last re-fired — so both labels have to survive the English page.
    "首次 / 最新": "first / latest", "首次 ": "first ", "最新 ": "latest ",
    "站上隧道後用 ": "after clearing the tunnel, ",
}


def unsafe_substrings(corpus) -> list:
    """SUB_OK entries that would rewrite the inside of a longer Chinese word.

    Chinese has no word boundaries, so this cannot be eyeballed — I added
    訊號 ("signal") to SUB_OK and it turned 訊號專區 into "signals專區" within
    minutes of fixing the identical bug for 多 and 平倉.

    The rule: for every occurrence of a key in the corpus, take the maximal
    contiguous run of Chinese characters around it. If that run is longer than
    the key, the key is a word FRAGMENT there and replacing it corrupts the
    word. `corpus` is every Chinese string the real pages actually render.
    """
    def cjk(ch):
        return "\u4e00" <= ch <= "\u9fff"

    full = table()
    # The applier replaces LONGEST FIRST, so by the time a short key is tried
    # every longer key has already consumed its own text. A checker that does
    # not model that reports false alarms — it flagged '門檻 ' for sitting
    # inside '過波動門檻 ' when '過波動門檻 ' is itself in the table and is
    # applied first. Simulate the real order, then ask what is left.
    order = sorted(full, key=len, reverse=True)

    bad = []
    for key in SUB_OK:
        if not any(cjk(c) for c in key):
            continue
        grow_left, grow_right = cjk(key[0]), cjk(key[-1])
        if not (grow_left or grow_right):
            continue
        longer = [k for k in order if len(k) > len(key)]
        for raw in corpus:
            text = raw
            for k in longer:                       # everything that wins first
                if k in text:
                    text = text.replace(k, "\x00")
            at = text.find(key)
            hit = None
            while at >= 0:
                lo, hi = at, at + len(key)
                if grow_left:
                    while lo > 0 and cjk(text[lo - 1]):
                        lo -= 1
                if grow_right:
                    while hi < len(text) and cjk(text[hi]):
                        hi += 1
                if text[lo:hi] != key:
                    hit = (key, text[lo:hi], raw[:60])
                    break
                at = text.find(key, at + 1)
            if hit:
                bad.append(hit)
                break
    return bad


# ── the Strategies hub (2026-09-27 redesign: rules · record · live) ─────────
HUB = {
    "四大策略 · 規則、實測紀錄與即時狀況": "Four strategies · rules, measured record, live status",
    "每一套策略都有三張卡：": "Every strategy has three cards: ",
    "它的規則": "its rules", "它量出來的紀錄": "the record it measured", "它現在在做什麼": "what it is doing now",
    "紀錄是這個專案自己的實測 —— 勝率不等於優勢，只有期望值和它的信賴區間算數。":
        "The record is this project's own measurement — win rate is not edge; only expectancy and its interval count.",
    "完整記分板 Reality Check →": "Full scoreboard · Reality Check →",
    "實測紀錄": " Measured record", "已淘汰的策略": "Retired strategies",
    "淘汰原因附上數字": "each with the number that retired it",
    "這裡是被自己的紀錄殺掉的東西。留著是因為「為什麼不做」和「做什麼」一樣重要 —— 每一條都附上把它淘汰的那個數字。":
        "What its own record killed. Kept because \"why not\" matters as much as \"what\" — every entry carries the number that retired it.",
    "僅發訊號 · 無下單路徑": "Alerts only · no order path",
    "Bybit 鏡單": "Bybit mirror", "只發訊號": "alerts only",
    "沒有下單路徑。": "No order path. ",
    "原本可選的實盤下單層已於 2026-09-27 移除 —— 右邊的紀錄就是原因。":
        "The opt-in live order layer was removed 2026-09-27 — the record beside this is the reason.",
    "波動天花板": "Volatility ceiling ", "已啟用": "enabled",
    "幣本身的 ATR 超過價格": "the symbol's own ATR above ", "就不進場。": " of price blocks the entry.",
    "（預設）。這是實驗室找到的唯一一致改善，等右邊的前向紀錄證明再開。":
        " (default). The one consistent improvement the labs found — switched on once the forward record beside this earns it.",
    "每日斷路器：24 小時內虧損": "Daily circuit breaker: ", "筆或淨虧超過上限就停止新單，直到管理員 /resume。":
        " losing trades in 24h or a net loss past the cap halts new entries until an admin sends /resume.",
    "每筆 · 360 天樣本外驗證": "per trade · 360-day out-of-sample",
    "沒有可持續的優勢 —— 兩次樣本外驗證都是淨負，只有最近兩段是正的":
        "no durable edge — net negative out of sample both times, positive only in the two most recent folds",
    "段為正（最近兩段）；": " folds positive (the two most recent); ",
    "修正倖存者偏差後": "survivorship-corrected ", "重跑": " rerun ",
    "前向紙上測試": "Forward paper test", "尚無平倉": "no closes yet", "賠率": "payoff",
    "現行規則": "live rules", "只做多": "longs only", "低波動濾網": "low-volatility filter",
    "低波動 + 單一 3R 目標": "low-volatility + single 3R target",
    "實盤（帳本）": "Live (ledger)", "手動平倉比例": "Manual-close share",
    "低波動變體來自 s1_regime_lab（期望值隨 ATR 天花板收緊而": "The low-vol variant comes from s1_regime_lab (expectancy rises ",
    "單調": "monotonically", "上升，31 檔、多空皆轉正）；": " as the ATR ceiling tightens; 31 symbols, both sides turn positive); ",
    "出場變體來自 s1_exit_lab（S1 的贏單被 1.5R 封頂、輸單卻要付 1.07R）。":
        "the exit variant from s1_exit_lab (S1's winners are capped at 1.5R while a loser costs 1.07R). ",
    "前向紀錄已有": "The forward record has ", "筆且為正 —— 值得考慮把": " closes and is positive — worth considering switching on ",
    "打開。": ".", "在前向紀錄累積到 30 筆以上且為正之前，": "Until the forward record reaches 30+ closes and stays positive, ",
    "維持關閉。": " stays off.", "樣本外驗證的細節見": " Out-of-sample details on ",
    "未證明有優勢 · 樣本外淨負": "unproven edge · negative out of sample",
    "筆訊號 · 抱到底規則": " signals · hold rule", "信賴區間": "interval ", "（含 0）": " (contains 0)", "（不含 0）": " (clear of 0)",
    "淨損益": "Net", "獲利因子": "Profit factor", "分群 · 同一條出場規則": "Cohorts · same exit rule",
    "六種出場規則全部為負（抱到底、保本、減半、TP1 全出、移動停利…）—— 這就是 S2 沒有下單路徑的原因。":
        "All six exit rules are negative (hold, breakeven, half off, all at TP1, trailing…) — which is why S2 has no order path. ",
    "「很可能」是有意義的：舊帳只存總和，區間是最窄的可能值。": "\"Probably\" is doing real work: the old tally stores totals only, so the range is the narrowest possible. ",
    "看完整記分板 →": "Full scoreboard →",
    "還沒有訊號完成 48 小時的評估視窗。每一筆訊號都會在 48 小時後對真實 K 線重播、記分。":
        "No signal has completed its 48-hour window yet. Every signal is replayed against real candles 48h later and scored.",
    "尚無紀錄": "no record yet", "無紀錄": "no record", "確定為負": "negative", "很可能為負": "probably negative",
    "看不出優勢": "no edge", "樣本太少": "too few", "確定為正": "positive", "可能為正，未證明": "probably positive, unproven",
    "紀錄暫時無法讀取。": "The record is temporarily unavailable.",
    "S3 的損益在 Bybit 的": "S3's P&L lives in Bybit's ", "已平倉紀錄": "closed-P&L record",
    "裡，由帳本按「誰開的倉」歸屬（S1 鏡單、S3、手動共用一個子帳戶，交易所不知道是誰下的）。":
        ", attributed by the ledger by who opened the position (the S1 mirror, S3 and manual trades share one sub-account; the exchange does not know who ordered).",
    "帳本紀錄": "Ledger rows", "持有中": "Open", "正在讀 Bybit 已平倉紀錄…": "Reading Bybit closed P&L…",
    "實盤損益只有管理員看得到。": "Live P&L is visible to the admin only.",
    "每週一的日報用真實獲利因子判定每個引擎：10 筆以上且 PF &lt; 1 會印「不值得它承擔的風險」。手動平倉比例高時，這個數字量的是人、不是策略。":
        "Every Monday the daily report judges each engine by its real profit factor: 10+ trades with PF &lt; 1 prints \"not paying for its risk\". A high manual-close share means this number measures the operator, not the strategy.",
    "看實盤紀錄": "see live record", "實盤紀錄無法讀取": "live record unavailable", "Bybit 紀錄暫時無法讀取": "Bybit record temporarily unavailable",
    "Bybit 實盤 · 依帳本歸屬": "Bybit live · attributed by the ledger", "S3 翻轉引擎": "S3 flip engine", "S1 鏡單": "S1 mirror",
    "S4 掃描": "S4 scan", "尚無已平倉": "no closes yet", "不值得它的風險": "not paying for its risk",
    "Bybit 實盤 · 鏡單（帳本歸屬）": "Bybit live · mirror (ledger-attributed)",
    "重新開始計算（改記淨 R、扣手續費與滑價、且只在有槽位時才收訊號）。舊帳是毛的、不可比較，所以不顯示。":
        " the book restarted (net R, fees and slippage deducted, signals accepted only when a slot was free). The old book was gross and is not comparable, so it is not shown.",
    "尚無新紀錄": "no new record yet", "筆已結算 · 淨 R": " settled · net R", "樣本": "Sample",
    "之前的版本量了 90 筆：−0.022R ± 0.282，區間含 0。做空那一側從沒被量過，是應要求加上去的。":
        "The previous version measured 90 trades: −0.022R ± 0.282, interval containing 0. The short side has never been measured; it was added on request. ",
    "每一筆訊號和它之後發生的事都記在": "Every signal and what followed it is recorded on the ", "S4 頁": "S4 page",
    "未證明": "unproven",
    # ── the coin page's measured context (2026-09-27) ──
    "🎯 精準度 · 品質旗標與 ⭐ 精選門檻": "🎯 Precision · quality flags and the ⭐ premium gate",
    "項因子的方向統計 —— 不是加權分數，也不是預測": " factors, counted by direction — not a weighted score, not a prediction",
    "大盤 · BTC 趨勢": "Market · BTC regime", "時框一致性 · 4H/1H": "Timeframe agreement · 4H/1H",
    "趨勢強度 · ADX": "Trend strength · ADX", "波動 · 1h ATR / 價格": "Volatility · 1h ATR / price",
    "量能 · 最近一小時 vs 24h": "Volume · last hour vs 24h", "S4 五道關卡": "S4 five gates",
    "⭐ 精選門檻": "⭐ Premium gate", "與 BTC 同向": "aligned with BTC", "三關全過": "all three gates pass",
    "沒過的關：": "failed gates: ", "不到 ⭐ 精選等級": "below the ⭐ premium tier",
    "需求區內": "in demand zone", "供給區內": "in supply zone", "區間外": "outside zones",
    "順勢做多。": "trade with it, long. ", "順勢做空。": "trade with it, short. ",
    "實測：與大盤同向的訊號 57% 先到 TP1，逆勢只有 41%": "Measured: signals aligned with it reach TP1 first 57% of the time, counter-regime 41%",
    "BTC 盤整 —— 沒有方向濾網；⭐ 精選要求與大盤同向，所以此刻不會發": "BTC is ranging — no directional filter; the ⭐ tier requires alignment, so nothing fires now",
    "K 線不足以算": "not enough candles for ", "時框不一致": "timeframes disagree",
    "有趨勢": " trending", "盤整；共振訊號在這裡最常失準": "ranging; confluence signals fail most often here",
    "本專案 60 天回放量到最好的組合：58.7% 先到 TP1（原始訊號約 49%）": "the best combination in this project's 60-day replay: 58.7% first to TP1 (raw feed ~49%)",
    "前四關通過 · 未平倉未查": "first four gates passed · OI not checked", "通過 · ": "passed · ", "卡在 · ": "stopped at · ",
    "價格正在新鮮的需求區內": "price is inside a fresh demand zone", "價格正在新鮮的供給區內": "price is inside a fresh supply zone",
    "不在任何新鮮區間內": "outside every fresh zone", "附近沒有新鮮的供需區": "no fresh supply/demand zone nearby",
    "沒有量能確認": "no volume confirmation",
}


# ── 🐋 OI 異常 / 📦 供需區進場 cards (2026-09-27) ───────────────────────────
CARDS_0927 = {
    # Whole-node labels (the markup wraps each in its own element).
    "建倉": "Builds", "平倉": "Unwinds", "進行中": "Open", "順勢 + 5m✓": "With trend + 5m✓",
    "已結算": "settled", "未通知": "not alerted", "只列": "showing last", "小時內": "hours",
    "檔": "coins", "進": "in", "價": "px", "小型": "small", "中型": "mid", "大型": "large", "判讀": "Read", "切面": "Cut", "整體": "All", "反向": "reversal", "延續": "continuation",
    "h 後": "h later", "4h 後": "after 4h", "📐 回放": "📐 Replay", "📓 實盤累積": "📓 Live record",
    "事後驗證": "Scored afterwards", "累積": "So far", "筆結案、": "closed, ", "筆等待中；不到": "pending; no verdict under",
    "筆不下結論。": "events.", "反向率": "reversal rate", "延續率": "continuation rate",
    "空單回補": "short covering", "多單平倉": "long liquidation",
    "5m 也在區間": "5m also in zone", "去掉最賺 5 檔": "Minus the best 5 coins",
    "多半延續": "mostly continued", "多半反轉": "mostly reversed",
    # Longer phrases, substituted anywhere.
    "這一類目前沒有 —— 換個篩選看看。": "None of this kind right now — try another filter.",
    "這個篩選目前沒有 —— 其他 ": "Nothing under this filter — the other ",
    " 筆在「全部」。": " are under \u300cAll\u300d.",
    " —— 每筆上板的堆積都拿真實 K 線在 1h / 4h / 24h 後對答案。建倉看":
        " — every pile-up on the board is checked against real candles 1h / 4h / 24h later. Builds show the ",
    "（價格轉頭 = 擁擠的一方被軋），平倉看": " (price turned = the crowded side got squeezed); unwinds show the ",
    "還沒有結案的樣本 —— 第一批 1h 結果會在下一次堆積後一小時出現。":
        "No scored events yet — the first 1h results appear an hour after the next pile-up.",
    "建倉後 24h 內對堆積方向最大反向幅度中位數 ": "Median largest move against the crowd within 24h of a build: ",
    "—— 這就是「燃料」實際燒了多少。": "— how much of the \u201cfuel\u201d actually burned.",
    "樣本不足（": "too few events (",
    "反向擠壓成立：多數時候價格轉頭": "squeeze confirmed: price usually turned",
    "沒有擠壓：多數時候順著堆積方向走": "no squeeze: price usually kept going with the crowd",
    "分不出來（區間含 50%）": "cannot tell (the interval contains 50%)",
    "罕見度：跟自己近 5 天比的排名": "rarity: rank against its own last 5 days",
    "（信賴區間含 0）；順勢那半邊還有 ": " (CI contains 0); the with-trend half still ",
    "。前半段時間也測不出來 —— 只有一段行情，還不是結論。":
        ". The first half of the window could not show it either — one regime, not a conclusion.",
}


# ── 2026-09-29: the two-way audit's leftovers (English mode) ────────────────
# Owner: 「make sure all pages will be full English or Chinese based on the
# mode」. These are the 中文 strings a real English-mode render still showed.
# Sentences built around numbers are split into FRAGMENTS long enough (4+
# 中文 characters) to be replaced safely inside the node; the number stays
# where it was. Anything shorter goes through SUB_OK or a pattern in
# static/i18n_en_zh.js (WOLF_ZH_EN_PATTERNS).
CARDS_0929 = {
    # dashboard
    "行情專區": "Market", "中樞": "Hub", "頁面會自動更新；這是立即重抓": "The page refreshes itself; this fetches now", "台灣50指數": "Taiwan 50 Index",
    "同一根 K 同時碰到停損和停利 → 算停損": "a bar touching both stop and target → counted as the stop",
    "未平倉本身無法指認誰是主動方。": "OI alone cannot name the aggressor. ",
    "罕見度 = 跟該幣自己過去 10 天、同樣長度的變化比的排名，不是機率 （2h／6h／12h／24h 各自比自己，取最短的那個）。":
        "Rarity = rank against the coin's own changes of the same length over the past 10 days, not a probability (2h/6h/12h/24h each against itself, the shortest shown).", "遊戲 / 元宇宙": "Gaming / Metaverse", "發出時已失效": "void at alert time",
    "中樞＝連續三段走勢重疊出來的價格區間，也就是市場真的待過的地方。區間的上下緣由重疊決定，不是均線；但要看幾天是設定的，這裡用近 600 根日線。":
        "A hub is the price range three consecutive swings overlap in — where the market actually spent time. Its edges come from the overlap, not a moving average; how far back to look is a setting — here the last 600 daily bars.",
    "強力區域被刺穿後收回原側 = 區域守住。突破訊號已停用（實測方向比擲硬幣還差）。":
        "A strong zone pierced and then reclaimed = the zone held. Break signals are off (their direction measured worse than a coin flip). ",
    "= 5 分線在同一個價位也有強區間": "= the 5m chart has a strong zone at the same level",
    # the books' basis texts (strategy4_outcomes, flip/zone/vegas_outcomes, trade_costs)
    "發出警報那一刻的價格（2026-09-28 起；之前的紀錄用訊號那根 K 的收盤價，平均樂觀約 0.1R）。發出時已失效的訊號（已過停損／停利，或停損距離不符規則）不發警報、不計分，只計數":
        "the price when the alert was published (since 2026-09-28; earlier rows used the signal candle's close, ~0.1R optimistic on average). Signals already void at alert time (past the stop or target, or a stop distance outside the rules) are not alerted or scored, only counted",
    "發出警報那一刻的價格（2026-09-28 起；之前的紀錄用下一根 K 的開盤價）。N 小時 = 警報後至少 N 小時收盤的那根 K":
        "the price when the alert was published (since 2026-09-28; earlier rows used the next candle's open). N hours = the first candle closing at least N hours after the alert",
    "進場價 − ": "entry − ", "停損距離": "stop distance",
    "區間另一側再加緩衝（結構性停損；距離不在 ": "beyond the zone's far side plus a buffer (structural stop; no trade when the distance is outside ",
    " 之間就不進場）": ")",
    "翻轉區下緣再往下 0.15%（結構性停損，不是固定百分比）": "0.15% below the flip zone's lower edge (a structural stop, not a fixed percentage)",
    "訊號價 ± ": "signal price ± ", "訊號價 + ": "signal price + ",
    "（價位固定；R 從發出價重算）": " (levels fixed; R re-measured from the alert price)",
    "（價位固定；R 從發出價重算，所以不一定是 2）": " (levels fixed; R re-measured from the alert price, so not always 2)",
    "資金費率未計入 R —— 實測影響很小：最近 70 筆平均 ": "Funding is not in R — measured to be tiny: last 70 trades average ",
    "R／筆，最差一筆 ": "R/trade, worst single trade ",
    "R（2026-09-28，Binance 真實資金費率）": "R (2026-09-28, Binance's real funding rates)",
    "資金費率（持倉過夜的成本）尚未計入": "funding (the cost of holding overnight) is not included",
    "已扣手續費": "net of fee",
    # /coin factor notes (coin_analysis)
    "沒有足夠的資金費率歷史": "not enough funding history",
    "在常態範圍內（中位 ": "within its normal range (median ", "），不做多空偏見": ") — no long/short bias",
    "多單付錢給空單且異常高 —— 擁擠的多方": "longs paying shorts, unusually high — a crowded long side",
    "空單付錢給多單且異常高 —— 擁擠的空方": "shorts paying longs, unusually high — a crowded short side",
    "K 線不足，無法算出基準": "not enough candles to set a baseline",
    "資金流在基準之上（近 200 根的第 ": "money flow above its baseline (percentile ",
    "資金流在基準之下（近 200 根的第 ": "money flow below its baseline (percentile ",
    " 百分位） · 來源：": " of the last 200 bars) · source: ",
    "資金流在基準之上": "money flow above its baseline", "資金流在基準之下": "money flow below its baseline",
    "真實主動買賣": "real taker trades", "收盤位置估算": "estimated from close position",
    " —— 只看不投票：當方向濾網實測每筆 ": " — shown, never votes: as a direction filter it measured per trade ",
    "沒有成交量資料": "no volume data",
    "主動買盤佔 ": "takers buying ", "% —— 買方主導": "% — buyers in control",
    "主動買盤僅 ": "takers buying only ", "% —— 賣方主導": "% — sellers in control",
    "主動買賣接近均衡（買 ": "taker buying and selling roughly balanced (buy ",
    "未平倉歷史不足，沒有讀數": "not enough open-interest history — no reading",
    "沒有多空比資料": "no long/short ratio data",
    " 倍偏多 —— 過度擁擠（反向解讀）": "× long — overcrowded (read contrarian)",
    " 倍偏空 —— 過度擁擠（反向解讀）": "× short — overcrowded (read contrarian)",
    "多空情緒均衡（多方 ": "long/short sentiment balanced (longs ",
    "缺少大戶或散戶多空比，沒有讀數": "missing whale or retail long/short ratio — no reading",
    "24 小時資料不足": "not enough 24h data",
    "% —— 幣種本身存在額外賣壓": "% — extra selling of its own", "% —— 幣種本身有額外買盤": "% — extra buying of its own",
    "與 BTC 同步（差 ": "moving with BTC (difference ",
    "壓力翻支撐成立（": "resistance flipped to support (", " 回踩不破）": " held on the retest)",
    "上方無前高壓力（區間新高）": "no prior high overhead (range high)",
    "上方最近壓力還有 ": "nearest resistance above: ",
    "BTC 1h 站在上升的 EMA50 之上 —— 順勢做多。實測：與大盤同向的訊號 57% 先到 TP1，逆勢只有 41%":
        "BTC 1h is above a rising EMA50 — trade with it, long. Measured: signals aligned with it reach TP1 first 57% of the time, counter-regime 41%",
    "BTC 1h 跌破下降的 EMA50 —— 順勢做空。實測：與大盤同向的訊號 57% 先到 TP1，逆勢只有 41%":
        "BTC 1h is below a falling EMA50 — trade with it, short. Measured: signals aligned with it reach TP1 first 57% of the time, counter-regime 41%",
    "BTC 盤整 —— 沒有方向濾網；⭐ 精選要求與大盤同向，所以此刻不會發":
        "BTC is ranging — no direction filter; ⭐ premium requires alignment with the market, so none fire right now",
    "K 線不足以算 4H EMA50 / 1H EMA200": "not enough candles for 4H EMA50 / 1H EMA200",
    "4H EMA50 與 1H EMA200 之上 —— S1 的 4H 濾網和 S2/S4 的 EMA200 門檻都同意做多":
        "above the 4H EMA50 and 1H EMA200 — S1's 4H filter and the S2/S4 EMA200 gate both agree on long",
    "4H EMA50 與 1H EMA200 之下 —— 兩個時框都同意做空": "below the 4H EMA50 and 1H EMA200 — both timeframes agree on short",
    "時框不一致（4H 在上、1H 在下）—— S1 的 4H 濾網會擋掉其中一邊": "timeframes disagree (4H above, 1H below) — S1's 4H filter will block one side",
    "時框不一致（4H 在下、1H 在上）—— S1 的 4H 濾網會擋掉其中一邊": "timeframes disagree (4H below, 1H above) — S1's 4H filter will block one side",
    "K 線不足以算 ADX": "not enough candles for ADX",
    " —— 盤整；共振訊號在這裡最常失準（⭐ 精選要求 ≥": " — ranging; confluence signals miss most here (⭐ premium requires ≥",
    "價格正在強支撐區內 —— 供需區引擎的 LONG 條件。": "Price is inside a strong demand zone — the zone engine's LONG condition. ",
    "價格正在強壓力區內 —— 供需區引擎的 SELL 條件。": "Price is inside a strong supply zone — the zone engine's SELL condition. ",
    "實測順勢 +0.175R / 逆勢 −0.032R（3,653 筆重播），帳本 2026-08-20 重算中":
        "measured with-trend +0.175R / counter-trend −0.032R (3,653 replayed); book being recomputed since 2026-08-20",
    "不在任何強區間內 · ": "not inside any strong zone · ", "上方壓力區 +": "resistance zone above +",
    "下方支撐區 −": "support zone below −", "附近沒有強的供需區": "no strong zone nearby",
    "K 線不足以算 ATR": "not enough candles for ATR", "K 線不足以比較量能": "not enough candles to compare volume",
    "1h ATR 是價格的 ": "1h ATR is ", "天花板之下 —— S1 實驗室唯一一致的改善：天花板越緊期望值越高（31 檔、多空皆轉正）":
        "ceiling — the one consistent improvement in the S1 lab: the tighter the ceiling, the higher the expectancy (31 coins, both sides turn positive)",
    " —— S1 的訊號在高波動幣種上歷史上是虧的": " — S1's signals have historically lost on high-volatility coins",
    "最近一小時成交量是過去 24h 平均的 ": "last hour's volume is the 24h average × ",
    " 倍 —— 沒有量能確認": " — no volume confirmation",
    " 倍 —— 量能是隧道翻多唯一有效的濾網（+0.12R，以 1h ≥3× 量）；但單獨追量能實測 −0.054R，它是確認、不是理由":
        " — volume is the only filter that works for the tunnel reclaim (+0.12R at 1h ≥3×); chasing volume alone measured −0.054R: a confirmation, not a reason",
    "儀表沒有讀數": "no meter reading", "近一小時價格方向": "price direction, last hour", "近一日價格方向": "price direction, last day",
    "資金流 CVD · 主動買賣累積": "Money flow CVD · cumulative taker delta", "價格結構": "Price structure",
    "動能 1H": "Momentum 1H", "動能 24H": "Momentum 24H", "資金費率": "Funding rate",
    "與 BTC 同向": "aligned with BTC", "未平倉量": "Open interest", "Binance 永續": "Binance perp",
    "OI / 市值": "OI / market cap", "24h 成交額": "24h turnover", "📈 圖表 · 1h": "📈 Chart · 1h",
    "壓力支撐（隱藏）": "Levels (hidden)", "壓力支撐": "Levels", "信心分數 0–100": "Confidence score 0–100",
    "本系統的策略怎麼看": "What this system's strategies say", "S9 趨勢突破": "S9 Trend Breakout",
    "S9 突破通道（僅參考）": "S9 Breakout Channel (reference only)", "S7 大幣波段": "S7 Large-Cap Swing",
    "S2 儀表": "S2 Meter", "S4 五道關卡": "S4 Five Gates",
    "唯一通過無後見之明測試的規則：BTC/ETH 2018–2026 年化 +36%、最大回撤 −37%（現貨 1x）· 紙上追蹤中":
        "The only rule that passed the no-hindsight test: BTC/ETH 2018–2026 +36%/yr, max drawdown −37% (spot 1x) · paper-tracked",
    "這條規則只在 BTC/ETH 驗證過；放到其他幣做無後見之明測試是虧的（5 檔組合年化 −15%）":
        "This rule is only validated on BTC/ETH; on other coins the no-hindsight test loses (5-coin basket −15%/yr)",
    "今日前 40 大回測 +3.1%/筆，但改用當時的前 40 大只剩 +1.27%，區間含 0 —— 紙上":
        "Backtest on today's top 40: +3.1%/trade — on the top 40 of the time only +1.27%, interval includes 0 — paper",
    "實測扣成本後為負（毛利 +0.164 ATR < 成本 0.772 ATR）—— 只當參考":
        "Negative after costs as measured (gross +0.164 ATR < cost 0.772 ATR) — reference only",
    " 筆，信賴區間仍含 0 —— 未驗證": " trades, the interval still includes 0 — unproven",
    "流動性→三角→EMA200 斜率→結構位→背離 全過；紀錄自 2026-08-19 重新累積，尚無把握":
        "liquidity → triangle → EMA200 slope → structure → divergence all passed; the record restarted 2026-08-19, no confidence yet",
    "五道關卡由便宜到昂貴依序檢查，第一道沒過的就是答案（未平倉那關需 Bybit 資料，此處未查）":
        "The five gates run cheapest first; the first one that fails is the answer (the OI gate needs Bybit data and is not checked here)",
    "💥 爆倉地圖 · 模型推估，不是成交紀錄": "💥 Liquidation map · a model estimate, not recorded fills",
    "⚠️ 這頁是「現在的條件」，不是預測。每個因子都是實際量到的數字，但把它們加權成一個分數等於宣稱知道哪個因子比較重要 —— 本專案沒有量過，所以這裡只數「幾項偏多、幾項偏空」。前三項（大盤趨勢、時框一致、ADX）和品質旗標是本專案量過確實有差的條件；其餘是慣例讀法。本專案量過 48 組高勝率設定有 46 組在賠錢。":
        "⚠️ This page shows current conditions, not a prediction. Every factor is a measured number, but weighting them into one score would claim to know which matters more — this project has not measured that, so it only counts how many lean long and how many lean short. The first three (market trend, timeframe agreement, ADX) and the quality flags are conditions this project measured to matter; the rest are conventional reads. This project measured 48 high-win-rate setups: 46 lose money.",
    # /strategies
    "中位數那筆": "median trade", "（這條的中位數是正的 —— 一半以上的單子直接賺）": " (this rule's median is positive — more than half its trades make money)",
    "平均持有 ": "average hold ", " 筆還太少，看不出回測那個數字。": " trades is too few to show the backtest's number.",
    "已扣成本 ": "net of costs ",
    # /reality
    "1R 後移動停利": "trail after 1R", "抱到底": "hold", "TP1 減半": "half at TP1", "TP1 全出": "all out at TP1",
    "減半 + 保本": "half + breakeven", "TP1 後移到成本": "breakeven after TP1", "高信心": "high conviction", "⭐ 精選": "⭐ premium",
    # /market
    "未平倉上升 = 有人開新倉；下降 = 有人平倉。配合價格方向推測是哪一邊 —— 這是":
        "OI rising = new positions opening; falling = positions closing. Paired with price direction it suggests which side — this is ",
    "， 未平倉本身無法指認誰是主動方。罕見度 = 跟該幣自己過去 10 天、同樣長度的變化比的排名，不是機率 （2h／6h／12h／24h 各自比自己，取最短的那個）。":
        ", OI alone cannot name the aggressor. Rarity = rank against the coin's own changes of the same length over the past 10 days, not a probability (2h/6h/12h/24h each against itself, the shortest one shown).",
    # /stocks, /bybit, /health, /copy
    "Constituents ≈ 台灣50指數 (top 50 by market cap, list as of 2026-07). Quotes from TWSE; volume in 張 (1 張 = 1,000 shares).":
        "Constituents ≈ the Taiwan 50 Index (top 50 by market cap, list as of 2026-07). Quotes from TWSE; volume in lots (1 lot = 1,000 shares).",
    "⟳ 重啟": "⟳ Restart",
    "跟隨 Strategy 3 · Bybit 自動交易（XAUT）": "Follow Strategy 3 · automatic Bybit trading (XAUT)",
    "— 不會真的下單，只記錄。管理員開啟 COPY_TRADING_LIVE 後才會真實執行。": "— no real orders, recording only. Real execution starts only after the admin turns on COPY_TRADING_LIVE.",
    "權限 — 這樣別人拿到也搬不走你的錢。": "permission — so anyone who gets the key still cannot move your money.",
    "（只允許本系統的伺服器）。": " (only this system's server is allowed).",
    "③ 金鑰在伺服器以加密方式保存，不會出現在畫面、紀錄或訊息裡。": "③ Keys are stored encrypted on the server and never appear on screen, in logs or in messages.",
    "⚠️ 這是真實資金交易，可能虧損。": "⚠️ This trades real money and can lose.",
    "過去績效不代表未來，請自行評估、量力而為，本服務不構成投資建議。": "Past performance does not predict the future. Judge for yourself and risk only what you can afford; this service is not investment advice.",
    "我的跟單設定": "My copy settings",
    "系統每次真實進出場，會用你的保證金在你自己的帳戶下同方向單": "Every time the system really enters or exits, it places the same-direction order in your own account with your margin",
    "只需「derivatives trading」權限，關閉提現。金鑰驗證只做唯讀查詢，不會下單。": "Only the “derivatives trading” permission, withdrawals off. Key verification makes read-only calls and never places an order.",
    "每筆保證金（USDT）": "Margin per trade (USDT)", "提交並驗證金鑰": "Submit and verify keys",
    "管理員 · 跟單者名單": "Admin · followers", "目前沒有人提交金鑰。": "Nobody has submitted keys yet.",
    "開啟一位跟單者＝核准他用真實資金跟單（還需系統主開關 COPY_TRADING_LIVE=true）。": "Turning a follower on = approving them to copy with real money (the master switch COPY_TRADING_LIVE=true is also required).",
    "貼上 API Key": "Paste API Key", "貼上 API Secret": "Paste API Secret",
    # attributes
    "Edit layout — 排序、隱藏看板": "Edit layout — reorder and hide boards",
    "搜尋幣種：篩選所有看板，Enter 開啟分析": "Find a coin: filter every board, Enter opens the analysis",
    "只推送前瞻紀錄通過的策略到這支手機": "Only strategies whose forward record passes reach this phone", "篩選": "Filter",
    # the ⭐ toggle's first paint, before its script relabels it (2026-10-02)
    "⭐ 只看最佳篩選": "⭐ Best filters only",
}


def table() -> dict:
    """The whole ZH → EN map."""
    out = {}
    for part in (TITLES, SUBTITLES, VERDICTS, STATES, WORDS, HUB, CARDS_0927, CARDS_0929, SUB_OK):
        out.update(part)
    return out


def as_js() -> str:
    """Emit static/i18n_zh_en.js. Generated, not hand-maintained, so the
    Python table stays the single source of truth that coverage() measures."""
    import json
    rows = sorted(table().items(), key=lambda kv: (-len(kv[0]), kv[0]))
    body = ",\n".join(f"  {json.dumps(k, ensure_ascii=False)}: "
                      f"{json.dumps(v, ensure_ascii=False)}" for k, v in rows)
    sub_ok = json.dumps(sorted(SUB_OK), ensure_ascii=False)
    return ("/* GENERATED from i18n_table.py — do not edit by hand.\n"
            " * 中文 → English for the web UI. Applied by static/i18n.js as a\n"
            " * longest-first substring replacement over text nodes.\n"
            " * WOLF_ZH_EN_SUB lists the SHORT keys that are safe to replace\n"
            " * inside a larger string; everything else short must be the\n"
            " * whole node. See the SUB_OK note in i18n_table.py.\n"
            " */\n"
            "window.WOLF_ZH_EN = {\n" + body + "\n};\n"
            "window.WOLF_ZH_EN_SUB = " + sub_ok + ";\n")


if __name__ == "__main__":
    import os
    dst = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "static", "i18n_zh_en.js")
    with open(dst, "w", encoding="utf-8") as f:
        f.write(as_js())
    print(f"wrote {dst} — {len(table())} phrases")
