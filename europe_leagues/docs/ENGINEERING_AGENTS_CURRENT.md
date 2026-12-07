# 工程三角色协作当前口径

2026-11-26 重构：工程开发/测试/审查三角色**只以项目内规范资产存在**，不再提供任何项目内
Python 运行器。TRAE（或兼容 AI 编程宿主）直接按 [../engineering/README.md](../engineering/README.md)
的角色提示词、契约与验收规则，在独立上下文分饰三角并自行承担状态、预算与证据核验。
项目代码中不得 `spawn` 本机 `traex`/其他模型 CLI，不要求模型登录，不新增模型派发进程。

## 1. 规范资产地图

| 资产 | 路径 | 作用 |
|---|---|---|
| 规范总入口 | [../engineering/README.md](../engineering/README.md) | 协作边界、三角色职责、流程图、宿主职责 |
| 开发角色提示词 | [../engineering/roles/developer_agent.md](../engineering/roles/developer_agent.md) | `engineering_developer`：最小改动、权限、`dev_handoff.json` |
| 测试角色提示词 | [../engineering/roles/tester_agent.md](../engineering/roles/tester_agent.md) | `engineering_tester`：独立 QA、五态结论、最低门禁 |
| 审查角色提示词 | [../engineering/roles/reviewer_agent.md](../engineering/roles/reviewer_agent.md) | `engineering_reviewer`：G0–G3、P0–P3、`review.json` |
| 状态与证据契约 | [../engineering/contracts/workflow_contract.schema.json](../engineering/contracts/workflow_contract.schema.json) | `engineering_agents_v1` JSON Schema，仅形状约束 |
| 任务合同样例 | [../engineering/contracts/task_example.json](../engineering/contracts/task_example.json) | 所有权、预算、门禁、指纹字段模板 |
| 测试目录 | [../engineering/acceptance/test_catalog.json](../engineering/acceptance/test_catalog.json) | 164 个测试模块、43 个正式命令、功能组与配置点（计划清单，非执行证明） |
| 门禁与验收谓词 | [../engineering/acceptance/acceptance_gates.md](../engineering/acceptance/acceptance_gates.md) | 四门禁、八条最终验收谓词、返工预算与缺陷分流 |
| 验证入口 | [../engineering/acceptance/verification_commands.md](../engineering/acceptance/verification_commands.md) | 只读检查、隔离审计、全量回归的真实命令 |
| 历史证据 | [../engineering/history/](../engineering/history/) | 2026-11-25 初版设计与运行器时期验收（封存） |

## 2. 宿主如何按规范协作

1. 任务建立：按契约样例形状登记任务合同、验收 ID、文件所有权、已有脏工作区清单与散列。
2. G0/G1：审查角色先确认范围与硬约束，再批准 QA 的独立测试计划（对照测试目录重新发现磁盘用例）。
3. 开发：在授权路径内最小改动，跑直接相关专项，产出 `dev_handoff.json` 后停止改码。
4. G2：审查复读原始 diff 与快照，决定进入 QA 或退回返工。
5. QA：在隔离副本执行专项、功能矩阵与全量回归，原始 stdout/stderr 与回执完整留证，产出 `qa_report.json`。
6. G3：审查直接读取原始日志和正式脚本 JSON，按
   [验收谓词](../engineering/acceptance/acceptance_gates.md) 复核；宿主确认八条谓词全部成立后才置 `ACCEPTED`。
7. 状态写入、revision CAS、共享返工预算（默认代码返工 3 轮、环境重试 1 次）、工作区锁均由宿主落地；
   缺真实回执保持等待/阻断，禁止任何角色自证完成。

验证只复用现有脚本（`check_source_layout.py`、`check_project_consistency.py`、
`audit_source_checkout.py`、`run_regression.py`），完整签名与 PASS 字段见
[verification_commands.md](../engineering/acceptance/verification_commands.md)。

## 3. 强制边界（延续角色提示词）

- 三盘缺任一、验证码、错配身份、非法采集时间均真实触发底层阻断；不得上层伪造通过。
- 回放/训练/RAG 严格比赛日前 cutoff，隔离记录拒入；SQLite 冻结与追加规则不可绕过。
- 业务源码、生产配置、真实事实库对 QA/审查只读；审查不能写代码，开发不能改 QA 断言。
- 全量运行期间冻结被测副本；改码先作废本轮结果。离线通过不包装为线上成功或生产模型资格。
- 工程任务不注册 launchd/日历周期任务；临时证据放工作区外，结束只清理本任务拥有的路径。

## 4. 历史方案与移除记录

2026-11-25 曾实现项目内控制器（`python -m app.engineering_agents`，含
`app/engineering_agents.py`、`harness/engineering_agents.py`、`test_engineering_agents.py`
与 `config/engineering_task.example.json`），经历外部 CLI 方案与宿主适配器方案两代。
2026-11-26 按用户决策完全删除上述四个文件，仅保留规范：

- 被删模块已登记进 `config/source_layout.json` 的 `retired_entries`，重现即检查失败。
- `scripts/audit_source_checkout.py` 的工程模块帮助探针同步移除。
- 当时的沙箱验收数字（宿主模式 2422 项 / 首次方案 2414 项全量、0 失败、1 项可选在线跳过）
  与源码指纹只属于当时快照，封存于 [../engineering/history/](../engineering/history/)，
  不得作为当前源码已通过验收的依据。
- 初版 35 项设计校验记录 [design_validation.json](../engineering/history/design_validation.json)
  原样保留；其中旧路径链接检查是历史形状证据，不随迁移改写。
