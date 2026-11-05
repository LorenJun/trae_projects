# 定时预测当前链路与更新验收

核验日期：2026-10-18。本页描述本机配置和当前磁盘代码；历史研究与影子候选不能自动视为正式部署。

## 实际入口与加载方式

`~/Library/LaunchAgents/com.europeleagues.{nightly,prematch}.plist`
→ `/bin/bash` → 项目 `run_*_predict.sh`
→ `/Users/bytedance/trae_projects/.venv/bin/python3 daily_auto_predict.py`
→ 同一解释器启动 `prediction_system.py predict-match`
→ `app/cli.py::run_openclaw_predict_match`
→ `DomainPredictor` → `EnhancedPredictor` → 当前 `domain/*` 服务。

wrapper 和子进程每次启动都重新读取磁盘代码，没有使用另一个旧版模型副本。
修改 Python 或 shell 文件后，下次任务启动即使用新代码；已运行进程不会热更新。
本次无需修改或重新加载 plist；未中断正在运行的正式任务。

2026-10-30 浏览器生命周期修复：`daily_auto_predict.main` 及单场正式 CLI 使用
`local_chrome_batch`，同进程一轮只复用自己启动的 Chrome，结束立即回收；
不同进程不共享实例，外部采集子进程仍由其自身生命周期负责。
现场6个空窗口来自旧nightly进程重复启动并延迟到进程退出才清理，
经父PID、临时profile和空标签核验后已关闭。旧进程不会热更新，新范围只对后续启动生效。

## 本机调度与参数

| 任务 | plist 配置 | 实际行为 |
|---|---|---|
| nightly | 周六/周日18:00，周一至周五20:00 | 延期同步、近端校时、赛日刷新、Loop闭环；候选窗口截止下一次北京时间06:00 |
| prematch | `StartInterval=600`，`RunAtLoad=false` | 赛日闸门、距开球50–60分钟筛选、发送成功去重 |
| review | 每天13:00 | 正式 `sync-pending-results-review --days-back 30 --limit 20 --max-batches 5`，随后生成执行证据日报并发既有准确率日报 |

launchd 日历时间使用本机时区；调度器选场与开球比较使用北京时间。
策略配置是 `config/scheduler_policy.json`，可由对应 `SCHED_*` 环境变量覆盖：
单次预测360秒，瞬时故障重试一次，间隔8秒，默认五大联赛。
2026-11-03：可恢复抓取失败、卡片和截图均未送达时写入
`runtime/prematch_pending_retries.json`，最多再执行两轮（`prematch_retry_polls`）。
待重试比赛可在50–60分钟窗口之外重新入选，但开球后、开球时间变更、
发送成功或预算耗尽即停止。预算耗尽和阻断保留零预算记录直到开球或身份变化，
防止原窗口内再次入选时重置预算。每轮重新抓取三盘，不拿旧预测补发。
资格阻断和访问验证不进入自动重试队列；候选执行完成但
`candidate_live_acceptance_pending` 仍没有正式发布资格，不再误报“稍后轮询再试”。
用户明确要求的候选卡片可以单独发送，并显著标注候选试运行；
此前手动发送不等价于开启所有候选的自动推送。
2026-11-03 后续用户明确“开始切自动预测”，已授权当前五联赛路由的候选自动交付。
方向、比分和西甲/德甲大小球均按不可变回执重读复算；候选的DAG交付节点使用
`candidate_workspace`，本地候选目录与正式发布目录分别存储。
卡片与截图共享“候选自动试运行”投影；任何回执失配、路由变化或已开球均停止发送。
`production_qualified=false` 保留，不把候选计入正式准确率。
新命令、分联赛配方及资格边界见 [LEAGUE_TOTALS_RUNTIME](LEAGUE_TOTALS_RUNTIME.md)。
nightly/prematch 共用 `runtime/auto_predict.lock`；锁竞争跳过本轮，锁I/O失败则退出。
锁不覆盖每日review或其他手工CLI，不代表全仓库写入都已互斥。

