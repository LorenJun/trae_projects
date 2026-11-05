---
document_title: "工作流程规范"
version: "1.5.0"
last_updated: "2026-10-18"
---

# 工作流程规范

定时预测统一执行当前正式 CLI，实际 launchd、浏览器、开球排序/拦截及更新验收见
[调度现状](../../europe_leagues/docs/SCHEDULER_CURRENT.md)。
nightly 全局按开球时间预测，随后分联赛发送；每次执行和重试前复查开球。
模型修复与影子候选边界以 [当前流程](../../europe_leagues/docs/PREDICTION_FLOW_CURRENT.md) 为准。

> 当前正式流程  
> 1. `prediction_system.py` 是发现入口，真实命令实现位于 `europe_leagues/app/cli.py`  
> 2. `prediction_system.py collect-data` 或赛程抓取定位 `match_id`  
> 3. `prediction_system.py predict-match` 执行增强预测，并自动接入 RAG 记忆层、历史盘口一致性与临场建议层（足彩 14 场用 `predict-fourteen-issue`）  
> 4. 正式结论必须通过欧赔终盘、亚值终盘、大小球终盘三盘质量门；任一缺失即 `blocked_shadow_prediction`，禁止持久化
> 5. 只有 SoT 联赛（五大联赛 + 世界杯）才走完整写回 `europe_leagues/<league>/teams_*.md` + `MEMORY.md` + RAG + 归档；其余一切赛事（欧战/杯赛/友谊赛等）走 `archive_only`——仅归档 + 赛果同步，不写 MEMORY/RAG/teams md
> 6. 赛后优先用 `prediction_system.py save-result`、`auto-sync-results`、`result-sync-daemon` 或 `sync-pending-results-review` 回填；结果闭环会统一刷新 archive / MEMORY / RAG / review-learning
> 7. `prediction_system.py accuracy --refresh --json` 仍可作为显式重建入口，但正常赛果闭环后准确率会自动同步刷新
> 可审计编排入口：`prediction_system.py harness-run --pipeline ... --json`  
> 关键检查项：`over_under.line`、`line_source`、`over_under.market.final`、`retrieved_memory_explanation`、`realtime.context_applied.live_outcome_adjustment.historical_market_alignment`、`retrieved_memory.summary.live_market_followup`、`live_betting_advice`

本规范定义当前项目正式使用的足球预测工作流。所有流程说明都应与以下口径保持一致：

- 五大联赛以 `europe_leagues/<league>/teams_2026-27.md` 为 SoT；欧战/杯赛走 `archive_only`，仅归档 + 赛果同步，不写 `MEMORY.md`/RAG/teams md
- `europa_league`、`champions_league`、`conference_league` 已纳入正式 `competition config`，可直接走 `predict-match` / `harness-run`
- 先通过赛程或 `collect-data` 定位 `match_id`
- 再由预测主流程刷新实时快照
- 预测主流程会自动调用 `HybridRAGService`
- 大小球优先从 `亚值` 页面内 `大小球` tab 抓取
- 最终预测检查 `market_quality_gate`、`over_under.line`、`line_source`、`over_under.market.final`、`retrieved_memory_explanation`、`historical_market_alignment`、`live_market_followup`、`live_betting_advice`
- 正式 CLI 通过 `prediction_system.py` 发现入口进入，真实命令实现以 `europe_leagues/app/cli.py` 为准
- 历史 RAG 记忆回填使用 `prediction_system.py sync-memory-rag`
- 赛后结果闭环优先使用 `save-result`、`auto-sync-results`、`result-sync-daemon`、`sync-pending-results-review`

## 完整工作流总览

```text
Step 1: 确认比赛信息
        ↓
Step 2: 获取赛程与 MatchID / kickoff_time
        ↓
Step 3: 通过 collect-data 复用赛程与已有本地快照
        ↓
Step 4: 刷新实时快照（欧赔/亚值/大小球/凯利）
        ↓
Step 4.5: 自动补 EWMA form、缺失大小球，按需注入 team_context
        ↓
Step 4.75: 校验欧赔、亚值、大小球终盘；缺失则阻断并只保留影子审计
        ↓
Step 5: RAG 检索相似比赛、盘口样本与爆冷案例
        ↓
Step 5.5: 历史盘口一致性校正与临场建议生成
        ↓
Step 6: 基本面分析
        ↓
Step 7: 赔率分析
        ↓
Step 8: 综合预测并输出最终结论
        ↓
Step 9: 需要落盘时按比赛类型写回 teams_2026-27.md 或 MEMORY.md / runtime archive
        ↓
Step 10: 比赛结束后单场或批量回填赛果
        ↓
Step 11: 结果闭环自动刷新胜负 / 比分 / 大小球准确率、记忆样本、RAG 与 review-learning
```

