# 架构设计文档（ARCHITECTURE.md）

2026-10-29 最新状态见 [2.0 实施边界](V2_IMPLEMENTATION_STATUS.md)。
追加审计库、不可变证据、整包登记、Publisher/outbox 与持久 DAG 已逐步接入；
teams 事实源未切换。下文历史示意中的“终盘完整”只是基础门，正式发布还需
采集时点、联赛制品及终审资格。2026-10-31 已取消盘口合同及未来目标独立
补证门，见 [当前口径](ADMISSION_POLICY_CURRENT.md)。既有实验计数不代表当前版本验收。

2026-10-30 源码归属、API 模块启动、本机调度和外部技能入口已整理到
[SOURCE_LAYOUT](SOURCE_LAYOUT.md)。全量文件数与逐项角色以
[生成索引](SOURCE_INVENTORY.md)为准；它也登记未跟踪源码的职责，
不将“源码存在”或“测试通过”解释为生产准入。

结构续作已迁入七份研究实现，保留根兼容入口；球队情报、进球基线、模型融合
用显式阶段对象连接，基础存储时钟下沉到 `runtime/evidence_clock.py`。
独立源码与核心环境验收可重复通过 `scripts/audit_source_checkout.py` 执行。
后验调整、方向守护、概率校准及比分重排已抽为四个显式阶段，
共用 `OutcomeArbitrator`；复盘汇总下沉 `domain/recent_review.py`，
页面外壳与截图卡片归属 `presentation/prediction_html.py`。
领域层不再导入复盘或日报 CLI 脚本；十个辅助 mixin 的 82 个方法已迁入
`domain/inference_rules/`。主服务以显式函数绑定组合规则，各组 Protocol
声明状态与回调依赖；旧模块只保留直接导入兼容类，正式主链已解除多重继承。
真实双源特征与四阶段训练验收仍决定生产准入。

> ## 速读摘要（TL;DR）
> 即使读不全本文件，看完这段也能拿到系统骨架。
>
> - **系统本质**：一个数据驱动的足球预测应用（五大联赛 + 世界杯）。核心工作流是「采集真实盘口 → 多模型推理 → 结果落盘写回 SoT → 赛后回填 → 复盘学习 → 收敛护栏」的闭环。
> - **分层**：入口层 → 采集层 → 模型层 → 领域层（`domain/`）→ 引擎层（`EnhancedPredictor`）→ 闭环层（`harness/`）→ 通知层 → 数据/SoT 层。
> - **唯一事实源（SoT）**：各联赛 `<league>/teams_{season}.md`（6 列 Markdown 表）。所有比分、预测、赛果都以它为准；`result_manager.py` 是唯一读写它的库。
> - **硬约束**：欧赔终盘、亚值终盘、大小球终盘缺一不可；失败只保留影子审计，禁止正式结论与持久化（`prediction_blocked=True`）。
> - **闭环隔离**：`harness/` 的观测/护栏层异常绝不阻断 nightly 主预测，全程 try/except 隔离。
> - **入口真相**：`prediction_system.py` 只是兼容外壳，真实实现在 `app/cli.py`。文档滞后时以代码为准。
>
> 本文件是给人和 AI 共同阅读的架构地图。配套文档：[README.md](../README.md)（总览）、[docs/INDEX.md](INDEX.md)（导航路由）、[docs/loop_engineering_design.md](loop_engineering_design.md)（闭环详设）、[AGENTS.md](../AGENTS.md)（AI 引导）。

---

## 1. 设计目标与 AI-Friendly 原则

本项目的架构组织显式对齐「AI-Friendly 架构」方法论（参见 [docs/reference/tiktok_ai_friendly_architecture.md](reference/tiktok_ai_friendly_architecture.md)）：让一个 Coding Agent 在一次有限上下文的会话内，高效跑完「定位 → 加载 → 理解 → 修改 → 验证」闭环。五条原则在本仓库的落点：