2026-10-27：`run_daily_review.sh` 在赛果同步之后调用
`scripts/build_evidence_daily_report.py`。默认用北京时间今天作为独占截止日，
当天比赛不增加当天先验计数。产物位于 `.okooo-scraper/runtime/evidence_daily/YYYY-MM-DD.{json,md}`，
包含当前推理版本、各联赛已结算认证计数、排除原因和各版本逐日阶段指标。
`latest_status.json` 最后原子发布，失败时标记 `error`，不能把旧日报视作本次成功。
该阶段只读取预测归档，不拟合、不自动授权、不额外发送消息；失败单独记日志。
既有 review plist 指向同一 wrapper，下次启动即使用此入口，无需安装新定时任务。
同步、证据日报和准确率卡片分别在执行后立即保存退出码，避免日志时间戳命令将失败覆盖为0。

## 最新正式代码与模型边界

2026-10-31 五联赛已选择1,390场真实数据训练的独立12特征包。
nightly/prematch仍通过`predict-match`，在`EnhancedPredictor`中优先读取
`direction_model_route`，强制刷新三盘与路由所选来源的历史原文后冻结执行；
失败不得回退旧融合。CLI公共结果显式展示`trained_model_status`和训练场数。
候选执行收据不授予发布资格，未通过线上冻结验收的结论保持阻断。
原有launchd入口无需另换命令，下次进程启动即读取该路由。

2026-11-02 FotMob 迁移使用同一路由分发入口，nightly/prematch 无需更换命令。
FotMob 路由取得最新官方赛程并复核完赛原文，新增或变更完赛赛事重新抓取；
来源刷新失败仍阻断，不以旧赛程补位。实际来源复查用
`app/cli.py direction-model-status --json`，覆盖与接线证据见
[FOTMOB_HISTORY](FOTMOB_HISTORY.md)。来源迁移不创建模型激活记录。

2026-10-31：nightly与prematch继续走同一个正式强制刷新入口，采集默认
`first_seen_snapshot_v1`。首次合格三盘原始观察固定为“首次预测盘”，临场重新抓取
并与同场、同公司、同规则的首见记录比较；文件覆盖或首轮模型阻断不丢失基准。
正式采集保全当前页响应和DOM，不再额外导航历史变化页。
新模型包需登记快照时效策略，旧初盘策略不自动升级；三盘与模型验收门保留。
详情见[MARKET_CHANGE_INTEGRITY](MARKET_CHANGE_INTEGRITY.md)。

2026-10-29：正式 `main` 已接 `scheduled_batch` 和 SQLite 持久 DAG。
节点为 schedule/predict/publish/deliver_workspace；同槽恢复复用已完成节点，
新的时间槽重新采集，任何复用都需当前有效的 Publisher 引用。
本地交付写公共 JSON 并确认幂等收据；外部渠道仅同源登记，不把构建/排队计为发送。
最新发布门、存储与真实资格限制见 [V2_IMPLEMENTATION_STATUS](V2_IMPLEMENTATION_STATUS.md)。

- 单场 CLI 固定 `force_refresh_odds=True`；定时器显式传 `--okooo-driver local-chrome`。
- 浏览器通过 `runtime/browser.py::resolve_chrome_path` 解析。本次实际命中
  `.browser/chrome/mac_arm-152.0.7977.64/.../Google Chrome for Testing`，独立构建检查为True。
- 正式输出仍须通过欧赔、亚盘、大小球三盘质量门；缺失或验证受阻不能生成正式结论。
- 2026-10-24：失败快照文件存在不代表刷新成功。`realtime.okooo.refresh_status`
  区分完整、部分、获取失败和访问验证；空快照与验证受阻保持 `refreshed=false`。
  抓取失败时历史有效快照保持原样，调用方收到本次
  `runtime/failed_snapshots/` 中的失败证据，不再收到历史有效文件路径。
  盘口获取失败不等于比赛无盘口。可恢复的获取失败纳入上述一次重试；
  访问验证/熔断列入抓取失败，停止立即重试，恢复访问后再抓取。
  汇总卡片不再使用“无真实盘口，合理跳过”；阻断原因和获取错误须显式展示。
