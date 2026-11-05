# Storage / Publication Structure Review

日期：2026-10-30。仓库根：`/Users/bytedance/trae_projects/europe_leagues`。

## 范围与方法

- 使用现有 `inventory.json` 的 `groups.storage` / `groups.publication` 及 `review_groups.md`，按完整文件审查，不按 diff 筛选、不重新生成全量清单。
- 对 storage/publication 分别执行 bits-code-guard `general-workflow.md` Step 3.1-3.4：完整源码与一层直接调用、七维检测、Python 无专项规则、按 `review-rule.md` 定级与置信度校验。
- 明确排除 `storage/run_dag.py` 及 app/API 文件（包括 publication 清单中的 `app/api_server.py`）；未读取这些源码。其他模块中的 import/call 名称只用于边界定位。
- 未执行业务 CLI、发布/回填/备份、数据库读取或全量测试；没有联网、外发、凭证明文读取、代码和业务账本写入。仅执行两个源码 AST 提取后的内存局部验证，文件 I/O 全部替换为 StringIO，不导入项目模块，不产出 pyc。
- 分组子审查只输出指定产物；不重跑父审查初始化/遥测/报告流水线，避免联网与覆盖主 agent 产物。

## 已确定缺陷

1. P1 / 10：`result_manager_reanalysis.py:1111-1119`。归档层已保护赛前/已结算版本，reanalysis 仍用原始 replay payload 更新 teams；archive 与 teams/描述统计形成不同预测版本。
2. P1 / 10：`result_manager_teams_io.py:369-376`。接受 reverse 队名匹配后仍按输入顺序写比分，反转主客进球及赛果。

完整字段见 `group_storage.jsonl`。本次 publication 组未保留独立缺陷，`group_publication.jsonl` 为空缺陷流。总共两条，无 P0。

## 结构观察

- SQLite `RevisionRepository` 是追加证据账本，`BEGIN IMMEDIATE`、WAL/FULL 和禁止 UPDATE/DELETE 触发器约束写入；JSON archive 是可变索引，两者职责并不相同。
- `_jsonio` 的进程/线程锁与 snapshot baseline 合并已经存在。归档主写入 `_archive_prediction` 还覆盖外层 read-modify-write 锁；不重复报告旧的 archive 全量覆盖丢更新问题。
- backup/restore 使用 SQLite online backup、临时库复检、独立 DELETE journal 和硬链接发布，不覆盖已有库；隔离 evidence archive 与正式 `verify_ledger` 的边界保留。candidate/native backup 复读证据闭包，只保全历史代码，不执行旧变换或授予上线资格。
- `TeamsMarkdownStore` 使用 `runtime.paths` 决定赛季/固定赛事路径；domain writeback 负责备注，ResultManager mixin 负责赛果。两条写路径和重算维护路径是本次最重要的跨模块契约。
- persistence 正常入口重新执行 publication gate；阻断对象不归档/MEMORY/登记。已完赛 MEMORY 不被正常重预测覆盖。正式资格为 0 是已知前提，未运行资格扫描、未将 legacy/POSTHOC 指标视为正式资格。
- publisher 冻结公共版本、维护 current/revocation，并持久化 delivery request/event；external_delivery 聚合发送前重读成员。失效/撤销/过期成员取消整份旧聚合，UNKNOWN/ACCEPTED 不自动重投；这些已修复行为不再报告。
- local_delivery 限定 workspace 与 64 位十六进制幂等键，用临时文件、fsync、硬链接及正文散列冲突校验交付。Webhook 接受仅记 ACCEPTED，不伪造 DELIVERED 收据。
- runtime/result_sync 使用 JSON snapshot 合并并保护 completed 状态；直接赛果匹配、赛程重键和最终派生刷新已检查。RAG 是可重建混合索引，检索侧已有 match_date 严格早于查询日的候选过滤。

## 架构欠账（不计入缺陷）