| 原则 | 在本项目的体现 |
|---|---|
| **可定位 (Locatable)** | 分层目录（`domain/` 领域、`harness/` 闭环、`collectors/` 采集、`storage/` 持久化、`runtime/` 运行期、`config/` 配置）；[docs/INDEX.md](INDEX.md) 导航路由页；文件名语义化（如 `review_bias.py`、`world_cup_schedule_fetch.py`）。 |
| **可加载 (Loadable)** | 超大实现（`enhanced_prediction_workflow.py` / `domain/inference.py`）经 `domain/predictor.py` 薄外壳向接口层隐藏；`models/` 用 shim 转发把入口收窄。 |
| **可理解 (Comprehensible)** | 关键文件头都有「模块说明」注释；术语与写回边界写在 README / PRD / 本文件，而非仅存在于脑中；`domain/constants.py` 作为魔法数字单一事实源。 |
| **可隔离 (Isolatable)** | 领域策略下沉到 `domain/league_strategies/`（各联赛独立目录 + 基类钩子）；闭环护栏对静态配置只读、改动落 `.okooo-scraper/runtime/` 旁路文件，不污染源。 |
| **可验证 (Verifiable)** | 根 `test_*.py` 通过 unittest 发现；数量见全量源码索引，固定批次结果见 [P1 验证报告](../../p1_repair_2026-10-30.md)；资格门与每轮 `LoopReport` 独立核验。 |

---

## 2. 系统分层总览

```mermaid
flowchart TB
    subgraph 入口层["入口 / 接口层"]
        PS["prediction_system.py<br/>兼容·发现入口"]
        CLI["app/cli.py<br/>真实 CLI（FORMAL_COMMANDS）"]
        DP["domain/predictor.py<br/>DomainPredictor 稳定外壳"]
        PS --> CLI --> DP
    end

    subgraph 采集层["采集层 collectors/ + okooo_*.py"]
        OK["澳客 okooo<br/>盘口/凯利/亚盘/大小球/赛程"]
        US["Understat<br/>球队 xG/xGA"]
        SF["Sofascore<br/>战术/首发/球员状态"]
        DQ["懂球帝<br/>阵容"]
    end

    subgraph 引擎层["引擎层"]
        EP["enhanced_prediction_workflow.py<br/>EnhancedPredictor.predict_match()"]
    end

    subgraph 领域层["领域层 domain/"]
        INF["inference.py 核心推理链"]
        POST["postprocess.py 结果装配"]
        INTEL["intelligence.py 比赛情报"]
        RL["review_learning.py 复盘学习"]
        RB["review_bias.py 偏置+快照/回滚"]
        CONV["convergence.py 收敛平滑"]
        STRAT["league_strategies/ 联赛策略"]
    end

    subgraph 模型层["模型层"]
        ML["ml_prediction_models.py<br/>Poisson/DixonColes/Elo/Fusion..."]
    end

    subgraph 闭环层["闭环层 harness/"]
        LC["LoopController<br/>SYNC→REVIEW→GATE"]
        LR["LoopReport 可审计体检单"]
    end

    subgraph 数据层["数据 / SoT 层"]
        SOT["&lt;league&gt;/teams_{season}.md<br/>唯一事实源"]
        RM["result_manager.py<br/>ResultManager 读写"]
        STORE["storage/ + runtime/ + config/<br/>+ .okooo-scraper/runtime/"]
    end

    subgraph 通知层["通知层 feishu_*.py"]
        FS["飞书卡片 + 网页整页截图"]
    end

    DP --> EP
    采集层 --> EP
    EP --> INF --> POST
    INF --> ML
    EP --> RL --> RB --> CONV
    EP --> STRAT
    EP --> SOT
    RM --> SOT
    EP --> STORE
    EP --> FS
    LC --> RM
    LC --> RL
    LC --> LR
```

各层职责与关键文件见下表（路径均相对仓库根 `europe_leagues/`）：

