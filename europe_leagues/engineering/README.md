# 工程三角色协作规范（开发 / 测试 / 审查）

本目录是足球预测项目**自带的工程协作规范**，不是可执行程序。TRAE（或任何兼容的 AI 编程宿主）
在本仓库内承担工程任务时，直接按本目录的角色提示词、协作契约、测试目录与验收规则组织协作。

## 1. 核心边界：只有规范，没有项目内运行器

- 项目内**不存在**也不允许新增用于派发 AI 角色的 Python 运行器；不得在业务代码中 `spawn`
  本机 `traex`/其他模型 CLI，不得要求模型登录或调用外部模型进程。
- 三角色由宿主在**独立上下文/会话**中按 [roles/](roles/) 提示词实际扮演；同一模型可以分饰三角，
  但开发者自评不得复用为 QA 或审查证据。
- 任务状态、revision CAS、返工预算、工作区锁与证据核验由**宿主按本规范真实执行**；
  JSON 契约只约束形状，布尔字段不能自证完成。
- 真实验证只复用仓库既有脚本（见 [acceptance/verification_commands.md](acceptance/verification_commands.md)），
  不另建测试框架或预测事实库。

## 2. 目录地图

| 路径 | 内容 | 性质 |
|---|---|---|
| [roles/developer_agent.md](roles/developer_agent.md) | 开发角色提示词 `engineering_developer`：最小改动、权限边界、交接证据 | 生效规范 |
| [roles/tester_agent.md](roles/tester_agent.md) | 测试角色提示词 `engineering_tester`：独立 QA、五态结论、最低门禁 | 生效规范 |
| [roles/reviewer_agent.md](roles/reviewer_agent.md) | 审查角色提示词 `engineering_reviewer`：G0–G3、P0–P3、流转监督 | 生效规范 |
| [contracts/workflow_contract.schema.json](contracts/workflow_contract.schema.json) | 任务状态与证据 JSON Schema（`engineering_agents_v1`）；形状约束 | 生效规范 |
| [contracts/task_example.json](contracts/task_example.json) | 任务合同初始化样例（含所有权、预算、门禁、指纹字段） | 模板样例 |
| [acceptance/test_catalog.json](acceptance/test_catalog.json) | 机器可读测试目录：164 个测试模块、43 个正式命令、功能组、配置点、关键场景 | 计划清单，非执行证明 |
| [acceptance/acceptance_gates.md](acceptance/acceptance_gates.md) | 四门禁定义、审查验收谓词、返工预算与缺陷分流 | 生效规范 |
| [acceptance/verification_commands.md](acceptance/verification_commands.md) | 真实可用的只读检查、隔离审计与全量回归入口 | 生效规范 |
| [history/](history/) | 2026-11-25 初版设计、运行器时期的沙箱验收与回归证据（封存） | 历史证据 |

## 3. 三角色与职责分离

| 项目 | 开发 | 测试（独立 QA） | 审查 |
|---|---|---|---|
| 角色标识 | `engineering_developer` | `engineering_tester` | `engineering_reviewer` |
| 目标 | 最小改动满足验收点 | 独立复现、测试改动及完整功能 | 监督范围、证据真实性与完成条件 |
| 可写 | 合同内业务代码、必要配置、对应文档、分配的单测 | 分配的测试/夹具/计划/缺陷/报告 | 自己命名空间的审查报告、缺陷、门禁结论 |
| 禁止 | 改 QA 断言掩盖失败、写 QA 通过结论 | 改业务代码、绕质量门、自行放行 | 代写业务代码或测试、伪造证据 |
| 交付 | `dev_handoff.json` | `test_plan.json`、`qa_report.json` | `review.json`、缺陷列表 |
| 完成权 | 无 | 无 | 只给 `ACCEPT/REWORK/BLOCK` 建议，宿主复核后更新状态 |

任何角色都不能自行宣布整个任务完成。角色越权（QA 直接修业务代码、开发改 QA 断言等）先作废受影响证据，再按责任重做。

