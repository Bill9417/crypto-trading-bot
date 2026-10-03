# Wolf Scanner — architecture

How the project is laid out, what runs, where every kind of file lives, and
which module does what. Kept complete by a test: every module in `app/` must
appear in the index below (`app/tests/test_architecture_map.py`).

---

## 1. Layout

```
wolfscanner/
├── run_all.sh            start / stop / restart the whole stack  (./run_all.sh bg)
├── restart.sh            the restart the web, Telegram and the watchdog trigger
├── autoheal.sh           relaunches a dead stack (launchd, every 5 min)
├── tailscale.sh          the permanent public HTTPS link (Tailscale Funnel)
├── scripts/              everything else you run by hand
│   ├── dev.sh            web only, hot reload, no test gate
│   ├── sync.sh           GitHub pull / push helper
│   ├── run_bot.sh · run_web.sh · run_strategy2.sh    one process at a time
│   ├── migrate_data_dir.py                           one-off: state → app/data/
│   └── tunnel.sh · migrate_off_desktop.sh            retired, kept for reference
├── app/                  all Python, flat (see §4 for the groups)
│   ├── *.py              code only — 142 modules
│   ├── data/             LIVE STATE: books, ledgers, scanner state (paths.py)
│   ├── instance/         private per-install: logins, keys, push subscribers
│   ├── templates/ static/        the web pages and their assets
│   ├── tests/            pytest suite (the restart gate)
│   ├── labs/             research scripts — measurement, never live
│   ├── logs/ backups/ cache/ research_cache/
│   ├── .env              secrets + settings (never committed; .env.example is)
│   └── preflight.sh      the test gate run_all.sh runs before every launch
├── pine/                 TradingView scripts the Python mirrors
├── launchd/              the autoheal agent's plist + installer
├── docs/                 USAGE.md, PROJECT_MEMORY.md (history)
└── _archive/             old code, ignored by git
```

**Rules that keep it this way**

| Kind of file | Lives in | Enforced by |
|---|---|---|
| Live state (anything a process writes and reads back) | `app/data/` via `paths.data(name)` | `tests/test_data_layout.py` |
| Secrets, logins, keys | `app/.env`, `app/instance/` — never committed | `.gitignore`, `test_secret_redaction.py` |
| Temp files for atomic writes | `atomic_io.tmp_path()` — unique per writer | `tests/test_state_file_safety.py` |
| Logs | `app/logs/` (rotated by the watchdog) | — |
| Research | `app/labs/` — never imported by a live process | — |
| Tests never write the live state | temp folders only | `tests/live_guard.py` — an audit hook fails any test that writes `app/data/` or `app/instance/` |

---

## 2. What runs

`./run_all.sh bg` runs the test gate (`app/preflight.sh`), then starts four
detached processes, each in its own process group:

| Process | File | What it does |
|---|---|---|
| **web** | `app.py` (waitress, 127.0.0.1:4000) | every page and API; published by the Tailscale Funnel |
| **S1 bot** | `bot.py` | the hourly S1 scan; the only Binance order path |
| **S2 scanner** | `strategy2_scanner.py` | the 15-minute sweep and nearly everything else: zones, flips, thrust, vegas, OI radar, the S5–S9 daily sweeps, every book's settlement, the follow-through ledger, Telegram commands, LINE, 台股/美股, the watchdog |
| **S3 flip** | `strategy3_scanner.py` | the XAUT flag-flip engine on Bybit (alert-only), copy trading, its breaker |

`autoheal.sh` (launchd, every 5 minutes) relaunches the stack if a process is
gone; the in-process watchdog reports outages to Telegram and the phone.

---

## 3. How a signal travels

