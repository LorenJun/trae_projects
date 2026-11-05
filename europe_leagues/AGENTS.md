# AGENTS.md — Coding Agent 引导文档

> 本文件是给 AI 编程助手（Cursor / Claude Code / TRAE 等）的**项目引导说明书**。
>
> 2026-10-29 最新 2.0 工程与资格边界优先见
> [V2_IMPLEMENTATION_STATUS](docs/V2_IMPLEMENTATION_STATUS.md)。
> 即时预测采用首次预测盘/临场快照对比；历史初盘产品仍要求原生初盘证明。
> 2026-10-31 用户取消盘口合同与未来目标独立补证门，当前口径见
> [ADMISSION_POLICY_CURRENT](docs/ADMISSION_POLICY_CURRENT.md)。
> 正式发布仍要求真实三盘、时间隔离、特征复算及登记整包。
> 2026-11-02 用户选择的143/257固定联赛组合执行入口见
> [LEAGUE_MARKET_RUNTIME](docs/LEAGUE_MARKET_RUNTIME.md)；执行选择与生产资格分别显示。
> 2026-11-03 用户切换的联赛独立比分路由见
> [LEAGUE_SCORE_RUNTIME](docs/LEAGUE_SCORE_RUNTIME.md)，比分与胜平负分别冻结。
> 2026-11-03 自动候选交付及西甲/德甲大小球切换见
> [LEAGUE_TOTALS_RUNTIME](docs/LEAGUE_TOTALS_RUNTIME.md)，试运行与正式资格分开。
> 英超清洗射门固定联合分支自动候选路由见
> [LEAGUE_CLEAN_SHOT_RUNTIME](docs/LEAGUE_CLEAN_SHOT_RUNTIME.md)，三轴交付共用联合矩阵。
> 自动候选授权独立启用/检查入口为 `enable-automatic-candidate-delivery` /
> `automatic-candidate-delivery-status`；授权失效显示具体原因，见大小球自动交付文档。
> launchd 已接持久 DAG 和本地公共对象交付；外部队列登记不等价于发送成功。
> 新会话请先读本页，再按指向跳转。目标：让你在一次有限上下文里跑完「定位 → 加载 → 理解 → 修改 → 验证」。
>
> **文档滞后时以代码为准。** 三份配套：本页（怎么做）· [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)（架构地图）· [docs/INDEX.md](docs/INDEX.md)（场景导航）。

源码归属和实际入口统一见 [SOURCE_LAYOUT](docs/SOURCE_LAYOUT.md)；
工作区文件保留、历史报告归档与删除边界见 [WORKSPACE_RETENTION](docs/WORKSPACE_RETENTION.md)；
[逐文件索引](docs/SOURCE_INVENTORY.md)由 `scripts/check_source_layout.py` 生成，
包含延迟导入、脚本名引用和声明调用者的静态路线。新增源码先登记职责，禁止把未跟踪源码视为临时产物。

---

## 1. 这是什么项目

一个**数据驱动的足球预测系统**，覆盖欧洲五大联赛（英超 / 西甲 / 意甲 / 德甲 / 法甲）与世界杯。核心是「采集真实澳客盘口 → 多模型推理 → 写回事实源 → 赛后回填 → 复盘学习 → 收敛护栏」的自反馈闭环。产出交互式飞书卡片与每日预测网页。

- 关注 **EV / ROI** 胜于单纯准确率；重视 xG（预期进球）与盘口/资金信号。
- 主数据源：澳客（m.okooo，盘口/凯利/亚盘/大小球/赛程）、FotMob（方向路由的历史xG）、Sofascore（战术/首发）、懂球帝（阵容）。
  2026-11-02 的 FotMob 全量覆盖、重训与来源接线见
  [FOTMOB_HISTORY](docs/FOTMOB_HISTORY.md)；实际选择以
  `app/cli.py direction-model-status --json` 的 `historical_source_provider` 为准。
  来源切换不授予模型生产资格，旧 Understat 原文与研究入口保留。
