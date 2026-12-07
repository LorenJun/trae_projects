# 源码归属与入口契约

2026-11-05 复核。逐文件归属、角色、静态导入、被引用模块及脚本名引用已登记在
[全量索引](SOURCE_INVENTORY.md)和 [JSON 清单](source_inventory.json)。
职责分组及活动入口由 [source_layout.json](../config/source_layout.json)维护。
“归属”是模块的工程职责，不是作者名单，也不表示代码已经提交或模型已经获准上线。
工作区报告归档、输入保留及安全删除口径见 [WORKSPACE_RETENTION](WORKSPACE_RETENTION.md)。

## 定位与变更规则

升退两档经验模块 `domain/paired_two_step.py` 归属既有
`package_owners.domain=inference`，角色为library，由
`domain/paired_odds.py` 和 `domain/paired_odds_trial.py` 调用。
新经验按公司、联赛独立收缩，自2026-11-07实际生效时点起直接参与概率；
新回执冻结参数，旧回执保留旧协议。具体边界见
[自动交付规则](LEAGUE_TOTALS_RUNTIME.md)。

赛前原生上下文新增 `collectors/fotmob_prematch.py` 与
`scripts/capture_fotmob_prematch_context.py`，保存当前本场阵容状态、伤停原文
及全赛事负荷证据；仅为手动观察入口，不改预测权重或自动调度。
当前采集和缺失边界见 [PREMATCH_CONTEXT_CAPTURE](PREMATCH_CONTEXT_CAPTURE.md)。

| 位置 | 职责及新增代码落点 |
|---|---|
| `app/` | 正式 CLI、WSGI API 与应用启动；子命令只在 `app/cli.py` 实现 |
| `domain/` | 足球领域规则、推理、特征、资格、候选与发布契约；领域研究模块也随调用者交付，不因研究用途删除 |
| `collectors/` | 来源采集门面、别名及赛程接口 |
| `models/` | 数学模型兼容门面；当前实现仍在根 `ml_prediction_models.py` |
| `storage/` | 事实源、冻结输入、追加证据、DAG、备份；根 `result_manager_*.py` 是现有存储职责的拆分模块 |
| `runtime/` | 路径、独立浏览器、缓存、结果同步与准确率指针；同目录的 JSON、锁和日报属于运行状态 |
| `harness/` | 闭环编排、观测与护栏 |
| `presentation/` | 页面外壳与冻结预测截图卡片；不承接采集或 CLI |
| `scripts/` | 新的维护、审计、报表、球员刷新和研究执行脚本；`scripts/research/` 已承接七份历史研究实现 |
| 根 `feishu_*.py` / `send_*.py` | 现有呈现和投递库/入口，包含外部调用，保留路径 |
| 根采集、球员维护、回填、回测脚本 | 已逐项登记职责和角色；有 `main` 不代表正式预测入口 |
| `tools/`、`<league>/analysis/predictions/*.py` | 旧诊断/研究工具，不能替代正式采集和预测；部分工具会联网或写运行参数，归类不代表安全只读 |
| 根 `test_*.py` | unittest 发现范围；保持现有命令与导入路径 |

根目录 77 个非测试模块均有明确归属；已有导入和外部调用保持兼容。
新模块应进入上表对应目录，新执行脚本放 `scripts/`。
新增根脚本必须先在 `root_groups` 明确登记；新增目录或无法归类的脚本会使检查失败。
市场主体融合研究入口为 `scripts/research/research_market_advantage_fusion.py`：
固定三盘交集、前日OOF小幅融合、去冗余权重和平局残差，仅限离线研究；
`--verify` 使用不同优化器重拟合，并核查目标/同日未来污染及选择性分位。

第二轮平局修正研究为 `scripts/research/research_market_draw_refinement.py`：
固定强度、低维信息消融与前序嵌套选择，继承真实三盘/隔日边界；
`--verify` 复拟合全部模型、污染同日未来数据并独立验算各联赛指标。

第三轮为 `scripts/research/research_market_conditional_direction.py`（非平局条件主客残差）
与 `scripts/research/research_market_draw_history_expansion.py`（独立历史平局头）：
仅研究，原历史无盘口不补造；复验完整前日依赖、原始特征及未来污染。

赛前留证由 `domain/prematch_freeze.py` 调用 `domain/decision_record.py`，
保存完整输出、回执与代码散列。`domain/selection_solver.py` 为选项策略和票池
共用的七集合约束枚举器；`scripts/audit_selection_design.py` 核验215场旧策略字段
一致性。边界与命令见 [DECISION_FREEZE_SELECTION](DECISION_FREEZE_SELECTION.md)。