```
exchange candles ─▶ detector (zones, breakout_flip, vol_thrust, vegas_reclaim, crowd_radar, strategy5–9 …)
                     │
                     ├─▶ its book in app/data/   (zone_outcomes, s6_outcomes, …) — settled later from real candles
                     ├─▶ alert_ledger.jsonl       — tamper-evident chain of every alert and result
                     ├─▶ followthrough.json       — what the price did after each alert, against a null
                     ├─▶ trade_log.json           — every zone/flip signal, no capacity cap (newest 4,000 kept), for replays
                     │
                     ├─▶ web pages  (read the same files; /api/stream pushes the change)
                     ├─▶ Telegram / LINE  (telegram_utils, line_push — house style in tg_format)
                     └─▶ the phone  (phone_gate: proven or on-trial engines · 👑 the Ultimate legs (owner's exception) · star_push: board ⭐ the owner switched on)
                                     ↑ star_evidence judges every ⭐ on its forward record
```

The evidence language is shared: `trade_costs` prices every result, `reality`
and `star_evidence` turn records into verdicts, and nothing is called "high
quality" unless its forward record supports it.

---

## 4. Module index

### Processes and operations
`app` · `bot` · `strategy2_scanner` · `strategy3_scanner` — the four processes.
`watchdog` (outages → Telegram/phone, log rotation) · `restart_ctl` (restart from web/Telegram) ·
`proc_util` (child reaping) · `log_stamp` (timestamps every log line) · `backup_state` (nightly state zip) ·
`site_link` (announces the public URL) · `config` (all settings, from `.env`) · `paths` (where every file lives) ·
`atomic_io` (unique temp names, stale-temp sweep) · `conftest` (makes app modules importable from tests).

### Web
`routes_copy` · `routes_watch` · `web_routes` (route modules split from `app`) · `live_feed` (server-sent push) ·
`dashboard_layout` (per-user board order) · `desk` (今日作戰室) · `coin_analysis` (幣種分析) ·
`market_intel` · `pulse` (Market Pulse) · `sectors` (板塊) · `peers` (相關幣種) · `flow_board` (資金流向) ·
`btc_grip` (BTC 牽引力) · `macro_events` (大事件) · `news_summarizer` · `top_picks` · `stock_picks` ·
`stocks_data` · `i18n_table` (中文 ⇄ English) · `login_guard` (brute-force protection) ·
`set_password` (password rules + CLI).

### Strategies (engines)
- **S1** — `bot`, `executor` (Binance orders), `s1_bybit_mirror`, `s1_oi_capture`, `indicators`, `smc`,
  `paper_tracker`, `backtest`, `walk_forward`, `s1_exit_lab`, `s1_regime_lab`
- **S2** — `strategy2_scanner`, `strategy2_meter`, `s2_plan`, `signal_outcomes`, `research_s2_winrate`
- **S3** — `strategy3_scanner`, `strategy3_signal`, `strategy3_occ`, `strategy3_exec` (Bybit orders),
  `strategy3_risk`, `strategy3_status`, `strategy_ledger`, `daily_risk`, `copy_engine`, `copy_store`, `copy_vault`
- **S5 順勢回檔** — `strategy5`, `strategy5_scan`, `strategy5_outcomes`, `strategy5_exec`
- **S6 美股回檔** — `strategy6`, `strategy6_scan`, `strategy6_outcomes`, `strategy6_exec`
- **S7 大幣波段** — `strategy7`, `strategy7_scan`, `strategy7_outcomes`, `strategy7_exec`, `watch_setups`, `daily_watch`
- **S8 三線動能** — `strategy8`, `strategy8_scan`, `strategy8_outcomes`
- **S9 趨勢突破** — `strategy9`, `strategy9_scan`, `strategy9_outcomes`
- **👑 Ultimate portfolio** — `ultimate` (50% S9 + 50% S6, the one combination that passed
  `labs/ultimate_20261003.py`; the dashboard's first card and the phone gate's one owner exception)
- **Shared scaffolding** — `paper_book` (one book class), `paper_settle`, `daily_sweep` (one daily sweep),
  `eth_mom` (paper), `strategy4_outcomes` (historical name; S4 was deleted 2026-08-26)

