# 源码结构续作与独立交付验收

日期：2026-10-30。承接源码归属整理；当前工作区包含既有未提交和未跟踪源码。
后续后验仲裁、比分重排及跨层依赖的实施结果见
[后验与比分拆分报告](posterior_score_repair_2026-10-30.md)；下文数字为本批历史快照。
本轮不提交、不启动真实采集、不授予生产资格。
本批结构修改及独立环境验收已完成：全量 **1,672 项、0 失败、0 错误、1 跳过**。

## 已实施

| 项目 | 实际结果 |
|---|---|
| 研究实现物理迁移 | 7 份实现进入 `europe_leagues/scripts/research/`；根路径保留 8 行兼容入口 |
| 导入兼容 | 旧路径与新路径指向同一个模块对象，保留私有符号与 monkeypatch 共享；应用数据根保持原位置 |
| 显式推理阶段 | 球队情报、进球基线、模型融合分别消费具名阶段对象；不增加 mixin 或修改模型数学 |
| 基础存储依赖 | `runtime/evidence_clock.py` 提供北京时间解析；fixtures、RunDAG、input_objects 不再为时钟导入预测规则 |
| 执行根 | 新推理阶段进入现有全树原文包，实际加载代码吻合；候选签名显式绑定共享时钟与导入别名 |
| 核心环境 | 新增工作区 `requirements-core.lock.txt`，固定 10 个核心包及传递依赖；全新 venv 安装成功 |
| 独立交付审计 | `scripts/audit_source_checkout.py` 在临时源码根核对结构、CLI、兼容 CLI、API 帮助与全量 unittest |
| 测试隔离修复 | 两份测试解除真实仓库路径依赖；CSV 导入只写临时根，不再备份并覆盖真实日本队名单 |
| 支持文件 | persona、四份角色文档、工作区 registry、依赖及五份技能引用逐项核对 |

当前源码共 **456 个 Python 文件**，其中测试 119、非测试 337；
正式 CLI 25 项、登记常用入口 13 个、迁移兼容入口 7 个。
根目录仍有 77 个非测试文件，其中 7 个已是兼容薄壳，保留旧调用路径是迁移契约的一部分。
`InferencePipelineService.run` 从 **2,213 行缩到 1,994 行**；
这完成了前三个阶段边界，不代表整个超长函数或十个 mixin 已全部拆除。

迁移清单：

- `backtest_overall.py`
- `backtest_score_ab.py`
- `backtest_wc2022.py`
- `bundesliga_ev_backtest.py`
- `bundesliga_upset_gate_ab.py`
- `diag_score_attribution.py`
- `okooo_reliability_test.py`

阶段对象包括 `MatchStageInputs`、`TeamPreparation`、`GoalBaseline`、`FusionFeatureInputs`。
dataclass 固定字段绑定；其中字典仍保留旧 context 更新语义，不当作不可变原生证据。
三盘门、同日截止、归档保护、风险与生产资格判定继续走原边界。
历史研究脚本的迁移不认证其数据口径，也不自动执行任何历史抓取或批量预测。

## 验证证据

- 原有完整推理夹具 6 次改前/改后调用均相同，包含融合入参、概率、比分与风险诊断。
- 扩展至五大联赛及世界杯、四种让球形态：**24/24 组完整推理差分一致**。
  这些是隔离夹具行为验证，不是新赛季真实赛果收益回测。
- 实际加载的 `prepare_teams`、`generate_goal_baseline`、`fuse_models` 与源码字节码一致；
  无加载缺口、无运行中文件漂移，共享时钟进入候选提供者/消费者签名。
- 7 条模块兼容检查全部通过，应用根路径和 monkeypatch 共享保持一致。
- 候选、时钟、DAG 生命周期、运行集成、赛前证据及发布专项 **82 项通过**。
- 测试路径修复专项 **29 项通过**，两份测试编译通过。
- 核心版本锁在不共享 site-packages 的新 venv 中安装成功，首次安装 9.591 秒。
- 源码归属与索引检查通过，本机三个 launchd 目标保持原正式路线。

首次独立全量验证运行 1,663 项，3 失败、144 错误、1 跳过。
143 个错误来自遗漏 `agents/football_actuary_persona.md`；两项赛果叠加断言也受角色文档缺失影响。
另一个错误依赖未复制的历史原始快照；CSV 失败来自硬编码真实仓库路径。
这些是交付与测试隔离缺口，不是新模型概率回归：
现已补齐支持清单、显式固定 SHA256 的一份历史盘口夹具，并修复真实路径依赖。
该夹具只用于原始让球符号冲突回归，不作为最新盘口或生产准入证据。

