# 正式预测全流程（当前真相源）

2026-11-26 工程变更按项目内三角色规范协作（[../engineering/README.md](../engineering/README.md)）：
开发、独立QA与审查由宿主 TRAE 在独立上下文按角色提示词执行，项目内无模型派发运行器；
遵守本文预测硬约束，工程状态不写预测事实源。协作与验证边界见
[ENGINEERING_AGENTS_CURRENT](ENGINEERING_AGENTS_CURRENT.md)。

> 文档及工程验收日期：2026-11-25；模型资格仍以各路由回执为准
> 适用赛季：五大联赛 `2026-27`；世界杯 `2026`  
> 本页描述当前运行链。历史赛季研究文档中的样本指标和实验结论不自动代表当前 live 行为。

当前资格、最近修复验证及最新批次导航统一见 [PROJECT_STATE_CURRENT](PROJECT_STATE_CURRENT.md)。

2026-12-03 14场源头修复：欧赔逐轮解析与原文/DOM/时点整体绑定；
三盘缺年份日期与SFC统一跨年解释。独立run/decision真实入账须早于开球，
复盘及挑战者评分不接受正文倒签。发送绑定目的地、run和成员决策，
同目的地跨scope共享去重，每次网络尝试复核一小时期限及开球余量。
混合比分诊断消费冻结原分量；复盘失效/恢复按源修订及真实as_of事件投影。
研究与学习共用成员身份、冻结输入及拆注残差核验；无源/歧义旧case拒绝，
同刻状态沿证据链解析。发送落盘后再核时效，限流次数跨重启累计最多3次。
旧冻结和模型参数不改，验证范围见[源头修复记录](../../fourteen_source_repair_20261203.md)。

2026-12-03 剩余失败分支修复：默认同步统一目录，本地原文复用失败不重置远端冷却；
同步前沿原资格门幂等补登记遗漏冻结，开球后不修改冻结。
评分按截止时间选最新可见修订，即时刷新后推进真实评分时钟，历史截止时间保持。
兼容复验逐份使用原绑定适配器；赛果事务独立追加派生重试事件，无到期比赛仍恢复，
导出只能确认自身事件。实现、验收及历史隔离边界见
[剩余修复记录](../../remaining_issues_fix_20261203.md)。

2026-12-03 源头统一修复：五联赛新方向路由用版本化`native_company_line_v1`
适配机构亚盘`line`，历史包保持旧特征。15份真实冻结复算一致，
修复对照每场恢复25家机构，已核验样本概率不变；不重训或改训练截止。
均值背离交付对象显式保留回避、禁单及首个偏离层。
赛后优先复用真实采集时点的原文；FT状态还须有第二半场/全场结束一致且无加时/点球证据。
原文、赛程身份和冻结均校验后，由独立事实赛果队列走ResultManager写回；
候选预测不进入正式预测归档。旧未知时段可补证恢复，缺证保持pending。
本窗口55场已完成时段及当前赛程身份核验；提交与全量验收状态见
[统一修复记录](../../recent_match_optimization_review_20261203.md)。

2026-12-03 最近55场冻结候选复盘落地两项观察护栏。供应商未证明90分钟时段的
原生完赛比分结构化标记为不可正式写入，候选评分仍保留；夜间验证同步汇总该资格。
候选选择复用同公司同盘口真实大小球报价反解市场总进球均值，与冻结联合比分均值比较；
绝对偏离至少0.75球时只做回避和禁单保护，不修改胜平负概率、比分矩阵、旧冻结结果或生产资格。
缺少同线报价不触发保护。相关回归56项通过；效果仍须真实前瞻NLL/Brier、冷门召回和保护成本验证。

2026-12-03 14场授权试运行增加64/128元预算感知的任9候选联合风险分配，
先复核整期独立冻结，再读取原选择；输出完整逐注和局部/联合组合覆盖损失。
近中性大小球价格权重显示观望，原概率与比分拟合输入不变。
纯欧赔、实际候选与单侧尾部影子分布分别在新赛前决策冻结，分赛事滚动评分；
旧预测没有冻结新挑战者时不补造成绩，影子候选不替代主预测。
规则与尚未证明的效果边界见 [14场候选对照](FOURTEEN_MARKET_TRIAL.md)。

