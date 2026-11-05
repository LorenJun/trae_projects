# 联赛独立线路改造状态表（2026-09-26）

> 适用范围：`europe_leagues` 当前五大联赛的独立策略线路改造进度。本文不讨论单场预测结论，而是回答：**每个联赛现在在架构上改到哪一步了、当前最优停点是什么、接下来该不该继续推。**

---

## 1. 为什么需要这张状态表

经过多轮 market model / score schema / coverage priority / tail rescue 实验后，五大联赛已经不再适合用一句“继续优化”来描述当前状态。

当前更准确的事实是：

- 有的联赛已经跑出可正式保留的版本
- 有的联赛只适合停在第一版
- 有的联赛只能保留能力，不能继续加码
- 有的联赛当前根本不适合直接接新 schema

因此需要一张**架构状态表**来统一回答：

1. 每个联赛当前在哪个迁移阶段
2. 当前最佳停点在哪里
3. 下一步最合理的动作是什么

---

## 2. 迁移阶段定义

| 阶段 | 含义 |
|---|---|
| Phase 1 | 策略骨架接入：`league_strategies/*`、`postprocess` wrapper、`inference` 透传 `league_strategy` |
| Phase 2 | 联赛后置 score 决策接管：`template bias` / `coverage priority` / `tail rescue candidate` 进入联赛 strategy |
| Phase 3 | preserve 决策接管：联赛 strategy 决定 `preserve_scores`，共享主链只执行 `_mix_cross_direction_scores(...)` |
| Phase 4 | legacy 清理：从共享主链删除该联赛专用分支，真正完成独立线路 |

---

## 3. 当前总状态表

| 联赛 | 当前迁移阶段 | 当前最佳停点 | 当前状态结论 | 下一步建议 |
|---|---|---|---|---|
| 意甲 | Phase 3 | **正式保留** | policy、比分 overlay、tail/coverage 与 strategy-owned preserve 已接管 | 继续滚动验证，不扩规则面 |
| 西甲 | 已到 Phase 2 | **第一版最佳版** | 第一版 schema 有效，第二轮加码已过调 | 停在第一版，不继续推第二轮 |
| 法甲 | 已到 Phase 2 | **paused 版** | strategy overlay 已接，但联赛级收益未稳定放大 | 保留能力，暂停继续调参 |
| 英超 | Phase 3+ | **进入收口期** | policy、outcome plan、完整 score rerank 与 preserve 已迁入 strategy | 清理 shared executor/diagnostic 残留，不新增宽规则 |
| 德甲 | outcome strategy active / score schema disabled | **窄规则验证期** | 高方差 policy 与客强浅盘平局例外已接管；比分仅保留窄 Top3 覆盖 | 保持窄规则，继续积累新赛季样本 |

---

## 4. 当前哪些联赛已经真正开始接管行为

### 已开始接管后置 score 决策的联赛
- `serie_a`
- `la_liga`
- `ligue_1`
- `premier_league`

### outcome policy 已独立、score schema 仍关闭的联赛
- `bundesliga`

### 当前统一协议层已经做到的事
- `domain/league_strategies/*` skeleton 已接入
- `domain/postprocess.py` 已通过 strategy wrapper 路由 `rerank_top_scores(...)`
- `domain/inference.py` 已把 `league_strategy` 写入 `realtime.context_applied`
- 最终 prediction result 已暴露 `league_strategy` 字段

这意味着：

> **联赛解耦已经不是纯方案，而是已经进入真实代码与统一输出协议。**

---

## 5. 各联赛当前最优停点

### 意甲
- 当前最佳停点：**Phase 3 正式版**
- `template bias + coverage priority + tail rescue + strategy-owned preserve` 已在代码中启用。
- 2026-27 严格回放：1X2 `61.22%`，Top3 `40.82%`；正式 O/U 维持中性。

### 西甲
- 当前最佳停点：**第一版 schema**
- 原因：
  - 第一版带来正向整体结果
  - 第二轮继续压 `0-0 / 1-1` 后 Top3 从 `36.7%` 掉到 `36.1%`

### 法甲
- 当前最佳停点：**保留能力但暂停**
- 启用 cutoff-safe 门控感知 Top1 校准，保持方向不变。
- 2026-27 严格回放：1X2 `75.00%`，Top3 `47.73%`，ECE `0.161600`。

### 英超
- 当前最佳停点：**进入收口期**
- 原因：
  - `policy / full rerank / preserve` 已迁入 `PremierLeagueStrategy`
  - `home_draw_relief / away_support / balanced_away_floor / away-follow-through / skip_tie_force` 等 major outcome plan ownership 已迁入 strategy
  - 当前剩余 blocker 已不再是“能不能接 schema”，而是 shared inference control-flow 与少量 executor / diagnostics 残留的收口
  - 冲突与边界已整理成独立文档：`premier_league_strategy_conflict_map.md`、`premier_league_strategy_extraction_boundary.md`

### 德甲
- 当前最佳停点：**高方差 outcome + 窄 Top3 覆盖**
- 2026-27 严格回放 Top3 `16.67%`，尚无证据支持打开通用比分 schema。

---

## 6. 下一步优先级

### P0：固定当前最优结果
1. 意甲保持当前 Phase 3 正式版
2. 西甲停在第一版最佳版
3. 法甲保留能力但暂停

### P1：架构治理
4. 保留 `league_strategy` 输出层可见性
5. 让 rollout 状态文档成为后续唯一真相源

### P2：后续收口与清理
6. 英超 shared control-flow / executor 残留收口
7. 德甲保持窄规则并积累样本

---

## 7. 什么时候再打开这条线

### 意甲
- 需要进一步压 `0-0`
- 或继续回补 `2-0`
- 或明确想追 `0-3 / 1-3` 的更深尾部时

### 西甲
- 只在 `0.5 + 主胜` / `1.25 + 主胜` 上做非常小幅微调
- 且前提是不牺牲当前第一版已经拿到的 1X2 / O-U 收益

### 法甲
- 只有在后续能证明 schema 不只是改变局部排序，而是能稳定放大联赛级收益时

### 英超
- 只有在完成现有专用规则冲突梳理后，才建议重新打开

### 德甲
- 只有在证明现有专用逻辑无法覆盖当前大尾部问题时，才建议重新评估是否接统一 schema

---

## 8. 一句话总结

**五大联赛均已具备独立 strategy：英超与意甲进入 Phase 3+，西甲/法甲保留已验证 overlay，德甲启用 outcome policy 但关闭通用 score schema；后续只允许严格 walk-forward 证据支持的窄改动。**
