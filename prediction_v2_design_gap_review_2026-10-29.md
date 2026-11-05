专门饿l# 足彩精算预测系统 2.0：设计与当前代码差距评审

## 即时盘产品边界调整：2026-10-31

用户已明确授权“按快照对比方案调整流程”。G03与第6节第3项的原始标准保留
为历史评审记录；当前即时预测采用`first_seen_snapshot_v1`：
首次抓取真实三盘并冻结为“首次预测盘”，临场重新抓取并复读同场、同公司、
同规则首见记录。首次无真实初盘历史不再独立阻断，首次未有对照不宣称已确认变盘。
来源报价更新时间未知时保留未知，以实际采集时点检查快照时效与同步。
同场、真实三盘、公司、原始制式、90分钟规则、特征资格及模型验收继续要求。
新包需登记快照策略，旧初盘产品与已冻结历史验收计划不自动迁移。
工程实施和最终验证见[快照流程调整报告](market_snapshot_flow_2026-10-31.md)；
工程通过不授予现有生产模型准入。

## 最终状态更新：2026-10-30

原始25项差距清单保留为2026-10-29的评审基线；下面原始章节的“当前事实”、
“本轮未改代码”和源码行号均属于当时快照，不能据此判断后续修复仍未实施。
最新实施证据以[总执行报告](prediction_v2_execution_2026-10-29.md)及
[生产特征最终报告](production_feature_repair_2026-10-30.md)为准。

已完成本批工程验证：10维原生历史统计与4维相对xG强度具备命名变换、
双源身份、冻结输入、代码原文和重算收据；捕获窗口分母、去重、日期隔离、
共享消费门、候选绑定及备份闭包已验证。全量1662项通过，0失败/0错误/
1跳过；runner354.158秒、总计357.661秒；测试前后真实账本指纹一致。
这不代表G01–G25全部完成或模型实战效果已改善。

真实覆盖仍未取得生产资格：1752条原生赛事观察中402场为截止日前完赛观察，
合格xG叶和新四维强度均0；324条旧特征全部拒绝。Sofascore的5次捕获均403。
96个供应商球队原名仅58个匹配静态别名，38个未匹配，静态匹配也不授予身份资格。
仍需真实双源身份与有依据的别名、完整可用历史、确认首发/伤停/战术负荷、
四阶段训练谱系及逐联赛日期外验收。完整推理链、联合分布独立指标及基础设施
迁移的未完成项继续保留；没有激活模型、公开预测或切换SoT。

最终证据与源码散列已逐项核对；清理仅针对已结束测试目录、源缓存和重复临时日志，
最终全量原始日志、不可变账本、原始采集及正式回归测试保留。

---

