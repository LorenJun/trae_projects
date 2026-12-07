# 联赛模型画像使用说明

> 通用基础画像状态：2026-09-26。画像参数以 `config/league_model_profiles.json` 为准；
> 当前五联赛候选另走独立模型及联合经验层，见[自动交付契约](LEAGUE_TOTALS_RUNTIME.md)。下文
> 2025-26 holdout/replay 数字只保留为历史选型证据。当前完整链与 2026-27 严格验证见
> [`PREDICTION_FLOW_CURRENT.md`](./PREDICTION_FLOW_CURRENT.md)。

---

## 1. 什么是“联赛模型画像”

联赛模型画像（League Model Profile）是**同一个正式联赛代码下**的模型默认参数集合，用于统一管理：

- `xg_strength_weight`
- `lambda_recent_form_weight`
- `strategy_family`
- `profile_id` / `profile_version`（仅作诊断与追踪元数据）

### 重要原则
- **`league_code` 必须保持真实联赛代码**：`premier_league` / `la_liga` / `serie_a` / `bundesliga`
- **不要发明伪联赛代码**（如 `serie_a_v2` / `bundesliga_profile_b`），否则会破坏：
  - SoT 写回
  - result_manager
  - ratings bucket
  - archive 路由
  - CLI 正式语义

---

## 2. 当前配置文件与运行时入口

### 配置文件
- `config/league_model_profiles.json`

### 解析器
- `domain/league_model_profile.py`

### 运行时接线
- `enhanced_prediction_workflow.py`
- `domain/inference.py`
- `domain/team_strength.py`

### 可观测性
当前正式预测结果中会带：
- `league_model_profile`
- `profile_id`
- `profile_version`
- `strategy_family`

Memory / 持久化文本中也会带：
- `画像: <profile_id> v<profile_version>`

---

## 3. 当前各联赛默认画像

| 联赛 | profile_id | xG | λ | strategy_family |
|---|---|---:|---:|---|
| 英超 | `premier_league_high_tempo_press_v2` | 0.12 | 0.32 | `premier_league` |
| 西甲 | `la_liga_low_tempo_draw_v2` | 0.00 | 0.18 | `la_liga` |
| 意甲 | `serie_a_tactical_away_shape_v2` | 0.22 | 0.22 | `serie_a` |
| 德甲 | `bundesliga_high_variance_open_v2` | 0.08 | 0.24 | `bundesliga` |
| 法甲 | `ligue_1_transition_home_volatility_v2` | 0.18 | 0.12 | `ligue_1` |

---

## 4. 当前默认值的证据来源

### 英超
主要依据：
- `.okooo-scraper/backtest/premier_league/backtest_summary.json`
- `.okooo-scraper/backtest/premier_league/season_understat.json`
- `.okooo-scraper/backtest/premier_league/holdout_season_λ.json`

当前 live 配置：
- `xG = 0.12`
- `λ = 0.32`
- `calibration_rho = -0.08`
- `score_rho = -0.02`
- 2026-08 当前代码下重新跑英超 upstream 联合扫描显示：`xg_strength_weight=0.10` + `lambda_recent_form_weight=0.30` 是第一轮最平衡候选，holdout 1X2 提到 45.6%，Top3 29.5%，且 λ 分离度优于旧 live 基线
- 相比纯抬高 xG 到 0.20/0.25，这组更能在不明显伤 1X2 的前提下改善 spread 与 Top3
- full-chain split-rho 仍保持 calibration rho 不动、final score rho `-0.02` 的现有结论
- 后续仍需继续观察英超 live 回归与 Top3 ceiling retention 的联动效果

### 西甲
主要依据：
- `.okooo-scraper/backtest/la_liga/backtest_summary.json`
- `.okooo-scraper/backtest/la_liga/snapshot_profile.json`
- `.okooo-scraper/backtest/la_liga/stage_diagnosis.json`
- `.okooo-scraper/backtest/la_liga/fusion_diagnosis.json`

当前 live 配置：
- `xG = 0.0`
- `λ = 0.18`
- tie-bias 与 O/U 已做专门收敛

