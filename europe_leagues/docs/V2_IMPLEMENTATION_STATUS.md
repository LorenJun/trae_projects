# 2.0 工程状态与验收边界

2026-11-05 续批：采集至解析、共享事务、Harness业务阻断、亚洲拆注结算、
世界杯同日隔离及14场冻结投递复核已同步；最近代码回归与最新预测证据见
[PROJECT_STATE_CURRENT](PROJECT_STATE_CURRENT.md)。五联赛候选交付READY不表示生产资格已通过。
下文保留历史批次时点、计数与原验收条件，不作为新版本状态。

2026-10-31 后续用户决定优先于下文早期合同/目标补证要求：基础预测取消
盘口合同与未来目标独立身份补证门。保留真实三盘、当前字段匹配、时间隔离、
特征复算与模型资格。27赛季回溯不倒签赛前证据，也不自动激活模型。
实际消费入口与复算命令见 [ADMISSION_POLICY_CURRENT](ADMISSION_POLICY_CURRENT.md)。

历史依赖调整（2026-10-31，用户授权）：取消双源时间、独立90分钟比分和跨源
球队补证前置条件。Understat 五联赛完赛原文通过 `native_single_source_history_v1`
生成xG和赛果叶；比分仍标 `provider_unspecified`。原文散列、球队ID、赛事时间、
赛季和比赛日截止继续复读。默认历史补证不访问 Sofascore；文内早期双源缺口
不再构成单源历史阻断。实施与入口见 [HISTORICAL_NATIVE](HISTORICAL_NATIVE.md)。

盘口流程调整（2026-10-31，用户授权）：正式新采集默认
`first_seen_snapshot_v1`，首次冻结真实当前三盘，临场强制重新采集并复读同场首见原文。
首见称“首次预测盘”，不授予真实初盘或全历史报价资格；缺来源报价时间保留
`quote_at=null`，观察事件时间采用采集时点。首次没有对照时报告
`first_observation`，变动量保持未知。采集不再额外导航博彩公司历史变化页。
当前页主响应与DOM分别保全、分别散列，逐市场采集时点用于同步与时效校验。
冻结基准落不可变账本，独立模型消费复读两份原始记录并核对首见选择。
新包必须明确登记快照模式与`max_capture_age_seconds`；
旧初盘策略、旧验收包与新模式不能互相冒用，不改写已冻结历史验收计划。
真实三盘、当前比赛字段匹配、采集时间和模型验收仍独立阻断；
仅修复报价历史依赖不意味着现有生产模型获得准入。

更新时间：2026-10-30。实施任务与验证证据见工作区
`prediction_v2_execution_2026-10-29.md`、`prediction_v2_validation_2026-10-29/`。
工程回归通过不能替代联赛独立、真实赛前冻结、真实赛果滚动验收。
历史过程中的待执行描述不表示任务当前仍在运行；最终状态以本页顶部续批、
工作区最终报告及证据索引为准。G01–G25尚未全部完成。

生产特征覆盖续批（2026-10-30）：新增4维native_league_xg_rate_v1，使用完整
捕获窗口分母与全部双源xG叶；漏赛/重复/错来源/目标球队ID冲突/零分母拒绝。
共享消费重算、固定执行根与备份闭包已接；完整主链未升级旧观察值。
32项专项26.464秒、93项集成160.526秒、9项端到端35.634秒通过；
本批固定全量1662项通过（runner354.158秒，总计357.661秒；0失败/0错误/1跳过），
真实账本指纹不变。真实审计固定时点3次一致、账本零写入；
1752原生赛事/402截止日前完赛观察、0合格xG/强度。5个Sofa响应明确403；
别名、完整历史、首发/伤停/分钟/战术负荷与独立训练验收仍待补。
报告production_feature_repair_2026-10-30.md；日报已接生产特征真实覆盖。
两个硬编码真实base_dir的端到端测试已改临时账本隔离。
五联赛20个新四维特征共200次隔离资格复读通过、闭包一致，临时账本已清理。
全部324条真实旧特征均拒绝。最终全量原始日志production_feature_validation_2026-10-30.log。

逐维特征续批（2026-10-30）：无凭证任意值缺口已修复；新增固定原生历史
10维变换及同事务原文/目标/输入/收据重算，旧v2-observed保持观察不授资格。
原生重复赛事先实证漏检并保留断言；去重修复后15项专项通过（8.653秒），
等价时区重复样本补UTC归一化，113项最终集成通过（118.885秒），
最终固定代码全量1645项通过（474.952秒，0失败/0错误/1跳过）；
两次未完成旧运行不计通过。最终日志/tmp/feature_transform_full_final.log。
真实首轮296条、全量后320条旧特征全部拒绝，只读0写入、0激活。
独立输入5项、验收恢复9项审计通过。报告feature_transform_repair_2026-10-30.md。
这些只证明冻结原生队列统计，完整分母/阵容/别名/训练谱系继续待补。

当前原生叶续批：完整双源夹具已升级，保留5项缺证拒绝断言；
15项生产/回滚/备份/执行绑定专项通过（8.753秒）。
专项先实证备份第二来源/叶身份断链及新核验模块执行绑定3项漏检，再业务修复，
缺陷断言保留。初轮54项集成仅同日负例夹具1错误（未来比赛不能入账），
夹具修复后该项通过；固定120项集成通过（150.580秒），本批全量1630项
通过（473.739秒，0失败/0错误/1跳过）。日志native_leaf_full_regression.log。
真实只读快照1条result+788条xG全部未合格，零账本写入，无激活。
result缺source_identity；788条旧xG为不可用观察记录，不升级。
证据native_leaf_closure_probes.log、native_leaf_closure_repair.log、
native_leaf_fixture_upgrade.log、native_leaf_readonly_latest.json。
逐维变换/别名闭包/全训练谱系仍待补，不宣称G01–G25稳定完成。
下一批变换探针实证：在隔离合成账本中，同一个合格原生赛果引用可以支撑
无变换凭证的home_attack=1.2和987.0，FeatureRegistry均接受。
这是上一批的逐维重算缺口；本批已保留拒绝断言并修复，见顶部续批结果。
证据native_feature_transform_gap_probe.json；临时目录已清理、生产零写入。