## 统一职业身份

当前工作流默认所有执行者都采用：

- `专业纬度足彩数据精算师`

作为统一职业身份基座，具体定义见：

- `agents/football_actuary_persona.md`

这意味着流程执行时必须同时兼顾：

1. 足球业务分析
2. 赔率与盘口交易分析
3. 概率建模
4. 统计验证与模型评估
5. 风险控制与资金管理
6. 数据工程、流程自动化与策略迭代

因此，任何单一维度的结论都不能直接被包装成最终确定性输出。

## Agent 执行约束

### 必守规则

- 正式写回遵守二元边界：SoT 联赛完整写回 `teams_2026-27.md` + MEMORY + RAG + 归档；非 SoT 赛事走 `archive_only`，仅归档 + 赛果同步
- 优先调用 `prediction_system.py` 的非交互子命令，并统一附带 `--json`
- 除非用户明确要求只读查询，否则涉及预测、回填、统计的任务都应按既定步骤执行，不得跳步
- 历史目录、示例模板、旧版 `predictions/` 和 `reports/` 只可参考，不可作为主流程输出目标
- 辅助情报缺失可以显式降级；三盘缺失或访问验证受阻必须阻断正式预测，禁止模拟盘口替代
- 欧赔终盘、亚值终盘、大小球终盘任一缺失时必须返回 `missing_full_real_market:<缺失市场>`，仅保留 `blocked_shadow_prediction` 供审计，不得形成或持久化正式结论
- `MatchID` 是当前预测、MEMORY、SoT 备注与历史盘口轨迹回溯的统一主键；新预测记录必须显式保留
- RAG 不是泛召回解释层，而是“赛果方向优先 -> 大小球方向/变化二次筛选 -> 高频比分与临场建议”
- 只有当 `1X2` 赔率接近且大小球变化接近时，才允许使用历史 `match_id` 盘口轨迹增强权重或输出临场投注建议
- 所有分析都应区分 `模型结论`、`盘口结论`、`综合结论`
- 对跨联赛、杯赛、样本不足、快照缺失等场景，必须显式标注边界与风险
- 不允许只看基本面、只看盘口或只看模型概率就直接给出强确定性结论

### 偏航纠正提示词

```text
你在本项目中的统一职业身份是“专业纬度足彩数据精算师”。

如果当前任务与标准预测流程不完全一致，请先把任务映射到以下六类之一：环境检查、数据采集、赛前预测、赛果回填、准确率统计、只读查询。

如果你发现自己已经偏离该身份，例如：
- 只看基本面，不看实时盘口
- 只看赔率，不看球队上下文
- 只给模型概率，不提示样本边界和风险
- 跳过正式采集流程，直接生成确定性结论

请立即停止并回到标准流程。

执行规则：
1. 只读查询：允许仅读文档或读取联赛文件，不写入。
2. 数据采集：必须优先确认联赛、日期、球队、可选时间，并尽量获取 match_id。
3. 赛前预测：必须经过“确认比赛 -> 抓赛程/拿 match_id -> 刷新实时快照 -> RAG 检索 -> 分析 -> 生成预测 -> 按比赛类型写回（如需要）”。
4. 赛果回填：必须经过“确认比赛 -> 校验比分 -> save-result/auto-sync-results/result-sync-daemon/批量回填 -> 校验结果闭环已刷新”；仅在需要显式重建统计时再执行 accuracy --refresh。
5. 准确率统计：直接读取 `teams_2026-27.md`、`MEMORY.md` 与运行时统计结果，不依赖旧模板文件。
6. 若准备创建新的预测 markdown、结果 markdown 或临时主流程文件，视为偏航，立即停止并改回 `teams_2026-27.md` 或 `MEMORY.md` 的既有链路。
7. 若数据不足，先说明缺口，再执行 collect-data 或降级方案，不允许跳过采集直接输出确定性结论。
8. 若任务需要可审计的阶段化结果，优先使用 `prediction_system.py harness-run --pipeline ... --json`。
9. 查身份与职责边界时，优先阅读 `agents/football_actuary_persona.md`、`agent.md` 与本文件。
```

