# 维护与验证链

2026-12-03：`auto-sync-results`同步前核验并补登记遗漏的合格冻结，原预测和时间不改写。
默认目录统一到`get_default_paths`；本地旧解析器复用失败只留审计，不作为远端冷却。
结果事务追加独立`result.derivatives`事件，历史结果一次性幂等补事件；
准确率、MEMORY、RAG、review-learning、对子赔率及历史评分失败保留retry，
无到期比赛也恢复，完成后只确认本轮已观察的精确事件。独立事件不由归档导出确认。
即时评分在刷新后推进真实时钟；显式历史截止时间不变。
`revalidate_candidate_delivery.py --verify-frozen`按每份回执原包复验，
新适配器与旧适配器的合法特征差异不混为兼容失败。
验收和未具备真实证据的历史待办见[修复记录](../../remaining_issues_fix_20261203.md)。

2026-11-24：赛果撤销走 ResultManager → SotPersistenceFacade.revoke_result，
追加无比分 pending 版本与 CAS 校验后导出一致视图，不修改冻结预测。
RAG 构建和发布核验实际输入源指纹，连续变化三轮则拒绝发布。
旧 `scripts/sync_archive_actual_results.py` 在 sqlite_primary 模式拒绝 JSON 旁路，
CLI 返回非零；正式回填用 `app/cli.py auto-sync-results`。
范围及验证见 [流程修复报告](../../project_flow_bug_fixes_20261124.md)。

2026-11-16：`run_daily_review.sh` 保留主复盘退出码，主失败时停止依赖报表和通知；
可选步骤独立记日志。隔离验证支持 `--regression-timeout`（默认3600秒），
外层额外预留120秒供退出与清理。主源元数据追加修订、导出一致快照及精确事件
确认的实现和验证边界见[五项修复报告](../../repository_priority_fixes_20261116.md)。

2026-11-06。当前实现将采集状态、回填事务、滚动证据和回归退出分开记录。

| 环节 | 当前实现与边界 |
|---|---|
| 采集失败 | `_run_with_retries` 记录 `client_start` / `extract`、耗时、异常类型及关闭异常。启动失败纳入原有有限重试；访问验证仍停止重试。 |
| MEMORY回填 | `_update_memory_result_entries` 在锁外建立一次归档ID索引，在同一文本事务内读取、匹配、渲染和原子替换。仅 `updated` 计成功；缺文件/标记、读写失败、未匹配及冲突单独返回。批量保留原条目顺序，逐场回填的分组迁移顺序可能不同。 |
| 编排拆分 | `EnhancedPredictor.predict_match` 保留最外层 `isolated_run`；选定联赛路由和发布写回分别进入辅助阶段。市场脚本构造与浏览器执行分开，原解析表达式不变。 |
| 浏览器退出 | 仅新建独立session的自有进程组可被清理；先TERM、限时等待，再KILL并回收父进程。进程组信号被拒绝时记录 `signal_denied`，不冒称整个进程树已清理。 |
| 回归退出 | worker先保存测试结果、残留线程栈和multiprocessing子进程，再正常退出。父进程独立核对退出码、源码指纹和清理状态；超时单独失败，不使用 `os._exit` 掩盖资源问题。 |
| 文档检查 | 检查活动文档的本地链接、CLI示例选项、源码状态计数及旧冻结证据散列；文档刷新入口自动执行检查。 |
| 滚动证据 | 正式 `LIVE_FROZEN` 与内部 `CANDIDATE_FROZEN` 单独按联赛、版本、模型、检查点/分支逐日统计，同日不增加此前样本。14场和普通候选盘口收据不冒充正式验收。 |
| LLMWiki | 预测系统写入完成后只读编译；`build → lint → verify` 依次检查内容散列、链接、分母、时间隔离、同场去重、幂等和源只读。Wiki 失败不修改 SoT，也不得降级为陈旧知识查询。 |

从应用根执行：

```bash
../.venv/bin/python3 -B scripts/check_source_layout.py --update
../.venv/bin/python3 -B scripts/check_project_consistency.py --update-state --output ../project_consistency_current.json
../.venv/bin/python3 -B scripts/run_regression.py --output ../regression_current.json
../.venv/bin/python3 -B scripts/check_project_consistency.py --update-state --regression-report ../regression_current.json
../.venv/bin/python3 -B scripts/build_live_validation_report.py --output ../live_validation_current.json

# 盘口知识库（先等正式源稳定）
../.venv/bin/python3 -B ../football_llmwiki/tools/wiki.py build
../.venv/bin/python3 -B ../football_llmwiki/tools/wiki.py lint
../.venv/bin/python3 -B ../football_llmwiki/tools/verify.py
```

`--update-state` 只更新当前维护元数据，保留投递和旧测试自身的时间；附加回归报告时，
必须是源码指纹与当前文件一致、完整测试通过且正常退出的报告。生成报表不写预测、
模型资格或历史冻结记录。
Wiki 的完整职责、更新触发、P0-P3 缺陷分级与验收门见
[KNOWLEDGE_MANAGEMENT](KNOWLEDGE_MANAGEMENT.md)。它不是 `refresh-repo-docs` 或
`rag-rebuild` 的替代品。

2026-11-06本地台账包含14份14场试运行决策及16份联赛盘口推理收据，
正式滚动验收可评估已结算样本为0。当前阶段完善监测链，不声称预测准确率提升。
原始计数与排除原因见工作区 `live_rolling_validation_20261106.json`。

回归定位时先区分测试尚在运行、测试失败和测试结束后的退出阻塞。对后者使用线程栈及
自有子进程证据定位；不得只依据终止runner后的退出码，也不得清理用户浏览器。
大函数拆分时先保留装饰器和上下文拥有者，再核对辅助阶段调用顺序及异常退出。