上一固定批次全量回归：1615项，0失败/0错误/1跳过，429.755秒。
运行常量/四窗口日期续批日志为calendar_constants_full_regression.log。
当时下一批原生叶5项失败单列；当前已修复并纳入1630项固定回归。
候选备份四项断链探针证实原门漏检，已补四种记录的类型化引用与原文闭包；
49项备份/源响应/xG/隔离恢复集成通过。恢复仅保全，不授予执行或模型资格。
正式候选CLI及独立两节点DAG已接入，23项集成通过（97.913秒）。
原生跨源生产者与全特征训练谱系继续推进，G01–G25尚未全完成。

后续执行绑定探针发现四种漏检（消费者函数/类别名及两项默认值），已修复。
固定模块新增实际导入绑定、声明默认值及包装器代码/闭包复核；
7项绑定探针与原生事实/采集/恢复共34项集成通过（3.461秒）。
新增原生事实生产者与备份闭包，五联赛真实复读、隔离恢复及最新全量已完成，
结果见 native_source_facts_live_audit/recovery 与 native_facts_execution_full_regression。
原生观察仍不授予 canonical 身份、90分钟赛果或模型资格；
Sofascore访问失败未重试。真实滚动收益与后续G项继续待验收。

五联赛真实复读已完成：1752场原生赛程（380/380/380/306/306），
源标已完赛402场（80/99/88/63/72），零解析错误，11.144秒。
Understat所有90分钟口径仍未证明；这402场源记录不等于之前394条已匹配SoT的xG。
所选闭包1768条原ID/hash/入账时间隔离备份恢复全部一致，scratch已清理；
原源时钟、teams/xG投影/config/归档保护散列不变。证据保全与生产资格分账。
最新全量 native_facts_execution_full_regression.log 已完成1598项，0失败/0错误/
1浏览器开关跳过，397.444秒。正式CLI health-check与candidate status均success=true。
当前进程只读执行根实审PASS：253源码/135加载函数/83消费者导入绑定/
1831标准库及扩展文件；别名篡改实际拒绝、恢复后指纹一致、零账本写入。
native_facts_daily已成功刷新（截止2026-10-30之前），当前五联赛合格已结算均0；
原生观察1752条，canonical与90分钟口径缺证各1752条。归档散列保持不变。
日报JSON与Markdown生成器已同步原生计数和资格缺口，无需再手工追加。
本批已清理17个项目Python缓存目录，保留venv与证据。G01–G25继续实施，
下一批为完整训练谱系、原生跨源身份/赛果、champion与联合分布整包。

## 北京时间与声明完整性续批

候选盘口身份和历史特征cutoff统一为UTC开球转换后的北京时间日期。
UTC晚场的合法盘口可冻结，旧UTC日期盘口被阻断，同北京时间赛日特征仍排除。
AST声明遍历核对模块函数、类及类方法，归属/名称不符或缺失立即拒绝；
供应商与消费者同时替换也不能绕过登记前检查。
10个新增探针修复前确认缺口，修复后26项专项全部通过。
首轮误用系统Python3.9导致co_qualname不可用，验证已改用项目Python3.13；
冻结入口返回BLOCKED而非抛异常，夹具已校正，未改阻断语义。

只读执行根实审PASS：253源码、218个函数或导入绑定、1831标准库及扩展文件；
运行代码篡改被拒，恢复指纹一致，候选/激活/发布记录均0，业务账本零写入。
该审计覆盖固定本地模块的声明、代码、默认值及包装器，
不宣称完整解释器信任根；标准库仅绑定磁盘字节，
动态导入状态、所有运行常量及全部生成方法仍需继续核验。
candidate_runtime_constant_gap_probe.json实际复现本模块BEIJING改为UTC时
加载根指纹仍相同，恢复后基线一致；属于下一批待修常量绑定缺口。

calendar_facts_daily已成功生成；原生事实观察1752条，跨源身份与90分钟口径
缺项各1752条，当前合格已结算样本均0，归档hash不变。
真实账本盘点：fixture/provider_mapping/跨源身份修订均0；
272条强度特征与788条xG证据均未verified；15个训练候选仅研究登记。
1条旧result_evidence虽verified=True，但无source_response/source_identity/训练谱系，
不能作为原生赛果生产资格。真实只读探针native_leaf_gate_gap_probe.json已复现
此缺证叶的feature_dependency_gate仍返回passed=true；这是待修业务缺陷，
不能计为生产资格。旧事实保持原样，后续需补消费门的源证据复核。
候选/DAG/备份集成68项通过，118.363秒；calendar_declarations_full_regression
最终1608项通过，425.597秒，0失败/0错误/1浏览器开关跳过。
正式CLI health-check退出0且使用Python3.13.6，
candidate status的success=true，候选计划/尝试/收据/验收均0。
8线程152次实际回环HTTP负载通过：health24成功、reader evidence24拒绝、
SSE24成功、单令牌80次恰好30通过50限流；四阶段P95分别为
0.171/0.003/0.031/0.004秒。仅测隔离读取服务，未调用真实预测，
业务记录0，scratch已清理；不授予生产SLA或模型资格。
证据为api_fixed_read_load_audit.json及production_lineage_gap_inventory.json。
独立model_acceptance审计全部9项保护/拒绝/恢复检查通过，真实激活仍0。
beijing_window_gap_probe.json又复现训练结束北京时间07:00与下一窗口09:00
同日仍被candidate/live计划验证器接受；两者尚按UTC日期检查，
model_manifest也存在同口径代码。此窗口缺口与运行常量、缺证叶消费门优先修复。
G01–G25尚未全部完成。

## 运行常量与四窗口赛日续批

新增7项测试，首轮23项暴露6项断言失败及1项业务错误：
同北京赛日跨UTC午夜的窗口被错放行，同UTC日期跨北京午夜的窗口被错阻断；
本地BEIJING、来源域名白名单及输入字节限制变化未进入加载根。
保留原断言修复业务后36项专项通过，27.187秒。
执行根现在核对固定模块可解析的本地字面量、集合/字典、北京时区及输入大小声明，
同时纳入model_manifest和model_acceptance的实际函数/导入绑定。
未知复杂常量声明尚不在该校验范围；不宣称完整解释器或全部动态状态信任根。

