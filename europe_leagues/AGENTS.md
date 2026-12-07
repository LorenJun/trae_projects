# AGENTS.md — Coding Agent 引导文档

> 2026-11-26 工程三角色（开发/测试/审查）改为项目内规范资产，入口为
> [engineering/README.md](engineering/README.md)：角色提示词在 `engineering/roles/`，
> 协作契约在 `engineering/contracts/`，测试目录与验收规则在 `engineering/acceptance/`。
> 项目内不存在也不得新增派发模型的运行器；TRAE 作为宿主直接按规范在独立上下文分饰三角，
> 状态、预算、四门禁与证据由宿主按契约真实核验。边界与历史证据见
> [ENGINEERING_AGENTS_CURRENT](docs/ENGINEERING_AGENTS_CURRENT.md)。

> 2026-11-25 强刷单场默认启用 LangGraph 三盘定向补缺及持久共享预算；
> 同场同检查点跨调度槽最多整包刷新2次、各盘补1次；国家队风险仍需 `--prematch-pilot`。
> 执行边界、未知项与验证见 [PREMATCH_LANGGRAPH_PILOT](docs/PREMATCH_LANGGRAPH_PILOT.md)。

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
> 2026-11-09 用户授权分联赛凯利/欧亚盘/大小球同类变动直接调权；
> 规则冻结、前瞻生效、最大迁移0.5个百分点，详见该文档的经验调权章节。
> 当前交付无信号分支也共用比分/大小球联合矩阵；新授权与回执冻结联合策略，
> 历史控制保留原版本。只读检查入口为`scripts/research/research_current_prediction_chain.py`。
> 当前联合策略`v2`继续使用上游分布，方向/大小球经验不能重新生成基础比分形状；
> 已核验`v1`只有被替代的授权、无实际推理回执，用户要求后已删除该空闲分支。
> 154份无策略历史回执继续按原算法复算。检查工具显示当前及历史策略版本。
> 英超清洗射门固定联合分支自动候选路由见
> [LEAGUE_CLEAN_SHOT_RUNTIME](docs/LEAGUE_CLEAN_SHOT_RUNTIME.md)，三轴交付共用联合矩阵。
> 自动候选授权独立启用/检查入口为 `enable-automatic-candidate-delivery` /
> `automatic-candidate-delivery-status`；授权失效显示具体原因，见大小球自动交付文档。
> launchd 已接持久 DAG 和本地公共对象交付；外部队列登记不等价于发送成功。
> 新会话请先读本页，再按指向跳转。目标：让你在一次有限上下文里跑完「定位 → 加载 → 理解 → 修改 → 验证」。
> 2026-11-07 候选逐层审计与可选赛前上下文已接入决策v2，见
> [DECISION_FREEZE_SELECTION](docs/DECISION_FREEZE_SELECTION.md)；
> 缺少首发/跨赛事证据时保留缺失，观察接口不表示模型已消费或准确率提升。
> 盘口多时点自动观察、真实时钟冻结及缺失边界见
> [MARKET_PROCESS_OBSERVATION](docs/MARKET_PROCESS_OBSERVATION.md)；
> 过程特征不授予预测增量或生产资格，展示初终盘不等于两次采集。
> 2026-11-07 九组新信息已接入赛前真实影子推理、冻结与自动配对评分，见
> [PREMATCH_INFORMATION_SHADOW](docs/PREMATCH_INFORMATION_SHADOW.md)；
> 数据缺失与冷启动显式显示，不把链路通过或基线持平当作准确率提升。
> 2026-11-22 第十组国家队归来负荷及独立深盘保护见
> [INTERNATIONAL_RETURN_RUNTIME](docs/INTERNATIONAL_RETURN_RUNTIME.md)；只用真实赛前出场证据，
> 风控增加覆盖不等于已证明概率或命中率改善。
> 2026-11-17 调度前自动登记完整赛程分母及版本锁，分联赛覆盖与授权/schema
> 隔离统计见 [PREMATCH_INFORMATION_SHADOW](docs/PREMATCH_INFORMATION_SHADOW.md)。
> 真实采集的“六球”标签修复只作用于当前采集解析，冻结模型历史依赖保持原样。
>
> **文档滞后时以代码为准。** 三份配套：本页（怎么做）· [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)（架构地图）· [docs/INDEX.md](docs/INDEX.md)（场景导航）。

