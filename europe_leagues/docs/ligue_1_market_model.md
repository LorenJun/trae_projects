# 法甲市场模型（2025-26 赛季 / 305 场 replay 口径）

2026-11-23 候选选择增加20%防平风险门，并禁止高进球预期挤掉第二概率平局。
概率未抬升、生产资格未改变；详见 [候选防平修正](DRAW_MARKET_MODEL.md)。

> 当前候选的独立模型与经验联合交付见[自动交付契约](LEAGUE_TOTALS_RUNTIME.md)；
> 下文画像及回放数值仅描述当时通用基础链，不能称为最新完整链成绩。
>
> **历史研究基线**：本文保留 2025-26 全季盘口分桶证据。当时2026-27基础链使用
> `ligue_1_transition_home_volatility_v2`，并启用 cutoff-safe 门控感知 Top1
> 置信度校准。严格回放 44 场：1X2 `75.00%`、Top3 `47.73%`、ECE
> `0.161600`。现行链路见 [`PREDICTION_FLOW_CURRENT.md`](./PREDICTION_FLOW_CURRENT.md)。

> 适用范围：`europe_leagues` 当前正式预测链中的 **Ligue 1 市场策略层**。本文聚焦法甲在正式主链里的 market specialization、盘口深度分层、大小球辅助逻辑，以及当前仍保留在 outcome 层的专项规则。

---

## 1. 为什么要单独写法甲市场模型

法甲并不是“未接入联赛”。当前主链里，法甲已经有：

- 联赛画像（`xG = 0.15`、`λ = 0.0`）
- review bias / O/U 偏置
- outcome 专项规则：`draw_top_clear -> runner_up`
- SoT / result sync / accuracy / archive 全链路接入

但直到 2026-08 这轮整理前，法甲仍缺少和英超 / 西甲 / 意甲 / 德甲一致的联赛级 `market_policy` block。结果是：

> 法甲在 outcome / O-U / 画像层都已经联赛特化，但在“市场层解释与推荐”上，仍然退回到默认 contract，难以稳定输出“什么盘口更值得看、什么盘口应该降级”。

因此这份文档的目标是把法甲市场层正式收口成一套可读、可测、可运行的规则。

---

## 2. 当前法甲 replay 基线（305 场）

当前主要证据来自：

- `.okooo-scraper/backtest/ligue_1/backtest_summary.json`
- `.okooo-scraper/backtest/ligue_1/backtest_results.jsonl`
- `runtime/ligue1_model_adaptation_summary_2026-08-03.md`
- `runtime/five_leagues_shared_optimization_notes_2026-08-03.md`

### 整体基线

- 1X2：`47.5%`
- 比分 Top1：`8.9%`
- 比分 Top3：`29.8%`
- 大小球（settled_all）：`54.3%`
- 非中性 O/U：`66.7%`
- 市场热门 1X2：`54.6%`

### 直接含义

1. 法甲 **不是 1X2 全盘都强** 的联赛。
2. 法甲当前最清晰的优势不是“主客一眼看穿”，而是 **盘口深度分层**。
3. 法甲在 O/U 上反而比 1X2 更值得保留积极的辅助判断，尤其是非中性场景。

---

## 3. 当前法甲市场层的核心认识

### 3.1 主轴不是“强主/强客神话”，而是“深盘优先”

当前回测最稳定的现象是：

- 浅盘 `0 / 0.25` 明显弱
- 中盘 `0.5 / 0.75` 只能选择性参与
- 深盘 `1 / 1.25 / 1.5+` 的 1X2 整体明显更强

也就是说：

> 法甲当前最适合做的，不是强行模仿意甲的 `away-ah-first`，也不是照搬英超的“强主深盘 + 超深盘比分强化”，而是先承认：**盘口深度本身就是法甲市场层最强的结构特征**。

---

### 3.2 法甲 `1` 球盘是当前最佳 Top3 桶

共享优化说明已经明确指出：

