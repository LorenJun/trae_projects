#!/bin/bash
# 每天 13:00 复盘五大联赛：回填已完赛比赛赛果、刷新准确率与 review-learning、更新复盘总结，
# 并推送「五大联赛命中率(胜负/top3 比分)日报」飞书卡片。
# 由 launchd 触发。走正式结果闭环入口 sync-pending-results-review，非关键阶段失败不阻断主流程。
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
DIR="$HOME/trae_projects/europe_leagues"
PY="$HOME/trae_projects/.venv/bin/python3"
LOG="$DIR/auto_review_daily.log"

# 飞书自建应用凭证（复盘产物如需推送时用）。缺失时优雅跳过。
[ -f "$DIR/feishu_credentials.sh" ] && source "$DIR/feishu_credentials.sh"

# 日志轮转（>5MB）
if [ -f "$LOG" ] && [ "$(wc -c < "$LOG" 2>/dev/null || echo 0)" -gt 5242880 ]; then
  mv "$LOG" "$LOG.old"
fi

echo "[$(date '+%Y-%m-%d %H:%M:%S')] === daily review start ===" >> "$LOG"
cd "$DIR" || exit 1
"$PY" "$DIR/prediction_system.py" sync-pending-results-review \
  --days-back 30 \
  --limit 20 \
  --max-batches 5 \
  --review-sample-limit 8 \
  --json >> "$LOG" 2>&1
review_exit=$?
echo "[$(date '+%Y-%m-%d %H:%M:%S')] === daily review end (exit $review_exit) ===" >> "$LOG"

# 赛果同步后生成赛前执行证据日报。北京时间截止日由脚本计算，当日比赛不进入训练先验。
# 单独记录失败；不自动拟合、不额外推送消息，也不阻断既有准确率卡片。
echo "[$(date '+%Y-%m-%d %H:%M:%S')] === evidence daily start ===" >> "$LOG"
"$PY" -B "$DIR/scripts/build_evidence_daily_report.py" >> "$LOG" 2>&1
evidence_exit=$?
echo "[$(date '+%Y-%m-%d %H:%M:%S')] === evidence daily end (exit $evidence_exit) ===" >> "$LOG"

# 复盘回填赛果、刷新准确率之后，推送五大联赛命中率(胜负/top3 比分)日报卡片到飞书。
# 放在 sync-pending-results-review 之后，确保统计到当天刚完赛的比赛。发卡失败不阻断复盘。
echo "[$(date '+%Y-%m-%d %H:%M:%S')] === accuracy card start ===" >> "$LOG"
OKOOO_REFRESH_LIVE=0 ENABLE_PREDICTION_CACHE=0 ENABLE_TEAM_CONTEXT=0 \
  "$PY" "$DIR/send_five_leagues_accuracy_card.py" --days 30 >> "$LOG" 2>&1
accuracy_exit=$?
echo "[$(date '+%Y-%m-%d %H:%M:%S')] === accuracy card end (exit $accuracy_exit) ===" >> "$LOG"