- 原生身份允许 Understat＋澳客或 Understat＋Sofascore；固定 SSR 与原文审计边界见
  [OKOOO_SOURCE_ADAPTER](docs/OKOOO_SOURCE_ADAPTER.md)。
  Understat 历史依赖允许原生单源：不要求双源时间、独立90分钟比分或跨源球队补证；
  保留原文散列、完赛状态、同源球队ID、赛季和严格同日截止。入口
  `scripts/capture_understat_history.py`，资格说明见 [HISTORICAL_NATIVE](docs/HISTORICAL_NATIVE.md)。

## 2. 目录地图（怎么定位）

```
europe_leagues/
├── prediction_system.py   # 兼容·发现入口（仅转发，别当主逻辑）
├── app/cli.py             # ★真实 CLI：命令清单以 FORMAL_COMMANDS 为准
├── domain/                # ★领域层：推理/后处理/情报/复盘/策略
│   ├── predictor.py       #   DomainPredictor：对外稳定预测外壳
│   ├── inference.py       #   推理编排；显式阶段为 preparation/fusion/posterior/direction/calibration/score_stage
│   ├── inference_rules/   #   十组规则函数与状态/回调 Protocol；主服务显式组合，无 mixin 继承
│   ├── postprocess.py     #   结果装配门面（约 11KB；细节在 postprocess_*）
│   ├── review_learning.py #   复盘学习：提炼 learning_multipliers
│   ├── review_bias.py     #   偏置 + 快照/回滚（Loop 自愈落点）
│   ├── convergence.py     #   收敛平滑（EMA/步长封顶/小样本阻尼）
│   └── league_strategies/ #   五大联赛专用策略（基类钩子 + 各联赛目录）
├── enhanced_prediction_workflow.py  # ★引擎层 EnhancedPredictor.predict_match()
├── ml_prediction_models.py          # ★模型实现（Poisson/DixonColes/Elo/Fusion...）
├── models/                # 模型 shim（≤5 行转发，别在这写逻辑）
├── harness/               # ★闭环层：core.py 执行骨架 / loop.py 四阶段 / football.py 领域 pipeline
├── presentation/          # 页面外壳与冻结预测截图卡片；不导入报表执行入口
├── collectors/            # 采集层门面（okooo/sofascore/sporttery/aliasing）
├── okooo_*.py             # 澳客抓取脚本（盘口/赛程/快照/找 MatchID）
├── result_manager.py      # ★SoT 读写门面（约 22KB；细节在 result_manager_*）
├── storage/               # 持久化库（teams_md/archive/accuracy/ratings）
├── runtime/               # 运行期模块 + 状态（paths/result_sync/rag_store/cache）
├── config/                # *.json 配置（loop_policy/market_policy/review_bias...）
├── feishu_*.py            # 通知层（卡片 + 网页截图）
├── daily_auto_predict.py  # 定时调度器（nightly / prematch 两模式）
├── <league>/teams_*.md    # ★SoT 事实源（premier_league/la_liga/serie_a/bundesliga/ligue_1/world_cup）
├── docs/                  # 文档（INDEX 导航 / ARCHITECTURE / PRD / 各联赛市场模型）
└── test_*.py              # unittest 测试文件（全在根目录）
```

带 ★ 的是高频改动/核心真相源。完整分层与数据流见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 3. 核心概念术语（怎么理解）