源码归属和实际入口统一见 [SOURCE_LAYOUT](docs/SOURCE_LAYOUT.md)；
Mac 完整迁移、运行数据库备份与新机初始化见 [MAC_MIGRATION](../docs/MAC_MIGRATION.md)。
当前状态、验证来源与最新14场结果统一见 [PROJECT_STATE_CURRENT](docs/PROJECT_STATE_CURRENT.md)。
盘口模式、历史案例与 LLMWiki 的只读维护边界见
[KNOWLEDGE_MANAGEMENT](docs/KNOWLEDGE_MANAGEMENT.md)；不得把 Wiki 回顾分布直接接入概率调权。
工作区文件保留、历史报告归档与删除边界见 [WORKSPACE_RETENTION](docs/WORKSPACE_RETENTION.md)；
[逐文件索引](docs/SOURCE_INVENTORY.md)由 `scripts/check_source_layout.py` 生成，
包含延迟导入、脚本名引用和声明调用者的静态路线。新增源码先登记职责，禁止把未跟踪源码视为临时产物。
维护命令、失败状态、批量回填和回归退出核验见
[MAINTENANCE_RELIABILITY](docs/MAINTENANCE_RELIABILITY.md)。
赛前完整决策留证、数量/方向/排序约束与统一选择器见
[DECISION_FREEZE_SELECTION](docs/DECISION_FREEZE_SELECTION.md)。
候选观察决策、票池统一消费、v3推理输入绑定与真实时间窗口只读验收
也见该文档的“接线与输入绑定”章节；不改旧T30协议或候选生产资格。
拆分编排器时须将 `isolated_run` 留在完整预测入口；回归完成还须核对正常退出和源码指纹。
自动交付去重须消费比赛ID、开球时间及目的地绑定的持久卡片回执；
已接受卡片不因批次晚结束而重算为预测阻断。每场预测成功即发卡，
网络前仍核对资格、冻结引用和开球门。最新修复见 [SCHEDULER_CURRENT](docs/SCHEDULER_CURRENT.md)。
夜间批次须在联网操作前登记固定清单；临场轮询在共享锁内有界补跑夜间未完成场次。
跨午夜保留原窗口，访问验证/质量阻断不反复重试，夜间与临场卡片检查点分开；
恢复必须沿用原outbox，旧批次核验完成前不得释放候选。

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
├── daily_auto_predict.py  # 定时调度器（nightly / prematch / 独立delivery）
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
- **共享事务**：JSON读改写使用 `storage/_jsonio.py::json_transaction()`，禁止外层手工 `flock` 同一路径再调用共享接口。MEMORY统一使用文本事务，锁内重读合并。
- **业务阻断**：Harness阶段返回失败或 `prediction_blocked` 时停止依赖阶段；可选观测隔离不允许继续持久化被阻断结论。
- **共享口径**：亚洲四分之一盘统一拆注结算；机构凯利三路舍入相等不自动判错；世界杯历史输入同样严格排除北京比赛日当天。
- **14场交付**：固定SFC成员、默认无窗口、强制刷新。授权试运行仅写本期Markdown/JSON与冻结证据；断点恢复不等于最新刷新。发送前复核成员/散列/页面时效/开球余量，紧凑UTF-8实际请求限20KB，回执接受不等于消息已读。
- **14场复盘反馈**：用户授权后经 `sync-trial-reviews --review` 核验登记到独立候选账本。新试运行自动按同赛事、前日比赛及前日真实入库时点检索；平局最多0.5点、大小球权重最多2点的双向收缩，正式预测只观察。每日无参数复查已登记源，证据失效停用；新期次没有90分钟核验证据不能自动生成学习样本。规则见 `docs/FOURTEEN_MARKET_TRIAL.md`。

## 7. 关键约束与避坑（历史教训）

澳客同类桌面403优先核验实际浏览器配置并按
[配置恢复流程](docs/OKOOO_BROWSER_CONFIGURATION_RECOVERY.md)处理。
人工窗口403不能直接代替移动采集失败证据；配置方案不改变出口IP，
首页恢复后仍独立核验SFC和三盘，验证页立即停止本轮。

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
06:00，全局按开球时间预测，每场成功即发卡；已接受临场回执精确去重。
每次执行/重试前拦截已开球或缺少时间的比赛，默认为交付预留60秒。
单次超时 360 秒，瞬时故障最多重试一次，间隔 8 秒；nightly/prematch 共用进程锁。
2026-12-03 同检查点恢复优先复用10分钟内已核验完整三盘，完成模型恢复绑定源码/请求并复验
冻结回执；附加信息采集最多60秒且为输出保留时间，不能将其超时记为盘口不存在。
2026-12-06 三盘先保存请求专属结果，阵容独立标签页最多30秒；子进程超时只恢复本次调用
内真实完整、请求/身份/时间合格且无验证墙的文件，保留原资格与共享预算门禁。
每次预测核对磁盘代码；失配后释放资源并受控重启。临场短卡立即记回执，
截图/赛果对照由独立delivery进程执行，不等待截图且不持有预测锁。运维详情与验证边界见
[docs/SCHEDULER_CURRENT.md](docs/SCHEDULER_CURRENT.md)。

plist 在 `~/Library/LaunchAgents/com.europeleagues.{nightly,prematch}.plist`。查状态：`launchctl print gui/$(id -u)/com.europeleagues.prematch`。日志：`launchd.{nightly,prematch}.{out,err}.log`、`auto_predict_{nightly,prematch}.log`。

---

_本文件与 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) 配套维护；架构/数据流细节写在 ARCHITECTURE，本页只保留 Agent 上手所需的高频信息。_
