# 比分模板新 Schema 适用性结论（2026-08）

> 适用范围：`europe_leagues` 当前正式预测链中的比分模板调权 / coverage priority / tail rescue 实验结论。本文回答的不是“比分怎么调”，而是：**哪些联赛适合接这套新 schema、哪些联赛暂时不适合、后续该怎么推进。**

---

## 1. 这份结论为什么需要单独写

本轮工作并不只是做了几次配置调参，而是实际完成了三件事：

1. 给 `review_bias_config.json` 新增了按 **联赛 + 盘口桶 + 预测方向** 控制比分模板的 schema
2. 在 `domain/postprocess.py::rerank_top_scores(...)` 里接入了 `template bias + coverage priority`
3. 在 `domain/inference.py` 里给意甲客强尾部增加了保留 / rescue 逻辑，避免 `0-2 / 1-2` 这类尾部分数在最终 `_mix_cross_direction_scores(...)` 中再次被挤掉

做完以后，最重要的问题已经从“怎么写 schema”转成了：

> **哪些联赛真的适合接这套 schema，哪些联赛会和现有规则冲突。**

因此需要一份单独结论，把当前实验阶段的“适用性边界”写清楚。

---

## 2. 当前实验结论总表

| 联赛 | 是否建议接新 schema | 当前结论 | 说明 |
|---|---|---|---|
| 意甲 | **是** | 已验证有效，可保留当前版本 | `template bias + coverage priority + tail rescue` 已带来正向收益 |
| 法甲 | **有限支持** | 能接，但当前收益不稳定 | 能改变局部排序，但整联赛收益尚未稳定放大 |
| 英超 | **暂不建议** | 已试验后回退 | 当前已有英超专用规则较多，直接叠加 schema 容易冲突 |
| 西甲 | **是（第一版）** | 第一版接入有效，第二轮过调 | 第一版带来正向整体结果，继续加码反而开始伤 Top3 |
| 德甲 | **待评估** | 暂未继续推进 | 现有德甲深盘 / 大尾部规则较强，直接叠加需谨慎 |

---

## 3. 意甲：当前最适合接新 schema 的联赛

### 当前工程落点

- `review_bias_config.json -> score.template_bias_by_league.serie_a`
- `domain/postprocess.py::rerank_top_scores(...)`
- `domain/inference.py` 中意甲客强尾部的 `preserve_scores` / `tail rescue` 路径

### 当前已验证有效的能力

1. **template bias**
   - 按 `serie_a + 0.75/1/1.25 + 客胜` 调整 `1-1 / 0-0 / 0-2 / 1-2 / 0-3 / 1-3`
2. **coverage priority**
   - 当 `preferred_scores` 进入候选池后，优先把 `0-2 / 1-2` 顶进最终 Top3
3. **tail rescue**
   - 在 `inference.py` 的最终混合前，把意甲客强尾部候选保留下来，避免被保守模板挤掉

### 当前样本内结果（25-26 全赛季 replay）

当前最佳实验版：
- 1X2：`53.6%`
- Top1：`13.2%`
- Top3：`34.8%`
- O/U：`52.3%`

相对更早的旧快照：
- Top1：`11.0% -> 13.2%`
- Top3：`33.6% -> 34.8%`

### 已成功拉起来的比分
- `0-2`
- `1-2`
- `1-3`（轻微）

### 仍未完全解决的
- `1-1`
- `0-0`
- `2-1`
- `0-3`
- `2-0` 一度被误伤，但已开始回补

### 当前建议
> **意甲是当前最适合接这套 schema 的联赛，但当前最佳停止点是“第二阶段 strategy overlay 版本”。**
>
> 换句话说：
> - `template bias + coverage priority + tail rescue candidate` 已证明有效
> - 进一步把 preserve 决策完全迁到 strategy 虽然架构上可行，但当前 replay 会轻微回退
> - 因此当前最优版本应保留“独立后置 score 决策 + 共享 preserve 执行”的平衡态

---

## 4. 法甲：schema 能接，但暂时不值得继续加码

### 当前工程落点

- `review_bias_config.json -> score.template_bias_by_league.ligue_1`
- `domain/postprocess.py::rerank_top_scores(...)`

### 当前观察到的现象

法甲场景下，新 schema 已经能让：
- `1-0`
- `2-0`
- 某些深盘主胜比分
在单场 rerank 里进入最终 Top3

但整联赛 replay 没有稳定给出足够强的收益提升：
- 局部排序能动
- 联赛级收益放大不明显
- 第二轮加重调参后收益没有继续变好

### 当前建议
> **法甲可以保留 schema 能力，但暂时不建议继续加码调参。**

更合理的做法是：
- 保留当前已接好的能力
- 暂停进一步放大力度
- 等后续有更清晰的 bucket 级收益证据再继续

---

## 5. 英超：当前不适合直接叠加新 schema

### 不是因为英超不重要
而是因为英超当前本来就已经有较强的专用比分逻辑：

- `score-home-open-coverage-priority`
- `score-home-open-clean-sheet-preference`
- `score-premier-home-ceiling-retention`
- `score-premier-draw-zero-zero-retention`
- 以及现有 preserve / lock 逻辑

### 实验结果说明了什么
在英超 `1.5+` 强主深盘场景里，当前已有逻辑本来就能较稳定地产出：
- `2-1`
- `3-0`
- `3-1`

但当新 schema 直接叠上去时，会和这些既有规则冲突，导致：
- 旧规则想保 `3-0`
- 新 schema又想压 `1-1`
- 最终在排序 / preserve 上互相打架

