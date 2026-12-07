# 赛前决策冻结与统一选项裁决

## 普通冻结赛果评分接线（2026-11-07）

`domain/freeze_scoring.py` 独立消费已通过 v3 准入的普通冻结记录，使用已冻结概率、
已封存选项与原生推理目标绑定赛果，计算 NLL、Brier、首选、概率前两项、保护覆盖和选项成本。
不调用当前模型重算。缺少原生赛果绑定的记录仅显示评分受阻，不影响预测准入。
赛果使用现有留有原文散列的原生事实；未补证的比分口径为 `provider_unspecified`。
2026-12-03 比赛页补证核对FT标记、第二半场/全场结束一致、无加时开始及无点球结果，
通过才标记`normaltime`。补证重新解析保留的比赛页和联赛列表，拒绝只修改期间标签。
冻结评分、夜间验证、新信息评估共用这一来源核验。单源期间核验不授予模型生产资格；
正式事实写回还须当前SoT赛程及冻结身份核验，调用现有ResultManager。
新合格冻结独立登记`result_only`队列；候选预测仍不走正式预测登记。
失败/未知记录可继续补证，重复或重启不重复统计，陈旧缓存不得覆盖更新赛果。

按联赛、实际窗口协议、冻结决策/模型版本分别建分母；同组重复目标全部排除。
旧 v2、开球及之后的采集/推理/冻结、散列和身份冲突均不计入评分。
待完赛、评分受阻、准入拒绝分别列示。赛果修订追加 `prematch_decision_scored` 账本，
重复评估保持幂等；每轮从当前准入与当前事实重建分母，失效结果不会沿用旧评分。
与九分支 `prematch_increment_scored` 完全独立，不把 early 样本改称 T60/T30。

临场调度每轮与结束时调用普通评估，空轮同样调用；赛果刷新沿用原生采集器及访问熔断。
独立入口：

```bash
../.venv/bin/python3 -B scripts/audit_decision_freezes.py \
  --freeze-dir .okooo-scraper/runtime/prematch_freeze \
  --protocol-name actual_T60 --minimum-minutes 50 --maximum-minutes 60 \
  --score-results --output /已有目录/普通冻结评分.json
```

只有显式 `--refresh-results` 才联网刷新。评分接线不授予生产资格，也不是准确率提升证据。

2026-11-07：按代码设计优化授权实施。此变更提供可审计的完整决策及约束接口，
不改变概率权重、生产25%遗漏上限、14场盘口试运行20%上限或原有必保第二方向。

盘口过程证据另由采集入口按实际时钟冻结，见
[MARKET_PROCESS_OBSERVATION](MARKET_PROCESS_OBSERVATION.md)。
过程观察回执不替代真实推理输入与完整决策冻结，尚未成为选择器或概率模型输入。

`domain/selection_policy.py` 继续作为 CLI、卡片、归档和票池的共同规则入口。
它将原有规则拆为数量约束 `minimum_count`、必保方向 `mandatory_labels`、
排序 `ranking`，交由 `domain/selection_solver.py` 枚举七个非空胜平负集合。
选择器先满足数量与所有必保方向，再以排序挑选最小集合；显式预算不足返回
`constraint_conflict`，不自动扩预算或解除保护。现有策略预算仍为最多三项。
票池的合法选项枚举也复用同一入口，跨场预算和暴露分配继续由票池负责。
兼容字段 `minimum_selection_count` 仍表示最终保护数量；新的
`selection_constraints.minimum_count` 表示规则要求的数量下限，两者用途不同。
目前低于60%的原第二方向仍是硬约束，新的接口不自动解锁此前失败的研究候选。

临场调度器继续在现有开球前50—60分钟窗口调用 `freeze_prematch`。
新冻结格式为 `prematch_decision_v2`，保留原顶层字段并新增 `decision` 与
`decision_sha256`。完整决策包含原输出、概率来源、选择规则、风险信息、
候选回执引用及决策代码散列；阵容、伤停与三盘原文继续保存在 `snapshot` 中。
缺失的选择规则如实标记 `selection_policy_present=false`，不事后补造。
模型版本与参数以原结果中的不可变回执引用为准，不把记录时的本地模型冒充推理版本。

文件名同时使用盘口和完整决策散列。同一盘口的不同决策各自留证，相同决策重试
幂等；旧文件不覆盖。新记录使用真实记录时间，并满足
`本轮开始 <= 采集时间 <= 记录时间 < 开球时间`，拒绝未来采集和开球后补冻。
同目录临时文件经写入、fsync后使用不可覆盖的原子链接发布，并在结束时清理。

