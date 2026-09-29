#!/bin/bash
# Auto-heal — the stack restarts ITSELF after a crash or reboot.
#
# Installed as a launchd agent (launchd/com.wolfman.wolfscanner.autoheal.plist
# → ~/Library/LaunchAgents): runs at login and every 5 minutes. If any of the
# four stack processes is missing it relaunches EVERYTHING via ./run_all.sh bg
# (which handles locks, cleanup and the pre-flight test gate) and says so on
# Telegram. A deliberate './run_all.sh stop' writes .stack_stopped, which
# makes this script a no-op until the next deliberate './run_all.sh bg'.
#
# The watchdog module BARKS about a dead process; this script HEALS it.
# If pre-flight tests are red the relaunch aborts (correct: never launch
# broken code) and the ❌ Telegram note asks for a human.
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

[ -f .stack_stopped ] && exit 0

# Detection reads ps, NOT pgrep. run_all.sh documents pgrep answering "not
# running" for a demonstrably live process on this machine, always in the same
# direction — it reports absence, never a phantom. Here that direction is the
# expensive one: a false "down" restarts a HEALTHY live trading stack, killing
# an engine mid-cycle for nothing. ps walks the process table directly and has
# not been caught doing it, so both scripts now use the same source of truth.
REQUIRED=("app.py" "bot.py" "strategy2_scanner.py" "strategy3_scanner.py")
MISSING=()
for p in "${REQUIRED[@]}"; do
    ps -Ao command= | grep -qE "[p]ython.*$p" || MISSING+=("$p")
done
[ ${#MISSING[@]} -eq 0 ] && exit 0

echo "[$(date '+%F %T')] auto-heal: ${MISSING[*]} down — relaunching stack"

TOKEN=$(grep '^TELEGRAM_BOT_TOKEN=' app/.env 2>/dev/null | cut -d= -f2)
# The OWNER's chat, not the public group. An ops notice is for whoever can
# fix it — and on 2026-09-29 a crash loop posted ~220 of these into the group
# in one morning. Falls back to the group only when no private chat is set.
CHAT=$(grep '^TELEGRAM_CHAT_ID=' app/.env 2>/dev/null | cut -d= -f2)
THREAD=""
if [ -z "$CHAT" ]; then
    CHAT=$(grep '^TELEGRAM_GROUP_CHAT_ID=' app/.env 2>/dev/null | cut -d= -f2)
    THREAD=$(grep '^TELEGRAM_ALERTS_THREAD_ID=' app/.env 2>/dev/null | cut -d= -f2)
fi
# At most one notice an hour: a loop that fails every 5 minutes is ONE fact.
STAMP="app/logs/.autoheal_notified"
notify() {
    [ -n "$TOKEN" ] && [ -n "$CHAT" ] || return 0
    local now last
    now=$(date +%s); last=$(cat "$STAMP" 2>/dev/null || echo 0)
    [ $((now - last)) -lt 3600 ] && return 0
    echo "$now" > "$STAMP"
    curl -s --max-time 10 "https://api.telegram.org/bot${TOKEN}/sendMessage" \
        -d "chat_id=${CHAT}" ${THREAD:+-d "message_thread_id=${THREAD}"} \
        --data-urlencode "text=$1" >/dev/null
    phone "$1"
}
# 📲 The same notice to the owner's phone (app/web_push.py). When the WHOLE
# stack is down the in-process watchdog is dead too, so this agent is the only
# thing left that can say so — 2026-09-29 it was down 9.5 hours unnoticed.
phone() {
    ( cd app && /Users/wolfman/miniforge3/bin/python -c '
import sys, web_push
web_push.send_all("🩺 Wolf Scanner", sys.argv[1], "/health", tag="wolf-autoheal")
' "$1" >/dev/null 2>&1 ) || true
}

notify "🩺 auto-heal: ${MISSING[*]} 停止運行 — 自動重啟整個 stack"
if ./run_all.sh bg; then
    notify "✅ auto-heal: stack 已重啟完成"
else
    notify "❌ auto-heal: 重啟失敗 (pre-flight tests red?) — 需要人工處理"
    exit 1
fi