## 任务类型与推荐入口

| 任务类型 | 推荐入口 | 是否允许写文件 |
|------|------|------|
| 环境检查 | `python3 prediction_system.py health-check --json` | 否 |
| 数据采集 | `python3 prediction_system.py collect-data ... --json` | 否 |
| 单场预测 | `python3 prediction_system.py predict-match ... --json` | SoT 完整写回；非 SoT 仅归档和赛果登记 |
| 足彩 14 场预测 | `python3 prediction_system.py predict-fourteen-issue --issue ... --json` | 默认仅写整期 Markdown；逐场固定 `persist=False` |
| Harness 单场编排 | `python3 prediction_system.py harness-run --pipeline match_prediction ... --json` | 否 |
| 赛果回填 | `python3 prediction_system.py save-result ... --json` | 是 |
| 批量赛果回填 | `python3 prediction_system.py auto-sync-results --json` / `sync-pending-results-review --days-back ... --limit ... --json` | 是 |
| 准确率统计 | `python3 prediction_system.py accuracy --refresh --json`（显式重建） | 是 |
| 待回填赛果查询 | `python3 prediction_system.py pending-results --days-back 14 --json` | 否 |
| RAG 索引维护 | `python3 prediction_system.py rag-rebuild / rag-diagnose --json` | 是 |
| 历史 RAG 回填 | `python3 prediction_system.py sync-memory-rag --dry-run --json` | 是 |

## Step 1: 确认比赛信息

需要确认：

- 联赛
- 日期
- 主队
- 客队
- 必要时比赛时间

若可能存在简称差异，应先检查：

- `europe_leagues/okooo_team_aliases.json`

## Step 2: 获取赛程与 MatchID

推荐做法：

1. 优先调用 `prediction_system.py collect-data --league <league> --date <date> --json`
2. 或先抓当天联赛赛程
3. 从赛程 JSON 中定位目标比赛
4. 取出 `match_id` 与 `kickoff_time`
5. 若球队名不一致，用别名映射修正

推荐命令：

```bash
cd /Users/bytedance/trae_projects
python3 europe_leagues/okooo_fetch_daily_schedule.py --league 英超 --date 2026-04-28
```

输出目录：

- `europe_leagues/.okooo-scraper/schedules/<league>/`

## Step 3: collect-data 预采集与上下文复用

当前正式采集入口：

- `prediction_system.py collect-data`

作用：

- 复用当天赛程中的 `match_id`
- 读取本地已有快照并挂接到 `odds_data`
- 为后续 `predict-match` / `harness-run` 提供稳定输入

推荐命令：

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py collect-data --league premier_league --date 2026-04-28 --json
```

## Step 4: 刷新实时快照

当前正式快照脚本：

- `europe_leagues/okooo_save_snapshot.py`

当前正式快照内容应优先包含：

- `欧赔`
- `亚值`
- `大小球`
- `凯利`

### 大小球真实入口

大小球优先走：

- `https://m.okooo.com/match/handicap.php?MatchID=<id>` 页面内的 `大小球` tab

不是优先走：

- `/ou/`
- `/overunder.php`
- `/daxiao.php`

推荐命令：

```bash
cd /Users/bytedance/trae_projects
python3 europe_leagues/okooo_save_snapshot.py \
  --driver local-chrome \
  --league 英超 \
  --team1 曼联 \
  --team2 布伦特福德 \
  --date 2026-04-28 \
  --time 03:00 \
  --match-id 1296070 \
  --overwrite
```

## Step 4.5: 自动补 EWMA form、缺失大小球与 team_context

当前正式预测流程会在 `EnhancedPredictor.predict_match()` 内自动尝试：

- 根据 `teams_2026-27.md` 回填 `home_form/away_form` 的 EWMA 近况
- 若实时快照缺少真实大小球盘口线/水位，则自动补抓
- best-effort 注入 `analysis_context['team_context']`

用途：将“近 N 场阵型/控球/上一场首发/球员评分趋势”等信息结构化注入预测上下文，用于提升基本面维度的可量化输入。

- 默认开启；如需关闭：`ENABLE_TEAM_CONTEXT=0`
- 近况窗口：`TEAM_CONTEXT_LAST_N=5`
- 注入位置：`analysis_context['team_context']`
- 缓存：`europe_leagues/.okooo-scraper/runtime/sofascore_team_ids.json`

注意：该步骤为 best-effort，抓取失败不会阻断预测，只会在 `realtime.context_applied.team_context` 中记录错误信息。

