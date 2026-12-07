# 当前代码结构与处理优先级评审

评审日期：2026-10-30。对象：当前工作区 `europe_leagues/`，包含未跟踪源码，另核对仓库根运行角色入口、依赖和启动约定。

后续修复：下列五项 P1 已按优先级实施修复，具体行为、回归与数据保护证据见 [P1 修复报告](p1_repair_2026-10-30.md)。本文缺陷描述与旧验证数字保留为修复前评审记录；生产资格缺口仍须独立处理。

后续结构整理：源码职责与活动入口已逐项登记，当前契约见
[源码归属与入口](europe_leagues/docs/SOURCE_LAYOUT.md)及
[全量索引](europe_leagues/docs/SOURCE_INVENTORY.md)。
这完成了职责和调用入口的整理；未跟踪代码的提交、隔离检出复现与生产准入仍是独立事项。
本轮完整结果见 [源码归属整理报告](source_layout_repair_2026-10-30.md)，
其中区分隔离源码入口加载通过与完整依赖/真实预测验收尚未完成。

继续整理的代码现状：七份研究实现已物理迁入 `scripts/research/`，旧入口保留；
推理的球队情报、进球基线和模型融合已抽出显式输入输出；
基础证据时钟下沉到 runtime，并补齐核心依赖锁与可重复独立交付审计。
对应验证报告见 [结构续作](source_stage_repair_2026-10-30.md)。
下文的原问题规模和路径仍是修复前记录，不代表后验仲裁、比分重排或生产准入已全部完成。

## 当前判断

目前最重要的是接通可认证的生产数据与完整推理，而不是继续堆叠预测规则。新增原生特征生产与重算门已经存在，但正式主链仍处于观察模式；四阶段训练、不可变 champion、完整联合分布验收也未完成。应保留现有阻断，不能通过修改布尔值恢复公开预测。

本轮重点保留 5 项 P1：反向赛果匹配不换分、严格采集接受未核实身份、重算写回导致预测版本分裂、共享 Chrome 生命周期冲突、API 慢预测重复执行。前三项中的赛果与重算写回、以及 API 租约完成隔离验证；浏览器身份与生命周期来自源码路径和并发时序分析，未启动真实浏览器复现。下面区分确定缺陷、生产资格缺口与维护欠账。

## 范围与证据口径

| 项目 | 本轮结果 |
|---|---:|
| 应用 Python 文件 | 443 |
| 源码总行数，包含测试与支持脚本 | 143,482 |
| 测试文件 | 118 |
| 非测试文件 | 325 |
| 未跟踪 Python 文件 | 280 |
| 其中未跟踪非测试文件 | 189 |
| 应用根目录非测试 Python 文件 | 77 |
| 全文件 AST 解析错误 | 0 |

采用全量目录、函数规模、静态导入图扫描，并按采集、存储、推理、资格、发布、验证六组深入检查关键调用链。全文件结构扫描不等于逐行穷尽所有执行路径；包含函数内延迟导入的图也不能用来断言程序启动必然发生循环导入异常。

本轮没有重跑完整测试集。先前固定批次证据为 1,662 项、0 失败、0 错误、1 跳过；该结果不能代替本轮新增缺陷探针，也不能证明模型已经合格。

真实覆盖引用 2026-10-30 既有固定审计：1,752 条原生赛事观察、402 条截止日前完赛观察、0 合格 xG 叶、0 合格新四维强度、324 条旧特征全部拒绝。它们有各自 `as_of`，不是本轮重新联网获取的最新数据。

## 优先处理清单

| 顺序 | 类型 | 处理项 | 完成判据 |
|---|---|---|---|
| 1 | 确定缺陷 | 先修事实身份、比分方向、写保护传播与采集/API 生命周期 | 反向比分正确或明确拒绝；保护版本不被旁路覆盖；严格身份来自源核验；并发任务互不关停或重复执行 |
| 2 | 生产资格缺口 | 双源比赛/球队身份、90 分钟赛果、原生特征覆盖与正式消费接通 | 实际源原文、时间、身份与逐维重算闭包合格；完整推理实际消费同一冻结输入 |
| 3 | 生产资格缺口 | 四阶段训练、首包市场基线、后续不可变 champion 与联合指标 | 按联赛和北京时间整日隔离重算训练/OOF/校准/评估；独立验收通过才授予生产资格 |
| 4 | 发布工程欠账 | 当前源码纳入可复现交付范围 | 189 个未跟踪非测试模块逐项归属；声明解释器与依赖；隔离检出可运行正式入口 |
| 5 | 架构欠账 | 拆分超长推理阶段并收口跨层依赖 | 阶段输入输出显式、顺序固定、旧概率与阻断行为一致；代码根绑定随重构同步 |
| 6 | 架构欠账 | 统一采集会话与入口，整理脚本和文档 | 专用浏览器策略一致；活动脚本调用有清单；当前状态与历史证据分开 |

