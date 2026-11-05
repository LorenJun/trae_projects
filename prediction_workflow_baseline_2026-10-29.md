# 本地足球预测代码流程基线

核对日期：2026-10-29。项目：`/Users/bytedance/trae_projects/europe_leagues`。

本次按当前工作区代码梳理入口、业务分支、模型、后处理、存储、调度和验证。工作区有大量既有未提交修改，不能用 HEAD 或旧文档代替当前实现。本次未修改业务代码、未运行联网预测或发送消息；这是静态流程识别，不是全量正确性审计，也未重新验证模型收益。

## 1. 需要优先带入新设计的现状

| 项目 | 当前事实 | 对设计对照的影响 |
|---|---|---|
| 模型名称与算法实质 | `RandomForestModel` 是手写 sigmoid 连续评分；LR 是固定系数；Bayes 消费共享 Poisson 概率；Glicko 是简化实现 | 不能把展示组件数当独立证据数，不能假设已有真实 RF/LR 训练体系 |
| 后处理顺序 | 生产使用 `AdjustmentLedger` 逐阶段即时接受；统一候选仲裁只在研究 worker 安装替代账本后发生 | 新方案若统一择优，需改变真实编排，而非仅增加末端调用 |
| 平局模型 | 五大联赛配置允许计算，但还须满足日期、数据、此前日期联合验收、场景证据、锁和预算条件 | `enabled=true` 不等于本场已调权；西甲可回退原盘口平局模型 |
| 14 场写回 | 逐场正式预测传 `persist=False`，随后对合格结果显式调用 archive-only 归档及赛果登记 | “只写整期 Markdown”文档已不完整；14 场 `--no-write` 只控制整期 Markdown |
| 轻量证据契约 | 轻量结果重建 `market_snapshot` 时只保留四类市场块；解释文案仍写“滚动记忆” | 与正式链的采集时间、身份和执行冻结契约需统一核对；文案与实际 archive-only 行为不一致 |
| 批量写回开关 | `generate_prediction_report` 的 `write_teams` 独立于 `persist`，球队备注写入先于批次归档 | `persist=False` 单独使用不保证该批量入口无写入；设计需要统一无副作用语义和时间门顺序 |
| 最新统计发布 | `runtime/latest_accuracy_source.json` 仍为 `pending`，理由仍描述旧重抓进度 | 新修复报告存在，不代表 CLI/网页/卡片已发布对应最新统计 |
| 盘口多次消费 | 市场既进入 λ 校准，也进入概率融合、情报、历史规则；账本在市场融合之后建立 | 后验 source_group 去重不能单独证明全链同源信息只消费一次 |
| 闭环护栏 | `config/loop_policy.json` 的 `safety_gates.enforce=true`，允许快照及运行期回滚 | 不能沿用旧注释将当前 Loop 描述为纯观测 |

上述事实与待验证问题分开处理。前三类架构行为本身不自动等于缺陷；设计改造仍需证明收益。

## 2. 总体流程

```mermaid
flowchart TD
    A[单场 CLI / 14 场 / nightly / prematch / Harness] --> B[赛事规范化与持久化边界]
    B --> C[赛程定位与 MatchID 身份校验]
    C --> D[实时欧赔 亚盘 大小球 凯利 阵容]
    D --> E[截止日前队力 EWMA xG 复盘与相似盘]
    E --> F[联赛画像与策略 / λ 生成]
    F --> G[基础模型融合与市场融合]
    G --> H[调权账本 方向改判 校准 平局候选]
    H --> I[比分重排 总进球 大小球决策]
    I --> J[风险 双选 出手建议 RAG 解释]
    J --> K{三盘完整且本次刷新合格}
    K -->|失败| L[清空正式结论 保留影子审计]
    K -->|通过| M{写回前时间与身份检查}
    M -->|通过| N[SoT完整写回 / archive-only]
    M -->|失败| L
    N --> O[到期赛果同步与结算]
    O --> P[评级 统计 MEMORY RAG 复盘更新]
    P --> E
```

图示为正式主链。轻量模式、离线研究、`persist=False` 及条件式认证存在分支，不能由此图推定所有入口拥有相同证据门。

## 3. 所有主要业务入口