正式、候选、阻断分别记录 `disposition`。已授权交付的候选保留
`production_qualified=false`；阻断场的顶层概率为空，有概率时单独保存
`shadow_probabilities`。全部冻结仅用于赛后复盘与台账，不作为预测特征，不自动
获得真实线上验收资格，也不倒签旧样本的赛前可用时间。

验证入口：

```bash
../.venv/bin/python3 -B -m unittest test_selection_policy test_selection_solver test_prematch_freeze test_daily_auto_predict
../.venv/bin/python3 -B scripts/audit_selection_design.py --output /已有目录/selection_comparison.json
../.venv/bin/python3 -B scripts/run_regression.py --output /已有目录/regression.json
```

215场比较基线是此前封存的 D0 重建策略，不是原始赛前线上策略，也不证明准确率提升。
下一次调权或第二选项实验应使用独立预注册及新冻结验收队列，不改写旧实验散列。

## 2026-11-07 接线与输入绑定

候选交付在 `league_trial_delivery.project` 完成原有不可变回执复算后，
由 `domain/selection_decision.py` 构建 `candidate_observation` 决策。
不修改固定模型路线或原有授权依赖模块，因此不需要迁移模型包，也不忽略依赖散列。
独立决策记录绑定概率、三盘、比赛身份、回执引用、策略和自身代码散列。
候选继续保留 `prediction_blocked=true / production_qualified=false`；
普通选择入口对阻断结果仍然拒绝，观察策略仅由已验证的候选交付入口产生。

适配器 `candidate_selection_context_v1` 明确将大小球输入标为
`asian_nonpush_stake_share`，不会补造无条件事件概率；休息字段只代表同联赛比赛间隔。
欧亚方向用同公司欧赔主胜概率变化与亚盘主队支持变化判定；同线时才使用水位概率变化。
无有效配对公司标为 `unknown`，不当作一致。原数值审计保留。
缺少独立模型概率明确标记缺失，不将带市场offset的基线冒充纯模型。

正式公共投影将既有策略和最终告警保护一次合成并冻结；
已经带 `selection_decision_v1` 的结果复用其策略及版本，不以当前代码重算。
发布账本重读新格式时先复检撤销、时效和模型资格，再返回已冻结的公共Envelope，
核验其语义散列与选项决策；代码升级不会为同一发布记录重建选项。
票池验证决策散列、绑定输入、三盘和资格，再消费记录的选项；
不再补回旧secondary或二次告警。跨场预算、暴露和单选数量约束仍复检。
旧记录兼容重建显示 `legacy_explicit_rebuild` 和原因；篡改的新记录拒绝，
不降级到旧重建。候选不能借观察决策进入正式票池。
散列证明内容完整性，生产权限仍由原有发布/模型资格链负责。

有实际 `market_snapshot` 的冻结绑定当前输入；候选同时核对方向回执中的
不可变快照。磁盘已被覆盖时保存实际推理输入，并标明规范化字节而不是冒称原文件。
原文件字节散列与规范化内容散列分别存储。比赛的provider ID、联赛、主客、
北京时间日期和开球时点逐项检查；调度器内部键不冒充provider ID。
绑定成功使用 `prematch_decision_v3`，另保存本轮开始时间和输入来源。
仅有旧磁盘文件的记录继续保留v2并标明 `bound=false`，不可参与新验收。
上游阻断结果仅保留安全诊断和实际输入引用，不补造影子概率。

新版只读入口独立于旧T30研究和封存报告：

统计口径只接受开赛前采集、推理并冻结的数据：任一时点达到或晚于开球时间，
该记录不进入有效样本及命中率、覆盖率分母；排除记录仅用于说明原因。

```bash
../.venv/bin/python3 -B scripts/audit_decision_freezes.py \
  --freeze-dir .okooo-scraper/runtime/prematch_freeze \
  --protocol-name actual_T1h_decision_v3 \
  --minimum-minutes 50 --maximum-minutes 60 --output /已有目录/admission.json
```

它验证原始字节、规范化输入、完整决策、选项记录、真实时间窗口和比赛身份，
重复目标全部排除，等待预注册选择规则。该入口只做新记录准入；
不修改旧队列、不报告准确率提升、不授予模型生产资格。
T1h与T30分别筛选，不能换名；后续准确率验收仍须预注册版本、
赛果关联及独立日期/联赛分母审计。

