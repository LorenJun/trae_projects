#!/bin/bash
# 临场预测：每 10 分钟轮询，找开赛前约 1 小时的比赛重抓盘口预测并发飞书卡片（去重）。
# 由 launchd 每 600 秒触发。无到点比赛则快速退出。
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
DIR="$HOME/trae_projects/europe_leagues"
PY="$HOME/trae_projects/.venv/bin/python3"
LOG="$DIR/auto_predict_prematch.log"

# 飞书自建应用凭证（用于把临场预测网页截图发飞书图片消息）。缺失时截图会优雅跳过。
[ -f "$DIR/feishu_credentials.sh" ] && source "$DIR/feishu_credentials.sh"

# 日志轮转（>5MB）
if [ -f "$LOG" ] && [ "$(wc -c < "$LOG" 2>/dev/null || echo 0)" -gt 5242880 ]; then
  mv "$LOG" "$LOG.old"
fi

cd "$DIR" || exit 1

# 赛日闸门：今天/明天无五大联赛比赛则直接退出，不启动预测轮询。
if ! "$PY" "$DIR/daily_auto_predict.py" --check-matchday >> "$LOG" 2>&1; then
  exit 0
fi

"$PY" "$DIR/daily_auto_predict.py" --mode prematch >> "$LOG" 2>&1