#### 当前西甲 live 规则状态（2026-08）
- 当前正式链路中，西甲 **不再保留 `source compensation`**；相关 draw attribution 诊断仍保留在代码里做审计/分析，但不应再被视为当前 live rewrite 规则。
- 当前保留的西甲方向是更保守的 **`false-draw suppression`**：目标是压缩已识别的坏平局簇，而不是继续扩大平局提升面。
- `ultra-near promotion` 在本轮实验后已**回退**，不应当作当前正式规则写入文档、复盘建议或联赛说明。
- 其他联赛本轮无新增正式策略变更；法甲仍以 `draw_top_clear -> runner_up` 为当前保留专项规则，意甲 / 德甲 / 英超保持各自既有画像与策略路径。

### 意甲
主要依据：
- `.okooo-scraper/backtest/serie_a/holdout_season_joint_profiles.json`
- `.okooo-scraper/backtest/serie_a/backtest_summary.json`
- `docs/serie_a_fullseason_market_model.md`

当前 live 配置：
- `xG = 0.22`
- `λ = 0.22`
- 联合画像优于旧的基线默认值
- 当前比分层最佳实验版已经不是纯配置因子微调，而是 **template bias + coverage priority + tail rescue** 的组合；当前 25-26 全赛季 replay 口径下可做到：1X2 `53.6%`、Top1 `13.2%`、Top3 `34.8%`
- 后续若继续意甲比分优化，建议优先压 `0-0`、回补 `2-0`，而不是继续用纯 factor 硬追 `0-3 / 1-3`

### 德甲
主要依据：
- `.okooo-scraper/backtest/bundesliga/holdout_season_joint_profiles.json`
- `.okooo-scraper/backtest/bundesliga/backtest_summary.json`

当前 live 配置：
- `xG = 0.08`
- `λ = 0.24`
- 相比旧 snapshot 证据，更应偏向 λ 而不是继续维持 xG-heavy 默认值

### 法甲
主要依据：
- `.okooo-scraper/backtest/ligue_1/backtest_summary.json`
- `runtime/ligue1_model_adaptation_summary_2026-08-03.md`
- `runtime/five_leagues_shared_optimization_notes_2026-08-03.md`
- `config/market_policy.json`

当前 live 配置：
- `xG = 0.18`
- `λ = 0.12`
- outcome 侧仍保留 `draw_top_clear -> runner_up` 作为当前正式专项规则
- market specialization 已补齐法甲联赛级 block：当前以 **深盘方向优先** 为主轴，`1 / 1.25 / 1.5+` 为主要方向盘区间，其中 `1` 球盘的 Top3 表现最佳；`0.5 / 0.75` 仅作选择性参与，`0 / 0.25` 默认降级，大小球作为辅助市场而非主轴。详见 [`ligue_1_market_model.md`](./ligue_1_market_model.md)

---

## 5. 如何验证当前画像