## 4. 协作流程与四个门禁

```mermaid
flowchart TD
    U[用户需求与已有授权] --> C[宿主建立任务合同]
    C --> G0[审查 G0：范围与项目硬约束]
    G0 --> QP[测试：独立测试计划与基线]
    QP --> G1[审查 G1：验收点与全量覆盖计划]
    G1 --> D[开发：最小修复与专项自测]
    D --> F[冻结代码、测试、配置与任务diff]
    F --> G2[审查 G2：实现、改动边界与交接]
    G2 --> Q[测试：专项、功能测试与全量]
    Q --> G3[审查 G3：原始证据与最终验收]
    G2 -->|代码缺陷或超范围| D
    Q -->|业务代码缺陷| D
    Q -->|用例或执行环境缺陷| QP
    G3 -->|实现缺陷| D
    G3 -->|证据或用例缺陷| QP
    G3 -->|全部必需条件成立| A[宿主核验并交付]
```

门禁由审查角色执行，无需用户逐门确认；已授权的修改和验证自动推进。新增外部发布、消息发送、
破坏性数据操作或需求冲突，才按已有授权和实际工具规则处理。详细谓词见
[acceptance/acceptance_gates.md](acceptance/acceptance_gates.md)。

## 5. 宿主（TRAE）必须真实承担的职责

1. 任务建立时登记 `baseline_head`、已有脏文件清单及内容散列，记录本任务拥有的文件；
   不得把既存未提交改动归为本任务。
2. 为三个角色分配独立会话标识、输出目录与写权限，记录角色实例与产物作者。
3. 唯一写入任务状态：加锁、期望 revision 校验、原子替换；崩溃不能伪造完成。
4. 持久共享返工预算（默认代码返工 3 轮、同快照环境重试 1 次），改动前消耗，重启不重置。
5. 核验六类指纹（源码、快照清单、任务 diff、环境、需求合同、测试目录），证据不允许跨源码版本挪用。
6. 全量运行期间冻结被测副本；需要改码先结束当前运行并作废其验收资格。
7. 按 [acceptance/acceptance_gates.md](acceptance/acceptance_gates.md) 的验收谓词逐项复核后，
   才能把任务推进到 `ACCEPTED`；没有原始退出码/日志/快照证据不得相信角色自述。
8. 临时产物放工作区外的 `$TMPDIR/europe-engineering/<task>/`，证据核验后只清理本任务拥有的路径。

## 6. 与项目其他规范的关系

- 任务执行优先级：用户本次授权与验收点 → [../AGENTS.md](../AGENTS.md) 与
  [../docs/PREDICTION_FLOW_CURRENT.md](../docs/PREDICTION_FLOW_CURRENT.md) 的当前明确修订 →
  当前代码与有效配置 → 本目录历史设计与记忆（仅背景，不覆盖当前口径）。
- 项目不可破坏的硬约束（三盘质量门、真实时间、cutoff 隔离、SQLite 冻结规则、联赛独立模型等）
  已写入 [roles/developer_agent.md](roles/developer_agent.md) 与
  [roles/tester_agent.md](roles/tester_agent.md)，任何工程任务都受其约束。
- 本目录全部为 Markdown/JSON 规范资产，不属于 `config/source_layout.json` 的受管 Python 源码，
  不进入源码指纹与回归计数；变更后仍须跑 [acceptance/verification_commands.md](acceptance/verification_commands.md)
  中的链接与一致性检查。

## 7. 历史与去运行器说明

2026-11-25 初版曾配套实现项目内 Python 控制器（`app.engineering_agents` /
`harness.engineering_agents` 及专属测试与合同模板）。2026-11-26 按用户决策**完全移除该运行器**，
仅保留并内化本规范：角色由宿主直接扮演，状态与门禁由宿主按契约执行。移除前的设计稿、
沙箱专项与全量回归证据原样封存于 [history/](history/)，其数字与指纹只代表当时源码，
不得作为当前源码已通过验收的依据。
