#!/bin/bash
# 临场预测：每 10 分钟轮询，找开赛前约 1 小时的比赛重抓盘口预测并发飞书卡片（去重）。
# 由 launchd 每 600 秒触发。无到点比赛则快速退出。
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$DIR/../.venv/bin/python3"
LOG="$DIR/auto_predict_prematch.log"

# 飞书自建应用凭证（用于把临场预测网页截图发飞书图片消息）。缺失时截图会优雅跳过。
[ -f "$DIR/feishu_credentials.sh" ] && source "$DIR/feishu_credentials.sh"
export OKOOO_MOBILE_PROFILE_ID="${OKOOO_MOBILE_PROFILE_ID:-iphone_13_17_6}"
export PYTHONDONTWRITEBYTECODE=1

# 日志轮转（>5MB）
if [ -f "$LOG" ] && [ "$(wc -c < "$LOG" 2>/dev/null || echo 0)" -gt 5242880 ]; then
  mv "$LOG" "$LOG.old"
fi

cd "$DIR" || exit 1

# 空赛日仍执行本地检查及已冻结候选的赛果回填，避免最后一个赛日永远待评估。
start_delivery_worker() {
  # 独立会话不占launchd预测任务进程组；交付锁保证至多一个worker。
  "$PY" -B - "$DIR" "$LOG" "$@" <<'PY'
import subprocess
import sys
from pathlib import Path
root, log = map(Path, sys.argv[1:3])
with log.open("ab") as stream:
    worker = subprocess.Popen(
        [sys.executable, "-B", str(root / "daily_auto_predict.py"), "--mode", "delivery", *sys.argv[3:]],
        cwd=root, stdin=subprocess.DEVNULL, stdout=stream, stderr=stream,
        start_new_session=True,
    )
    print("独立临场交付worker PID=" + str(worker.pid))
PY
}
start_delivery_worker >> "$LOG" 2>&1
"$PY" "$DIR/daily_auto_predict.py" --mode prematch >> "$LOG" 2>&1
PREDICT_STATUS=$?
# 新生成的截图只占独立交付锁，预测锁已释放。
start_delivery_worker --delivery-only >> "$LOG" 2>&1
exit "$PREDICT_STATUS"