候选/LIVE计划与整包窗口按北京时间整日排他；
候选与LIVE验收的min_days和分块赛日按开球日期归属，避免检查点跨午夜错分组。
只读实际执行根PASS：253源码、258个函数/导入/常量绑定、1831标准库扩展；
真实内存代码替换拒绝，恢复一致，零候选/激活/发布登记。
额外本进程BEIJING及来源白名单替换实审全部拒绝，恢复散列一致、零账本写入。
独立整包审计9项PASS，事实/config/归档保护散列不变。
calendar_constants_daily已按当前代码刷新，归档hash仍为
0b71aef2c52652bf51bdfc6b579f4815b4d39d77814aeba4162078e6b62df850。
证据见calendar_constants_probe/verified/integration/full_regression及
calendar_constants_live_audit/calendar_runtime_constant_live_audit。
原生缺证叶消费门、跨源身份/90分钟赛果生产者、逐维训练谱系与champion仍待下一批。
相关集成42项已通过（105.326秒），正式CLI健康及候选只读状态success=true。
本固定批次全量1615项通过（1跳过，429.755秒），结果已完成。
下一批test_native_leaf_qualification.py新增4项均复现业务缺陷（2.484秒）：
无源verified赛果、自报raw_uri/hash、父特征引用缺证叶、自报跨源映射全部漏检。
这4项是在本批全量发现测试后加入的下一批探针，不计入该固定批次通过数。
失败断言保留，尚未修改原生消费业务代码。工作流tmp.8Uj7Yu1Bk1已flush；
bootstrap的utree begin被系统Killed9，但初始化仍退出0，结束记录已尝试。
最新只读原生叶盘点feature_evidence280、xg_evidence788均verified=false，
唯一旧verified赛果仍缺原生源/身份；后续字段盘点观察到强度特征284条，
说明在线进程仍追加观察，盘点条数按实际时点记录，不把新增观察计为资格。

## 当前链路

正式单场仍由 `app/cli.py predict-match` 调用 DomainPredictor / EnhancedPredictor，
强制刷新真实三盘。采集先保存原文及首次可用时间；有源证明的报价才映射初盘及
latest_as_of。缺原生报价时间、规则、单公司或开盘证明不补造。

推理显式绑定只读冻结输入，缓存也读取该快照。正式条件模型和校准只消费登记整包；
历史重抓与旧统计标记 POSTHOC_EXPLORATION。联赛真实资格、双时间特征、盘链、
终审及发布时间门缺任一项则阻断；公共对象不含影子概率。
新增持久快照使用 schema 2：UTF-8 原字节散列的不可变压缩对象跨 run 去重，
读取可恢复原始换行和 Unicode；对象与快照同事务保存，旧 schema 1 仍可读取。
未知可用时间不会因压缩、恢复或重新读入提升资格。

Publisher 保存同一公共 Envelope、散列和追加版本。CLI、报告、网页、两类卡片
重读发布引用；被替代、撤销、过期或制品失配的结论不可继续展示。
卡片构建与发送是不同状态，渲染或登记队列不能计为真实发送。

launchd 的正式 `daily_auto_predict.main` 使用十分钟槽及持久 DAG：
schedule → predict → publish → deliver_workspace。
新节点图使用独立 run ID 版本，避免与旧图幂等冲突。子进程的有界采集重试不与
DAG 叠加。publish 只消费 CLI 已发布版本；本地交付保存公共 JSON 并提供幂等收据。
HTML/report/卡片请求登记同源 outbox；外部投递仍须明确授权和真实收据，
本次没有外发。两类预测卡、日常联赛卡、14场主发送和调度器截图已接汇总outbox。
发送前重新读取全部成员；任一已发布成员失效则取消旧汇总。14场阻断成员只展示原因，
不计入分布、平均信心、强胆或冷门建议。截图在渲染后和上传后再次复检。
Webhook code=0记为ACCEPTED，缺消息ID不会记为DELIVERED或授予真实交付资格。
超时、HTTP确认不明或发送租约失联记为UNKNOWN，等待核验，禁止自动再次外发；
发送前准备失败记为RETRYABLE。同目的地/成员版本/版式使用同一幂等请求。
通用文本、赛果和手动静态图片发送仍为独立接口，不授予预测发布资格；
原生消息API收据与远端幂等能力尚未配置。

模拟保持关闭，公共仓位始终为零。合格发布在同一事务保存零暴露，按日和同场
关联汇总；缺相关性验收不提供精确串关价值。候选 Kelly 函数不构成执行授权。

## 真实资格待补

- 当前本地 2026-27 赛程 1752 场，截止日前 398 场，397 场有确认比分；
  巴列卡诺—毕尔巴鄂保留 7m 腰斩、无正式比分证据。最新供应商覆盖仍须单独核验。
- 当前 2.0 合格交付为零；完整旧三盘不等价于可认证的初盘/盘链和赛前可用时间。
- 四项真实攻防特征已登记，但旧上游缺逐修订双时间证明，保持不合格。
  球员、阵容、xG 等全部维度的逐源生产者和缺失分支资格尚未覆盖。
  Registry和样本验收现在递归重读依赖散列、入账时间、同日排他及联赛；
  源可用时间不能晚于父特征声明时间，空依赖/错误类型/循环/越界关闭认证。
  强度服务记录实际文件与参数散列；画像/xG/国家队与俱乐部表的预加载缓存
  在观察或冻结时不能覆盖读取。旧文件原字节另存不可变观察，但available_at仍为null。
  五联赛强度服务默认参数审计20特征、210输入观察复读通过，事实文件散列保持一致；
  这不是完整正式推理各阶段的认证，阵容/策略覆盖后的完整变换整包仍需绑定。
  冻结推理中的三个xG消费者统一核验逐场来源和依赖；缺cutoff不读累计均值。
- Understat真实HTTP边界、Sofascore搜索/事件/统计/阵容响应开始保存逐响应原字节，
  以不可变内容对象去重；HTTP/JSON失败也保存响应引用。本次五联赛Understat实际获取
  成功、散列复读通过；Sofascore HTTP403响应48字节已保存，未重试。
  来源文档观察时间不等于原生事实发布时刻。xG逐场观察仍缺不可变比分与别名映射绑定；
  Sofascore特征变换/身份/事实时钟仍未全绑定，两者均不自动取得模型资格。
  xG对照当前SoT通过394条身份/日期/比分核对，8条冲突隔离；
  独立7m两联赛赛程与当前SoT一致，未擅自修订日期/主客或拼接不同供应商ID。
  原文与四项排查见source_bindings_audit.json、source_conflicts_review.json。
  xG逐行登记额外核对响应内ID、比分、xG和时间，整份响应一致不允许登记响应外的行。
- 相似盘消费者要求日期、双时间、规则、阶段、标签、ESS 和时间块支持。
  未登记/缺证据时不调权。完整来源依赖仍需逐层绑定，不同 ID 不证明独立。
- 市场残差、联合 q_final、仲裁、可靠性区间均须真实独立增量验证。
  固定历史候选顺序诊断是事后敏感性检查，不保留全部阶段锁、也不重算上游，
  不能作为新仲裁优于既有链的证据。
