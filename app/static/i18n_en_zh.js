/* English → 繁體中文, second table (2026-09-29), plus PATTERN rules.
 *
 * Owner: 「make sure all pages will be full English or Chinese based on the
 * mode」. A two-way audit of every logged-in page found 571 English UI
 * strings still showing in 中文 mode and 149 Chinese ones in English mode.
 * Two kinds of gap:
 *
 *   FIXED PHRASES the first table never had — /market, /health, /reality,
 *   /strategy2, /account, /bybit, /stocks were written in English and only
 *   the navigation was ever translated. WOLF_EN_ZH below; i18n.js merges it
 *   into its DICT (exact whole-node match, as before).
 *
 *   TEXT BUILT WITH NUMBERS INSIDE — "updated 5:46 PM", "across 15 pairs",
 *   "BTC · score 58/100". An exact-match table can never reach these, so
 *   they are PATTERNS: [regex over the whole trimmed node, replacement].
 *   WOLF_EN_ZH_PATTERNS runs in 中文 mode, WOLF_ZH_EN_PATTERNS in English.
 *
 * NOT translated, on purpose: news headlines and event summaries (articles,
 * in the outlet's own language — marked data-i18n-content), company and
 * chain names, raw log lines, tickers and trading acronyms.
 */
window.WOLF_EN_ZH = {
  // ── shared ─────────────────────────────────────────────────────────────
  "Refresh": "重新整理", "↻ Refresh": "↻ 重新整理", "refresh": "重新整理",
  "Today": "今天", "Total": "合計", "Price": "價格", "Name": "名稱", "Ticker": "代號",
  "Side": "方向", "Size": "數量", "Type": "類型", "Time": "時間", "Mode": "模式",
  "Mode:": "模式：", "Close": "平倉", "Reset": "重設", "Manage": "管理", "Amount": "數量",
  "Flags": "標記", "Trigger": "觸發價", "Asset": "資產", "Trades": "筆數", "Win rate": "勝率",
  "Win%": "勝率", "7 days": "7 天", "Unrealized P&L": "未實現損益", "Realized P&L": "已實現損益",
  "wallet + unrealized": "錢包 + 未實現", "free margin": "可用保證金", "Notional": "名目價值",
  "Mark": "標記價格", "Liq.": "強平價", "open": "開盤", "closed": "收盤", "High": "最高",
  "full page →": "完整頁面 →", "No open positions.": "目前沒有持倉。",
  "No open orders.": "目前沒有掛單。", "Main navigation": "主選單",
  "What it measured": "實際量到的", "Charting by TradingView": "圖表由 TradingView 提供",
  "L1 Chains": "L1 公鏈", "MARKET": "市場", "INTEL": "脈動", "PERFORMANCE": "績效",

  // ── /market ────────────────────────────────────────────────────────────
  "Total 24h Volume": "24 小時總成交量", "Total Open Interest": "總未平倉量",
  "live positions outstanding": "目前仍在場上的倉位", "Avg Funding": "平均資金費率",
  "longs pay shorts (bullish lean)": "多方付給空方（偏多）",
  "shorts pay longs (bearish lean)": "空方付給多方（偏空）",
  "BTC Dominance": "BTC 市佔率", "🗓 US macro this week": "🗓 本週美國總經",
  "🐋 Crowd radar": "🐋 群眾雷達", "💥 Liquidations": "💥 爆倉",
  "— live from Binance · Bybit · OKX": "— 即時來自 Binance · Bybit · OKX",
  "Longs liquidated": "多單被強平", "longs forced out (price fell)": "多單被迫出場（價格下跌）",
  "Shorts liquidated": "空單被強平", "shorts forced out (price rose)": "空單被迫出場（價格上漲）",
  "Largest single": "最大單筆", "By exchange": "依交易所", "Timeline": "時間軸",
  "■ longs": "■ 多單", "■ shorts": "■ 空單", "per bucket": "每一格",
  "🐋 Whale vs Crowd Positioning": "🐋 巨鯨 vs 散戶部位",
  "Binance top traders vs all accounts · taker flow · 1h": "Binance 大戶 vs 全部帳戶 · 主動買賣 · 1 小時",
  "🐋 Whales": "🐋 巨鯨", "👤 Retail": "👤 散戶", "Taker B/S": "主動買/賣",
  "Futures — Volume · OI · Funding": "期貨 — 成交量 · 未平倉 · 資金費率",
  "Open Interest": "未平倉量", "short covering": "空單回補", "longs building": "多單建倉",
  "shorts piling in": "空單湧入", "longs unwinding": "多單平倉",
  "On-Chain TVL": "鏈上鎖倉量 TVL", "Total value locked in DeFi": "DeFi 總鎖倉價值",
  "Sentiment & Macro": "情緒與總經", "alternative.me · CNBC": "alternative.me · CNBC",
  "Greed": "貪婪", "Extreme Greed": "極度貪婪", "Fear": "恐懼", "Extreme Fear": "極度恐懼",
  "Neutral": "中性", "US Indices": "美股指數", "🌍 Recent Big Events": "🌍 近期重大事件",
  "what the Events topic got · 3 days": "事件頻道近 3 天收到的",
  "📰 News + Sentiment": "📰 新聞 + 情緒",
  "Share of the total crypto market cap held by BTC — rising dominance = money hiding in BTC, falling = rotating into alts":
    "BTC 佔整體加密市值的比例 —— 上升 = 資金躲進 BTC，下降 = 輪動到山寨幣",
  "Whales and the crowd are leaning opposite ways": "巨鯨和散戶站在相反的方向",
  "Whales and the crowd lean the same way": "巨鯨和散戶站在同一邊",
  "Open-interest change over 24h vs price direction — the crowding read": "24 小時未平倉變化 vs 價格方向 —— 擁擠程度",
  "headline mood: bullish": "標題情緒：偏多", "headline mood: neutral": "標題情緒：中性",
  "headline mood: bearish": "標題情緒：偏空",

  // ── /stocks ────────────────────────────────────────────────────────────
  "Stock $": "股價 $", "Δ Day": "今日漲跌", "Perp vs Stock": "永續 vs 股價", "Price NT$": "價格 NT$",
  "09:30–16:00 New York · Mon–Fri": "09:30–16:00 紐約時間 · 週一至週五",
  "= Binance's 24/7 tokenized-stock perp price against the real stock quote. While the US market is":
    "＝ Binance 24/7 代幣化股票永續合約價格 對比 真實股價。美股",
  "the gap shows where crypto traders think the stock will open; while it is":
    "時，差距代表幣圈交易者認為股票會怎麼開盤；",
  "it is the perp's premium (+) / discount (−). Rows without a perp show —. These perps are excluded from the trading engines (EXCLUDE_TRADFI_PERPS) — this table is watch-only.":
    "時，就是永續合約的溢價（+）／折價（−）。沒有永續合約的列顯示 —。這些永續合約不會被交易引擎使用（EXCLUDE_TRADFI_PERPS）—— 本表只供觀察。",
  "Sources: TWSE MIS · Yahoo Finance · Binance Futures — auto-refresh 30s while visible.":
    "資料來源：TWSE MIS · Yahoo Finance · Binance 期貨 —— 頁面開著時每 30 秒自動更新。",

  // ── /account ───────────────────────────────────────────────────────────
  "Live USD-M account — balance, positions & open orders": "即時 USD-M 帳戶 —— 餘額、持倉與掛單",
  "Margin balance": "保證金餘額", "Wallet balance": "錢包餘額", "realized USDT": "已實現 USDT",
  "open positions": "持倉中", "of 10 max": "上限 10", "Open orders": "掛單",
  "resting + brackets": "掛單 + 停損停利", "Limit price": "限價", "Realized P&L history": "已實現損益紀錄",
  "bot + manual": "機器人 + 手動", "No realized P&L yet.": "還沒有已實現損益。",
  "Leverage:": "槓桿：", "Margin/trade:": "每筆保證金：", "Max concurrent:": "同時最多：",
  "Take-profit:": "停利：", "single @ TP2": "單一目標 @ TP2",
  "This page reads directly from Binance (cached ~5s) and auto-refreshes.": "本頁直接讀取 Binance（快取約 5 秒）並自動更新。",
  "replaces a position's SL/TP,": "會替換持倉的停損／停利，",
  "cancels all its SL/TP,": "會取消它所有的停損／停利，",
  "exits at market — these are the only actions that write.": "以市價出場 —— 只有這幾個動作會真的下單。",

  // ── /bybit ─────────────────────────────────────────────────────────────
  "Vegas Flag Flip — signals from Bybit charts (per-symbol feed), orders on Bybit":
    "Vegas 旗型翻轉 —— 訊號來自 Bybit 圖表（逐幣種資料），在 Bybit 下單",
  "whole account — incl. manual & 🪞 mirror trades": "整個帳戶 —— 含手動與 🪞 鏡像交易",
  "Alert-only": "只發警報", "Live": "實盤",
  "flag-flip: score ≥70 · ADX ≥20 · SL 1.5% — OCC stop per card": "旗型翻轉：分數 ≥70 · ADX ≥20 · 停損 1.5% —— OCC 停損見各卡",
  "Signal status": "訊號狀態",
  "S3 + 🪞 mirror (manual positions not listed)": "S3 + 🪞 鏡像（手動倉不列）",
  "why each symbol does/doesn't have a position — size and timeframe differ per symbol": "每個幣種為什麼有／沒有持倉 —— 數量與時框依幣種不同",
  "Execution config": "執行設定",
  "This page reads directly from Bybit (live, uncached) and auto-refreshes every 8s.": "本頁直接讀取 Bybit（即時、不快取），每 8 秒自動更新。",
  "exits a position at market (reduce-only) — the scanner notices within ~45s and stands down for that symbol until the next flag, exactly as if the stop had been hit or you'd closed it by hand on Bybit. There is no manual Set/Reset here: Strategy 3 manages its own emergency stop and exits only on the opposite flag.":
    "以市價平掉持倉（只減倉）—— 掃描器約 45 秒內會發現，並對該幣種停手直到下一個旗型，就像停損被打到或你在 Bybit 手動平倉一樣。這裡沒有手動設定／重設：策略三自己管理緊急停損，只在反向旗型時出場。",

  // ── /performance ───────────────────────────────────────────────────────
  "Both real accounts + the bot's tracked signals, in one place": "兩個真實帳戶 + 機器人追蹤的訊號，一頁看完",
  "Clear History": "清除紀錄", "Equity (margin balance)": "權益（保證金餘額）",
  "Net all-time": "累計淨損益", "Equity (unified account)": "權益（統一帳戶）",
  "📈 Equity curve — real account totals": "📈 權益曲線 —— 真實帳戶總額",
  "7 days · balances, not simulated P&L": "7 天 · 帳戶餘額，不是模擬損益",
  "Which strategy's tracked signals the Signals/Trade-Log tabs show": "訊號／交易紀錄分頁顯示哪個策略追蹤的訊號",

  // ── dashboard chrome that still leaked ─────────────────────────────────
  "BTC trend regime — gates every trade (LONGs blocked in BEAR, SHORTs in BULL)": "BTC 趨勢狀態 —— 決定每筆交易（空頭擋多單，多頭擋空單）",
  "Time since last scan": "距上次掃描", "Open in Strategy 2": "在策略二開啟",
  "Open the full Binance account page": "開啟 Binance 完整帳戶頁", "Open the full Bybit account page": "開啟 Bybit 完整帳戶頁",
  "Realized P&L closed today (bot + manual, excl. fees)": "今日已實現損益（機器人 + 手動，未扣手續費）",
  "Cumulative realized P&L (last trades)": "累計已實現損益（最近交易）",
  "Strategy 3 (Vegas Flag Flip) — long/short/flat per symbol": "策略三（Vegas 旗型翻轉）—— 各幣種 多／空／空手",

  // ── /coin, /funnel, /copy ──────────────────────────────────────────────
  "reclaim": "站回", "turn": "轉向", "buyer": "買盤", "surge": "放量", "confirmed": "確認", "fired": "觸發",
  "Bybit API Key": "Bybit API 金鑰", "Bybit API Secret": "Bybit API 密鑰",

  // ── /strategy2 ─────────────────────────────────────────────────────────
  "· Confidence Meter": "· 信心儀表", "Last:": "最新：", "Live chart · TV.pine mirror": "即時圖表 · TV.pine 鏡像",
  "⛶ Fullscreen": "⛶ 全螢幕", "Meter score (bottom pane, 0–100)": "儀表分數（下方窗格，0–100）",
  "1h candles + TV.pine's full moving-average layer, each line its own colour — the": "1 小時 K 線 + TV.pine 完整的均線層，每條線有自己的顏色 ——",
  "stack, the": "排列、", "Double Tunnel": "雙隧道",
  "(144/169 inner · 288/338 outer) and the slope-coloured": "（內 144/169 · 外 288/338），以及依斜率上色的",
  "(green rising / red falling). EMAs are computed on the same 1h window as the meter, so the lines agree with the factors on the left. SMC structure, trend-line breaks and MSB order-blocks aren't drawn here — hit":
    "（綠 = 上升，紅 = 下降）。EMA 與儀表用同一段 1 小時資料計算，所以線和左邊的因子一致。SMC 結構、趨勢線突破和 MSB 訂單塊不畫在這裡 —— 點",
  "Open in TradingView": "在 TradingView 開啟", "Open in TradingView ↗": "在 TradingView 開啟 ↗",
  "to see the full indicator on your account.": "在你的帳號看完整指標。",
  "📏 Measured record · every fired signal, replayed": "📏 實測紀錄 · 每一個觸發的訊號都重播過",
  "reached the target first": "先碰到目標", "Profit factor": "獲利因子", "losses exceed gains": "虧損大於獲利",
  "Every signal is replayed against the real candles that followed (stop checked before target inside the same candle) under the published plan: hold for TP2, full stop at SL. This is why the scanner has":
    "每個訊號都用之後真實的 K 線重播（同一根 K 內先檢查停損、再檢查目標），照公布的計畫：抱到 TP2、打到停損全出。這就是為什麼掃描器",
  "no order path": "沒有下單功能",
  "— a signal that loses on its own record is published with that record beside it, not wired to an account.": "—— 自己紀錄是虧損的訊號，會連同紀錄一起公布，而不是接到帳戶上。",
  "Full board with confidence intervals →": "完整看板與信賴區間 →", "Market Confidence Heatmap": "市場信心熱力圖",
  "The meter score for the most-traded USDT perps, refreshed by the 15m scanner every sweep.": "成交量最大的 USDT 永續合約的儀表分數，15 分鐘掃描器每輪更新。",
  "Green ≥ 85": "綠 ≥ 85", "red ≤ 15": "紅 ≤ 15",
  "is ⭐ premium-grade conviction; click a tile to load it in the chart above.": "是 ⭐ 高信心等級；點方塊會載入到上方圖表。",
  "Live 15m Signals": "即時 15 分鐘訊號",
  "Fired by the stand-alone 15m scanner (alert-only — no orders are placed). Click a row to load it above. Each is a green/red-triangle arm-and-fire: a bullish/bearish MSB structure flip, then price reclaims EMA200 with the meter ≥70 (long) / ≤30 (short).":
    "由獨立的 15 分鐘掃描器觸發（只發警報 —— 不下單）。點一列會載入到上方。每一個都是綠／紅三角的「上膛再觸發」：先出現多／空 MSB 結構翻轉，再由價格站回 EMA200 且儀表 ≥70（做多）／≤30（做空）。",

  // ── /reality ───────────────────────────────────────────────────────────
  "What this system's own measured record says — not a backtest, not a feeling. Every Strategy 2 signal is replayed against the candles that followed it and scored under six different exit rules. This is the running tally. It is here to be uncomfortable: the page is only worth having if it is allowed to say that nothing is working.":
    "這是本系統自己實測紀錄說的話 —— 不是回測，也不是感覺。每一個策略二訊號都用之後的 K 線重播，並用六種出場規則各算一次。這是持續更新的累計。它的存在就是要讓人不舒服：這頁只有在允許它說「什麼都沒用」時才有價值。",
  "Every Strategy 2 signal is replayed against the candles that followed it and scored under all six exit rules, so these compare the same trades — the only difference is when you got out.":
    "每一個策略二訊號都用之後的 K 線重播、六種出場規則都算一次，所以比較的是同一批交易 —— 唯一的差別是什麼時候出場。",
  "Scored outcomes": "已計分結果", "Signals evaluated": "已評估訊號", "Measuring since": "開始量測於",
  "Win rate is not the same thing as money": "勝率不等於賺錢", "The rule that wins most often is": "最常贏的規則是",
  "Close all at TP1": "TP1 全部平倉", ". The best expectancy belongs to": "。期望值最好的是",
  "Trail after 1R": "1R 後移動停利", "Picking the exit that felt best would have picked the worse one.": "挑感覺最好的出場方式，反而會挑到比較差的那個。",
  "Which exit rule actually pays": "哪一種出場規則真的賺錢",
  "Same signals, same entries — only the exit differs. Sorted best to worst by expectancy, which is R per trade and the only number that decides whether a rule makes money.":
    "同樣的訊號、同樣的進場 —— 只有出場不同。依期望值由好到差排序；期望值是每筆的 R，也是唯一決定規則賺不賺錢的數字。",
  "Every signal": "全部訊號", "Longs": "做多", "Shorts": "做空", "High conviction": "高信心", "Premium ⭐": "精選 ⭐",
  "lowvol": "低波動", "Rule": "規則", "Expectancy": "期望值", "95% range": "95% 區間",
  "no edge": "沒有優勢", "negative": "負的", "positive": "正的", "Hold to TP2/SL": "抱到 TP2／停損",
  "Take 50% at TP1": "TP1 先出 50%", "50% at TP1 + breakeven": "TP1 出 50% + 保本",
  "Stop to breakeven at TP1": "到 TP1 後停損移到成本",
  "is the average R a rule returns per signal;": "是規則每個訊號平均賺回的 R；",
  "is gross wins ÷ gross losses, so below 1.00 the losses were larger. The": "是總獲利 ÷ 總虧損，低於 1.00 代表虧損比較大。",
  "range": "區間",
  "is a 95% confidence interval on expectancy — the shaded bar with a tick at zero. When the bar crosses the tick, the rule has no measurable edge.":
    "是期望值的 95% 信賴區間 —— 有陰影的長條，零的位置有刻度。長條跨過刻度，就代表這個規則量不出優勢。",
  "Ranges are exact — computed from the recorded variance of every trade in the bucket.": "區間是精確值 —— 由該組每一筆交易記錄下來的變異數計算。",
  "Which kind of signal": "哪一種訊號",
  "The same exit rule applied to different slices of the feed. If a filter is worth having, its slice must beat “every signal” — otherwise the filter is costing you trades for nothing.":
    "同一種出場規則套用在不同子集合上。一個篩選條件如果值得用，它的子集合必須贏過「全部訊號」—— 否則它只是白白讓你少做交易。",
  "Hold": "抱到底", "Breakeven": "保本", "TP1 only": "只出 TP1", "Trail 1R": "1R 移動停利",
  "Signal type": "訊號類型", "Longs only": "只做多", "Shorts only": "只做空",
  "🔔 Price Alerts": "🔔 價格警報",
  "Set a level on any Binance USDT perp — Telegram pings you when price crosses it. Checked every scanner sweep (~5 min).":
    "在任何 Binance USDT 永續合約設定價位 —— 價格穿過時 Telegram 會通知你。每輪掃描（約 5 分鐘）檢查一次。",
  "Target price": "目標價", "Add alert": "新增警報", "No alerts set — add one above (e.g. ETH @ 3500).": "還沒有警報 —— 在上面新增一個（例如 ETH @ 3500）。",
  "Direction is locked in when you create it — a target": "方向在建立時就鎖定 —— 目標價",
  "above": "高於", "the current price fires on the way up, one": "現價的會在上漲時觸發，",
  "below": "低於",
  "fires on the way down. So it can't fire instantly, or re-fire on every wobble. Fired alerts stay visible for a day.":
    "的會在下跌時觸發。所以它不會一建立就觸發，也不會每次晃動都重複觸發。已觸發的警報會顯示一天。",

  // ── /health ────────────────────────────────────────────────────────────
  "trading now:": "目前交易中：", "Strategy 1 — Wolf Confluence (live bot)": "策略一 —— Wolf 共振（實盤機器人）",
  "Web uptime": "網站運行時間", "Last S1 scan": "上次 S1 掃描", "Last S2 sweep": "上次 S2 掃描", "Disk free": "剩餘磁碟",
  "Processes": "程式", "The three parts started by": "由以下指令啟動的三個部分：",
  ". \"Restart pending\" means a code or .env file was edited": "。「待重啟」表示程式碼或 .env 檔的修改時間",
  "after": "晚於", "the process started — it is still running the old version until you restart.": "程式啟動時間 —— 在你重啟之前，它仍在跑舊版本。",
  "Web dashboard": "網站儀表板", "serves this site on :4000": "在 :4000 提供本網站", "S1 bot": "S1 機器人",
  "LIVE engine on Binance — scans hourly and places real orders": "Binance 實盤引擎 —— 每小時掃描並下真實訂單",
  "alert-only companion — feeds /strategy2, places NO orders": "只發警報的輔助程式 —— 提供 /strategy2 資料，不下任何單",
  "S3 flip": "S3 翻轉", "Data freshness": "資料新鮮度",
  "How recently each engine produced data. A full bar means it's overdue.": "每個引擎最近一次產出資料的時間。長條滿了代表逾時。",
  "S1 market scan": "S1 市場掃描", "Strategy-2 sweep": "策略二掃描", "· alert-only mode": "· 只發警報模式",
  "Logs": "紀錄檔",
  "Last activity and any error-looking lines near the end of each log (checked over the last ~64 KB). A quiet log for a live process can be normal between scans.":
    "每個紀錄檔的最後活動，以及結尾附近看起來像錯誤的行（檢查最後約 64 KB）。運行中的程式在兩次掃描之間紀錄檔很安靜是正常的。",
  "no recent errors": "近期沒有錯誤", "last line": "最後一行", "last error": "最後一個錯誤",
  "Pipeline": "資料管線", "LINE quota, the public site link, and state backups — these fail": "LINE 額度、公開網址和狀態備份 —— 這些出問題時會",
  "silently": "無聲無息",
  "(a message never arrives, a backup silently stops) rather than crashing a process, so they're checked here explicitly.":
    "（訊息沒送到、備份默默停了）而不是讓程式當掉，所以在這裡特別檢查。",
  "This site has a permanent public address. Fix from the app folder:": "本網站有固定的公開網址。請在 app 資料夾執行：",
  "📱 LINE push quota": "📱 LINE 推播額度", "🔗 Public site link": "🔗 公開網址", "💾 State backup": "💾 狀態備份",
  "daily zip of every *.json + the login DB": "每天把所有 *.json + 登入資料庫壓縮備份",
  "Fix-it commands": "修復指令", "Run these yourself in Terminal, from the project folder. This page only": "請自己在終端機、從專案資料夾執行。本頁只",
  "watches": "負責監看", "— it never restarts anything.": "—— 它不會重啟任何東西。",
  "restart everything detached (safe: stops old copies first, runs tests)": "在背景重啟全部（安全：先停舊的、再跑測試）",
  "quick check of what's running": "快速查看哪些在執行", "stop web + bot + scanner": "停止網站 + 機器人 + 掃描器",
  "read the live engine's recent log": "看實盤引擎最近的紀錄",
  "Templates (the page layouts) reload on their own — only": "頁面範本會自動重新載入 —— 只有",
  "edits need a restart. The Cloudflare tunnel is separate: restarting the stack keeps the same public URL, but restarting the":
    "的修改需要重啟。Cloudflare 通道是分開的：重啟整套系統會保留同一個公開網址，但重啟",
  "tunnel": "通道", "changes it.": "會改變網址。",
  "family Taiwan-stock messages · billed per group member · resets monthly": "家人的台股訊息 · 依群組人數計費 · 每月重置",
  "S2 scanner": "S2 掃描器"
};