| 流程 | 真实入口与落点 | 实际边界 |
|---|---|---|
| 单场预测 | `prediction_system.py` → `app/cli.py:820` → `DomainPredictor` → `EnhancedPredictor.predict_match:1102` | CLI 固定强制刷新；`--no-write` 关闭持久化 |
| 数据收集 | `app/cli.py:1127` → `collectors/sporttery.py` → `DataCollector` | 赛程优先；可读缓存、附本地快照；不等同于正式预测已刷新 |
| 固定14场 | `app/cli.py:1090` → `domain/fourteen_issue_prediction.py:995` | SFC固定清单；formal/lightweight 两路；合格场次 archive-only；整期累计 Markdown |
| 批量日报 | `EnhancedPredictor.generate_prediction_report:1526` | 加载赛程与历史快照，逐场刷新及预测；`write_teams` 与 `persist` 独立控制写回 |
| 夜间预测 | `run_nightly_predict.sh` → `daily_auto_predict.py:807` | 延期/近端校时、Loop、截止次日06:00的选场窗口；按开球全局排序 |
| 临场预测 | `run_prematch_predict.sh` → `daily_auto_predict.py:892` | 开球前50–70分钟；发送成功去重；重新采集 |
| Harness | `app/cli.py:1804` → `harness/football.py`、`harness/core.py` | 阶段化 collect/predict/save/accuracy；`harness/loop.py` 管理 SYNC/REVIEW/GATE |
| 赛果闭环 | pending/save/auto-sync/daemon → `runtime/result_sync.py:978`、`ResultManager` | 校正身份与改期；区分 SoT 和 runtime-only 结果写回 |
| 复盘闭环 | `sync-pending-results-review` → 赛果批次、派生更新、复盘 | 单轮公平检查；结束后批量刷新统计与检索数据 |
| 模型评估 | `replay-latest-accuracy`、`rag-replay-eval`、`scripts/validate_*` | 隔离历史重建与研究；不是赛前实战证明 |
| 统计发布 | `accuracy` → `LatestAccuracyView` | 唯一指针，校验执行/输入/来源指纹；失败禁止回退旧目录 |
| 数据维护 | 赛程/球员/xG采集脚本、归档迁移、RAG重建、赛季复盘 | 辅助预测输入或派生数据；不都直接运行于每次 predict-match |

`prediction_system.py` 只转发，`models/*` 和部分 collector 文件也是门面。主要算法不能在这些短入口文件中判断。

## 4. 单场正式链实际顺序

1. **请求路由**：统一赛事别名，决定 SoT 或 archive-only；五大联赛及世界杯为完整写回范围。
2. **输入准备**：`domain/live.py:378` 先补截止日前 EWMA、读取匹配快照，再刷新真实盘口、补大小球，按开关补球队上下文。
3. **历史校准上下文**：从归档建立精算校准与 Top1 校准；世界杯另外注入赛制、阵容、战意和出线情景。
4. **缓存分支**：`PredictionCache` 默认关闭，`ENABLE_PREDICTION_CACHE=1` 可启用；缓存命中仍经过真实盘口门，完整历史/代码指纹覆盖需另作审计。
5. **复盘上下文**：`build_prediction_context(as_of_date=match_date)` 排除同日；不读取当前滚动复盘摘要替代该日期历史。
6. **推理**：调用 `InferencePipelineService.run`，见下节。
7. **外围风险**：世界杯动机失真降低决策信心、仓位或将大小球转中性；构建 Kelly。
8. **RAG解释**：检索球队/盘口/爆冷案例；世界杯额外允许符合相似度门的经验比分融合。
9. **结果装配**：概率、方向、比分、风险、盘口快照、选择策略、投注决策、重要爆冷提示。
10. **质量门**：欧赔三项赔率、亚盘线与水位、大小球线与水位；强制刷新请求还检查本次刷新。
11. **写回前时间门**：生成、采集和提交均须早于开球，正式实时路径要求身份可信。
12. **持久化及派生**：归档/赛果登记；SoT再写 MEMORY/RAG/teams；更新看板，返回结果。

主链质量门在结果装配后执行，前面可能已计算影子概率。它阻止正式输出和写回，不能理解为三盘缺失时完全没有计算。

## 5. 推理与全部后验仲裁阶段

### 5.1 模型生成阶段

`domain/inference.py:545`：

- 标准化水位，绑定排他 `as_of_date`，建立代码/配置执行指纹。
- 加载联赛策略；读取球队球员、真实赛果攻防先验、xG和伤停。
- 构建战术、交锋、战意、阵容变化、赛程负荷、盘口情报。
- 以单队进球均值、主场系数、攻防乘积生成基础 λ，再融合有完整日期契约的近期状态。
- 欧赔/亚盘/大小球联合校准 λ，执行 OU校准、历史联赛学习和情报 λ 缩放；世界杯有专用尾部处理。
- 独立 Understat xG 可用则使用，否则明确标记 `lambda_proxy`。
- 基础组件使用队力、近期 λ、评级、xG及手写特征生成概率，随后按 α 与市场概率凸组合。

注意：正式融合 Poisson/DC 使用 `expected_goals=(base_home_lambda, base_away_lambda)`；后续比分使用经市场等处理的 `home_lambda/away_lambda`。两套 λ 不能混作一个阶段。

### 5.2 按源码顺序的仲裁清单

