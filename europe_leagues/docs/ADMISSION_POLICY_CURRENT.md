# 当前准入与历史回溯口径

2026-11-05 当前状态与代码验证来源统一见 [PROJECT_STATE_CURRENT](PROJECT_STATE_CURRENT.md)。
14场发送入口独立复读固定成员、冻结结论及快照散列，要求14场完整新批次；
每页采集时间处于批次生成与该场结论生成之间，批次生成超过一小时拒绝发送。
发送前保留30秒开球余量，紧凑UTF-8实际请求限20KB；
Webhook接受不授予消息ID或已读确认。完整契约见
[OKOOO_SOURCE_ADAPTER](OKOOO_SOURCE_ADAPTER.md)和[FOURTEEN_MARKET_TRIAL](FOURTEEN_MARKET_TRIAL.md)。

2026-11-04 用户授权14场专项盘口预测放行。显式入口：
`app/cli.py predict-fourteen-issue --issue <期号> --issue-source sfc --issue-market-trial`。
该分支使用现有三盘盘口模型，不要求缺失的欧冠等正式模型包，不授予生产模型资格，
不改变五联赛执行选择或准确率口径。输出记录
`user_authorized_issue_market_trial_v1` 与 `production_qualified=false`，
仅保存本期专项Markdown/JSON，不写正式模型归档、MEMORY、RAG或teams。
强制在线刷新SFC固定场次与三盘；复读原文散列、主客球队ID、开球时间和状态。
非前缀简称须有同一期号、同MatchID及同侧球队ID的原生球队页绑定。
开球前检查和采集后检查都保留，访问验证停止批次；禁止离线缓存模式和公告导航替代。
采集Chrome默认使用无窗口模式（`OKOOO_CHROME_HEADLESS=0`仅供显式人工排查）；
只有显式 `--issue-trial-resume` 才恢复未完成场次，保留已完成场次的原采集与预测时点；
默认重新采集整期，恢复批次不能作为完整最新刷新发送。

2026-11-02 用户已选择143/257固定联赛组合执行路由；实现与资格区分见
[LEAGUE_MARKET_RUNTIME](LEAGUE_MARKET_RUNTIME.md)。该路由在 `predict-match`
中优先于下述旧xG12路由，真实三盘、当前身份、最新历史刷新和时间隔离仍生效。
候选执行已选择与生产资格已通过分别显示，不把历史研究成绩当作线上验收。

2026-10-31 已接入真实12特征五联赛训练制品。执行选择入口：
`app/cli.py connect-direction-models --training-dir <训练目录> --json`。
2026-10-31 批次使用1,390场数据训练的五个独立联赛包，登记在不可变
`direction_model_route` 中；`predict-match`（含nightly/prematch转发）优先选择
该路由，线上强制刷新真实三盘和所选来源的历史原文，复读球队已有赛事ID/主客侧绑定，
按北京比赛日前同赛季历史计算12特征，冻结输入并复算实际参数输出。
路由存在而制品、历史、身份或时间核验失败时阻断，不回退旧融合。
候选输出只保留内部`blocked_shadow_prediction`及`direction_inference_receipt`；
CLI/网页公共投影只显示模型名称、训练场数、执行状态及资格缺口。
接线不会创建`model_activation`，线上冻结验收、风险及联合比分分布资格仍须独立通过。
最终模型不得用于训练截止日前的历史目标；历史研究继续使用逐日训练包。
独立审计入口：`scripts/audit_direction_runtime.py --training-dir <训练目录> --output <JSON>`。
生产状态复查：`app/cli.py direction-model-status --json`，重读实际路由、
六组件及不可变验收账本，不从配置布尔值推断上线。

2026-11-02 用户授权 FotMob 全量覆盖与方向来源迁移；入口及证据见
[FOTMOB_HISTORY](FOTMOB_HISTORY.md)。`direction_model_route.source_provider`
选择历史提供方，状态输出 `historical_source_provider`。
当前五联赛已选择 FotMob，原文覆盖3,950场，独立合格训练1,901场；
切换后五联赛真实联网刷新通过。正式CLI状态仍为 `NO_GO`，模型激活0。
仅特征逐日诊断137/294（46.60%），不证明来源迁移带来准确率提升。
FotMob 模型使用该站独立历史重训，不混用 Understat xG；原生球队ID通过多个
同联赛、同UTC时间、主客和比分一致的赛事迁移。刷新必须取得最新官方赛程，
新完赛与变更赛事重新取原文；抓取失败不回退旧赛程。
全量覆盖、来源接线、候选执行与生产资格分别核验；独立审计复算原文、全部特征、
逐日模型和五联赛未来候选，不将历史指标当作线上冻结验收。