| 术语 | 含义 |
|---|---|
| **SoT / teams md** | Source of Truth，`<league>/teams_{season}.md`。6 列 Markdown 表（日期/时间/主队/比分/客队/备注），所有比分与预测的唯一事实源。 |
| **match_id** | `{league}_{date无横线}_{home}_{away}`，比赛唯一键。 |
| **写回边界** | SoT-backed 联赛（五大联赛 + 世界杯）完整写回；其余走 `archive_only`（仅归档，不写 MEMORY/RAG/teams md）。 |
| **盘口硬闸门** | 欧赔终盘、亚值终盘、大小球终盘缺一 → `prediction_blocked=True`；原始输出只进 `blocked_shadow_prediction`，禁止持久化。 |
| **Loop-Engineering** | 四阶段闭环 PREDICT / SYNC / REVIEW / GATE，产出 `LoopReport`。 |
| **learning_multipliers** | 复盘学到的 draw/upset 偏置（**静态配置量**）；真正随样本抖动的是 `recommended_*_shift`。 |
| **收敛 / 护栏** | convergence 平滑 shift；safety_gates 在 `enforce=true` 时对漂移超阈联赛快照回滚自愈。 |
| **三轴一致性** | 方向轴 / 大小球轴 / 操盘轴 + 临场资金轴，纯标记不改概率，随归档持久化供回测。 |

## 4. 常用命令（怎么运行）

```bash
cd /Users/bytedance/trae_projects/europe_leagues
PY=/Users/bytedance/trae_projects/.venv/bin/python3   # 定时任务用的解释器

# 预测单场（正式实现，联网抓最新澳客盘口；production 资格不足仍阻断）
$PY app/cli.py predict-match --home-team 阿森纳 --away-team 考文垂 --league premier_league --date 2026-09-26 --json
# prediction_system.py 支持相同参数，仅兼容转发到 app/cli.py

# 列出可用联赛 / 健康检查
$PY prediction_system.py list-leagues
$PY prediction_system.py health-check

# 闭环体检
$PY prediction_system.py harness-list
$PY prediction_system.py harness-run --pipeline match_prediction --league premier_league --home-team 阿森纳 --away-team 考文垂 --date 2026-09-26

# 抓盘口快照
$PY okooo_save_snapshot.py --odds-only ...
```

完整命令面见 [app/cli.py](app/cli.py) 的 `FORMAL_COMMANDS` 与 [docs/INDEX.md](docs/INDEX.md) 第三节。日常工作流见 [README_使用指南.md](README_使用指南.md)。

## 5. 构建与测试（怎么验证）

```bash
cd /Users/bytedance/trae_projects/europe_leagues
../.venv/bin/python3 -m unittest discover -s . -p "test_*.py"
../.venv/bin/python3 -B scripts/check_source_layout.py  # 源码归属、索引和入口检查
python3 -m unittest test_loop_controller test_convergence  # 改闭环后的专项
OKOOO_BROWSER_E2E=1 python3 -m unittest test_okooo_browser  # 澳客浏览器（需开关，默认跳过）
```

- 测试框架是标准库 **unittest**（不是 pytest）。改任何代码后跑相关 `test_*.py`；动核心链路跑全量。
- 应用根无 `pytest.ini / setup.py / pyproject.toml`；依赖清单在工作区根 `../requirements.txt` 与 `../requirements-openclaw.txt`，安装环境为共享 venv `/Users/bytedance/trae_projects/.venv`。
- 核心版本锁为工作区 `../requirements-core.lock.txt`；
  `scripts/audit_source_checkout.py --install-core --output <新目录>` 可在独立源码与 venv 中验入口和全量回归。
- 解释器：定时任务与脚本用 `/Users/bytedance/trae_projects/.venv/bin/python3`（3.13）；交互调试也可 `/opt/homebrew/bin/python3`。

## 6. 编码约定（怎么改才对）

- **微创优先**：偏好逻辑清晰、功能增强的小改动，避免大规模重构与「无用功」。
- **SoT 只走 ResultManager**：不要另写正则直接改 teams md。
- **静态配置只读**：`config/review_bias_config.json` 等受版本管理，运行期产物只落 `.okooo-scraper/runtime/` 旁路文件。
- **闭环隔离**：`harness/` 观测/护栏代码必须 try/except 全隔离，不得阻断 nightly 主预测。
- **时区**：teams md 时间列即北京时间，全链路按北京时间判断。
- **改命令面改 `app/cli.py`**，不改外壳 `prediction_system.py`。
- **文件名/目录语义化**；新脚本别再往根目录堆，放 `scripts/` 或对应子模块。
- **职责与入口同步**：新模块遵守 `config/source_layout.json`；核对分组后执行 `scripts/check_source_layout.py --update`，再运行默认只读检查。根文件显式登记，未知目录/脚本拒绝默认归类。
- **仓库整洁**：不要把 AI 工具/Agent 的本地配置（`.coco/`、`.cursor/` 等）提交到远程。