/* US macro releases (TradingView calendar names). Unknown names are left in
   English rather than guessed. */
var WOLF_MACRO_ZH = {
  "JOLTs Job Openings": "JOLTs 職缺數", "GDP Growth Rate QoQ Final": "GDP 季增率（終值）",
  "GDP Growth Rate QoQ Adv": "GDP 季增率（初值）", "GDP Growth Rate QoQ 2nd Est": "GDP 季增率（修正值）",
  "Personal Spending MoM": "個人支出月增率", "Personal Income MoM": "個人所得月增率",
  "Core PCE Price Index MoM": "核心 PCE 物價指數月增率", "Core PCE Price Index YoY": "核心 PCE 物價指數年增率",
  "PCE Price Index MoM": "PCE 物價指數月增率", "PCE Price Index YoY": "PCE 物價指數年增率",
  "ISM Manufacturing PMI": "ISM 製造業 PMI", "ISM Services PMI": "ISM 服務業 PMI",
  "Non Farm Payrolls": "非農就業人數", "Unemployment Rate": "失業率", "Average Hourly Earnings MoM": "平均時薪月增率",
  "Inflation Rate MoM": "通膨率月增率", "Inflation Rate YoY": "通膨率年增率",
  "Core Inflation Rate MoM": "核心通膨率月增率", "Core Inflation Rate YoY": "核心通膨率年增率",
  "PPI MoM": "PPI 月增率", "Core PPI MoM": "核心 PPI 月增率", "Retail Sales MoM": "零售銷售月增率",
  "Initial Jobless Claims": "初領失業金人數", "Fed Interest Rate Decision": "聯準會利率決議",
  "FOMC Minutes": "FOMC 會議紀要", "Fed Press Conference": "聯準會記者會",
  "Michigan Consumer Sentiment Final": "密大消費者信心（終值）", "Michigan Consumer Sentiment Prel": "密大消費者信心（初值）",
  "CB Consumer Confidence": "世企研消費者信心", "Durable Goods Orders MoM": "耐久財訂單月增率",
  "ADP Employment Change": "ADP 就業人數變化", "Building Permits Prel": "營建許可（初值）", "Housing Starts": "新屋開工"
};
var WOLF_WD_ZH = {Mon: "週一", Tue: "週二", Wed: "週三", Thu: "週四", Fri: "週五", Sat: "週六", Sun: "週日"};
function wolfMacroZh(name) { return WOLF_MACRO_ZH[name] || name; }