研究来源登记的`deployment_authorized=false`保持不变。引用训练候选的
manifest必须声明`training_candidate_artifact`，逐项匹配来源导出的六组件，
并独立通过冻结验收；LIVE包散列包含来源引用与制品名称。研究来源本身
不再永久否决以后取得的真实资格，单改授权标记也不能激活。
当前方向执行器仍产生候选消费回执，尚不具备生产消费资格；此前来源
判断缺陷的修复不代表风险、联合比分或真实线上验收已经完成。

2026-10-31 用户明确取消盘口来源合同与未来目标独立身份补证工作。
这两项不再作为基础预测的额外前置门。

`domain/market_chain.py:assess_current_market` 用于发布和命名模型消费，
只校验真实三盘、采集时点及时效。旧 `assess_market_chain` 保留为合同/变盘
诊断工具；不将缺失合同伪装为已经核验。未提供结算合同的盘口不能据此宣称
EV、ROI或资金流已经获得认证。

当前目标通过已核对的盘口/赛程字段登记，保留 MatchID、联赛、主客顺序、
开球时间、状态及串场冲突检查。`FixtureRepository.bind_current_target` 不创建
独立 `fixture_evidence`，不伪造 `verified`。原生历史特征允许沿目标已有的
所选提供方的原生球队ID绑定，无需额外目标原文补证；缺ID不能以名称猜ID。
已提供的原文引用仍须核验，不忽略损坏引用。

2026-11-06 新登记目标使用真实登记完成时点复读，并返回 `checked_at` 与
可核验的 `fixture_record_id`；`current_fixture_fields_bound` 仅在复读通过时返回。
查询历史时点仍受 `recorded_at` 限制，开球后完成登记不会获准预测。
没有取得当前快照时单列采集缺失，不据此认定比赛身份冲突或不存在真实盘口。

FotMob 意甲赛程允许已核实的同站、同联赛55、同赛季
`/overview/serie-a` → `/overview/serie` 地址规范化，保留请求与最终URL、
真实采集时间及原文散列；入账和复读仍解析原文联赛/赛季并检查来源与时间。
其他跳转、比赛详情页跳转或HTTP拒绝继续阻断。2026-11-06兼容修复只追加
执行依赖版本及现有自动候选交付授权，不重训模型，不修改旧路由、回执和冻结原文，
不授予生产资格。审计见工作区
[身份与出卡修复](../../single_match_identity_repair_20261106.md)。

完整方向与跨季学习研究入口为
`scripts/research_direction_season_transfer.py --output <新目录>`，
复核入口为`scripts/verify_direction_season_transfer.py --source <研究目录>`。
本地25–26赛程/xG只在同赛季名称键内计算窗口，不猜原生ID、不拼接跨季球队历史；
旧日期无精确时区，窗口及赛季进度额外排除前一日。五联赛各自拟合完整三分类，
历史权重`.25`，新增赛季进度与方向/节奏交互及当季方向交互；训练、标准化和制品
均只读目标北京日前标签。赛季进度由截止日前已完赛的全联赛赛程计算，
不能使用目标赛果或赛季最终成绩。三盘180场与全部260特征场分列；
研究结果不代表线上冻结验收，也不自动启用模型。

无交互重训与客胜下降诊断用
`scripts/research_direction_away_diagnosis.py --source <跨季方向冻结目录> --output <新目录>`。
主方案只消费12项方向特征，不消费阶段、赛季指示及其交互；
从原始引用重算后按日重训，核对与原无交互制品逐项相等。
类别平衡、降低旧季权重、加强收缩和精简方向特征仅为固定诊断头。
权重只能使用目标日前训练类别计算，不使用目标日或整批结果分布。
复核入口`scripts/verify_direction_away_diagnosis.py --source <原冻结目录> --output <诊断目录>`；
诊断头不授权替换正式模型。

