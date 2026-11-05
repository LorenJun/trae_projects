# 意甲 away_big 比分尾部优化总结（2026-08）

> 适用范围：`europe_leagues` 当前正式预测链中的 **Serie A away_big（0-2 / 0-3 / 1-3 类）比分尾部优化**。
> 本文只总结这轮实验的**数据结论、保留改动、回退改动**，不展开全部调参细节。

---

## 1. 这轮优化要解决什么问题

意甲 `away_big` 样本里，长期存在一个很具体的问题：

- 1X2 方向经常已经打到 `客胜`
- 但 `top_scores` 仍被 `1-1 / 0-0 / 1-0` 这类低风险模板占住
- 真正的 away tail（`0-2 / 1-2 / 0-3 / 1-3`）进不来，或进来后又在最后一步被洗掉

因此本轮工作的目标不是重做整套意甲模型，而是回答两个更窄的问题：

1. **能不能把 away tail 稳定带回 top3？**
2. **能不能在不伤 1X2 的前提下，把部分 `1-2` 再分流成 `0-2 / 0-3`？**

---

## 2. 这轮实际验证过的两条路线

### 路线 A：下游 score-tail / score-rerank 优化

涉及文件：
- `domain/postprocess.py`
- `domain/inference.py`（cross-direction score mixing 保留 candidate）
- `diag_serie_a_away_big_tail.py`

核心思路：
- 让意甲 away tail 进入 `top_scores`
- coverage candidate 不在最后一步被全局低比分模板冲掉
- 在 very narrow 的 clean-sheet 场景里，把部分 `1-2` 分流成 `0-2 / 0-3`

### 路线 B：上游 λ clean-sheet share tilt 实验

实验过但最终回退。

涉及文件（已回退）：
- `domain/inference.py` 上游 `serie_a_clean_sheet_lambda_shift`
- `config/league_model_profiles.json` 中 `clean_sheet_lambda_adjustment`

核心思路：
- 在 very narrow 的意甲 away-upset / low-total / under-like 场景里
- 轻压 `home_lambda`、轻提 `away_lambda`
- 试图从 raw λ 层改善 `1-1 / 0-0 / 1-0` 过重的问题

---

## 3. 数据结论

### 3.1 下游 score-tail 路线：有明确收益，保留

在 `away_big` 子集上，当前这轮下游改动把结果从：

- `top3_exact_hit = 2 / 51 = 3.9%`
- `pure_tail_missing = 18`

提升到：

- `top3_exact_hit = 3 / 51 = 5.9%`
- `pure_tail_missing = 13`

这说明下游链真正完成了两件事：

1. away tail 重新回到 `top3`
2. 一部分 `1-2` 开始向 `0-2 / 0-3` 分流

### 3.2 上游 λ 路线：不具备保留价值，回退

上游 λ 强参数版确实带来：
- `avg_away_share` 上升
- `strong_away` / `away_big` 子集的 share 更高

但同时出现：
- `direction_correct: 36 -> 35`
- 1X2 方向稳定性下降

随后把参数收窄后：
- 方向回到原水平
- 但 `top3_exact_hit` 没有继续提升
- share 改善也基本消失

**结论：**
- 强参数：有提升，但伤方向
- 弱参数：不伤方向，但没有额外收益
- 因此，上游 λ 不是当前这轮最优主方向

---

## 4. 当前保留的正式结论

### 保留

#### A. 下游比分尾部规则
保留 `domain/postprocess.py` 中与意甲 away tail 相关的有效规则，包括：
- away-tail 相关 rerank
- clean-sheet-tail narrow rebalance
- zero-three-tail push

#### B. cross-direction mixing 中的 candidate 保留逻辑
保留 `domain/inference.py` 中对意甲客胜 tail candidate 的保留，避免 rerank 生成的 `1-2 / 0-2` 在最后一步又被全局 `1-1 / 0-0` 冲掉。

#### C. 诊断脚本
保留并继续使用：
- `diag_serie_a_away_big_tail.py`
- `diag_lambda_share_serie_a.py`

---

## 5. 当前明确不保留的内容

### 上游 λ clean-sheet 实验
以下内容已证明不应作为当前正式方案保留：
- `domain/inference.py` 中的意甲 clean-sheet λ shift
- `config/league_model_profiles.json` 中对应的实验配置
- 仅为上游 λ 实验新增的测试与诊断接线

原因很简单：
- 当前数据不支持其带来额外净收益
- 保留实验代码只会增加维护成本与误用风险

---

## 6. 剩余问题如何理解

当前 remaining miss 的结构，已经不是“away tail 完全没有”，而是：

- tail 已经开始进 `top3`
- 但 `1-1` 仍然偏顽固
- 一些场次虽然从 `1-1 / 0-0 / 1-0` 变成了 `1-2 / 0-1 / 0-2`
- 还没能稳定打到真实 exact score

这说明当前阶段已经从“结构缺失”进入“细节排序”阶段。

---

## 7. 下一步建议

如果后续还继续优化意甲 away_big：

### 推荐
- 继续以 `diag_serie_a_away_big_tail.py` 做定向观察
- 只在下游 score-tail 层做 very narrow 的增量修正

### 不推荐
- 再次扩大到上游 λ
- 做更大范围的 `1-1` 全局压制
- 把当前窄规则外推到更多联赛 / 更多盘口层级

---

## 8. 一句话总结

**这轮意甲 away_big 优化，最终数据支持的是：保留下游 score-tail 改动，放弃上游 λ 实验。**
