# 足球预测系统使用指南

> ## 速读摘要（TL;DR）
> 读不全也能上手——看完这段即可跑通主流程。
>
> - **定位**：本文是 **CLI-first 执行手册**（当前全链路真相见 [`docs/PREDICTION_FLOW_CURRENT.md`](docs/PREDICTION_FLOW_CURRENT.md)，产品边界见 [`docs/PRD_足球预测系统_2026.md`](docs/PRD_足球预测系统_2026.md)）。
> - **两条铁律**：`prediction_system.py` 只是兼容/发现入口；真正的命令与 JSON 输出 **以 `app/cli.py` 为准**。
> - **标准工作流（7 步）**：`collect-data`（取赛程+match_id）→ `predict-match`（预测）→ 检查三盘质量门与 RAG → SoT 完整写回/非 SoT `archive_only` → `save-result`/`auto-sync-results`（赛后回填）→ `sync-pending-results-review`（批次复盘）→ 需要时 `accuracy --refresh`。
> - **唯一单场预测命令**：所有单场预测一律用 `predict-match`。SoT-backed 正式联赛（五大联赛 + 世界杯）完整写回；其余赛事走 `archive_only`。足彩14场逐场不持久化；普通分支写累计Markdown，授权盘口试运行写本期Markdown/JSON。
> - **正式三盘质量门**：欧赔终盘、亚值终盘、大小球终盘缺一不可；阻断后仅保留 `blocked_shadow_prediction` 审计影子，禁止落盘。
> - **盘口补抓**：欧赔缺失时用 `okooo_save_snapshot.py --odds-only` 单独补抓，细节见 [`ODDS_FETCH_GUIDE.md`](ODDS_FETCH_GUIDE.md)。
> - **访问限频与验证**：实际访问遵守跨进程共享8秒闸门；进程内基础2.5秒不能绕过共享限制。验证页停止采集并留证，恢复步骤见 [`ODDS_FETCH_GUIDE.md`](ODDS_FETCH_GUIDE.md)。
> - **`apply-reanalysis` 是高级维护流**，不是每次赛后必跑。
> - **当前五联赛候选（2026-11-09）**：独立基础模型加欧亚配对/两档经验和分联赛大小球经验，最终比分/大小球共用联合矩阵；生产资格仍false，见 [`自动交付契约`](docs/LEAGUE_TOTALS_RUNTIME.md)。
> - **找其他文档**：先看 [`导航路由`](docs/INDEX.md)；当前执行与核验见 [`项目状态`](docs/PROJECT_STATE_CURRENT.md)，独立方向、比分与联合大小球分别见 [`方向路由`](docs/LEAGUE_MARKET_RUNTIME.md)、[`比分路由`](docs/LEAGUE_SCORE_RUNTIME.md)、[`自动交付契约`](docs/LEAGUE_TOTALS_RUNTIME.md)。旧基础链的分桶和画像仅供历史研究，见 [`历史市场总览`](docs/five_leagues_market_model_overview.md)。
>
> 详细内容见下文分节。

本指南面向当前 `europe_leagues/` 正式应用目录，默认以 CLI-first 方式执行。

当前模型资格、代码验证与最新产物统一见 [当前状态](docs/PROJECT_STATE_CURRENT.md)。
下文带具体日期/期号的命令是语法示例，执行时替换为目标未开球比赛；历史报告不能作为实时刷新。

2026-11-07：候选决策已增加逐层增量/保护恢复审计与可选赛前上下文观察，
并以决策v2绑定输入；阵容/跨赛事证据缺失时保留缺失，暂不增加概率权重。
使用范围、旧版本兼容及真实赛前去水对照见
[决策与冻结说明](docs/DECISION_FREEZE_SELECTION.md)。

定时运维与2026-10-18更新见 [调度现状](docs/SCHEDULER_CURRENT.md)：
nightly 周末18:00/工作日20:00，截止下一次北京时间06:00，全局按开球时间预测；
临场每10分钟检查赛前50–60分钟窗口。每次执行/重试前检查未开赛，
强制刷新三盘，显式使用本机 `local-chrome`，单次超时360秒。

## 先记住两条原则

- `prediction_system.py` 是兼容 / 发现入口
- `app/cli.py` 是真实命令实现与 JSON 输出入口

因此，日常执行、自动化接入和文档口径都应优先围绕正式 CLI，而不是默认直接 import 底层 Python 类。

## 当前标准工作流