图表驱动的分组收缩研究用同入口`--grouped-shrink`：
五联赛分别训练、旧季权重保持`.25`，基础攻防5项L2为`.15`，
其余近期/主客场变化、转化率及节奏7项L2为`.45`。
仅比较固定分组方案与统一收缩、原无交互对照，不根据目标日标签搜索参数。
分组方案仍须概率质量、命中/误报、时间复核及后续独立日期验证，
历史诊断不能自动授予生产资格。

当前方向模型的可靠性研究入口为
`scripts/research/research_direction_reliability.py --source <direction训练目录>
--baseline <当前方向重算目录> --output <新目录>`。
固定比较当前12特征算法、两阶段平局/非平局方向模型、对手校正Poisson，
以及等权融合、过去OOF学习融合和过去OOF温度/类别截距校准。
两阶段模型沿用旧季权重`.25`、L2`.15`，增加三项已按截止日计算的对手强度特征；
融合与校准在本联赛更早北京日的OOF NLL+Brier上拟合，以50有效场向先验收缩。
本轮不将历史赛后盘口作为训练特征，三盘与仅特征分母分别报告，
最终训练包只留研究候选，不更新不可变生产路由或准确率指针。
同入口加`--verify`可复核冻结来源、全折训练/OOF队列、概率和指标，
末日五联赛另执行正式训练器参数对照与原始目标数据突变检验。
当前模型、候选与盘口基线分别列示；平局漏判未改善时不得宣称平局修复通过。

真实三盘、严格同日排除、特征数值复算、模型资格、风险与比分分布门仍保留。
取消两项额外补证不代表当前尚未激活的模型已合格。

## 12特征正式训练入口

`app/cli.py train-direction-models`将已核验比赛用于实际五联赛独立训练，
从原始赛程/xG重算窗口，再保存最终参数、真实梯度损失日志和全部训练ID，
登记到`TrainingCandidateRegistry`并导出固定执行器支持的六组件。
固定设置为旧季权重`.25`、统一L2`.15`、180步；不消费阶段交互或盘口特征。
当前冻结批次仅支持截止日`2026-10-31`。旧季本地球队键只在旧季窗口内使用，
不伪装原生ID；当季原生ID独立计算。最终训练包含该日前全部合格行，
历史指标继续由目标日前逐日制品计算，不用最终模型反测训练集。

```bash
../.venv/bin/python3 -B app/cli.py train-direction-models \
  --source /absolute/path/to/direction_grouped_shrink_2026-10-31 \
  --output /absolute/path/to/new_training --as-of-date 2026-10-31
../.venv/bin/python3 -B scripts/verify_direction_training.py \
  --output /absolute/path/to/new_training
```

数学包可被固定候选执行器读取，不代表12项原生特征已完成在线证据登记。
状态`TRAINED_CANDIDATE`与生产激活分开；融合/校准恒等、相似盘关闭、
风险`internal_only`且仓位0。后续在线原生特征证据接线、真实未来冻结验收、
联合比分分布与生产风险合同完成后，仍须通过`ManifestRegistry`准入。

历史回溯入口：

```bash
../.venv/bin/python3 -B app/cli.py research-native-walkforward \
  --source-dir /absolute/path/to/native_features \
  --market-inputs /absolute/path/to/audited_inputs.json.gz \
  --output /absolute/path/to/new_research_directory \
  --as-of-date 2026-10-31
```

此入口评估当前命名的四项历史xG模型、联赛先验融合及温度校准，
不是旧多模型完整链。固定400步、L2=.1、学习率=.06；每队至少3场
历史、训练至少12场且跨2日，此阈值在看结果前确定。所有特征、训练、
融合、校准均排除目标北京比赛日当天和之后数据。法甲温度使用过去
跨联赛OOF全局基线加本联赛残差收缩。

输出各联赛及整体 Top1、NLL、Brier、平局召回和95%区间；真实三盘
样本与仅特征诊断分列。历史采集时间不倒签，赛后取得盘口基线明确标
`posthoc`，不冒充线上冻结预测或真实滚动验收，不更新生产准确率指针。
原始数据、源码、逐日制品散列及逐场依赖队列可独立复算。