2026-12-06 采集三盘先原子保存请求专属文件，阵容移到独立标签页且最多30秒。
采集子进程超时仅恢复本次调用内、请求/身份/真实时间核验且无验证墙的完整三盘，
补齐原文证据登记后仍过原资格门；无合格文件则保留超时类型进入有界恢复。
`--strict-identity` 命令文字不再导致瞬时超时被误分类为身份停止。
详见 [SCHEDULER_CURRENT](SCHEDULER_CURRENT.md)；不改变模型概率或冻结历史。

2026-12-03 完整单场超时恢复保留原三盘时间、冻结复算和现行交付门：
同检查点只复用10分钟内的已完成采集；完成模型的恢复还绑定当前源码及同一请求，
公共投影复验通过后继续附加信息。FotMob 仅缓存按原文/解析器/赛事散列绑定的纯解析结果，
原文与批次校验每次照常执行。附加信息采集有60秒预算并为输出保留时间，缺失仍为未知。
阶段超时和采集失败分别诊断，执行与验证边界见 [SCHEDULER_CURRENT](SCHEDULER_CURRENT.md)。

2026-11-30 14场授权试运行增加分赛事主胜残差校准和比分节奏混合；
主胜/平局共享0.5点迁移上限，比分混合按至少3个前日核验事件及先验40收缩，
重新拟合胜平负与亚洲大小球权重。五联赛共享比分实现未变。
28场严格as-of回放没有可用的前日调权事件，A/B持平，不宣称效果改善；
接线与参数边界见 [14场候选校准](FOURTEEN_MARKET_TRIAL.md)。

2026-11-24 流程审查修复：teams 撤销/更正比分通过 ResultManager 追加 SQLite
pending 无比分版本并导出一致视图，旧 completed 结果不能复活。RAG 构建前后及发布前
绑定同一输入源指纹，变化最多重建三轮，不稳定则拒绝发布。批量公开报告 API
传播本次请求、赔率散列及真实采集时间绑定的刷新回执，复用时仍检查三盘。
临场首轮先登记预算，DAG 等待保留恢复资格；细节与最终验证见
[流程修复报告](../../project_flow_bug_fixes_20261124.md)。

2026-11-25 强刷单场默认执行三盘定向补缺，共用不可变审计库中的持久预算。
同场同检查点跨调度槽/重启最多整包刷新2次、各缺失盘补1次；首次补盘起120秒，
开球前保留60秒。补盘并发名额先提交后采集，验证码、身份/时间冲突及预算耗尽停止。
`--market-repair-budget-id` 可恢复手动任务，调度自动传入稳定编号。
`predict-match --prematch-pilot` 仍显式启用冻结前的国家队原文风险核验。未知负荷不推断疲劳，
保持 SQLite 主源、原质量门与候选资格。详见 [试点运行口径](PREMATCH_LANGGRAPH_PILOT.md)。

2026-11-23 英超/法甲候选选择新增分联赛防平风险门，概率模型和原冻结回执不改；
规则、事后对照及资格边界见 [平局运行口径](DRAW_MARKET_MODEL.md)。

2026-11-25 已核验14场复盘接入授权盘口试运行的有界候选反馈：
同赛事前日真实入库样本自动参与平局残差与亚洲大小球拆注残差调整，并重新拟合比分；
原始盘口、旧冻结结果与正式模型资格保持各自口径。
中性盘口和不提交出手统一展示为观望；每日复查已登记复盘，证据失效停用反馈。
新期次复盘必须经 `sync-trial-reviews --review <JSON>` 显式核验登记，
没有90分钟核验证据不能补造学习。详见 [复盘反馈门禁](FOURTEEN_MARKET_TRIAL.md)。

2026-11-22 热门赢球/赢盘诊断已接入14场轻量与授权盘口试运行，并复用正式候选
冻结联合分布。已核验26场观察及反例追加不可变知识账本；RAG以独立诊断组检索，
同时校验比赛日与真实入库日，禁止事后学习进入历史预测。
实现和验证口径见 [14场异常检测与知识库](FOURTEEN_MARKET_TRIAL.md)。

2026-11-22 国家队归来新增真实球员出场采集、逐联赛第十组影子特征、
确认首发单胆保护和独立深盘提示。保护选项在新推理时钟冻结，
CLI/网页/飞书消费同一回执；不改历史冻结概率，不把球员归来直接换算成固定胜率降幅。
详见 [国家队归来运行口径](INTERNATIONAL_RETURN_RUNTIME.md)。