1. 用 `collect-data` 获取赛程、`match_id` 与上下文
2. 用 `predict-match` 执行预测（足彩 14 场用 `predict-fourteen-issue`）
3. 检查真实盘口与 RAG 相关输出
4. 检查 `market_quality_gate`，再按比赛类型执行完整写回或 `archive_only`
5. 赛后使用 `save-result` / `auto-sync-results` / `result-sync-daemon` 回填
6. 需要批次复盘时使用 `sync-pending-results-review`
7. 需要显式重建时再执行 `accuracy --refresh`

默认日常流程到这里为止。`apply-reanalysis` 属于高级维护流，用来把当前模型 replay 的选定结果显式提升为正式记录，不是每次赛后都要自动执行的标准步骤。

## 比赛类型与写回边界（二元）

写回边界已收敛为二元：**SoT-backed 正式联赛完整写回；其余赛事走 `archive_only`。**

### SoT-backed（唯一允许写回）

以下且仅以下 competition 允许写回 teams md / `MEMORY.md` 滚动记忆 / RAG / 赛果同步登记：

- `premier_league`
- `la_liga`
- `serie_a`
- `bundesliga`
- `ligue_1`
- `world_cup`

写回位置：

- 五大联赛：`<league>/teams_{season}.md`（当前默认 `teams_2026-27.md`，可由 `SEASON` 覆盖）
- 世界杯：`world_cup/teams_2026.md`

判定逻辑见 `app/cli.py` 的 `SOT_BACKED_LEAGUE_CODES` 与 `is_sot_backed_league()`。

### 其余一切赛事（仅归档同步，不写 MEMORY/RAG/teams md）

杯赛、欧战（`europa_league` / `champions_league` / `conference_league`）、友谊赛（`friendly`）以及任何非上述六个联赛的 competition：`predict-match` 走 `archive_only` 路径（`persist=True, archive_only=True`），**只归档预测 + 登记赛果同步 + 刷新准确率/仪表盘，不写 teams md、不写 `MEMORY.md`、不进 RAG**。结果标 `persisted.archive_only=True`、`memory_updated=False`、`archived=True`，无需手动 `--no-write`。直接跑 `okooo_save_snapshot.py` 快照脚本本就不写 `MEMORY.md`。

> 世界杯属于 SoT-backed 正式联赛：`predict-match` 会写回 `world_cup/teams_2026.md` + 滚动记忆 + 赛果同步登记。

## 推荐命令

### 1. 环境检查

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py setup-openclaw --json
python3 prediction_system.py health-check --json
python3 prediction_system.py list-leagues --json
```

### 2. 采集赛程与 MatchID

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py collect-data --league premier_league --date 2026-05-24 --json
```

身份字段说明：

- `external_match_id`：澳客真实比赛 ID，只接受纯数字
- `internal_match_id`：项目内部比赛键，形如 `league_YYYYMMDD_主队_客队`
- `teams_match_id`：SoT 行身份，通常与 canonical 内部比赛键一致
- 访问澳客赔率页或直接抓快照时，必须传纯数字 `external_match_id`
- 正式链的主动访问入口统一通过 `runtime.match_ids.build_okooo_match_url()` 构造 URL，不再允许把内部 `match_id` / `teams_match_id` 直接拼到 `MatchID=...`

### 3. 单场预测

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py predict-match --league premier_league --home-team 伯恩利 --away-team 狼队 --date 2026-05-24 --time 23:00 --json
```

### 4. 足彩 14 场预测

```bash
cd /Users/bytedance/trae_projects/europe_leagues
../.venv/bin/python3 -B app/cli.py predict-fourteen-issue --issue 26159 --issue-source sfc --json
```

`predict-fourteen-issue` 的逐场调用固定 `persist=False`，不会写teams、MEMORY、RAG或单场archive。
普通分支追加累计Markdown，通过 `ctzc14:start:<issue>` / `ctzc14:end:<issue>` 定位本期。
最新预测固定使用 `--issue-source sfc` 并刷新全部三盘，不改走联赛公告导航。

用户已授权的本期盘口试运行示例：

```bash
../.venv/bin/python3 -B app/cli.py predict-fourteen-issue \
  --issue 26159 --issue-source sfc --issue-market-trial \
  --issue-output /Users/bytedance/trae_projects/fourteen_26159_prediction.md --json