可选`--snapshot-dir /absolute/path/to/snapshots`只补读已有真实文件。
联赛、主客顺序、日期、嵌入赛程MatchID及开球时间须匹配，三盘须通过质量门；
合格补充原字节一并冻结到研究输出` supplemental_inputs/`，不修改源文件。

平局优化研究使用同一入口的 `--profile draw-enhanced --baseline-dir <冻结目录>`。
保留基线、稳定先验融合、主客场/近5场节奏特征、Poisson比分、
Dixon–Coles低比分相关性、完整融合六组消融。主客场窗口向球队全历史收缩，
新增联赛节奏分母、近期进球及低比分比例、对手强度差；所有窗口按目标北京日截止。
三盘仍以原冻结绑定分列统计。历史盘口没有赛前可用证明时不作为模型特征。

融合在过去OOF的NLL+Brier上调参，模型权重限制在`.5–1`并以50场向1收缩；
比分模型在过去训练样本上学习xG进球转化及节奏，低比分相关性在至少24场
过去OOF的比分NLL上估计，以80场向独立模型收缩，允许正负符号。
完整融合也只读取本联赛过去OOF。所有制品、特征依赖和验收规则写入新研究目录。
增强研究制品不冒充当前生产执行器已经支持的六组件整包。

```bash
../.venv/bin/python3 -B app/cli.py research-native-walkforward \
  --profile draw-enhanced --baseline-dir /absolute/path/to/frozen_baseline \
  --source-dir /absolute/path/to/native_features \
  --market-inputs /absolute/path/to/audited_inputs.json.gz \
  --output /absolute/path/to/new_draw_research --as-of-date 2026-10-31
../.venv/bin/python3 -B scripts/verify_draw_walkforward.py \
  --source-dir /absolute/path/to/native_features \
  --baseline-dir /absolute/path/to/frozen_baseline \
  --output /absolute/path/to/new_draw_research
```

平局改善验收同时要求准确率不降、平局命中增加、误报不增、NLL/Brier不差，
以及至少3个联赛概率质量不差。DC比分局部验收对比独立Poisson的比分NLL、
低比分平局Brier与胜平负NLL/Brier。局部改善不等于平局Top1问题已经解决。
这批历史样本此前已用于诊断，不能宣称未触碰的留出集或线上赛前冻结验收，
也不自动修改生产模型激活与准确率指针。

动态攻防与事件残差研究使用`--profile dynamic-strength`，`--baseline-dir`指定
已冻结的`draw-enhanced`目录，`--reference-dir`指定此前动态门控的冻结目录。
按原生球队ID和目标北京日前历史，计算30日衰减、对手校正、主客窗口收缩的
攻防强度，以及向联赛水平收缩的进球/xG与失球/xG转化率。
平局与模型弱方获胜分别训练过去OOF的logit残差；弱方头仅消费非平局样本，
不改变平局概率。训练弱方由残差前模型定义，历史盘口只用于评价市场冷门，
不作为本轮训练输入。逐场状态、两类系数与依赖队列独立保存。

此profile仍是历史研究，不授予生产激活，也不将残差后的胜平负与调整前
比分分布混称为合格联合分布。三盘完整样本与仅特征诊断分列；所有来源、
原有特征、盘口绑定、训练和预测队列须与冻结对照一致。

```bash
../.venv/bin/python3 -B app/cli.py research-native-walkforward \
  --profile dynamic-strength --source-dir <native_features目录> \
  --baseline-dir <draw-enhanced冻结目录> --reference-dir <动态门控冻结目录> \
  --market-inputs <原盘口文件> --as-of-date 2026-10-31 --output <新目录>
../.venv/bin/python3 -B scripts/verify_dynamic_strength.py \
  --source-dir <native_features目录> --baseline-dir <draw-enhanced冻结目录> \
  --output <上述新目录>
```

2026-11-01 的昨日完整链残差研究入口为
`scripts/research/research_incumbent_residual.py`，分支消融为
`scripts/research/research_incumbent_branch_ablation.py`。二者以
`change_direction_round139_2026-11-01` 保存的实际 `round94_best` 概率为基准，
只消费同联赛、更早北京日的本季真实预测误差；固定258场完整分母，不以旧季盘口
替代该基准的历史OOF。生成后用 `--verify` 重拟合复核，
`scripts/research/research_incumbent_audit.py` 独立检查身份、标量指标与分支不变量。
该轮未超过153/258（59.30%），不激活模型；12特征链的49.61%不得混称该基准成绩。
平局命中由逐场混淆矩阵统计，字段缺失不得记为零。

