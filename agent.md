---
project_name: "Football Prediction Agent"
version: "1.4.0"
author: "LorenJun"
email: "jl.07221@qq.com"
created_date: "2026-04-18"
last_updated_date: "2026-11-05"
---

# 足球比赛预测分析Agent

当前文件、源码入口、模型资格、最新14场报告与飞书接受回执统一见
[项目当前状态](europe_leagues/docs/PROJECT_STATE_CURRENT.md)；
候选交付READY与生产资格分别显示，旧批次保留原采集时点。

盘口水位统一使用 [水位数据契约](europe_leagues/docs/WATER_DATA_CONTRACT.md)；
原始格式、公司面板、变水方向、风险阈值与历史兼容边界均以该页及对应代码为准。

当前定时预测、独立浏览器、正式/影子模型边界和更新验收统一见
[调度现状](europe_leagues/docs/SCHEDULER_CURRENT.md)。
nightly/prematch 复用最新正式 `predict-match`；nightly 全局按开球时间执行，
每次执行与重试前复查未开赛，单次超时360秒；候选回放策略不自动转正。

> 当前正式流程  
> 1. `prediction_system.py` 是发现入口，真实命令实现位于 `europe_leagues/app/cli.py`  
> 2. `prediction_system.py collect-data` 或赛程抓取定位 `match_id`  
> 3. `prediction_system.py predict-match` 执行增强预测（足彩 14 场用 `predict-fourteen-issue`）。世界杯淘汰赛会在 `InferencePipelineService.run` 前自动注入 `world_cup_reference`（90 分钟/加时/点球晋级规则、小组赛状态、首发/常规阵容、单场淘汰战意）  
> 4. 正式结论必须通过欧赔终盘、亚值终盘、大小球终盘三盘质量门；缺失即阻断且禁止持久化
> 5. 单场SoT联赛完整写回，非SoT走 `archive_only`；14场逐场 `persist=False`，普通分支写累计Markdown，授权盘口试运行写本期Markdown/JSON及冻结证据
> 6. 赛后优先用 `prediction_system.py save-result`、`auto-sync-results`、`result-sync-daemon` 或 `sync-pending-results-review` 回填
> 7. 结果闭环统一刷新历史派生统计 / MEMORY / RAG / review-learning；`accuracy --json` 默认展示通过指纹核验的最新代码复算。`accuracy --historical --refresh --json` 显式重建混合版本历史统计。
> 可审计编排入口：`prediction_system.py harness-run --pipeline ... --json`  
> 关键检查项：`over_under.line`、`line_source`、`over_under.market.final`、`analysis_context.world_cup_reference`、`realtime.context_applied.world_cup_reference`

## 项目概述

本项目是一个以欧洲联赛为核心的足球预测系统，当前已完成“赛程/MatchID -> 实时赔率快照 -> `app/cli.py` -> `DomainPredictor` / `EnhancedPredictor` -> teams 写回/准确率统计”的主流程收敛，并支持可选的 Sofascore 球队状态增强（team_context）与 Harness 编排入口。

### 当前核心功能

- 多联赛比赛分析与预测
- 实时欧赔、亚值、凯利抓取
- 从 `亚值` 页面内 `大小球` tab 抓取真实盘口线与水位
- 可选：SofaScore 近况增强（阵型/控球/上一场首发/球员评分趋势）注入 `analysis_context['team_context']`
- 多模型融合、Dixon-Coles、动态调权、临场修正
- 世界杯淘汰赛参考上下文：自动把 90 分钟常规时间胜负、加时/点球、无客场进球规则、小组赛状态、首发/预计首发/常规阵容、阵容身价与伤停、战术节奏和战意压力送入 `analysis_context`，再进入正式预测推理
- EWMA 近况自动回填、缺失大小球自动补抓
- 正式预测通过欧赔、亚值、大小球三盘终盘质量门后，按比赛类型写回
- 赛果回填与准确率统计（胜负 / 比分 / 大小球）
- Harness pipeline：`match_prediction` / `result_recording`

## 当前架构

