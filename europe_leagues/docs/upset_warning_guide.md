# 爆冷预警功能使用指南

本指南描述当前项目里“爆冷预警”能力如何接入正式预测主链，默认采用 CLI-first 方式。

## 入口原则

当前正式入口分两层：

- `prediction_system.py`：兼容 / 发现入口
- `app/cli.py`：真实 CLI 路由与 JSON 输出实现

因此，爆冷预警的默认使用方式应附着在正式预测链上，而不是把底层 Python import 作为主路径。

## 预警能力在主链中的位置

爆冷预警不是独立脚本产品，而是正式预测链中的一个分析结果。典型链路为：

1. `collect-data` 获取赛程、`match_id` 与上下文
2. `predict-match`（足彩 14 场用 `predict-fourteen-issue`）进入正式预测主链
3. `enhanced_prediction_workflow.py`、`domain/inference.py`、`domain/postprocess.py` 等模块协同生成预测结果
4. 输出中携带爆冷相关分析、风险提示与建议

## 当前推荐用法

### 1. 先采集上下文

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py collect-data --league la_liga --date 2026-05-11 --json
```

### 2. 走正式单场预测

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py predict-match \
  --league la_liga \
  --home-team 巴塞罗那 \
  --away-team 西班牙人 \
  --date 2026-05-11 \
  --json
```

### 3. 需要阶段化审计时使用 Harness

`harness-run` 适合你要检查 collect / predict / save-result 每一阶段的输入、artifact 与失败点时使用。当前它已经对齐正式主链的关键语义：
- `match_prediction` 共享 `predict-match` 的 SoT / `archive_only` / friendly(reference-only) / `--no-write` 行为；
- `result_recording` 共享 `save-result` 的核心写回能力，并支持 `--force` 与 `--refresh`。

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py harness-run \
  --pipeline match_prediction \
  --league la_liga \
  --home-team 巴塞罗那 \
  --away-team 西班牙人 \
  --date 2026-05-11 \
  --json