同日补充热门数据检测：从原冻结联合比分精确计算五类让球结算、
赢球输盘概率及真实同公司水位定价差，结合前日球队xG/xGD变化。
第十一组独立影子候选与赛后让球评分已接线，避免与原盘口调权重复叠加；
参照不足和国家队因果未知明确标记，不以报警直接扣减胜率。
详见 [热门数据检测口径](FAVORITE_DATA_ANOMALY_RUNTIME.md)。

2026-11-16 持久化边界修复：底层冻结独立校验采集、决策/生成与开球时间，
不以生成或归档时间补造盘口采集时间；缺证或时间越界仅追加审计。
当前赛果视图只投影有效 completed 结果，撤销后清除旧比分和结果时间。
主模式通用归档 save 拒绝旁路写入；画像迁移追加元数据修订（代码 schema v6），
冻结决策原文不改。复盘/学习/记忆/RAG 消费权威归档，缓存指纹包含主源语义内容。
冻结历史回放继续只读绑定文件，不读取当前主库。
JSON 导出绑定同一读取快照及精确事件 ID，原子替换并核验内容后事务确认，
并发新事件留待下一次导出。实现和验证边界见
[五项修复报告](../../repository_priority_fixes_20261116.md)。

同日复盘调权内部重构将历史下限、变盘资格、热门脆弱性、西甲旧回执平局提升
及概率迁移收口为独立方法。现有门面、联赛差异、阈值、执行顺序与诊断契约保持，
旧新概率和完整风险输出经精确差分核验；这是工程简化，不代表预测效果提升。
范围与验证见[重构报告](../../repository_refactor_20261116.md)。

