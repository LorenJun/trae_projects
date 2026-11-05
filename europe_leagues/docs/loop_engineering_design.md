# Loop-Engineering 设计：足球预测系统的自反馈闭环

> 目标：把当前"预测 → 回填 → 复盘 → 修正"这条已经存在但仍偏手工/隐式的链路，
> 显式工程化为一个**可观测、可审计、可自动收敛、带安全护栏**的闭环（Loop）。
> 本设计完全基于仓库现有模块，遵循微创原则——只加编排/护栏/观测层，不重写业务逻辑。

---

## 0. 为什么需要 Loop-Engineering

系统的价值不在单次预测，而在**"预测→结果→反馈→再预测"越跑越准**。当前这些环节已各自存在：

- 预测：`domain/predictor.py` / `domain/inference.py`
- 回填：`runtime/result_sync.py` + `result_manager.save_result()`
- 复盘学习：`domain/review_learning.py`
- 修正回注：`domain/review_bias.py` + `domain/postprocess.py`

但它们目前是**被事件零散触发**（save_result 里顺带 refresh、nightly 里手工跑），
缺少统一的闭环编排、收敛判据、漂移护栏和端到端可观测性。Loop-Engineering 就是补齐这一层。

---

## 1. 现有闭环拓扑（Ground Truth）

```
                        ┌─────────────────────────────────────────────┐
                        │                                             │
      ┌───────────┐     │   ┌────────────┐      ┌──────────────────┐  │
      │  赛程/盘口  │────────▶│  PREDICT   │─────▶│  归档预测         │  │
      │ (okooo)   │     │   │ predictor  │      │ prediction_history│  │
      └───────────┘     │   └────────────┘      └────────┬─────────┘  │
                        │        ▲                        │            │
       回注修正权重       │        │ review_learning        ▼            │
   review_bias/postproc │   ┌────┴───────┐      ┌──────────────────┐  │
      ◀─────────────────────│  ADJUST    │◀─────│  RESULT SYNC     │  │
                        │   │review_bias │      │ result_sync +    │  │
                        │   └────────────┘      │ save_result      │  │
                        │        ▲              └────────┬─────────┘  │
                        │        │ build_summary          │           │
                        │   ┌────┴───────┐                ▼           │
                        │   │  REVIEW    │◀──── 实际比分(teams md)     │
                        │   │review_learn│                            │
                        │   └────────────┘                            │
                        └─────────────────────────────────────────────┘
```

四个阶段（对应 `harness/football.py` 已注册的 pipeline 概念）：

| 阶段 | 现有实现 | 输入 | 输出 |
|------|---------|------|------|
| **PREDICT** | `DomainPredictor.predict_match` | 赛程+盘口+`review_learning` context | 概率/比分/大小球 + 归档 |
| **SYNC** | `runtime/result_sync.py` / `save_result` | teams md 实际比分 | 回填结果 + 触发 refresh |
| **REVIEW** | `PredictionReviewLearningService.build_summary` | 已完赛样本 | 分层复盘 + `learning_multipliers` |
| **ADJUST** | `ReviewBiasService.apply_review_outcome_adjustment` | 复盘产物 + 冷门预警 | 概率平移量 → 回注下轮预测 |

**关键回注点**：`review_learning.build_prediction_context()`（[review_learning.py:846](../domain/review_learning.py)）
把复盘产物压成 `learning_multipliers` / `score_bias` / `ou_bias`，喂回 `inference.py` 的
`review_learning=` 参数——这就是闭环真正"闭合"的接缝。

---

## 2. Loop-Engineering 分层设计

在现有四阶段之上，增加**三个横切层**（都是新增、不侵入业务）：

### L1. 编排层（Orchestration）—— 复用 `harness/`

现有 `harness/core.py` 的 `HarnessPipeline` 已提供理想骨架：阶段化、必需输入校验、
`StageRecord` 审计、失败隔离。Loop 层只需**把四阶段串成一个可循环执行的 `LoopController`**：

```
LoopController.run_cycle(date_window):
    1. SYNC   : 回填 date_window 内已完赛比赛的真实比分
    2. REVIEW : 基于最新样本重算 learning summary（带收敛判据，见 L2）
    3. GATE   : 漂移护栏检查（见 L3）——不通过则冻结本轮 ADJUST 回注
    4. PREDICT: 用（可能更新后的）learning context 预测下一批未开赛比赛
    5. EMIT   : 产出 LoopReport（每阶段耗时/样本量/参数变化/护栏结论）
```

微创落点：新增 `harness/loop.py`，注册第三个 pipeline `prediction_loop`，
`daily_auto_predict.py` 的 nightly 改为调用 `LoopController.run_cycle()` 而非零散调用。

### L2. 收敛层（Convergence）—— 让"学习"有判据、不过拟合