澳客首发/伤停候选领域模块为 `domain/market_roster_features.py`：
核验阵容自身时点与同MatchID来源，分别抽取确认首发、伤停、组合、阵容参考，
伤停逐球员名单须与同页明确汇总人数一致，再排除doubtful整场计权，
提供可复算市场残差入口；正式路由未选择时不得称已上线。
`scripts/research/research_market_roster_ablation.py` 接入市场平局候选并消融，
保持257分母，`--verify` 复算特征、概率、前日资格及来源拒绝。

七份研究实现已迁入 `scripts/research/`，根目录对应文件保留薄兼容入口，
导入时指向同一个实现模块，保留私有符号及调用者 monkeypatch 的共享语义。
`compatibility_shims` 显式登记旧新路径；结构检查拒绝缺少实现、职责不符或无直接导入的薄壳。
另外四份历史世界杯采集研究脚本仍在原位置，不能把目录整理当作抓取流程或访问策略已经合格。

推理的球队情报、进球基线和模型融合已分别收口到
`domain/inference_preparation.py` 与 `domain/inference_fusion.py`，
用 `MatchStageInputs`、`TeamPreparation`、`GoalBaseline`、`FusionFeatureInputs`
显式传递本场数据，服务依赖由原编排器注入。
context 字典仍按旧顺序写入；这些冻结 dataclass 只约束字段绑定，不宣称嵌套字典不可变。
后验调整、方向守护、概率校准及比分重排分别归属
`inference_posterior.py`、`inference_direction.py`、`inference_calibration.py`、
`inference_score_stage.py`，各阶段通过具名输入与结果对象连接。
`OutcomeArbitrator` 共用唯一账本，保留翻转权限、迁移预算、同源证据抑制和执行诊断。
原 `InferencePipelineService.run` 注入账本工厂，兼容隔离研究 worker 的候选仲裁替换。
比分阶段分别返回绝对概率结果与重排候选；重排不自动获得绝对概率资格。
十个辅助 mixin 的 82 个方法已移入 `domain/inference_rules/`：
`policy`、`utils`、`scores`、`draw_guard`、`upset`、`market`、`triaxis`、
`lambda_calib`、`xg`、`over_under`。主服务不再多重继承，
通过显式函数绑定保留实例、静态及类方法的调用约定和子类覆写。
每组 `*Context` Protocol 登记状态及回调依赖；配置覆盖、历史队力诊断、
xG 缓存仍由同一个服务持有，不引入第二套可变状态。
旧十个 `domain/inference_*.py` 模块仅保留兼容类及同函数绑定，
供现有测试、研究脚本直接调用；新规则及正式主服务不依赖旧兼容类。
规则体的数学、阈值、顺序保持原样，长规则内部的进一步细分属于后续工作；
显式组合不表示服务状态已完全独立或整个依赖图已清零。
2026-11-16 复盘后处理的第一轮内部重构仍在
`domain/postprocess_review_adjust.py`，不增加源码文件或改变门面入口。
历史/配置下限合并、变盘资格审核、热门脆弱性修正、西甲旧回执平局提升、
概率迁移分别由具名方法承接；主客方向证据仍保留不对称门槛。
主调权函数由1151行减至879行；旧新3060次调权与48组特征输出精确一致，
包含完整诊断、信号顺序及输入修改语义，254项专项回归通过。
`domain/features.py` 移除被覆盖的 `form_scale` 初值，最终值继续使用
按时间正序计算并舍入的 EWMA。重构不改变模型阈值或授予效果提升资格。
范围与完整回归证据见[重构报告](../../repository_refactor_20261116.md)。
近期复盘聚合由 `domain/recent_review.py` 提供，旧报表脚本保留导出与 CLI。
日报页面外壳与截图卡片由 `presentation/prediction_html.py` 提供，
联赛及世界杯脚本保留同名导出；领域层不再导入这两个报告脚本。
`runtime/evidence_clock.py` 提供共享北京时间解析；
基础存储不再为这一通用契约依赖预测规则，旧领域导入保持兼容。

2026-11-05 代码修复新增三个职责模块：
`runtime/okooo_snapshot_identity.py` 承接赛程日期提示与球队匹配 token，
`app/memory_review.py` 承接 CLI 已完赛记忆解析，
`domain/memory_formatting.py` 承接持久化的权重与盘口展示。
旧采集入口、CLI 私有导出与持久化方法名保持兼容；
后者以显式函数绑定保留子类覆写，不增加 mixin 或第二份状态。
这是大文件逐步拆分的首批边界，采集器的页面解析、命令分发及其余记忆处理仍在原模块。
`storage/_textio.py` 统一文本事务锁和原子替换；
MEMORY 的预测、赛果及维护写入共用同一稳定锁文件。
JSON 的读改写使用 `storage/_jsonio.py` 的 `json_transaction()`，
读取、损坏恢复和原子写入共用同一可重入事务。调用方不能先手工
`flock` 同一路径再调用共享读写接口，否则独立文件描述符会产生自锁；
热门置信度与操盘权重学习器已统一到该事务接口。