```

试运行保存本期Markdown/JSON与独立冻结证据，标记 `production_qualified=false`。
默认无窗口且整期重抓；`--issue-trial-resume` 只用于断点恢复，保留原时点，不能作为完整最新刷新交付。
发送已有完整新批次前须source凭据，并复核14个固定成员、三盘散列、冻结结论、
页面时效和网络发送前开球余量；实际UTF-8请求限20KB。具体流程见
[14场试运行](docs/FOURTEEN_MARKET_TRIAL.md)与[采集交付审计](docs/OKOOO_SOURCE_ADAPTER.md)。
最新26159结果及旧批次导航见 [14场目录](fourteen_matches/README.md)。

### 5. Harness 审计链路

`harness-run` 现在和正式 `predict-match` / `save-result` 共享同一套关键语义：
- `match_prediction` 会复用正式单场预测的 league 规范化、SoT/`archive_only` 写回边界、friendlies/reference-only 处理；
- `result_recording` 会复用正式 `save-result` 的核心写回能力，支持 `--force` 与可选 `--refresh`；
- `--json` 下外层 `success` 会正确反映 pipeline 成败。
- 业务返回 `prediction_blocked` 或失败时停止后续依赖阶段；可选观测故障隔离不改变业务闸门。

因此，**默认正式入口仍是 `predict-match` / `save-result`**；`harness-run` 更适合在你需要阶段化审计、查看 stage artifacts、排查哪一阶段失败时使用。

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py harness-list --json
python3 prediction_system.py harness-run --pipeline match_prediction --league premier_league --home-team 伯恩利 --away-team 狼队 --date 2026-05-24 --time 23:00 --json
python3 prediction_system.py harness-run --pipeline result_recording --match-id premier_league_20260511_曼联_切尔西 --home-score 2 --away-score 1 --force --refresh --json
```

### 6. 结果同步

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py pending-results --days-back 30 --json
python3 prediction_system.py auto-sync-results --json
python3 prediction_system.py save-result --match-id premier_league_20260511_曼联_切尔西 --home-score 2 --away-score 1 --json
python3 prediction_system.py result-sync-daemon --json
```

### 7. 复盘与重建

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py sync-pending-results-review --days-back 30 --limit 20 --review-sample-limit 8 --json
python3 prediction_system.py accuracy --refresh --json
python3 prediction_system.py build-season-master-review --season 2026-27 --recent-days 7 --days-back 30 --limit 50 --rag-limit 300 --json
```

### 7.1 高级维护流：Replay / Reanalysis Apply

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py apply-reanalysis --league la_liga --dry-run --json
python3 prediction_system.py apply-reanalysis --league bundesliga --only-improved --json
python3 prediction_system.py apply-reanalysis --league ligue_1 --only-improved --refresh-accuracy --json
```

推荐顺序：

1. 先准备或重建 `reanalysis_results_<league>.json`
2. 用 `--dry-run` 预览候选场次
3. 需要保守 apply 时加 `--only-improved`
4. 确认后执行正式 apply
5. 需要同步官方统计时再加 `--refresh-accuracy`

这条链路是受控维护动作，不应和默认赛后自动闭环混为一谈。

### 8. RAG 与仓库维护

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py rag-rebuild --json
python3 prediction_system.py rag-diagnose --json
python3 prediction_system.py sync-memory-rag --json
python3 prediction_system.py purge-nonreal-data --json
python3 prediction_system.py refresh-repo-docs --skip-skill-docs --json
```

`refresh-repo-docs` 是赛季复盘聚合维护，会重建季报；它不自动同步全部入口说明或源码索引。
文件结构维护使用 `scripts/check_source_layout.py --update` 后再执行只读检查，
无需为修改文档运行赛果同步或重建RAG。

## 预测输出重点检查项

执行预测后，优先检查这些字段：
当前五联赛候选先检查`candidate_trial_refs`、`candidate_score_projection.global_top3`、
`over_under.distributions`和`paired_odds_adjustment`；它们来自同一最终联合投影。
下列`top_scores`及实时扩展字段属于基础正式链，缺失时不能据此改用旧排序。

- `final_probabilities`
- `top_scores`（文本输出中会在「主胜/平局/客胜」后罗列为 `比分参考 (Top N)`，带各比分置信度）
- `over_under.line`
- `over_under.line_source`
- `over_under.market.final`
- `realtime.okooo`
- `retrieved_memory_explanation`
- `realtime.context_applied.live_outcome_adjustment.historical_market_alignment`
- `retrieved_memory.summary.live_market_followup`
- `live_betting_advice`
- `runtime_profile`
- `market_quality_gate`
- `blocked_shadow_prediction`（仅阻断时存在，不是正式结论）