核对日期：2026-10-29。设计来源：[系统架构、风控与真实赛果验证设计](https://bytedance.my.larkoffice.com/docx/TQIidoWWcolDwRx8LWhm5BdByC5)，读取 revision **15**，正文标记 RFC 1.0。代码依据：当前工作区 `europe_leagues/`，并复用[完整流程基线](prediction_workflow_baseline_2026-10-29.md)。设计内架构画板按正文提供的“架构文字等价”核对；未单独解析画板，也未重新检验参考文献的算法效果。

这是修改建议和差距评审。本轮未改业务代码、未执行预测或模型实验、未发送外部消息。下面“缺失”指已核对的正式应用路径未提供完整契约；“待核验”不作为已证实缺陷。现有未提交修复也计入现状，不能按旧报告或 Git HEAD 判断。

## 1. 结论与修改次序

现有系统具备正式 CLI、采集、联赛策略、概率融合、后处理账本、三盘门、归档、赛果回填和滚动验证基础。2.0 的主要工作是**加固证据和发布契约，治理现有模型与后处理，再补足概率和结算能力**。无需先把所有流程改造成独立 Agent 或直接替换成树模型。

建议修改清单共 **25 项：P0 8 项、P1 12 项、P2 5 项**。P0 表示证据、发布或版本边界风险优先处理；不表示每项都已导致实际事故。优先顺序：

1. **统一发布门与副作用边界**：所有入口，包括 `persist=False`、轻量、14 场、批量，均先通过时间、身份、质量和终审门。
2. **冻结每条数据修订和本次输入**：从现在开始建立双时间证据，不补造旧档的可用时间。
3. **统一输出与实验分账**：阻断结果不暴露影子概率；新赛季冻结预测和历史重抓分别统计。
4. **治理模型资格和跨市场概率**：可复用现有模型，但必须说明算法实质、版本和资格；统一比分底座需独立验证。
5. **改善区分度与风险解释**：市场残差、相似盘、平局与冷门规则逐联赛消融，合格后激活。
6. **最后扩展 API、数据库和前端**：迁移不改变已冻结预测；基础设施复杂度由实际运行需求决定。

当前最新可见修复报告记载 393 场输入、390 场合格、3 场阻断，总命中 208→208，平局命中 5→3，误报 4→2，NLL/Brier 改善。这是历史重建报告中的结果，本轮未复算；它不能证明平局召回提升或 2.0 的真实在线收益。新设计更严的门槛还会改变合格样本集合，必须重新报告覆盖分母。

## 2. 可以保留和复用的能力

| 设计要求 | 当前状态与依据 | 处理建议 |
|---|---|---|
| 确定性主链与职责模块 | `app/cli.py → DomainPredictor → EnhancedPredictor → domain/*` 已分层；Harness 有阶段、开始结束时间和失败记录 | 保留正式入口，按类型化契约补强；Agent 名称不等于新增计算能力 |
| 真实三盘硬门 | `domain/market_quality.py:67,135` 检查欧赔三项、亚盘线/两侧水位、大小球线/两侧水位及部分异常 | 扩展时间、来源、规则和盘链检查，不另造一套质量门 |
| 日期排他与历史过滤 | 复盘/RAG/相似样本使用截止日；球员读取还检查部分可用时钟 | 保留严格同日隔离，升级为逐修订双时间 |
| 后处理去重与限幅 | `AdjustmentLedger` 有 `source_group` 去重、全局净质量预算、翻转限制及拒绝原因 | 保留审计；补充融合前来源依赖与制品资格 |
| 联赛差异 | 联赛策略目录、模型画像、OU 门槛、比分和方向策略已存在 | 由“联赛配置”升级为“联赛合格模型及发布时间版本” |
| 比分尾部和一致性候选 | `PoissonModel._score_support` 已自适应扩展；`joint_scores` 已尝试同时约束总球和 1X2；有绝对概率审计 | 复用底座，统一最终概率消费及门槛，不能称这些功能完全缺失 |
| 大小球拆注结算 | `domain/totals_settlement.py` 已处理整盘、半盘和四分盘；精算模块有大小球定价 | 统一实际赔率收益和亚盘结算，保留已正确边界 |
| 赛前冻结与赛后保护 | 归档保留首次合格 `prematch_prediction`、最新赛前版本、赛后旁路；代码/配置执行指纹已存在 | 升级为追加修订与检查点账本，不抹掉旧冻结证据 |
| 赛果同步与统计防回退 | 有赛果队列、身份冲突隔离、唯一准确率指针及失配阻断 | 补赛程全集对账；继续禁止失配后回退旧指标 |
| 未验证调权控制 | 固定 OU 扣平、未验证情绪调权、操盘矩阵已转诊断；情报共振已去重 | 作为现有修复保留，避免依据旧审计重新“修复”同一问题 |

## 3. P0：证据与发布边界，8 项

### G01｜把“写回前时间门”改成“统一发布前时间门”

**设计对应：**发布不变量、调度双时间隔离、风险终审、所有渠道同源。

**当前事实：**`enhanced_prediction_workflow.py:1482–1519` 先执行三盘门和投注决策，仅 `if persist:` 内执行 `enforce_persistence_time_gate`。因此 `persist=False` 返回值不经过同一时间终审。批量入口 `:1590–1638` 逐场传 `persist=False`，`write_teams` 独立控制且早于批次持久化门。14 场也先无持久化计算，再显式归档；轻量路径需适配同一终审。

**修改：**

- 建立统一 `validate_for_publication`：质量、固定 as_of、最新赛事修订、身份、任务期限、制品资格、风险模块完成状态全通过才生成可发布对象。
- 每个入口必须调用，包括无写入预览。`persist` 只决定是否保存合格预测，不能决定是否执行安全判断。
- 将 teams/MEMORY/RAG/归档协调写入放在统一门之后。统一无业务写入开关；采集/内部审计是否写入单独定义。
- 时间门失败返回明确时序原因，不伪装成“实时刷新失败”。发布和实际交付前再次检查开球、有效期和撤销状态。

**验收：**推理跨开球、无写入预览、批量、缓存命中、formal/lightweight、14 场全部拒绝越界发布；被拒绝对象不写 teams/MEMORY/RAG；进程在门后等待至过期也不能交付。

### G02｜数据升级为逐修订双时间证据

**设计对应：**EvidenceRecord、FeatureSnapshot、双时间与版本隔离。

**当前事实：**主要门使用快照级 `captured_at`、结果级 timestamp 和比赛日期；`domain/team_strength.py:282–316` 对球员读取已检查 `available_at/captured_at/last_updated`，但不是所有字段统一的逐修订证据链。`freeze_execution` 保存输入散列和代码配置指纹，不等于能恢复每条数据在历史时点的状态。

**修改：**

- 各连接器追加保存原始修订：event_time、source_published_at、first_seen_at、核验后 available_at、payload_hash、raw_uri、来源时区。
- 引入固定 run as_of 和 snapshot_id；采集完成后冻结所有证据 ID，推理期间禁止重新读取可变的 teams/球员/xG/复盘最新文件。
- 特征、统计、赛果标签、相似盘和制品均做双时间查询；历史样本继续满足 `match_date < cutoff`，不因改为时间戳而放开同日隔离。
- `unknown` 保留未知；旧档无法证明 first_seen/available_at 时按事后探索处理，不用文件 mtime 或比赛日期反填。

**验收：**注入赛后修订 xG、晚到伤停、比赛早但确认晚的赛果、运行中新增盘口，原快照和预测不变；新信息只能生成新 run/revision。

### G03｜三盘门从“字段完整”扩展为“可验证盘链”

**设计对应：**门槛矩阵、初盘/首见盘、盘口审计快照。

**当前事实：**`assess_full_real_market` 主要检查 final 块与数值。尚未统一强制检查初盘是否来自源、bookmaker 是否一致、逐市场报价时间、规则、报价年龄和三市场同步。`betting_decision._market_trajectory_quality` 只看 initial/final 是否存在，不能证明同公司同规则。

**修改：**

- 每类市场保存 bookmaker/market/selection/line/rules/raw_format/raw_value/source_snapshot_id；亚盘规范为主队视角并保留原符号。
- 初盘、首见盘、latest_as_of 和赛后 final_pre_kickoff 分名；“final”不能默认被解释为赛前最终盘。
- 统一质量向量：选择项、同线两侧、来源核验、初盘证据、年龄、同步、规则、身份、异常返还率分别检查。
- 工程初值 30/10 分钟、三市场差 5 分钟按联赛/时点配置冻结；不按本文直接启用。
- 核对快照重建器与轻量路径是否丢元数据；不将不同公司、不同 MatchID 或不同规则的盘拼接。

**验收：**缺任一字段、伪初盘、跨公司初即盘、异步快照、无报价时间、规则不支持、异常价格分别可定位并阻断；重抓检查内容、指纹、时间和身份，不能只查文件名。

### G04｜阻断结果只向用户输出状态和补证信息

**设计对应：**BLOCKED/VETO 输出、PredictionEnvelope、未发布诊断不可见。

**当前事实：**质量门清空主要结论，但保留 `blocked_shadow_prediction`。`app/cli.py:860–870` 在阻断时直接打印影子胜平负概率；JSON 分支传完整结果给响应包装。质量门没有定义公开字段白名单，其他模型、融合、风险诊断仍可能含数字。`domain/reporting.py` 也缺统一阻断渲染分支，会用缺失概率默认 0 展示。

**修改：**

- 分离内部 `InferenceAudit` 和公开 `PredictionEnvelope`，公开输出使用允许字段投影，不能只清几个常用键。
- BLOCKED/VETO 不输出任何概率、比分、方向、组合或仓位；只显示缺项、证据截止、原因、补采状态。
- HOLD 仅在核心门通过后显示已合格分析概率，策略观望，模拟仓位 0。
- CLI、JSON、网页、报告、卡片共用同一状态投影，调试审计需独立显式入口及权限。

**验收：**递归检查所有公开响应及渲染内容；缺盘、时间失败、终审失败均不能通过嵌套的 fusion/model/shadow/strategy 字段泄漏结论。

### G05｜统一风险终审状态，取消关键门的旁路

**设计对应：**Calibration/Risk 不可旁路、HOLD/DEGRADED/PASS、熔断。

**当前事实：**目前以 `prediction_blocked`、market_grade、selection_policy、betting_decision、confidence 等多个对象表达处置；Harness/Loop 是外围闭环，不能替代每场的发布终审。项目 `AGENTS.md` 规定闭环异常不阻断 nightly，该约定与“关键风险终审不可用必须拒绝”需明确分界。

**修改：**新增类型化 RiskDecision，硬否决优先于降级和通过；将每场风险终审列为主链硬依赖，观测/报告失败仍可隔离。关键阵容冲突、停牌、模型 OOD、校准无资格、规则不匹配分别产生状态及解除条件。终审对象不可被下游路由重写。

**验收：**终审异常、缺返回、schema 不合法必须失败关闭；观测服务故障不会被错误等同于风险门故障；HOLD/PASS 不靠单一 confidence 分界。

### G06｜赛前预测和赛果改为追加修订

**设计对应：**实体映射、PredictionRecord、Result/Review、SUPERSEDED/REVOKED。

**当前事实：**`result_manager_archive.py:700–754` 保护首次合格赛前版，但同一 archive key 更新当前对象，后续最新赛前和赛后旁路字段会被替换；ID 合并还会删除旧键。当前内部比赛键含日期和队名，外部 MatchID 另有映射，尚非稳定 fixture_id + 生效区间。

**修改：**

- 建立稳定 fixture_id、provider mapping 与 fixture_revision，主客变更/赛事迁移需要证据，不能按候选 ID 自动拼盘。
- run/预测/赛果/复盘追加 revision，引用前版与更正原因；“当前”通过索引维护，历史正文不覆盖。
- 改期生成赛事修订、取消旧任务并撤销/过期旧预测；赛果修订触发替代复盘，不重复计分。
- teams/MEMORY/RAG 留作可再生投影；现有冻结档原样导入并保留来源 ID。

**验收：**连续多次赛前更新、改期、主客纠错、赛果更正均可查询每版；迁移前后原冻结内容散列一致；同场不会重复计入绩效。

### G07｜三类实验与多检查点绩效严格分账

**设计对应：**LIVE_FROZEN、ASOF_REPLAY、POSTHOC_EXPLORATION、全量闭环计分。

**当前事实：**有 verified_prematch、execution_provenance 和重抓研究标识；`certified_evaluation_entries` 取首次合格冻结版，未按 T−24h/T−1h 分账。`prospective_validation.daily_validation` 按联赛和版本做描述监控，并明确 `deployment_authorized=False`。现有“verified”证据尚不能自动等价于设计中具有真实交付与制品激活证据的 LIVE_FROZEN。

**修改：**显式 mode、checkpoint、run_as_of、freeze/publish/delivery 时间和 sample_eligibility；冻结评估计划指定每检查点取当时最新有效版本。未发布、撤销、观望和缺盘保留覆盖记录。旧认证样本重新分级；赛后重抓不进入在线主账本，代码新版本重放不冒充当时部署。

**验收：**同一场多次预测不能按最准一版挑选；真实、可知回放、事后探索的方向/概率/收益和样本数分别展示。

### G08｜整包模型制品登记与联赛独立激活

**设计对应：**模型版本、activated_at、联赛发布资格、原子回滚。

**当前事实：**已有代码/配置执行指纹及部分模型 schema/league/cutoff 资格，但配置开关不等于独立部署资格。融合权重可在预测时从此前归档拟合；Loop 可能写运行期 multiplier override。没有统一的模型、融合、校准、特征、相似索引、风控阈值整包 active_version 契约。

**修改：**ModelManifest 包含算法实质、联赛、输入 schema、训练/融合/校准/评估窗口、label availability cutoff、制品散列、依赖版本、验收结果、activated_at 和前版。一次运行固定整个 manifest；当前赛果只生成候选，激活只影响后续 run。全量回滚同一个包，不能仅回 multiplier。

**验收：**未来生效模型不可用于旧 as_of；混用模型/校准/索引版本拒绝；已启动任务不热换参数；回滚可恢复全部依赖和原预测。

## 4. P1：模型、精算与真实验证，12 项

| ID | 设计要求与当前差距 | 具体修改落点与方式 | 验证与启用条件 |
|---|---|---|---|
| G09 模型实质与资格 | RF 为手写 sigmoid，LR 固定系数，Bayes 消费共享 Poisson；存在联赛配置但不是完整独立训练；ensemble 默认停用 | `ml_prediction_models.py:318–576,652`：先改 manifest/展示名称，报告真实参与组件；保留手写基线，新增训练适配接口；正则基线优先，再比较树模型。无联赛资格不静默共享其他联赛参数 | 同场同 as_of 与市场/champion 配对，逐联赛样本外验收；模型失败仅用已验收降级包；未训练模型不计数量 |
| G10 特征 Registry 与缺失治理 | 动态战术、赛程负荷、球员/xG/近期表现已有；值、单位、时间、缺失和来源没有统一逐维注册；部分缺失被视为中性 | `team_strength.py`、`match_intelligence.py` 及 `inference_*`：FeatureSpec/FeatureSnapshot；线上训练共用变换；分别标真实 xG 与 lambda_proxy；先做字段审计，补对手强度、可靠样本量/波动、分钟留存等 | 缺失分支必须训练和验证过；供应商/模型版本一致；旧赛季权重按阵容和真实效果验收；不机械补满128维 |
| G11 市场基准与残差增量 | 市场影响 λ、融合和后处理多个层；后验去重从 market_fused 才开始，不能证明全链独立 | `ml_prediction_models.py:835`、`inference.py`、`fusion_learning.py`：区分基本面不含市场模型、含市场增强模型、市场基线；用 market logit offset 学增量；注册证据依赖；审计条件相关误差 | 每层独立消融，比较纯市场、基本面+市场、残差+市场；报告平局 FP/漏报和原正确胜负误伤；不靠提高选平总数验收 |
| G12 候选调权与仲裁 | 生产账本按阶段即时接受，统一候选仲裁仅研究；预算和方向锁可能产生先到先得；`independent` 仅元数据 | `adjustment_ledger.py`、`inference.py`：候选记录输入基线、证据ID、来源家族、制品资格、强度与授权；研究统一择优/分层仲裁；冻结优先级；保留拒绝原因和原锁预算 | 对同一固定队列做现有即时与候选仲裁配对；顺序扰动与重复来源演练；此前统一仲裁实验平局命中下降，不能默认上线 |
| G13 融合校准四窗口 | 家族融合已有 60训练/30验证、正则和50%收缩、逐日比较；Top1/温度有日期化校准，但没有统一四窗口制品流水线和独立最终盲测 | `fusion_learning.py:121`、`outcome_calibration.py`：训练、融合OOF、后续校准、最终评估分别登记；预测时加载冻结制品；单模型校准仅在必要且验收后使用；类可靠性曲线及支持量 | 固定指标/窗口/停止规则；当前评估结果只影响未来候选；法甲小样本使用已规定的残差收缩，跨联赛借用须明确资格，不能小样本独立isotonic |
| G14 最终联合比分分布 | 自适应尾部已有；条件 IPF 联合投影已有且需资格；后续比分重平衡/重排、总球复盘和专属OU仍分路；rescale只在特定情绪分支触发 | `inference.py:2352–2658`、`actuarial_calibration.py:144`、`postprocess_score_fusion.py`：把最终 q_final 作为唯一概率底座；概率 Top-N 与风险覆盖候选分离；1X2/总球/AH均从 q_final 派生；记录tail和投影强度 | 总质量/非负/三类边际/五态结算；建议1e−8守恒、1e−6尾部。IPF当前converged为1e−6，不直接等同验收；检查不可行约束、零组和极端重加权；OU/比分评分不劣才启用 |
| G15 亚盘与真实报价收益 | OU拆注和精算已有；通用 `settle_totals` units 是赔率2的注份额，不能直接当任意赔率ROI；非1X2投注路由当前最终转shadow | `totals_settlement.py`、`actuarial_calibration.py`、`betting_decision.py`：共享市场收益函数；补AH主队视角、两侧各自报价、五态概率及EV；统一以真实报价算profit | 正负AH、0/整数/半/四分线、半赢半输、走盘、费用和规则；验证全部边界与概率和；不把1X2方向直接用作AH独立信号 |
| G16 相似盘样本支持 | 有结构化欧赔相似、日期/联赛过滤、逐场样本及部分Wilson收缩；没有统一 ESS/放宽链/报价提前量资格。英超经验门12样本，西甲模式翻转门3样本且错失率45%，与RFC50/30不同 | `domain/odds.py:834`、`upset.py:574,631`、`review_learning.py`：同规则/联赛/时间阶段硬筛；记录距离、标准化制品、权重和ESS、放宽项；区分热门未胜、输盘和负收益 | 3/45%仍只作为既有必要门，不能视为充分资格；新门在验证前冻结；普通样本Wilson，加权/同轮分块区间；增量不足只解释/降级，不概率加权 |
| G17 冷门定义与可检验信号 | 有upset指数、市场情绪、三轴和应对；仍存在“操盘/暗钱/诱盘”推断文案；价格/凯利不等于成交资金流 | `market_review.py`、`inference_market.py`、`inference_triaxis.py`、`upset.py`：冻结市场热门及平局/另一侧胜组件；SUPPORT/DIVERGENCE/HEAT_UNKNOWN等标签；信号包含反证、支持量、行动和解除条件 | 热度无交易/可信投注分布则UNKNOWN；冷门precision/recall/FP/FN及无警报组同报；市场热门未胜与弱队胜、赢球输盘分别统计 |
| G18 可靠性与估计不确定性 | 核心已有probability_confidence/decision_confidence区别，市场分级和数据诊断；报告仍写“≥70%可靠性较高”，缺独立A/B/C资格和估计区间 | `inference.py:2678`、`reporting.py`、各渲染器：赛果概率、测量质量、参数估计区间、校准支持、可靠性、edge和EV分栏；按时间块/情景估计不确定性与JS分歧 | A等级须联赛/提前量真实冻结证据；缺证降级，概率高不能升A级；相同输入模型一致不作独立共识 |
| G19 风险模拟治理 | 凯利按最终概率计算已有；诊断cap_half5%/quarter3%，最终路由英超/西甲cap2%，不是RFC默认关闭、单场1%、日5%；缺日累计/同场相关风险契约 | `postprocess_kelly.py`、`betting_policy.json`、`betting_decision.py`：输出明确simulation且总开关；分开edge与真实EV；走盘/半结算用收益分布求log效用；日/同场暴露统一汇总 | 比例是待验收初值，不直接改；负EV/HOLD/VETO为0；风险模拟不接投注执行；未验证依赖不输出精确串关价值 |
| G20 全赛程与真实验收治理 | 有到期赛果队列、统计和大量研究脚本；队列主要来自已有预测，不等于官方全赛程；最新指针仍pending旧抓取理由 | `runtime/result_sync.py`、`result_manager_accuracy.py`、`latest_accuracy_source.json`、`scripts/validate_*`：league-season全集减确认赛果；纳入未预测/拒绝/撤销；实验注册、失败候选和试验总数；检查点配对区间；资格后更新指针 | 缺失全部公开且自动补采；固定评估点/功效/非劣容差；逐联赛判断；100场只是观察起点；指针仅在完整且指纹一致后发布，不能改状态绕过门 |

### 联合分布改造必须注意的顺序

推荐研究顺序：最终 1X2 融合与校准 → 构造/校验 q_final → 从 q_final 推导比分、总球、OU/AH → 价值和风险 → 同源发布。

现有 `joint_scores` 比 RFC 简单按结果组重加权更进一步，尝试同时匹配 1X2 与总进球分布，可以保留作为候选。但是约束可能不相容，例如总球分布的 P(0球) 已经给平局概率下限；不能通过无限投影或静默裁零解决。需要记录可行性、迭代收敛、尾部及重加权强度，失败只使用预先验证的一致降级模型。

比分策略若希望保留“客胜大球保护”等范围，可以另列 risk_candidates，附该比分在 q_final 中的实际概率。不能把保护名单重新排列的相对分数称为概率 Top-N，更不能用其权重计算收益。

## 5. P2：编排、存储和服务，5 项

| ID | 现状 | 修改与复用 | 完成判据 |
|---|---|---|---|
| G21 持久化DAG与多时点任务 | Harness有阶段轨迹；nightly/prematch有锁、超时、有限重试、开球检查和发送去重；不是可恢复节点账本 | 复用现有节点函数，补run/as_of/deadline/attempt/input_hash/output_hash与节点保存；计划检查点和事件增量；按错误类型、Retry-After、预算熔断；访问验证不自动反复重试 | 重启恢复、同键异参冲突、改期取消、超期不发、重复事件不重算；T−7d/3d/24h/6h/1h按真实源能力配置 |
| G22 统一Publisher及投递修订 | 已有CLI/卡片/网页/报告，多处分支和本地成品；缺统一 prediction_id/revision/hash 与撤销传播契约 | 所有渠道只消费Envelope；新增delivery/outbox状态和显式is_current/expires_at；记录失败并幂等重发；旧页显示失效。先冻结公共JSON，后续再改前端 | 同revision语义内容hash和风险一致；失效跨渠道显性；不能把日志输出等同正式交付；授权渠道才发送 |
| G23 数据库迁移与投影 | JSON锁/原子写与Markdown SoT已有；RFC指定PostgreSQL+原始归档存储 | 先定义Repository接口和追加日志，后迁移fixtures/evidence/runs/predictions/results/reviews/outbox；明确DB事实源及Markdown投影切换；做可重入导入与读比对 | 无双主事实源；历史hash/版本/统计一致；备份恢复可复现；避免尚无负载就同时引入多队列/向量库 |
| G24 API/SSE与访问分层 | 正式应用主要是CLI和离线网页，未见RFC `/v1/*` 服务完整实现 | 新服务调用同一domain链；schema兼容、role与幂等键；SSE事件序号与续接；公开/受限证据分层；保留本地CLI适配 | API/CLI同源门；权限/409/422/429/断线恢复演练；不让任意URL成为抓取代理 |
| G25 观测、留存及文档同步 | 有采集错误/Loop报告和脚本日志；运行状态、源覆盖、许可、保留与恢复契约分散；旧14场文档滞后 | 统一trace/run关联、源字段覆盖/时延/失败率、节点P95、公开缺项进度；保存全部抓取失败四项排查证据；许可保留和恢复演练；更新CLAUDE/AGENTS/架构/技能的真实入口和写回语义 | 无虚构完成进度；已结束验证/争议前不删除证据；日志脱敏；基于固定负载测P95；外部补采延迟单独统计 |

P2 是实施先后优先级，不表示调度过期、渠道撤销或幂等可以在正式发布时缺失。它们必须满足对应阶段的硬验收。

## 6. 设计文档本身建议调整的 9 处

1. **补充“现状与迁移”章节。** RFC 基于原 Agent 方案，写“尚未实施/未提供数据源”容易被误读成当前项目完全无能力。应分别列已有可用连接器、可核验覆盖、许可待确认、拟议新增源；真实盘口已有不等于许可已确认，也不能凭未提供API断言不存在盘口。
2. **明确 as_of 与同日排他两个条件。** 本项目已有硬性 `match_date < cutoff`；双时间是额外条件。采用精确UTC as_of 不应静默允许读取同日已完赛数据。存UTC、展示北京时间、日期分组时区和严格边界需在schema中固定。
3. **区分标准预测和仅即时盘候选产品。** RFC把缺初盘也设为首版标准预测阻断，明显严于当前“真实三即时盘”门。若坚持该标准，应明确升级后拒绝率和历史资格变化；如果以后开放“无变盘分析”产品，应单独评审，不能自动作为正式降级。
4. **统一“无模型资格”与“市场辅助模型”含义。** 一处无联赛模型拒绝，一处不足以优于市场可称辅助模型。建议规定：已有工程与非劣资格的市场辅助版本可以发布限定分析；无验证资格只能影子。市场基线也需源、规则、时间和输出资格。
5. **补仲裁和全链来源依赖设计。** RFC指出同源模型不能重复计权，但没有明确现有多层方向候选、锁和预算怎样迁移。建议规定同源增量只在已验收消费点进入；解释/风险降级与概率调权分开；统一仲裁列为候选实验，不能预设优于即时链。
6. **比分一致性需有可行性和降级制品。** 简单结果组重加权会改变OU，现有IPF也可能约束冲突。明确最终底座、绝对Top-N/风险候选区分、零组/极端缩放/非收敛处置；“回到一致模型”不能是临时选择未验收回退。
7. **相似盘50/ESS30、联赛100场及资金比例保留为初值。** 明确与现有3/45%、12样本、20–30路由样本的迁移关系；所有门槛在盲测前冻结。不能凭达到数字认定统计功效或正式资格。
8. **观测闭环与关键终审分开，自动学习与激活分开。** 允许普通观测失败隔离；关键门失败关闭。Loop平滑可以提出候选，自动回滚可以切回既有合格包；不能让运行期调参跳过制品评审。法甲全局基线+残差收缩与“默认禁止跨联赛迁移”也需明确：基线来自本联赛还是经资格认可的共享先验。
9. **明确事实源切换及阶段依赖。** PostgreSQL不是只加一层数据库：必须规定JSON/teams/MEMORY/RAG谁为事实谁为投影，并保留现有证据。M1已有“增强输出硬门”与M4正式发布需要区分影子/内部/公开环境；基础设施可以渐进交付，正式发布不豁免硬门。

另外建议在 Envelope 明确区分 **forecast_argmax、analysis_direction、strategy.action**：概率首选、受风控约束的方向选择和观望可以不同，但评分必须预先指定。当前 `prediction` 未必等于 final_probabilities 的argmax，仅统一字段名称不足以消除统计歧义。

## 7. 实施批次与依赖

| 批次 | 包含修改 | 可审阅交付 | 进入下一步条件 |
|---|---|---|---|
| A 契约及发布边界 | G01/G03/G04/G05，Envelope最小版；明确G06/G07迁移口径 | 全入口矩阵、质量与公开投影schema、门顺序和副作用清单 | 缺盘/身份/时序/关键门失败不能输出正式结论；无写入语义一致 |
| B 证据及不可变记录 | G02/G06/G07/G08，G21的固定输入与期限 | 双时间证据、快照、版本包、检查点与模式账本；旧档资格迁移报告 | 未来/晚到注入和重启/改期演练通过；旧预测hash不变 |
| C 概率与精算基线 | G09/G10基础审计、G13/G14/G15/G18 | 联赛市场/比分基线，统一q及结算候选，校准/可靠性报告 | 概率和结算硬验收；各候选通过独立样本外资格 |
| D 区分度与风控增强 | G11/G12/G16/G17，G10增强特征，G19按需 | 逐联赛消融、平局/冷门误报治理、已失败候选清单 | 召回、precision、总体命中及NLL/Brier联合验收；不合格保持影子 |
| E 真实验证与发布 | G20/G22/G25，G21完整恢复 | champion/challenger同as_of冻结，全集覆盖，投递撤销与回滚演练 | 工程硬门+联赛真实资格；指针/渠道指向同一完整有效版本 |
| F 按需求扩展 | G23/G24及后续时序模型/检索 | 数据库/API/前端迁移与负载证据 | 不新增事实源分叉、不改历史冻结样本；扩展能力独立验收 |

各批次可以并行准备，但真实上线结论依赖未来冻结赛果。不能以历史重建研究替代等待期，也不在源支持量和团队资源未确认时承诺日历工期。

## 8. 统一验收口径

工程验收针对真实故障边界，优先复用现有 `test_temporal_market_integrity`、`test_prediction_persistence`、`test_cli_persistence`、`test_prospective_validation`、`test_result_sync`、`test_result_manager`、`test_market_review_snapshot`、`test_betting_decision` 等测试资产。API/SSE、追加修订和制品激活等新增契约再补专项测试；本轮评审未运行这些测试。

模型研究和发布至少同时报告：

- 同资格共同样本的市场/champion/challenger配对NLL、未缩放多分类Brier、分类型可靠性曲线与分箱支持量。
- 总体方向命中、平局precision/recall/FP/FN、救回与误伤原正确胜负；冷门警报和无警报两组。
- 概率Top-N覆盖、其余比分质量、比分NLL、总球/AH五态评分；若仅提供风险候选，单独统计覆盖。
- 全赛程、合格、阻断、观望、未发布、过期、撤销、缺赛果、补采中，以及各模式/检查点的分母。
- 只有真实当时报价/规则完整才算模拟收益；ROI/回撤/暴露与概率质量分别验收。
- 固定日期分组的 expanding walk-forward，训练/融合/校准/最终评估独立，所有变换和标签可用时间隔离；新季 LIVE_FROZEN 才是实战主证据。

主指标、非劣容差、冷门误报容差、评估点和停止规则需在实验前冻结。上述结构是本次建议，不能把它当作已执行或已通过的验收。

## 9. 关键证据索引

| 判断 | 代码位置 |
|---|---|
| 正式发布与持久化门顺序；批量写回 | [enhanced_prediction_workflow.py](europe_leagues/enhanced_prediction_workflow.py#L1482-L1638) |
| 三盘字段门及保留影子 | [market_quality.py](europe_leagues/domain/market_quality.py#L67-L249) |
| 时间门、认证和首次冻结选择 | [prediction_evidence.py](europe_leagues/domain/prediction_evidence.py#L20-L179) |
| CLI阻断仍打印影子概率 | [app/cli.py](europe_leagues/app/cli.py#L845-L872) |
| 逐日版本监控和依赖指纹 | [prospective_validation.py](europe_leagues/domain/prospective_validation.py) |
| 部分球员可用时间过滤 | [team_strength.py](europe_leagues/domain/team_strength.py#L282-L316) |
| 首次冻结、latest与赛后旁路 | [result_manager_archive.py](europe_leagues/result_manager_archive.py#L700-L754) |
| 自适应尾部与真实模型实质 | [ml_prediction_models.py](europe_leagues/ml_prediction_models.py#L20-L576) |
| 条件式联合投影和最终分路 | [inference.py](europe_leagues/domain/inference.py#L2305-L2688) |
| IPF与认证门 | [actuarial_calibration.py](europe_leagues/domain/actuarial_calibration.py#L144-L181)、[authorized](europe_leagues/domain/actuarial_calibration.py#L405-L416) |
| 即时后验去重/预算 | [adjustment_ledger.py](europe_leagues/domain/adjustment_ledger.py) |
| 家族融合与逐日资格 | [fusion_learning.py](europe_leagues/domain/fusion_learning.py#L1-L176) |
| OU注份额、凯利与最终路由 | [totals_settlement.py](europe_leagues/domain/totals_settlement.py)、[postprocess_kelly.py](europe_leagues/domain/postprocess_kelly.py)、[betting_decision.py](europe_leagues/domain/betting_decision.py#L122-L244) |
| 西甲3样本/45%历史门 | [inference_upset.py](europe_leagues/domain/inference_upset.py#L200-L238) |
| 相似盘、复盘桶与盘口审计 | [odds.py](europe_leagues/domain/odds.py#L834)、[review_learning.py](europe_leagues/domain/review_learning.py)、[market_review.py](europe_leagues/domain/market_review.py) |
| 旧可靠性文案与独立报告渲染 | [reporting.py](europe_leagues/domain/reporting.py) |
| Harness执行骨架与Loop回滚配置 | [harness/core.py](europe_leagues/harness/core.py)、[loop_policy.json](europe_leagues/config/loop_policy.json) |
| 当前pending统计指针 | [latest_accuracy_source.json](europe_leagues/runtime/latest_accuracy_source.json) |
| 最新重复计权修复研究 | [draw_rule_repair报告](draw_rule_repair_2026-10-29/report.md) |

源码行号以本轮读取的工作区为准。未现场审计连接器许可、全部页面解析、外部launchd状态或所有网站成品；这些列为相应实施批次的核验项，不依据静态搜索断言线上实际行为。