`scripts/refresh_paired_odds.py` 的 `build()` 默认全量核验，赛果同步调用的
`refresh()` 默认复用合格历史文件派生行。缓存按文件时间、大小、inode、
该 MatchID 的赛果、球队别名及解析代码指纹失效，并删除已消失文件的条目。
其完整性摘要或结构校验失败时全量重读；暂态读取错误不缓存。
该缓存仅用于历史派生数据，正式最新盘口预测仍强制刷新。
独立审计入口：`app/cli.py refresh-paired-odds-history --full --json`。
扫描统计中的 `bytes_read` 只统计原始快照读取，不包含缓存、赛果登记和代码指纹读取。

## 正式运行链

```text
prediction_system.py（兼容发现）
  → app/cli.py（42 个正式子命令；含历史复算，命令登记不授予生产资格）
  → domain/predictor.py → enhanced_prediction_workflow.py
  → domain/inference.py / postprocess* / 资格与发布边界

来源刷新：
domain/live.py → collectors/okooo.py → okooo_live_snapshot.py
  → 子进程 okooo_save_snapshot.py → runtime/browser.py 解析独立 Chrome

本地 API：
python -m app.api_server → app/api.py → DomainPredictor / Publisher
```

API 必须从应用根通过模块方式启动；直接执行 `python app/api_server.py`
未设置应用根导入路径。宿主通过 `PREDICTION_API_TOKEN_ROLES` 注入令牌散列与角色；
默认回环监听。API 代码存在不表示服务已启动，也不表示生产资格通过。

| 本机 launchd | 保留的 shell 入口 | 实际下游 |
|---|---|---|
| `com.europeleagues.nightly` | `run_nightly_predict.sh` | `daily_auto_predict.py --mode nightly` → 兼容 CLI → 正式 CLI |
| `com.europeleagues.prematch` | `run_prematch_predict.sh` | 赛日检查、`daily_auto_predict.py --mode prematch` → 正式 CLI |
| `com.europeleagues.review` | `run_daily_review.sh` | `sync-pending-results-review`、证据日报、五大联赛准确率卡 |

三个本机 plist 的目标路径已只读核对。调度现状继续以
[SCHEDULER_CURRENT.md](SCHEDULER_CURRENT.md)为准。
世界杯页面技能调用 `scripts/build_world_cup_daily_html.py`；
旧 `scripts/world_cup_prediction_timer.py` 已不存在，当前相关技能明确按手工正式链路路由。
不能从旧文件名或技能名称推断世界杯定时任务存在。

## 可重复结构检查

从 `europe_leagues/` 执行：

```bash
../.venv/bin/python3 -B scripts/check_source_layout.py
../.venv/bin/python3 -B scripts/check_source_layout.py --git-status
../.venv/bin/python3 -B scripts/check_source_layout.py --launchagents "$HOME/Library/LaunchAgents"
```

新增或修改模块后，先核对归属策略，再重建索引：

```bash
../.venv/bin/python3 -B scripts/check_source_layout.py --update
```

默认命令只读，使用标准库 AST，不导入业务代码、不抓盘、不跑预测、不发送消息。
检查所有范围内 Python 的语法、唯一职责、索引一致性、正式命令表与解析器/实际分发/角色映射的一致性、
登记入口及声明调用者的静态可达路线、shell 目标和工作区级支持文件。
注册表还核对五份关键技能文档中的入口原文与目标文件，覆盖单场、定位、临场、世界杯页面及手工更新路由。
`--launchagents` 额外核对本机配置；其他机器不要求拥有这些 plist。
JSON 同时保存函数内延迟导入和原文脚本名引用；这些只是潜在调用路径，
不能证明运行时一定执行，也不能覆盖字符串拼接、未登记插件或其他机器上的外部调用。

归属和入口共用此检查，不再靠手工维护文件数量。
生成索引是受维护的工程文档；运行日志、浏览器 profile、缓存和抓取快照不混入源码清单。

## 运行环境与交付边界