| 分层 | 核心文件 | 职责 |
|---|---|---|
| **入口/接口层** | `prediction_system.py`（外壳）、`app/cli.py`（真实 CLI）、`domain/predictor.py`（`DomainPredictor` 外壳） | 命令解析与分发；对外统一入口 `predict-match / harness-run / save-result / accuracy` 等。 |
| **采集层** | `collectors/{sporttery,okooo,sofascore,odds_snapshots,aliasing}.py`；`data_collector.py`、`okooo_save_snapshot.py`、`okooo_live_snapshot.py`、`okooo_fetch_daily_schedule.py`、`sofascore_team_context.py`、`fetch_understat_team_xg.py`、`dongqiudi_scraper.py` | 抓赛程/盘口（欧赔·亚盘·大小球·凯利）/xG/阵容；队名归一化。数据源：澳客 okooo、Understat、Sofascore、懂球帝、体彩。 |
| **模型层** | `ml_prediction_models.py`（实现）、`models/{poisson,dixon_coles,fusion}.py`（shim 转发） | Poisson / Dixon-Coles / Elo / Glicko / 逻辑回归 / 随机森林 / XG / Bayes + `MultiModelFusion` 概率融合。 |
| **领域层** | `domain/`：显式推理阶段与 `inference_rules/`、后处理、情报、球队实力、赔率、市场质量门、概率校准、比分、RAG、持久化、写回与 `league_strategies/` | 队力→λ→概率→盘口校准→联赛策略→概率校准→比分/O-U→三轴/爆冷→RAG→三盘质量门→持久化。 |
| **引擎层** | `enhanced_prediction_workflow.py`（`EnhancedPredictor`，装配约 20 个服务） | 编排领域服务完成单场预测；硬性盘口闸门；缓存；持久化触发。 |
| **闭环层** | `harness/{core,football,loop}.py`；触发于 `daily_auto_predict.py` | Loop-Engineering：`HarnessPipeline` 阶段化 + 失败隔离；`LoopController` 跑 SYNC→REVIEW→GATE，产出 `LoopReport`。 |
| **通知层** | `feishu_enhanced_cards.py`（主）、`feishu_image_sender.py`（网页截图）、`feishu_card_sender.py`、`send_feishu_prediction.py` | 飞书交互卡片 + 每日预测网页整页截图，webhook 推送。 |
| **数据/SoT 层** | `<league>/teams_{season}.md`（6 列 SoT）；`result_manager.py`；`storage/{teams_md,archive,accuracy,ratings}.py`；`runtime/{paths,result_sync,rag_store,cache}.py`；`config/*.json`；`.okooo-scraper/runtime/` | teams md 为唯一事实源；`ResultManager` 写回比分并追加 ✅/❌、驱动 ELO/归档/爆冷/准确率派生；运行期状态走旁路。 |
| **定时调度** | `daily_auto_predict.py`、`run_nightly_predict.sh`、`run_prematch_predict.sh` | macOS launchd：nightly（周末18:00/工作日20:00）+ prematch（每10分钟）；nightly 接入闭环体检。 |

---

## 3. 核心数据流：一次 `predict-match` 的生命周期

```mermaid
sequenceDiagram
    participant U as CLI (app/cli.py)
    participant DP as DomainPredictor
    participant EP as EnhancedPredictor
    participant LV as LiveRefreshService
    participant RL as ReviewLearningService
    participant INF as InferencePipelineService
    participant PP as PostprocessService
    participant PER as PersistenceService
    participant SOT as teams_{season}.md

    U->>DP: predict_match(home, away, league, date)
    DP->>EP: predict_match(**kwargs)
    EP->>LV: prepare_prediction_inputs()  抓澳客实时盘口
    LV-->>EP: current_odds / realtime / over_under
    EP->>RL: build_prediction_context()  注入复盘学习偏置
    EP->>INF: run(...)  队力→λ→概率→盘口校准→三轴一致性
    INF-->>EP: final_probabilities / top_scores / over_under
    Note over EP: 硬闸门：欧赔/亚值/大小球终盘缺一 → prediction_blocked=True, persist=False
    EP->>PP: build_prediction_result(...)  装配最终 dict
    EP->>PER: persist_prediction() / persist_archive_only
    PER->>SOT: write_prediction() 写回比分/预测串（仅 SoT-backed 联赛）
    EP-->>U: 结果 JSON（含 prediction / staking / tri_axis）
```

关键节点（证据在 `enhanced_prediction_workflow.py::EnhancedPredictor.predict_match`）：