/* Patterns — whole trimmed node, first match wins. Replacement may use $1…$9. */
window.WOLF_EN_ZH_PATTERNS = [
  [/^(.+) · (Mon|Tue|Wed|Thu|Fri|Sat|Sun) (\d\d:\d\d) (AM|PM)$/, function (m, name, wd, hm, ap) {
      return wolfMacroZh(name) + " · " + WOLF_WD_ZH[wd] + " " + hm + " " + (ap === "AM" ? "上午" : "下午"); }],
  [/^(.+) is running OLD code — (.+) changed after it started\.$/, function (m, who, f) {
      return (window.WOLF_EN_ZH[who] || who) + " 還在跑舊程式 —— " + f + " 在它啟動後改過。"; }],
  [/^changed after start: (.+)$/, "啟動後改過：$1"],
  [/^updated (.+)$/, "更新於 $1"],
  [/^across (\d+) pairs$/, "共 $1 個交易對"],
  [/^(\d+) chains tracked$/, "追蹤 $1 條鏈"],
  [/^(\d+) events$/, "$1 筆"],
  [/^(\d+) signals$/, "$1 個訊號"],
  [/^([\d,]+) signals$/, "$1 個訊號"],
  [/^(\d+) symbols · by volume$/, "$1 個幣種 · 依成交量"],
  [/^opens (.+) · in (.+)$/, "$1 開盤 · 還有 $2"],
  [/^closes (.+) · in (.+)$/, "$1 收盤 · 還有 $2"],
  [/^(\w+) session in progress\. (\w+) opens in (.+)\.$/, "$1 時段進行中。$2 還有 $3 開盤。"],
  [/^(\w+) session in progress\.$/, "$1 時段進行中。"],
  [/^(.+) · forecast (.+) · prev (.+)$/, function (m, name, f, p) {
      return wolfMacroZh(name) + " · 預估 " + f + " · 前值 " + p; }],
  [/^longs (\S+) ([\/·]) shorts (\S+)$/, "多單 $1 $2 空單 $3"],
  [/^([+−-]?\d+) vs a week ago \((\d+)\)$/, "比一週前 $1（$2）"],
  [/^([+−-]?\d+) · (Bullish|Bearish|Neutral)$/, function (m, a, b) {
      return a + " · " + ({Bullish: "偏多", Bearish: "偏空", Neutral: "中性"})[b]; }],
  [/^(\d+) bullish · (\d+) bearish · (\d+) neutral headlines \((\d+) from (\d+) outlets\)$/,
      "$1 則偏多 · $2 則偏空 · $3 則中性（共 $4 則，來自 $5 家媒體）"],
  [/^Keyword mood over the latest headlines from (\d+) outlets: bullish − bearish as % of all headlines$/,
      "近期 $1 家媒體標題的關鍵字情緒：（偏多 − 偏空）佔全部標題的比例"],
  [/^mcap (\S+) \((.+) 24h\) · ETH (.+)$/, "總市值 $1（24 小時 $2）· ETH $3"],
  [/^(.+) · score (\d+)\/100$/, "$1 · 分數 $2/100"],
  [/^range (.+) … (.+)$/, "區間 $1 … $2"],
  [/^(made|lost) ([\d,]+)R over ([\d,]+) trades · PF ([\d.]+) · ~([\d,]+) trades to settle$/,
      function (m, v, r, n, pf, k) {
        return (v === "made" ? "賺 " : "虧 ") + r + "R，共 " + n + " 筆 · PF " + pf + " · 約需 " + k + " 筆才能定論"; }],
  [/^— ([\d.]+)% of trades — yet its expectancy is$/, "—— 贏的比例 $1% —— 但它的期望值是"],
  [/^at ([+−-][\d.]+R), which wins only ([\d.]+)% of the time\.$/, "（$1），它只有 $2% 的時候贏。"],
  [/^(\d+) of (\d+) rules are above water, but none clears its confidence range yet\.$/,
      "$2 個規則裡有 $1 個是正的，但還沒有一個超出它的信賴區間。"],
  [/^Tunnel (\d+)$/, "隧道 $1"],
  [/^scan (\d{4}-\d\d-\d\d)$/, "掃描 $1"],
  [/^· (\d+) trades$/, "· $1 筆"],
  [/^(\d+) pushes left$/, "剩 $1 則推播"],
  [/^· last: (.+) · expected every (\d+)m$/, "· 上次：$1 · 預期每 $2 分鐘"],
  [/^(\d+) error line\(s\) near end$/, "結尾附近有 $1 行錯誤"],
  [/^LINE push quota at (\d+)\/(\d+) this month — messages go silent once it runs out\.$/,
      "本月 LINE 推播額度 $1/$2 —— 用完後訊息就不會再送出。"],
  [/^Execution: DRY-RUN \(LIVE_TRADING=false\) — no orders will be sent\. Model: resting limit\+bracket at queue time\.$/,
      "執行：模擬（LIVE_TRADING=false）—— 不會送出任何訂單。模型：排隊時掛限價單 + 停損停利。"],
  [/^\(max ([\d.]+)\)$/, "（上限 $1）"],
  [/^BTC daily ATR ([\d.]+%) = (\d+%) of its 30-day norm\. DEAD = signals fire into chop; HIGH = bigger moves both ways — mind position size\.$/,
      "BTC 日 ATR $1 = 30 日常態的 $2。DEAD = 訊號打在盤整裡；HIGH = 雙向波動都大 —— 注意部位大小。"],
  [/^Live capture only — there is no free liquidation history, so totals accumulate from web-app start \((.+)\)\. Streams: (.+)\. Binance throttles its feed to ≤1 order\/symbol\/sec, so violent cascades are under-counted on every tracker that uses it\.$/,
      "只有即時擷取 —— 沒有免費的爆倉歷史，所以總數從網站啟動（$1）開始累積。資料流：$2。Binance 把資料限制在每幣種每秒 ≤1 筆，所以劇烈連環爆倉在所有用它的追蹤工具上都會被低估。"],
  [/^· (\d+) Binance USDT perps × (\d+) days of 5m \(15m resampled from the same bars\)$/,
      "· $1 個 Binance USDT 永續 × $2 天的 5 分線（15 分線由同一批 K 棒重採樣）"],
  [/^(\d+) symbols × ~([\d.]+) days, one regime$/, "$1 個幣種 × 約 $2 天，單一行情"],
  [/^(\d+) symbols × ~(\d+) days, (.+), post-fix$/, "$1 個幣種 × 約 $2 天，$3，修正後"],
  [/^Vegas Flag Flip on Bybit — ALERT-ONLY \((.+)\)$/, "Bybit 上的 Vegas 旗型翻轉 —— 只發警報（$1）"],
  [/^· ([\d.]+) (MB|KB|GB) · offsite ✓$/, "· $1 $2 · 異地備份 ✓"],
  [/^· (\d+)\/(\d+) units \((\d+)%\) · (\d+)\/push · (\d+) held for the next brief$/,
      "· $1/$2 單位（$3%）· 每則 $4 · 保留 $5 給下一份簡報"],
  [/^🔒 (\d+) accounts? with a guessable password$/, "🔒 $1 個帳號的密碼太好猜"],
  [/^— password is '(.+)' — guessable in seconds$/, "—— 密碼是 '$1' —— 幾秒就能猜到"],
  [/^Execution: ALERT-ONLY \((.+)\)(.*)$/, "執行：只發警報（$1）$2"]
];

/* 中文 → English patterns, for text built around numbers. */
window.WOLF_ZH_EN_PATTERNS = [
  [/^買 ([\d.]+%)$/, "buy $1"],
  [/^#(\d+) 百分位$/, "#$1 percentile"],
  [/^持有中 (.+)$/, "holding $1"],
  [/^還差 (.+)$/, "$1 to go"],
  [/^信心 (\d+)$/, "confidence $1"],
  [/^(\d+)\/100 · 中性$/, "$1/100 · neutral"],
  [/^(\d+)\/100 · 偏多$/, "$1/100 · bullish"],
  [/^(\d+)\/100 · 偏空$/, "$1/100 · bearish"],
  [/^(\d)H (上|下) · (\d)H (上|下)$/, function (m, a, b, c, d) {
      var w = {"上": "up", "下": "down"}; return a + "H " + w[b] + " · " + c + "H " + w[d]; }],
  [/^未平倉變化 \/ 價格變化，(\d+) 小時$/, "OI change / price change, $1h"],
  [/^Top (\d+) 掃描 · (\d+) 交易 · (\S+)$/, "Top $1 scanned · $2 traded · $3"],
  [/^信心 ≥ (\d+)$/, "confidence ≥ $1"]
];