- 盘面变化仅证明报价变化，缺可信交易/投注量时热度为 HEAT_UNKNOWN。
  新快照1328141含26家欧赔、8家亚盘、8家大小球，当前仍为多公司共识且没有quote_at/
  source_opening证据。内置浏览器页面空白，仅有失败@vite/client请求；另一Chrome
  插件连接被拒绝。四项页面复查为ENVIRONMENT_BLOCKED，不能据此声称没有真实盘口。
  证据见native_market_page_verification.json；没有猜测原生时间、开盘、公司或规则。

## 存储与 API

SQLite 是追加审计账本，teams Markdown 仍由 ResultManager 管理事实。
统计衍生更新通过 `archive_report_scope` 一次读取固定大归档，范围内拒绝写入；
正常写入仍保留文件锁、基线和三方合并。

`storage.backup` 提供独立 SQLite 事务快照、散列链/触发器/发布索引检查及拒绝覆盖恢复。
新内容对象同时核验压缩包装散列、解压原字节散列、长度和快照引用；
对象输出限制为 1GiB。旧大快照不删除，逐行校验仍可能有较高单行内存占用。
`PostgresRevisionRepository` 是可选影子适配器，需安装 psycopg 并提供显式 DSN。
`import_verified_backup` 保留原 ID、版本、散列和入账时间，支持重入及完整读比对；
不导入可变发布/outbox索引、不改变任何事实写入目标。本次已安装 psycopg 3.3.6，
并尝试工作区隔离的 PostgreSQL 16.2/18.1；两版本均在启动时触发 macOS
`postmaster became multithreaded during startup`，统一 locale/UTC 后仍失败。
没有进入数据库集成检查，不能配置为正式运行库。诊断见
`prediction_v2_validation_2026-10-29/postgres_adapter_audit.json` 与对应 diagnostic.log。

事实源切换顺序：固定备份 → 隔离影子导入 → 原版本/统计/索引对账 →
真实备份恢复及跨进程负载 → 暂停旧唯一写入口 → 单一写入口切换 →
只读 Markdown/JSON 投影 → 核验后恢复写入。任何阶段失败保留旧唯一写入口，
不建立双主，也不回填历史 LIVE 资格。本次没有执行切换。

`app.api_server` 可在 loopback 启动，角色令牌通过环境注入 SHA256 映射；
正式预测复用同一强制采集链。WSGI并发/API权限/限流/SSE已做隔离负载演练，
没有部署长期服务或配置生产令牌。

## 观测与留存

证据日报包含全赛程分母、版本/模式分账、节点观测 P95、投递状态和零暴露。
观测 P95 不是固定负载 SLA；原生源时间不足时源延迟明确 unavailable。
观测仅输出数量和原因码，不输出凭证、原文、DSN、异常正文或内部文件路径。
验证和争议未结束前不自动删除原始证据；临时日志及 Python 缓存单独清理。

## 本批稳定性证据

快照/恢复新增10项回归；先发现快照所属run校验及备份解压原文校验缺口，修复后
38项相关集成通过。最新核心完整回归1465项、0失败/0错误、1项浏览器开关跳过，
耗时230.226秒，见`verified_full_regression.log`。后续独立审计脚本及日报展示调整
不作为已通过的PostgreSQL验收或新的模型收益证据。真实大库恢复结果单独记录。
最终复验`release_regression.log`同为1465项、0失败/0错误、1跳过，351.350秒。
真实大库恢复内容校验及3439条身份/入账时间对账通过；旧脚本因SQLite物理文件hash
差异错误退出，原FAIL报告保留。修版真实大库重跑PASS：3452条/3424实体，
备份/恢复完整性与逐条原版本身份、入账时间一致，587.281秒；临时复制库已清理。
报告real_ledger_recovery_rerun.json保留各自物理hash与逻辑对账。
实际256MB归档3次快照复用1对象、落盘约45.8MB且原文hash一致；隔离演练不授予LIVE资格。

后续聚合投递/逐源采集74项集成通过（4.420秒），截图及网页41项通过（12.994秒）。
最新全量1483项初跑有3项旧接口夹具失败（153.817秒），已适配并专项复验通过；
完整重验source_delivery_verified_full_regression.log通过：1483项、0失败/0错误、
1浏览器开关跳过，152.885秒。另将8份真实响应以imported方式复制到隔离账本，
备份/恢复14条记录、全部原字节一致、无LIVE资格，见source_recovery_audit.json；
隔离目录及15个Python缓存目录已清理。真实源资格和后续模型增量仍未完成。

特征闭包首轮新增4项均复现顶层verified绕过依赖；修复后86项集成通过。
完整feature_dependency_full_regression.log通过1492项、0失败/0错误、1跳过，
155.199秒。后续联赛/父子可用时钟和逐源计数专项105项通过（4.319秒），
最终完整复验结果见下文。feature_inputs_live_audit.json记录真实文件审计；
210份观察的隔离备份恢复315条记录、13,347,819原字节一致、保留无LIVE资格，
见feature_input_recovery_audit.json，临时复制库已清理。
恢复脚本首轮遗漏内容对象事务参数导致TypeError，修复后通过；不是生产账本损坏。
最终feature_dependency_verified_full_regression.log通过1493项、0失败/0错误、
1跳过，147.291秒。105项最终专项亦通过。真实五联赛原文逐行xG登记通过394条
（英超80/西甲99/意甲83/德甲63/法甲69），8条冲突继续隔离；全部verified=false，
见xg_native_rows_audit.json。真实CLI health-check成功，日报20:20:13版hash
f9f09c5926241a82d9d453f52b0245de1c9223e5dacb2e75b354970d3fb2ac76，
原归档hash保持不变。训练入口静态盘点11脚本，两个直接配置安装分支已在下批收口，
见training_registration_inventory.json及以下实跑证据；其他静态写点不等价于生产写入。

## 训练入口治理及真实研究复验

`train_joint_draw_models --install` / `validate_draw_market_model --install-bootstrap`
在任何文件操作前拒绝，候选输出策略为关闭状态。`--register-candidate`将实际传入
训练/策略/入口状态或市场证据原文和输出保存到不可变内容对象，按联赛登记
POSTHOC_EXPLORATION；登记明确all_inputs_bound=false、deployment_authorized=false。
实际历史/事实文件与整个变换代码包尚未全绑定，登记不构成未来真实验收资格。
Manifest引用研究候选时重读并拒绝激活；不会靠修改调用者布尔字段提升资格。
日报只展示白名单候选计数，不展示输入正文。

