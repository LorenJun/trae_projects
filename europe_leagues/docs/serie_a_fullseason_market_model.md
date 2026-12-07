# 意甲全赛季市场模型（318 场有效样本版）

> 当前候选的独立模型与经验联合交付见[自动交付契约](LEAGUE_TOTALS_RUNTIME.md)；
> 下文“正式O/U中性”及回放数值仅描述当时通用基础链，当前候选含意甲大小球经验。
>
> **历史研究基线**：本文保留 2025-26 全季盘口分桶证据。当时2026-27基础链使用
> `serie_a_tactical_away_shape_v2`，比分 tail/coverage/preserve 已进入专属 strategy，
> 正式 O/U 保持中性。严格回放 49 场：1X2 `61.22%`、Top3 `40.82%`、ECE
> `0.088231`。现行链路见 [`PREDICTION_FLOW_CURRENT.md`](./PREDICTION_FLOW_CURRENT.md)。

> 适用范围：`europe_leagues` 当前正式预测链中的 **Serie A 市场策略层**。本文不是在讲抓取或基础模型，而是说明：在已经接入完整赛季赛果源后，意甲的市场专用规则应该怎么理解、为什么这样配、以及该怎么用。

---

## 1. 这份模型为什么存在

意甲此前的市场规则，最初是基于较小窗口样本（114 / 126 场级别）整理出来的。随着回测口径切换到完整赛季 fixture 结果源后，当前有效样本已经扩大到：

- 完赛 fixture 源：`380` 场
- 实际成功评分样本：`318` 场

对应产物：

- `.okooo-scraper/backtest/serie_a/backtest_results.jsonl`
- `.okooo-scraper/backtest/serie_a/backtest_summary.json`

这意味着：

> 旧规则里不少“看起来很强”的结论，可能只是窗口效应；必须用全赛季口径重做一次策略层，才能把意甲市场建议真正变成稳定的运行规则。

---

## 2. 当前全赛季基线（318 场）

### 胜平负 / 比分 / 大小球基线

- 1X2：`52.5%`
- 大小球：`51.3%`
- 比分 Top1：`10.7%`
- 比分 Top2：`23.0%`
- 比分 Top3：`34.0%`
- 推导亚盘正收益率：`53.9%`
- 去走盘后亚盘正收益率：`56.5%`

### 直接含义

1. 意甲全季基线并不高，很多“全市场都可做”的幻想要放弃。
2. 要想把表现拉起来，关键不是全盘下注，而是**筛结构**。
3. 真正有稳定价值的，是少数盘口/强弱结构，而不是泛化的整联赛逻辑。

---

## 3. 当前强队定义（沿用现有 tier 切分）

为了保证和现有 `market_policy.json` / `domain/market_policy.py` 一致，这一版模型暂时保留当前强队前 7 的切分：

- 国际米兰
- 尤文图斯
- 科莫
- 亚特兰大
- AC米兰
- 罗马
- 那不勒斯

说明：
- 这不是“历史豪门榜”，而是当前项目 `TeamStrengthService` 下的 tier 定义。
- 由于 318 样本的分层分析就是基于这组强队切出来的，第一版全赛季重建先不改强队集合。

---

## 4. 全赛季重建后的核心结论

### 4.1 真正的主轴：强队客场深盘

这是全赛季口径下最稳定的规则。

#### 强队客场 `-1`
- 1X2：`72.2%`
- AH 正收益率：`94.4%`
- 去走盘后：`100.0%`
- Top3：`50.0%`

#### 强队客场 `-1.25`
- 1X2：`75.0%`
- AH 正收益率：`100.0%`
- Top3：`37.5%`

#### 强队客场 `-0.75`
- 1X2：`68.8%`
- AH 正收益率：`75.0%`

**模型含义：**
> 意甲市场层真正值得保留的硬主轴，是“强客深盘优先做 AH”。

---

### 4.2 中下游内战整体偏弱，只保留半球

#### 中下游 `0`
- 1X2：`37.9%`
- AH：`36.0%`

#### 中下游 `0.25`
- 1X2：`37.5%`
- AH：`46.2%`

#### 中下游 `0.5`
- 1X2：`51.5%`
- 大小球：`56.7%`
- Top3：`42.4%`
- AH：`51.6%`

**模型含义：**
> 中下游局不是全盘可做。只有半球保留为选择性规则，平手 / 平半应默认回避。

---

### 4.3 强主深盘不再是盘口主轴