- 正式链包含当前EWMA修复、队力攻防抵消修复、截止日前失球收缩估计、历史xG分母隔离、
  未来/过期伤停过滤。五大联赛仍使用各自策略与概率校准。
- 独立xG/xGA、连续状态和融合权重候选仍在影子脚本中；未因本次同步而扩大正式调权。
- 旧247场回放不作为当前严格基线。314场队力影子对照首选176/314前后相同，
  LogLoss 0.97084→0.96508；不能宣称首选或实战收益提升。
  详见 [正式流程](PREDICTION_FLOW_CURRENT.md) 与
  [队力报告](../../.cleanup_archive/2026-10-28-latest-only/team_strength_optimization_2026-10-18.md)。

## 本次代码修复

1. nightly 从按联赛顺序执行改为全局按开球时间执行；全部预测完成后再分联赛发卡与截图。
2. 每次预测和重试前复查 `kickoff > 当前北京时间`；缺少有效时间或已开赛返回blocked。
   左界20分钟回溯仅保留候选审计，不授权赛后预测。
3. 空或非法JSON data不能记为预测成功；JSON非对象返回异常分类。
4. nightly wrapper 保留Python退出码，防止最后一条echo掩盖失败。
5. 运行期锁文件加入gitignore，保留真实运行锁，避免误删破坏互斥。

开始时未开赛不保证计算/持久化完成时仍未开赛。存档证据应继续检查
`generated_at`、`recorded_at` 和 `kickoff_at`，赛后生成/记录版本不得计入真实赛前准确率。
长轮次可能持锁超过临场轮询窗口；本次没有改变串行互斥架构或宣称彻底消除漏场风险。

## 核验证据与验收

- 实际plist均指向当前项目wrapper；nightly今天19:13:45结束exit0。
- prematch日志显示AC米兰vs亚特兰大22:55:27预测成功，22:55:39截图成功发送。
  部分其他场次图片上传超时，卡片成功与图片成功需分别统计。
- 只读dry-run在23:02按全局时间列出10场候选，第一组为23:15法甲，之后为23:30英超/德甲。
- 调度专项53项通过，新增跨联赛排序、已开球禁止启动、重试跨开球阻断、非法data回归。
- 三个wrapper的 `bash -n` 通过；`git diff --check` 通过。
- 共享venv全量 `unittest discover -s . -p 'test_*.py'`：
  992项，991通过、1跳过、0失败，耗时139.561秒。
- 沙箱拒绝执行launchctl，未直接读取loaded job内存状态；实际plist与当日日志已核验，
  不把这些证据等同于重新加载验证。本次未额外触发联网预测或飞书发送。

## 文档维护范围

2026-11-03 临场候选交付修复：`app/cli.py automatic-candidate-delivery-status --json`
只读核验五联赛最新交付授权及全部冻结路由；
`enable-automatic-candidate-delivery --json` 独立登记已有用户授权，不重训模型。
调度器将候选交付未就绪细分为授权缺失、依赖漂移、路由失配或投影未完成；
已有候选回执复验失败时保留实际错误，不再仅显示生产验收待完成。
候选 `READY` 与正式生产资格分别显示，逐场三盘、截止时间与复算检查仍生效。
本次通过隔离临场DAG、本地交付、短卡和截图模拟发送核验；
没有补发已开球比赛，新的真实临场外部发送仍待赛程触发。

同步应用README/使用指南、AGENTS/CLAUDE、架构/导航/当前流程、
市场模型总览/画像指南，以及仓库根CLAUDE/agent、工作流规范、架构、CHANGELOG
和足球预测主技能。历史实验与赛果文件保留原有时间语义，不批量重写成最新结论。
赛季事实文件仍只走ResultManager；未覆盖已有其他未提交改动，未提交或推送代码。