## 本轮保留的 5 项确定缺陷

### 1. 反向匹配后未交换比分，赛果落到相反球队

严重度：P1。置信度：10/10。

位置：[result_manager_teams_io.py:369–376](europe_leagues/result_manager_teams_io.py#L369-L376)，调用方为同文件 `save_result`。

球队名匹配接受 `orientation="reverse"`，但写回时仍使用调用参数的主客比分。请求 `Beta vs Alpha, 2–0`，若匹配到日期窗口内的 `Alpha vs Beta` 行，实际保存成 `Alpha 2–0 Beta`；若已证明是同一比赛，正确转换应为 `Alpha 0–2 Beta`。进球与胜负会继续传播到归档、记忆和评级。

```python
actual_score = f"{home_score}-{away_score}"
actual_winner = self._parse_score_to_winner(actual_score)
cols[3] = actual_score
```

分组审查用当前完整方法和内存文件替身验证了这一非对称比分路径，没有读写真实赛果。应优先拒绝缺少赛事迁移/身份证明的反向匹配；若保留此维护能力，则按已核实方向统一转换比分、胜负及返回对象。

### 2. 严格身份模式提前接受未核实的在线 MatchID

严重度：P1。置信度：10/10。

位置：[okooo_save_snapshot.py:3885–3894](europe_leagues/okooo_save_snapshot.py#L3885-L3894)，关联同文件 `main` 和 `domain/live.py`。

没有移动端赛程 URL 映射的赛事会先走在线球队搜索；该分支没有传日期和开球时间，找到候选 ID 后在严格校验前返回。搜索器还允许标题仅命中一支球队。后续把请求中的日期和双方写进 payload，并依据严格模式标志写 `identity_verified=True`，实际候选没有取得对应的独立赛程证明。

```python
if isinstance(online, dict) and online.get("match_id"):
    return online
```

这是旧日期、反向对阵或单队误匹配条件下的采集身份误标，不能据此宣称已突破下游独立 fixture/发布门。在线搜索应只生成候选；返回前必须核验源联赛、日期、时区后的时间、主客顺序及状态，未完成则明确阻断。

### 3. 归档已保护赛前版本，重算仍覆盖 teams 方向

严重度：P1。置信度：10/10。

位置：[result_manager_reanalysis.py:1111–1119](europe_leagues/result_manager_reanalysis.py#L1111-L1119)，关联 [result_manager_archive.py:760–781](europe_leagues/result_manager_archive.py#L760-L781)。

已有赛果，或不合格的新版本遇到冻结赛前预测时，归档层会设置 `prediction_write_protected` 并恢复原方向。重算入口不消费这一保护结果，仍把原 replay payload 写进 teams，且默认允许更新已完赛行。由此 archive 保留赛前主胜，teams 变成赛后客胜；以 teams 为先的统计/展示会读到另一版本。合法的新赛前版本有独立分支，不应被这里的修复误伤。

```python
self._archive_prediction(archive_entry)
if prediction_payload.get("teams_match_id"):
    teams_updated = update_teams_md_prediction_notes(..., [prediction_payload], ...)
```

分组审查的内存控制流验证确认保护后仍写 teams，返回 `teams_updated=1`。这是两个存储面的保护契约不一致；普通显式维护能力本身不是缺陷。应将保护状态作为写回回执向上传播，受保护时仅保存 replay 审计，历史展示投影另建明确版本。

### 4. 先退出的采集进程会关闭另一任务借用的 Chrome

严重度：P1。置信度：10/10。

位置：[okooo_save_snapshot.py:1754–1763](europe_leagues/okooo_save_snapshot.py#L1754-L1763)，调用方包括快照、赛程、SFC 与赛果采集。

进程 A 在默认端口启动 Chrome 并登记退出清理；B 发现已有 CDP 端口后借用同一浏览器。A 结束时无条件杀进程、删除 profile，B 的 target 即使独立也随整个 Chrome 一起断开。nightly/prematch 共用锁不能保护手动 CLI、每日 review 等其他采集进程。

```python
def _cleanup(_p=proc, _d=str(profile_dir)):
    _p.kill()
    shutil.rmtree(_d, ignore_errors=True)
atexit.register(_cleanup)
```

该结论由当前源码所有权及明确并发时序确认，未实际启动浏览器复现。应选择独占端口/profile/进程，或独立常驻管理器持有 Chrome 并借还 target；可供其他任务复用的实例不能由某个短期采集进程任意关闭。

### 5. API 租约过短可重复执行预测

严重度：P1。置信度：10/10。

位置：[app/api.py:107–117](europe_leagues/app/api.py#L107-L117)，关联 [storage/run_dag.py:47–90](europe_leagues/storage/run_dag.py#L47-L90)。

API 将请求期限设为首次请求后 6 分钟，但 `dag.execute(...)` 使用默认 120 秒租约和两次尝试。预测执行或等待 `predict_lock` 超过 120 秒时，另一个同键请求会接管尚在运行的节点，再进入预测函数。`predict_lock` 只能串行执行，不能消除第二次调用；传入 DAG 的幂等键也没有传给实际 `self.predictor(inputs)`。

```python
with self.predict_lock:
    raw = self.predictor(inputs)
execution = self.dag.execute(run_id, "predict", predict)
```

隔离探针用两个执行者和显式测试时钟，模拟第 121 秒的租约接管，实际记录到两次同键调用。第二次成功，第一次在回写时抛 `RevisionConflict("node_lease_lost")`。没有联网、没有调用真实预测器，临时账本已删除。该探针证明重复工作与租约丢失；没有证明真实外部消息已重复发送。

建议统一 API 执行期限与租约，在排队后重新核验期限与节点所有权，并将幂等身份传递到实际预测执行边界。长期任务如允许超过固定租约，需要可靠续租和执行者隔离，不能只依靠最终结果写入去重。日常调度器已显式设置更长预测租约，不能据此认为 API 也受到同样保护。

## 生产链尚需接通的具体位置

### 新原生特征门与完整主链之间仍有缺口

- [enhanced_prediction_workflow.py:1170–1178](europe_leagues/enhanced_prediction_workflow.py#L1170-L1178) 仍调用旧 `record_strength_features`。
- [enhanced_prediction_workflow.py:1568–1580](europe_leagues/enhanced_prediction_workflow.py#L1568-L1580) 使用 `v2-observed/team_strength` 四维契约，尚未切到 `native_league_xg_rate_v1/native_league_history`。
- [domain/inference_consumption.py:306–307](europe_leagues/domain/inference_consumption.py#L306-L307) 明确返回 `production_qualified=False`。
- [domain/publication.py:52–54](europe_leagues/domain/publication.py#L52-L54) 对该观察消费包继续阻断。

这些是当前明确的实施边界，不是门控误判。仅将特征版本改名仍不足以接通生产：实际推理使用的 xG、队力、阵容、状态、策略与融合参数必须逐项绑定完整原生来源、时间和变换。应先取得真实合格叶与历史覆盖，再接生产消费路径。

旧覆盖中的 5 次 Sofascore 403 不能泛化为“澳客没有数据”。本会话先前已用项目专用 Chrome 访问 MatchID 1328141 的移动端欧赔页并取得数据；这是页面可访问的证据，不能代替盘口原生时间、初盘证明、双源身份或阵容资格。

### 四阶段窗口存在，训练谱系与完整比较还未完成

[domain/candidate_execution.py:313–337](europe_leagues/domain/candidate_execution.py#L313-L337) 当前候选消费给定系数、市场 offset、identity 校准、禁用相似盘与内部零仓位风险分支。[同文件:362–373](europe_leagues/domain/candidate_execution.py#L362-L373) 明确限定市场基线，拒绝 champion。

已有冻结队列、样本复核和重新计算指标是基础设施，但不能证明四阶段参数均从对应冻结训练输入得到。需保存并重算各阶段输入与输出、命名算法和参数谱系；先完成首包市场基线验收，后续 champion 必须在预注册前绑定不可变版本。非 identity 校准与联合比分/大小球指标另行独立验收。

## 超长函数与边界耦合

| 文件或函数 | 当前规模 | 建议处理职责 |
|---|---:|---|
| `okooo_save_snapshot.py` | 5,028 行 | 浏览器会话、比赛定位、各市场解析、来源登记与落盘 |
| `domain/inference.py::run` | 2,213 行 | 队力/λ、概率融合、市场校准、联赛策略、联合分布与阶段观察 |
| `domain/postprocess_review_adjust.py::apply_review_outcome_adjustment` | 1,151 行 | 复盘资格、信号计算、有限调权、结果装配 |
| `domain/inference_draw_guard.py::_evaluate_draw_confirmation_guard` | 918 行 | 平局信号、支持门、风险解释与应用决策 |
| `domain/postprocess_score_rerank.py::_rerank_top_scores_legacy` | 796 行 | 原始比分、候选排序与展示决策 |
| `EnhancedPredictor.predict_match` | 580 行 | 采集、冻结、推理、终审、发布与派生写回 |

本段记录初始审查状态：当时 `InferencePipelineService` 通过十个 mixin 拼接行为，
共享大量 `self` 状态；静态图还包含 `storage → domain`、`domain → scripts` 与
`collectors → 根脚本` 等反向依赖，并形成 105 模块和 5 模块两个强连通集合。
这些历史计数包含延迟导入，不等于启动故障，也不能作为重构后的当前规模。
后续已完成显式阶段抽取与领域/报告脚本解耦；本轮又将十组 82 个辅助方法迁入
`domain/inference_rules/`，主服务解除多重继承，旧类只保留直接调用兼容。
状态和回调依赖已由 Protocol 具名声明，尚不能宣称服务状态完全独立。
当前规模及验证结果见 `inference_mixin_repair_2026-10-30.md`。

建议优先把推理阶段收口为显式输入与返回值；将终审、发布和持久化编排留在应用层。存储引用和散列协议应形成小型共享契约，领域规则继续在消费端验证。报告渲染通过调用接口连接，减少领域层直接导入脚本。

重构采用小步移动，不顺便改数学逻辑。每一步核对固定冻结输入下的阶段结果、概率、比分顺序、三盘阻断、同日 cutoff 和发布引用，并更新实际执行根绑定。不能机械搬文件后仍依靠旧函数名或旧散列授资格。

## 仓库、运行环境和文档

未跟踪模块包含 `feature_transforms`、`native_qualification`、候选执行/验收、Publisher、API、追加账本、备份闭包与联赛策略等核心依赖。当前工作区能运行，不代表单靠已提交代码就能复现。先整理源码、测试、文档、配置与运行产物归属，再按明确范围交付；本轮没有提交或暂存。

应用根目录仍有 77 个非测试 Python 文件。应按实际调用保留兼容入口，把维护/研究脚本逐步移到 `scripts/`；移动前先核对 CLI、launchd、技能和外部调用。118 个测试文件可以按领域组织，同时保留正式发现命令；测试工作区统一使用 `temp/europe_leagues` 布局，将父级 MEMORY、账本与派生物都纳入同一可清理的隔离根。

根依赖文件目前没有版本约束，也没有 Python 最低版本声明；运行代码使用 `co_qualname`、`co_exceptiontable` 等较新解释器能力。本机使用的 Python 3.13 是当前环境事实，部署契约需要显式记录。PostgreSQL 影子适配未完成真实服务验收，继续使用现有事实写入口与 SQLite 审计库，不以存在适配器作为切换依据。

`docs/ARCHITECTURE.md` 仍含“54 个测试、902 passed”等历史数字，与当前目录及固定批次不符。`V2_IMPLEMENTATION_STATUS.md` 顶部已补新状态，但正文保留多批历史待修项；维护时应把当前状态矩阵和历史执行日志分开，避免重复实施已修漏洞。先前内置浏览器失败与后来专用 Chrome 成功也应按时间和浏览器环境分别表述。

## 本轮验证与保留边界

已完成全文件 AST 解析、模块/函数规模与导入图扫描、六组关键调用链审查、跨组契约复核和两个隔离 DAG 时序探针；分组另有赛果、重算与回填函数的内存替身验证。冻结上下文的 `isolated_run`/`ExitStack` 清理已存在，不能把异常残留作为未修缺陷重复报告。

本轮不授予模型、预测、投递或仓位资格。未改业务源码、未激活模型、未切换事实源，也没有额外外发消息。新增评审文件与证据用于下一轮处理。

## 交付文件

- [5 项重点缺陷 HTML](code_structure_review_2026-10-30/defects.html) 与 [结构化清单](code_structure_review_2026-10-30/final_comments.json)。
- [全量源码结构清单](code_structure_review_2026-10-30/inventory.json)、[静态导入图](code_structure_review_2026-10-30/import_graph.json)、[源码指纹](code_structure_review_2026-10-30/source_fingerprints.json)。
- [API 租约隔离探针](code_structure_review_2026-10-30/dag_lease_probe.json)。
- 分组覆盖与补充证据：[采集](code_structure_review_2026-10-30/data_notes.md)、[存储/发布](code_structure_review_2026-10-30/storage_notes.md)、[验证](code_structure_review_2026-10-30/verification_notes.md)。分组候选多于最终保留的 5 项，不能把分组候选计数当作最终清单数量。
- [跨组契约复核](code_structure_review_2026-10-30/cross_group_review.md) 支持保留这 5 项，并明确了下游已有的保护和判断边界；[交付散列索引](code_structure_review_2026-10-30/evidence_index.json) 记录最终文件指纹。