当前仓库已不包含旧文档曾引用的 `backtest_season_understat.py`、`backtest_league.py`
和 `run_phase_c_holdout.py`。不要继续复制这些失效命令。

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py accuracy --json
python3 -m unittest test_outcome_calibration test_temporal_market_integrity
python3 -m unittest test_bundesliga_strategy test_ligue_1_strategy
```

### 选型原则
当前建议：
1. expanding walk-forward 严格按 `match_date` 截断并隔离同日比赛
2. 先看 Brier / LogLoss，再用 ECE 验收校准
3. 要求 1X2 不回退，再比较 Top3 与 O/U 的覆盖率和 ROI
4. 固定 baseline manifest hash，防止样本漂移造成伪提升

---

## 6. 历史回放与当前验收

- 旧回放脚本与统计产物已从活跃目录清理。
- 最新CLI复算只由 `runtime/latest_accuracy_source.json` 指定，
  校验代码、输入、赛果和重抓原始文件指纹；旧217/390记录仅为历史证据。
- 最新正式与影子模型边界见
  [当前流程](PREDICTION_FLOW_CURRENT.md#7-模型更新与验证边界)。
- 默认值转正仍须按比赛日隔离的 expanding walk-forward 与真实赛前版本滚动验证。

---

## 7. 如何更新正式默认值

只改：
- `config/league_model_profiles.json`

例如：

```json
"serie_a": {
  "profile_id": "serie_a_understat_joint_v1",
  "strategy_family": "standard",
  "xg_strength_weight": 0.25,
  "lambda_recent_form_weight": 0.25
}
```

```json
"bundesliga": {
  "profile_id": "bundesliga_understat_joint_v1",
  "strategy_family": "standard",
  "xg_strength_weight": 0.0,
  "lambda_recent_form_weight": 0.35
}
```

修改后至少重跑：
```bash
python3 prediction_system.py accuracy --json
python3 -m unittest discover -s . -p "test_*.py"
```

---

## 8. 历史 Phase-C 说明

旧 `run_phase_c_holdout.py` 已不在仓库中。本节之后的 2025-26 指标仅用于解释画像来源，
不得作为当前可执行流程。

---

## 9. 最新代码统一基准

截至2026-10-27，393场复算，三盘通过390场。胜平负217/390（55.64%），
前三比分112/390（28.72%）。历史影子复算不代表未来实战胜率。

| 联赛 | 单选命中/有效样本 | 单选准确率 | 前三比分准确率 |
|---|---:|---:|---:|
| 英超 | 41/78 | 52.56% | 28.21% |
| 西甲 | 52/98 | 53.06% | 29.59% |
| 意甲 | 51/80 | 63.75% | 31.25% |
| 德甲 | 35/63 | 55.56% | 15.87% |
| 法甲 | 38/71 | 53.52% | 36.62% |

---

## 10. 推荐的维护顺序

当某个联赛新增完整赛季数据后，建议按以下顺序维护：

1. 固定最新CLI全量复算的样本及代码指纹；只读准确率命令不执行重算
2. 选出候选画像并修改 `league_model_profiles.json`
3. 运行严格 expanding walk-forward
4. 比较 Brier / LogLoss / ECE / 1X2 / Top3 / O-U 覆盖与 ROI
5. 通过定向测试后再跑全量 unittest

---

## 11. 四联赛联合画像结果模板（待英超 / 西甲 holdout 结果填充）

### 11.1 四联赛默认画像总表

| 联赛 | profile_id | xG | λ | strategy_family | 当前状态 |
|---|---|---:|---:|---|---|
| 英超 | `premier_league_live_v1` | 0.10 | 0.30 | `premier_league` | 已落盘；当前 major behavior ownership 已迁入 strategy，进入收口期 |
| 西甲 | `la_liga_live_v1` | 0.0 | 0.20 | `la_liga` | 第一版 schema 保留 |
| 意甲 | `serie_a_understat_joint_v1` | 0.25 | 0.25 | `standard` | 已落盘 |
| 德甲 | `bundesliga_understat_joint_v1` | 0.0 | 0.35 | `standard` | 已落盘 |

### 11.2 四联赛 holdout 对比模板

| 联赛 | baseline 画像 | strict 最优画像 | lenient 候选 | baseline test 1X2 | baseline test Top3 | strict 候选 1X2 Δ | strict 候选 Top3 Δ | strict 候选 Draw Recall Δ | 是否建议更新默认值 |
|---|---|---|---|---:|---:|---:|---:|---:|---|
| 英超 | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 |
| 西甲 | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 |
| 意甲 | 待当前版本验证 | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 待验收 |
| 德甲 | 待当前版本验证 | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 待验收 |

### 11.3 四联赛正式 replay 指标模板

| 联赛 | 1X2 | Top3 | O/U | 市场热门 1X2 | 当前阶段结论 |
|---|---:|---:|---:|---:|---|
| 英超 | 52.56% | 28.21% | 无可行动样本 | 待同口径统计 | 最新代码历史影子 |
| 西甲 | 53.06% | 29.59% | 无可行动样本 | 待同口径统计 | 最新代码历史影子 |
| 意甲 | 63.75% | 31.25% | 无可行动样本 | 待同口径统计 | 最新代码历史影子 |
| 德甲 | 55.56% | 15.87% | 无可行动样本 | 待同口径统计 | 最新代码历史影子 |
| 法甲 | 53.52% | 36.62% | 无可行动样本 | 待同口径统计 | 最新代码历史影子 |

---

## 12. 当前这套体系已经覆盖到什么程度

当前可以认为：
- 英超：已有稳定基线画像，且已接入联合画像候选体系
- 西甲：已有稳定基线画像，且已接入联合画像候选体系
- 意甲：已完成独立画像落盘
- 德甲：已完成独立画像落盘
- 法甲：已基于约 305 场 Understat 数据完成第一版画像落盘（`xG=0.15, λ=0.0`）

也就是说，仓库现在已经具备：

> **按联赛独立画像管理默认模型，并用 understat holdout + 市场 replay 双验证来更新默认值**

这已经不是试验，而是当前正式维护流程的一部分。
