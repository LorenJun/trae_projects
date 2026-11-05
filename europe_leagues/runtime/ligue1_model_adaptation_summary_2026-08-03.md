# 法甲模型适配阶段性总结（2026-08-03）

> **当前状态注记（后续代码收敛）**：本文是法甲专项适配的阶段性总结，保留当时的实验和选型过程。当前正式状态仍以法甲 `draw_top_clear -> runner_up` 为保留规则；本轮西甲相关实验（如 `source compensation` 移除、`false-draw suppression` 保留、`ultra-near promotion` 回退）不改变本文关于法甲最终保留规则的结论。文中列出的其他实验脚本继续视为历史探索记录，而非新增 live 规则。

## 一、当前结论概览

本轮法甲适配工作的最终结论：

1. **法甲不是“未接入联赛”问题**，而是**已在正式主链中接入，但需要联赛级 outcome 规则精修**。
2. 当前最有效且已正式落地主链的法甲专项规则是：
   - **`draw_top_clear -> runner_up`**
   - 并带有安全过滤：**命中 `fragile_home_outcome_review_present` 时跳过**。
3. 该规则在当前 80 场诊断样本的 `draw_top_clear` 桶中实现：
   - `improved_cases = 2`
   - `worsened_cases = 0`
   - `baseline_false_draw = 14 -> implemented_false_draw = 10`
4. 其余法甲剩余误判桶（例如 `fragile_home_draw_top_clear`、`medium_strong_home_clear_top`）目前**尚未找到同样干净、稳定、值得正式落地的第二条规则**。

---

## 二、已确认的基础事实

### 1. 主链接入状态
法甲 `ligue_1` 已进入正式主链：
- CLI
- SoT 持久化
- result sync
- archive / accuracy
- RAG / review_bias / postprocess 相关配置

### 2. 数据规模
在本轮诊断中，法甲真实可回放样本量为：
- **305 场** completed fixture + snapshot 可回放样本

### 3. 主要误判桶
在 80 场法甲样本切片中，`outcome bucket` 诊断显示：
- `draw_top_clear` 是最危险的误判桶
- `home_clear_top` 次之，但当前没有找到可安全落地的补充规则

---

## 三、已完成的工程工作

### 1. 回归测试补齐
已补并通过：
- `test_prediction_persistence.py`
- `test_result_sync.py`
- `test_result_manager.py`
- `test_cli_persistence.py`
- `test_ligue1_player_assets.py`

### 2. 法甲辅助资产对齐
已完成：
- `player_manager.py` / `generate_player_data.py` 与当前 SoT 18 队名单对齐
- 删除旧空壳 players 文件：
  - `克莱蒙.json`
  - `特鲁瓦.json`
  - `蒙彼利埃.json`

### 3. 法甲主链规则演进
已完成并验证：
- `draw_top_clear -> runner_up` 规则接入 `InferencePipelineService._apply_draw_confirmation_guard()`
- league strategy policy 中增加法甲专属策略参数：
  - `ligue1_draw_top_clear_runner_up_enabled`
  - `ligue1_draw_top_clear_runner_up_take`
  - `ligue1_draw_top_clear_runner_up_min`
  - `ligue1_draw_top_clear_draw_runner_gap_min`
  - `ligue1_draw_top_clear_draw_runner_gap_max`
  - `ligue1_draw_top_clear_skip_fragile_home`

---

## 四、关键实验与结果

### 实验 A：法甲 `draw_top_clear` 桶级 rewrite
只针对 `draw_top_clear` 桶，对比：
- `draw -> home`
- `draw -> away`
- `draw -> runner_up`

结果：
- `draw -> runner_up` 明显优于固定改主或改客
- 在 19 场 `draw_top_clear` 样本上：
  - `prediction_changed_cases = 6`
  - `improved_cases = 3`
  - `worsened_cases = 0`
  - `false_draw: 14 -> 8`

### 实验 B：更贴近主链接入点的 runner-up 原型验证
把上述规则放入更接近 `draw_confirmation_guard` 的原型层：
- 仍有改善
- 但出现 1 个误伤样本

### 实验 C：runner-up 安全门扫描
扫描参数：
- `take`
- `runner_up_min`
- `draw_runner_gap_max`

