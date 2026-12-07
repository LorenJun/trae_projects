#!/bin/bash
# 每晚触发（周末 18:00 / 工作日 20:00）：预测 [触发时刻-左界回溯, 隔日 06:00) 窗口内的五大
# 联赛比赛（今晚剩余 + 次日凌晨场），发飞书卡片。周末提前到 18:00 是为覆盖 18:30/19:30 早场。
# 隔天 06:00 之后的场次不提前预测，留到它自己那天的 nightly 运行时再算。窗口右界由
# nightly_cutoff_hour 控制、左界回溯由 nightly_left_grace_minutes 控制。由 launchd 触发。
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$DIR/../.venv/bin/python3"
LOG="$DIR/auto_predict_nightly.log"

# 飞书自建应用凭证（用于把预测网页截图发飞书图片消息）。缺失时截图会优雅跳过。
[ -f "$DIR/feishu_credentials.sh" ] && source "$DIR/feishu_credentials.sh"
export OKOOO_MOBILE_PROFILE_ID="${OKOOO_MOBILE_PROFILE_ID:-iphone_13_17_6}"
export PYTHONDONTWRITEBYTECODE=1

# 日志轮转（>5MB）
if [ -f "$LOG" ] && [ "$(wc -c < "$LOG" 2>/dev/null || echo 0)" -gt 5242880 ]; then
  mv "$LOG" "$LOG.old"
fi

echo "[$(date '+%Y-%m-%d %H:%M:%S')] === nightly predict start ===" >> "$LOG"
cd "$DIR" || exit 1
"$PY" "$DIR/daily_auto_predict.py" --mode nightly >> "$LOG" 2>&1
predict_status=$?
echo "[$(date '+%Y-%m-%d %H:%M:%S')] === nightly predict end (exit $predict_status) ===" >> "$LOG"
exit "$predict_status"