隔离入口首次复现1失败/1错误，修后35项通过。首轮全量1495项通过
（149.769秒、0失败/0错误/1跳过），最新治理专项62项通过（4.305秒）。
真实bootstrap重跑361历史输入、202可评估场：总净增1，西甲+4、英超-1、法甲-2，
不是五联赛稳定增量。联合研究使用保存精确入口状态的v6批次；五联赛研究门均未通过，
没有生产激活。两个真实研究批次分别登记五联赛候选，仍不算2.0合格交付。

首轮候选恢复发现首次写入含revision、复用不含revision造成内容引用不稳定；
修正为固定四字段引用，原批次与FAIL记录保留。bootstrap v2隔离恢复372条、
9,622,625导出字节复读通过；联合候选恢复19条、27,062,925导出字节复读通过。
字节数按五联赛重复引用累计，存储仍去重。幂等ID、错误hash拒绝、研究激活拒绝
均通过；隔离目录已清理。证据training_candidate_recovery_audit.json、
training_joint_candidate_recovery_audit.json。

旧full_chain_joint批次393场均缺精确状态，三盘门后390场进入入口状态检查；
原脚本KeyError已改为BLOCKED、逐场缺口与输入hash，未登记候选。
其他3场未过既有盘口门，不以填补状态或放松门补位。
training_joint_missing_state_probe/input_validation.json保留该阻断；
完整v6入口用于另一个独立研究目录，不替换旧批次。
全部维度生产者、完整特征/变换/别名/事实依赖、原生盘链与真实独立验收继续未完成。
真实CLI health-check成功；training_governance_daily/latest_status.json为status=ok，
当前推理hash为88eb8fdd9184f5ce429b67e62b15849dbc087bb8c6095e9ea60c58bcc0271e1c，
归档hash仍0b71aef2c52652bf51bdfc6b579f4815b4d39d77814aeba4162078e6b62df850。
实际账本15研究候选（保留首轮5条），model_activation记录0条。
feature_transform_consumption_inventory.json盘点正式融合28个入参；
除四攻防外，其余身份/特征/策略参数仍需与完整变换依赖逐项绑定。
最终training_governance_verified_full_regression.log：1495项、0失败/0错误、
1浏览器开关跳过、151.351秒。6个Python缓存目录已清理，训练恢复scratch为零。

## 推理实际调用边界与代码原文

正式冻结run在融合消费前复制实际28个入参，保留身份、数值、数组、null及proxy来源；
同时保存core入口参数和build_prediction_result的实际参数。推理前捕获项目Python
代码包，记录加载的run字节码散列；推理后和登记前复检代码原文变化。
强度的内层读取向父追踪传播，父子重复读取变更及拒写信号不丢失。
workflow读取覆盖review_learning、core情报/强度/融合/调整与postprocess。

新增inference_consumption追加记录把调用参数和代码原文存入不可变内容对象，
实际读取重读既有run_snapshot所属文件及散列，不从磁盘重抓后冒充原消费输入。
复核与备份同时核验run/快照/对象引用。观察在推理后入账，available_at=null、
verified=false、all_inputs_bound=false；没有倒填赛前时间。发布门不接受调用者
伪造的inference_consumption_gate.passed。日报仅统计观察包数量。

这仍不是全部数学特征的生产认证：原生比分/别名/阵容负荷依赖、加载的全部依赖字节码、
观察范围外的workflow前置上下文及risk/joint阶段还需进一步绑定。旧四项FeatureRegistry
不能代表完整特征契约，保存28个调用入参也不代表固定128维模型或全部阶段闭包。
未绑定缺失分支和原生盘链继续阻断，不能以本批记录启动生产调权。

新增读取传播测试首轮2FAIL；其中xG默认零权重的夹具错误已明确纠正为显式.25，
另一项子读取/拒写传播为真实缺口。修后17项专项通过；101项集成通过
（110.899秒）。全量及五联赛实际审计继续执行，最终结果以对应日志为准。

完整inference_consumption_full_regression.log通过1502项（196.534秒），
0失败/0错误/1浏览器开关跳过。真实德甲运行证据的隔离恢复3686条记录，
原ID/入账时间/调用参数/代码原文一致，无生产资格，scratch清理；
inference_consumption_recovery_audit.json为PASS。CLI健康检查成功。

五联赛修版v2已完成四联赛实际观察，均保存28入参、2278–2282读取文件、
292代码文件；资格仍false。发现fusion_parameters_not_registered被混入字节观察
完整性错误后，主动停止v2余下执行以修正分账，保留RUNNING报告/原始记录/日志。
该原因现单列upstream_qualification_gaps，仍保留原input_snapshot_gate阻断，
不放开模型门。日报Markdown补同源观察数量。修正后v3及最终全量仍待执行，
上面的1502项结果不能声称覆盖这两项后续变更。

独立验收绕过已实证：隔离账本接受仅自报passed=true、LIVE_FROZEN与不存在plan的
manifest激活。independent_acceptance_bypass_probe.json为CONFIRMED_GAP，
仅隔离库1条激活，真实项目model_activation仍0；临时目录清理。
后续必须收口到不可变独立plan/acceptance引用及实际验证器，不保留自报布尔授权。

### 推理观察最终复核

修正资格分账和日报展示后，v3五联赛实际研究审计全部PASS：
英超/西甲/意甲/德甲/法甲读取文件数分别2281/2281/2282/2278/2280；
每场保存28个融合入参及292份Python代码原文。实际冻结盘口、主客身份、
供应商MatchID、调用边界逐项一致，公开输出无概率且保持阻断。
五场均将fusion_parameters_not_registered保留为上游资格缺口，
所有源事实/config/归档保护散列不变，没有最新盘口刷新、发布或历史LIVE授权。
证据：inference_consumption_live_audit_v3.json及同名日志。

最终inference_consumption_verified_full_regression.log：1502项、
0失败/0错误/1浏览器开关跳过，198.626秒。此回归覆盖前述业务修改；
运行开始后新增的4项激活缺口测试另行执行，不包含在1502项内。
新增test_manifest_acceptance.py四项均复现旧业务缺口：未知plan、自报布尔、
任意类型记录和空样本model_acceptance均不能提供独立授权，旧代码却接受。
测试技能流程已结束，业务修复尚待后续批次，不能把这4项称为通过回归。