## 7. 关键约束与避坑（历史教训）

1. **三盘不全不预测**：欧赔终盘、亚值终盘、大小球终盘缺一不可；别为「跑通」绕过 `prediction_blocked` 闸门。
2. **`learning_multipliers` 是静态量**：对它直接做 EMA 无效；收敛平滑要作用在 `recommended_*_shift` 上。
3. **旧预测工作流已从活跃目录清理**；`predict-match` 主链是 `DomainPredictor → EnhancedPredictor`，核心文件为 `enhanced_prediction_workflow.py`。
4. **PREDICT 不在 loop pipeline 内**：由 `daily_auto_predict.py` nightly 主流程执行后回填到 `LoopCycle`。
5. **prematch「命中 0 场」是正常空转**，不是故障。
6. **世界杯未挂 launchd**：调度器只跑五大联赛；旧 `scripts/world_cup_prediction_timer.py` 当前不存在，不得引用其命令。
7. **大文件**：`domain/inference.py` 与 `enhanced_prediction_workflow.py` 仍需按符号定位后分段读取。
   球队情报、进球基线、模型融合、后验仲裁及比分重排已抽出显式输入输出；
   十组辅助规则已移入 `domain/inference_rules/`，旧同名模块仅保留直接导入兼容类。
   主服务不继承 mixin；新规则不再写入旧兼容模块，长规则进一步细分需另做等价验证。
8. **最新准确率入口**：`runtime/latest_accuracy_source.json` 是唯一批次指针。
   `LatestAccuracyView` 禁止按 `latest_code_accuracy_*` 目录名称或修改时间回退。
   指针待完成或代码/输入/原始证据失配时，CLI 阻断、网页清除旧统计并显示原因。
   赛后重抓结果只能标为 `postmatch_refetch_research`；部分队列不得发布为完整最新统计。

## 8. 定时任务运维

| 任务 | 触发 | 脚本 |
|---|---|---|
| nightly | 周末 18:00 / 工作日 20:00（本机时区） | `run_nightly_predict.sh` → `daily_auto_predict.py --mode nightly` |
| prematch | 每 10 分钟 | `run_prematch_predict.sh` → `daily_auto_predict.py --mode prematch` |
| review | 每天 13:00（本机时区） | `run_daily_review.sh` → `sync-pending-results-review` |

两种预测模式均经兼容入口转发到 `app/cli.py predict-match`，强制刷新三盘，显式使用
`local-chrome`，浏览器由 `runtime/browser.py` 解析。nightly 窗口截止下一次北京时间
06:00，全局按开球时间预测后分联赛发送；每次执行/重试前拦截已开球或缺少时间的比赛。
单次超时 360 秒，瞬时故障最多重试一次，间隔 8 秒；nightly/prematch 共用进程锁。
launchd 每次启动重新加载磁盘代码，正在运行的进程不会热更新。运维详情与验证边界见
[docs/SCHEDULER_CURRENT.md](docs/SCHEDULER_CURRENT.md)。

plist 在 `~/Library/LaunchAgents/com.europeleagues.{nightly,prematch}.plist`。查状态：`launchctl print gui/$(id -u)/com.europeleagues.prematch`。日志：`launchd.{nightly,prematch}.{out,err}.log`、`auto_predict_{nightly,prematch}.log`。

---

_本文件与 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) 配套维护；架构/数据流细节写在 ARCHITECTURE，本页只保留 Agent 上手所需的高频信息。_
