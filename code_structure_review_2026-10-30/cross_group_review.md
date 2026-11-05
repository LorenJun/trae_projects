# 跨组复核

日期：2026-10-30。REPO_ROOT：`/Users/bytedance/trae_projects`。本产物是父评审的 Step4 跨组意见，不重启完整评审，也不替代最终汇总。

## 范围与规则

- 已读取 `review_groups.md` 和全部 8 个现有 `group_*.jsonl`，包括已就绪的 storage；合计 8 条原有候选，空分组流按无候选处理。
- 按 [general-workflow.md Step4 跨组校验](file:///Users/bytedance/trae_projects/.trae/skills/bits-code-guard/references/general-workflow.md#L159-L178)，定点检查共享返回值、接口实现及直接调用方，不重新审查全模块或所有测试。
- 使用 [review-dimensions.md 七维与误报规避](file:///Users/bytedance/trae_projects/.trae/skills/bits-code-guard/references/review-dimensions.md#L18-L153) 及 [review-rule.md 类型分层、定级自检、置信度与外部契约降信](file:///Users/bytedance/trae_projects/.trae/skills/bits-code-guard/references/review-rule.md#L14-L126)。Python 无本技能的语言专项。
- `review_files.md` 为 `scope: full_file`；本轮校验当前源侧位置，不要求候选位于 diff。未声称签名相对历史版本发生了变更，仅判断当前提供方与消费方是否一致。
- 只静态读取、定向搜索和 JSON 解析；未执行测试、探针、项目导入、浏览器、联网、业务 CLI 或真实账本读取/写入。原组内存探针只作为已有证据引用，未复跑。未运行可能联网或覆盖父会话的初始化/遥测/收尾。
- 仅新增本报告和 `cross_group.jsonl`；不改原组文件、`comments.jsonl` 或 `final_comments.json`。

## 最终五项意见

同意父 agent 最新指定的五项，均为具体条件触发的 P1；保留组内置信度 10，表示代码路径可确定，不表示发生过真实线上事件。无 P0。

| 项目 | 归一后的当前源侧位置 | 跨组判断 |
| --- | --- | --- |
| reverse 比分 | `europe_leagues/result_manager_teams_io.py:369-376` | 保留：公开调用方没有按被选行方向换分或拒绝 reverse。 |
| 严格身份在线分支 | `europe_leagues/okooo_save_snapshot.py:3885-3894` | 保留，但结论只能是采集身份误标，不能称发布绕过。 |
| reanalysis 版本分裂 | `europe_leagues/result_manager_reanalysis.py:1111-1119` | 保留：上层未覆盖默认参数，也未消费归档保护结果。 |
| CDP 生命周期 | `europe_leagues/okooo_save_snapshot.py:1754-1763` | 保留：已存在的局部锁不构成共享 Chrome 生命周期保护。 |
| API 120 秒租约 | `europe_leagues/app/api.py:110-117` | 保留：scheduler 有加长租约，API 没有同步保护或续租。 |

### 1. reverse：上层没有排除被选行反向

`save_result():491-533` 是支持球队名的公开入口，502-509 原样传入双方及比分；所选赛程行的 `orientation` 不返回给调用方，也不在写入前消费。`force=False` 仅保护已有比分行，不能保护未完赛反向行。531 的派生刷新发生在写入之后。

直接入口 `app/cli.py:1187-1197` 原样转发 identifier/比分，没有方向校验。`runtime/result_sync.py:1115-1126` 按 registry 双方调用该入口，来源匹配不等于对被保存函数最终选中的 teams 行做方向核验；`refresh_derivatives=False` 也不是写入保护。不能据此声称自动同步所有输入都反向，但公开的 `Beta vs Alpha, 2-0` 对唯一未完赛 `Alpha vs Beta` 行的具体路径未被上层排除。

修复意见：拒绝未证明的反向身份，或明确支持 reverse 并在生成比分/胜者/返回比分前一致换分。归类为逻辑错误，不是理论防御缺失。

### 2. 身份：live 不独立重验，fixture 会独立核验

`_find_match_id():3885-3894` 在严格分支前直接返回在线候选；在线搜索 `734-775` 没有日期/时间参数，来源为 `online_match_finder`。`main():4925-4931` 回填请求日期、主客并按 CLI 标志生成 `identity_verified=True` 和 `independent_schedule`。

`okooo_live_snapshot.py:229-244` 仅比较回填的双方/日期，`443-444` 原样透传身份声明；`domain/live.py:230-283,320-323,521-543` 没有额外来源证明核验。existing MatchID 冲突检查只覆盖已有 ID 不一致的部分情况。`domain/evidence_records.py:44-50` 对 market evidence 的 verified 判定也消费该布尔值，不重新校验源赛事身份。

但正式 workflow `enhanced_prediction_workflow.py:1166-1168,1197-1200` 另外调用 `FixtureRepository.prediction_identity()`；`storage/fixtures.py:93-105` 独立比较账本映射的联赛、主客、完整 kickoff 和状态。其映射写入另要求 `fixture_evidence`（`fixtures.py:14-35`），不是由 snapshot 布尔值生成。结果在 workflow `1562-1564` 注入 `fixture_identity_gate`，发布终审 `domain/publication.py:55-57` 消费失败结果，还有其他资格门。

所以保留“采集身份误标/可能错场采集”，禁止使用“已绕过发布”“上游身份布尔值足以授予正式资格”等表述；采集赛事身份不是账号认证/授权，不应据安全类定级规则升为 P0。

修复意见：在线搜索只产出候选，严格模式的身份状态和来源必须由独立核验结果生成。

### 3. reanalysis：归档保护与 teams 写入契约冲突

`app/cli.py:1389-1401` 转发 apply 参数，未传 `update_completed`，故使用 `result_manager_reanalysis.py:887` 的 `True`。`dry_run` 只有显式启用时才阻断写入（`1010-1012`），不是正常 apply 的保护。

归档分支 `result_manager_archive.py:760-781` 在 settled 或不合格的新版本遇到已有 prematch 时设置 `prediction_write_protected` 并恢复旧值；不应写成“任何重算遇到 prematch 都必然被保护”，其中 `verified_prematch` 有独立分支。已 settled 的具体触发路径没有此歧义。

重算 `1111-1119` 未检查归档层对 `archive_entry` 的原地保护标志，仍传另一对象 `prediction_payload` 写 teams；`domain/writeback.py:384-390` 在 `update_completed=True` 时明确允许覆盖已完赛备注。正常预测发布门不是这个显式维护入口的保护，不能把维护授权本身当缺陷，也不能用它消除已执行归档保护后的版本冲突。

修复意见：消费归档实际保护结果，受保护时跳过 teams 正式方向更新；必要的 replay 展示另建明确投影。

### 4. CDP：锁和 target 隔离不保护整个进程

`_ensure_local_chrome():1705-1712` 允许复用已存在合法端口，`1755-1763` 由启动进程注册无条件 kill。`LocalChromeSession.close():1648-1661` 只关自身 target；随机 session token 和 `keep_schedule_session_alive` 也不跟踪其他进程借用。

直接调用方包含 snapshot main、daily schedule、SFC 及 `runtime/result_sync.py:844-850`。`okooo_live_snapshot.refresh_snapshot():578-579` 每次用独立子进程采集，且不分配独占端口；schedule adapter `collectors/okooo_schedule.py:21-30` 固定 9222。

已有 `daily_auto_predict.scheduler_run_lock():191-227` 和 main `1106-1112` 可串行 scheduler 自己的 nightly/prematch；`PredictionAPI.predict_lock` 只串行同一 API 实例的预测。独立 CLI/采集脚本不获取同一锁，API 与 scheduler 也没有共享 CDP 锁。故 A 启动、B 借用、A 正常退出杀 Chrome 的时序仍成立；不能泛称“调用方毫无锁”。

修复意见：进程独占端口/实例，或独立管理进程持有共享 Chrome 并跟踪借用生命周期。不得把临时 profile 唯一性等同于端口和进程独占。

### 5. API：加长租约只在 scheduler，尚无续租

API `107` 定义首次请求最多 6 分钟，`117` 使用默认 `lease_seconds=120,max_attempts=2`。`RunDAG.execute():69-84` 允许租约过期后接管，调用 `90` 只把幂等键传给 wrapper；API `112-115` 将其用于结果入账，没有传给真实 predictor，也没有排队后的期限/所有权复检。`app/api_server.py:25-30` 的真实适配器调用 `persist=True`，不会从该 wrapper 获取 DAG token。

API 锁串行预测但不取消已接管请求：A 超过 120 秒仍执行，B 同键在到期后接管并等待锁，随后仍可再次执行 predictor。DAG `107-112` 的 token 条件更新仅拒绝旧执行者回写节点状态，不能撤销已经执行的预测。结果入账幂等和现有发布门也不是预测执行锁。本轮只确认重复执行路径，不确认重复发布、外发或真实账本受损。

scheduler `daily_auto_predict.py:538-540` 已显式长 lease、`max_attempts=1`，默认 360 秒超时/1 次重试时 lease 为 750 秒，覆盖默认 728 秒的两次超时加退避；整轮还有上述 flock。RunDAG 当前没有 heartbeat/renew 接口，只有一次写 lease 及事后 token 检查；这些调用方保护不能移植解释为 API 已受保护。可配置 backoff 没有被公式完整纳入，但本轮不新增 scheduler 缺陷。

修复意见：统一 API 任务期限和 lease，排队后复检期限/所有权；长任务续租须结合执行者隔离，防止旧执行者继续副作用。

## 分组证据与新增候选

- `group_storage.jsonl` 的两个 `file` 仍相对应用目录。父 agent 聚合前应分别归一为 `europe_leagues/result_manager_reanalysis.py`、`europe_leagues/result_manager_teams_io.py`；行号不变。本轮未改原文件，避免覆写分组证据。
- DAG 退避、公共 TMP MEMORY、MEMORY 回填均只保留原分组证据，不进入最新指定的最终五项。MEMORY 路径问题不是 runtime paths 不一致：`runtime/paths.py:50-52,70-72` 明确指向 `base_dir.parent/MEMORY.md`；测试 `73-74,90-91,1089-1092` 的 workspace 布局错误使该一致路径逃出临时子目录。应使用 `temp/europe_leagues` 作为 base_dir 并清理整个 temp workspace。
- 冻结 MEMORY 的准确引用为 `domain/evidence_records.py:151-161`；`153` 是敏感文件过滤，不是追加父目录 MEMORY 的位置。reanalysis 默认 `update_completed` 当前为 `887`。
- 新增一个确定的共享返回值契约候选，已单独写 `cross_group.jsonl`：daily schedule `162-163` 与 SFC `142-143` 忽略 `_ensure_local_chrome()` 返回的实际 port。提供方 `1717,1763` 支持相邻端口漂移，`LocalChromeSession` `1443-1444,1456-1462` 持续使用传入的旧端口。原端口被非 CDP 服务占用而相邻端口启动成功时，两个调用方仍请求旧服务，采集失败。snapshot main 与 result_sync 正确消费返回 port，说明消费合同确有不一致。此候选与 atexit 生命周期根因不同，但不自动替换或扩充父 agent 指定最终五项。
- 分组文档中的 `domain/types` / `domain/evidence_contracts` 不是当前存在的实际共享模块，不能作为导入故障；实际共享契约按 `runtime/paths.py`、`storage/fixtures.py`、`storage/run_dag.py`、`domain/evidence_records.py` 及返回 dict 核对。未发现另外的确定参数数量/类型不匹配。

## 七维处置

| 维度 | 本轮结论 |
| --- | --- |
| 逻辑 | reverse 不换分；新增 resolved-port 返回值消费不一致。 |
| 业务语义 | 身份声明来源不实；归档保护与 teams 投影不一致。 |
| 安全 | 未读取凭证；未确认认证/授权绕过，不把赛事身份误标升级为安全 P0。 |
| 并发 | CDP 生命周期与 API lease 触发路径成立；明确保留调用方已有局部保护。 |
| 健壮性 | 对照清理、期限、token、路径和错误返回；不重复计数相同根因。 |
| 性能 | 无本轮证据支持的独立性能缺陷，未做负载验证。 |
| 质量 | 缺失抽象、文档共享模块名称及长脚本仅记录，不按风格输出缺陷。 |

原候选行号已与当前对应源码核对；storage 路径前缀归一后可进入父评审汇总。没有复跑已有内存探针或五项端到端验证，不能声称本轮测试通过。