实验中甚至出现过：
- `3-1`
- `0-0`
- `1-1`

这种明显不理想的组合，因此该试验已回退。

### 当前建议
> **英超当前不建议直接接新 schema。**

如果后续要继续做英超，应该先做：
- 现有规则冲突梳理
- 再决定是否保留旧规则、让新 schema 接管部分逻辑

而不是直接叠加。

---

## 6. 西甲 / 德甲：当前建议是先做评估，不急着接

### 西甲
西甲当前已有：
- 强主深盘方向主轴
- 强客锐利 AH 补充
- 更保守的 `false-draw suppression`
- `score-la-liga-shallow-draw-template-rebalance`

本轮已经完成第一版接入，并得到较清晰的结果：
- 第一版 schema 有效，能改善整体 1X2 / O-U，而不会明显打坏原有结构
- 但西甲不像意甲那样适合多轮深挖；第二轮继续压 `0-0 / 1-1` 后，Top3 从 `36.7%` 掉到 `36.1%`

因此当前最合适的定位是：
> **西甲适合接新 schema，但当前最佳停止点就是第一版。**

也就是说：
- 可以保留第一版结果
- 暂时不建议继续加码
- 如果后续还做，只应围绕 `0.5 + 主胜` 和 `1.25 + 主胜` 做很小幅的微调

### 德甲
德甲当前已有：
- deep favorite ceiling relief
- away tail relief
- 现成的大尾部 / under-guard / conservative_scores 体系

前面已经验证过：
- 仅用 config 因子去“再强化德甲尾部”容易过调

因此德甲后续若继续做，更适合先评估：
- 是否需要把已有德甲专用逻辑抽象成统一 schema
而不是直接叠新层。

### 当前建议
> **西甲 / 德甲都不该现在直接复制意甲方案。更合理的是先做规则冲突梳理与小样本试探。**

---

## 7. 当前最终收口建议

### A. 正式保留

#### 意甲
- 保留当前最佳版本
- 已可视为第一版正式实验结果
- 当前最佳停止点：**第二阶段 strategy overlay 版本**
- 当前工程形态：`template bias + coverage priority + tail rescue candidate`（保留共享 preserve 执行）

#### 西甲（第一版）
- 保留当前第一版结果
- 不建议继续推进第二轮加码
- 当前工程形态：`template bias + coverage priority`

### A.1 解耦骨架当前已完成到哪里

- `domain/league_strategies/*` skeleton 已接入
- `postprocess.py` 已通过 strategy wrapper 路由 `rerank_top_scores(...)`
- `inference.py` 已把 `league_strategy` 写入 `realtime.context_applied`
- 最终 prediction result 已暴露 `league_strategy` 字段，说明联赛策略元信息已经进入统一输出协议
- 当前真正开始接管后置 score 决策的联赛为：
  - `serie_a`
  - `la_liga`
  - `ligue_1`
- 其中：
  - `serie_a` 当前最佳停点是 **第二阶段 strategy overlay 版本**
  - `la_liga` 当前最佳停点是 **第一版 schema**
  - `ligue_1` 当前已接入 strategy overlay，但收益不稳定，仍维持“保留能力但暂停”的结论
- `bundesliga` 当前仍主要停留在 metadata / legacy-backed 状态
- `premier_league` 已进入收口期：major behavior ownership 已迁入 strategy，当前主要剩 shared orchestration / diagnostics / 命名桥接清理

### B. 保留能力，但暂停继续调参

#### 法甲
- 保留当前已接好的 schema 能力
- 暂停进一步放大力度
- 等未来有更清晰的 bucket 级收益证据再继续

### C. 当前不建议继续接入

#### 英超
- 当前 major score rerank / preserve ownership 已迁入 strategy
- 试验已证明“直接叠新 schema”不是正确路径；更合理的是先完成 shared orchestration / diagnostics 收口
- 后续若继续，重点应是 shared control-flow 与命名桥接清理，而不是再叠加新的比分 schema

### D. 继续评估，不急着落地

#### 德甲
- 当前已有 deep favorite / away tail / under-guard 等成熟专用逻辑
- 不建议在没有更清晰收益证据前继续叠加第二层 schema

---

## 8. 下一次再打开这条线的条件

### 意甲
- 当需要进一步压 `0-0`
- 或继续回补 `2-0`
- 或明确引入更深尾部（`0-3 / 1-3`）候选池注入时

### 西甲
- 当需要围绕 `0.5 + 主胜` / `1.25 + 主胜` 做非常小幅微调时
- 且前提是不能牺牲当前第一版已经拿到的整体 1X2 / O-U 收益

### 法甲
- 当后续能证明 schema 不只是改变局部排序，而是能稳定放大联赛级收益时

### 英超
- 只有在完成现有专用规则冲突梳理后，才建议重新打开

### 德甲
- 只有在证明现有专用逻辑无法覆盖当前大尾部问题时，才建议重新评估是否接统一 schema

---

## 9. 一句话总结

**当前这套“比分模板新 schema”已经跑清楚边界：意甲可正式保留，西甲第一版可保留，法甲保留能力但暂停，英超 major behavior ownership 已迁入 strategy 并进入收口期，德甲继续评估。**

> 补充说明：当前联赛解耦骨架已经接入主链，`league_strategy` 元信息已能进入 runtime 与最终 prediction result，但真正开始接管行为的仍主要是 `serie_a` / `la_liga` 的后置 score 决策层。