```text
trae_projects/
├── agent.md
├── agents/
│   ├── data_collector_agent.md
│   ├── football_actuary_persona.md
│   ├── match_analyzer_agent.md
│   ├── odds_analyzer_agent.md
│   └── result_tracker_agent.md
├── .trae/skills/
│   ├── football-match-analysis/
│   ├── football-prediction-live-update/
│   ├── okooo-match-finder/
│   ├── browser-use/
│   ├── chrome-mcp/
│   └── playwright-cli/
└── europe_leagues/
    ├── app/cli.py
    ├── harness/
    │   ├── core.py
    │   └── football.py
    ├── domain/
    │   ├── predictor.py
    │   ├── features.py
    │   ├── odds.py
    │   ├── intelligence.py
    │   ├── upset.py
    │   ├── live.py
    │   ├── inference.py
    │   ├── postprocess.py
    │   ├── persistence.py
    │   ├── reporting.py
    │   ├── writeback.py
    │   └── team_strength.py
    ├── collectors/
    ├── models/
    ├── storage/
    ├── runtime/
    ├── prediction_system.py
    ├── enhanced_prediction_workflow.py
    ├── result_manager.py
    ├── <league>/teams_2026-27.md
    └── .okooo-scraper/
```

当前含义：

- `prediction_system.py` 仅作为兼容入口，实际命令实现已迁移到 `app/cli.py`
- `DomainPredictor` 是接口层与预测核心之间的稳定外壳
- `EnhancedPredictor` 仍保留主流程编排职责，但大部分子能力已拆到 `domain/`、`collectors/`、`storage/`、`runtime/`
- 世界杯 `predict-match` 在核心推理前会由 `EnhancedPredictor._inject_world_cup_reference_context` 生成 `analysis_context['world_cup_reference']`，并把 `home_form`/`away_form`、淘汰赛 `home_motivation`/`away_motivation=90`、`single_elimination=True` 注入模型输入；输出同步暴露 `world_cup_reference_context` 供网页、RAG 与审计复用
- `agents/*.md` 与 `agent_runtime_registry.py` 共同决定运行时输出中的 `runtime_profile`

## 事实写回与归档边界

正式写回遵守二元边界：

- SoT 联赛（五大联赛 + 世界杯）完整写回：`europe_leagues/<league>/teams_2026-27.md`（世界杯 `teams_2026.md`）+ 项目根 `MEMORY.md` 滚动记忆 + RAG + 归档
- 非 SoT 赛事（欧战/杯赛/友谊赛等）走 `archive_only`：仅归档预测 + 登记赛果同步，不写 `MEMORY.md`/RAG/teams md
- 运行时归档与索引：`europe_leagues/.okooo-scraper/runtime/*.json`

运行时抓取与缓存目录：

- `europe_leagues/.okooo-scraper/snapshots/`
- `europe_leagues/.okooo-scraper/schedules/`
- `europe_leagues/.okooo-scraper/runtime/`

## 统一职业身份

当前项目所有 Agent、主流程与复盘链路，统一采用：

- [专业纬度足彩数据精算师](./agents/football_actuary_persona.md)

作为上位职业身份约束。

其核心含义是：

- 不只看基本面
- 不只看盘口
- 不只跑模型
- 不只统计结果

而是同时从以下专业纬度工作：

1. 足球业务分析
2. 赔率与盘口交易分析
3. 概率建模
4. 统计验证与模型评估
5. 风险控制与资金管理
6. 数据工程、流程自动化与策略迭代

统一要求：

- 输出中区分 `模型结论`、`盘口结论`、`综合结论`
- 明确样本边界、降级情况与风险提示
- 正式流程服从 `prediction_system.py` -> `app/cli.py` -> `DomainPredictor` / `EnhancedPredictor`
- 预测持久化由 `PredictionPersistenceService` 统一编排，`ResultManager` 负责 archive / result / accuracy 底座能力
- 正式写回遵守 SoT 联赛完整写回 + 非 SoT `archive_only` 的二元边界

## Agent 分工

### 数据采集Agent

负责：

- 获取赛程
- 定位 `match_id`
- 刷新实时快照
- 维护球队简称映射
- 为批量结果回填准备当天已结束比赛

当前要求：

- 优先使用 `okooo_fetch_daily_schedule.py`
- 自动化场景优先使用 `prediction_system.py collect-data`
- 已知 `match_id` 时直接抓快照
- 大小球优先走 `handicap.php` 页面内 `大小球` tab
- 在精算师职业画像中，主要承担“第 6 维数据工程、流程自动化与策略迭代中的输入准备与质量控制”职责

### 比赛分析Agent

负责：

- 基本面、战术、伤停、战意、历史交锋
- 结合赔率上下文解释比分与节奏

当前要求：

