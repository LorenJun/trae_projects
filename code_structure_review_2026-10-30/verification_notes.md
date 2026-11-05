# Verification Group Review

日期：2026-10-30。返回主 agent 的分组产物，不是全仓最终报告。

## 范围与方法

- 输入：同目录 inventory.json 的 groups.verification（169条）及 review_groups.md 的 Group 3；沿测试隔离、脚本和运行边界做风险定向审查。
- 逻辑项目根：/Users/bytedance/trae_projects/europe_leagues；Git路径基准：/Users/bytedance/trae_projects，因此 JSON file 保留 europe_leagues/ 前缀。
- 按 bits-code-guard references/general-workflow.md Step 3.1-3.4执行：当前完整相关函数/文件与直接调用、七维检查、Python无专项、类型分层与定级自检。读取了 review-dimensions.md、review-rule.md。
- 本轮是已分组的 Step3 子任务；不重新初始化/覆盖主 agent 会话、分组或聚合报告。不调用联网遥测、start/finish或联网工具。
- 对组内 test_*.py、scripts/*.py 做路径/写入/账本/构造器定向检索，深读下列当前源码与相关完整函数。不是169个文件逐行全覆盖，未深读部分不能声称无缺陷。
- 完整文件深读：runtime/paths.py、storage/revisions.py、test_native_fixture_helpers.py、test_v2_contracts.py、test_v2_lifecycle.py、test_v2_runtime_integration.py、test_publication_boundary.py、test_predict_match_e2e.py、test_frozen_inputs.py、test_input_objects.py、test_inference_consumption.py、test_native_source_facts.py、test_native_source_backup.py、test_audit_model_optimization.py、test_daily_auto_predict.py、test_refresh_repo_docs.py、test_build_league_daily_html.py。
- 完整脚本深读：scripts/audit_ledger_recovery.py、audit_candidate_execution.py、audit_source_producers.py、audit_inference_consumption.py、audit_postgres_adapter.py、refresh_repo_docs.py、clean_memory_duplicates.py、backfill_memory_scores.py、backfill_memory_md_scores.py。
- 大文件按完整相关函数深读：test_result_manager.py 的两类 setUp/tearDown 和记忆测试；test_cli_persistence.py 的 setUp 和预测装配测试；domain/evidence_records.freeze_run_inputs、domain/persistence.format_memory_prediction_entry、daily_auto_predict.run_prediction/run_nightly/_ensure_logging、scripts/replay_latest_accuracy.worker 的隔离与正式CLI调用部分；app/cli.py 的入口依赖、采集/整期路由。
- 工程边界参考：AGENTS.md、scripts/README.md、prediction_system.py、三份 run_*.sh、setup_cron.sh、父目录 requirements.txt，以及限定路径 git status/ls-files。没有读取 feishu_credentials.sh、真实凭证、stock_digest、工具 node_modules。

## 确定缺陷

group_verification.jsonl 两条，均 P1、置信度10：

1. test_result_manager.py:90-91：公共临时父目录 MEMORY 导致跨进程夹具覆盖。相同根因1089-1092行合并，不重复报。
2. scripts/backfill_memory_md_scores.py:58-71：上一场末尾 MatchID 流入无 ID 下一场，--apply 误写比分。

第二条执行证据：通过标准库 AST 仅提取当前完整 process 函数，FakePath 的 read_text/write_text 均为内存替身，archive只有123对应1-0/2-0；输出：

```text
[L5 MatchID 123] 0-0 > 1-1 -> 1-0 > 2-0
in_memory_only: True cross_entry_wrong_replacement: True
```

首次探针因替身缺 suffix 属性失败；补齐后通过。没有执行脚本真实入口，没有任何实际 MEMORY/账本写入。第一条为源码可确定的路径与并发时序，没有真实并行运行测试。

## 七维结论

- LOGIC：确认回填跨条目身份错误。
- BUSINESS_SEMANTICS：无ID必须跳过的声明被破坏；与上条同根因合并。
- SECURITY：未读取凭证；无新增确认的安全缺陷。脚本读写范围仍需显式管理。
- CONCURRENCY：确认临时父目录 MEMORY 共享，影响测试可靠性，按测试规则定P1。
- ROBUSTNESS：已检查临时库创建/清理、快照释放、备份拒绝覆盖及真实读取路径；没有额外确定项。
- PERFORMANCE：未做负载测试，无独立确认项。
- QUALITY：只记录下述结构欠账，不输出风格类缺陷。

## 结构欠账

- 依赖与复现：europe_leagues 无独立 pyproject/setup/requirements；AGENTS明确使用父目录共享 .venv。父目录 requirements.txt 仅 requests/playwright/websocket-client，均未固定版本；audit_postgres_adapter.py 还需要 psycopg 和外置 PostgreSQL二进制。未核对实际安装版本，不声称当前环境缺包；需要建立项目范围的依赖、Python与可选审计依赖清单。
- 发布边界：限定git status确认 app/api.py、storage/revisions.py、domain/publication.py、domain/inference_consumption.py、runtime/latest_accuracy.py及大量 scripts 等为未跟踪文件；已跟踪app/cli.py/domain/predictor.py依赖这些新模块。工作树运行成功不证明只发布已跟踪变更的包可运行。尚未构造干净checkout；作为发布集合完整性欠账，不另占缺陷额度。
- CLI发现：prediction_system.py当前仅转发 build_parser/main；真实命令面在app/cli.py，test_cli_persistence验证FORMAL_COMMANDS与parser。app/cli.py:21-27主动加入父目录并导入父目录agent_runtime_registry.py，该文件已跟踪，但只搬运europe_leagues目录并非独立部署包。
- 根脚本边界：AGENTS要求新脚本放scripts，但仍有根测试、业务脚本和run_*.sh入口。三份wrapper依赖$HOME/trae_projects布局及共享解释器；setup_cron.sh仍写死/Users/lin且用Python式三引号，不属于当前正式launchd入口。未执行任何wrapper或crontab，不将遗留入口问题混同为当前生产故障。
- 脚本作用域不统一：clean_memory_duplicates的base-dir默认指workspace父目录，而其他脚本base-dir多指europe_leagues；backfill脚本常直接绑定文件所在仓库ROOT。默认dry-run/--apply等控制不统一，需要维护只读/写账本/改SoT/联网/交付矩阵。audit_source_producers明确真实采集并写观察账本；不能仅因名称audit认定只读。
- refresh_repo_docs.py默认quick不等于不写文件：会重建文档并可写父目录技能文件；测试只覆盖Markdown段落替换，不覆盖完整子进程流程。其用途已注明repo维护，不认定违反业务写入约定。
- 账本隔离正例：RevisionRepository构造只保存路径，查询mode=ro且缺库返回空；原生测试helper从已传入repository派生base_dir，读取到的直接调用方使用临时库。test_v2_runtime_integration的调度测试显式patch scheduler.BASE_DIR，未发现该路径意外生产账本写。
- 冻结输入的父目录依赖：test_frozen_inputs把临时目录自身作为root，freeze_run_inputs会读公共父目录MEMORY；结合第一条会吸入遗留测试输入，但未证明现有断言必然失效，不另报。replay_latest_accuracy.worker已使用temp/europe_leagues隔离整workspace，是可复用正例。
- 资格mock边界：CLI装配/排版/存储投影测试有显式gate/mock，专用publication/manifest/evidence测试存在真实文件、窗口、拒绝和撤销验证；没有据此直接认定“全测试绕过资格”。

## 验证限制

- 没有重跑全量测试，没有联网，没有修改业务源码、调度配置或事实源；仅输出指定两份产物。
- 历史固定批次1662测试/0fail/1skip仅为用户提供的上轮信息，不是本轮结果，也不证明当前整个工作树通过。
- 本轮实际执行仅静态读取/搜索/Git查询和上述纯内存探针；不报告本轮测试总通过数。
- 已核对test_predict_match_e2e.py当前使用TemporaryDirectory及临时base_dir；不重复报告用户说明已修复的两处真实base_dir E2E。