后续局部证据研究入口为 `scripts/research/research_incumbent_local_evidence.py`
（固定核与伪计数误差修正）、`research_incumbent_local_switch.py`
（同类有序方向分歧的决定性对门控）和 `research_incumbent_market_recovery.py`
（固定10%/25%/50%盘口对数池）。三条试验仍使用完整258场与更早同联赛本季OOF，
各自支持 `--verify`；`research_incumbent_local_report.py` 独立复算统一报告。
最佳保持153/258；局部修正与盘口回收的历史选择器均151场，未激活生产。
候选事后覆盖169场仅是容量诊断，严禁作为可实现准确率或逐场选优依据。

针对平局数据变化的研究入口为 `scripts/research/research_draw_pattern_changes.py`：
2026-11-01后续字段审计发现该研究矩阵有15行亚盘终盘特征缺失，其中本季258场内
30826、32271两场缺失；不据此断言原始盘口不存在。258是研究队列完整分母，
三盘终盘特征完整子集为256场。涉及亚盘的分析排除缺失，不补零，不发布为完整三盘验收。
比分分型、固定变盘组合及候选贡献核验见 `scripts/research/research_draw_subtype_features.py`。
1:1旧季分桶发现、相近比分负例和市场锚/学习残差分解见
`scripts/research/research_draw_one_one_diagnosis.py`；当前队列仅作描述，不用于阈值筛选。
只用上一季同联赛前60%日期确定分桶，后40%日期验证，当前赛季只消费目标北京日前
真实预测误差。`research_draw_pattern_head.py` 以全部旧季分段合格规则训练独立平局头，
保留原主客条件比例，并保护原完整链已选平的概率；两脚本支持 `--verify`。
`research_draw_pattern_report.py` 独立审计并生成数据变化与逐场得失报告。
固定L2=3、50%融合候选取得155/258（60.08%），平局命中8→10、误报3→4，
新增2场法甲平局且未丢失原命中。误报及联赛概率质量门尚未全部通过，
该候选仅保留研究资格，不激活生产，不覆盖线上冻结准确率。

平局分型优化入口 `scripts/research/research_draw_subtype_optimization.py` 固定8组候选：
完整市场字段旧季总平局/1:1合格规则并集、二分类及非平/0:0/1:1/高比分平四分类，
同联赛严格前日训练；15行缺亚盘特征不训练，本季2场缺失目标保持原基准。
四分类50%融合L2=3为154/258，1:1命中2→3但误报3→4且1:1 AUC下降；
L2=12为153/258且NLL/Brier改善，平局命中未增。无候选通过全部门，不激活生产。
`research_draw_subtype_optimization_report.py` 独立核验指标，完整市场字段256场单列。

真实本季OOF修正入口 `scripts/research/research_draw_oof_correction.py`：
仅同联赛严格前日round94真实概率拟合总平局/1:1残差，L2=3/12；门控只评价更早
实际前序预测，禁止回算训练收益代替门控证据。原始总平局修正148/147场命中、
误报11；1:1修正151场、误报5，均未通过。全部门控0次启用，输出保持153/258基准。
最新参数写研究目录latest_models.json，cutoff为2026-11-01，不激活生产模型。

局部改判门控研究入口 `scripts/research/research_draw_local_gate.py` 固定16组：
概率优势过滤、同联赛同方向局部净收益门、方向净收益门及局部零原命中损失门。
只允许新增改平候选，其他场次保持原概率；历史证据严格排除目标北京日。
仅概率优势过滤为149/258、平局误报9；历史门支持度最多1场，均未启用，
输出保持153/258基准，不是修正增益。无候选合格，不激活生产。

