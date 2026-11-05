# 2026-11-02 夜间至 11-03 凌晨临场阻断排查

昨晚自动临场共有五场被阻断，原因全部为 `candidate_live_acceptance_pending`。五场已取得赛前新快照，真实欧赔、亚盘、大小球校验均通过。失败发生在候选结果尚未获得自动试运行交付授权的环节，具体比赛卡片没有进入发送阶段；日志中的“卡片发送成功”属于异常汇总卡。

## 逐场证据

以下时间均为北京时间。快照来自当时冻结副本，没有使用后来覆盖的当前盘口补位。

| 比赛 | 澳客 MatchID | 新快照采集时间 | 自动临场阻断时间 | 开球时间 |
|---|---:|---|---|---|
| 萨索洛–佛罗伦萨 | 1328158 | 11-03 00:35:08 | 00:37:14 | 01:30 |
| 亚特兰大–帕尔马 | 1328150 | 11-03 02:48:05 | 02:50:08 | 03:45 |
| 洛里昂–布雷斯特 | 1328565 | 11-03 02:50:17 | 02:52:11 | 03:45 |
| 纽卡斯尔联–埃弗顿 | 1331856 | 11-03 03:02:28 | 03:04:30 | 04:00 |
| 拉科鲁尼亚–奥萨苏纳 | 1335572 | 11-03 03:04:40 | 03:06:41 | 04:00 |

五份冻结记录的 `prediction_status` 均为 `blocked`，`prediction_reason` 均为上述候选资格原因。重新对冻结的 `snapshot` 执行 `assess_full_real_market`，五场的欧赔终盘、亚盘终盘、亚盘来源一致性和大小球终盘均通过，`missing_markets=[]`、`asian_source_conflicts=[]`。因此这些记录不能归类为“没盘口”或抓取失败。

冻结证据目录：[当晚赛前快照](file:///Users/bytedance/trae_projects/europe_leagues/.okooo-scraper/runtime/prematch_freeze/2026-11-03)。

## 为什么此前处理后仍有失败

00:37 的旧日志提示“稍后轮询再试”，但当时没有跨轮重试队列。00:47 已距 01:30 开球约 43 分钟，落在原 50–60 分钟触发窗口之外，日志实际显示命中 0 场。旧提示不代表真的再次执行。

凌晨后续代码已修正重试行为：对于资格阻断不再承诺自动重试，02:50 至 03:06 的四场日志改为“本轮未发送，不自动重试（资格/访问阻断或预算耗尽）”。这项修正只处理重试分类；它没有启用自动候选交付，所以剩余四场仍被相同资格原因拦截。

手动补发是单独路径。萨索洛–佛罗伦萨有 01:03:39 的手动发送回执，`success=true`，仍标注 `production_qualified=false`。该回执说明手动请求已成功获得发送接口接受，不等价于自动调度已恢复，也不提供独立的用户消息送达确认。

自动候选交付的不可变授权账本，每个联赛的第一条 `league_trial_delivery_route` 生效时间都是 **11-03 10:07:53**。第二条为 **11:49:02**，用于英超清洗射门分支接入后的五联赛授权更新。昨晚五场均早于第一条授权记录。

## 当前链路核验

本次只读重查五联赛最新自动授权，`authorized=true`、`production_qualified=false`。授权引用的方向、比分、大小球及英超清洗射门路由都能通过当前解析器验证；授权依赖的源码散列也有效。

当前调度器遇到 `prediction_blocked=true` 时，会检查 `candidate_delivery_status=complete` 和完整试运行引用，重新验证后作为候选试运行处理。后续 DAG 使用独立候选本地交付通道，具体卡片和截图在发送前仍复验授权、回执和开球期限。保留正式生产资格阻断不会单独阻止已经授权、复验完成的候选试运行。

相关执行入口：[调度结果分类](file:///Users/bytedance/trae_projects/europe_leagues/daily_auto_predict.py#L454-L473)、[候选 DAG 交付](file:///Users/bytedance/trae_projects/europe_leagues/daily_auto_predict.py#L553-L580)、[自动试运行说明](file:///Users/bytedance/trae_projects/europe_leagues/docs/LEAGUE_TOTALS_RUNTIME.md)。

本次运行候选投影、调度分类、英超联合分支及外部交付相关的 41 项现有测试，全部通过，耗时 2.720 秒。测试使用隔离数据和模拟外部发送，不构成真实比赛推送证据。

今日自动轮询日志持续显示没有到点比赛。当前授权有效及隔离验证通过，仍不能解释为已有新的真实定时比赛卡发送成功。下一场需观察完整的预测、候选复验、本地交付及外部发送记录。

## 排查结论与处置

本批五场属于同一处候选自动交付尚未启用导致的资格阻断。凌晨的重试修正没有解决自动交付授权；上午已补齐该链路，最新五联赛路由校验有效。本次没有发现需要再次修改正式资格门或放宽真实三盘规则的证据。

已开球比赛不重跑为“赛前临场”，保留原始冻结记录及失败时间线。本次未发送或补发消息，也未更改模型、授权或重试预算。

证据来源：[原始自动临场日志](file:///Users/bytedance/trae_projects/europe_leagues/auto_predict_prematch.log)、[上午自动启用记录](computer:///Users/bytedance/trae_projects/automatic_totals_switch_2026-11-03.json)、[英超分支切换记录](computer:///Users/bytedance/trae_projects/automatic_epl_clean_shot_switch_2026-11-03.json)、[萨索洛手动补发回执](file:///Users/bytedance/trae_projects/tonight_five_leagues_2026-11-02/prematch_retry_1328158_20261103.send_receipt.json)。
