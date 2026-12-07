# 历史证据封存目录

本目录保存工程三角色 2026-11-25 初版设计及其项目内运行器时期的原始证据。
2026-11-26 运行器移除后，这些文件**只作为历史记录**，其中的测试数量、源码指纹、
命令与结论只对当时源码快照有效，不得作为当前源码已通过验收的依据。
现行生效规范在 [../README.md](../README.md)。

## 封存清单

| 文件 | 内容 | 历史口径 |
|---|---|---|
| [engineering_agents_design_20261125.md](engineering_agents_design_20261125.md) | 初版总设计（三角色、四门禁、快照与验收谓词）；链接已按迁移位置重写，第 9 节已加去运行器说明 | 设计文档，非当前运行口径 |
| [design_validation.json](design_validation.json) | 初版 35 项设计形状/链接/反例校验记录，原样封存不改写 | `scope=design_artifacts_only`，未运行业务测试 |
| [engineering_agents_integration_20261125.md](engineering_agents_integration_20261125.md) | 首次外部 CLI 方案接入报告（该方案后按用户“不需要Claude”移除） | 沙箱全量 2414 项；指纹 `55666945…`（1182 文件） |
| [engineering_agents_qa_20261125.json](engineering_agents_qa_20261125.json) | 首次方案沙箱 QA 回执 | 离线范围 |
| [engineering_agents_regression_20261125.json](engineering_agents_regression_20261125.json) | 首次方案隔离全量回归 | 2414 项、0 失败、1 可选在线跳过 |
| [engineering_agents_verification_20261125.json](engineering_agents_verification_20261125.json) | 首次方案入口帮助与隔离副本清理核验 | 含工程模块帮助探针（随运行器移除） |
| [engineering_agents_consistency_20261125.json](engineering_agents_consistency_20261125.json) | 首次方案文档一致性检查 | PASS，76 文档 |
| [engineering_agents_host_20261125.md](engineering_agents_host_20261125.md) | 宿主模式接入报告（外部模型 CLI 移除后） | 沙箱全量 2422 项；指纹 `22730a54…`（1182 文件） |
| [engineering_agents_host_qa_20261125.json](engineering_agents_host_qa_20261125.json) | 宿主模式沙箱 QA 回执 | 离线范围 |
| [engineering_agents_host_regression_20261125.json](engineering_agents_host_regression_20261125.json) | 宿主模式隔离全量回归 | 2422 项、0 失败、1 可选在线跳过、655.14 秒 |
| [engineering_agents_host_verification_20261125.json](engineering_agents_host_verification_20261125.json) | 宿主模式入口与清理核验 | 含工程模块帮助探针（随运行器移除） |
| [engineering_agents_host_consistency_20261125.json](engineering_agents_host_consistency_20261125.json) | 宿主模式文档一致性检查 | PASS，76 文档 |

## 封存规则

1. JSON 证据为机器生成原件，除迁移造成的存放位置变化外不修改内容、不补造字段。
2. Markdown 报告仅修正因目录迁移而失效的相对链接，并在文首或句中显式标注历史身份。
3. 历史指纹覆盖 1182 个源码/配置文件，与当前受管源码计数（以
   [../../docs/project_state_current.json](../../docs/project_state_current.json) 为准）范围和数值均不同，禁止直接对比宣称通过。
4. 报告引用的 `/private/tmp/engineering-*` 原始日志目录为当时临时证据，任务结束后已按清理规则删除，
   无法重新核验散列；这是历史证据的已知边界。