```

## 输出中应该看什么

执行预测后，优先检查这些字段：

- `prediction`
- `confidence`
- `important_upset_alert`
- `upset_potential`
- `retrieved_memory_explanation`
- `live_betting_advice`
- `runtime_profile`

## 统一冷门预警输出规范

所有赛前冷门预警必须统一收敛到 `important_upset_alert` 字段。下游页面、CLI、报告、滚动记忆、归档禁止各自重新拼接不同口径的“爆冷提示”，只能消费该字段的结构化内容或其 `display` 渲染结果。

### 字段契约

`important_upset_alert` 必须包含以下键：

| 字段 | 类型 | 含义 |
|---|---|---|
| `schema_version` | string | 当前规范版本，现行为 `2026-09-19.v1` |
| `available` | bool | 是否需要对用户显式展示重要冷门提示 |
| `severity` | string | 展示级别，只允许 `低` / `中` / `高` |
| `title` | string | 统一标题，例如 `重要爆冷提示：高风险(89)` |
| `reasons` | array[string] | 触发原因，最多保留 4 条，按证据优先级排序 |
| `strategy` | string | 可执行应对策略 |
| `recommended_cover` | string | 复式/防冷建议，通常等同第一条策略 |
| `display.note` | string | 14 场备注 / 表格短文案 |
| `display.advice` | string | 14 场建议列文案，统一以 `冷门应对:` 开头 |
| `display.block_lines` | array[string] | CLI / Markdown 报告块状输出 |

### 触发等级

- `高`：爆冷指数 `>=70`，或出现明确反打盘，例如“主赔深压 + 升盘高水 + 大小球升盘”。
- `中`：爆冷指数 `>=45`，或欧赔相似盘/盘口操作提示反向但样本强度未到高档。
- `低`：无强展示价值，不应在页面上作为“重要爆冷提示”打扰用户。

`available=true` 的最低要求是：存在明确触发原因，并满足指数、反向/反打/诱导盘口、概率校准、或低置信边界之一。不得只因为普通低风险因素就展示重要提示。

### 证据排序

`reasons` 按以下优先级排序：

1. `selection_policy.tail_audit.mandatory_reasons` 的遗漏风险与强制保护；
2. 结构化欧赔相似盘反向结果；
3. 联赛专项反打盘，例如西甲主热客胜大球陷阱；
4. 盘口操作矩阵判定为诱导；
5. 胜平负概率已执行冷门校准；
6. 爆冷指数等级与剩余风险因素。

### 遗漏风险保护（2026-10-24.v2）

选择策略只增加覆盖约束，不修改胜平负概率。以下阈值是风险容忍配置，尚未通过新增赛前实战样本认证为收益最优阈值：

- 首选概率低于60%时禁止单选；单个未选结果概率超过25%时必须补入该结果。60%和25%边界允许通过，但已有风险或盘口保护仍可禁止单选。
- 既有高波动联赛名单内，首选为主胜或客胜、首选不足60%、反向胜负概率至少20%时优先保护胜负两端。平局超过25%或浅盘防平信号触发时，平局保护同时保留。
- 仅可信完整双阶段证据（`two_stage=true`、市场融合`applied=true`，模型和市场概率均有效）可触发独立模型补防：模型第二方向降为最终第三方向，且原概率不低于最终第二方向概率时，不允许删掉该结果。
- 欧亚背离或部分背离且亚盘绝对值不超过0.25时必须防平。原西甲陷阱、相似盘反向、诱导盘口与盘口首选背离保护继续生效。

`tail_audit`保留阈值、独立模型概率、强制保护原因、遗漏方向概率及总遗漏概率。风险指数不是冷门发生概率；概率遗漏风险单独显示。

单场策略、重要提示与任九/14场组票共享保护。三选可标记`triple_required`，投注执行层按`no_bet`处理并清空可执行单场仓位；任九仍剔除`avoid`，预算分配不能删除必要保护。旧策略带有完整概率时也会重新计算保护。无法组票时，`minimum_legal_cost`表示满足所有现有约束的最低成本；为`null`表示无法满足场次数量或暴露约束，增加预算也无法直接解决。`additional_budget_required`显示预算缺口。

任何历史验证只能读取时间合格的冻结输入。缺失赛前盘口快照或旧策略的历史版本不能用可变归档字段补齐为完整赛前策略验证；事后冻结概率覆盖对照只用于影子诊断，不代表真实改票命中率。

### 展示格式

所有渠道统一使用 `display`：

- 14 场备注列：使用 `display.note`
- 14 场建议列：使用 `display.advice`
- CLI 单场输出：逐行打印 `display.block_lines`
- Markdown 报告：在 `**重要爆冷提示**` 下输出 `display.block_lines[1:]`
- 滚动记忆：`▲ 风险` 优先收纳 `reasons`，`◆ 冷门应对` 使用 `display.advice` 去掉前缀后的策略
- 归档：必须保留完整 `important_upset_alert`，不得只保留纯文本

### 归档保留要求

预测归档的 `full_prediction` 必须保留可复盘的赛前证据，不得只保存最终结论。至少包括：

- 胜平负概率：`final_probabilities`、`all_probabilities`
- 比分/大小球：`top_scores`、`over_under`、`total_goals`
- 冷门链路：`upset_potential`、`important_upset_alert`、`euro_upset_similarity`、`euro_upset_similarity_adjustment`、`laliga_home_pump_trap_adjustment`
- 盘口链路：`market_snapshot`、`historical_odds_reference`、`dealer_operation_pattern`、`dealer_warning_labels`、`market_change_narrative`
- 复盘上下文：`match_intelligence`、`analysis_context`、`draw_risk_assessment`、`league_over_under_learning`、`score_rerank_guard`

`reanalysis` 写回不得覆盖丢失这些字段；当 replay 文件缺失时，应优先从已有 archive 的顶层或 `full_prediction` 兜底恢复。

示例：

```json
{
  "schema_version": "2026-09-19.v1",
  "available": true,
  "severity": "高",
  "title": "重要爆冷提示：高风险(89)",
  "reasons": [
    "西甲主热反打盘：主赔深压、升盘高水、大小球升盘",
    "胜平负概率已因冷门信号执行赛前校准"
  ],
  "strategy": "主胜降胆，必须防平/客，比分补客胜大球尾部",
  "recommended_cover": "主胜降胆，必须防平/客，比分补客胜大球尾部",
  "display": {
    "note": "重要爆冷提示：高风险(89): 西甲主热反打盘：主赔深压、升盘高水、大小球升盘 / 胜平负概率已因冷门信号执行赛前校准",
    "advice": "冷门应对: 主胜降胆，必须防平/客，比分补客胜大球尾部",
    "block_lines": [
      "重要爆冷提示：高风险(89)",
      "冷门信号: 西甲主热反打盘：主赔深压、升盘高水、大小球升盘；胜平负概率已因冷门信号执行赛前校准",
      "应对策略: 主胜降胆，必须防平/客，比分补客胜大球尾部"
    ]
  }
}
```

如果存在爆冷预警，重点查看：

- 风险等级
- 触发因素
- 是否与盘口 / 大小球 / 历史盘路一致
- 最终建议是否只是“防冷提示”，还是已经影响主结论方向
- `tri_axis_consistency`：三轴影子诊断层。尤其看 `market_drift.favorite_drifting_out`（封盘热门走冷、资金离场，经验上与平局/爆冷正相关）及其 `drift_confidence`（high=亚值/凯利共振印证，low=欧赔孤证疑似噪声）。仅 `high` 时才会标 `favorite_drifting_out_against_direction` 背离。该层纯标记、不改方向，详见架构文档 3.7 节

## 预警的实际含义

爆冷预警通常意味着：

- 模型结论与盘口信号存在张力
- 强弱预期与让步深度不完全匹配
- 平局 / 冷门方向需要防范
- 需要把“风险提示”与“主方向建议”拆开表达

因此，正式输出时应明确区分：

- `模型结论`
- `盘口结论`
- `综合结论`

## 与 SoT / runtime 的关系

爆冷预警本身是预测输出的一部分，不单独定义新的持久化路径。

其落盘与后续闭环仍遵循正式主链：

- 五大联赛 / 世界杯：写 SoT-backed markdown
- 欧战 / 杯赛：走 `archive_only`，仅归档 + 赛果同步，不写 `MEMORY.md`/RAG/teams md
- 赛后结果通过 `save-result` / `auto-sync-results` / `result-sync-daemon` / `sync-pending-results-review` 进入结果闭环

## 什么时候才用底层 Python 调试

默认不要把下面方式当作正式使用说明：

- 直接 `from enhanced_prediction_workflow import EnhancedPredictor`
- 直接 `from enhanced_prediction_workflow import UpsetAnalyzer`

只有在这些场景，才建议做底层调试：

- CLI 输出异常，需要比对底层对象
- 要排查某个具体字段是 inference 生成还是 postprocess 补充
- 需要验证尚未暴露成 CLI 参数的内部行为

即便如此，也应把 CLI 输出当作正式契约，把底层 import 视为开发排查手段。

## 调试示例（仅开发排查）

```bash
cd /Users/bytedance/trae_projects
python3 - <<'PY'
import sys
sys.path.insert(0,'/Users/bytedance/trae_projects/europe_leagues')
from domain.predictor import DomainPredictor

predictor = DomainPredictor()
result = predictor.predict_match(
    home_team='巴塞罗那',
    away_team='西班牙人',
    league_code='la_liga',
    match_date='2026-05-11',
)
print(result.get('upset_potential'))
PY
```

这类方式只用于调试，不作为仓库默认工作流。

## 核心结论

如果你只是想正确使用爆冷预警，请始终优先：

- `prediction_system.py collect-data`
- `prediction_system.py predict-match`
- `prediction_system.py predict-fourteen-issue`
- `prediction_system.py harness-run`

如文档与代码冲突，以 `app/cli.py`、`enhanced_prediction_workflow.py`、`domain/persistence.py`、`runtime/result_sync.py` 的当前实现为准。
