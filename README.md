---
project_name: "Football Prediction Agent"
version: "1.6.0"
author: "LorenJun"
created_date: "2026-04-18"
last_updated_date: "2026-11-05"
---

# Football Prediction Agent

本仓库当前最核心、最活跃的正式应用位于 `europe_leagues/`。

完整流程和文件保留规则分别见
[当前预测流程](europe_leagues/docs/PREDICTION_FLOW_CURRENT.md)、
[工作区文件管理](europe_leagues/docs/WORKSPACE_RETENTION.md)。
历史报告集中在 `_research_archive/`；仍被源码、模型路由或冻结证据读取的输入保留原路径。
最新研究结果与正式准确率指针是不同口径，不以研究报告覆盖生产状态。

源码职责、兼容/正式入口、本机调度与结构检查统一见
[源码归属契约](europe_leagues/docs/SOURCE_LAYOUT.md)；
[全量索引](europe_leagues/docs/SOURCE_INVENTORY.md)包含逐文件归属和实际 CLI 分发。
当前生产资格仍由证据门控制，源码登记和回归通过不能替代准入。

当前准确率只读取 [指定最新批次](europe_leagues/runtime/latest_accuracy_source.json)，
`accuracy`、准确率页面和五大联赛汇总卡共用这一入口；禁止按目录名选择旧统计。
2026-10-28 最新重抓遇到澳客人工验证，全量统计待完成，旧结果不再标为最新。
进度与原始证据见 [重抓清单](refreshed_accuracy_2026-10-28/fetch_manifest.json)。

## 仓库级入口说明

对于 `europe_leagues/` 子项目，入口分两层：

- `europe_leagues/prediction_system.py`：兼容 / 发现入口
- `europe_leagues/app/cli.py`：真实 CLI 路由、命令实现与 JSON 输出入口

不要把 `prediction_system.py` 误当成业务主逻辑。

## 当前正式应用范围

当前正式能力主要围绕 `europe_leagues/` 展开，包括：

- 赛程采集与 `match_id` 定位
- 单场 / 批量足球预测
- SoT 完整写回 + 非 SoT `archive_only` 的二元持久化
- 赛果同步、结果闭环与准确率统计
- RAG 记忆、样本索引与赛后复盘
- Harness 阶段化编排与审计输出
- 世界杯淘汰赛参考预测上下文：`predict-match` 会在核心推理前自动注入 `world_cup_reference`，包含 90 分钟常规时间/加时/点球晋级规则、小组赛近期状态、首发/预计首发/常规阵容、阵容身价与伤停、单场淘汰战意；这些字段不仅用于网页展示，也会进入 `analysis_context` 参与正式预测

## 当前正式命令面（europe_leagues）

主要正式命令包括：

- `list-leagues`
- `predict-match`
- `predict-fourteen-issue`
- `collect-data`
- `pending-results`
- `save-result`
- `auto-sync-results`
- `result-sync-daemon`
- `accuracy`
- `replay-latest-accuracy`
- `candidate-evaluate`
- `apply-reanalysis`
- `rag-replay-eval`
- `sync-pending-results-review`
- `build-season-master-review`
- `refresh-repo-docs`
- `purge-nonreal-data`
- `rag-rebuild`
- `rag-diagnose`
- `sync-memory-rag`
- `health-check`
- `migrate-archive`
- `setup-openclaw`
- `harness-list`
- `harness-run`

世界杯页面和手工刷新由 `world-cup-daily-predictions-page` /
`world-cup-prediction-timer` 技能复用上述正式链路；
旧世界杯定时器脚本已不存在，当前没有世界杯 launchd 定时任务。

## 仓库结构（高层）

```text
/Users/bytedance/trae_projects/
├── europe_leagues/          # 当前正式足球预测应用
├── .trae/skills/            # 仓库根 skill 定义
├── docs/                    # 仓库根通用文档（若存在）
└── README.md
```

## europe_leagues 的关键分层

- 入口层：`europe_leagues/prediction_system.py`、`europe_leagues/app/cli.py`
- 编排层：`europe_leagues/domain/predictor.py`、`europe_leagues/enhanced_prediction_workflow.py`
- 领域层：`europe_leagues/domain/*`
- 结果闭环：`europe_leagues/domain/persistence.py`、`europe_leagues/runtime/result_sync.py`、`europe_leagues/result_manager.py`
- 存储层：`europe_leagues/storage/*`、`europe_leagues/.okooo-scraper/*`