以下是候选调用顺序，是否接受取决于本场条件和账本；同一流程的 applied/no-change 双分支合并列出。

| 阶段 | 来源组 / 行为 |
|---|---|
| conditional_outcome | 独立日期化三分类候选；认证门通过才申请 |
| live_outcome_adjustment | historical_market_similarity |
| review_outcome_adjustment | review_learning |
| match_intelligence_adjustment | match_intelligence |
| review_outcome_adjustment_retry | review_learning，不能绕过已接受同源 |
| real_market_over_under_outcome_adjustment | totals_market；当前固定映射仅诊断 |
| draw_confirmation_guard | draw_market_confirmation |
| market_sentiment_adjustment | market_movement；当前未验证情绪调权不应用 |
| market_operation_adjustment | market_movement；当前无认证授权不应用 |
| euro_upset_similarity_adjustment | historical_market_similarity |
| laliga_home_pump_trap_adjustment | market_movement，改判还需历史桶门 |
| review_outcome_adjustment_full_upset_retry | review_learning |
| draw_confirmation_guard_retry | draw_market_confirmation |
| final_direction_arbitration | 汇合接近平局提升、累计限幅、稳定性守护 |
| draw_promote | draw_decision，仅方向改判申请 |
| market_team_attribute_route | team_attribute_route，仅方向改判申请 |
| double_chance | 单独规则代码，当前 `DOUBLE_CHANCE_ENABLED=False`、联赛集合为空；重新启用前需审计账本及末端重排覆盖 |
| league_final_direction_guard | league_direction_guard |
| temperature_calibration | outcome_temperature_calibration，不允许翻转概率首选 |
| top1_confidence_calibration | 法甲策略启用，保持概率首选 |
| shallow/deep/xG风控 | 调整决策 confidence，区别于概率校准 |
| draw_market_model | 日期化独立平局模型；只允许符合资格的提平候选 |
| actuarial_draw_calibration | certified_draw_calibration |
| final_draw_proximity_decision | 调用专门末端决策门，受账本、锁及权限约束 |
| finalize_candidates | 仅研究替代账本具有此方法；生产不走统一延后仲裁 |

账本基线是市场融合后的概率。默认迁移预算为0.10，按相对于基线的净质量迁移计量；不是每层都额外获准0.10，也不是累计绝对路径长度。账本拒绝已接受 source_group 重复，限制第二次不同目标翻转；仅方向改判也检查升为概率首选所需的最小迁移成本，但不伪造输出概率。

`independent` 当前是账本诊断字段，不是自动判断特征或原始事件独立性的算法。

## 6. 比分、大小球、方向和出手的不同契约

- **比分**：DC完整网格 → 可认证的联合概率投影 → 条件式比分重缩放 → 意甲分布重平衡 → 有效小球一致性守护 → 联赛重排 → preserve/tail → 跨方向混排 → 最终Top3。经验排序权重不能直接标为绝对比分概率。
- **总进球**：从比分网格聚合后还可执行三层复盘调整；不必与专属 OU λ 完全相同。
- **大小球**：真实盘口反解市场均值、亚洲盘赢输退注份额、模型与市场锚融合、复盘、最终 conviction 门。整盘/四分盘需区分事件概率与非退注注额占比。
- **方向**：`prediction` 可包含经决策仲裁的选择，未必等于 `argmax(final_probabilities)`。
- **信心**：`probability_confidence` 是所选方向实际概率；`decision_confidence`/legacy `confidence` 可受风控奖惩。
- **出手**：`selection_policy` 生成单/双/全包及尾部保护；`betting_decision` 再检查允许市场、证据、shadow和仓位。预测有方向不代表允许下注。
- **三轴**：方向、大小球、操盘及临场资金一致性是诊断；共振或造热标签不能自动证明资金真支持。

当前 OU 配置：英超/西甲0.30、德甲0.25、法甲0.28最小边际；意甲、世界杯等保持中性。投注路由另有独立 shadow/禁止市场配置，因此 OU 概率可用、OU提交方向、允许下注必须分别判断。

## 7. 联赛、轻量和数据契约

| 分支 | 当前能力 |
|---|---|
| 英超 | 高节奏画像、独立 outcome policy/plan、比分与保留策略 |
| 西甲 | 低节奏画像、浅盘提平、误报治理、诱盘客胜大球保护、比分策略 |
| 意甲 | 战术客队形态、客胜比分尾部与覆盖；固定LR停用；OU中性 |
| 德甲 | 高方差方向策略、窄比分尾部；OU证据门 |
| 法甲 | 转移期主队波动、比分策略、Top1校准；OU证据门 |
| 世界杯 | 中立场地、小组/淘汰赛、90分钟口径、动机失真、RAG比分；OU中性 |
| 其他赛事正式入口 | 独立赛事code，可走共享策略；不代表有独立训练；archive-only |
| 14场轻量 | 欧赔去水为基线；亚盘、阵容、价值背离候选分别验收；启发式比分候选；不走完整基础模型融合 |