> 落地修正：`learning_multipliers`（draw/upset_multiplier）实为 `review_bias_config.json` 里的
> **静态配置量**，不随样本变化；真正会随小样本抖动的是复盘桶里由样本算出的
> `recommended_draw_shift` / `recommended_upset_shift`。因此收敛平滑作用于**这些 shift**，
> 而非静态 multiplier——这样才真正"消除小样本抖动"。

当前 shift 直接由复盘样本算出并经 `postprocess` 回注，缺少**收敛/稳定性判据**，
风险是小样本抖动被放大（如某联赛只有 3 场完赛就把 shift 拉满）。

新增收敛护栏（配置化，写入 `config/loop_policy.json` 的 `convergence` 段）：

| 判据 | 含义 | 建议初值 |
|------|------|---------|
| `shift_smoothing_enabled` | 收敛平滑总开关（false 时行为同 Phase 1） | true |
| `min_samples_per_league` | 联赛级 shift 生效的最小完赛样本（不足则线性阻尼） | 8 |
| `shift_step_cap` | 单轮 shift 相对上轮的最大变化幅度 | ±0.006 |
| `ema_alpha` | 对 shift 做指数平滑（新值权重），抑制抖动 | 0.3 |

收敛信号：连续 N 轮 shift 变化 < `shift_step_cap/2` → 标记该联赛"已收敛"（Phase 1 GATE 已产出
`converged_leagues`），降低刷新频率，把算力让给未收敛联赛。

### L3. 护栏层（Safety Gates）—— 防止闭环把自己带偏

闭环最大的风险是**正反馈失控**（学偏 → 预测更偏 → 复盘更偏）。设三道闸：

1. **方向一致性闸**：ADJUST 的平移方向必须与冷门预警/错配方向一致
   （已在 `postprocess.py` 的 fragile 修正里体现，Loop 层做全局二次校验）。
2. **漂移熔断**：若某联赛最近一轮 `learning_multipliers` 相对上一个收敛快照漂移超过
   `circuit_break_drift_above`，自动回退该联赛 `learning_multipliers` 到上一个"已收敛"快照（可回滚）。
3. **数据可信闸**：`missing_real_market_line` / 覆盖率过低 / 延期未同步的比赛，
   不进入 REVIEW 样本池（复用现有拦截，Loop 层统一收口）。

> **快照/回滚机制（Phase 3 落地）**：`learning_multipliers`（draw/upset_multiplier）是
> `review_bias_config.json` 里的**静态配置量**，受版本管理、不宜在运行期直接改写。因此
> Phase 3 引入两份运行期旁路文件（落 `.okooo-scraper/runtime/`）：
> - `learning_multiplier_snapshots.json`：GATE 判定为「已收敛」的联赛，把当前
>   draw/upset_multiplier 存为快照（回退目标）；
> - `learning_multiplier_overrides.json`：漂移熔断触发时，把该联赛覆盖回退到上一个收敛快照。
>
> `ReviewBiasService.section("outcome", league)` 在返回配置时叠加生效的覆盖，使回退真正
> 进入下一轮预测——下一轮复盘读到的即回退后的（好）值，闭环由此**自愈**。`enforce=false`
> 时完全不写这两份文件，行为与 Phase 1/2 一致（零回归）。

---

## 3. 可观测性：LoopReport（每轮闭环的体检单）

每轮 `run_cycle` 产出一份结构化 `LoopReport`（JSON，落 `runtime/loop_reports/<date>.json`）：

```json
{
  "cycle_id": "20260818-nightly",
  "window": {"from": "2026-08-18", "to": "2026-08-19"},
  "stages": {
    "sync":    {"backfilled": 4, "pending": 1, "postponed": 1},
    "review":  {"samples": 46, "converged_leagues": ["premier_league"], "refreshed": true},
    "gate":    {"passed": true, "circuit_broken_leagues": [], "frozen_leagues": ["ligue_1"]},
    "predict": {"predicted": 6, "blocked_missing_line": 0}
  },
  "multiplier_deltas": {
    "la_liga": {"draw": "+0.012", "upset": "-0.004", "capped": false}
  },
  "health": {"loop_status": "healthy", "drift_score": 0.03}
}
```

用途：nightly 后自动生成 → 可选发飞书（复用 `feishu_image_sender.py`）→ 一眼看出
闭环是否健康、哪个联赛在漂移、学习是否收敛。

---

## 4. 与现有代码的接缝（落地映射）