1. **实时输入准备**：`LiveRefreshService.prepare_prediction_inputs()` 联网抓澳客单场快照，产出当前欧赔/亚盘/大小球/凯利。
2. **复盘偏置注入**：`PredictionReviewLearningService.build_prediction_context()` 把近期完赛样本学到的 `learning_multipliers` 等偏置带入。
3. **核心推理**：`InferencePipelineService.run()` —— 主客队力 → 泊松 λ（`base_home_lambda = home.attack * away.defense * baseline * home_advantage`）→ 近期 xG 融合 → 多模型概率融合 → 真实盘口大小球闸门 → 三轴一致性（方向/大小球/操盘 + 临场资金）→ 庄家操盘手法识别。
4. **cutoff-safe 校准**：温度校准位于联赛最终方向门之后；法甲再应用门控感知 Top1 校准。模型仅使用严格早于 `match_date` 的归档赛果，同日比赛隔离，Top1 方向保持不变。
5. **硬性三盘闸门**：`domain/market_quality.py` 同时验证欧赔终盘、亚值终盘、大小球终盘。缺一项即清空正式结论，将原始模型输出移入 `blocked_shadow_prediction`，并令 `prediction_blocked=True`、`persist=False`。
6. **结果装配与落盘**：`PredictionPostprocessService.build_prediction_result()` 装配；`PredictionPersistenceService` + `TeamsWritebackGateway.write_prediction()` 按写回边界落盘。

### 写回边界（二元收敛）

| 类别 | competition | 写回行为 |
|---|---|---|
| **SoT-backed（完整写回）** | premier_league / la_liga / serie_a / bundesliga / ligue_1 / world_cup | 归档 + `MEMORY.md` 滚动记忆 + RAG + `<league>/teams_*.md` + 赛果同步登记 |
| **其余一切赛事** | 欧战 / 杯赛 / 友谊赛 / 任何非上述六联赛 | `archive_only`：仅归档 + 登记赛果同步 + 刷新准确率，**不写 MEMORY/RAG/teams md** |

细节见 [docs/PRD_足球预测系统_2026.md](PRD_足球预测系统_2026.md) 第 5 节。

`predict-fourteen-issue` 是批处理例外：逐场固定 `persist=False`，只按需写整期
Markdown；`--no-write` 仅关闭整期报告。

---

## 4. 数据/SoT 模型

**唯一事实源**：`<league>/teams_{season}.md`。当前赛季由 `runtime/paths.py` 决定（`DEFAULT_SEASON='2026-27'`，环境变量 `SEASON` 可覆盖；世界杯固定 `world_cup/teams_2026.md`）。

每场比赛是赛程表里的一行，固定 6 列：

```
| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |
| 2026-08-22 | 03:00 | 阿森纳 | - | 考文垂 | 未开赛；预测:主胜 信心:0.82 比分:2-0/1-0/3-0 大小:... 爆冷:高(85) ... MatchID:1331768 解读:... |
```

- **未开赛**比分统一为 `-`；赛后由 `ResultManager` 回填真实比分并在备注追加 ✅/❌。
- **备注列（第 6 列）** 承载完整预测串（方向/信心/比分/大小球/爆冷/MatchID/解读），是网页卡片、`MEMORY.md`、teams md 三处一致的单一来源。
- **比分口径统一（方案 A）**：所有展示与持久化面（网页主 chip、teams md「比分:」、`MEMORY.md` 滚动记忆、archive `predicted_scores`、复盘命中判定）一律优先取模型概率序 `top_scores` 的 Top-3，**不做方向硬切**；`project_scores_for_side`（盘口方向投影）仅作为模型未产出 `top_scores` 时的回退，并以「盘口倾向比分」单独行展示，不得覆盖模型原始序。方向投影会砍掉平局/反向比分，若用于展示或命中判定会与模型最可能比分相悖并系统性低估比分命中率。
- **大小球边界符统一**：展示与持久化面的「大/小」判定统一采用严格 `>`（`over > under`），`over == under` 归「小」；`domain/score_projection.py`、`domain/inference_rules/over_under.py` 中的 `>=` 属模型内部投影/提交闸门，不参与对外展示口径，保持不变。
- **`match_id` 规则**：`{league}_{date无横线}_{home}_{away}`。
- **读写唯一入口**：`result_manager.py::ResultManager`。`_iter_teams_rows()` 解析行；`save_result()` 按 `match_id` 或「主队 vs 客队」写回比分并驱动 ELO/归档/爆冷/准确率派生。

