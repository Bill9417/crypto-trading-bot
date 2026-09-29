/* ============================================================================
 * Wolf Scanner — lightweight Traditional-Chinese (繁體中文) UI toggle.
 *
 * 100% client-side. Touches NO backend, trading, or order logic — it only
 * swaps visible English UI text for 繁體中文 in the browser. The chosen
 * language is saved in localStorage and re-applied on every page.
 *
 * Scope (per request): navigation + Dashboard chrome. Trading symbols,
 * LONG/SHORT, RSI, SL/TP and live numbers stay in English on purpose
 * (universal trading vocabulary). To cover more pages later, just add the
 * English → 中文 pairs to DICT below.
 * ========================================================================== */
(function () {
  "use strict";

  // English (exact visible text) → 繁體中文
  var DICT = {
    // ── Navigation (quiet-luxury nav 2026-07-05 — plain labels, no emoji;
    //    CSS uppercases them, the DOM text stays as written here) ──────────
    "Dashboard": "儀表板",
    "Account": "帳戶",
    "Bybit": "Bybit",
    "Performance": "績效",
    "Funnel": "漏斗",
    "Market": "市場",
    "Stocks": "股票",
    "Strategy 2": "策略二",
    "Admin": "管理",
    "Health": "系統健康",
    "Tools": "工具",
    "Strategies": "策略",
    "Universe": "宇宙",

    // ── Sidebar nav + Market Pulse board (2026-08-09 redesign) ────────────
    "Overview": "總覽",
    // /performance tabs — the fourth tab used a data-i18n-t attribute that
    // nothing ever read, so it rendered as a bare dot with no label.
    "Forward record": "實際紀錄",
    "Binance · Real": "Binance · 實帳",
    "Bybit · Real": "Bybit · 實帳",
    "Market Pulse": "市場脈動",
    "Setup Map": "設定圖",
    "Signal Funnel": "訊號漏斗",
    "S4 Radar": "S4 雷達",
    "Reality Check": "真實檢驗",
    "Trade Log": "交易紀錄",
    "Calculators": "計算工具",
    "TW Stocks": "台股",
    "US Stocks": "美股",
    "Market Board": "盤勢看板",
    "Copy Trading": "跟單",
    "Users": "使用者",
    "Strategy": "策略",
    "Stocks": "股市",
    "Logout": "登出",
    "Market Overview": "市場總覽",
    "BTC · 30-day trend": "BTC · 30 日走勢",
    "Money & Mood": "資金與情緒",
    "who is paying to hold their side": "誰在付錢持有部位",
    "Breadth": "市場廣度",
    "Momentum": "動能",
    "Data confidence": "資料可信度",
    "Market Breadth": "市場廣度",
    "Sector Rotation": "產業輪動",
    "median 24h": "24 小時中位數",
    "Top Gainers": "漲幅榜",
    "Top Losers": "跌幅榜",
    "Funding (avg)": "平均資金費率",
    "Fear & Greed": "恐懼貪婪指數",
    "BTC dominance": "BTC 市佔率",
    "Total market cap": "總市值",
    "Scanner regime": "掃描器判定",
    "gates every trade": "決定每一筆交易能不能開",
    "Up share": "上漲佔比",
    "Up : down": "漲跌比",
    "Conviction": "信心度",
    "All Conviction": "全部信心度",
    "Rules": "規則",
    "contracts": "合約",
    "detail →": "詳細 →",

    // ── Strategy 2 — confidence meter ─────────────────────────
    "Live mirror of the TradingView indicator": "TradingView 指標的即時鏡像",
    "Symbol": "交易對",
    "Score (0–100)": "分數 (0–100)",
    "Neutral": "中性",
    "LONG bias": "偏多",
    "SHORT bias": "偏空",
    "Factors": "因子",
    "EMA Stack": "EMA 排列",
    "Price vs EMA200": "價格 vs EMA200",
    "SMC Structure": "SMC 結構",
    "Vegas Slope": "Vegas 斜率",
    "Tunnel Position": "通道位置",
    "Trendline Break": "趨勢線突破",
    "Volume Bias": "成交量偏向",
    "abstain": "無意見",
    "Live chart": "即時圖表",
    "Recent score": "近期分數",
    "Recent score · last 24h (hourly close)": "近 24 小時分數（每小時收盤）",
    "A confluence meter, not a prediction or a trade command. It mirrors the on-chart indicator: 0-100 agreement across the EMA stack, price vs EMA200, SMC structure, Vegas slope, the Double Tunnel, volume bias and trendline breaks. Trendline breaks exist only on the chart, so that factor abstains: its weight leaves the total instead of counting as a neutral vote, which is why 0 and 100 are reachable.": "這是「共識儀表」，不是預測、也不是下單指令。它鏡像圖上的指標：0–100 分，衡量 EMA 排列、價格 vs EMA200、SMC 結構、Vegas 斜率、雙隧道、成交量偏向與趨勢線突破的同向程度。趨勢線突破只存在於圖上，所以這一項「無意見」：它的權重從總分移除，而不是算成中性票——所以 0 分和 100 分都有可能出現。",

    // ── Top bar / header ───────────────────────────────────────
    "BOT IDLE": "機器人閒置",
    "HUNTING...": "搜尋中...",
    "Rules": "規則",
    "↻ Refresh": "↻ 重新整理",
    "Logout": "登出",
    "Save": "儲存",
    "⚙ Live strategy": "⚙ 實盤策略",
    "Trading now:": "目前交易：",

    // ── Circuit-breaker banner ────────────────────────────────
    "TRADING HALTED TODAY": "今日已停止交易",
    "Trading Allowed": "允許交易",
    "Circuit clear · live trading OFF": "熔斷未觸發 · 實單關閉中",
    "⏸ Paper mode": "⏸ 紙上模式",
    "⏸ Paper mode · no orders": "⏸ 紙上模式 · 不下單",
    "Losses": "虧損次數",
    "Loss DD": "虧損回撤",

    // ── Live account strip ────────────────────────────────────
    "💰 LIVE ACCOUNT": "💰 實盤帳戶",
    "Equity": "權益",
    "Available": "可用",
    "Unrealized": "未實現",
    "Open positions": "持倉數",
    "Realized trend": "已實現趨勢",
    // The two-account strips and the main-coin tiles on the dashboard. These
    // were the densest block of English left on a 中文 page (2026-09-27 scan).
    "Realized today": "今日已實現",
    "Positions": "持倉",
    "Trend": "走勢",
    "Symbols": "幣種",
    "Now:": "目前：",
    "◈ Main Coins · 1h chart · 24h heat": "◈ 主流幣 · 1 小時走勢 · 24h 熱度",
    "24h range": "24h 區間",
    "Funding": "資金費率",
    "Volume": "成交量",
    "Market →": "市場看板 →",
    // sidebar group labels — their siblings (Overview, Strategy, Stocks) were
    // translated and these three were not
    "Research": "研究",
    "Record": "紀錄",
    "Accounts": "帳戶",

    // ── Stats strip ───────────────────────────────────────────
    "Hunting Signals": "搜尋訊號",
    "Long / Short": "多 / 空",
    "Win Rate (4+ Lights)": "勝率（4+ 燈）",
    "Total Strategy PnL": "策略總損益",
    "🔻 Funnel · Queued": "🔻 漏斗 · 排隊中",

    // ── Top entry candidates ──────────────────────────────────
    "🎯 Top Entry Candidates": "🎯 最佳進場候選",

    // ── 🌌 Market Cloud (3D hero) ──────────────────────────────
    "Armed": "已掛單",
    "size = conviction": "點大小 = 信心度",
    "Drag to rotate · hover a body for detail · click to open its chart":
      "拖曳旋轉 · 指向任一點看資訊 · 點擊開圖表",
    "Hunting signals": "搜尋訊號",
    "Long / Short": "多 / 空",
    "Win rate · 4+ lights": "勝率 · 4+ 燈",
    "Strategy P&L": "策略損益",
    "🔻 Funnel · queued": "🔻 漏斗 · 排隊中",
    "Market": "市場",

    // ── Section titles & analytics ────────────────────────────
    "Signal Pulse": "訊號脈動",
    "Strategy Signals": "策略訊號",
    "Signal Bias": "訊號偏向",
    "Active Trades": "進行中交易",
    "Queued Plans": "排隊計畫",
    "Recent Closed": "近期平倉",
    "Rejected Setups": "遭拒設定",
    "Recent Win Rate": "近期勝率",
    "Conviction": "信心度",
    "High Conviction": "高信心度",
    "Live Price": "即時價格",
    "Entry": "進場",
    "Exit Price": "出場價",
    "SMC Zone": "SMC 區域",
    "SMC Confluence": "SMC 匯合",
    "EMA50 Trend": "EMA50 趨勢",
    "Average Win": "平均獲利",
    "Average Loss": "平均虧損",
    "Average RSI": "平均 RSI",
    "Best Edge": "最佳優勢",
    "LONG WR": "多單勝率",
    "SHORT WR": "空單勝率",
    "4-Light WR": "4燈勝率",
    "5-Light WR": "5燈勝率",
    "6+ Light WR": "6+燈勝率",

    // ── Filter controls ───────────────────────────────────────
    "All": "全部",
    "Active": "進行中",
    "Queued": "排隊中",
    "Closed": "已平倉",
    "All Lights": "全部燈號",
    "All RSI": "全部 RSI",
    "All Scores": "全部分數",
    "All Status": "全部狀態",
    "Hide ≥90/≤10": "隱藏 ≥90/≤10",
    "Only ≥90/≤10": "僅 ≥90/≤10",

    // ── Strategy "Rules" modal ────────────────────────────────
    "🐺 Wolf Scanner Strategy Rules": "🐺 Wolf Scanner 策略規則",
    "Overview — How a Trade Happens": "概覽 — 交易如何發生",
    "Entry Conditions — Symmetric (LONG = SHORT)": "進場條件 — 對稱（多 = 空）",
    "Conviction System — 5 Base Lights + SMC Bonus": "信心系統 — 5 基礎燈 + SMC 加成",
    "Cadence & Controls": "節奏與控制",
    "Daily Circuit Breaker": "每日熔斷機制",
    "Risk Protection & Cooldowns": "風險保護與冷卻",
    "Live vs Simulation — Know the Difference": "實盤 vs 模擬 — 了解差異",
    "Live account": "實盤帳戶",
    "Simulation (dashboard)": "模擬（儀表板）",
    "Behaviour": "行為",
    "Live scan health, queue pressure, and RSI extremes":
      "即時掃描健康度、排隊壓力與 RSI 極值",
    "Compact analysis from your qualified trading history":
      "來自合格交易紀錄的精簡分析"
  };

  // Second table + number-bearing patterns (static/i18n_en_zh.js, 2026-09-29).
  (function () {
    var more = window.WOLF_EN_ZH || {};
    for (var k in more) {
      if (Object.prototype.hasOwnProperty.call(more, k) && !Object.prototype.hasOwnProperty.call(DICT, k)) {
        DICT[k] = more[k];
      }
    }
  })();

  // ONE observer config for all three attach points — the re-attach after
  // each pass used to be a separate literal, so a new option would have
  // silently lasted only until the first translation.
  var OBSERVE = {
    childList: true, subtree: true, characterData: true,
    attributes: true, attributeFilter: ["title", "placeholder", "aria-label"]
  };
  var LANG_KEY = "wolfLang";
  var translating = false;
  var observer = null;

  function getLang() {
    try { return localStorage.getItem(LANG_KEY) || "en"; }
    catch (e) { return "en"; }
  }

  // Walk visible text nodes and swap any whose trimmed text is a known phrase,
  // preserving the surrounding whitespace so layout/indentation is untouched.
  function translateTextNodes(root) {
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: function (node) {
        var p = node.parentNode;
        if (!p) return NodeFilter.FILTER_REJECT;
        var tag = p.nodeName;
        if (tag === "SCRIPT" || tag === "STYLE" || tag === "NOSCRIPT")
          return NodeFilter.FILTER_REJECT;
        if (p.closest && p.closest("#nav-regime")) // dynamic regime chip
          return NodeFilter.FILTER_REJECT;
        // A subtree that renders its OWN bilingual copy opts out. Translating
        // it again is not a no-op: /strategies deliberately prints the other
        // language as a secondary label, and the substring pass rewrote
        // 順勢回檔 back into "Trend Pullback" so the row showed English twice.
        if (p.closest && p.closest("[data-i18n-skip],[data-i18n-content]"))
          return NodeFilter.FILTER_REJECT;
        return node.nodeValue && node.nodeValue.trim()
          ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
      }
    });
    var n;
    while ((n = walker.nextNode())) {
      var raw = n.nodeValue;
      var key = raw.trim();
      // Normalised: a paragraph written across template lines, or with an
      // &nbsp;, is the same phrase as the table's one-line key.
      var norm = key.replace(/\s+/g, " ");
      if (Object.prototype.hasOwnProperty.call(DICT, key)) {
        n.nodeValue = raw.replace(key, DICT[key]);
      } else if (norm !== key && Object.prototype.hasOwnProperty.call(DICT, norm)) {
        n.nodeValue = raw.replace(key, DICT[norm]);
      } else {
        var viaP = byPattern(window.WOLF_EN_ZH_PATTERNS, raw);
        if (viaP !== null && viaP !== raw) n.nodeValue = viaP;
      }
    }
  }

  // Translate a few attributes that surface as visible text (tooltips/inputs).
  function translateAttrs(root) {
    // aria-label too: a screen reader in 中文 mode read English labels.
    var els = root.querySelectorAll("[title],[placeholder],[aria-label]");
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      if (el.closest && el.closest("[data-i18n-skip]")) continue;
      ["title", "placeholder", "aria-label"].forEach(function (attr) {
        var v = el.getAttribute(attr);
        if (!v) return;
        var vk = v.trim().replace(/\s+/g, " ");
        if (Object.prototype.hasOwnProperty.call(DICT, vk)) {
          el.setAttribute(attr, DICT[vk]);
        } else {
          var viaP = byPattern(window.WOLF_EN_ZH_PATTERNS, v);
          if (viaP !== null && viaP !== v) el.setAttribute(attr, viaP);
        }
      });
    }
  }

  // ── 中文 → English ────────────────────────────────────────────────────────
  // The DICT above translates English markup INTO Chinese, which was the whole
  // job while the templates were written in English. Most of this app is now
  // authored in 中文 — 910 distinct phrases across the templates — and that
  // dictionary cannot reach any of it, which is why the pages read as a
  // mixture rather than as either language.
  //
  // SUBSTRING replacement, longest phrase first, not whole-string lookup. The
  // rendered text is assembled at runtime from fragments — '· 延遲 ' + 195 +
  // 's' — so the Chinese arrives glued to numbers and a whole-string match
  // finds none of it. After concatenation the fragment is still there
  // verbatim, so replacing within the text node works where equality does not.
  // Longest-first is what stops '隧道' rewriting the inside of '隧道上方爆量'.
  //
  // IDEMPOTENT BY CONSTRUCTION: the output contains no Chinese, so a second
  // pass over an already-translated node matches nothing. That matters because
  // the MutationObserver re-runs this on every card re-render.
  // SHORT keys are whole-node only. Chinese has no word boundaries, so a
  // 1-2 character entry used as a substring rewrites the inside of longer
  // words: 多→"long" and 進場→"Entry" turned 新多進場 into "新longEntry",
  // 平倉→"close" turned 未平倉 into "未close", and 近→"last" turned 最近 into
  // "最last". Longest-first ordering does not help, because the longer word
  // is not in the table at all — that is precisely why the short key reached
  // inside it. Requiring a short phrase to BE the whole text node removes the
  // class rather than the instances.
  var WHOLE_MAX = 3;
  var SPLIT = null;

  // (Hoisted: translateTextNodes above calls it too.) A whole trimmed node through a pattern list, or null. First match wins.
  function byPattern(list, text) {
    var key = text.trim();
    if (!key || !list) return null;
    var norm = key.replace(/\s+/g, " ");
    for (var i = 0; i < list.length; i++) {
      var re = list[i][0];
      if (re.test(norm)) {
        return text.replace(key, norm.replace(re, list[i][1]));
      }
    }
    return null;
  }


  function zhEnPairs() {
    if (SPLIT) return SPLIT;
    var table = window.WOLF_ZH_EN || {};
    var keys = Object.keys(table);
    keys.sort(function (a, b) { return b.length - a.length; });
    var okSub = {};
    (window.WOLF_ZH_EN_SUB || []).forEach(function (k) { okSub[k] = 1; });
    var sub = [], whole = {};
    keys.forEach(function (k) {
      var cjk = k.replace(/[^\u4e00-\u9fff]/g, "").length;
      // Long enough to be unambiguous, or explicitly vetted as safe.
      if (cjk > WHOLE_MAX || okSub[k]) sub.push([k, table[k]]);
      else whole[k] = table[k];
    });
    SPLIT = { sub: sub, whole: whole };
    return SPLIT;
  }

  function toEnglish(text) {
    // Number-bearing nodes first: 「持有中 +3.4%」 is one phrase, not two words.
    var viaP = byPattern(window.WOLF_ZH_EN_PATTERNS, text);
    if (viaP !== null) return viaP;
    // Collapsed for matching (an &nbsp; or a template line break inside a
    // phrase is the same phrase); the original is returned untouched when
    // nothing matched, so an untranslatable node keeps its exact spacing.
    var original = text;
    text = text.replace(/[\s\u00a0]+/g, " ");
    var t = zhEnPairs();
    // A short phrase only counts when it IS the node.
    var trimmed = text.trim();
    if (Object.prototype.hasOwnProperty.call(t.whole, trimmed)) {
      return text.replace(trimmed, t.whole[trimmed]);
    }
    var out = text;
    for (var i = 0; i < t.sub.length; i++) {
      if (out.indexOf(t.sub[i][0]) >= 0) {
        out = out.split(t.sub[i][0]).join(t.sub[i][1]);
      }
    }
    if (out === text) return original;
    // Fully English now? Then its punctuation should be too — a translated
    // sentence ending in 「）」 or 「，」 still reads as a mixture.
    if (!/[\u4e00-\u9fff]/.test(out)) {
      out = out.replace(/（/g, " (").replace(/）/g, ")").replace(/，/g, ", ")
               .replace(/：/g, ": ").replace(/；/g, "; ").replace(/、/g, ", ")
               .replace(/。/g, ". ").replace(/／/g, "/").replace(/ {2,}/g, " ")
               .replace(/\( /g, "(").replace(/ \)/g, ")");
    }
    return out;
  }

  var CJK = /[\u4e00-\u9fff]/;

  function translateToEnglish(root) {
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null, false);
    var node, hits = [];
    while ((node = walker.nextNode())) {
      if (!node.nodeValue || !CJK.test(node.nodeValue)) continue;
      var p = node.parentNode;
      if (p && (p.nodeName === "SCRIPT" || p.nodeName === "STYLE")) continue;
      // Same opt-out as the zh path. These are two separate walkers, and
      // adding the check to only one is why /strategies read correctly in
      // Chinese and still showed English twice in English.
      // data-i18n-content: quoted material (headlines, raw log lines) stays
      // in its own language in either mode.
      if (p && p.closest && p.closest("[data-i18n-skip],[data-i18n-content]")) continue;
      hits.push(node);
    }
    for (var i = 0; i < hits.length; i++) {
      var v = hits[i].nodeValue;
      var t = toEnglish(v);
      if (t !== v) hits[i].nodeValue = t;
    }
    // title / placeholder / aria-label carry text too.
    ["title", "placeholder", "aria-label"].forEach(function (attr) {
      var els = root.querySelectorAll ? root.querySelectorAll("[" + attr + "]") : [];
      Array.prototype.forEach.call(els, function (el) {
        var val = el.getAttribute(attr);
        if (val && CJK.test(val)) el.setAttribute(attr, toEnglish(val));
      });
    });
  }

  function applyEn() {
    translating = true;
    if (observer) observer.disconnect();
    try {
      translateToEnglish(document.body);
      document.documentElement.setAttribute("lang", "en");
    } finally {
      if (observer) observer.observe(document.body, OBSERVE);
      translating = false;
    }
  }

  // How much of what is on screen right now is still untranslated. Exposed
  // rather than hidden: "mixed" was the complaint, so it needs to be
  // MEASURABLE instead of a matter of opinion.
  window.wolfLangCoverage = function () {
    var walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT,
                                           null, false);
    var node, left = [];
    while ((node = walker.nextNode())) {
      var p = node.parentNode;
      if (p && (p.nodeName === "SCRIPT" || p.nodeName === "STYLE")) continue;
      var v = (node.nodeValue || "").trim();
      // 中文 on the toggle is deliberate — the button names the language it
      // switches TO, so in English mode it must read 中文. Counting it as a
      // miss would mean the coverage number could never reach zero.
      if (v && CJK.test(v) && v !== "中文") left.push(v);
    }
    return { untranslated: left.length, samples: left.slice(0, 40) };
  };

  function applyZh() {
    translating = true;
    if (observer) observer.disconnect();
    try {
      translateTextNodes(document.body);
      translateAttrs(document.body);
      document.documentElement.setAttribute("lang", "zh-Hant");
    } finally {
      if (observer) observer.observe(document.body, OBSERVE);
      translating = false;
    }
  }

  // Re-translate dynamically rendered chrome (scan cards refresh, status flips).
  function startObserver() {
    if (observer) return;
    var pending = null;
    observer = new MutationObserver(function () {
      if (translating) return;
      if (pending) return;
      pending = setTimeout(function () {
        pending = null;
        if (getLang() === "zh") { applyZh(); } else { applyEn(); }
      }, 150);
    });
    // Attributes too: tooltips set by page scripts after load (the /market
    // crowding read, heatmap titles) stayed English in 中文 mode. Only the
    // three that carry visible text, so ordinary class/style churn is ignored.
    observer.observe(document.body, OBSERVE);
  }

  // The button shows the language you'll switch TO.
  function setToggleLabel(lang) {
    var lbl = document.getElementById("wolf-lang-label");
    if (lbl) lbl.textContent = lang === "zh" ? "EN" : "中文";
  }

  // Read-only, for a page that builds its own copy. Text assembled in JS
  // around live numbers cannot be covered by a phrase table without splitting
  // every sentence into fragments — and short Chinese fragments are exactly
  // what corrupts longer words. Such a page asks which language is active and
  // writes it directly.
  window.wolfLang = getLang;

  /* ── One "time ago", for the whole site ──────────────────────────────────
     EIGHT implementations existed across four templates and they gave FIVE
     different answers for the same elapsed time — 90分前, 90 分鐘前, 90m ago,
     1.5h ago — so the same 90 minutes read differently depending on which card
     you were looking at. Two of them were hardcoded English and printed it in
     Chinese mode; one had no "days" branch at all and reported a three-day-old
     signal as "72h ago".

     It lives in THIS file rather than a helpers file because the string is
     language-dependent, and this is the file that knows the language. A page
     that wants it just calls window.wolfAgo — every local copy now delegates.

     `dash` is what an absent timestamp renders as: a table cell wants an em
     dash, a title beside a heading wants nothing. That difference was the
     excuse for three of the eight copies. */
  function _elapsed(s, dash) {
    s = Number(s);
    if (s == null || !isFinite(s)) return dash == null ? "" : dash;
    s = Math.max(0, s);
    var zh = getLang() !== "en";
    if (s < 20)     return zh ? "剛更新" : "just now";
    if (s < 90)     return Math.round(s)        + (zh ? "秒前" : "s ago");
    if (s < 5400)   return Math.round(s / 60)   + (zh ? "分前" : "m ago");
    if (s < 172800) return Math.round(s / 3600) + (zh ? "小時前" : "h ago");
    return Math.round(s / 86400) + (zh ? "天前" : "d ago");
  }
  window.wolfAgo = function (ts, dash) {
    ts = Number(ts);
    if (!ts || !isFinite(ts)) return dash == null ? "" : dash;
    return _elapsed(Date.now() / 1000 - ts, dash);
  };
  /* The same thing for callers that already hold an ELAPSED time rather than a
     timestamp — a backup's age in hours, a scan age in seconds, a news item's
     age in minutes. Half the copies this replaced existed only because their
     input was the wrong shape, which is not a reason to re-decide what an hour
     looks like. */
  window.wolfAgoSec = function (sec, dash) { return _elapsed(sec, dash); };

  /* The language branch, for copy assembled in JS around a live number — which
     a phrase table cannot reach, because the Chinese arrives glued to a digit.
     Defined HERE rather than in index.html, where it used to live: a helper
     only one page can see is a helper every other page re-writes, which is how
     /strategy2 and /stocks ended up printing English inside a 中文 sentence. */
  /* ── One price format, for the whole site ────────────────────────────────
     SEVEN implementations existed and they disagreed. 0.0012345 rendered as
     $0.0012345 (wolfPx, 7dp), 0.001235 (/coin, 4 significant figures, no $),
     $0.001235 (/desk, 6dp with trailing zeros stripped), 0.0012345 (/reality,
     7dp, no $) and 0.00123450 (a fourth copy inside index.html, 8dp) — the same
     number, five ways, on pages a reader moves between.

     The scale is the one the shared signal card already used across five
     boards, so the card that appears on every board keeps the format it had.
     `bare` drops the $ for the callers that print a price inside a sentence or
     a column that already carries the unit.

     It lives here for the same reason wolfAgo does: a helper only one page can
     see is a helper every other page re-writes. /performance found this the
     hard way — it called wolfPx, which index.html defined and it could not
     reach, so the whole trade log rendered empty with a console error. */
  window.wolfPx = function (v, bare) {
    v = Number(v);
    if (!isFinite(v) || v === 0) return "—";
    var a = Math.abs(v);
    var d = a >= 1000 ? 1 : a >= 1 ? 3 : a >= 0.01 ? 5 : 7;
    // Thousands grouped: 「$83080.4」 beside the dashboard's 「$83,075」 read as
    // two different formats for one price. Only ≥1000 — small prices have no
    // groups to separate, and toFixed keeps their exact digits.
    var body = a >= 1000
      ? v.toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d})
      : v.toFixed(d);
    return (bare ? "" : "$") + body;
  };

  window.wolfT = function (zh, en) { return getLang() === "en" ? en : zh; };
  window.wolfIsZh = function () { return getLang() !== "en"; };

  window.wolfToggleLang = function () {
    var next = getLang() === "zh" ? "en" : "zh";
    try { localStorage.setItem(LANG_KEY, next); } catch (e) {}
    location.reload(); // reload → English server render returns cleanly when EN
  };

  /* <span data-i18n-t="中文|English"></span> — both languages in one attribute,
     for short static labels that have no English source text to translate.
     /performance used this ten times and NOTHING filled it: the paper-record
     banner rendered as an icon and "0.0 USDT · 0", and a tab as a bare dot.
     The toggle reloads the page, so filling once on load is enough. */
  function fillInlinePairs(lang) {
    var els = document.querySelectorAll("[data-i18n-t]");
    for (var i = 0; i < els.length; i++) {
      var pair = els[i].getAttribute("data-i18n-t").split("|");
      els[i].textContent = lang === "en" && pair.length > 1 ? pair[1] : pair[0];
    }
  }
  window.wolfFillPairs = function () { fillInlinePairs(getLang()); };

  document.addEventListener("DOMContentLoaded", function () {
    var lang = getLang();
    fillInlinePairs(lang);
    setToggleLabel(lang);
    // Both directions now run. EN used to be a no-op because the server
    // rendered English; it renders 中文 now, so English is a translation too.
    startObserver();
    if (lang === "zh") { applyZh(); } else { applyEn(); }
  });
})();