#### 强主 `-1`
- 1X2：`57.1%`
- AH：`42.9%`

#### 强主 `-1.25`
- 1X2：`66.7%`
- AH：`44.4%`

#### 强主 `1.5+`
- 1X2：`68.0%`
- AH：`36.0%`

**模型含义：**
> 强主深盘还能看方向，但盘口兑现差，不应该再作为主推盘口规则。

---

### 4.4 强强对话应系统性降级

#### strong_vs_strong（总体）
- 1X2：`41.2%`
- 大小球：`38.2%`
- Top3：`32.4%`
- AH：`41.2%`

**模型含义：**
> 强强对话不是“高端局”，而是低质量池，应默认 caution/avoid。

### 4.5 当前主链里的意甲 1X2 修正（2026-08 运行态）

全赛季回测继续证明：意甲最伤 1X2 的不是强客深盘，而是**平手/平半的假主强 + 防平盘口**。当前正式链没有把这件事做成通用 tie-bias，而是放在 `domain/inference.py::_apply_draw_confirmation_guard(...)` 里做一个更窄的 `draw bridge`：

- 仅限 `serie_a`
- 仅限 `level_ball` / `level_shallow`
- 仅在 `match_intelligence.market_signals` 已出现 `三盘口画像:draw_guard` / `庄家有防平倾向`，或 review context 已落到 `draw_guarded` 时考虑
- **只有 bridge 真能把 draw 顶到 top1 才提交**，避免扰动后续链路

这一版不是把 winner 直接改成平局，而是让本来死在 `not_draw_top1` 的浅盘防平样本进入既有 `draw_confirmation_guard` 评估链。

### 当前样本内效果（25-26 全赛季）

- 基线：1X2 `51.3%`，平局召回 `11.8%`
- 加入意甲 shallow/ball draw bridge 后：
  - 1X2：`52.2%`
  - 平局召回：`14.1%`
- 2026-08 在既有 O/U review bias 中新增低线保护后：
  - O/U：`52.0% -> 52.9%`
  - 规则形态：仅限 `<=2.25`，且 `over` 只是轻微占优时才做 under 保护

直接含义：
- 这条桥接层是当前意甲正式链里最有效的 1X2 修正之一
- 它主要修的是 `0 / 0.25` 盘的防平样本，不应泛化成全联赛通用 draw promote
- 真正稳的收益区集中在 `level_ball + draw_guarded/draw_market_supported`
- 大小球当前有效补丁也不是广义加大 under shift，而是**低线窄口径 under 保护 + 高线 under 偏置**的双段结构

### 4.6 当前最佳比分调参与停止点（2026-08）

在本轮连续回放里，意甲比分层已经从“只会反复给 `1-1 / 0-0`”推进到一个**可正式保留的第一版**：

- 工程落点不再只依赖 `league_model_profiles.json` 的 `away_shape`，而是新增了 `review_bias_config.json -> score.template_bias_by_league`，并在 `domain/postprocess.py::rerank_top_scores(...)` 中接入
- 当前已验证有效的能力不是单纯 factor 调权，而是 **template bias + coverage priority**：它能在 `serie_a` 客胜深盘场景下，把 `0-2 / 1-2` 从可见尾部真正推到最终 Top3 前列
- 在此基础上，`domain/inference.py` 又增加了意甲客强尾部的 `preserve_scores` / rescue 逻辑，避免 `0-2 / 1-2` 这类尾部分数在最终 `_mix_cross_direction_scores(...)` 里再次被保守模板挤掉

### 当前样本内最优实验版结果（25-26 全赛季 replay）

- 1X2：`53.6%`
- Top1：`13.2%`
- Top3：`34.8%`
- O/U：`52.3%`

与本轮更早的旧快照相比：
- Top1：`11.0% -> 13.2%`
- Top3：`33.6% -> 34.8%`

### 当前分布层的真实结论

已经成功拉起来的：
- `0-2`
- `1-2`
- `1-3`（轻微）

仍未完全解决的：
- `1-1`
- `0-0`
- `2-1`
- `0-3`
- `2-0` 仍有一定误伤，但较前一版已开始回补

### 当前建议

- **当前这版可以先收口为意甲正式第一版比分调参结果**
- 不建议继续用纯 factor 小修小补硬追 `0-3 / 1-3`
- 如果后续还要继续做，重点应转向：
  1. `0-0` 的进一步压缩
  2. `2-0` 的继续回补
  3. 更深尾部（如 `0-3 / 1-3`）的候选池注入 / rescue，而不是继续简单调高 factor