## SoT 写回边界（二元）

### SoT-backed competitions（完整写回）

以下 competition 走完整写回（teams md SoT + `MEMORY.md` 滚动记忆 + RAG + 归档 + 赛果同步）：

- `premier_league`
- `la_liga`
- `serie_a`
- `bundesliga`
- `ligue_1`
- `world_cup`

### 其余一切赛事（archive_only）

以下及任何非上述六联赛的 competition 走 `archive_only`：**仅归档预测 + 登记赛果同步 + 刷新准确率，不写 `MEMORY.md`/RAG/teams md**（`persisted.archive_only=True`、`memory_updated=False`）：

- `europa_league`
- `champions_league`
- `conference_league`
- 其他杯赛 / 欧战扩展比赛 / 友谊赛

## 仓库根 skills

当前 skills 位于：

- `/Users/bytedance/trae_projects/.trae/skills/`

与 `europe_leagues/` 直接相关的高价值 skills 包括：

- `football-match-analysis`
- `world-cup-daily-predictions-page`
- `world-cup-prediction-timer`
- `okooo-match-finder`
- `sync-pending-results-review`
- `update-five-leagues-schedules`
- `update-five-leagues-players`

这些 skill 的说明也应与 `europe_leagues/` 当前 CLI-first 架构保持一致。

## 快速开始

迁移至另一台 Mac 时请先阅读 [Mac 迁移说明](docs/MAC_MIGRATION.md)。
完整运行数据不在 Git 中；`scripts/mac_migration.py` 可打包当前工作区并为 SQLite 做一致性备份，
新机通过 `bash scripts/setup_mac.sh` 重建环境，定时任务通过 `scripts/mac_scheduler.py` 生成。

### 环境准备

```bash
cd /Users/bytedance/trae_projects
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements-core.lock.txt
python3 -m pip install -r requirements-openclaw.txt
# 正式 local-chrome 使用项目专用 Chrome for Testing，由 runtime/browser.py 解析。
```

核心依赖锁按 CPython 3.13 验证；可选依赖不属于核心锁。
从应用根运行 `../.venv/bin/python3 -B scripts/audit_source_checkout.py --install-core --output ../source_checkout_validation_new`
可重复验收独立源码、角色文档、CLI/API 帮助入口与全量回归；输出须为新目录。

### 基础健康检查

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py setup-openclaw --json
python3 prediction_system.py health-check --json
python3 prediction_system.py list-leagues --json
```

### 预测与回填示例

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py collect-data --league premier_league --date YYYY-MM-DD --json
python3 prediction_system.py predict-match --league premier_league --home-team 主队 --away-team 客队 --date YYYY-MM-DD --json
python3 prediction_system.py auto-sync-results --json
python3 prediction_system.py accuracy --refresh --json
```

## 相关文档

优先阅读：

- `europe_leagues/README.md`
- `europe_leagues/README_使用指南.md`
- `europe_leagues/docs/INDEX.md`
- `europe_leagues/docs/PRD_足球预测系统_2026.md`
- `europe_leagues/ODDS_FETCH_GUIDE.md`
- `europe_leagues/docs/upset_warning_guide.md`
- `debug-local-odds-access.md`

当前与澳客实时赔率链路最相关的补充结论：

- 正式快照链默认走 `local-chrome`
- 默认请求口径已统一为 `iPhone Safari UA + Referer: https://m.okooo.com/`
- 公共移动设备池由 `europe_leagues/okooo_mobile_access.py` 统一维护，当前为 `500` 组 `iPhone Safari` profile，分布在多个 iPhone device pool 上
- 正式主动访问的移动端页面统一通过 `europe_leagues/runtime/match_ids.py` 构造，只允许纯数字 `external_match_id`
- `internal_match_id / teams_match_id` 不允许再直接拼到澳客 `MatchID`
- 当前阻断识别已覆盖文字风控页和滑块/图形验证页
- 已验证正式 `predict-match` 可稳定拿到真实欧赔、亚值、大小球、凯利数据

如仓库级说明与代码冲突，以这些实现为准：

- `europe_leagues/app/cli.py`
- `europe_leagues/domain/persistence.py`
- `europe_leagues/runtime/result_sync.py`
- `europe_leagues/result_manager.py`