正式CLI健康检查success=true。inference_consumption_verified_daily状态ok，
当前推理hash b59a3b95414cf9e08b0186d0bfd138feae95d91175e75058cdcda3402954c55b，
归档hash保持0b71aef2c52652bf51bdfc6b579f4815b4d39d77814aeba4162078e6b62df850。
日报生成早于最后法甲观察入账，观察数量需在下一批刷新；不存在当前版本已结算
真实资格。缓存文件扫描为空。本次全部后台验证进程已完成。

消费者静态复核另发现基础publication检查、actuarial_calibration.authorized、
evaluation_governance.verify_sample未传制品目录；独立验收修复需覆盖这些位置。
预注册须冻结指标/窗口/停止规则/试验数量，验收应重读不可变来源并重算，
不可把调用者passed、虚构初始认证包或循环自我认证作为首个生产包资格。

## 独立验收入口收口

`domain/model_acceptance.py`新增不可变预注册协议与验收引用验证器。计划冻结联赛、
六组件与参数/政策包散列、四个严格同日排他的窗口、固定赛事队列、指标阈值、
最低样本/赛日、一次试验预算和完整队列停止规则；已登记plan ID不能改协议。
Manifest必须提供类型/实体/hash/入账时间可核验的model_acceptance和evaluation_plan
引用，不能靠passed或汇总指标自报授权。验证器逐项重读冻结样本及真实交付引用、
赛果双时间证据并重算Top1/NLL/Brier；评估窗口结束且标签已入账后才允许验收。
验收引用循环和未知独立首包来源保持阻断。

基础publication终审、Publisher、calibration和evaluation_sample验证均补齐制品目录；
后者传递同一repository，避免PG证据查到另一个SQLite账本。Manifest.resolve不再
直接返回最新记录：再次核验独立验收和真实制品散列，异常或伪追加记录不回退旧包。
首次生产包的独立评估生产者/信任根还未实现，本批拒绝用虚构bootstrap或互相引用
启动资格。evaluation_sample引用目前是严格协议边界，不代表已有真实在线样本。

六项隔离绕过探针修复后通过；旧发布/恢复/投递正向夹具仅在测试侧替换独立验收
依赖，并使用真实临时制品hash。验收验证器自己的13项测试不替换verify_acceptance；
其中指标重算隔离样本资格依赖，另有真实不mock的首包自认证拒绝检查。
85项专项首轮84通过/1FAIL揭示“验收入账早于评估结束却读未来赛果”缺口；
时钟修复后independent_acceptance_verified_protocol.log为85项OK、5.207秒。
完整回归已经启动，最终结论待实际完成，不能用旧1502项代替本批结果。

independent_acceptance_recovery_audit.json为PASS：临时3条计划/验收/伪激活
备份恢复逐条原ID/hash/入账时间一致，恢复后仍无资格；9项检查全部true，
scratch清理。真实库evaluation_plan/model_acceptance/model_activation均0条，
源事实/config/归档保护hash全部不变。SQLite物理hash不同但逻辑对账通过。
原生盘链、全部特征/缺失分支、完整workflow/risk观察、真实独立增量及PG环境
仍未完成，G01–G25继续执行，未发布/外发/切事实源。

本批完整independent_acceptance_full_regression.log通过1515项、
0失败/0错误/1浏览器开关跳过，213.005秒。正式CLI health-check成功。
independent_acceptance_daily已刷新为status=ok；19个实际推理观察包、
1490份特征输入观察、15个研究训练候选保持与生产资格分账，
五联赛当前版本已结算认证样本仍均0。推理版本hash为
2ecb140c4a7904d7a8147acfe44fd027eb1896398af0366b0afaf1c844096482，
归档hash仍0b71aef2c52652bf51bdfc6b579f4815b4d39d77814aeba4162078e6b62df850。
5个运行期Python缓存目录清理；所有本批后台验证进程已完成。

## 完整冻结后工作流观察续批

只读观察现在在bind_snapshot之后立即开始，包含fixture/manifest与世界杯上下文、
review-learning、core、后处理、特征快照、联合比分、治理审计和首次风险终审。
采集与冻结前实际强度计算继续在观察范围外，不能称全部输入原生资格已齐。
ExitStack由isolated_run管理：提前返回或异常退出也会恢复读取ContextVar和当前线程
已有profiler；正常终审后显式关闭，再入账观察记录及独立发布资格复检。
第二次检查仅调用validate_for_publication，不重复风险调权。

项目实际执行代码的指纹与同解释器编译原文比较，包含闭包/嵌套代码；记录加载实现
与源不一致及运行中代码变化。这里只观察项目Python代码，外部库/运行环境与原生
数据变换认证仍不齐；调用者不能靠loaded hash提升模型资格。
消费包新增workflow/joint/risk调用边界和已加载代码清单。整数进球桶键使用显式
类型编码保存/恢复，避免与字符串键混淆；嵌套凭证继续在入账前拒绝。

FeatureSpec旧missing_branch_qualified布尔不再单独豁免缺失特征。缺失分支重读
已独立验收的不可变激活、features组件hash和同input_schema契约、固定plan及
注册掩码证据。真实项目没有已验收整包，因此不会以空值/默认值启用生产分支。
完整逐维原生特征仍待补，不能把现有四项Registry称全部特征契约。

第一轮实际英超运行未保存消费包；原观察器拒绝联合分布的整数键，以及新证据字段
名称误触凭证关键词检查。该轮实审与初始集成主动停止，保留日志，不计通过。
修正类型编码和字段名为missing_branch_binding后，新增边界回归29项全部通过
（3.015秒）。测试维护首轮有1项账本history漏实体的夹具错误，修正后通过；
原生业务缺口不靠修改终审门迁就。两次测试技能产物均已flush/END。

workflow_observation_full_regression.log及workflow_observation_live_verified.json/log
正在验证当前固定代码批次；结果完成前不宣称完整稳定或五联赛实审通过。
首包独立验证生产者/信任根、原生盘链、原生比分/别名/阵容与PG环境继续待处理。

续验：修正实审已完成英超/西甲/意甲/德甲四场，读取绑定分别
2281/2281/2282/2278，实际加载项目代码项878/860/855/848；
四场观察错误为空，均保留生产资格false，法甲仍在运行。
新英超/西甲实际run的完整传递内容实体3691条隔离恢复PASS，原ID/hash/入账时刻、
调用边界/代码/加载指纹一致，scratch清理。此为选定完整run恢复，不是全账本恢复。
全账本备份被2条旧观察的76个null内容对象绑定拒绝，其中一条旧自报
observation_complete=true；原记录未改、备份校验未放宽，需另行显式隔离治理。
证据workflow_legacy_consumption_binding_failures.json、
workflow_observation_recovery_audit.json及workflow_observation_recovery_verified.json。

