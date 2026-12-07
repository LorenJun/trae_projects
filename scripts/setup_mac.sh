#!/bin/bash
# Run on the destination Mac after extracting the migration archive.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${MIGRATION_PYTHON:-python3.13}"
command -v "$PYTHON" >/dev/null || {
  echo "请先安装 Python 3.13（brew install python@3.13），或设置 MIGRATION_PYTHON。"
  exit 1
}
"$PYTHON" -c 'import sys; assert sys.version_info[:2] == (3, 13), "Requires Python 3.13"'
command -v npm >/dev/null || { echo "请先安装 Node.js（brew install node）。"; exit 1; }
if [ -d "$ROOT/.venv" ]; then
  "$ROOT/.venv/bin/python3" -c 'import sys; assert sys.version_info[:2] == (3,13)'
else
  "$PYTHON" -m venv "$ROOT/.venv"
fi
PY="$ROOT/.venv/bin/python3"
"$PY" -m pip install --upgrade pip
"$PY" -m pip install --only-binary=:all: -r "$ROOT/requirements-core.lock.txt"
(cd "$ROOT" && npm ci)
# Both Apple Silicon and Intel Macs use the local architecture selected by this installer.
(cd "$ROOT/europe_leagues" && npx --yes @puppeteer/browsers install chrome@stable --path .browser)
"$PY" -m playwright install chromium
cd "$ROOT/europe_leagues"
"$PY" -B scripts/check_source_layout.py
"$PY" -B app/cli.py list-leagues --json
"$PY" -B app/cli.py health-check --json
echo "核心环境初始化完成。可选 browser-use 单独建环境；飞书 CLI 在新机重新登录。"