- 正式追加账本、legacy JSON 索引、teams、父目录 MEMORY 和 RAG 构成多存储提交链；没有统一投影 checkpoint/重建与补偿协议。当前锁与单文件原子性不能等同于跨介质事务。
- 文本事实源写入尚未统一到一个带版本校验的网关：TeamsMarkdownStore、domain/writeback、ResultManager teams/memory、世界杯 schedule writeback 各自读改写；建议收敛所有权、原子提交与恢复策略，不能仅依赖 scheduler 整轮锁。
- 路径构造 `runtime_file()` 含 mkdir，部分 read/load 会触发目录或锁文件创建；隔离只读查询、懒初始化和显式维护入口仍有价值。赛季回退应区分只读历史读取与事实写入目标。
- RAG 三份索引产物与 RatingStore 是独立可变衍生物，缺少共同 generation/源版本绑定；历史检索应进一步设计按 cutoff 的统计与 ELO 时点来源，不能把候选日期过滤等同于全流程时序证明。本次不据此断言当前正式发布链已放行。
- ResultManager 多 mixin 反复依赖 runtime/domain/storage，并存在宽异常捕获；局部职责虽已拆分，契约仍依赖共享 self 状态。建议先定义结果保存回执及投影状态，避免进一步扩大跨 mixin 隐式依赖。
- 用户文档显式允许 apply-reanalysis 更新展示/统计，新的归档保护又保留赛前版本；应明确“历史展示投影”和“赛前认证事实”两套版本的治理关系。缺陷 1 指向具体未消费写保护的执行路径，不把普通显式维护一概认定为 bug。

## 七维检测结论

| 维度 | 本组处理 |
| --- | --- |
| LOGIC | 主客方向、身份匹配、比分/OU 口径、返回路径、JSON 合并、版本读取；保留 reverse 比分缺陷。 |
| BUSINESS_SEMANTICS | 资格、冻结、已完赛保护、回执语义、聚合失效、隔离恢复；保留归档写保护与 teams 更新冲突。 |
| SECURITY | 只读查看路径限制、序列化、外发授权对象、公开投影和错误输出；未读取实际凭证。 |
| CONCURRENCY | SQLite 写事务、JSON 锁/baseline、outbox lease、硬链接、跨文件提交；未因缺少全局事务虚构必现缺陷。 |
| ROBUSTNESS | 损坏文件处理、失败回执、备份复检、引用闭包、客户端异常和资源释放。 |
| PERFORMANCE | 全库遍历、备份闭包缓存、RAG 建库与查询规模；未运行全库或以缺少实测推定 P0/P1。 |
| QUALITY | 重复 import、mixins、长函数、路径副作用归为欠账，不定级风格问题。 |

## 完整源码覆盖清单

Storage（清单内除明确排除项）：

`result_manager_teams_io.py`, `update_standings_from_teams_results.py`, `result_manager_report.py`, `result_manager.py`, `result_manager_parsing.py`, `result_manager_reanalysis.py`, `result_manager_identity.py`, `result_manager_ratings.py`, `result_manager_archive.py`, `runtime/result_sync.py`, `domain/world_cup_schedule_writeback.py`, `domain/production_feature_coverage.py`, `domain/schedule_coverage.py`, `domain/rag.py`, `runtime/rag_store.py`, `result_manager_common.py`, `storage/fixtures.py`, `storage/_jsonio.py`, `storage/migration.py`, `storage/teams_md.py`, `storage/accuracy.py`, `storage/archive.py`, `storage/ratings.py`, `storage/frozen_inputs.py`, `storage/candidate_backup.py`, `storage/postgres_revisions.py`, `storage/__init__.py`, `storage/revisions.py`, `storage/input_objects.py`, `storage/native_backup.py`, `storage/backup.py`, `storage/quarantined_evidence.py`, `result_manager_upset.py`, `result_manager_snapshot.py`, `result_manager_accuracy.py`, `result_manager_memory.py`, `domain/persistence.py`, `domain/writeback.py`。

Publication（清单内除明确排除项）：

`feishu_card_sender.py`, `send_feishu_prediction.py`, `feishu_image_sender.py`, `domain/reporting.py`, `domain/publisher.py`, `domain/external_delivery.py`, `feishu_prediction_layout.py`, `feishu_enhanced_cards.py`, `domain/local_delivery.py`, `daily_auto_predict.py`。

共享直接契约补读：`runtime/paths.py`, `domain/publication.py`；定向阅读 `test_result_manager.py`, `test_rag_store.py`, `test_v2_external_delivery.py`, `test_feishu_image_sender.py` 及当前 README/证据门文档相关段落。测试仅用于理解约定，没有执行。某些旧 reanalysis 测试预期展示覆盖，但未覆盖“已有 settled/prematch 写保护”的版本一致性分支。

## 验证记录

- 内存 reverse 源码验证：输入 Beta vs Alpha:2-0，保存行 Alpha 2-0 Beta；正确转换应为 Alpha 0-2 Beta。
- 内存重算控制流验证：真实 apply_reanalysis_predictions 方法与真实 update_teams_md_prediction_notes 函数；归档适配器按已有 settled 保护分支返回主胜/写保护，teams 最终仍变客胜，teams_updated=1。此验证证明调用控制流，不代表真实账本端到端运行。
- 源码行号以本次读取的工作树为准。未使用 diff、未重跑全量、未声称通过完整测试。