全量首轮1527项：2FAIL/0ERROR/1浏览器开关跳过，377.221秒。两条旧持久化夹具只
替换publication模块终审，未隔离workflow直接导入的复检别名。仅测试侧补齐隔离后，
104项写入/冻结/消费/真实终审/验收专项通过（6.081秒）；业务门未放宽。
新workflow_observation_verified_full_regression.log正在执行，结果待完成。
正式CLI health-check进程退出0，输出解释器3.13.6及local-chrome可用；
该输出没有success字段，不能用不存在字段编造结论。
实际原生xG盘点394条：各联赛verified/score_revision/alias_revision均0，
workflow_native_dependencies_inventory.json保存逐联赛计数及待补闭包。

五联赛最终实审全部PASS，法甲实际读取2280文件/加载868代码项；
所有场次28入参/294代码原文、无观察错误或加载原文漂移，事实/config/归档
散列保持不变。原生事实/别名依赖与融合参数登记仍缺，生产资格均false。
完成后的workflow_observation_daily于21:28:15成功刷新，归档散列不变。
最终全量回归结果仍待接收；下一批为旧缺口证据隔离归档和原生依赖修订，
证据保全不等于完整输入重建或恢复生产资格。

workflow固定批次最终1527项回归通过（286.996秒，0失败/0错误/1跳过）。
两条旧观察的76处缺引用，其原冻结内容对象实际完整存在且已核验散列。
新增storage.quarantined_evidence与不可变consumption_quarantine旁路引用，
仅原冻结对象可用于隔离证据保全；原记录不改、verify_ledger正式门不变。
新增脚本audit_quarantined_evidence执行全账本隔离恢复，不切换事实源。
9项专项和48项相关集成通过；真实全账本演练及本轮改动后的全量回归尚在执行。

该批quarantined_evidence_full_regression.log最终通过1536项、0失败/0错误、
1浏览器开关跳过，303.580秒。全账本隔离演练已复读7026条源记录、4805实体，
两条旁路记录重建76处引用；备份恢复的最终结果尚待接收。正式恢复门仍阻断。

## 原生xG实际比分与别名引用

`build_checked_team_xg`在只读观察内通过ResultManager读取实际比分行及别名，
保存对应文件原字节、六份变换源文件和实际归一化映射；`xg_lineage`追加记录
把每个供应商ID的派生值连接到原始六列比分行。逐行登记重新核验供应商原文
主客名称、日期、比分、xG与不可变谱系，错误主队/比分/hash均拒绝。
别名加载和原字节复核共享同一解析器；缺别名文件明确记录
missing_file_empty_mapping，仍无资格。备份新增该类型原对象复读验证。

身份核对不再静默覆盖同日同主客重复SoT：冲突比分/外部ID/时间全部隔离。
同一供应商ID的不同原行以及同一赛事的不同供应商ID也全量隔离，
完全一致的重复行才去重。新增4项首先复现3类业务缺口，修后24项通过。

真实xg_lineage_live_audit.json为PASS：五联赛394条（80/99/83/63/69）逐行复读，
每联赛13份实际输入、6份变换原文，16.205秒；旧8条冲突继续隔离。
未写teams、xG特征投影、config或归档，保护散列不变。源响应旧first_seen不变，
原生比分与别名available_at仍null，全部verified=false，不是完整生产特征认证。
项目Python原文是保存的变换内容，不证明所有间接模块和外部依赖加载指纹已绑定。

隔离实例首轮6项测试1通过/5ERROR，发现保存另一代码根的对象时缺connection参数；
修复后6项全部通过（1.505秒），没有改测试或放宽门。87项相关集成通过
（4.818秒）；测试工作流两次flush完成，telemetry脚本不存在均退出127。
真实选定引用及其原实体前序链1073条隔离备份恢复PASS、1903932个内容对象
UTF-8字节复读，原ID/版本/hash/入账时间一致、无资格提升、scratch清理；
见xg_lineage_recovery_audit.json。这是选定闭包恢复，不是全账本正式恢复。
该固定代码xg_lineage_full_regression.log现已完成1546项；
后续候选固定批次完成1559项，最新CLI/DAG仍待最终全量。

quarantined_full_ledger_recovery.json最终PASS_ISOLATED_EVIDENCE_PRESERVATION：
7137条备份/恢复记录的原ID/hash/正文/入账时间一致，895.043秒，原缺引用观察
记录未改、事实/config/归档保护散列不变、临时库已清理。源复读起点7026条，
在线追加期间复制事务取得7137条；不要求物理文件hash或动态源条数相等。
源与恢复库verify_ledger均继续拒绝backup_inference_consumption_file_invalid，
隔离保全不能视为正式全账本恢复资格通过。

正式CLI health-check --json为success=true，解释器3.13.6。
xg_lineage_daily于21:49:48成功刷新，当前推理hash为
21b142c4a371a23917688cf96e05281076c939630cd5d65a37a3985b152745a9，
归档hash保持0b71aef2c52652bf51bdfc6b579f4815b4d39d77814aeba4162078e6b62df850。
首包独立候选执行根接入方案见CANDIDATE_EVALUATION_PROTOCOL.md，首版见下节；
不会以研究候选或虚构初始激活绕过生产发布门。

## 候选首包独立执行链首版

xg_lineage固定批次全量回归最终1546项通过，322.162秒，
0失败/0错误/1浏览器开关跳过。其后发现共享依赖缓存只核验第一条父边，
第二条边的时间/类型/实体可能漏检；3项隔离探针首轮2FAIL，修后25项相关通过，
合法共享叶节点仍去重，每条父边均重核验。

新增candidate_execution/candidate_evaluation：命名market_linear_residual_v1
执行器、六制品原文、完整FeatureSpec、固定赛程/检查点、候选内部冻结/复读
收据、三盘/双时间/逐维依赖门和赛果原文重算。独立candidate_acceptance
类型可进入manifest验收分支，不生成初始激活或伪装LIVE_FROZEN交付。
首次完整隔离队列已通过，生产账本无新候选计划/激活/交付。

候选首轮8项中1ERROR是测试响应URL仍指向Understat，修正夹具后8项通过。
新增漂移/主客ID反转边界探针10项中2FAIL，定位实际业务漏检；修复冻结前后
制品复读和原生赛果主客ID/URL核验后62项集成通过（7.870秒）。
后续又补充本地间接业务源码、实际加载字节码与标准库/扩展原字节绑定；
该固定执行根批次已完成1559项全量回归；之后CLI/DAG批次另有23项专项，
其最终全量仍待后续代码固定后执行。

