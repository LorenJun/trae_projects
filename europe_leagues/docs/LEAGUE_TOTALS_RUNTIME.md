# 大小球自动预测与候选交付

2026-11-03 用户指令“开始切自动预测”授权当前五联赛候选进入自动试运行。
启用：`app/cli.py enable-league-totals-model --cutoff 2026-11-03 --json`。
复读：`app/cli.py league-totals-model-status --json`。

交付授权现已具备独立入口，不必重跑大小球或射门模型启用：
`app/cli.py enable-automatic-candidate-delivery --json` 先核验五联赛全部当前路由，
再登记现有用户授权，不重训、不切模型、不授予生产资格。
`app/cli.py automatic-candidate-delivery-status --json` 只读返回各联赛的
`authorized`、`delivery_ready`、授权生效时间、路由引用及具体失效原因。
授权缺失、未生效、依赖变更或路由替换均显示 `BLOCKED`；
调度失败摘要直接显示这些原因，避免统一归为 `candidate_live_acceptance_pending`。
授权状态为 `READY` 仍须通过逐场真实三盘、身份时间和回执复算，才允许候选交付。

| 联赛 | 本次大小球变化 |
|---|---|
| 西甲 | 同公司同盘口线水位增量，缺少同线公司时使用训练时的缺失标记 |
| 德甲 | 固定公司终盘去水隐含均值的联赛校准 |
| 意甲、法甲 | 保留已选比分模型的均值，不加水位修正 |
| 英超 | 后续用户已切换清洗射门联合矩阵，见 [LEAGUE_CLEAN_SHOT_RUNTIME](LEAGUE_CLEAN_SHOT_RUNTIME.md) |

参数来自已复验的 `league_totals_water_2026-11-03/candidate_models.json`；
西甲训练最大日期2026-10-27，德甲2026-10-26。启用日不重新拟合，
不将本批历史赛果或赛后重抓数据追加为生产训练证据。
固定公司终盘小数赔率用于定价，水位差只来自同公司同线；
升降盘不能伪装成同线水位变化。四分之一盘口按拆分注计算半赢、半输与走水。
展示大/小概率为排除走水的注额占比，完整结算概率也保存在回执中。
均值修正的对数幅度不超过0.15。

`domain/league_totals_runtime.py` 独立冻结大小球参数、研究源散列和数值库版本。
新增 `league_totals_model_route`、`league_totals_inference_receipt`，
连接已有胜平负回执，不修改原方向与比分路由或其依赖。
大小球水位校准只改变大小球轴；当前比分仍按原已选配方执行。
上述独立水位校准边界不适用于后续英超清洗射门分支；英超三轴共用联合回执，
并保留本页所述的候选资格、真实三盘和交付复验。

`domain/league_trial_delivery.py` 保存用户授权的方向、比分和大小球路由引用。
CLI公共结果、调度DAG、本地JSON、短卡和截图共享该投影：
每次展示或发送前重读回执，复算冻结输入，并检查最新授权/路由/方向回执。
引用失配、执行依赖漂移、概率复算失败、缺盘或已开球即阻断；
失效汇总取消发送，不复制客户端概率补位。

候选结果显式显示 `candidate_delivery_status=complete`、
`trial_execution=true`、`production_qualified=false`。
`prediction_blocked=true` 继续表示未取得正式发布资格；
自动调度仅接受回执复验完成的独立试运行通道。
候选本地输出位于 `.okooo-scraper/runtime/candidate_deliveries/`，
不写正式预测归档、MEMORY、RAG、teams事实源或正式准确率。
卡片显著标识“候选自动试运行 · 尚未完成生产验收”，显示概率、比分、
大小球、真实报价与采集时点，保持观望提示。

nightly、prematch仍调用同一个强制刷新入口。原有每600秒的launchd配置
下次启动读取新代码；不需要安装新的定时任务。沙箱无法执行 `launchctl print`，
运行证据以既有plist和本轮日志核对；空转不等于已经有新模型实战发送成功。

## 可复用接线校验

候选自动交付应逐层检查：核心attach、CLI公共投影、调度结果分类、
持久DAG、汇总队列、本地交付、短卡、截图。仅修改结果分类仍会被DAG的
正式发布引用检查挡住；仅修改卡片则会在汇总冻结时丢失候选概率。
授权引用与推理回执必须在这些层之间完整传递，发送前再复算。

回执正文经过JSON持久化，Python元组会变成列表。复算比分与已存正文比较时
应使用相同canonical JSON摘要，而不是直接比较Python容器类型；
`trial_score_recomputation_conflict`可能来自序列化形态差异。
这只解决容器表示问题，不允许忽略数值差异或放宽参数/输入散列校验。
DAG日程夹具与生产SoT保持分钟精度，避免含秒kickoff与HH:MM输入产生假冲突。