市场标准块为 `欧赔/亚值/大小球/凯利` 的 initial/final，还需 `captured_at`、external MatchID、身份和来源证据。内部比赛键与澳客纯数字外部ID各有职责，不能互相拼接。

`collect-data` 默认允许赛程缓存，本地快照附加也非最新刷新证明；mock 默认关闭但有显式环境开关。预测缓存默认关闭。数据源类型、页面获取成功、字段完整、身份可信、采集时间合法是不同检查。

历史球员和xG读取排除不合法或不早于截止日的输入；球员缺失可退到此前真实比分收缩先验，再到国家队/中性先验。EWMA允许赛季初补上一赛季此前比赛，并保留日期契约。回退后的计算不能当作真实球员或独立xG证据。

## 8. 持久化、赛后学习和发布

完整写回范围：英超、西甲、意甲、德甲、法甲、世界杯。其他赛事使用 archive-only。

`PredictionPersistenceService` → `ResultManager.save_prediction_from_enhanced` → 预测归档；完整路径更新 MEMORY/RAG、登记赛果并写球队SoT备注。文件存储使用原子写、锁与差异合并。归档首个合格赛前版本冻结，最新赛前版本与赛后审计版本分别保存。

`sync_due_prediction_results` 校正注册时间与球队身份，优先检查未检查/久未检查记录；完赛后写比分、归档、评级，结束时统一刷新派生数据。runtime-only不写球队SoT。

学习至少有五条独立链：

1. 评级更新及截止日前评级读取。
2. 复盘分层桶、变盘桶、draw/upset推荐偏置及比分/OU复盘。
3. 三家族融合权重：60训练、至少30验证及逐日门，通过原融合和市场联合比较才启用，固定50%收缩。
4. 独立平局模型：联赛特征、市场logit残差、近期真实攻防/xG、早季节奏、此前日期资格及账本状态。
5. 精算draw/scores校准和操盘学习：各自认证门；当前操盘 `reliability=0`、`production_authorized=False`。

Loop对推荐shift做平滑；现有回滚落在learning multipliers运行期覆盖。两者观测对象并不相同，新设计需明确护栏究竟监控什么。

准确率发布与学习不是同一路径。最新统计必须由指针指向完成且指纹一致的批次；历史重抓/重建结果不能升级成赛前认证样本。当前指针pending，故最新报告可作研究基线，不能直接宣布各渠道已使用其指标。

## 9. 已有审计作为背景

本轮最新可见修复报告：`draw_rule_repair_2026-10-29/report.md`。

该报告记载同393场历史重建：390合格、3阻断；总命中208→208，平局命中5→3，误报4→2，NLL/Brier改善。它证明该轮重复计权整改结果，未证明平局召回提升；本次没有重跑确认这些指标。

已核对当前源码保留情报共振单通道；固定OU扣平、未验证情绪回撤和操盘矩阵不再作为生产概率调整依据。其余模型或风控层扣平不能仅凭方向相同判为重复。

## 10. 新设计到来后的对照方法

逐项形成如下清单：

| 设计要求 | 当前实现及位置 | 当前状态 | 差距 | 修改点 | 输入/输出契约 | 验证与上线条件 |
|---|---|---|---|---|---|---|
| 每个独立需求 | 对应真实函数和调用者 | 已启用/条件启用/影子/停用/缺失 | 算法、编排、数据或输出差距 | 复用/调整/替换/新增 | 日期、来源、概率、风险及存储 | 回归、日期留出及分联赛联合验收 |

重点对照：市场基准与残差学习、模型家族重复证据、全链来源去重、候选仲裁与锁、先验收后调权、轻量与正式门一致性、概率和决策分离、比分/OU一致性、赛前冻结、三渠道展示和最新统计发布。

涉及效果的方案按联赛、同版本、严格同日隔离 expanding walk-forward 验收，记录总命中、平局召回/精确率、NLL/Brier、误伤原正确胜负和出手收益；不能仅凭召回增加或历史最优规则上线。

## 11. 本次核验范围

静态索引并语法解析 app/domain/models/collectors/runtime/storage/harness/scripts 共170个Python文件，无语法解析错误；另分段阅读根目录主编排、模型、抓取、调度、赛果管理和最新修复报告。

覆盖主要业务流程与关键条件分支。未逐行审计所有抓取页面解析器、每条联赛窄规则及外部launchd运行状态；没有执行全量回归、联网抓取或收益复算。后续设计触及这些模块时进一步下钻，不把静态可解析等同运行正确。