当前五联赛实际候选输出经过独立方向/比分/大小球路由、英超清洗射门、
欧亚配对/两档经验、联合比分大小球及分联赛大小球经验。
无信号分支同样共用一个矩阵，全部渠道复用冻结策略的公共投影。
候选仍为`production_qualified=false`；下文通用正式推理及旧策略表
描述基础/正式门内的计算，不代表当前候选最终分布。
完整执行顺序与生效边界见[自动交付契约](LEAGUE_TOTALS_RUNTIME.md#可复用接线校验)。

## 1. 入口与边界

首次预测与临场调用均通过正式采集入口重新抓取三盘，首次合格观察固定为
“首次预测盘”，临场与该记录比较。同场基准保存在不可变账本，文件覆盖和模型阻断
不改变它。`first_seen_snapshot_v1`与旧原生初盘模式按模型登记策略隔离；
首次没有对照时不宣称已观察到变盘。采集时间和来源报价时间分开记录。
欧赔比较三项赔率与去返还率概率，亚盘/大小球比较盘口线和统一制式的两侧水位。
三盘不完整、当前MatchID/联赛/主客顺序/开球字段冲突、采集时间失效或模型未验收仍阻断正式结论。
用户已取消额外盘口合同与未来目标独立身份补证；水位比较按同公司、同制式执行，
不可比时显示未知，不伪造合同或独立核验标签。当前口径优先见
[ADMISSION_POLICY_CURRENT](ADMISSION_POLICY_CURRENT.md)。
详细契约见[MARKET_CHANGE_INTEGRITY](MARKET_CHANGE_INTEGRITY.md)。

- 发现/兼容入口：`prediction_system.py`
- CLI 真相源：`app/cli.py`
- 单场正式入口：`predict-match`
- 足彩 14 场入口：`predict-fourteen-issue`
- 稳定领域外壳：`domain/predictor.py::DomainPredictor`
- 主编排：`enhanced_prediction_workflow.py::EnhancedPredictor`
- 核心推理：`domain/inference.py::InferencePipelineService`

对子赔率参考已接入通用后验账本、当前五联赛候选交付、其他赛事轻量预测及14场盘口试运行。自动刷新严格赛前历史，
采用 `direct_shrunk_prior_v2`：同联赛前日对子及邻价对照各至少1场即可收缩调权，
小样本综合迁移限0.5个百分点，成熟日期窗方向冲突时阻断；保持真实三盘和
现有模型资格。五联赛交付绑定不可变调权回执并同步比分/O-U 联合矩阵。
详见 [PAIRED_ODDS_RUNTIME](PAIRED_ODDS_RUNTIME.md)。

`predict-match` 始终强制刷新最新盘口。`predict-fourteen-issue` 默认也强制刷新；仅
`--no-refresh-odds` 可用于离线调试，不能作为最新正式预测依据。

## 2. 单场预测生命周期

| 阶段 | Owner | 输入/输出与硬约束 |
|---|---|---|
| 请求规范化 | `app/cli.py`、`domain/constants.py` | 统一赛事别名与显示名；欧国联、欧冠、世界杯、国家队赛事使用独立 code；决定 SoT 或 `archive_only` |
| 实时准备 | `domain/live.py` | 定位真实 `external_match_id`，正式预测强制刷新快照，校验日期与主客队身份 |
| 历史输入隔离 | `domain/features.py`、`domain/odds.py`、`domain/review_learning.py`、`runtime/rag_store.py` | 历史样本必须满足 `record.match_date < 当前 match_date`；同日比赛不得进入训练/检索 |
| 联赛画像 | `domain/league_model_profile.py` | 注入 v2 画像、xG/近期 λ 权重、rho 与比分分布配置 |
| 联赛策略 | `domain/league_strategies/*` | 五大联赛分别拥有 outcome policy；英超/西甲/意甲/法甲还接管比分后置策略，德甲使用高方差方向策略 |
| 概率推理 | `domain/inference.py` | 队力、xG、Poisson/Dixon-Coles、多模型融合、欧亚盘、复盘偏置、调权账本 |
| 概率校准 | `domain/outcome_calibration.py` | 温度校准后，法甲启用门控感知 Top1 校准；模型由历史归档按比赛日 cutoff 自动构建，保持 argmax 不变 |
| 独立平局模型 | `domain/draw_market_model.py` | 五大联赛真实攻防/xG独立拟合及此前日期OOF调权资格审核；当前新模型均未通过，西甲保留原盘口模型；同日隔离与账本预算不变，详见 `DRAW_MARKET_MODEL.md` |
| 比分/O-U | `domain/postprocess.py`、`domain/postprocess_score_rerank.py`、`domain/score_projection.py` | 联赛比分重排；O/U 按联赛独立门控，意甲和世界杯保持中性 |
| 风险与解释 | `domain/inference_rules/triaxis.py`、`domain/upset_alert.py`、`domain/rag.py` | 三轴/临场资金、爆冷提示、相似盘/RAG；市场调权由 `adjustment_ledger` 控制累计迁移预算 |
| 三盘质量门 | `domain/market_quality.py` | 欧赔终盘、亚值终盘、大小球终盘缺一不可；失败输出 `blocked_shadow_prediction`，清空正式结论且禁止持久化 |
| 持久化 | `domain/persistence.py`、`storage/sot_persistence.py`、`storage/sot_store.py` | 保存前重查开球、生成及盘口时间；合格数据事务写入 SQLite machine SoT，原始采集与阻断原因追加留证；JSON/Markdown 保留兼容证据与可回滚导出 |
| 结果闭环 | `runtime/result_sync.py`、`result_manager.py` | 到期登记、赛果回填、准确率/RAG/复盘更新 |

2026-10-28 防平链路修复：确认护栏的 `applied` 以入口到出口的实际概率差计算，
意甲浅盘桥接即使提前返回也会进入既有阶段限幅与账本仲裁。账本分别记录最终决策
与概率首选；已接受的仅方向改判不再被后续温度校准覆盖，一次改判锁和概率预算仍生效。
恢复账本时同时校验概率链、决策链，拒绝不一致快照。

Top1 校准训练入口依次取冻结的 `top1_confidence_calibration.before`、
执行阶段 `temperature_calibration`、温度诊断账本的 `after`。
预算前温度候选及最终概率不能代替本阶段输入，入口未知则不进入训练。
球员档案及联赛分位缓存均带比赛截止时间，提供的采集/可用/更新时间必须严格早于该时点；
无可确认的球员历史输入时用此前真实赛果收缩攻防先验，缺少赛果则用中性先验。
旧版更新时间只用于保守过滤，不自动升级为认证赛前快照。

## 3. 三盘质量门

正式结论要求同时满足：

1. 欧赔终盘含有效 `home/draw/away`；
2. 亚值终盘含可解析盘口和主客水位；
3. 大小球终盘含有效盘口线和大小水位。

失败时：

- `prediction_blocked=True`
- `prediction="数据不完整"`
- `blocked_reason=missing_full_real_market:<缺失市场>`
- 模型原始方向、概率、比分仅保存到 `blocked_shadow_prediction` 供审计
- `persisted.archived=False`、`memory_updated=False`

访问验证墙属于抓取失败，不得降级成正式预测。

盘口装配必须保留抓取层实际提供的 `captured_at`、`match_id` 及身份来源字段，
与当前赛事记录核对，不补造独立身份已核验标签；由持久化时间门继续核对。北京时间前一晚抓取、
次日凌晨开球属于正常赛前证据；缺失抓取时间或赛后抓取仍须阻断，不能补造时间。

## 4. 通用基础联赛策略（候选最终分布另经上述路由）

| 联赛 | v2 画像 | outcome/比分状态 | O/U 正式状态 |
|---|---|---|---|
| 英超 | `premier_league_high_tempo_press_v2` | 专属 policy、outcome plan、比分重排与 preserve | 证据门控，最小边际 `0.30` |
| 西甲 | `la_liga_low_tempo_draw_v2` | 保守平局治理、`false-draw suppression`、比分 overlay | 证据门控，最小边际 `0.30` |
| 意甲 | `serie_a_tactical_away_shape_v2` | 专属 policy、比分 tail/coverage/preserve | 正式保持中性 |
| 德甲 | `bundesliga_high_variance_open_v2` | 高方差 outcome policy；比分 schema 未启用，保留窄 Top3 覆盖 | 证据门控，最小边际 `0.25` |
| 法甲 | `ligue_1_transition_home_volatility_v2` | 平局跟随/保护、比分 overlay；启用 Top1 置信度校准 | 证据门控，最小边际 `0.28` |
| 世界杯 | `world_cup_shared_v1` | 中立场地、淘汰赛上下文、90 分钟口径 | 正式保持中性 |
| 欧冠 | `champions_league_global_shrunk_v1` | 俱乐部跨联赛共享策略，未宣称独立校准 | 正式保持中性 |
| 欧国联 | `uefa_nations_league_global_shrunk_v1` | 国家队共享策略，独立赛事桶，不复用 friendly | 正式保持中性 |
| 国家队赛事 | `international_global_shrunk_v1` | 通用国家队入口；可用 `--league-hint` 指定澳客赛事名 | 正式保持中性 |

## 5. 持久化与 14 场语义

- SoT-backed：五大联赛 + 世界杯，写 archive、teams md、`MEMORY.md`、RAG、赛果同步登记。
- 非 SoT：`archive_only`，只写 archive、赛果同步登记和准确率派生，不写 teams md/MEMORY/RAG。
- `friendly` 仍是 reference-only；欧国联和国家队正式赛事不再降级到该桶。
- `--no-write`：单场预测关闭全部持久化。
- `predict-fourteen-issue`：逐场固定 `persist=False`；普通分支按期号块追加
  `fourteen_matches/14场赛事预测.md`，`--no-write` 关闭报告写出。
- 授权 `--issue-market-trial` 使用SFC固定14场、无窗口浏览器、完整重抓，
  只保存本期Markdown/JSON与冻结证据。恢复旧结果不构成最新刷新。
  逐场采集按开球余量设上限并回收超时进程；只有站点暂停或主盘口报价页
  明确要求访问验证时停止后续采集，单场故障保留检查点并继续。
  发送前复查14个固定成员、原始结论/快照散列、页面时效和开球余量；
  发送锁内再核验，UTF-8实际请求限20KB，Webhook接受与已读确认分开。
  最新批次见 [14场目录](../fourteen_matches/README.md)，契约见
  [FOURTEEN_MARKET_TRIAL](FOURTEEN_MARKET_TRIAL.md)。
- JSON读改写统一 `json_transaction()`，MEMORY使用共享文本事务；
  Harness业务阻断停止后续依赖阶段，不继续持久化。
- `prediction_memory_odds_samples.json` 与 RAG 三件套记录源指纹；查询前若
  archive、teams、赔率历史或快照已变化则自动重建。冻结推理期只在内存中重建，
  不写可变派生文件；普通查询和赛后刷新使用原子替换。
- SQLite schema v5 已完成硬门切换，`.okooo-scraper/runtime/sot_state.json`
  当前为 `mode=sqlite_primary`、`machine_sot=true`，正式库为
  `.okooo-scraper/runtime/prediction_sot.sqlite3`。
- `SotPersistenceFacade` 统一处理原始采集、三盘质量结果、冻结预测、赛果和 outbox；
  正式读取通过数据库归档视图完成。JSON/Markdown 不再是机器主读源，只保留原始证据、
  人工可读写回、兼容导出和 `json_rollback` 回滚能力。
- 每次切换必须通过 `manage_sot_cutover.py verify` 的完整硬门：数据库完整性、
  外键、schema、来源计数、冻结状态、赛果冲突、归档键和非赛果字段对账。
  2026-11-11 最终核验为 1438/1438 来源记录、674/674 归档键、非赛果差异 0、
  赛果冲突 0；自动回滚后重新切换演练通过。
- 历史迁移的 286 项证据缺口继续留在质量隔离边界：168 项缺 `as_of_time`、
  75 项三盘不完整、33 项缺 teams MatchID、2 项缺 external MatchID、
  8 项赛果隔离。这里统计的是问题记录，不等于 286 场比赛。
- 隔离记录只保留原始证据与原因，不得进入训练、回放、相似盘/RAG 调权、
  正式准确率或正式预测。解除隔离必须补得可独立核验的真实来源证据，并重新通过
  身份、时间、三盘门禁、迁移对账与切换硬门；禁止用推断值补造缺失时间或身份。

## 6. 赛后与回放

- 日常赛果：`pending-results` → `auto-sync-results`，必要时 `save-result`
- 批次闭环：`sync-pending-results-review`
- 赛季聚合：`build-season-master-review --season 2026-27`
- RAG 历史评估：`rag-replay-eval`
- 最新代码准确率：`prediction_system.py accuracy --json`，校验代码与输入指纹后读取全量正式 CLI 复算。
- 联赛独立平局验证：`scripts/validate_league_draw_models.py`，读取最新复算及冻结盘口证据。
- 历史归档统计须显式使用 `accuracy --historical`，不作为最新模型准确率。

`sync-pending-results-review --limit 20 --max-batches 5` 最多检查 100 条到期登记，
每条记录本轮只检查一次；未检查、最久未检查的记录优先，避免旧的缺赛果记录占满队列。
比分、归档和 Elo 逐场写回，准确率、MEMORY 样本、RAG 和复盘摘要在本轮结束统一刷新。
单场 `save-result` 默认仍即时刷新。JSON 的 `auto_sync` 区分 `total_due_count`
（本轮开始时的到期量）、`due_count`（本轮检查量）、`remaining_due_count`（剩余到期量）
和 `unprocessed_due_count`（本轮未检查量）；`derivative_refresh` 显示刷新结果及错误。
队列与预测归档使用跨进程文件锁、线程重入锁和三方差异合并；
网络查询在提交锁外，提交时重读最新文件，保留并发新增项和赛果。
archive 赛果读改写在同一文件事务内完成；runtime-only 已有赛果与新抓取比分冲突时
失败关闭，禁止自动覆盖，需走显式人工纠错流程。
首次认证赛前版本只写一次，后续认证版本进入 `latest_prematch_prediction`，
赛后版本进入审计旁路。复盘学习读取首次冻结版本，不能读取可变展示字段。

回放必须按比赛日 expanding walk-forward：训练、复盘、RAG、相似盘和校准样本都只能来自
严格早于该比赛日的数据，同日全部比赛预测完成后才允许进入后续训练。

## 7. 模型更新与验证边界

2026-10-18 正式链已接入 `domain/team_strength.py` 的攻防抵消修复、截止日前失球倾向
收缩估计、历史 xG 分母隔离及未来/过期伤停过滤；EWMA 修复也属于正式代码。
近期 EWMA 仅在双方截止日、逐场日期、有限非负攻防数据及样本数均合法时进入 λ，
基础 λ 同步进入融合 Poisson/Dixon-Coles。核验后的真实 xG/xGA 可进入融合，
缺失时明确标为 `lambda_proxy`，不能冒充独立 xG。贝叶斯使用合法的三项进球分布。
独立三分类模型以联赛、整比赛日分别训练；未通过当前版本认证收益门时只输出影子概率。

各渠道通过 `LatestAccuracyView` 读取 `runtime/latest_accuracy_source.json`
指定的当前赛季完整复算，校验实际执行代码、冻结输入、生产数据源及重抓原始文件指纹。
指针缺失、待完成或指纹失配时阻断，禁止按目录名或修改时间回退旧批次。
2026-10-28 最新重抓遇到人工验证，完整统计待完成；当前进度见
[重抓清单](../../refreshed_accuracy_2026-10-28/fetch_manifest.json)。
旧修复版、旧训练版和原始输入保留用于审计，不能宣称为最新数据统计。
复算仍属于历史重建，不能称为新赛前实战收益。
旧实验与旧入口已移出活跃目录，恢复清单见
[统一清理报告](../../latest_only_cleanup_2026-10-28/report.md)。
真实赛前统计只允许读取不可覆盖的赛前版本；生成及记录时间均严格早于开球。

2026-10-28 后处理采用以下约束：

- 单阶段封顶仅处理调整前后首选差都不超过 2 个百分点的翻转。调整后优势已拉开时，
  原候选仍须经过来源去重、联赛翻转权限和累计迁移预算检查。
- 单阶段和累计封顶均同时约束另外两个结果；不得发生锚点只压过一项、第三项反而越位。
  审计保留原候选概率、封顶概率及实际首选。
- 球队属性客胜路线使用 `P(客胜)-max(P(主胜),P(平局))` 的欧赔优势；
  主队市场优势不能为客胜路线加分。
- 只改方向的规则保留原概率，同时检查该方向升为首选所需的最小质量迁移是否超出剩余预算；
  超预算、重复来源或第二次反向翻转均拒绝。

当前后处理已包含上述约束。全量计数以最新代码报告为准，不并列引用旧A/B指标。
此前三分类及家族融合平局候选仍保持影子身份。
2026-10-28 按用户明确授权新增独立盘口平局二分类模型，西甲正式参与概率调整，
其他联赛正式计算展示但不改综合概率；详见 [正式平局模型](DRAW_MARKET_MODEL.md)。
历史候选证据见 [平局验证报告](../../league_draw_validation_2026-10-28/report.md)。

2026-10-27 大小球统计与学习统一采用亚洲盘拆注结算：
`domain/totals_settlement.py` 区分全赢、半赢、走盘、半输、全输。
命中率表示全赢或半赢场数 / 非走盘的已提交方向场数，半赢和半输另列，
该指标不代表 ROI。`ou_neutral`、`stakes_neutral` 或 `conviction.commit=false`
均不提交方向；禁止用 Top1 比分和赛后盘口补出大小球预测。
存在赛前冻结版本时，准确率和复盘优先读取该版本；旧记录按
`unverified_stored_prediction` 单独标记，不能作为正式模型提升证据。
自动大小球学习仅使用已认证、严格早于截止日的赛前冻结预测。
学习缓存使用 `ou_settlement_schema=2`，旧口径缓存自动重建。
实时学习默认排除当天比赛。没有大小球出手样本时保留中性模型评分，
不能把“缺少观测”当成“0%命中率”降低模型权重。

复盘调权后由 `finalize_over_under_decision()` 重新检查最终概率边际、
市场同向及原有联赛门槛，诊断写入 `over_under_final_guard`。
最终门控只能保留或撤销已有出手；原观望/动机否决不得被后处理复活，
调权改向也转观望。正式 `over_under.side` 与最终 `conviction` 保持一致。
2026-10-27 基础均值与盘口量级修复限定在大小球专属计算：
球队赛前攻防倍率记录 `per_team_baseline` 与排他的历史截止日。
当双方倍率来自同一赛前联赛分母时，OU 总 λ 按该分母 / 配置分母换算，
避免用当季均值归一化后再乘回另一固定均值。胜平负与比分共享 λ 保持原有计算。
诊断分别写入 `goal_baseline`（`scope=over_under`）和 `ou_goal_total_calibration`；
OU 的 `total_lambda` 是校准后的大小球均值，与比分模型均值可能不同。

五大联赛在完整真实三盘门通过后，使用大小球终盘线及去水价格反解绝对总进球锚。
整盘剔除走盘份额；四分盘先将相邻盘口原始赢输份额按半注合并，再归一化。
市场权重为 `min(0.85, 5 / (双方最小赛前球队样本数 + 5))`，
五场先验沿用队力层收缩口径；输入与截止日仍按联赛独立。
新分支不额外叠加终盘水位概率加成，后置复盘与最终出手门槛继续生效。
`probability_basis=nonpush_stake_share` 表示剔除退注份额后的赢输占比，
整盘/四分盘不可把它当成单场获利事件概率；Brier/NLL 的二元验收仅比较半球盘。
非五大联赛保留原有路径。此前全局四分线/联合反解候选仍未启用。
后续需以独立赛前冻结数据完成概率与出手门槛的联合验收；
不能按同一批赛果降低出手门槛或使用无日期的连续 EWMA 字段。
旧扁平近期字段仍被拒绝；当前正式接线只接受 `chronological_ewma_v2` 的完整日期契约。
门控影子回放结果不能替代新代码实际生成的赛前冻结验证。

比分 `under3-score-consistency-guard` 同步遵循大小球出手状态：
观望、动机中性、未提交或不可用时保留原候选排序与权重；
只有有效小球方向且盘口不高于 3、小球概率领先时才执行既有 3–1 / 2–2 惩罚。
最终混排继续使用原有联赛/盘口尾部门控，不额外增加高比分名额。

2026-10-27 融合整改：十个展示组件并非十份独立学习证据。
Ensemble 展开为基组件实际权重，显式移除不回流；未知或非有限权重不得参与。
`component_audit` 冻结输入来源、算法实质、家族权重；
融合 xG 按实际输入标记 `prior_date_understat_xg_xga` 或 `lambda_proxy`。
主链取消按单组件历史准确率给内层平均加权。
`domain/fusion_learning.py` 取代原单模型 NLL 好转即加 2% 权重的逻辑：
用认证赛前同场概率拟合正则化凸组合、50% 固定收缩，
60 场历史后逐日扩展验证，至少 30 场 / 5 个验证赛日，
同时改善原融合与市场 NLL、Brier 且首选不退步才启用。
未来/同日/无日期评级拒绝进入历史预测。逐日实际赛果评级重建与连续 EWMA
的额外调权仍作为挑战者验证，不因为本轮影子最优即自动上线。
完整规则见 [赛前证据与模型验收](PREDICTION_EVIDENCE_GATES.md)。

2026-10-28 末端方向守护、温度、Top1 与精算平局校准统一通过调权账本，
最后再冻结账本及平局质量归因。报表实时刷新失败会阻断该场，禁止通过旧快照补载恢复结论。
严格 MatchID 抓取须从独立赛程定位并比对 ID；请求回填字段不能证明身份。
最新历史复算入口为 `prediction_system.py replay-latest-accuracy --inputs ... --output ...`；
整个临时项目、归档及检索空间隔离，不联网、不写回预测。看板日期窗口统一作用于
准确率与逐场明细，未来未完赛赛程独立读取当前 SoT。

后续显式停用：默认不再计算 ensemble，其原平均权重直接分配到基础组件；
意甲停用固定系数 LR，Bayes 组合停用未优于单独 LR 停用，因此保留。这是用户根据消融要求的
明确策略，不能当作认证训练增益；动态训练和异常回退均不可恢复停用分支。
活跃组件及停用名单随 `component_audit`、调权诊断冻结。

2026-10-28 飞书增强卡片统一通过 `feishu_prediction_layout.py` 渲染：
按冷门风险排序，每场一个短块：概率、风险策略、模型/盘口/综合方向、比分与大小球。
初即盘、风险依据、独立平局模型及采集时间保留在配套网页截图；网页详细块复用同一布局模块。
移除星级、平均信心、长概率条与原始审计 JSON；中性大小球明确标为不下注。
比分只在存在绝对概率审计时附百分比，模型 λ 不再冒充独立 xG。
排版不改预测或持久化数据，预测生成、盘口采集和排版时间分别展示。
nightly/prematch 复用同一构建器；发送使用 UTF-8 JSON，避免中文转义放大消息。

## 8. 调度现状

- 五大联赛 nightly：`run_nightly_predict.sh` → `daily_auto_predict.py --mode nightly`
- 五大联赛 prematch：`run_prematch_predict.sh` → `daily_auto_predict.py --mode prematch`
- 每日复盘：`run_daily_review.sh`
- 本机 nightly 周末 18:00 / 工作日 20:00，prematch 每 600 秒，review 每天 13:00。
  nightly 全局按开球时间排序；每次执行/重试前复查开球，单次超时 360 秒。
  两种模式均强制刷新三盘并显式使用 `local-chrome`，共用进程锁。
  实际配置、加载方式与运行证据见 [调度现状](SCHEDULER_CURRENT.md)。
- `scripts/world_cup_prediction_timer.py` 当前不存在，因此任何旧文档或 skill 中的该命令均不可执行；世界杯目前没有仓库内可用的独立定时器入口。

## 9. 验证清单

采集脚本构造、联赛路由及发布写回现已按阶段拆分；完整预测入口继续拥有冻结上下文。
回填批量事务、逐日证据、文档检查及完整回归退出命令见
[维护与验证链](MAINTENANCE_RELIABILITY.md)。

```bash
python3 -m unittest test_market_review_snapshot test_temporal_market_integrity
python3 -m unittest test_outcome_calibration test_bundesliga_strategy
python3 -m unittest test_cli_persistence test_prediction_persistence
python3 -m unittest discover -s . -p "test_*.py"
```

测试结果以当次运行输出为准，当前更新验收记录见 [调度现状](SCHEDULER_CURRENT.md)。
