# 原生事实与跨源身份协议

原始响应、逐行原生事实、跨源身份、派生特征分别登记。
成功取得 JSON 只证明本次观察到源文档，不能替代后三层证据。

原生记录保存供应商赛事 ID、主客球队原生 ID、源名称、UTC 开球、
比赛状态、原始比分口径、真实 xG 与阵容字段，以及响应引用和 JSON 行位置。
Understat 的无时区 datetime 按其 UTC 契约解析；不得借用本地默认时区。
Understat 未声明 90 分钟口径的 goals 只能保存为 provider_unspecified，
历史单源合格结果叶可从该原生比分生成标签，不冒称独立90分钟证明。
2026-10-31 历史依赖已取消双源时间、独立90分钟比分及跨源球队补证门，
采用 [HISTORICAL_NATIVE](HISTORICAL_NATIVE.md) 的固定原文资格；下文双源条件
仅适用于仍声明双源合同的记录。Sofascore 双源结果必须明确 finished 与 normaltime；
current、点球和加时总分不能补位。

阵容记录区分 starter、substitute 和 unknown，必须有原生球员 ID；
源缺 confirmed、主客球队 ID 或开球证明时保存明确缺项。
最近一场阵容不等于当前场首发，不得以它生成当前场已确认首发。

逐行解析错误与重复赛事 ID进入批次错误清单，不静默覆盖。
同一响应重复登记复用原批次；新响应产生新修订。
登记时使用程序当前时钟。复读旧响应不能获得旧赛前可用时间，
原始 source_response 的时钟与原文不改。

原生事实自身不建立 canonical fixture 映射。历史单源通过赛事与球队原生ID、
同源时间和赛季复读绑定；跨源身份合同必须独立绑定双方
原生球队 ID、同一 UTC 开球、联赛/赛季、源赛事 ID 和固定 fixture。
静态中文名称表、比分碰巧一致或调用者 verified 标志不构成证明。
原生事实登记不提升旧 xG/阵容/强度记录的 verified，
不改变 teams 事实源，也不自动激活模型。

`native_cross_source_identity_v1` 当前只接受 Understat 与 Sofascore 两份
可重读响应、固定五联赛的 competition/season、原文绑定的球队名称与完全一致的 UTC 开球。
允许排印差异；Sofascore 同一主客球队对象明确提供的 `shortName` 也可证明名称绑定，
必须保留原生球队 ID、原字段值与 JSON pointer。不能用另一侧短名、静态缩写或
自报别名绑定补位。中文翻译仍要求独立原文证据。两个来源的球队 ID 分别保留，
身份生产者及叶生产者
在同一追加事务内重核验，失败回滚；本次可用时间由程序生成，不能倒填。
原生 result 只从 Sofascore normaltime 重算；xG 只从 Understat 原数值生成，
且 Understat goals 必须与独立 Sofascore 90 分钟比分一致。
依赖门返回身份、两份响应及两份原文对象的完整引用散列。
候选/LIVE标签、相似盘与冻结 xG 消费均须重读声明的资格链。
历史单源链只包含身份、单份响应及单份原文对象，双源链仍按原合同复读。

开球不一致单独返回 `native_mapping_kickoff_conflict`。官方当前赛程与其中一源一致、
同比分或旧页面 URL 中的日期均不能自动建立改期迁移；需要原生旧新赛事绑定证据。
原始时间与冻结保留，未证明的修订不进入历史叶或特征窗口。

默认历史入口为 `scripts/capture_understat_history.py`，不访问第二站点。
`scripts/complete_production_data.py --phase history` 同样无需 discovery 或浏览器。
可选 `scripts/capture_sofascore_fixture_identity.py --historical` 可追加已完赛的双源身份、
90 分钟赛果及 xG 叶，冻结原文引用；程序使用当前入账时间，不授予过去预测截止点资格。
默认模式仍采集赛前身份，开赛检查不变。叶通过与完整窗口、特征合同、模型验收分开判断。

备份门检查新身份及引用身份的 result/xG 类型、散列、原文对象和入账顺序，
包括未进入候选的记录；恢复仍只保全证据，当前核验与模型资格由消费门另判。
实际加载的 native_qualification 函数及模块常量纳入固定执行指纹。
只读审计入口为 `scripts/audit_native_leaf_qualification.py --output <report.json>`。
该报告逐条列出缺口、合格叶数和零账本写入；叶合格不代表整包已验收。

生产特征还须绑定全部上游事实、声明的历史资格与目标身份、逐维 FeatureSpec、
实际变换字节与训练谱系；每层重核验入账顺序、散列和双时间，
并执行联赛隔离及比赛日同日排他。缺口在日报中按原因统计。
