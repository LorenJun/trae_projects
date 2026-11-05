# Group 3: 数据时点与评估证据

## 范围与方法

- 仓库根 `/Users/bytedance/trae_projects`；scope 为完整功能，包含全部 10 个指定文件及未跟踪新文件。两项缺陷均指向当前存续代码，不依赖删除行。
- 已读取 bits-code-guard 的 general-workflow Step 3.1-3.4、review-dimensions 七维清单、review-rule 分级/置信规则；Python 无专项。读取 tracked diff、完整函数及一层直接调用方，排除风格问题与正确阻断。
- 未运行 start/finish（由主 agent 负责），未重跑全量 CLI，未改生产代码/数据。只读 import 使用 `-B`、禁用预测缓存；仅写本组指定产物。
- JSONL 两项 P1：静态球员分位的截止日遗漏；执行版本指纹的依赖遗漏。未报告 P0。

## 当前指针与旧报告

`runtime/latest_accuracy_source.json` 当前为 `pending`，原因是 97 场完整、1 场人工验证阻断、295 场待抓。直接构造 `LatestAccuracyView()` 返回“最新准确率待重算…禁止回退旧数据”。`LatestAccuracyView.__init__:24-31` 不回退目录，属于正确阻断。

旧 v6 `metrics.json` 口径为 `historical_shadow_replay`：393 场队列、390 三盘合格，单选 212/390，选平 11，平局命中 6/94（6.38%），NLL 0.975737。这是历史重建，不是新版本真实赛前业绩，更不是当前 latest。

对 v6 presentation_manifest 与当前源码逐项比较，本组 `latest_accuracy.py` 和 `replay_latest_accuracy.py` 哈希已变化；其余八项一致。v6 报告“已设最新指针/看板已验证”是旧时状态，当前已撤销；不能将旧报告复述为当前运行事实。

当前 replay `finalize:270-287` 明确区分 `historical_shadow_replay`/`postmatch_refetch_research`，并写明赛后重抓不可算赛前业绩或生产训练。worker:75-91 隔离整个项目与 MEMORY，学习档案仅取输入 certified freezes；Sofascore 自动历史抓取被 features:69-80 禁止。以上不报缺陷。

## 训练、xG 与可用时间

- 正式 bootstrap 为 361 条：英超 73、西甲 91、意甲 74、德甲 56、法甲 67。`data.available_from` 与 `policy.available_from` 均为 `2026-10-28`，训练哈希一致。
- 逐条将 captured_at 按北京时间与 kickoff_at 比较，361 条均早于开球。23 条 A 级保留赛程及原始报价，338 条 B 级仅原始报价元数据。B 级不能升级为完整赛前执行认证。
- 五联赛当前 xG envelope 均为 `identity_checked_xg_v1`、season `2026`、北京时间逐场日期，有 opponent/source_id/identity_verified。获取时间分别为 2026-10-27 17:41:32 至 17:41:39 UTC；provenance 明示 `retrospective_dated_source_not_certified_prematch`。它们晚于大量历史查询日期。
- `train_joint_draw_models.main:62-75` 重建真实历史特征，:111-120 做同联赛严格前缀拟合并检查 training_max_date < query day；:138-160 标为 research、deployment_authorized=false。德法真实拟合并非空壳：early_season_pace 的最新训练前缀为 56/67，goal/xG 自适应节奏非空分别 27/27 和 36/34，系数非零。
- 这套资料只有 event date 的历史隔离，并无逐行 available_at（361 条均缺该字段）。DrawHistoryProvider:159-161 仅检查 retrieved_at 不晚于实际运行现在，不要求其早于历史 cutoff；故历史 xG 是晚采集重建，不能认证当时可用。bootstrap 顶层可用日保证当前生产不把模型回填至历史日期；研究脚本显式提前副本可用日仅为反事实，不能作为漏洞报告。
- 训练重训脚本导出的最终 artifact 截止日写死为 2026-10-28（:145-147），未来重用时需另审更新；当前日期和运行内 fit 路径一致，未将其定为当前功能缺陷。

## 认证与真实样本

只读调用 `daily_validation(archive, before_date="2026-10-29")`：经过身份/日期排除后 92 条记录，其中 89 条 missing_execution_provenance，仅 3 条 verified_execution；三条均为 10-28 意甲，分属两个版本（2+1），两队列 prior_cohort_samples 都为 0。这是观察 10-29 之前的已结算记录，不是截至 10-28 的训练授权。当前新五场 10-29 意甲冻结记录尚未有赛果。

`daily_validation:98-135` 正确分版本、同日不增加先验、deployment_authorized=false；小样本或缺执行来源正确阻断，不是 bug。`certified_prediction:80-102` 的旧赛前时间认证允许缺执行 manifest，这是“历史认证”与“执行认证”的不同层级，不应把所有旧记录直接判为伪造。

## 家族融合及跨组检查

实际生产调用为 `InferencePipelineService.run:569 -> apply_dynamic_weights -> ModelWeightAdjuster._validated_weights:306-326 -> validated_fusion_weights`。三家族确有实际拟合：进球分布、评级、手写特征；不是独立训练十个真实机器学习模型。

旧研究报告的 family 日期外样本 85（英超16、西甲36、意甲20、德甲3、法甲10），没有新增单选命中或平局首选，五联赛均未通过相对市场联合验收。原始候选进步不能推论账本后收益；早期模型和新 joint 均 monitor-only，v6 全部 joint_applied=false。不能把正确拒绝候选视为“融合故障”。

供 Group1 跨组核对：`fusion_learning.load_fusion_records:97-118` 只消费 certified_evaluation_entries，不检查 execution_status/version_hash，能够接纳当前旧的无执行 manifest 冻结模型概率。当前五联赛 dedup 后旧历史认证样本分别 15/16/15/11/14（意甲另有3条执行认证，合计18），均远少于 90，故现在不会因此启用新权重。不应报告“已用这些旧样本授权家族模型”；但未来样本足够后，用混合组件版本的旧概率训练当前家族权重是否符合契约，应由 Group1 在其拥有文件内确认。

## 已修复与残余

不重复报告：EWMA 新旧顺序错误（features:463-466 已反转为时间正序，form_scale 最终 :501-502 正确覆盖）；xG 联赛分母使用未来累计量（team_strength:227-251 已严格前缀重算）；attack==defense（:393-398 已独立攻防）；当前评分库包含未来/无日期贡献（inference_lambda_calib:147-174 会拒绝）；空账本联合验收和预算二次改判（已由状态恢复与锁修复）。

`causal_ratings.rebuild_dated_ratings:8-61` 正确严格排除截止日、重复/冲突隔离、同日冻结更新；当前正式评分路径没有调用该 challenger，不能声称正式链已经全量使用重建评分。正式链正确拒绝不可历史还原评分后，会回退 strength seed，因而仍受本组第一项静态分位截止日缺陷影响。

本组不能仅凭旧 6.38% 召回认定“长期实战一直低”，但旧重建确实展示平局首选稀少；当前证据尚不能证明家族和候选改造提高真实赛前召回。无需人为放宽认证/账本来追求召回。
