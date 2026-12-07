#!/bin/bash
# 每天 13:00 复盘五大联赛：回填已完赛比赛赛果、刷新准确率与 review-learning、更新复盘总结，
# 并推送「五大联赛命中率(胜负/top3 比分)日报」飞书卡片。
# 由 launchd 触发。走正式结果闭环入口 sync-pending-results-review，非关键阶段失败不阻断主流程。
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$DIR/../.venv/bin/python3"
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
if [ "$review_exit" -ne 0 ]; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] === dependent reports and notifications skipped: review failed ===" >> "$LOG"
  exit "$review_exit"
fi

# 赛果同步后生成赛前执行证据日报。北京时间截止日由脚本计算，当日比赛不进入训练先验。
# 已登记14场复盘独立复查，冲突使候选反馈失效；不污染正式准确率。
"$PY" -B "$DIR/app/cli.py" sync-trial-reviews --json >> "$LOG" 2>&1
trial_review_exit=$?
echo "[$(date '+%Y-%m-%d %H:%M:%S')] === trial feedback review end (exit $trial_review_exit) ===" >> "$LOG"

# 赛果同步后生成赛前执行证据日报。北京时间截止日由脚本计算，当日比赛不进入训练先验。
# 单独记录失败；不自动拟合、不额外推送消息，也不阻断既有准确率卡片。
echo "[$(date '+%Y-%m-%d %H:%M:%S')] === evidence daily start ===" >> "$LOG"
"$PY" -B "$DIR/scripts/build_evidence_daily_report.py" >> "$LOG" 2>&1
evidence_exit=$?
echo "[$(date '+%Y-%m-%d %H:%M:%S')] === evidence daily end (exit $evidence_exit) ===" >> "$LOG"

# 新信息影子候选与原基线自动绑定真实赛果，保留独立前瞻分母。
"$PY" -B "$DIR/scripts/review_prematch_information.py" --refresh-results >> "$LOG" 2>&1
shadow_exit=$?
echo "[$(date '+%Y-%m-%d %H:%M:%S')] === prematch information review end (exit $shadow_exit) ===" >> "$LOG"

# 用户登记的夜间候选滚动验证：赛前原版本首选/第一比分/三比分，独立于正式准确率。
"$PY" -B "$DIR/scripts/build_nightly_rolling_report.py" --refresh-results --notify >> "$LOG" 2>&1
rolling_exit=$?
echo "[$(date '+%Y-%m-%d %H:%M:%S')] === candidate night review end (exit $rolling_exit) ===" >> "$LOG"

# 复盘回填赛果、刷新准确率之后，推送五大联赛命中率(胜负/top3 比分)日报卡片到飞书。
# 放在 sync-pending-results-review 之后，确保统计到当天刚完赛的比赛。发卡失败不阻断复盘。
echo "[$(date '+%Y-%m-%d %H:%M:%S')] === accuracy card start ===" >> "$LOG"
OKOOO_REFRESH_LIVE=0 ENABLE_PREDICTION_CACHE=0 ENABLE_TEAM_CONTEXT=0 \
  "$PY" "$DIR/send_five_leagues_accuracy_card.py" --days 30 >> "$LOG" 2>&1
accuracy_exit=$?
echo "[$(date '+%Y-%m-%d %H:%M:%S')] === accuracy card end (exit $accuracy_exit) ===" >> "$LOG"
exit "$review_exit"