- 若真实大小球线已存在，不再沿用固定 `2.5` 解释比赛节奏
- 可结合 `analysis_context['team_context']`、EWMA form 与 `match_intelligence`
- 在精算师职业画像中，主要承担“第 1 维足球业务分析 + 第 5 维风险控制支持中的比赛脚本解释”职责

### 赔率分析Agent

负责：

- 欧赔、亚值、凯利、大小球、水位
- 庄家心理、盘口错配、冷热识别

当前要求：

- 最终报告里要明确输出真实大小球盘口线与大/小水位
- 重点检查 `over_under.line_source` 与 `over_under.market.final`
- 在精算师职业画像中，主要承担“第 2 维赔率与盘口交易分析 + 第 5 维风险控制支持中的盘口风险识别”职责

### 结果追踪Agent

负责：

- 赛果回填
- 准确率统计
- 历史学习数据更新

当前要求：

- 五大联赛以 `teams_2026-27.md` 为 SoT；欧战/杯赛走 `archive_only`，仅归档与登记赛果同步
- 批量结果闭环优先使用 `auto-sync-results` 与 `sync-pending-results-review`
- 统计胜负、比分、大小球准确率
- 在精算师职业画像中，主要承担“第 4 维统计验证与模型评估 + 第 6 维策略迭代支持”职责

## 技能说明

当前项目在 `.trae/skills/` 目录下维护多项技能，按功能分类如下：

### 足球预测核心技能

#### `football-match-analysis`

足球比赛预测分析主技能，执行完整预测流程：

- 优先走 `prediction_system.py predict-match`
- 由 `app/cli.py` -> `DomainPredictor` -> `EnhancedPredictor` 调度真实主链
- 自动拉实时快照、预测前注水并处理大小球补抓
- 使用真实大小球盘口线
- 支持赛程自动翻月、日期分组匹配与严格身份校验后的盘口回流
- 输出终版结论、必要诊断字段和 `runtime_profile`

触发关键词：比赛预测、单场分析、predict-match、football-match-analysis

#### `football-prediction-live-update`

临场数据更新与滚动记忆管理技能：

- 获取临场数据（首发阵容、伤停更新、赔率变化）
- 通过 `collect-data -> 可选快照刷新 -> predict-match` 生成临场更新结论
- 对比原预测与新预测，避免重复堆叠旧结论
- 必须包含“调整说明”，解释是方向改变、置信度改变还是比分排序改变
- SoT 联赛（五大联赛 + 世界杯）完整写回 `teams_2026-27.md` + MEMORY + RAG + 归档；非 SoT 赛事走 `archive_only`，仅归档 + 赛果同步

标准格式：
```markdown
【临场更新】预测: 平局 (41.0%) | 比分: 1-1 > 0-0 | 大小球: 小 2.75 | 盘口倾向: 狼队方向但三盘口背离
◦ 临场分析依据:
  - 首发阵容: [...]
  - 伤停更新: ...
  - 赔率变化: 欧赔与亚值偏客队，但大小球与凯利抬升平局容错
  - 调整说明: 原预测偏客胜 -> 临场修正为平局优先，原因是真实盘口回流后出现三盘口背离
```

推荐执行路径：
```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py collect-data --league premier_league --date 2026-05-24 --json
python3 prediction_system.py predict-match --league premier_league --home-team 伯恩利 --away-team 狼队 --date 2026-05-24 --time 23:00 --json
```

触发关键词：临场更新、首发阵容、赔率变化、live-update

#### `okooo-match-finder`

澳客比赛定位与快照技能：

- 从 `热门赛事` 或联赛赛程页定位目标比赛
- 解决球队简称、日期歧义、时间歧义
- 获取 `match_id`
- 为后续实时快照抓取、批量采集与预测流程提供稳定输入
- 已支持自动翻月、按当天分组抽取比赛、精确锁定目标行与快照身份校验

推荐命令：
```bash
# 正式入口优先
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py collect-data --league premier_league --date 2026-05-24 --json

# 需要显式赛程 / 快照调试时再用 support 脚本
# 抓某天联赛赛程
python3 europe_leagues/okooo_fetch_daily_schedule.py --league 英超 --date 2026-05-24

# 用 MatchID 直接抓快照
python3 europe_leagues/okooo_save_snapshot.py \
  --driver local-chrome --league 英超 --team1 伯恩利 --team2 狼队 \
  --date 2026-05-24 --time 23:00 --match-id 1296105 --overwrite
```

触发关键词：澳客、okooo、match-finder、match_id、赛程抓取

#### `sync-pending-results-review`