## 澳客访问与快照口径

当前正式链路关于 `m.okooo.com` 的访问口径已经固定为：

- 默认 `okooo-driver`：`local-chrome`
- 默认请求特征：`iPhone Safari UA + Referer: https://m.okooo.com/`
- 默认 no-cache 头与 cache-bust 参数
- 公共设备池：`okooo_mobile_access.py` 统一维护，当前为 `500` 组 `iPhone Safari` profile，分布在多个 iPhone device pool 上
- 联赛页定位已支持自动翻月、按日期分组抽取整天赛程、同日多场下按主客队精确锁定目标比赛
- 盘口抓取统一走单会话 hub 真实导航：暖首页 → 落地 hub 页 `history.php` → 点 `亚指`/`欧指` 整页跳转 → 页内点 `大小球`/`凯利` tab，一次会话拿回四盘；已移除所有深链回退路径
- 各盘口落地页（由 hub 内点击导航到达，不直接深链）：
  - hub 入口：`https://m.okooo.com/match/history.php?MatchID=<external_match_id>`
  - 欧赔 / 凯利：`https://m.okooo.com/match/odds.php?MatchID=<external_match_id>`
  - 亚值 / 大小球：`https://m.okooo.com/match/handicap.php?MatchID=<external_match_id>`（大小球为页内 tab）
  - `overunder.php` / `daxiao.php` 是空页面，不作为来源
- 当前阻断识别除了 `403/405` 文字页，也覆盖 `请进行验证 / 滑动到最右边 / 拖动滑块 / 验证码` 及 `verify iframe / 大图验证`（验证特征图 ≥200px）等图形验证页特征
- 强阻断判定 `_page_blocked_now` 带「赔率数字逃生阀」：页面已渲染出 ≥6 个 `x.xx` 赔率数字时一律判为正常页、绝不判墙（真实滑块/验证墙不会渲染完整赔率表）。曾因一条过宽的 `canvas + slider/verify` 弱规则把正常 `odds.php` 误判成墙、导致欧赔/凯利长期拿不到数据，该弱规则已删除
- 凯利按公司保留初终主/平/客指数及返还率，核对原始列映射；舍入相等本身不是异常，不用返还率填充指数
- 命中验证页后，当前入口路径会快速返回 `verification_required` 并停止本路径重试；同时会打开基于 `match_id + market_family` 的 TTL breaker，并在市场页访问前执行最小间隔节流，避免持续撞验证页
- hub整页跳转和解析后复查阻断。正式预测遇访问验证停止并报告；14场试运行关闭旧odds-only换池恢复，已取得的部分盘口仅作审计。采集器旧恢复选项不构成绕过验证的授权

如果本机默认浏览器或裸 `curl` 访问 `odds.php` 返回 `403/405`，不代表正式链不可用；优先确认是否绕过了公共访问策略。