### Boards (detectors and their books)
- 供需區 — `zones`, `zone_outcomes`, `zone_bybit_scan`, `zone_bybit_exec`
- 壓力翻支撐 — `breakout_flip`, `flip_outcomes`
- 隧道翻多 — `vegas_reclaim`, `vegas_scan`, `vegas_outcomes`
- 隧道上方爆量 — `vol_thrust`, `thrust_outcomes`
- OI 異常 — `crowd_radar`, `crowd_outcomes`
- 中樞 — `czsc_core`, `czsc_crypto`, `czsc_scan`
- Whales and liquidations — `whale_tracker`, `whale_discover`, `liquidations`, `liq_alerts`
- Context — `cvd`, `btc_context`

### Records and evidence
`alert_ledger` (tamper-evident chain) · `followthrough` (after-alert moves vs a null) ·
`trade_log` (every signal, no capacity cap; the newest 4,000 kept — `TRADELOG_KEEP`) · `forward_record` (/performance) · `reality` (Reality Check) ·
`star_evidence` (is each ⭐ any good) · `trade_costs` (fees + slippage) · `factor_lab` ·
`weekly_evidence` (Sunday report).

### Notifications
`telegram_utils` · `tg_format` (house style) · `tg_commands` (/winrate …) · `set_bot_commands` and
`close_signal_topics` (one-time setup) · `line_push` · `line_budget` · `web_push` (iPhone) ·
`phone_gate` (which engines reach the phone) · `phone_notes` (outage/security/test messages) ·
`star_push` (board ⭐ → phone) · `threads_post` · `daily_report` · `morning_brief` · `event_radar` ·
`tech_news` · `price_alerts` · `alert_prefs` (mutes).

### Stocks
`tw_stocks` · `tw_intraday` · `tw_flow` · `tw_financials` · `us_stocks` · `us_market`.

### Exchange and market data
`market_data` (rate-limited clients, ticker snapshot) · `bybit_data` · `bybit_mode` (one-way/hedge per symbol).

---

## 5. Data (`app/data/`)

Written only through `paths.data(name)`. Every file is backed up nightly
(`backup_state`, 14 days, plus iCloud). A few are tracked in git as snapshots
of the forward record; the rest are ignored.

| Group | Files |
|---|---|
| Strategy books | `s5_outcomes`, `s6_outcomes`, `s7_outcomes`, `s8_outcomes`, `zone_outcomes`, `flip_outcomes`, `vegas_outcomes`, `thrust_outcomes`, `tw_outcomes`, `signal_outcomes`, `strategy_ledger` |
| Ledgers | `alert_ledger.jsonl`, `followthrough`, `trade_log` |
| Scanner state | `*_scan_state`, `*_state`, `strategy2_signals`, `scan_results`, `crowd_radar_state`, `daily_watch` |
| Positions | `s5_positions`, `s6_positions`, `zone_bybit_positions`, `s1_bybit_positions` |
| Messaging | `tg_sent_log`, `tg_commands_state`, `line_*`, `price_alerts`, `alert_prefs` |
| Caches | `ohlcv_cache`, `btc_hourly`, `tw_flow_cache`, `flow_board`, `liquidations_buffer` |

`app/instance/` holds what must never leave the machine: `users.db`, the
session secret, VAPID keys, push subscribers, the login guard, env backups.

---

## 6. Tests and the gate

- `app/preflight.sh` runs ruff, then the suite (`pytest -m "not live_site"`);
  a launch is aborted on any failure. The suite is skipped only when every
  code file is identical to the last green run; tests that read live data
  run every time.
- `pytest -m live_site` drives the running site in a real browser
  (translation budgets, touch targets).
- `tests/conftest.py` keeps the suite off production: no exchange, Telegram
  or LINE traffic, and state files redirected to a temp folder. That list
  is backed by `tests/live_guard.py`: an audit hook sees every write the test
  process makes into `app/data/` or `app/instance/` and fails the test that
  made it, whichever module did — reads stay allowed.