赛果回填与复盘总结技能：

- 查找待回填状态的预测样本
- 自动或手工补录真实赛果
- 同步更新 `MEMORY.md` 与五大联赛 `teams_2026-27.md`
- 刷新准确率统计与 `prediction_review_learning.json`
- 生成批次复盘总结

一键执行命令：
```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py sync-pending-results-review \
  --days-back 30 --limit 20 --review-sample-limit 8 --json
```

触发关键词：同步比赛结果、复盘预测、sync-pending-results、赛果回填

#### `five-leagues-season-review-rag`

五大联赛赛季复盘与 RAG 记忆技能：

- 聚合已完赛数据到统一 Markdown 文档
- 按联赛拆分复盘
- 错因标签回写 RAG
- 生成三层校准规则复盘、未命中原因分解、自动整改建议

一键执行命令：
```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py build-season-master-review \
  --season 2026-27 --recent-days 7 --days-back 30 --limit 50 --rag-limit 300 --json
```

触发关键词：赛季复盘、rag-review、五大联赛复盘、build-season-master-review

#### `update-five-leagues-schedules`

五大联赛赛程更新技能：

- 用 500 轮次接口更新 `teams_2026-27.md` 赛程段落
- 防误导规则：只有已结束比赛才写真实比分
- 支持数据净化（清理非真实赛程数据）

一键执行：
```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 update_five_leagues_schedule_times.py
```

触发关键词：更新赛程、schedules、赛程刷新、purge-nonreal-data

#### `update-five-leagues-players`

五大联赛球员数据更新技能：

- 英超：官网名单 → 中文名 → FPL 统计 → Understat xG/xA/热区
- 其他四联赛：Understat 统计 → Wikidata 中文名/号码 → Sofascore 补齐阵容
- 输出完整性审计报告

执行流程（9 步）：
```bash
# 1) 英超生成官方名单 CSV
python3 generate_premier_league_players_csv.py

# 2) 英超补中文名
python3 fill_premier_league_player_name_cn.py

# 3) 英超导入 players
python3 import_players_from_csv.py --csv premier_league_players_2026.csv --league premier_league

# 4) 英超补统计/伤病/热区
python3 enrich_premier_league_players_from_live_stats.py

# 5-8) 其他四联赛处理
python3 sync_other_leagues_players_from_understat.py
python3 fill_other_leagues_player_name_cn_from_wikidata.py
python3 supplement_rosters_and_numbers_from_sofascore.py
python3 fill_other_leagues_player_name_cn_from_wikidata.py

# 9) 完整性审计
python3 audit_players_completeness.py
```

触发关键词：更新球员、players、球员数据、阵容更新

### 浏览器自动化技能

#### `agent-browser`

Vercel 出品的浏览器自动化 CLI，AI Agent 首选工具：

- Rust 原生实现，高性能
- 智能元素定位（基于引用 refs）
- 丰富的命令集：点击、填写、滚动、截图
- 会话管理、认证管理、安全特性
- 可视化仪表板

基本用法：
```bash
agent-browser open https://example.com
agent-browser snapshot -i  # 获取带引用的可访问性树
agent-browser click @e1    # 使用引用点击
agent-browser fill @e2 "text"
agent-browser screenshot result.png
```

触发关键词：agent-browser、浏览器自动化、网页抓取、无头浏览器

#### `playwright-cli`

微软出品的浏览器自动化和测试工具：

- 跨浏览器支持（Chromium、Firefox、WebKit）
- 自动等待机制
- 强大的定位器系统
- 测试隔离与并行执行
- 追踪功能（截图、视频）

基本用法：
```bash
playwright-cli open https://example.com --headed
playwright-cli fill "input[name='email']" "test@example.com"
playwright-cli click "button:has-text('Submit')"
playwright-cli screenshot
```

触发关键词：playwright、浏览器测试、端到端测试、自动化测试

#### `browser-use`

AI 驱动的浏览器自动化工具（2.0 版本）：

- 专为 AI Agent 设计
- 成本减半（2.0 版本）
- 云端浏览器基础设施
- 内置代理轮换和验证码解决
- 1000+ 集成（Gmail、Slack、Notion 等）

Python 用法：
```python
from browser_use import Agent, Browser, ChatBrowserUse

browser = Browser()
agent = Agent(
    task="Find the number of stars of the browser-use repo",
    llm=ChatBrowserUse(),
    browser=browser,
)
await agent.run()
```

