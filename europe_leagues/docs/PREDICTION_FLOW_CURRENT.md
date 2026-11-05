# 正式预测全流程（当前真相源）

> 状态日期：2026-11-05  
> 适用赛季：五大联赛 `2026-27`；世界杯 `2026`  
> 本页描述当前运行链。历史赛季研究文档中的样本指标和实验结论不自动代表当前 live 行为。

## 1. 入口与边界

首次预测与临场调用均通过正式采集入口重新抓取三盘，首次合格观察固定为
“首次预测盘”，临场与该记录比较。同场基准保存在不可变账本，文件覆盖和模型阻断
不改变它。`first_seen_snapshot_v1`与旧原生初盘模式按模型登记策略隔离；
首次没有对照时不宣称已观察到变盘。采集时间和来源报价时间分开记录。
欧赔比较三项赔率与去返还率概率，亚盘/大小球比较盘口线和统一制式的两侧水位。
三盘不完整、身份/公司/规则/原始制式未证实、模型未验收仍阻断正式结论。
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
| 持久化 | `domain/persistence.py`、`storage/_jsonio.py` | 保存前重查开球、生成及盘口时间；SoT 联赛完整写回，其他赛事只走 `archive_only`；锁内重读并合并本轮差异 |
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

盘口装配必须保留抓取层提供的 `captured_at`、`match_id`、`identity_verified`、
`identity_source` 与独立赛程证据，再由持久化时间门核对。北京时间前一晚抓取、
次日凌晨开球属于正常赛前证据；缺失抓取时间或赛后抓取仍须阻断，不能补造时间。

## 4. 当前联赛运行策略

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
- `predict-fourteen-issue`：逐场计算固定使用 `persist=False`，整期只写
  `fourteen_matches/14场赛事预测.md`；`--no-write` 仅关闭该 Markdown 报告写出。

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

```bash
python3 -m unittest test_market_review_snapshot test_temporal_market_integrity
python3 -m unittest test_outcome_calibration test_bundesliga_strategy
python3 -m unittest test_cli_persistence test_prediction_persistence
python3 -m unittest discover -s . -p "test_*.py"
```

测试结果以当次运行输出为准，当前更新验收记录见 [调度现状](SCHEDULER_CURRENT.md)。