首版仅支持market基准、identity校准、禁用相似盘及内部零仓位；缺失特征无
候选特权。champion配对、真实原生身份/赛果生产者和逐维训练
谱系尚未完成。分块指标是连续赛日观测范围，不是统计置信区间。
现有事后xG/强度观察仍无原生资格；未开启生产调权，不计真实收益提升。

真实只读执行根审计candidate_execution_live_audit.json为
PASS_READONLY_EXECUTION_ROOT：248份本地业务源码、116项实际加载函数代码、
1831份标准库/扩展字节。临时替换本进程calculate_candidate字节码被实际门拒绝，
恢复后指纹一致；零账本写入，candidate_plan/attempt/receipt/acceptance、
model_activation和published_prediction全部零登记。
候选模式在发布终审与递归公共投影中强制BLOCKED/零仓位，
嵌套calculated与final_probabilities清除检查通过。

### 候选备份与正式控制面后续批次

candidate_execution_full_regression.log固定前一批次最终1559项通过
（346.248秒，0失败/0错误/1跳过），不是后续CLI/DAG代码的全量验收。
备份首轮5项新探针中4项暴露候选断链引用漏检，完整恢复正常；
补storage.candidate_backup同一SQLite快照的四种类型/原文/入账顺序闭包，
49项集成通过（21.986秒）。BLOCKED的失败入参保全不授予缺失特征资格。
完整candidate_acceptance连同plan/attempt/receipt/result原引用恢复通过，
恢复返回preservation_only=true、execution_authorized=false。

app/cli.py新增candidate-evaluate的register/freeze/run/certify/status；
独立候选DAG仅freeze_candidate与audit_candidate_receipt，不进入生产发布图。
输入固定JSON schema及项目路径范围，拒绝调用者时钟；CLI使用固定控制面
投影，清除内部分布及日志。重启/冻结后崩溃复用同一真实尝试，
FROZEN再次重读当前根/收据；BLOCKED保持原失败尝试、不重选号。
23项candidate_cli_dag_verified.log通过（97.913秒），包含完整验收包恢复。
测试工作流tmp.tOHvt75tw8/tmp.ZzGSs2TMma已flush结束；telemetry脚本缺失退出127。

candidate_cli_live_status.json正式入口success=true，四种候选库存均零。
candidate_cli_execution_live_audit.json真实只读PASS，251源码/127加载函数/
1831标准库与扩展，实际代码篡改拒绝、恢复一致；零账本写入、零激活/发布。
新批次全量回归仍需在后续原生生产者代码固定后执行，不提前记为全部完成。

## 2026-10-30 Sofascore 官网原文与排印别名适配

API 403 保持显式访问阻断，官网 SSR 身份原文通过专用 Chrome 合法读取。
Understat 32012 / Sofascore 16310993 的双源赛事身份及赛前采集冻结已真实入账；
原生英文身份独立登记，未将未核验的中文静态别名授予资格。
首发、统计、来源发布时间及四阶段模型准入条件仍未齐备，生产发布继续阻断。
原文格式、拒绝边界与复用入口见 [SOFASCORE_SOURCE_ADAPTER](SOFASCORE_SOURCE_ADAPTER.md)。

## 2026-10-30 澳客独立双源适配

新增 Understat＋澳客身份组合与逐响应 Chrome 采集入口，旧双源组合保持兼容。
实际供应商、球队页原文、查询 MatchID、精确 UTC 与备份闭包均重读核验；
特征去重及原生标签消费已解除 Sofascore 专用硬编码。
真实法甲赛程 30 场入账；首批详情页 HTTP 405 原文确认为阿里云安全拦截。
新增入口补齐既有移动端请求头后，新批次赛程、详情和两队球队页均为 200，
球队 ID、状态与精确 UTC 时间一致。该场澳客 `Lille OSC / RC Lens` 与
Understat `Lille / Lens` 的名称证据仍不满足精确绑定，未授予新正式身份。
已完赛澳客记录缺精确时间/90分钟口径继续阻断；模型及正式发布仍阻断。
边界及入口见 [OKOOO_SOURCE_ADAPTER](OKOOO_SOURCE_ADAPTER.md)。

名称补证续批：Lille OSC／LOSC Lille／Lille 已用 Wikidata Q19516 同实体原文
连接；RC Lens／朗斯／Lens 用澳客同球队 ID 与懂球帝原文绑定。
新本场七页主响应均200，身份与赛前冻结通过独立复读；名称实体仅授名称资格，
消费端重算连接证明并要求国家、足球类型、原名锚点、时间与完整引用闭包一致。
3,563个既有受保护文件未变。历史完整窗口、联赛分母、阵容/伤停/战术负荷、
四阶段模型验收与目标发布门仍缺；正式输出继续阻断。
完整证据见工作区 `lille_lens_name_binding_2026-10-30/`。
本批最终名称专项29项通过；隔离固定代码全量1,720项，
0失败/0错误/1跳过，源码结构及正式/兼容CLI/API模块入口均通过。

## 2026-10-30 原生数学包与公司变化页续修

`domain/native_inference.py` 为固定 `market_linear_residual_v1` 数学包增加
运行快照、登记制品、原生特征及市场证据的独立重算收据。
`EnhancedPredictor` 按已激活制品的算法进入该执行器，不再将此包交给旧融合链。
候选与在线重算共享原生数据验证；候选评估仍额外要求预注册队列及检查点。
当前受支持包的风险组件为 `internal_only`，且无比分联合分布；
即使数值重算通过，也不授予正式发布资格。旧观察收据不通过修改 scope 升级。

专用 Chrome 的 CDP 主文档响应新增原文字节、HTTP 状态、缓存来源及散列保存；
每个市场最多读取一个可见公开公司变化链接，在同一 tab 中恢复原页。
验证墙出现即结束该采集分支。多公司快照可选用其中完整证明的单公司链，
共识初终价单独保留；未核验公司和平均报价不能代替执行报价。
公开变化表的月日时分和相对时间逐行保留，不自动补年份、初盘完整性、
90分钟口径或水位制式。大小球页面没有公开变化链接时显式记录该缺项。

本节描述实现边界；最终回归和真实准入状态以工作区续修报告为准，
不得将隔离夹具的验收或激活记入真实生产库存。