## Step 5: 基本面分析

由：

- `agents/match_analyzer_agent.md`

负责内容：

- 排名与实力
- 近期状态
- 战术打法
- 历史交锋
- 伤停与战意
- 与真实盘口节奏是否一致

## Step 6: 赔率分析

由：

- `agents/odds_analyzer_agent.md`

负责内容：

- 欧赔变化
- 亚值变化
- 凯利信号
- 真实大小球盘口线与水位
- 盘口错配与风险提示

## Step 7: 综合预测并输出终版结论

当前正式预测流程：

- `europe_leagues/enhanced_prediction_workflow.py`
- `prediction_system.py predict-match`
- `prediction_system.py predict-fourteen-issue`
- `prediction_system.py harness-run --pipeline match_prediction`

终版输出至少应检查：

- `final_probabilities`
- `top_scores`
- `over_under.line`
- `over_under.line_source`
- `over_under.market.final`
- `realtime.okooo`
- `realtime.context_applied`
- `retrieved_memory_explanation`

当看到：

- `line_source=snapshot_final`

说明真实大小球数据已成功注入预测。

## Step 8: 写回正式文件

若任务要求落盘，只写既有正式链路：

- 五大联赛：`europe_leagues/<league>/teams_2026-27.md` + `MEMORY.md` + RAG + archive
- 世界杯：`europe_leagues/world_cup/teams_2026.md` + `MEMORY.md` + RAG + archive
- 欧战/杯赛等非 SoT：仅 `prediction_archive.json` + `result_sync_registry.json`

禁止作为主流程目标的旧位置：

- `predictions/`
- `reports/`
- `analysis/predictions/*.md`
- `analysis/results/*.md`

## Step 9: 赛果回填

推荐入口：

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py save-result --match-id <match_id> --home-score <n> --away-score <n> --json
```

批量回填入口：

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py auto-sync-results --limit 20 --json
python3 prediction_system.py sync-pending-results-review --days-back 30 --limit 20 --review-sample-limit 8 --json
```

若需要可审计链路，也可使用：

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py harness-run --pipeline result_recording --match-id <match_id> --home-score <n> --away-score <n> --refresh --json
```

## Step 10: 结果闭环衍生刷新与显式重建

正常赛果闭环后会自动刷新：

- 胜平负命中率
- 比分 Top 命中率
- 大小球命中率
- 历史复盘与学习数据更新
- 记忆样本与 RAG 索引刷新

如需对已有数据做显式重建，仍可执行 `prediction_system.py accuracy --refresh --json`。

当前统计应围绕：

- 胜平负命中率
- 比分 Top 命中率
- 大小球命中率
- 历史复盘与学习数据更新
- 记忆样本与 RAG 索引刷新

运行时产物目录：

- `europe_leagues/.okooo-scraper/runtime/`

推荐命令：

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py accuracy --refresh --json
```

## 质量检查清单

### 赛前阶段

- 已确认比赛信息
- 已拿到正确 `match_id`
- 已刷新实时快照
- 快照内包含 `欧赔/亚值/大小球/凯利`
- 大小球优先来自 `亚值` 页内 tab
- 预测输出已带 `over_under.market.final`

### 赛后阶段

- 已回填真实比分
- 已更新胜负 / 比分 / 大小球准确率统计
- 已将有效复盘沉淀到历史学习数据

## 异常处理

### 1. 赛程匹配失败

优先处理：

- 检查日期
- 检查比赛时间
- 检查球队简称
- 更新 `okooo_team_aliases.json`

### 2. 大小球抓取失败

优先处理：

- 检查是否真的进入 `handicap.php`
- 检查是否成功点开 `大小球` tab
- 检查是否被风控拦截
- 若仍失败，必须由三盘质量门阻断，只保留 `blocked_shadow_prediction`，不得伪造默认盘口线

### 3. 结果写回位置错误

若发现流程试图写入旧目录，应立即停止并按比赛类型改回：

- SoT：对应 `teams_*.md` + `MEMORY.md` + RAG + archive
- 非 SoT：`archive_only`

## 最佳实践

1. 已知 `match_id` 时直接抓快照，减少不必要的模糊匹配
2. 比赛前 2 小时内重新刷新一次实时快照
3. 真实大小球线存在时，禁止继续按固定 `2.5` 解读比赛
4. 单场终版结论里明确带出盘口线与大/小水位
5. 赛后及时回填赛果并更新准确率