- 英超 Top3 最优桶：`1.5+`
- 西甲 Top3 最优桶：`0.5`
- 意甲 Top3 最优桶：`0.5`
- 德甲 Top3 最优桶：`0.5`
- **法甲 Top3 最优桶：`1`**

这意味着法甲的 Top3 不是全局强化，而是应该：

- 在 `1` 球盘更积极展示
- 在 `1.25 / 1.5+` 深盘里更保守，优先方向 / O/U，不额外强化比分覆盖

---

### 3.3 法甲的 O/U 是辅助市场，但值得保留积极性

法甲当前：

- 整体 O/U：`54.3%`
- 非中性 O/U：`66.7%`

同时 review bias 已经给了法甲独立偏置：

- `base_over_shift = 0.0`
- `base_under_shift = 0.012`

所以法甲的正确理解不是“主打大小球”，而是：

> **O/U 不是主轴，但在法甲里是一个质量明显高于 1X2 基线的辅助市场。**

尤其：
- 浅盘 `0 / 0.25` 仍应更保守
- 中盘 / 深盘可以更积极地保留 O/U 辅助信息

---

## 4. 当前盘口深度分层结论

### 4.1 浅盘：默认降级

#### `0`
- 1X2：`27.6%`
- Top3：`31.0%`
- O/U：`55.6%`

#### `0.25`
- 1X2：`37.8%`
- Top3：`27.0%`
- O/U：`48.6%`

**结论：**
> 法甲浅盘最大问题不是偶尔命中，而是整体结构不可靠。`0 / 0.25` 应当默认降级，不作为主推方向盘。

---

### 4.2 中盘：选择性参与

#### `0.5`
- 1X2：`44.1%`
- Top3：`32.4%`
- O/U：`56.7%`

#### `0.75`
- 1X2：`45.1%`
- Top3：`33.3%`
- O/U：`46.0%`

**结论：**
> `0.5 / 0.75` 比浅盘好，但还不够成为法甲主轴。它们适合保留在选择性规则里，而不是作为顶级推荐结构。

其中：
- `0.5` 对 O/U 更友好
- `0.75` 的 Top3 不差，但整体不够稳

---

### 4.3 深盘：法甲当前正式主轴

#### `1`
- 1X2：`65.4%`
- Top3：`34.6%`
- O/U：`58.3%`

#### `1.25`
- 1X2：`72.2%`
- Top3：`27.8%`
- O/U：`64.7%`

#### `1.5+`
- 1X2：`65.8%`
- Top3：`21.1%`
- O/U：`62.9%`

**结论：**
> 法甲当前最值得正式保留的 market specialization，就是“深盘方向优先”。

同时要注意内部差异：
- `1`：方向 + Top3 + O/U 最均衡
- `1.25 / 1.5+`：方向 + O/U 更强，但 Top3 不如 `1`

---

## 5. 当前正式落地到 `market_policy.json` 的法甲规则

> 当前生产配置已经落在 `config/market_policy.json` 的 `ligue_1` block 中。

### 5.1 联赛级 summary

- `market_style`: `deep-direction-selective-ou`
- `primary_market`: `1x2`
- `secondary_markets`: `over_under` / `top3` / `ah`

联赛级总结可直接理解为：

> 法甲当前更适合深盘方向优先：`1 / 1.25 / 1.5+` 是主要方向盘区间，其中 `1` 球盘的 Top3 表现最佳；`0.5 / 0.75` 仅作选择性参与，`0 / 0.25` 默认降级，大小球作为辅助市场而非主轴。

---

### 5.2 promoted rules

#### `strong_home_one_ball_direction`
- 条件：`strong_home` + `1`
- grade：`A`
- 主推：`1x2`
- 次选：`top3` / `over_under` / `ah`

**含义：**
> 法甲强主 `1` 球盘是当前最均衡的深盘结构，方向、Top3 与大小球都具备较好的综合表现。

