# LLMWiki 项目管理

> 当前阶段：只读知识编译与证据补全
>
> 更新时间：2026-11-24
>
> 生产资格：`false`

## 当前基线

| 指标 | 数量 |
|---|---:|
| 归档记录 | 674 |
| 回顾统计样本 | 0 |
| 严格赛前样本 | 0 |
| 同场重复版本（当前可用统计集内） | 0 |
| 有效模式页 | 0 |
| 仍被历史解读引用的失效提示页 | 1 |
| 联赛/赛事代码 | 14 |
| 冻结来源文档 | 39 |

权威实时数值以 `manifest.json.summary` 与 `verification.json` 为准。本页说明管理方式，
不取代机器清单。

首编译历史基线（2026-11-12）为回顾 94、严格赛前 5、重复版本 9、模式 77。当前源已将首批记录列为隔离/审计，历史数字不能继续作为当前分母；本轮不修改正式源来恢复旧资格。

## 目录责任

| 路径 | 所有权 | 更新方式 |
|---|---|---|
| `raw/records/` | 编译器 | 内容寻址、只追加 |
| `raw/documents/` | 编译器 | 来源原文 SHA256 副本 |
| `wiki/` | 编译器 | 可恢复发布；历史引用的失效模式保留提示页 |
| `annotations/` | 人工/LLM | 引用事实后增量维护 |
| `manifest.json` | 编译器 | 源状态、案例资格、页面散列 |
| `verification.json` | 验证器 | 最新集成验收，绑定源、清单与验证器散列 |
| `log/` | 编译器 | 构建记录、维护锁和未完成发布日志 |

## 日常维护

```bash
PY=/Users/bytedance/trae_projects/.venv/bin/python3
ROOT=/Users/bytedance/trae_projects/football_llmwiki

$PY -B "$ROOT/tools/wiki.py" refresh
$PY -B "$ROOT/tools/wiki.py" status
```

需要检索时：

```bash
# 回顾研究
$PY -B "$ROOT/tools/wiki.py" query --mode research --league la_liga

# 赛前/回放：cutoff 为北京时间独占日期
$PY -B "$ROOT/tools/wiki.py" query --mode predict \
  --before 2026-11-13 --league la_liga
```

refresh 内部顺序为 build → lint → verify，任一步失败停止。`build` 发现生成页被人工修改时阻断，缺页重建，发布中断后自动恢复；`query` 发现源、工具、生成页、清单绑定或 raw 证据过期/损坏时阻断。并发维护明确返回 busy，不能删除锁文件绕过。

## 质量看板

当前首要问题不是模式数量，而是严格赛前证据覆盖率：

- 回顾样本覆盖：0 / 674；
- 严格赛前覆盖：0 / 674；
- 回顾样本中的严格赛前占比：分母为 0，不计算比例；
- 源资格缺口：audit_only_prediction 456、archive_missing_as_of_time 107、three_market_incomplete 74、missing_teams_match_id 30、quarantined_result 7；
- 市场身份验证缺失 669、市场采集时间缺失 374、赛后预测时间 232；这些缺口可重叠。

优先顺序：

1. 补齐未来真实预测的市场身份和采集时间；
2. 保持三盘、赛程身份和赛果的自动复核；
3. 累积同模式反向赛果，不只收集命中案例；
4. 区分原生初盘、首次预测盘和来源展示初盘；
5. 样本达到前瞻验收要求前，不讨论自动调权。

禁止为提高覆盖率伪造历史时间、身份或机构面板信息。无法补证时保持缺失。

## 变更检查清单

- [x] 正式源在验收开始与结束指纹一致，本轮只读；
- [x] build 成功，1,391 个旧 raw/annotations 文件散列全部不变；
- [x] lint 无陈旧来源、断链、计数或资格错误；
- [x] verify 的 8 项时间隔离、联赛隔离、去重、幂等及源只读检查通过；
- [x] 29 个维护回归检查全部通过，包括中断恢复、并发和 Python 优化模式；
- [x] 当前无有效模式；历史支持/反例引用仅供旧批次追溯，失效模式链接已保留提示；
- [x] annotations 原文保留，README 与管理页显性说明旧分母失效；
- [x] 未把 Wiki 观察描述为模型提升或生产资格；
- [x] 无 `.pyc`、`__pycache__`、遗留发布日志、临时文件或 SQLite sidecar；正常维护锁与构建审计保留。

最新实际验收时间：2026-11-24 16:56:56（北京时间）。`status` 返回
`source_current=true`、`verification_current=true`；以机器报告后续状态为准。

## 阶段计划

| 阶段 | 目标 | 退出条件 |
|---|---|---|
| K1 当前 | 本地可追溯知识库 | 散列、链接、时间隔离、去重、发布恢复与并发验收通过；有效样本为 0 |
| K2 数据补全 | 提升严格赛前覆盖 | 新预测持续保留可信时钟、身份和三盘，不补造历史字段 |
| K3 前瞻观察 | 分联赛验证模式 | expanding walk-forward，报告 NLL/Brier、冷门召回和保护成本 |
| K4 候选接线 | 建立只读候选输出 | 独立版本、迁移预算、冻结回执和撤回条件齐备 |
| K5 生产评审 | 评估是否调权 | 用户授权且真实新赛季滚动验证通过 |

K2-K5 不会因生成更多模式页自动完成。

## 权威关系

整体契约见
[盘口知识管理与 LLMWiki 维护契约](../europe_leagues/docs/KNOWLEDGE_MANAGEMENT.md)。
预测链、machine SoT 和质量门仍分别以
`europe_leagues/docs/PREDICTION_FLOW_CURRENT.md`、
`europe_leagues/docs/ARCHITECTURE.md` 和正式代码为准。