| 新增/改动 | 文件 | 类型 | 说明 |
|-----------|------|------|------|
| `LoopController` + `prediction_loop` pipeline | `harness/loop.py`（新增） | 编排 | 复用 `HarnessPipeline`，串四阶段 |
| 收敛/护栏参数 | `config/loop_policy.json`（新增） | 配置 | shift 步长、EMA、最小样本、熔断阈值 |
| shift 平滑 + 步长封顶 + 小样本阻尼 | `domain/convergence.py`（新增） | 收敛 | `ShiftConvergenceService`，作用于 `recommended_*_shift` |
| `build_summary` 接入收敛 | `domain/review_learning.py`（微改） | 收敛 | 出口调 `_apply_shift_convergence`，读上一轮 summary 作 EMA 基线 |
| 漂移熔断 + 快照回滚 | `domain/review_bias.py`（微改） | 护栏 | 新增 `snapshot` / `get_snapshot` / `rollback_league` / `clear_override`（Phase 3 已实现） |
| LoopReport 生成 | `harness/loop.py` | 观测 | 汇总 StageRecord + multiplier delta |
| nightly 接入 | `daily_auto_predict.py`（微改） | 集成 | `run_nightly` 调 `run_cycle` |
| 单元测试 | `test_loop_controller.py`（新增） | 防护 | 覆盖收敛判据、熔断、护栏、报告 |

---

## 5. 分期实施（按风险/收益排序）

**Phase 1 — 观测先行（零风险，最高性价比）** ✅ 已实现
- 只做 L1 编排 + LoopReport，不改任何学习/修正逻辑。
- 把现有 nightly 的零散调用收编进 `LoopController`，产出体检单。
- 价值：立刻获得端到端可观测性，暴露"哪个联赛在漂移""学习是否抖动"。
- 落地：新增 [harness/loop.py](../harness/loop.py)（`LoopController` + `LoopCycle`，注册
  `prediction_loop` pipeline，串 SYNC→REVIEW→GATE）、[config/loop_policy.json](../config/loop_policy.json)（策略配置，
  `safety_gates.enforce=false` 只记录不拦截）；[daily_auto_predict.py](../daily_auto_predict.py) 的
  `run_nightly` 通过 `start_loop_cycle` / `emit_loop_report` 接入（全程 try/except 隔离，零回归）；
  LoopReport 落 `.okooo-scraper/runtime/loop_reports/<cycle_id>.json`；专项测试
  [test_loop_controller.py](../test_loop_controller.py)（12 例）+ 全量回归（292 例）通过。

**Phase 2 — 收敛护栏（低风险）** ✅ 已实现
- 加 L2：对复盘 shift 做 EMA 平滑 + 步长封顶 + 最小样本阻尼（作用于 `recommended_*_shift`，
  非静态 multiplier）。
- 价值：消除小样本抖动，学习曲线平滑，避免过拟合。
- 落地：新增 [domain/convergence.py](../domain/convergence.py)（`ShiftConvergenceService`，
  纯数据变换、不依赖 harness）；[review_learning.py](../domain/review_learning.py) 的 `build_summary`
  出口接入 `_apply_shift_convergence`（读上一轮持久化 summary 作 EMA 基线，异常降级）；
  [config/loop_policy.json](../config/loop_policy.json) 的 `convergence` 段新增
  `shift_smoothing_enabled` / `shift_step_cap`；`convergence` 元数据经 REVIEW 阶段透传进 LoopReport；
  专项测试 [test_convergence.py](../test_convergence.py)（6 例）+ 全量回归（298 例）通过。

**Phase 3 — 漂移熔断与自愈（中风险，需回测验证）** ✅ 已实现
- 加 L3 熔断 + 快照回滚。
- 价值：闭环具备"自我保护"能力，学偏时能自动回退，杜绝正反馈失控。
- 落地：[domain/review_bias.py](../domain/review_bias.py) 新增 `snapshot` / `get_snapshot` /
  `rollback_league` / `clear_override`，并在 `section("outcome")` 出口叠加生效的回退覆盖；
  [harness/loop.py](../harness/loop.py) 的 `_stage_gate` 在 `enforce=true` 时对已收敛联赛存快照、
  对漂移超阈值联赛回退（`snapshotted_leagues` / `rolled_back_leagues` 写入 gate artifact 与
  `health`）；[config/loop_policy.json](../config/loop_policy.json) 的 `safety_gates.enforce`
  切换启用；快照/覆盖落 `.okooo-scraper/runtime/learning_multiplier_{snapshots,overrides}.json`
  （已 gitignore）；专项测试 [test_review_bias_snapshot.py](../test_review_bias_snapshot.py)（6 例）
  + [test_loop_controller.py](../test_loop_controller.py) 覆盖熔断自愈；当前全量基线为 902 passed / 1 skipped。
  上线策略：代码内默认 `enforce=False`（观测态兜底）；回测验证后已在
  [config/loop_policy.json](../config/loop_policy.json) 置 `enforce=true` 正式启用自愈。

每期都以"全量 690+ 测试通过 + 新增专项测试"为交付门槛。

---

## 6. 设计原则回顾

- **微创**：只加编排/收敛/护栏/观测四层，不重写 predict/review/adjust 业务。
- **可审计**：沿用 `StageRecord` + LoopReport，每轮闭环全程留痕、可序列化。
- **可回滚**：learning_multipliers 带快照，护栏触发即回退，永不"单向学死"。
- **数据驱动**：所有阈值配置化（`loop_policy.json`），可按联赛/赛季炼化，
  延续项目既有的 `review_bias_config.json` 数据驱动风格。
</content>
