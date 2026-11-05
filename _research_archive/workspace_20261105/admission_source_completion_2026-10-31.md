# 盘口来源合同与模型原生特征补采

按用户最新要求，已取消历史依赖必须双源时间、独立90分钟比分和跨源球队补证的限制。
409场 Understat 完赛历史已通过原生单源资格，生成409份xG叶与409份赛果叶。
默认历史入口不访问 Sofascore，不再要求恢复该站访问。
盘口来源合同、未来目标身份及真实滚动验收仍是各自尚待完成的环节。

单源资格仍重读原文散列、赛事与球队ID、同源时间、联赛赛季、完赛状态；
新补数据按当前时钟入账，严格排除目标比赛日当天样本。
比分保持 `provider_unspecified`，不标成已获独立90分钟证明。
实现见 [历史资格说明](europe_leagues/docs/HISTORICAL_NATIVE.md)，
真实赛事引用见[409场资格记录](admission_source_completion_2026-10-31/single_source_history.json)。
52项专项回归通过，包含四项均值、联赛分母、ID冲突、时间截止及备份恢复。
全量隔离回归1781项：1780项通过、1项浏览器测试按默认开关跳过，
0失败、0错误。结构、正式CLI、兼容CLI和API模块入口均通过；
隔离副本已清理，见
[全量验收结果](admission_source_completion_2026-10-31/isolated_verification/verification.json)。
独立复读409场原文xG/比分、48个窗口的400个去重依赖及192个均值，最大数值差为0。
结果见[单源复核](admission_source_completion_2026-10-31/single_source_verification.json)、
[合格依赖队列](admission_source_completion_2026-10-31/native_features/qualified_dependency_queue.json)
和[更新后的模型窗口](admission_source_completion_2026-10-31/native_features/qualified_native_windows.json)。
当前北京10月31日的消费门只允许其中404场历史；另外5场属于同一比赛日，
仍按防泄漏规则排除。该规则实测生效，见
[当日截止复核](admission_source_completion_2026-10-31/current_native_cutoff_summary.json)。
本次真实历史闭包及原修订链复制后，备份/恢复409场、818份叶全部复读通过，
原始记录与散列一致；临时副本已清理，详见
[历史闭包恢复验证](admission_source_completion_2026-10-31/historical_backup_verification.json)。

完整账本备份另被2026-10-29的两条旧 `inference_consumption` 记录引用失配阻断，
错误为 `backup_inference_consumption_file_invalid`。未改写这些旧记录或放宽备份门；
[诊断](admission_source_completion_2026-10-31/old_backup_binding_diagnosis.json)记录76个原始引用差异，
不把该问题计作本次历史资格失败。

## 已取得的数据

| 联赛 | 本次完赛 xG 观察 | 未来7天目标 |
| --- | ---: | ---: |
| 英超 | 80 | 11 |
| 西甲 | 100 | 10 |
| 意甲 | 90 | 11 |
| 德甲 | 64 | 9 |
| 法甲 | 75 | 7 |
| 合计 | 409 | 48 |

上轮404场，本轮新增5场完赛观察。通过正式 `capture_json_response` 保存本次
原始字节、首次观察、内容引用与散列，并通过 `record_native_source_facts`
追加来源事实。没有修改球队 SoT、旧预测或过去的可用时间。
逐联赛引用见[刷新记录](admission_source_completion_2026-10-31/native_features/refresh.json)。

模型当前所需字段为 `home_xg_for_mean`、`home_xg_against_mean`、
`away_xg_for_mean`、`away_xg_against_mean`，单位为每场预期进球。
按同联赛、同赛季、原生球队ID取双方全部已观察历史，要求历史北京比赛日
严格早于目标日。完整队列与四项观察均值见
[模型窗口](admission_source_completion_2026-10-31/native_features/native_windows.json)。
这些均值为补证准备产物，未登记为合格 `feature_evidence`。

独立审计直接读取保存 JSON 的 `dates` 原字段重建队列，
核对双方球队ID、完整观察队列、至少3场样本、比赛日排除和192个均值；
本轮最大绝对差为0。五份来源导出与不可变账本字节一致。
详见[核验结果](admission_source_completion_2026-10-31/verification.json)。

早期补采时400个去重依赖只有1个通过旧双源门；该门已按用户要求取消，
改由原生单源资格链消费。旧
[依赖补采队列](admission_source_completion_2026-10-31/native_features/dependency_capture_queue.json)
保留为调整前记录；最新复读结果单独归档，不覆盖原始采集证据。

## 盘口来源合同

本批实取澳客首页、欧赔页、亚盘页、比赛分析页、关于我们页、
官方历史脚本、大小球接口和候选变化页，8个响应均HTTP200。
逐响应原始字节以base64保存并复核SHA-256。
页面存在GBK声明与局部混合编码，大小球片段实际为UTF-8；
有损解码仅用于诊断，不能生成资格。

欧赔原文有26个非平均公司pid，亚盘有25个；大小球21个报价行仍缺pid。
三个市场均未取得可绑定本次报价的90分钟规则、水位制式声明。
关于我们页能证明网站经营主体，但不能证明报价结算或制式。
合同字段及明确缺项见核验结果的 `market_contract`，未知字段保持空。

候选请求 `/match/change.php?mid=1328563&pid=2&Type=overunder`
虽返回200，实际公司菜单为 `Type=Odds`，属于欧赔默认回退。
已拒绝用该响应补大小球公司ID，也未从排序index、亚盘公司名或数值猜公司。
原文见[候选变化页响应](admission_source_completion_2026-10-31/changes_totals.json)。

当前复查对象澳客1328563为勒阿弗尔—巴黎圣日耳曼；
Understat32012新原文为已完赛、开球2026-10-30 18:00 UTC、比分1–5。
这属于本次赛后单源历史，现可按新资格链生成历史叶；
旧赛前证据与预测不会被补采结果改写。历史使用不再要求独立时间与90分钟补证。

## 历史访问要求已取消

浏览器访问已观察的Sofascore赛事URL
`https://www.sofascore.com/football/match/le-havre-paris-saint-germain/UHsmI#id:16310993`
跳转到同站 `captcha.html?redirectUrl=...`，因此停止该来源。
没有换域名、轮换身份或绕过验证。
用户已明确取消该历史功能，不再要求完成人工验证。
默认历史补证改用 `scripts/capture_understat_history.py`；
批量 `scripts/complete_production_data.py --phase history` 不再启动浏览器或读取 discovery。

四项排查：赛事候选ID已来自既有真实响应；Understat新状态为已完赛；
当前独立来源时间/比分因验证码无法复查；澳客页面和大小球接口有真实内容，
候选变化页存在明确市场回退。未核验旧新ID迁移，也未拼接其他公司的盘口。
这不是“无比赛”或“无盘口”。重试次数、来源和待核验字段见
[阻断记录](admission_source_completion_2026-10-31/capture_blockers.json)。

本轮修改了历史资格、特征消费、备份闭包与固定执行指纹，新增10项回归用例；
已有双源记录仍按原合同复读，不伪造第二来源或把新历史数据倒签为赛前证据。
最终真实候选计划、执行尝试、冻结收据、验收、模型激活、正式发布均为0。
当前没有身份已合格的未来目标，因此四项均值尚未登记为新的目标 `feature_evidence`。
盘口合同缺项和真实滚动验收尚未发生；历史双源缺口已不再作为阻断理由。