**运行期状态**（不入库，`.gitignore` 覆盖）走旁路目录 `.okooo-scraper/runtime/`：`loop_reports/`、`prediction_archive.json`、`rag_cases.json`、`accuracy_stats.json`、`elo_ratings.json`、`learning_multiplier_snapshots.json`（收敛快照）、`learning_multiplier_overrides.json`（熔断回退覆盖）等。

---

## 5. 闭环层（Loop-Engineering）

把「预测 → 回填 → 复盘 → 修正」显式工程化为可循环、可审计、可回滚的闭环。四阶段：

```mermaid
flowchart LR
    P["PREDICT<br/>nightly 主流程产出预测<br/>（不在 pipeline 内，回填）"]
    S["SYNC<br/>回填窗口内已完赛真实比分"]
    R["REVIEW<br/>复盘学习，提炼 learning_multipliers"]
    G["GATE<br/>收敛判定 + 覆盖率 + 漂移护栏"]
    P --> S --> R --> G --> P
```

- **编排**：`LoopController`（`harness/loop.py`）复用 `HarnessPipeline` 的阶段化执行与失败隔离。`build_loop_pipeline()` 注册 SYNC / REVIEW / GATE 三个 stage；PREDICT 由 `daily_auto_predict.py` 的 nightly 主流程执行后回填到 `LoopCycle`。
- **收敛层**（`domain/convergence.py::ShiftConvergenceService`）：对复盘产出的 `recommended_draw_shift` / `recommended_upset_shift` 做小样本阻尼、跨轮 EMA 平滑（`alpha=0.3`）、步长封顶（`±0.006`），抑制小样本抖动。注意 `learning_multipliers` 是**静态配置量**，真正随样本抖动的是这些 shift。
- **护栏层**（`domain/review_bias.py` + `_stage_gate`）：
  - `enforce=false`：只计算并记录 drift/coverage/direction 结论，不冻结不熔断。
  - `enforce=true`（当前已启用）：对已收敛联赛 `snapshot()` 存快照；对漂移超过 `circuit_break_drift_above=0.15` 的联赛 `rollback_league()` 回退到上一个收敛快照。回退覆盖落 `.okooo-scraper/runtime/learning_multiplier_overrides.json`，下一轮预测经 `ReviewBiasService.section()` 生效，实现闭环自愈。
- **可观测性**：每轮产出 `LoopReport` JSON（`stages{sync,review,gate,predict}` + `league_multipliers` + `multiplier_deltas` + `health`），落 `.okooo-scraper/runtime/loop_reports/<cycle_id>.json`，按 `keep_reports=60` 滚动清理。
- **策略配置**：`config/loop_policy.json`（三段 `convergence` / `safety_gates` / `observability`），代码内 `DEFAULT_POLICY` 兜底。

详见 [docs/loop_engineering_design.md](loop_engineering_design.md)。

---

## 6. 关键设计约束（改代码前必读）

1. **三盘不全不预测**：欧赔终盘、亚值终盘、大小球终盘缺一即 `prediction_blocked=True`，仅保留影子审计且禁止持久化。不要为了「跑通」而绕过这个闸门。
2. **闭环隔离**：`harness/` 观测与护栏层的任何异常都必须被 try/except 吞掉并落审计，绝不能阻断 nightly 主预测流程。
3. **SoT 单一入口**：所有对 teams md 的读写都走 `ResultManager`，不要另写解析/正则直接改 md。
4. **静态配置只读**：`config/review_bias_config.json` 是受版本管理的静态量，运行期收敛/护栏产物只能落 `.okooo-scraper/runtime/` 旁路文件，禁止运行期改写静态配置。
5. **时区约定**：teams md 的「时间」列即北京时间（东八区 `Asia/Shanghai`），全链路按北京时间判断。
6. **入口真相源**：改命令面/参数时改 `app/cli.py`，不要改 `prediction_system.py`（它只是外壳）。
7. **旧预测入口已清理**：`predict-match` 主链只经过 `DomainPredictor → EnhancedPredictor`；`models/` 是 shim，真正模型在 `ml_prediction_models.py`。