完整历史OOF顺序调整入口为 `scripts/research/research_complete_chain_oof.py`：
固定 `uniform_full_chain_v1` 重构风格/射门/人员连续性/攻防图/机会组合/谱核/优势门控，
所有层生成旧新两季同口径逐日OOF，再训练联合NLL与Brier三分类。该模型更改了旧新季
平局及门控训练范围，不是round94原概率复现，也不是生产多模型全链；旧季不再用市场
参考冒充完整链OOF。冷启动保留全队列分母但禁止进入后续门控和联合层训练。
原文亚盘纠错与真实三盘通过、15行转化字段不完整这两个事实必须分别披露。

`verify_complete_chain_oof.py` 抽样从原始历史重算特征并检查全部盘口；
`verify_complete_chain_models.py` 对真实联赛折执行全部组件目标污染测试。
`research_joint_rest_increment.py` 固定只使用此前联赛比赛的休息与14日负荷增量，
不冒称完整赛程或欧战负荷。历史首发/伤停发布时间不能证明时，不倒填为赛前信息。
`research_complete_chain_report.py` 读取核验最终指标并锁定NLL联合层未来实验配置，
`research_freeze_complete_chain_experiment.py` 在开球前根据锁定参数计算并冻结候选概率。
未来基础分量仍需重新计算及推理复现，未来赛果待完成；不得将历史OOF或参数锁定
称为已完成未观察验收，不自动激活生产。产物在工作区 `complete_chain_oof_2026-11-01/`。

本轮全量完成1433行、583个联赛日期折，其中1214行完整链拟合、219行冷启动参考；
当前258场重构完整链143场命中，联合NLL138场、联合Brier137场、联赛休息增量138场。
NLL/Brier均未改善，新增方案不通过历史推进门。该143场不是原round94的153场数值复现，
不得将差异描述为线上基准退化。42项专项回归、全市场来源核验及50项真实组件目标污染检查通过；
最终研究结果见工作区 `complete_chain_oof_2026-11-01/report.md`。

后续联合训练入口 `scripts/research/research_joint_oof_training.py` 固定凸概率融合与18项
概率对数比三分类，分别采用NLL/Brier目标。原始及此前真实候选OOF温度/类别校准均保留；
动态选择只用此前最近80条联赛预测，同时要求概率质量不劣、净命中为正、平局误报不增。
全部1433行训练及583折完整重新拟合通过；`--verify`检查目标污染、梯度及标量概率。
NLL融合142/258，NLL0.970728、Brier0.576115，平局命中5、误报4；
相对重构完整链143/258仅概率质量改善，未提高命中。动态选择139/258，不自动激活生产。
`research_joint_oof_report.py` 独立重算指标；最新研究参数、逐行预测及报告在
工作区 `joint_oof_training_v2_2026-11-01/`，原先未来冻结参数保持原版本。

2026-11-02真实三盘+同比分候选入口为
`scripts/train_fotmob_market_score_models.py`，审计为
`scripts/audit_fotmob_market_score.py`。固定27项特征与power市场先验，
严格同联赛前日扩展训练；市场训练不足20行时历史诊断只用真实市场先验，
不能用缺盘口旧季xG行补入训练。未绑定、时间冲突与冷启动分列。
本批257场共同分母：旧12特征117场、新候选119场、市场138场命中；
新候选平局命中7、误报20，NLL/Brier均退化，候选接线质量门不通过。
当前正式执行仍选择原FotMob 12特征候选，不自动激活。
冻结三盘的新数学路径可在复制账本中验证，隔离执行不等价于LIVE验收。
最终数据与逐场对照在工作区 `fotmob_market_score_verified_2026-11-02/`。

2026-11-02 用户授权复用澳客首发伤停接入市场候选：
领域模块 `domain/market_roster_features.py` 提供分类型资格与残差执行，
研究入口 `scripts/research/research_market_roster_ablation.py` 消费已核验市场平局OOF。
不以父快照时间补写阵容自身时间，未确认阵容只列独立参考臂；
伤停不依赖首发确认，injured/suspended计缺阵、doubtful不计整场。
初批确认首发0行，伤停49行仅2个目标执行残差，概率损失退化。
继续诊断发现9场同页汇总人数与逐球员伤停名单不一致，新增
`injury_player_count_source_conflict`：先核对含doubtful的完整名单计数，再选确定缺阵。
修复后伤停40行，最多同联赛前日11行，全部训练冷启动；全分母140/257保持。
领域接线不等于正式路由选择或激活。当前报告与审计见工作区
`market_roster_count_verified_2026-11-02/`，根因见 `market_roster_diagnosis_2026-11-02/`；
原 `market_roster_verified_2026-11-02/` 为修复前不可变研究证据。