当前验证解释器为工作区 `.venv/bin/python3`，Python **3.13.6**。
现有代码包含字节码/代码对象审计，其他 Python 版本需独立验证，不能仅凭语法可解析宣称兼容。
基础依赖在工作区 [requirements.txt](../../requirements.txt)，可选浏览器/Agent 依赖在
[requirements-openclaw.txt](../../requirements-openclaw.txt)。
本次实际基础包版本为 requests 2.32.5、playwright 1.58.0、websocket-client 1.9.0；
这些是本机快照，不是完整环境锁，也不能替代全部导入依赖的隔离安装验证。
浏览器路径只由 `runtime/browser.py` 的现有策略解析，正式调度显式使用 `local-chrome`。

工作区级 `agent_runtime_registry.py` 是应用的真实依赖；
仅复制 `europe_leagues/` 不构成完整交付。
其 persona 与四份角色 Markdown 也是实际启动依赖，已逐一列入 `repository_support`。
外部技能、工作区运行配置和 shell 入口也需在部署时核对。
未跟踪源码的逐项清单通过 `--git-status` 输出，避免将 Git 状态固化到长期架构文档。
源码登记完成后，暂存/提交和隔离检出复现仍是独立交付步骤。

核心依赖的完整版本集合见工作区 [requirements-core.lock.txt](../../requirements-core.lock.txt)，
与不锁版本的基础需求清单并存；当前覆盖 CLI、API 与 local-chrome 所需 Python 包。
浏览器可执行文件仍由既有专用 Chrome 策略解析，不由 pip 依赖安装替代。
可选 browser-use、PostgreSQL 适配和其他 Python 版本不在这份核心环境验收范围。

可重复执行独立源码与环境验证：

```bash
../.venv/bin/python3 -B scripts/audit_source_checkout.py \
  --install-core --output ../source_checkout_validation_new
```

输出目录须为新目录。审计在可清理的临时根复制源码、静态夹具、工作区支持文件和技能引用，
移除继承的 Python 搜索路径，创建不共享 site-packages 的核心 venv，
验证结构、CLI/兼容 CLI/API 帮助入口与完整 unittest 发现。
MEMORY、运行库和浏览器 profile 不作为交付夹具复制；
球员 JSON 与赛程文件作为隔离静态资产副本复制，满足队力与资产目录回归，
不能据此认定原生特征已合格；CSV 写入测试另有专属临时根。
盘口仅复制 `test_data_files` 登记并固定 SHA256 的一份历史符号冲突回归夹具，
不复制其余快照或把夹具解释为最新盘口。
测试产生的父级 MEMORY 与账本位于同一临时根并随根清理。
证据保留在 `--output`；`--entries-only` 可只做结构与帮助入口验证。
此复制审计包含当前未跟踪源码，不是 Git 提交或干净检出的替代品。
执行原文包与阶段指纹仍由现有全树收集器生成，新推理模块自动纳入；
原文包、前瞻执行清单及候选执行指纹均纳入 `presentation/`，
呈现代码改动也必须重新建立对应整包证据。
候选加载签名另显式核对共享时钟的提供者与消费者绑定。

生产端仍为观察消费，`production_qualified=False` 的资格边界保持不变。
当前基础门为真实三盘、采集时点、当前MatchID/联赛/主客/开球时间与状态匹配、
严格同日排除、特征复算、模型及独立验收资格。
用户已取消额外盘口合同和未来目标独立身份补证，不再作为隐性前置条件；
历史原生单源口径及已提交证据的完整性仍按 [ADMISSION_POLICY_CURRENT](ADMISSION_POLICY_CURRENT.md) 核验。
本轮索引和检查结果不授予预测、模型、投递或仓位资格。

弱优势联赛独立训练与局部路由研究入口：
`scripts/research/research_weak_movement_state.py`、`research_weak_movement_focus.py`、
`research_weak_league_routes.py`及`research_weak_league_protected_routes.py`。
`verify_weak_movement_report.py`独立复算两轮标量指标与日期聚类区间。
`research_league_increment_stack.py`按联赛组合前轮平局、条件方向/xG与弱优势增量，
提供完整单层/两层/三层消融、前序选支对照及独立赔率重构；
固定联赛研究配置基于已观察成绩，不激活生产。
新增数据研究入口`research_league_data_increment.py`（交锋、趋势、公司共识及可靠性），
`research_league_rolling_state.py`（同联赛跨季衰减窗口）和
`research_league_data_routes.py`（有效联赛增量组合与独立原始窗口审计），
均落研究分母、参数及报告，不修改正式方向路由。
这些入口仅生成研究参数、OOF和局部候选配置，复用已核验原基础概率；
正式准入边界见`ADMISSION_POLICY_CURRENT.md`，不修改生产模型路由。