---

## 7. 定时调度与运维

| 任务 | plist | 触发 | 脚本 | 行为 |
|---|---|---|---|---|
| **nightly** | `~/Library/LaunchAgents/com.europeleagues.nightly.plist` | 周末18:00/工作日20:00 | `run_nightly_predict.sh` → `daily_auto_predict.py --mode nightly` | 延期同步、近端校时、赛日清单、Loop 闭环；窗口截止下一次北京时间06:00，全局按开球时间预测后分联赛发送。 |
| **prematch** | `~/Library/LaunchAgents/com.europeleagues.prematch.plist` | 每 600 秒 | `run_prematch_predict.sh` → `daily_auto_predict.py --mode prematch` | 先 `--check-matchday` 赛日闸门（今/明无赛直接退出），命中开赛前 50–70 分钟窗口的比赛重抓盘口做临场预测，`prematch_sent_state.json` 去重。 |

- 调度器联赛来自 `config/scheduler_policy.json` 的 `leagues`，默认五大联赛，**不含世界杯**；世界杯未挂 launchd。
- 两种模式走当前正式 `predict-match`，强制刷新三盘，显式 `local-chrome`；单次超时360秒，
  瞬时故障最多重试一次。执行与重试前复查开球。详细配置和验证边界见 [调度现状](SCHEDULER_CURRENT.md)。
- prematch 日志频繁出现「赛日=是，命中 0 场，跳过」是**正常空转**（当前无比赛落在赛前窗口），非故障。

---

## 8. 验证与测试

```bash
cd /Users/bytedance/trae_projects/europe_leagues
../.venv/bin/python3 -m unittest discover -s . -p "test_*.py"
python3 -m unittest test_loop_controller test_convergence  # 闭环专项
OKOOO_BROWSER_E2E=1 python3 -m unittest test_okooo_browser  # 澳客浏览器烟雾测试（需开关）
```

- 测试框架为标准库 **unittest**（非 pytest）；根目录测试文件数见 [全量源码索引](SOURCE_INVENTORY.md)，不在多份文档重复固化数量。
- 定时任务与脚本统一用 `/Users/bytedance/trae_projects/.venv/bin/python3`；交互调试也可用 `/opt/homebrew/bin/python3`。
- 应用根无 `pytest.ini / setup.py / pyproject.toml`；工作区根有 `requirements.txt` 与可选 `requirements-openclaw.txt`。已验证环境为 Python 3.13，其他版本和完整隔离安装需独立验证。
- 源码归属/入口检查：`../.venv/bin/python3 -B scripts/check_source_layout.py`；
  新模块先登记职责，再以 `--update` 重建 JSON/Markdown 索引。

---

## 9. AI-Friendly 现状与改进方向

对照方法论四维（Code Health / AI Context / Architecture / Verification），本项目当前画像：

- **强项**：Verification（固定批次回归证据 + 资格门 + LoopReport）、AI Context（README/PRD/INDEX/当前流程页与逐文件归属齐全）。
- **短板**：
  - **文件规模**：`domain/inference.py` 与 `enhanced_prediction_workflow.py` 仍较大；已拆出 inference/postprocess/result-manager 辅助模块，但后续仍需继续收口职责。
  - **根目录兼容负担**：现有库、维护/研究脚本及外部调用入口均已逐项归属；路径仍保留。后续物理迁移需消费导入、脚本名引用及外部调用清单，避免破坏兼容和代码根绑定。`_fix_tmp.py` 已不在当前目录，不能作为待清理项重复列出。
  - **模块边界**：领域逻辑集中在少数超大文件，深层耦合需专项治理（补文档/拆文件是表层，解耦是硬骨头）。

> 结论与方法论一致：**补知识库、拆大文件、治目录**投入产出比最高，应优先做；深层解耦与更完整的测试验证是决定上限的长期投入。