2026-11-02弱优势变盘与攻防研究入口为
`scripts/research/research_weak_movement_state.py`及`research_weak_movement_focus.py`：
五联赛独立拟合，当前盘最大概率≤45%且主客差≤10pp才修正，
新增训练排除开球后盘口，历史研究基线、冷启动和完整分母保留。
`research_weak_league_routes.py`比较逐联赛有效分支；
`research_weak_league_protected_routes.py`增加原平局Top1保护，均支持`--verify`。
联赛路由允许前序概率质量改善而命中不变，但不得将事后联赛最优当成前序成绩。
保护后140/257保持，未增加准确率。西甲前序NLL/Brier改善，
英超、意甲前序质量未通过，德甲/法甲实际修正样本不足；
当前推荐只保留西甲弱优势加权双头研究分支，其他联赛保持基础模型。
配置位于工作区`weak_league_protected_routes_2026-11-02/recommended_league_routes.json`；
原基础概率保持、参数散列及逐折时间核验完成，不激活生产或覆盖正式方向路由。

2026-11-02后续按用户纠正，固定研究候选改为保留五联赛各自改善逻辑，
不因前序自动选择门不足删除法甲或德甲的小样本分支。
新入口`scripts/research/research_league_increment_stack.py`核对七组前轮证据，
将历史平局头替换增量、历史条件方向/xG增量与弱优势状态增量按联赛组合。
法甲包含市场平局头、历史状态＋亚盘条件方向头及本轮双头；
德甲包含历史平局头、10%xG融合及联赛画像；
英超均衡度交互＋状态、意甲平局修正＋变盘、西甲平局修正＋加权双头。
全分母固定组合142/257，基础140/257，新增4/丢失2，
NLL0.958298→0.951591、Brier0.568692→0.564755。
德甲20→21/36、西甲38→39/69；其他三联赛命中保持且概率指标改善。
法甲实际修正8场，本轮双头仅2场；西甲平局命中2→5但误报0→3。
固定联赛配置由已观察成绩提出，配对p=0.6875，不能称为独立验收；
此前数据动态选支仍140/257，德甲动态概率退化。
配置及来源引用在工作区`league_increment_stack_final_2026-11-02/fixed_research_routes.json`，
独立赔率重构、源散列、88日期折及分母核验PASS。
上述五联赛配置取代“只保留西甲”作为当前固定研究候选；旧前序报告保留，
正式生产路由及模型激活状态均不变。

2026-11-02继续新增数据研究：`research_league_data_increment.py`在142/257组合上
验证交锋内容、攻防趋势、同公司变盘共识、状态可靠性等12候选；
`research_league_rolling_state.py`补充跨季衰减滚动攻防/进失球背离6候选。
滚动窗口只取同联赛同球队ID此前最多10场，旧季权重0.25、
180天时间衰减；双方5＋5趋势覆盖从27增到207场，
不借用其他联赛、不把旧赛季状态等同当前状态、不倒签采集时间。
`research_league_data_routes.py`组合有效联赛增量，推荐保留：
德甲公司共识＋滚动趋势、法甲交锋、英超滚动趋势、
意甲交锋＋结果内容背离、西甲保留原142组合中的西甲分支。
法甲结果背离单独改善但叠加交锋后Brier变差，推荐去掉重复层；
西甲新特征虽可多中1场但NLL/Brier退化，不追加。
最终固定候选143/257（55.64%），上一轮142/257，
NLL0.951591→0.946803、Brier0.564755→0.561910，
英超23→24/50，新增1场、丢失0场，平局命中/误报保持5/3。
18候选共1768个真实拟合头，严格前日依赖65498条，
396项独立指标及4866条滚动原始依赖核验PASS。
两阶段全联赛前序自动选择分别142和141场；固定联赛组合与法甲层移除
均基于已观察成绩，不能冒称新比赛验收或因同日排除就消除了选择偏差。
最新研究配置位于工作区
`league_data_routes_verified_2026-11-02/fixed_research_routes.json`，
正式路由和生产资格仍未修改。