---

## 5. 全赛季版市场规则清单

> 当前生产配置已经落在 `config/market_policy.json` 的 `serie_a` block 中。

### S 级：主轴规则

#### `strong_away_deep`
- 条件：`strong_away` + `1` / `1.25`
- 主推：`ah`
- 次选：`1x2` / `top3`
- 使用原则：全赛季最强结构，优先 AH。

### A 级：高质量次主轴

#### `strong_away_three_quarter`
- 条件：`strong_away` + `0.75`
- 主推：`ah`
- 次选：`1x2`
- 使用原则：仍然强，但低于 away-deep。

### B 级：可做但不应高估

#### `mid_lower_half_ball`
- 条件：`mid_lower_clash` + `0.5`
- 主推：`1x2`
- 次选：`top3` / `over_under` / `ah`
- 使用原则：保留为选择性参与，不是核心主轴。

#### `strong_home_one_quarter`
- 条件：`strong_home` + `1.25`
- 主推：`1x2`
- 次选：`top3`
- 使用原则：只保留方向参考，不当作盘口强规则。

#### `strong_home_one`
- 条件：`strong_home` + `1`
- 主推：`1x2`
- 次选：`top3`
- 使用原则：方向弱优势，盘口收益不足。

### C 级：谨慎观察

#### `strong_away_half_ball`
- 条件：`strong_away` + `0.5`
- 标签：`caution`
- 使用原则：比 baseline 强，但明显弱于 away-deep / away-0.75。

### D 级：默认回避

#### `mid_lower_flat_or_quarter`
- 条件：`mid_lower_clash` + `0` / `0.25`
- 标签：`avoid`

#### `strong_home_three_quarter`
- 条件：`strong_home` + `0.75`
- 标签：`avoid`

#### `strong_home_very_deep`
- 条件：`strong_home` + `1.5+`
- 标签：`avoid`

#### `strong_vs_strong_broad`
- 条件：`strong_vs_strong` + 常见盘口桶（`0`, `0.25`, `0.5`, `0.75`, `1`, `1.25`, `1.5+`）
- 标签：`avoid`

---

## 6. 如何使用这套模型

### 如果你做 1X2
优先级：
1. 强客深盘（次于 AH）
2. 强主 `1.25`
3. 强主 `1`
4. 中下游 `0.5`

### 如果你做 AH
优先级：
1. 强客 `-1`
2. 强客 `-1.25`
3. 强客 `-0.75`
4. 其余大幅降级

### 如果你看比分 / Top3
优先关注：
- 强客深盘
- 中下游 `0.5`
- 强主方向盘只作弱辅助

### 如果你看风险控制
默认回避：
- 中下游 `0` / `0.25`
- 强主 `1.5+`
- 强强对话大多数盘口

---

## 7. 规则落点（代码 / 配置）

### 规则源
- `config/market_policy.json`

### 解析器
- `domain/market_policy.py`

### 运行时接入
- `domain/inference.py`
- `domain/postprocess.py`
- `enhanced_prediction_workflow.py`

### 下游展示 / 执行
- CLI：`app/cli.py`
- Dashboard：`scripts/build_accuracy_dashboard.py`
- Feishu：`feishu_enhanced_cards.py`
- 持久化/回放：`result_manager.py`

---

## 8. 证据来源（当前版本）

### Backtest 结果
- `.okooo-scraper/backtest/serie_a/backtest_results.jsonl`
- `.okooo-scraper/backtest/serie_a/backtest_summary.json`

### 全赛季赛果源
- `serie_a/season_fixtures_understat.json`

### 关键摘要
- 有效样本：`318`
- 旧模型筛选后（当前 full-season rebuild）：
  - selected：`107`
  - excluded：`211`
- selected vs excluded：
  - 1X2：`62.6%` vs `47.4%`
  - O/U：`59.2%` vs `47.3%`
  - Top3：`38.3%` vs `31.8%`
  - AH：`63.8%` vs `48.8%`

这说明：
> 新版全赛季意甲市场模型，仍然能把高质量样本从 baseline 中筛出来，而且主轴仍是强客深盘 AH。

---

## 9. 最后一句话版

> 全赛季版意甲专用模型的核心只有一条：**强队客场深盘（尤其 -1 / -1.25）优先做 AH**；其余所有结构都应围绕这条主轴做弱化、辅助或回避。