当前 okooo 相关自动化测试命令：

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 -m unittest test_okooo_save_snapshot test_okooo_mobile_access test_okooo_fetch_daily_schedule test_okooo_browser
```

如需显式运行 Playwright 烟雾测试：

```bash
cd /Users/bytedance/trae_projects/europe_leagues
OKOOO_BROWSER_E2E=1 python3 -m unittest test_okooo_browser
```

## 大小球当前规则

真实大小球盘口优先来自澳客 `handicap.php` 页面内的 `大小球` tab。

正常情况下：

- 抓到真实盘口时，`line_source` 应接近 `snapshot_final` 或等价真实来源
- 若未抓到真实盘口，应明确落为 `missing_real_line` 或等价缺失状态
- 不应把 `default_2.5` 当成正式结论输出给用户

## 欧赔当前规则

当前欧赔链路已升级为“多公司共识优先”：

- 优先解析多家公司的欧赔明细并生成 `multi_company_consensus`
- `99家平均` 只作为 fallback，不再是默认优先结果
- 凯利逐公司保留初终三项指数及返还率，按原始单元格验证列映射；
  两位小数舍入相等不自动判错，不能用返还率填充指数。定义见 [水位契约](docs/WATER_DATA_CONTRACT.md)
- 预测输出里应优先检查：
  - `market_snapshot.欧赔.company_mode`
  - `market_snapshot.欧赔.companies`
  - `market_snapshot.欧赔.initial`
  - `market_snapshot.欧赔.final`

已验证样例 `la_liga / 埃尔切 vs 赫塔费 / MatchID=1302914` 可稳定拿到：

- 欧赔多公司共识
- 亚值真实盘口
- 大小球真实盘口与水位
- 凯利初赔 / 即赔

另一个已验证样例：

- `premier_league / 伯恩利 vs 狼队 / 2026-05-24 / MatchID=1296105`
- 已确认真实盘口回流后，预测结论可从原始偏 `客胜` 修正为偏 `平局`

## 持久化与赛果闭环

预测 side effects 由 `domain/persistence.py` 统一编排，通常会联动：

- SoT 完整写回，或非 SoT 的 `archive_only` 归档
- `MEMORY.md` 更新
- prediction archive 更新
- result sync registry 登记
- RAG 样本 / 索引同步

赛果同步由以下正式入口负责：

- `save-result`
- `auto-sync-results`
- `result-sync-daemon`
- `sync-pending-results-review`

结果命中后，`runtime/result_sync.py` 与 `result_manager.py` 会继续推动：

- SoT 比分与备注更新
- `MEMORY.md` 状态迁移
- `prediction_archive.json` 实际赛果字段补齐
- 准确率刷新
- RAG / 记忆样本 / review-learning 相关衍生更新

对于 replay apply 维护流，`apply-reanalysis` 会把选中的 replay 预测显式写回正式统计数据源；对 SoT-backed 联赛，这一步会同时更新 prediction archive 与当前 `<league>/teams_{season}.md` 备注中的预测片段。这里更新的是预测备注，不会去篡改比分列或正式赛果列。

## 官方准确率与 replay 准确率

`accuracy` 默认读取 `runtime/latest_accuracy_source.json` 指定的最新完整 CLI 复算，
校验代码、输入和原始证据；缺少指针、待完成或指纹失配时阻断。
历史混合版本统计须显式使用 `accuracy --historical`。
赛后重抓统计标为 `postmatch_refetch_research`，不能代替赛前实战认证。
`reanalysis_report` 和 `apply-reanalysis` 不会切换这个最新统计入口。

## 什么时候需要底层 Python 调试

默认不要直接从文档主路径走 `EnhancedPredictor()` 或 `UpsetAnalyzer()`。

只有在下列场景，才建议临时走底层 Python 调试：

- CLI 输出与内部结构不一致，需要检查原始对象
- 某个领域服务行为异常，需要单点验证
- 要调试尚未暴露成 CLI 参数的内部能力

即便如此，也应把 CLI 结果作为正式行为标准，把底层 import 视为开发排查手段，而不是默认工作流。

## 常见误区

### 1. 把 `prediction_system.py` 当成主逻辑

错误。它只是兼容入口；真实实现仍在 `app/cli.py`。

### 2. 把 `accuracy --refresh` 当成唯一日常结果闭环

错误。正常赛果命中后，系统会自动同步多种衍生产物；`accuracy --refresh` 更像显式重建入口。

### 3. 把欧战当成五大联赛 SoT 写回

错误。欧战 / 杯赛默认走 `archive_only` 路径（仅归档 + 赛果同步 + 准确率），不写五大联赛 `teams_{season}.md`、不写 `MEMORY.md`、不进 RAG。

### 4. 直接改旧模板目录当正式输出

错误。`analysis/predictions/`、`analysis/results/` 等历史目录不再是正式主流程输出。

### 5. 把 replay 准确率当成官方准确率

错误。`accuracy` 里的 `reanalysis_report` 只是当前模型 replay 口径，不等同于正式历史统计；正式统计仍以 `overall` / `by_league` 为准。

### 6. 认为有了 `reanalysis_results*.json` 就已经完成正式更新

错误。replay 文件本身只是一份比较/诊断产物；只有显式执行 `apply-reanalysis`，选中的 replay 结果才会写回正式数据源。

## 相关文件

优先参考：

- `README.md`
- `ODDS_FETCH_GUIDE.md`
- `docs/INDEX.md`
- `docs/PREDICTION_FLOW_CURRENT.md`
- `docs/five_leagues_market_model_overview.md`
- `docs/premier_league_market_model.md`
- `docs/la_liga_market_model.md`
- `docs/bundesliga_market_model.md`
- `docs/ligue_1_market_model.md`
- `docs/serie_a_fullseason_market_model.md`
- `docs/PRD_足球预测系统_2026.md`
- `docs/upset_warning_guide.md`

如文档与代码冲突，以这些实现为准：

- `app/cli.py`
- `domain/persistence.py`
- `runtime/result_sync.py`
- `result_manager.py`