触发关键词：browser-use、AI 浏览器、云端浏览器、表单填充

#### `chrome-mcp`

Chrome DevTools MCP Server：

- 完整的 Chrome DevTools 能力
- 基于 CDP 协议的稳定自动化
- 深度调试、性能分析
- 远程调试支持

用法：
```bash
# 启动 Chrome 远程调试
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --remote-debugging-port=9222

# 访问调试页面
open http://localhost:9222
```

触发关键词：chrome-mcp、Chrome 调试、DevTools、CDP、性能分析

### 平台集成技能

#### `feishu-cli`

飞书开放平台命令行工具：

- Markdown ↔ 飞书文档双向无损转换
- 文档管理：创建、编辑、删除、导出
- 知识库管理
- 消息发送（群聊/私聊）
- 权限管理
- 表格操作

基本用法：
```bash
# 创建文档
feishu doc create --title "文档标题" --content "内容"

# 上传 Markdown
feishu doc upload --file README.md --title "README"

# 发送消息
feishu msg send --chat-id "oc_1234567890" --content "Hello"
```

触发关键词：飞书、feishu、lark、文档同步、消息发送

---

**技能使用原则**：

1. 当对话中出现触发关键词时，Agent 会自动加载对应技能
2. 技能文件包含标准流程、格式规范与自动化脚本
3. 足球预测相关技能优先使用 `.trae/skills/` 目录下的版本
4. 详细规范见各技能的 `SKILL.md` 文件

## 当前标准流程

```text
Step 1: 确认联赛、对阵、日期、必要时比赛时间
Step 2: 抓赛程并获取 MatchID / kickoff_time
Step 3: 通过 `collect-data` 复用赛程与已有快照
Step 4: 刷新实时快照（欧赔/亚值/大小球/凯利）
Step 4.5: 自动补 EWMA form、缺失大小球，按需注入 `team_context`
Step 5: 校验欧赔、亚值、大小球终盘；缺失则阻断
Step 6: 通过 `prediction_system.py predict-match` 进入正式预测编排流程（足彩 14 场用 `predict-fourteen-issue`）
Step 7: 输出最终结论
Step 8: 单场按 SoT / archive_only 边界写回；14 场逐场不持久化
Step 9: 赛后回填真实比分，并由结果闭环自动刷新胜负/比分/大小球准确率、记忆样本、RAG 与 review-learning
```

## 推荐命令

### 抓赛程

```bash
cd /Users/bytedance/trae_projects
python3 europe_leagues/okooo_fetch_daily_schedule.py --league 英超 --date 2026-05-24
```

### 抓实时快照

```bash
cd /Users/bytedance/trae_projects
python3 europe_leagues/okooo_save_snapshot.py --driver local-chrome --league 英超 --team1 伯恩利 --team2 狼队 --date 2026-05-24 --time 23:00 --match-id 1296105 --overwrite
```

### 跑单场预测

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py predict-match --league premier_league --home-team 伯恩利 --away-team 狼队 --date 2026-05-24 --time 23:00 --json
```

### 足彩 14 场预测

```bash
cd /Users/bytedance/trae_projects/europe_leagues
../.venv/bin/python3 -B app/cli.py predict-fourteen-issue --issue 26159 --issue-source sfc --json
```

具体期号是命令示例，执行时替换为目标未开球期次。逐场固定 `persist=False`；
普通分支写累计Markdown。用户授权盘口试运行显式加 `--issue-market-trial` /
`--issue-output <本次报告.md>`，保存专项Markdown/JSON，不授予生产资格。
默认无窗口并重抓三盘；断点恢复不能冒称最新刷新。已有完整批次发送前source凭据，
复核固定14场和冻结内容、页面时效及开球余量，实际UTF-8请求限20KB。
最新结果见 [14场导航](europe_leagues/fourteen_matches/README.md)。

### Harness 入口

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py harness-run --pipeline match_prediction --league premier_league --date 2026-05-24 --home-team 伯恩利 --away-team 狼队 --time 23:00 --json
```

### 批量结果回填

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py auto-sync-results --limit 20 --json
python3 prediction_system.py sync-pending-results-review --days-back 30 --limit 20 --review-sample-limit 8 --json
```

## 结果验收标准

预测结果中应优先检查：

- `final_probabilities`
- `top_scores`
- `over_under.line`
- `over_under.line_source`
- `over_under.market.final`
- `realtime.okooo`

若 `line_source=snapshot_final`，说明真实大小球数据已成功进入预测流程。