## 2026-11-07 各层审计、去水对照与赛前上下文

`league_increment_audit.py` 在候选回执已复算后独立重建冻结特征，复用原数学头并
逐层记录提出概率、门控、坐标位移、内部平局恢复、累计恢复及最终交付。
数据层与滚动层各自参考同一个 `base142`；不能将审计中的累计显示误当作串行拟合。
重建结果与固定 `compose` 和原回执分别核对，误差超过1e-12拒绝该审计。
该11月7日审计步骤本身不修改固定模型或概率计算；当前交付算法版本以
[自动交付契约](LEAGUE_TOTALS_RUNTIME.md)为准。
英超联合与配对盘口末层引用已经由交付入口验证的不可变回执，
不会从客户端概率补造模型阶段。旧回执/旧包缺少模型输入时显示不可审计；
依赖冲突等其他失败仍显式报错，不静默放行。
11月9日审计扩展区分已选比分、基础大小球、英超清洗联合、方向经验、
冻结联合策略、大小球经验及最终交付分布。大小球经验单独列出迁移份额，
胜平负前后保持一致；未存中间矩阵时不补造各层中间比分或大小球值。
缺少独立大小球回执的联赛明确显示比分均值基线。

新决策版本 `selection_decision_v2` 将 `increment_audit` 和 `prematch_context`
加入输入散列，并记录相关模块的代码散列；旧v1保持原字段口径可读，
不允许给旧v1追加未绑定的新审计字段。两类记录均不自动取得生产资格。

`prematch_context.py` 只消费冻结快照中的可选 `lineup` 与
`cross_competition_schedule`，不联网、不生成阵容或负荷概率权重。
首发按当前澳客T60规则核对比赛、双方和22个唯一球员ID，采集必须不晚于推理且早于开球。
跨赛事输入须明确provider球队ID命名空间、双方ID、来源、采集时间、
至少覆盖此前14天的完整赛事范围与competition IDs；数据不足保留
`features=null / available=false`。按北京时间严格排除目标日赛程数据，
输出7/14天场次、上次开球至本场间隔及赛事ID，不冒称实际恢复时长或球员分钟负荷。
来源声明的完整覆盖仍需采集器留证，本接口不会独立证明声明真实。
未提供伤停或阵型证据时对应特征为null，不从球员姓名或赔率推断。
所有上下文字段标记 `model_consumed=false / observation_only=true`，
观察接口通过不代表新特征已经进模型或已取得独立滚动验收。

研究入口：

```bash
../.venv/bin/python3 -B scripts/research/research_selection_diagnostics.py \
  --source ../fotmob_market_score_verified_2026-11-02/training_rows.json \
  --output /已有目录/新诊断.json
../.venv/bin/python3 -B scripts/research/research_increment_diagnostics.py \
  --output /已有目录/新层级审计.json
```

去水对照只比较固定proportional/power的真实报价转换；没有训练参数，
每场仅进入所属日期/联赛折，开球后报价剔除。尾部控制对照只按25%/20%
遗漏上限选取概率排名集合，报告选项成本与覆盖，不冒充完整线上策略或ROI。
层级研究也从训练与目标队列剔除开球后报价，并单列冷启动分母。
既有扩展特征属于历史研究输入，不等同真实线上冻结验收。
结果与局限见 [研究汇总与历史原文入口](../../decision_design_20261107/report.md)。

## 交付与评估字段一致性

候选汇总排队时同时保存已验证的候选正文和原始回执引用。恢复投递先复核
路由、回执、三盘、开球时限及基线身份，再验证并复用排队时的选择决策与影子字段；
本地候选 JSON 使用相同正文。后来新增影子观察不替换旧汇总正文。
旧队列没有密封正文时显式通过候选适配器构造观察决策。

正式密封结果的公开投影仍过滤内部字段，公开决策重新绑定过滤后的正文，
保留原决策代码版本、原决策及输入散列引用，不重新运行选择器。
安全过滤后的上下文也纳入公开密封；该密封只证明字段一致性，不授予生产资格。

普通 v3 冻结准入同步核验顶层比赛、开球时间、状态、原因和概率与密封正文一致，
并核对正文概率来源、候选/正式属性及回执引用。非法结果结构明确拒绝，
不把篡改顶层字段后的记录加入评分分母。原始冻结记录不改写。