最佳组合：
- `take = 0.04`
- `runner_up_min = 0.28/0.30`
- `draw_runner_gap_max = 0.08`

### 实验 D：误伤过滤精修
额外过滤：
- `fragile_home_outcome_review_present`

最终实现后结果：
- `rule_applied_cases = 4`
- `improved_cases = 2`
- `worsened_cases = 0`
- `baseline_false_draw = 14 -> implemented_false_draw = 10`

---

## 五、暂不建议继续落地的方向

### 1. `fragile_home_draw_top_clear` 子桶
已做专项实验：
- 试过 `draw -> away`
- 没有形成稳定 `improved`
- 本质更像把错法从“平局”换成“客胜”

结论：**暂不建议落地第二条子桶规则**。

### 2. `medium_strong_home_clear_top` 子桶
已做专项实验：
- 试过轻量 `home -> draw`
- `0.02/0.03` 无效果
- `0.04` 出现误伤，且无改善

结论：**暂不建议落地第二条子桶规则**。

---

## 六、当前推荐保留的正式规则

### 法甲规则（当前版本）
在 `draw_confirmation_guard` 阶段：

- 若样本属于法甲 `draw_top_clear`
- 且 runner-up 足够强、draw 对 runner-up 的领先在安全窗口内
- 且不属于 `fragile_home` 风险模式

则执行：
- **`draw -> runner_up`**

当前最关键参数：
- `take = 0.04`
- `runner_up_min = 0.30`
- `draw_runner_gap_min = 0.03`
- `draw_runner_gap_max = 0.08`
- `skip_fragile_home = true`

---

## 七、后续建议

### 推荐优先级 1：先收口，不继续加第二条规则
当前最优策略是：
- 保留已落地的 `draw_top_clear -> runner_up`
- 暂不继续推进 `fragile_home_draw_top_clear` / `home_clear_top` 的第二规则

### 推荐优先级 2：若后续继续法甲，优先做“结算验证”而不是新规则
建议后续关注：
- 更长时间窗口上的法甲真实赛果验证
- 这条规则的稳定性与 false draw 改善幅度是否持续存在

### 推荐优先级 3：切到其他联赛或其他桶
因为法甲本轮的高价值工作已基本完成。

---

## 八、相关诊断脚本（本轮新增/使用）

- `diag_ligue1_draw_follow_sample.py`
- `diag_ligue1_draw_follow_coverage.py`
- `diag_ligue1_draw_follow_relaxed_experiment.py`
- `diag_ligue1_home_edge_trim_funnel.py`
- `diag_ligue1_home_edge_trim_relaxed_experiment.py`
- `diag_ligue1_balanced_home_case_sample.py`
- `diag_ligue1_stage_snapshots.py`
- `diag_ligue1_follow_blockers_after_home_edge_trim.py`
- `diag_ligue1_draw_top1_promotion_experiment.py`
- `diag_ligue1_home_to_away_direct_experiment.py`
- `diag_ligue1_outcome_rewrite_experiment.py`
- `diag_ligue1_outcome_rewrite_narrow_experiment.py`
- `diag_ligue1_outcome_rewrite_grid_search.py`
- `diag_ligue1_draw_top_clear_experiment.py`
- `diag_ligue1_draw_top_clear_runner_up_prototype.py`
- `diag_ligue1_draw_top_clear_runner_up_guarded.py`
- `diag_ligue1_draw_top_clear_post_implementation_eval.py`
- `diag_ligue1_remaining_false_draw_buckets.py`
- `diag_ligue1_home_clear_top_bucket.py`
- `diag_ligue1_medium_strong_home_clear_top_experiment.py`
- `diag_ligue1_fragile_home_draw_top_clear_experiment.py`
- `diag_ligue1_draw_top_clear_runner_up_refine.py`
- `diag_ligue1_draw_top_clear_runner_up_guard_grid.py`

---

## 九、一句话总结

**法甲这轮适配的核心成果不是“再加很多规则”，而是通过大量诊断和实验，确定并落地了一条真正有效、且已做误伤过滤的专项规则：`draw_top_clear -> runner_up`。**