#### `strong_home_deep_direction`
- 条件：`strong_home` + `1.25` / `1.5+`
- grade：`S`
- 主推：`1x2`
- 次选：`over_under` / `ah`

**含义：**
> 法甲强主 `1.25+` 深盘的方向与大小球表现最稳定，适合作为当前主轴；比分覆盖不如 `1` 球盘，因此不额外强化 Top3。

#### `strong_away_deep_direction`
- 条件：`strong_away` + `1` / `1.25` / `1.5+`
- grade：`B`
- 主推：`1x2`
- 次选：`over_under` / `ah`

**含义：**
> 法甲当前没有像意甲那样明确的客深盘 AH 主轴，但深盘方向整体仍优于浅盘，可作保守正向结构。

#### `mid_lower_selective_medium`
- 条件：`mid_lower_clash` + `0.5` / `0.75`
- grade：`B-`
- 主推：`1x2`
- 次选：`over_under` / `top3`

**含义：**
> 中盘优于浅盘，但未形成稳定主轴，仅作为选择性参与结构。

---

### 5.3 downgrade rules

#### `mid_lower_flat_or_quarter`
- 条件：`mid_lower_clash` + `0` / `0.25`
- 标签：`avoid`

#### `strong_home_shallow`
- 条件：`strong_home` + `0` / `0.25`
- 标签：`avoid`

#### `strong_away_shallow`
- 条件：`strong_away` + `0` / `0.25`
- 标签：`caution`

#### `strong_vs_strong_broad_soft`
- 条件：`strong_vs_strong` + 常见盘口桶
- 标签：`caution`

**总理解：**
> 法甲浅盘应默认降级；强强对话当前没有形成稳定主轴，即使处于深盘区，也只建议谨慎观察。

---

## 6. outcome 侧仍保留的正式规则

法甲当前最有效的专项规则，不在 `market_policy.json`，而是在 outcome rewrite 层：

- **`draw_top_clear -> runner_up`**
- 并且保留安全门：命中 `fragile_home_outcome_review_present` 时跳过

当前正式理解应保持：

> 法甲的市场层和 outcome 层是两回事。
>
> - market specialization 负责“什么盘口结构更值得看”
> - `draw_top_clear -> runner_up` 负责“在法甲特有的假平局簇里做更安全的胜平负修正”

不要把这两层混成一条规则。

---

## 7. 当前怎么使用这套法甲模型

### 如果你做 1X2
优先级：
1. 强主 `1.25 / 1.5+`
2. 强主 `1`
3. 强客深盘（保守参与）
4. 中下游 `0.5 / 0.75`
5. 浅盘默认不主推

### 如果你看 Top3 / 比分
优先关注：
1. `1` 球盘
2. 中盘选择性结构
3. `1.25 / 1.5+` 深盘只弱化展示比分，不额外强化

### 如果你看 O/U
理解方式：
- 法甲 O/U 是辅助强项，不是主轴
- 非中性场景可以更积极
- 浅盘依旧保守

### 如果你看风险控制
默认谨慎：
- `0 / 0.25`
- 强强对话
- 任何“看起来像强势局、但实际落在 shallow / draw-heavy” 的场次

---

## 8. 当前工程落点

正式配置：
- `config/market_policy.json` 的 `ligue_1` block

相关验证：
- `test_market_policy.py`
- `test_cli_persistence.py`
- `test_predict_match_e2e.py`

相关背景文档：
- `docs/league_model_profiles_guide.md`
- `runtime/ligue1_model_adaptation_summary_2026-08-03.md`
- `runtime/five_leagues_shared_optimization_notes_2026-08-03.md`

---

## 9. 一句话总结

**法甲当前正式市场模型的核心，不是主客神话，也不是一套泛化的强队模板，而是：以盘口深度为第一特征，深盘方向优先、`1` 球盘强化 Top3、浅盘系统降级、O/U 作为高质量辅助市场。**