最终全新核心环境、独立源码入口与全量回归全部通过：
**1,672 项、0 失败、0 错误、1 跳过**。完整发现与运行计时 295.519 秒，
审计回归子进程耗时 295.840 秒；解释器安装 8.468 秒。
结构、正式 CLI、兼容 CLI 和 API 帮助入口均成功。
见 [最终审计](source_stage_verified_2026-10-30/verification.json)与
[完整回归日志](source_stage_verified_2026-10-30/regression.log)。
验收临时源码根与独立 venv 已自动删除。

第二轮独立全量已跑完 1,672 项，3 失败、0 错误、1 跳过：
两项队力测试及一项法甲资产目录测试需要球员静态资产副本。
已恢复其隔离复制，CSV 写入仍只落专属临时根；最终全量复核使用第三份独立源码副本。
恢复复制后，全新核心环境中的球员资产、队力与 CSV 隔离专项 **9 项全部通过**。

受保护数据按 P1 修复前指纹监测 **3,793 个文件**：13:00 调度前全部不变；
最终 **3,787 个不变、6 个后台更新、0 缺失**。
六处为三份历史赛程、准确率摘要、赛果同步注册表和复盘学习摘要，
更新时间与既有 `com.europeleagues.review` 的 13:00:05–13:02:30 批次一致；
批次记录同一组世界杯、法甲、西甲历史比赛，实际赛果更新数为 0。
真实赛果、归档与 MEMORY 指纹未变；后台更新未回退。
明确排除此前已经清理的两份运行缓存；活动 SQLite 物理文件不纳入静态指纹不变声明。
定时准确率卡因已有澳客人工验证阻断而失败，未回退旧准确率：
日志显示 97 场完整、1 场验证阻断、295 场待抓。本轮结构验收不消除该访问阻断。

证据文件：

- [改前改后调用](source_stage_differential_2026-10-30.json)
- [六联赛 24 组差分](source_stage_six_leagues_2026-10-30.json)
- [加载代码与执行根](source_stage_execution_root_2026-10-30.json)
- [迁移兼容](source_stage_compatibility_2026-10-30.json)
- [本轮源码变更范围](source_stage_source_scope_2026-10-30.json)
- [首次独立安装](source_stage_install_2026-10-30.json)
- [首次全量失败摘要](source_stage_regression_2026-10-30.json)与[原始回归日志](source_stage_regression_2026-10-30.log)
- [第二轮独立全量](source_stage_final_2026-10-30/verification.json)
- [球员资产与隔离复验](source_stage_asset_regression_2026-10-30.json)
- [受保护数据复核](source_stage_data_verification_2026-10-30.json)
- [13:00 后台复盘批次证据](source_stage_scheduler_overlap_2026-10-30.log)
- [结构拒绝探针](source_stage_structure_rejections_2026-10-30.json)
- [最终源码与三个调度路线核对](source_stage_structure_final_2026-10-30.json)
- [文档链接核对](source_stage_links_2026-10-30.json)
- [运行缓存与临时副本清理](source_stage_cleanup_2026-10-30.json)
- [最终证据指纹索引](source_stage_evidence_index_2026-10-30.json)

测试修复采用 `bits-unit-test-gen` 的 Python / fix_only / lite 流程，未生成额外测试或修改断言预期。
其结果与汇总已核对并完成工具归集，原始结果保留在
`/var/folders/5c/z8kst8lj3bd22nhm6793dcqr0000gn/T/tmp.XPeFmrNyYL`。
最终源码职责和可重复命令见
[SOURCE_LAYOUT](europe_leagues/docs/SOURCE_LAYOUT.md)。

临时原始源码副本及首轮独立 venv 已删除；保留原文差分结果、最终源码 SHA256、
失败原因与回归日志供复查。前次清理 64 个 `.pyc`、6 个缓存目录；
13:00 后台任务结束后另清理 81 个 `.pyc`、8 个缓存目录。
单测流程的两份编译文件也已删除，流程 JSON 保留。
未开启 `OKOOO_BROWSER_E2E` 的真实浏览器烟雾测试不在离线回归验收内。

## 剩余范围

1. 推理后验仲裁、市场校准与比分重排继续渐进拆分；十个 mixin 和跨阶段共享服务尚未全部消除。
2. `domain/external_delivery.py` 与 `domain/review_learning.py` 对两份报表脚本的直接导入尚未收口。
   存储的原生/候选备份仍需要领域资格验证，这类真实语义依赖没有被机械移除。
3. 其余维护、球员与历史采集脚本仍按原职责和兼容路径交付，没有统一大迁移。
4. 这次复制验收覆盖当前工作区源码，包含未跟踪模块；Git 暂存、提交与干净检出复现未执行。
5. 合格双源身份、原生特征覆盖、完整生产消费和四阶段训练谱系仍须真实证据验收；
   已有 Sofascore 403 与 0 合格覆盖的审计结论未由本轮重新联网替换。

生产准入保持阻断。结构、代码与环境验证通过不能替代真实特征覆盖、
整日 expanding walk-forward、不可变 champion 和联合分布验收。
