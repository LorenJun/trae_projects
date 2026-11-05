# 足球预测分析系统知识库更新（第七版）

## 📌 最新流程更新（2026-07-21 v3.4 特征工程专项二期：真实 xG/xGA 破队力矩阵拍平）

### 病根定位（承接德甲比分/1X2 瓶颈诊断）

德甲比分 Top-3 仅 28.3%（五大联赛最低）、主胜方向 ROI -7.4%。深挖 [team_strength.py](file:///Users/bytedance/trae_projects/europe_leagues/domain/team_strength.py) 发现：全项目 `market_value` 恒为 0，队力走 `_strength_from_signal` **联赛内百分位映射** `attack = defense = 0.6 + pct*0.8` —— **xG 量级被丢弃只留排序，且 attack 恒等于 defense**（无独立防守刻画）。这正是 λ 无区分度、比分塌缩、强队主胜被低估的直接机制。

### 引入真实 xG/xGA（per-league 隔离）

- **数据源**：understat `getLeagueData/<League>/2025` 端点（[fetch_understat_team_xg.py](file:///Users/bytedance/trae_projects/europe_leagues/fetch_understat_team_xg.py)），`teams[*].history` 逐场携带 xG/xGA/date。五联赛 96 队全覆盖，落盘 `<league>/team_xg_understat.json`（含逐场 history + 赛季累计均值）。EPL 队名映射补进 [sync_other_leagues_players_from_understat.py](file:///Users/bytedance/trae_projects/europe_leagues/sync_other_leagues_players_from_understat.py)。
- **融合机制**（team_strength.py `_apply_xg_blend`）：`attack = base*(1-w) + (xG-for/联赛均) *w`，`defense = base*(1-w) + (xGA/联赛均)*w`。attack 由 xG-for、defense 由 xGA **各自独立驱动**，破 attack==defense 拍平。比值截断 [0.6,1.6]，样本 <5 场回退纯分位，缺数据无噪声。per-league 权重 `XG_STRENGTH_WEIGHT_BY_LEAGUE`。
- **选型工具**：[sweep_team_xg_lambda.py](file:///Users/bytedance/trae_projects/europe_leagues/sweep_team_xg_lambda.py)（镜像 recent_form sweep，final 口径全量，1X2 零回退硬约束）。

### 选型结果（final 口径全量 sweep）

| 联赛 | 选定 w | 1X2 | 平局召回 | 比分Top-3 | 结论 |
|------|-------|-----|---------|----------|------|
| **德甲** | **0.25** | 56.5→**63.0%** (+6.5pp) | 45.5→**63.6%** (+18pp) | 28.3% 持平 | ✅ 大幅提升 |
| 西甲 | 0 | -4~6pp ❌ | — | — | xG 与近期λ双重计入,拒绝 |
| 英超 | 0 | -3.5~5pp ❌ | — | — | 同上,拒绝 |
| 法甲 | 0 | 持平 | 持平 | ±1场噪声 | 无稳定增益,不加旋钮 |

**德甲 1X2 分方向 ROI（决定性）**：总 ROI **+22.7% → +46.5%（翻倍）**，且**修复了唯一亏损方向**——主胜 -7.4%→+6.4%、平局 +76%→+91.8%、客胜 +34.9%→+62.6%。磁盘复核 62.2%（28/45），西甲/英超/法甲零回退。

**核心 Lesson**：
- **xG 恰好只在近期λ权重=0 的德甲见效**，在已有近期λ的西甲(0.20)/英超(0.35)反而冲突（双重计入进球量级致 1X2 回退）。这**反向验证 v3.2 判断**——德甲瓶颈在队力矩阵（attack=defense 拍平）而非 λ 波动，真实 xGA 精准补足独立防守刻画。
- 德甲**比分 Top-3 仍 28.3% 未动**：xG 提升的是 1X2/方向收益，比分层天花板另有其因（低进球联赛的高熵），非 attack/defense 可解。诚实保留。
- 稳定平台 0.2~0.3 择中取 0.25，非单点过拟合。

---

## 📌 最新流程更新（2026-07-21 v3.3 四联赛收益优先重扫：ROI 驱动而非准确率）

### 四联赛（西甲/法甲/德甲/英超）25-26 数据模型预测优化

**方法**：磁盘配置（v3+v3.1+v3.2 λ）下 backtest_league 建四联赛三维度基线，再用 backtest override + 内存 override 做 O/U shift sweep、tie_bias 模式扫、1X2 平注真实终盘欧赔结算（EV/ROI）。

**四联赛基线（final 口径）**：

| 联赛 | 1X2 | vs市场 | O/U | vs市场 | 平局召回 |
|------|-----|-------|-----|-------|---------|
| 西甲 | 47.8% | 56.5% | 57.1% | 54.8% ✅ | 80% |
| 英超 | 57.1% ✅ | 50.0% | 55.8% | 53.8% ✅ | 47.1% |
| 德甲 | 55.6% ✅ | 51.1% | 61.4% | 65.1% | 45.5% |
| 法甲 | 50.0% ✅ | 47.7% | 52.5% | 57.5% | 21.4% |

**决定性发现（1X2 平注 ROI，真实终盘欧赔）**：

| 联赛 | 总ROI | 主胜 | 平局 | 客胜 | 亏损方向 |
|------|-------|------|------|------|---------|
| 英超 | **+39.6%** | +23.9% | +69.9% | +28.8% | 无 |
| 德甲 | **+22.7%** | -7.4% | +76.0% | +34.9% | 主胜 |
| 西甲 | **+6.9%** | +24.9% | +12.7% | -26.7% | 客胜 |
| 法甲 | -2.6%→**+1.8%** | -22.3% | +93.0% | -6.1% | 主胜 |

- **平局是全联赛 +EV 金矿**（ROI +12.7%~+93.0%）：v3 tie_bias 炼化的真正价值，高赔平局命中即使召回不完美也大幅正收益。准确率 vs 市场的"落后"是假象——市场热门=低赔，无 EV。
- **O/U shift 旋钮已耗尽**：德甲被 `max_total_shift`(0.065) 截断（over_shift 0.06→0.18 命中率冻结 61.4%），法甲实际大球率精确 50.0%（纯随机，任何 shift 无法系统提升），西甲/英超已最优。O/U 无优化空间，不强调。

**唯一改动（v3.3，ROI 驱动）**：
- `ligue_1` tie_bias `any:[draw_odds_low]` → `any:[draw_odds_low, water_swing]`：多抓 5 场高赔平局，平局收益 +4.65→+8.35u，**整体 ROI -2.6%→+1.8%**（准确率 50.0→45.5%，用户明确采纳"准确率↓4.5pp 换 ROI 转正"，符合 EV/ROI 优先偏好）。磁盘配置复核：法甲平局召回 21.4→35.7%(5/14)。
- 西甲/德甲/英超 1X2 与 O/U **保持 v3 配置**（整体 ROI 已为正，均为当前特征下最优；西甲 tie_bias 已在准确率极值 47.8%，disabled 反降至 43.5%）。

**实战筛选建议（写入项目记忆）**：
- 全联赛**平局信号是最高 EV 方向**，优先跟（尤其法甲平局 ROI +93%、德甲 +76%、英超 +70%）。
- **西甲回避预测客胜**（ROI -26.7%）；**德甲/法甲回避预测主胜**（-7.4% / -22.3%）。
- 英超四方向全 +EV，可全跟；意甲优先客胜（+10%）回避平局（结构性盲区）。

---

## 📌 最新流程更新（2026-07-21 v3.2 特征工程专项：近期 xG/攻防动态重估 λ）

### 比分塌缩根因：λ 被赛季静态队力拍平 → 每场雷同 → 塌缩 1-1

**背景（诉求延续）**：意甲比分 Top-3 仅 36%，诊断已证明比分层重排无解（强增方向多样性 35%→27.6%），病根在上游泊松 λ。深挖 `inference.py` λ 计算链发现**三重信号丢弃**：
1. 近期 `gf_5/ga_5`（EWMA 真实近期进球/失球）算出后**完全丢弃**，只有 `points_5` 被 `derive_form_from_recent` 降维成 1-5 整数 form，且 form 只进 LR/RF/expert 软子模型，**不进泊松 λ**；
2. `attack/defense` 用 understat 赛季累计静态值（攻防同分位），每场雷同；
3. 首发身价/伤病被 ±0.06/±0.05 截断，杯水车薪。
叠加 `calibrate_lambdas_from_market` 用市场欧赔隐含概率反解拟合，把上游 λ 拉回同一点 → 意甲每场 λ≈2.53±0（区分度=0）→ 比分分布全塌缩到 1-1。

**修复（动态重估，不写死）**：
- `domain/live.py::fill_ewma_form` + 新增 `_inject_recent_signals`：把 EWMA 连续近期信号 `gf5/ga5/points5/recent_sample` 以浮点写入 `analysis_context`（仅 available 时，缺历史如 world_cup 不写，零回归）。
- `domain/inference.py::_apply_recent_form_lambda`（在 `calibrate_lambdas_from_market` 之前）：`base_λ = (1-w)·静态队力λ + w·近期λ`，`近期λ = home_gf5·away_ga5/baseline·主场优势`（客队对称）。带 `sample<3` 保护、`sample/5` 线性缩放、`[0.15, 2×静态λ]` 截断，防早轮次/极端值污染。融合发生在市场校准**之前**，让近期趋势成为校准的锚点而非被抹平。
- 权重按联赛数据 sweep 选型（`sweep_recent_form_lambda.py`，final 口径全量样本内）。

**final 口径 sweep 选型结果（1X2 零回退为硬约束）**：

| 联赛 | w | 比分 Top-3 变化 | λ区分度 std | 1X2 |
|------|---|----------------|------------|-----|
| 意甲 serie_a | **0.25** | 35.2→39.0% (+3.8pp) | 0→0.80 | 56.2% 零回退 |
| 西甲 la_liga | **0.20** | 35.4→41.7% (+6.3pp) | 0→0.65 | 45.8% 零回退 |
| 英超 premier | **0.35** | 32.1→35.7% (+3.6pp) | 0→0.77 | 57.1% 零回退 |
| 德甲 bundesliga | 0.0 | 无变化 | (0→1.0 但比分不动) | 保持基线 |
| 法甲 ligue_1 | 0.0 | 无变化 | (0→0.85 但比分不动) | 保持基线 |

- 落配置：`inference.py::LAMBDA_RECENT_FORM_WEIGHT_BY_LEAGUE = {world_cup:0, serie_a:0.25, la_liga:0.20, premier_league:0.35, bundesliga:0, ligue_1:0}`。默认 `LAMBDA_RECENT_FORM_WEIGHT=0.0`（其他联赛零行为变化）。
- 磁盘配置复核（无内存 override）：serie_a diag `applied w=0.25`，static λ 2.196/1.961 → fused 1.685/1.846，每场差异化，1-1 塌缩被打破。

**时间留出（out-of-sample）验证（休赛期无真实未来轮次，用日期切分模拟）**：
- 全五大联赛 25-26 已于 2026-05 收官，休赛期抓不到实盘；用 `holdout_recent_form_lambda.py` 按日期切分做 walk-forward 留出（近期信号本身已 walk-forward，`features.py:346 dt>=cutoff` 无未来泄漏）。
- **数据深度约束**：la_liga/premier 的 teams md 只回填了 2026-04 起约 2 个月赛果，λ 需每队 ≥3 场历史才生效，故其早段切分 λ生效=0，**无法做干净留出**。只有意甲有 Feb–May 完整深度。
- **意甲留出验证（切分点后 46 场数据充分段，43 场 λ 生效）**：w=0 → w=0.25，**1X2 52.2%→54.3% (+2.1pp)、比分 Top-3 32.6%→41.3% (+8.7pp)**，λ总量 std 0→0.714。增益在留出段（模型未参与选参的"未来轮次"）不仅成立且更强 → **非过拟合**，且增益集中在近期状态偏离赛季均值、λ 历史充分的中后段。
- 复核结论：西甲/英超磁盘配置回测 1X2/O/U 零回退（西甲 47.8%/57.1%，英超 57.1%/55.8%）。西甲/英超因数据深度不足暂无法做时间留出，其 w 依赖全样本 sweep（保守 0.20/0.35），后续 26-27 赛季数据累积后应补留出验证。

**核心 lesson**：
- 意甲/西甲/英超三联赛比分 Top-3 的天花板并非重排层，而是 λ 缺区分度；引入近期 gf5/ga5 后 λ 总量 std 从 0 抬到 0.65~0.80，比分分布不再塌缩，Top-3 提升 +3.6~6.3pp 且 1X2 完全零回退。
- 德甲/法甲即使 λ 区分度被引入（std 抬到 0.85~1.0）比分 Top-3 也纹丝不动 → 其比分瓶颈在别处（可能是队力矩阵本身或盘口体系），本次不强行给权重，避免小样本过拟合噪声，保持 0.0 诚实记录。
- 融合必须发生在 `calibrate_lambdas_from_market` **之前**：否则市场校准会把动态 λ 重新抹平回同一点。
- 权重上限敏感：w 过大（0.5+）会侵蚀 1X2 与 O/U（近期λ 噪声压过静态队力），0.20~0.35 是「引入区分度」与「保留队力先验」的帕累托区间。

---

## 📌 最新流程更新（2026-07-21 v3.1 意甲大小球专项优化）

### 意甲 O/U 瓶颈诊断与 high_line_under_bias 修复

**背景**：意甲大小球 v3 后仍仅 51.1%（近随机），怀疑受 `min_conviction_margin` 中性策略拖累。逐场诊断推翻此假设。

**诊断发现（`/tmp/it_ou_analyze.py` 逐场分析 94 场）**：
1. **中性并非主因**：margin 分布正常（中位 0.146），margin≥0.10 有 57% 场可下注；命中率对 margin 不敏感（0.02~0.10 闸门下命中率 48.6~53.7% 横盘），提高闸门只是少下注不改质量。
2. **真因是系统性高估大球**：模型平均 over_p=0.499，实际大球率仅 46.8%，而全局 `base_over_shift=0.04` 还在往大球推，方向错误。
3. **shift 旋钮已耗尽**：under_shift 从 0.03→0.09 命中率冻结在 48/94（`review_bias.py:344` 常规 under-protection 硬上限 0.03，且仅在 over_p>under_p 时触发，救不了高盘口盲从场）。
4. **结构性漏点定位**：`line>=2.75` 桶命中率仅 33%（6/18，模型盲从"抬盘诱大"判 over）；离线模拟"高盘口强制 under"→55.3%（+4.2pp）。

**修复（`domain/review_bias.py::apply_review_over_under_adjustment`）**：
- 新增 `high_line_under_bias` 分支（优先于常规 near_focus_line 分支）：当 `line >= line_min` 时定向施加 under shift。仅联赛显式配置才生效。
- 意甲配置 `over_under.serie_a.high_line_under_bias = {line_min:2.75, shift:0.15}`（shift 0.15 足以翻转 margin≤0.10 的盲从 over）。

**final 口径结果**：意甲大小球 **51.1→53.2% (+2.1pp)**，高盘口桶 33→44%（16/18 正确判 under，剩 2 场 over 信号确实强、保留），首次**超市场隐含 52.1%**。1X2 不受影响（仍 56.0%）。

**核心 lesson**：大小球准确率低不一定是中性闸门问题——先查方向偏差（模型 avg over_p vs 实际大球率）和分盘口桶命中率。防守型联赛在高盘口下 under 系统性占优，"抬盘诱大"是真实市场陷阱。常规 under-protection 有 0.03 硬上限且不触发高盘口盲从场，需独立的 line-conditional 分支。

---

## 📌 最新流程更新（2026-07-20 v3 五大联赛全量真实数据炼化）

### 五大联赛 25-26 赛季真实盘口回填 + 分联赛 tie_bias & 大小球联合炼化

**背景**：v2 各联赛样本仅 10~15 场且部分靠 top_scores 反推。v3 从澳客网回填 25-26 赛季**真实盘口**（欧赔+亚值+大小球+凯利，40-45 家公司初/终盘及变化量），剔除 world_cup，纯五大联赛真实数据分联赛炼化。

**数据回填成果**（`.okooo-scraper/snapshots/<league>/`）：
- 欧赔+亚值齐全覆盖率：serie_a 100/105、la_liga 50/52、premier_league 66/68、bundesliga 46/46、ligue_1 45/45（补抓恢复 49 场，失败 0）
- **关键发现**：晚轮次（2026-04~05）首轮抓取撞墙导致 odds 缺失，用纯 iOS 池（不发 Sec-CH-UA + 空 client-hints）重抓 100% 恢复。`refetch_odds_gaps.py` 支持断点续跑。

**炼化方法论（双层口径验证）**：
1. `grid_search_league.py --league <lg> --redump`：用 postprocess **中间态 adjusted 概率** 枚举 tie_bias 候选（any/conjunction/weighted × 信号子集），快速缩小范围
2. `backtest_league.py --league <lg> --tie-override ... --ou-over-shift ... --ou-under-shift ...`：用 `EnhancedPredictor.predict_match` **真实全流程 final 口径**做最终选型（真正的裁判）
3. **口径必坑**：adjusted 口径 acc 与 final 口径 acc 显著不同（final 经 over_under/score 处理后 argmax 会变），选型必须以 final 为准

**tie_bias 分联赛最优（final 口径，写入 `review_bias_config.json → outcome.tie_bias_detector.by_league`）**：
| 联赛 | 模式/信号 | 1X2 (基线→现) | 平局召回 | 备注 |
|------|-----------|--------------|---------|------|
| ligue_1 | any(draw_odds_low) | 40.9→52.3% **(+11.4pp)** | 0→28.6% | 五大联赛最大提升，法甲高平局率(37.5%)完全踏空 |
| la_liga | any(draw_odds_low) | 43.5→50.0% (+6.5pp) | 0→80% | 低平赔精准捕捉 |
| bundesliga | any(low_line) | 51.1→53.3% (+2.2pp) | 0→45.5% | 低平联赛(24.4%)，从踏空到抓近半 |
| premier_league | any(water_swing) | 57.1% 持平 | 17.6→47.1% | Pareto 改进（准确率不降，平局召回翻倍） |
| serie_a | disabled | 56.0% | — | 平局属结构性盲区，任何强判都拖低 acc(→53%) |

**大小球分联赛最优（final 口径，写入 `over_under` + `total_goals`）**：
- **核心 lesson**：`base_over_shift` 全局"往大球推"假设对低进球联赛是错的。低进球拉丁/法系（西甲/法甲）应 `over_shift→0` + 抬 `under_shift`（小球保护）；高进球（德甲）应加大 `over_shift`。
| 联赛 | over/under shift | 大小球 (基线→现) | 实际大球率 |
|------|-----------------|-----------------|-----------|
| la_liga | 0 / 0.03 | 47.6→**57.1%** (+9.5pp) | 35.7%（强偏小球） |
| ligue_1 | 0 / 0.02 | 47.5→**52.5%** (+5.0pp) | 50% |
| bundesliga | 0.06 / 0.004 | 56.8→**61.4%** (+4.6pp) | 59.1%（强偏大球） |
| premier_league | 默认 0.04 / 0.006 | 57.7% | 55.8%（默认即最优） |

**工程补丁**：
- `grid_search_league.py`：build_dump 强制 tie_bias `enabled=true`+`any:[全信号]`，否则 disabled 联赛在计算信号前提前 return 导致 signals 全空（ligue_1/bundesliga 曾全 force=0 的根因）
- `backtest_league.py`：新增 `--tie-override` / `--ou-over-shift` / `--ou-under-shift` / `--ou-margin`，用内存覆盖 `predictor.postprocess_service.review_bias.config` + `inference_service.ou_policy_overrides`，无需改磁盘即可测候选
- 样本内回测隔离：桩掉 review_learning/rag/lightweight_decision，中性 stakes，`OKOOO_REFRESH_LIVE=0`

---

## 📌 最新流程更新（2026-07-20 v2 数据炼化）

### tie_bias_detector 炼化 v2：真实盘口 + 真实赛果驱动的差异化配置

**背景**：v1 配置基于合成数据 / top_scores 简单反推，把 serie_a 错杀为 `disabled`。v2 采用完全真实数据驱动的网格搜索。

**炼化管道**：
1. **数据源联结**：`prediction_archive.json.full_prediction.all_probabilities`（真 ensemble）+ 缺失时用 `top_scores` 反推方向概率（world_cup 100 场适用）+ `market_snapshot.欧赔/亚值` 真实盘口 + `teams_2025-26.md` / `teams_2026.md` 真实赛果
2. **样本量**：world_cup=96, la_liga=14, premier_league=10, serie_a=11, bundesliga=11
3. **网格搜索**：weighted_threshold(1..5) × conjunction(2/3 信号组合) × any(单信号) × 5 个信号 = 每联赛~40+ 候选
4. **筛选**：`acc >= baseline-1pp` 且 `f1 >= baseline` 才算正 EV

**真实数据发现**：
- **la_liga**：`any(draw_odds_low)` 触发率 57%，**+14.3pp acc / +26.1pp F1**（最强收益）
- **premier_league**：`any(water_swing)` 触发率 70%，**+10.0pp acc / +16.7pp F1**（水位波动是主要驱动）
- **serie_a**：`conjunction(draw_odds_low+water_swing)` 触发率 18%，**+9.1pp acc / +19.4pp F1**（*v1 错杀已修正*）
- **world_cup**：`conjunction(prob_gap_small+water_swing)` 触发率 16%，**+1.0pp acc / +3.0pp F1**（保守但正 EV）
- **bundesliga**：baseline F1=0.667 已达顶（3/11 平局全预测中），无提升空间 → `disabled`
- **ligue_1**：无 3 要素完整样本 → `disabled`

**实现补丁**：
- `domain/postprocess.py::_apply_tie_bias_detector` 新增 `mode: 'any'` 分支（触发一条即命中）
- `config/review_bias_config.json` 更新 by_league 到新配置
- v2 端到端 smoke test 全通过（触发率 + acc delta 精确对齐网格搜索结果）

**核心 lesson**：合成盘口 / top_scores 反推做联赛调参会**严重错杀**部分联赛，必须用真实 `market_snapshot`。archive 里 `full_prediction.market_snapshot` 是黄金数据源，务必保留完整字段。

---

## 📌 最新流程更新（2026-07-20 v1）

### tie_bias_detector 落地：world_cup + la_liga + premier_league 三联赛差异化配置

**背景**：100 场世界杯完赛复盘显示平局是市场最错定价的方向（实际 29% vs 市场 2%），模型内部 65.5% 的真实平局排 top-2 但被 argmax 挤掉。基于 5 个偏平信号做数据驱动的 argmax 修正。

**信号权重**（`review_bias_config.json → outcome.tie_bias_detector`）：
- S1 balanced_line（亚盘平手/平半 + water_gap<0.10）= 2
- S2 low_line（|handicap| ≤ 0.25）= 1
- S3 draw_odds_low（欧赔平局赔率 ≤ 3.5）= 2
- S4 prob_gap_small（top-draw 概率差 ≤ 0.05 且 P(平) > 0.30）= 2
- S5 water_swing（水位波动绝对值 > 0.15）= 1

**分联赛配置**（`by_league`）：
| 联赛 | 模式 | 阈值/信号 | 复盘 EV | 备注 |
|------|------|-----------|---------|------|
| world_cup | weighted_threshold | ≥ 2 | 胜负 -1pp / F1 +13pp | 硬正 EV |
| la_liga | weighted_threshold | ≥ 2 | 胜负 +4.5pp / F1 +22.6pp | 最强收益 |
| premier_league | conjunction | S3 AND S4 | 胜负 +0pp / F1 +4.4pp | 保守模式 |
| serie_a / bundesliga / ligue_1 | disabled | — | 严重负 EV / 样本不足 | 暂缓，25-26 赛季数据积累后再评估 |

**实现**（`domain/postprocess.py::_apply_tie_bias_detector`）：
- 挂载点：`apply_review_outcome_adjustment` 尾部、`diag` 构建之前
- 策略：**只提升 argmax，不改整体分布形态**。命中时把 `draw` 概率拉到 top_prob + 1e-4，剩余量从 home/away 各半扣除后再 normalize。这样 top_scores / OU 分析仍可用原分布做候选生成。
- 全部命中 / 未命中信号都写入 `diag.tie_bias_detector`，赛后可复盘。
- Smoke test 三 case 全通过：4 信号全命中三联赛均触发；单 S3 只 world_cup+la_liga 触发；S3+S4 三联赛均触发。

### 五大联赛 25-26 赛季数据补齐计划（TODO）

serie_a / bundesliga 样本仅 15 场，`weighted_threshold ≥ 2` 严重负 EV（-13~-14pp 胜负）。需要通过 `update-five-leagues-schedules` + `update-five-leagues-players` skill 收集全赛季数据后重新做 per-league 网格搜索找最优 mode/threshold/signal 组合。

---

## 📌 最新流程更新（2026-07-09）

### 世界杯 OU 决策链 xG 破 push 闸门（+15.75pp 命中率）

**背景**：世界杯 OU 命中率长期在 35.9%（[accuracy_dashboard.html](europe_leagues/accuracy_dashboard.html) 93 场样本）远低于胜负 67.74%，被 `OU_ALWAYS_NEUTRAL=True` 全局兜底后所有场次全 push，模型强 xG 信号被浪费。

**93 场闭式复算发现**：
- 基线（裸模型方向）：51/93 = **54.84%**
- `total_lambda ≥ 2.7 且 line ≥ 2.5 且模型预大` 组合：28 场命中 64.29%（+9.45pp）
- 收紧到 `tλ ∈ [2.7, 3.1) 且 line ∈ [2.5, 3.0]`：**17 场命中 12/17 = 70.59%（+15.75pp）**
- 中盘金矿区 `line=2.75, tλ∈[2.7,3.0]`：9 场命中 7 场 = 77.78%
- 陷阱区 `tλ ≥ 3.1`：命中率反跌到 50%，让位给 `high_line_under_guard` 通道

**决策链路**（世界杯 OU）：
```
高盘反打 line≥3.25 且预小 → push（high_line_under_guard）
  ↓ 否则
升盘反打 delta≥0.25 且预小 → push（line_up_over_reversal 展示预警）
  ↓ 否则
xG 破 push 闸门 tλ∈[2.7,3.1) 且 line∈[2.5,3.0] 且预大 → commit over
  ↓ 否则
OU_ALWAYS_NEUTRAL 全局 push → 中性
```

**落码位置**：
- [inference.py#L3731-L3751](europe_leagues/domain/inference.py#L3731-L3751)：`xg_conviction_gate` 判定，`_assess_over_under_conviction` always_neutral 分支上层短路
- [inference.py#L3644-L3645](europe_leagues/domain/inference.py#L3644-L3645)：`over_under.xg_conviction_gate` 顶层暴露
- [build_world_cup_daily_html.py#L754-L763](europe_leagues/scripts/build_world_cup_daily_html.py#L754-L763)：绿色 ✅ 徽章渲染

**保守设计**：仅世界杯启用；仅 OVER 侧（UNDER 侧样本仅 3 场不激活）；不改任何模型概率，仅改 conviction 层"是否 commit"；margin ≥ 0.02 过滤五五噪声。

**样本外验证计划**：7-10/7-11/7-12 三场 1/4 决赛跑完 `sync-pending-results-review` 回填后再复算，若样本外命中率跌到 55% 以下，收紧到 `tλ ≥ 2.8` 或回滚。

### 世界杯赛程抓取窗口从 3 天扩到 14 天

**背景**：`_default_date_window` 只返回 `[today, today+1, today+2]`，导致 1/4 决赛（7-10~7-12）永远抓不到，md 里 3 场保持 `- vs -`，daemon 每次自愈都是"拉取 4 场，更新 0 行"。

**修复**：[world_cup_schedule_fetch.py#L208-L216](europe_leagues/domain/world_cup_schedule_fetch.py#L208-L216) `range(3)` → `range(14)`，一次覆盖 today~today+13，跑通 1/4 → 半决 → 季军 → 决赛全阶段。首次跑效果："拉取 11 场，更新 7 行"，7-10 法国vs摩洛哥 / 7-11 西班牙vs比利时 / 7-12 挪威vs英格兰 立刻补上。

**代价**：daemon 每日 15:00 一次自愈从 3 次 subprocess → 14 次，总时长 ~7 min，仅在无关键触发点的窗口跑。

### 大小球时序累积（snapshots[]）+ 6h/3h/1h 三档预抓触发

**背景**：单一 initial/final 两点无法识别临场（升盘 → 水位反向）细粒度信号，需连续时间序列做诊断层派生。

**落码**：
- [okooo_save_snapshot.py#L1696-L1739](europe_leagues/okooo_save_snapshot.py#L1696-L1739)：`_merge_totals_snapshots` 写盘前累积新旧 final → `大小球.snapshots[]`（去重 + 时序排序）
- [world_cup_prediction_timer.py#L77-L78](europe_leagues/scripts/world_cup_prediction_timer.py#L77-L78) + [L578-L610](europe_leagues/scripts/world_cup_prediction_timer.py#L578-L610)：`PRE_MATCH_STAGES_MINUTES=(360,180,60)` 三档触发，`pre_match_stage_done` 按 stage_key 去重
- [postprocess.py#L498-L635](europe_leagues/domain/postprocess.py#L498-L635)：读 `snapshots[]` 派生 `over_under.live_series.{last_1h,last_3h,last_6h}` = { line_delta, over_water_delta, under_water_delta, elapsed_hours, snapshots_count, span_hours }，透传到 archive
- **不动任何概率**，纯诊断层

**验证效果**：单元用例四点时序 → 1h/3h/6h 三窗口 line/水位差全部正确落值。累积 20+ 场后可以做「1h 内升盘 ≥ 0.25 且 under 水位反升」× 大球命中率相关性回归，若正贡献 ≥ +10pp 可升级到 conviction 层新闸门。

### 硬约束更新
- [user_confirmed] **xG 破 push 闸门**：`league=world_cup + tλ∈[2.7,3.1) + line∈[2.5,3.0] + model_side=over + margin≥0.02` 突破 OU_ALWAYS_NEUTRAL，93 场样本命中率 70.59%（+15.75pp）
- [user_rejected] Lambda 偏置（`LEAGUE_LAMBDA_BIAS_MAP`）永久废弃——2026-07-07 91 场闭式复算证明其伤害中盘方向判定
- [user_confirmed] xG 优化五方案取舍：方案 2（xG 破 push）已落地；方案 4（xG-市场背离预警）待样本累积；方案 1/3/5/6（xGD 滚动、市场错价、伤病量化、控球假象）因世界杯样本不足/数据源缺失暂不做

### 经验教训（2026-07-09 xG 破 push 闸门专题）
- [lesson] **闸门 > 参数调整**：xG 破 push 闸门在世界杯 93 场样本内测试将命中率从 54.84% 提升到 70.59%（+15.75pp），证明「λ ∈ [2.7,3.1) × line ∈ [2.5,3.0] × 预大」这类**特定区间组合的短路规则**比全局系数调优更有效，且**只改 conviction 层不改模型概率**，回滚代价接近 0（对比 Lambda 偏置这类破坏性方案已于 2026-07-07 永久废弃）。
- [lesson] **陷阱区必须显式排除**：必须排除 `tλ ≥ 3.1` 陷阱区（诱下，命中率反跌 50%）和 `line ≥ 3.25` 高盘区（正确路径是 `high_line_under_guard` 反打 push），闸门不能一刀切覆盖所有高 λ 场次。
- [lesson] **xG 计算公式**：`XGModel` 采用 `shots*0.1 + shots_on_target*0.3 + big_chances*0.4` 加权并结合 λ 保守化，区分「控球假象」（控球 70% 但 xG=0.8，纯倒脚）与「高效反击」（控球 40% 但反击 xG=1.6，容易爆冷拿分），仅统计射门数会被外围浪射拉高失真。
- [lesson] **决策链路严格分层**：`high_line_under_guard`（高盘反打）> `line_up_over_reversal`（升盘预警）> `xg_conviction_gate`（xG 破 push）> `OU_ALWAYS_NEUTRAL`（全局兜底 push），任何新闸门必须显式说明**在链路里的位置**和**为何不冲突**，避免多闸门叠加自相打架。
- [lesson] **样本外验证是硬门槛**：样本内 +15.75pp 只是候选证据，必须累积 ≥ 20 场样本外数据回填赛果后重跑闭式复算；命中率跌到 **55% 以下**必须收紧到 `tλ ≥ 2.8` 或回滚。绝不允许「样本内跑赢就上线永久」。
- [lesson] **数据源缺失的方案宁可不做**：xGD 滚动近 N 场（世界杯每队仅 4-6 场，样本不足）、市场错价（无积分榜依据）、伤病量化 xG 前后对比（数据源不覆盖伤前伤后）、半全场/控球假象（项目定位不匹配）——即便理论上有增益，缺乏可靠数据源时强行落码只会引入噪声，五大联赛下赛季可再评估。

## 📌 最新流程更新（2026-07-06）

### 世界杯淘汰赛赛程按日自愈（取代旧占位符级联映射）

- **背景**：旧「W## / L## 占位符 → 晋级映射表 → 复盘写回」链路对加时/点球判定与详情页可达性极度敏感（`m.okooo.com` 405 或 90 分钟平局未确认时会阻塞整条淘汰赛下游）。已彻底废弃。
- **主通道**：`scripts/world_cup_prediction_timer.py` daemon 每天 15:00 触发 `_maybe_refresh_schedule_from_okooo` → `domain.world_cup_schedule_fetch.fetch_world_cup_schedule` → `domain.world_cup_schedule_writeback.apply_schedule_updates`：
  - 抓取窗口：`[today, today+1, today+2]`（`_default_date_window`）；
  - 抓取方式：为每个日期 subprocess 跑 `okooo_fetch_daily_schedule.py --league 世界杯 --date {YYYY-MM-DD} --driver local-chrome`，落地 `.okooo-scraper/schedules/world_cup/{date}.json`；
  - 写回：按 `MatchID` 优先匹配、`(date, home_canonical, away_canonical)` 兜底，仅覆盖 `date / time / home / away / MatchID`；比分只在原值为空/`-` 且澳客返回 finished 时写入；备注按 `；` 切段，只重写非预测前缀段里的 `MatchID:`，`预测:/信心:/比分:/大小:/进球数:/爆冷:/仓位:/案例:/情景:/动态调权:/解读:/复盘:` 尾段全部保留；
  - 单日 flag：`state.last_noon_schedule_pull == today` 时同日不再重复触发；`ScheduleFetchBlocked` / import / writeback 异常一律走 `alert(state, kind, ...)` 30 分钟冷却通知。
- **手工兜底**：`python3 scripts/world_cup_prediction_timer.py refresh-schedule` 立刻重跑，不受单日 flag 限制。
- **删除的映射代码**：`domain/world_cup_bracket.py`、`collectors/okooo_match_result.py`、`test_world_cup_bracket_draw.py`、`app/cli.py` 里对 `advance_world_cup_bracket` 的调用与 `world_cup_bracket` 返回段。
- **SoT 变化**：`world_cup/teams_2026.md` 末尾整段「淘汰赛晋级映射（复盘自动推进 SoT）」章节删除；淘汰赛未开赛行的主客队字段先写占位 `-`，daemon 15:00 或手工 `refresh-schedule` 后由澳客真实赛程填充；末尾新增「淘汰赛赛程自愈说明」章节固化上面流程。
- **launchd 自启**：`~/Library/LaunchAgents/com.europeleagues.worldcuptimer.plist` 已注册（`RunAtLoad=true` + `KeepAlive=true`，30 分钟对齐轮询），子进程用 `.venv/bin/python3`；`world_cup_schedule_fetch._fetch_one_date` 内部 subprocess 已从裸 `python3` 改成 `sys.executable`，避免 launchd 环境解析到 `/usr/bin/python3` 丢失 venv 依赖。
- **验证证据**：2026-07-06 15:23 / 17:08 手工 `refresh-schedule` 两次成功，`拉取 4 / 6 场，更新 0 / 6 行；warnings=0`；1277391 由级联链路误判的「葡萄牙 vs 瑞士」被澳客真实数据纠正为「葡萄牙 vs 西班牙」；1277389 巴西 1-2 挪威 / 1277390 墨西哥 2-3 英格兰 已带回比分。

## 📌 最新流程更新（2026-06-29）

### 世界杯淘汰赛参考预测上下文已进入正式预测链

- 世界杯 `predict-match` 在核心推理前自动注入 `analysis_context['world_cup_reference']`，由 `EnhancedPredictor._inject_world_cup_reference_context` 负责。
- 注入内容包括：90 分钟常规时间胜者晋级、90 分钟平局进入 30 分钟加时、加时仍平进入点球、无客场进球规则、单场淘汰战意压力、小组赛近期状态、首发/预计首发/常规阵容、阵容身价与伤停。
- 小组赛状态会转成正式模型输入：`home_form` / `away_form`；淘汰赛会设置 `home_motivation=90`、`away_motivation=90`、`single_elimination=True`、`draw_after_90_goes_extra_time=True`。
- 输出审计字段：`world_cup_reference_context`、`analysis_context.world_cup_reference`、`realtime.context_applied.world_cup_reference`。
- 世界杯每日网页每场卡片必须展示「参考预测分析」：人员配置、小组赛状态、战术倾向、常规时间比分预测、爆冷/对冲比分及理由；该模块基于正式预测结果和已注入上下文生成，不得脱离 `predict-match` 主链单独手写。

## 📅 更新时间

2026年4月24日（01:40）

## 🚀 最新重大更新（2026-04-24）

### 新增标准化赛前预测模板

#### 1. 统一预测报告格式

**🎯 核心预测结果**

- **主胜概率**: XX.X%
- **平局概率**: XX.X%
- **客胜概率**: XX.X%
- **最可能比分**: X-X > X-X > X-X
- **进球预期**: 总进球X.X球（主队X.X球 vs 客队X.X球）
- **大小球倾向**: 小球/大球（X.X球以下/以上概率XX.X%）

**📋 多维度赛前分析**

##### 1. **球队基本面与战意**

- **主队**:
  - **排名与保级压力**: 排名第X，高出降级区X分
  - **主场状态**: 近X个主场X胜X平X负，场均失球X.X个
  - **核心球员**: 球员姓名近X轮X球，状态火热
  - **伤病问题**: 关键球员伤病/停赛情况
  - **战术**: 阵型与战术打法
- **客队**:
  - **排名与保级压力**: 排名第X，高出降级区X分
  - **客场状态**: 近X个客场X胜X平X负，场均失球X.X个
  - **核心球员**: 球员姓名伤病/状态
  - **战术**: 阵型与战术打法

##### 2. **实时赔率与机构动向**

- **欧赔**: 主胜X.XX，平局X.XX，客胜X.XX
- **亚盘**: 主队让X.X球，水位X.XX
- **凯利指数**: 主胜X.XX，平局X.XX，客胜X.XX
- **资金流向**: XX%主胜，XX%平局，XX%客胜
- **庄家倾向**: 机构看好方向

##### 3. **历史交锋与心理**

- **交锋记录**: 近X次主队X胜X平X负，主场X胜X平占优
- **心理因素**: 战意、信心、历史恩怨
- **克制关系**: 战术克制分析

##### 4. **首发阵容与球员对位**

- **主队首发**: 完整阵容
- **客队首发**: 完整阵容
- **关键对位**: 核心球员对位分析

**💡 比赛结论与建议**
**推荐方向**:

- 首选**主胜/平局/客胜**（XX.X%概率）
- **大小球**: 推荐小球/大球
- 次选**比分X-X**（概率XX.X%）

**投注建议**:

- 单注方向，赔率X.XX
- 比分串关建议
- 风险提示

#### 2. 实战案例应用（巴列卡诺vs西班牙人）

**🎯 核心预测结果**

- **主胜概率**: 65.0%
- **平局概率**: 25.0%
- **客胜概率**: 10.0%
- **最可能比分**: 1-0 > 2-1 > 1-1
- **进球预期**: 总进球1.5球（巴列卡诺1.0球 vs 西班牙人0.5球）
- **大小球倾向**: 小球（2.5球以下概率80%）

**📋 多维度赛前分析**

##### 1. **球队基本面与战意**

- **巴列卡诺（主）**:
  - **保级压力**: 排名第16，高出降级区3分，主场必须赢
  - **主场状态**: 近5个主场3胜2平，场均失球0.4个
  - **核心球员**: Jorge de Frutos近6轮5球，状态火热
  - **伤病问题**: 防线双核Florian Lejeune和Nobel Mendy停赛
  - **战术**: 4-3-3强攻，边路突破+传中
- **西班牙人（客）**:
  - **保级压力**: 排名第11，高出降级区8分，压力较小
  - **客场状态**: 近14个客场5平9负，场均失球2.1个
  - **核心球员**: Javi Puado因伤缺阵，进攻乏力
  - **战术**: 4-4-2收缩防守，反击为主

##### 2. **实时赔率与机构动向**

- **欧赔**: 主胜1.95，平局3.30，客胜3.90（隐含概率）
- **亚盘**: 巴列卡诺让0.25球，水位0.86
- **凯利指数**: 主胜0.92，平局0.90，客胜0.95
- **资金流向**: 50%主胜，35%平局，15%客胜
- **庄家倾向**: 机构明显看好主胜，盘口稳固

##### 3. **历史交锋与心理**

- **交锋记录**: 近10次巴列卡诺4胜3平3负，主场2胜1平占优
- **心理因素**: 巴列卡诺保级战意强烈，西班牙人客场信心不足
- **克制关系**: 巴列卡诺边路突破克制西班牙人防线注意力不集中

##### 4. **首发阵容与球员对位**

- **巴列卡诺**: Dani Cárdenas - Ratiu, Ciss, Vertrouwd, Chavarría - Palazón, Valentín, Díaz - de Frutos, Alemão, Espino
- **西班牙人**: Dmitrovic - El Hilali, Calero, Cabrera, Romero - Milla, Expósito, Lozano, Dolan - Kike García, Fernández
- **关键对位**: de Frutos vs Romero，巴列卡诺边路优势明显

### 系统运行模式更新

- **预测模式**: 保持现有四大Agent协作体系
- **数据驱动**: 基于历史数据和机器学习模型
- **持续优化**: 动态权重调整 + 准确率追踪
- **知识库更新**: 定期归档到长期记忆
- **CLI支持**: 提供完整的命令行工具，支持自动化编排
- **标准化流程**: 统一赛前预测模板，包含10大维度分析
- **实时验证**: 赛前30分钟盘口与首发阵容确认环节

### 环境安装更新

#### 1. 系统要求

- Python 3.9+（推荐3.9或3.10）
- macOS / Linux
- pip和venv
- 可选：Node.js 18+（如需使用feishu-cli）

#### 2. 安装步骤

```bash
# 创建Python虚拟环境
cd trae_projects
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip

# 安装核心Python依赖
python3 -m pip install -r requirements.txt

# 安装Playwright浏览器
python3 -m playwright install chromium

# 安装browser-use（可选，用于真实浏览器采集）
python3 -m pip install -r requirements-openclaw.txt
```

#### 3. OpenClaw一键初始化

```bash
bash scripts/setup_openclaw_env.sh
```

### 4月24日预测复盘总结

#### 比赛结果汇总

| 比赛               | 预测结果 | 预测比分    | 实际结果 | 实际比分 | 预测正确       |
| ---------------- | ---- | ------- | ---- | ---- | ---------- |
| 莱万特 vs 塞维利亚      | 主胜   | 1-0/2-1 | 主胜   | 2-0  | ✅          |
| 巴列卡诺 vs 西班牙人     | 主胜   | 1-0/2-1 | 主胜   | 1-0  | ✅ (比分完全正确) |
| 皇家奥维耶多 vs 比利亚雷亚尔 | 客胜   | 0-1/1-2 | 平局   | 1-1  | ❌          |

**当日准确率**: 66.7% (2/3)
**比分完全正确**: 1场

#### 关键学习点

1. **保级战意转化**: 巴列卡诺和莱万特的保级压力成功转化为胜利
2. **主场优势**: 保级球队主场战斗力强劲
3. **欧战影响**: 比利亚雷亚尔欧战分心导致联赛失分
4. **临场绝杀**: 巴列卡诺87分钟绝杀展现保级韧性

#### 模型优化方向

1. 加强保级球队战意权重评估
2. 考虑欧战球队联赛轮换因素
3. 关注临场盘口变化和资金流向
4. 提高主场优势在保级战中的权重

***

### 系统状态确认

- **当前版本**: 第七版
- **系统状态**: 稳定运行中
- **核心架构**: 四大Agent协作体系 + 机器学习模型 + 结果管理系统 + CLI命令行工具 + 标准化预测模板
- **4月累计准确率**: 70% (7/10)

***

## ⚠️ 数据陷阱与技术教训（2026-06-07 新增）

### 欧赔/凯利"撞墙"假象 —— 阻断判定误判（已修复）

**现象**: 单会话 hub 真实导航链路下，亚值/大小球（走 `handicap.php`）始终稳定拿回，但欧赔/凯利（走 `odds.php`）每次都被判为"撞验证墙"（`_blocked_at: hub_nav_ouzhi`），拿不到数据。一度误判为"澳客对 odds.php 端点的 IP 级实时风控"，并据此叠加了阶梯重试、换设备指纹会话、odds-only 冷会话等多种"绕风控"手段，全部无效。

**真正根因**: 不是风控，而是自建的强阻断判定 `_page_blocked_now` **误判**。其中一条规则过于宽松：

```
html.includes('<canvas') && /(verify|captcha|geetest|aliyun|nc_|slider)/i.test(html)
```

正常的 `odds.php` 页面带有 canvas 走势图，且页面脚本里恰好含 `slider`/`verify` 等字样 → 该规则误命中 → 欧赔/凯利每次被当成撞墙跳过。`handicap.php` 没有这种 canvas，所以从不误判 —— 这正好解释了"为什么亚值没问题、欧值一直撞墙"。

**定位方法（关键）**: 不要凭现象反复归因。写一次性 DOM 探针，落地 `odds.php` 后把阻断判定的**每个分量**单独打印（墙文字、验证 iframe、验证大图、canvas、赔率数字个数、表格数），并直接调用解析器。证据显示：`_parse_europe_on_current_page` 返回 `found:true`（13家共识），但 `_page_blocked_now` 返回 `True` —— 解析成功却被判墙，误判实锤。

**修复** (`okooo_save_snapshot.py::_page_blocked_now`):
1. 删除那条过宽的 canvas 弱规则。
2. 新增"赔率数字逃生阀"：页面有 ≥6 个 `x.xx` 形态赔率数字时**绝不判墙**（真滑块/验证码墙页不可能渲染出几百个赔率数字；本次实测 odds.php 有 270 个）。

**修复效果**: 单会话一次拿回四盘真实数据（欧赔13家共识、亚值Pinnacle、大小球10家共识@2.25、凯利真实赔率），全部 `snapshot_final`；耗时从撞墙时的 87s/158s 降到 54s（不再跑无谓的重试/换池）。

**教训**:
- **解析成功是判墙的最强反证**：阻断判定必须让"页面已渲染出目标数据"一票否决，否则任何误判都会吞掉真实数据。
- **同链路、单端点异常优先怀疑自己的判定逻辑**，而非外部风控 —— handicap.php 正常、仅 odds.php 异常，且两者走同一会话/指纹/IP，本就说明封禁维度不成立。
- **用证据而非归因**：一次性 DOM 探针分量化打印，比反复猜测高效得多。
- 为"绕风控"加的阶梯重试 / 换指纹会话 / odds-only 冷会话在误判修复后已非必需，但无害，保留作为真撞墙时的兜底。

### 凯利指数退化成返还率 —— 解析列映射错误（已修复）

**现象**: 阻断误判修复后欧赔/凯利能进页面并解析了，但凯利三路 `initial`/`final` 的主、平、客是**同一个数**（如 0.93/0.94），`delta` 也都相同，等于把返还率（payout_rate）填进了三路，没有真实的差异化主/平/客凯利指数。

**真正根因**: `_parse_kelly_on_current_page` 的表结构假设错误。它去找一个独立的"凯利 tab + `99家平均` 聚合行"，再从单个 `td` 里取数 —— 但那一行实际只暴露返还率/单一聚合值。而真实的主/平/客三路凯利其实嵌在**凯利 tab 的每家公司行**里，结构与欧赔表完全同构：`[初始凯利 主/平/客][最新凯利 主/平/客][返还率]`（git main 历史代码注释 `[12:15]凯利` 是确凿依据）。

**修复** (`okooo_save_snapshot.py`):
1. `_parse_kelly_on_current_page` 重写为与 `_parse_europe_on_current_page` 同款的"**逐公司行抽取 + 多公司共识平均**"：每家公司行抽 6 个凯利值（初始/最新各三路），用凯利区间（0.3–2.5）校验，中位数去离群后加权平均得三路共识；第 7 个数（0.8–1.2）单独识别为返还率，不再污染三路。
2. `_parse_kelly_anywhere_on_page` fallback 改为扫描任意含 ≥6 个合法凯利值的行（优先聚合行），前 3 初始 / 中 3 最新，不再退化成单值。
3. 输出 schema 不变（`initial/final/delta.{home,draw,away}` + `payout_rate` + `consensus`），下游 `domain/intelligence.py` 的 `pick(kelly,"final","home/draw/away")` 无需改动。

**修复效果**（摩洛哥vs挪威 MatchID 1327295 实跑验证）: 凯利拿到 **13 家公司差异化三路** —— `final` 主 0.9121 / 平 0.9243 / 客 0.9283，`delta` 主 -0.008 / 平 +0.0133 / 客 +0.0137（主队凯利走低、客队走高，与欧赔走势自洽），`payout_rate` 0.92 独立保留。

**教训**:
- **三路相等 = 列映射错误的强信号**：主/平/客被同一个数填充，几乎一定是抓错了行或列（聚合行 vs 公司行）。
- **同站点同结构的解析器应复用**：凯利和欧赔在澳客是同构表，凯利解析直接套欧赔的"逐公司行 + 共识"模式即可，不必另造一套脆弱的聚合行假设。
- **历史 main 代码是事实来源**：用户说"之前 main 分支没问题"时，`git show` 历史版本的列注释直接点破了正确结构。

### 球员档案有真实信号但强度模型只认 market_value（2026-06-13 修复）

**现象**: 世界杯 6-14 四场预测最可能比分清一色 0-0、total_lambda 仅 ~1.1，明显失真。延伸排查发现**全项目所有联赛**的球队强度其实都在跑占位值（strength=50, attack=defense=0.5/1.0），并非世界杯独有。

**根因链**（两层叠加）:
1. **强度模型只认一个空字段**: `team_strength.py::analyze_team_strength` 用 `market_value` 算 attack/defense/strength，但**全项目没有任何采集器填 `market_value`**（实测 5 大联赛 + 世界杯 5500+ 球员 `market_value` 全为 0）→ attack/defense 落到占位、strength 停在 50、`strength_diff=0` → 预测趋同。且零值未被标记，`strength_source` 留空被当成 `real`，连兜底/市场锚定都不触发。
2. **真实信号一直在采但没被用**: 采集器其实写入了真实评分信号——英超 `enrich_premier_league_players_from_live_stats.py` 给 `fpl_price_m` + `technical_stats.expected_goals`；西/德/意/法 `sync_other_leagues_players_from_understat.py` 给 `shooting_stats.xg/npxg` + `passing_stats.xa` + `stats` 进球助攻；只是强度模型从不读这些字段。

**修复**（`europe_leagues/domain/team_strength.py` + `domain/inference.py`）:
1. **市场盘口绝对线锚定 λ**（`inference.py::apply_market_ou_calibration` + 新增 `_implied_total_from_ou_line`）: 强度降级（`flat`/`fallback`）时，泊松反解出与真实大小球线一致的总进球 λ（线 3.0→λ≈3.13）按权重锚定，避免低 λ 坍缩成 0-0。`real` 强度不触发，五大联赛不受影响。
2. **零身价标记降级**: `analyze_team_strength` 当 `total_value<=0` 时不再伪装成 real，先尝试真实信号派生，再退国家队兜底表，最后才 `flat_default`。
3. **真实信号派生强度**（核心根治）: 新增 `_team_signal_score`（优先 understat xG 综合分，其次 FPL 价格）+ `_league_signal_ranks`（联赛内分位归一）+ `_strength_from_signal`（分位映射到 strength 30~90、attack/defense 0.6~1.4，`strength_source=rating_signal`）。`rating_signal` 算 `real`，不被市场锚定覆盖。

**修复效果**（实跑验证）: 世界杯四场 total_lambda 1.1→2.7~3.2、比分 0-0→1-1/2-1/1-2，瑞士(客强)/巴西(主强)正确被看好（改走国家队兜底表）。五大联赛强度首次真实差异化：曼城 90 / 阿森纳 86.8 / 切尔西 83.7 / 利物浦 77.4 / 狼队 30；巴萨 90 / 皇马 86.8；拜仁 90。曼城 vs 狼队 主胜 0.55（此前被压平）。understat 无覆盖的队（贝蒂斯/波鸿等升班马）退 `flat_default` 走市场锚定。171 个单测全绿。

**教训**:
- **"数据没采到"和"数据没被用"是两回事**: 现象像采集缺失，实查是采集器一直在写真实信号、只是强度模型死盯一个从没被填的字段。排查数据问题要同时看采集端产出字段和消费端读取字段。
- **占位值必须显式标记**: 零数据伪装成 `real` 会让所有降级兜底（国家队表、市场锚定）全部失效，是上一轮 0-0 bug 没被早发现的根因。
- **联赛内分位比绝对阈值稳健**: 不同联赛 understat 节奏/采集口径不一，用联赛内排名归一化避免跨联赛量纲污染。

### 无数据场景预测趋同 + 进球系统性偏高（2026-06-09 修复）

**现象**: 一批友谊赛/国家队预测质量差且高度雷同 —— total_lambda 普遍 3.5~4.2、大球概率 60~83% 虚高、最可能比分清一色 2-1、置信度普遍 0.35~0.49。

**根因链**（框架体检定位，4 个症状同源）:
1. **量纲误用**: `domain/inference.py` 用 `league_avg_goals`（全场总进球均值）直接当**单队**进球基准 → 两队 λ 各≈整场总进球、合计翻倍 → 进球与大球虚高。
2. **无数据统一默认值**: 友谊赛/国家队在 `<league>/players/` 无球员 JSON → `team_strength.py` 对**所有**未知球队退回同一组 `strength=50, attack=defense=1.0` → `strength_diff=0`、两队对称 → 预测趋同、置信度天然低（top1≈0.4）。
3. **固定主场系数 1.12**: 中立场友谊赛也照加 → 主队 λ 恒定虚高 → 比分恒为 X-1（众数 2-1）。
4. **市场兜底失效**: data_poor 提高的 α 在无真实赔率时退回 0，强度缺失没被有效兜底。

**修复**:
1. **P0-A 量纲**: `per_team_baseline = league_avg_goals / 2.0`，base λ 改用单队基准（`inference.py` run 内 base_home/away_lambda）。
2. **P1-A 国家队强度兜底**: 新增 `data/national_team_strength.json`（FIFA 分档近似，70+ 国家队差异化 strength/attack/defense），`team_strength.py::analyze_team_strength` 无球员数据时先查兜底表（`strength_source=national_fallback`），查不到才退 `flat_default`。
3. **P0-B 无强度数据强制市场主导**: `_resolve_market_alpha` 新增 `strength_quality` 入参（real/fallback/flat），fallback 时 α≥0.5、flat 时 α≥0.6，regime=`no_strength_data`。
4. **P1-B 主场系数场景化**: `_resolve_home_advantage(league_code)` —— 友谊赛 1.03 / 世界杯 1.02 / 洲际杯赛 1.06 / 联赛 1.12。
5. **P2-B 比分网格**: Dixon-Coles / Poisson 网格 0-5→0-6（max_goals=6），rho_map 增 friendly -0.04 / world_cup -0.07（减少弱主客对攻场的平局虚高）。
6. **可解释性**: `postprocess.py::build_model_fusion_analysis` 输出 `data_quality.{strength_quality,home_advantage_factor}`。

**修复效果**（实跑验证）: 中国vs泰国 total_lambda 3.51→2.38、over 67.5%→45.4%、比分 2-1→1-0；伊拉克vs委内瑞拉 total_lambda 3.63→2.86、over 83.1%→68.5%，regime 升级 `no_strength_data`(α=0.5)。SoT 联赛（有真实球员数据）`strength_source` 仍为 real，行为不变、且校准锚点更准。新增 `test_national_fallback_strength.py`(5) + 已有 `test_market_fusion.py`(10) + `test_cli_persistence.py`(16) 全绿。

**教训**:
- **多个症状常同源**：进球偏高/比分恒2-1/置信度低/预测趋同看似 4 个 bug，根因都是"无数据 → 统一默认强度 + 量纲误用"。先找共因再动手，避免逐个打补丁。
- **缺数据兜底要差异化**：对未知实体退回单一默认值会让所有预测坍缩到同一点；按先验（FIFA 排名）给差异化兜底 + 在无硬数据时让市场赔率主导，才是正确降级。
- **量纲一致性**：`league_avg_goals` 是全场口径，用作单队基准前必须 /2。

### ELO/Glicko 历史评分持久化（P2-A，2026-06-10）

**目的**: 此前 ELO/Glicko 评分只在单次预测内由 `strength*10+1500` 临时派生、用完即弃（evaluate 路径的 `update_ratings` 是死代码）。新增持久化层，让真实赛果逐步沉淀为历史评分，替代纯实力派生值。

**实现**:
- **存储/服务层**: 新增 `storage/ratings.py` —— `RatingStore`（读写 `runtime/elo_ratings.json`，复用 `AccuracyStatsStore` 同款 Store 模式）+ `RatingService`：
  - `get_ratings(league, team)`：返回 `{elo, glicko, games}`，**无记录返回 None**；
  - `update_from_result(...)`：赛果后按 胜1/平0.5/负0 更新 elo(K=32)/glicko(K=24)，主场优势 +100，缺记录时用 seed 播种、落盘。
- **读取侧（预测）**: `inference.py::_resolve_historical_ratings` 仅当两队**都**有历史评分才下发 `{home, away}`；`ml_prediction_models.py::predict` 新增 `historical_ratings` 入参，有则用历史 elo/glicko，无则回退 `strength*10+1500`。
- **写入侧（赛果）**: `result_manager.py::_refresh_result_derivatives` 新增 `_update_elo_ratings(result_data)`，与 `update_accuracy_stats()` 并列，解析 `actual_score` + home/away_team + league，seed 用 `TeamStrengthService.analyze_team_strength` 派生（与读取侧回退口径一致）。
- **接线**: `EnhancedPredictor` 创建单例 `RatingService` 注入 `InferencePipelineService(rating_service=...)`；`ResultManager` 各自持有。

**SoT 零回归保证**: 评分库为空时 `get_ratings`→None → 预测回退 strength 派生（=历史行为）；只有真实赛果累积后评分才偏离。新增 `test_rating_service.py`(5) 全绿，连同既有 31 个测试共 36 个全过。

**教训**: 历史信息持久化要设计成"空库等价于旧行为"，让新机制零风险灰度——有数据才生效，无数据完全回退，避免一上线就改变所有预测口径。

### ELO 评分接入 RAG 检索（2026-06-10）

**目的**: 把 P2-A 持久化的 ELO 评分作为新的检索维度，让 RAG 召回"对局形态（强打弱/势均力敌）"相似的历史比赛，而不只是文本/市场/时间相似。

**实现**（全部在 `runtime/rag_store.py`）:
- **构建侧** `_annotate_elo_ratings(documents, base_dir)`：给每条案例文档标注 `home_elo`/`away_elo`/`elo_diff`（主客历史 ELO 之差），在 `build_hybrid_rag_index` 内 `_annotate_review_dimensions` 之前调用。
- **检索侧** `_annotate_query_elo(query, base_dir)`：为当前查询比赛补 `elo_diff`；`_rating_similarity_bonus(doc, query)`：按两者 elo_diff 接近度加分（gap<200 线性，封顶 1.5），并入 `retrieve_hybrid_context` 的 `total_score`。`_format_doc_result` 暴露 `home_elo/away_elo/elo_diff`。

**零回归保证**: 任一方无 elo_diff（评分库空或新队）时 `_rating_similarity_bonus` 返回 0，检索行为与之前完全一致。`retrieve_structured_cases` 复用 `retrieve_hybrid_context`，自动覆盖。

**与评分库的关系**: 此前评分库与 RAG 完全解耦（仅共享赛果回填入口）；本次让 RAG **读取** `elo_ratings.json` 作为检索特征，方向是 RatingService → RAG（单向），不影响写入侧。新增 `test_rag_store.py::RagRatingSimilarityTest`(5)，全套 50 测试全绿。

### 世界杯小组赛复盘（2026-06-12～06-18，24 场已完赛）

**命中率**: 方向 12/24 = 50.0% ｜ 大小球 11/24 = 45.8% ｜ 比分 9/24 = 37.5%。

**核心教训 —— 平局系统性漏判（最大失分点）**: 24 场实际平局 8 场（33%），模型**一场都没判中平局方向**；12 个方向错判里 9 个是「该平没判平」（预主胜/客胜→实平：荷兰2-2、西班牙0-0、比利时1-1、伊朗2-2、葡萄牙1-1、卡塔尔1-1、沙特1-1 等）。根因与「押小偏差」「0-0 趋同」同源——**世界杯无真实球员数据，用 FIFA 队力兜底，强弱分明的场次给出过度自信的胜负方向，系统性低估小组赛高发的「强队被逼平/保平/练兵平局」**。

**反向表现（队力兜底在极端场反而准）**: 强队真碾压时方向+大小球双准（法国3-1、阿根廷3-0、奥地利3-1、英格兰4-2、德国7-1、瑞典5-1、伊拉克被挪威0-4），6-17 后的押小偏差修复在 6-17/6-18 已见效（葡萄牙小球、乌兹大球均命中）。

**改进杠杆（待实现）**: 给世界杯小组赛加「平局概率上浮」先验——当双方 FIFA 差距中等且欧赔平局赔率 < 3.4 时上调平局权重，预计能把 8 场漏判救回 3-4 场，方向命中率有望从 50% 提到 60%+。这是当前最大的可量化改善点，优先级高于比分提升（比分 37.5% 已属正常偏上，天花板低）。

**后续实证（2026-07-09，93 场闭式复算）**: 大小球一线突破口找到——`xg_conviction_gate` 触发条件 `tλ∈[2.7,3.1) 且 line∈[2.5,3.0] 且模型预大` 时 17 场命中 12/17 = 70.59%（+15.75pp vs 裸模型基线 54.84%），已落码到 `_assess_over_under_conviction`。中盘金矿区 `line=2.75, tλ∈[2.7,3.0]` 9 场命中 77.78%。教训沿用「决策规则优于参数调整」原则（详见开头 2026-07-09 章节），不再尝试 λ 偏置类破坏性方案。



### SoT 联赛（五大联赛 + 世界杯）完整写回；其他赛事 archive_only 仅归档

**规则**: 写回门控已收敛为二元——只有 6 个 SoT-backed 联赛（`premier_league` / `la_liga` / `serie_a` / `bundesliga` / `ligue_1` / `world_cup`）才走完整写回（markdown 主归档 + 滚动记忆 MEMORY.md + RAG 记忆 + 赛果同步登记）。其余所有赛事（杯赛、欧战、友谊赛等）走 `archive_only`——仅归档预测 + 登记赛果同步 + 刷新准确率，不写 MEMORY/RAG/teams md，`persisted.archive_only=True`、`persisted.memory_updated=False`、`persisted.archived=True`。**世界杯是 SoT 正式联赛**——归档文件 `world_cup/teams_2026.md`，预测要完整写回主归档 + 滚动记忆 + 赛果同步登记。

**原因**: 非 SoT 赛事没有目录化 SoT 事实源与积分榜/战意上下文，写入 MEMORY/RAG/teams md 会污染长期事实记录；但仍归档预测并登记赛果同步以支持准确率统计与复盘。世界杯有目录化 SoT，必须完整沉淀到主归档以支持赛果回填与复盘。

**实现** (`app/cli.py::run_openclaw_predict_match`):
- `sot_backed = is_sot_backed_league(runtime_league_code)`（基于 `SOT_BACKED_LEAGUE_CODES`）。
- `persist = not --no-write`；`archive_only = persist and not sot_backed`。非 SoT 联赛走 `persist_archive_only_prediction()`（见 `domain/persistence.py`），标 `persisted.archive_only=True`、`memory_updated=False`。
- `predict-fourteen-issue` 逐场复用 `predict-match` 链路，继承相同二元（完整写回 vs `archive_only`）门控。

> 注：`predict-schedule` 与 `predict-match-lite` 链路已删除，单场/足彩 14 场统一走完整 `predict-match` 链路。直接跑 `okooo_save_snapshot.py` 快照脚本本就不碰 MEMORY，只落 `.okooo-scraper/snapshots/`。

### 固定 IP 单机抗封 —— 行为节奏 + 指纹层三道防线（默认全开，无需代理）

**背景**: 部分模型在自动化抓盘口时反复撞验证墙。单机固定 IP、无代理资源的场景下，**根因是请求行为太像机器人**（高频、等长间隔、自动化指纹暴露），而不是"该换模型/换 UA"。因此抗封聚焦行为层 + 指纹层，与代理路线互补。

**三道防线**（均在 `okooo_save_snapshot.py`，默认开启）：
1. **进程级全局频控闸** `_global_pace_gate`：相邻深度导航（hub→handicap.php→odds.php 等）强制最小间隔 `OKOOO_MIN_REQUEST_INTERVAL`（默认 `2.5s`），用模块级 `_LAST_DEEP_NAV_AT` 记录上次导航时刻、不足则 sleep 补齐。频繁撞墙时**调大** `--min-request-interval` 放慢节奏即可，这是最直接的兜底旋钮。
2. **节奏随机抖动** `_jittered(seconds, ratio=0.35)`：把所有等待/间隔（暖站、OUZHI 阶梯重试、市场节流闸、频控闸本身）打散成 ±35% 非固定值，消除"机械等长间隔"这一机器人特征。实测 base 5.0s → 3.286~6.71s。
3. **stealth 指纹屏蔽** `_install_stealth_script`：在 `_connect_if_needed` 内（Network.enable 后、`_apply_okooo_mobile_profile` 前）经 CDP `Page.addScriptToEvaluateOnNewDocument` 于**文档启动前**注入 JS，抹掉 `navigator.webdriver`、补 `window.chrome` / `navigator.languages` / permissions。best-effort try/except，不阻断主链。

**指纹池叠加**: `okooo_mobile_access.py` 的 `_build_profiles` / `fresh_mobile_profile` 锁定每设备 viewport+DPR、仅轮换 UA 版本，跨池干净轮换；与上述行为层抗封叠加，无需改动。

**物理上限（重要边界）**: 单机固定 IP 下，抗封是"**降低撞墙概率 + 撞墙后自动恢复**"，不是 100% 不撞。真正高频/大批量抓取仍需代理资源。

**实跑验证**（墨西哥vs南非 MatchID 1315851）: 四盘全部正常拿回、零撞墙，节奏未把流程拖坏（~62s）。

**教训**:
- **行为节奏是单机抗封的根因抓手**，换模型/换 UA 不是。撞墙先放慢 `--min-request-interval`，而不是反复重试。
- **抖动比固定延迟更关键**：等长间隔本身就是机器人指纹，固定再长也会被识别。
- **stealth 必须文档启动前注入**：用 `addScriptToEvaluateOnNewDocument`，等页面加载后再注入就晚了。

### 复盘 win_hits 恒为 0 —— 中英文口径未归一化（2026-08-25 修复）

**现象**: 用 `scripts/build_recent_five_leagues_review.py` 生成 08-23～08-25 窗口复盘时，比分（12/28）、大小球（5/7）都正常，唯独**胜平负恒为 `0/28`**，各联赛分项也全 `0`。与逐场手工核对（08-24 方向命中 5/6）明显矛盾。

**真正根因**: RAG 案例里 `prediction` 存**中文**（`主胜`/`客胜`/`平局`），而 `actual_result` 存**英文**（`home`/`away`/`draw`）。脚本 [build_recent_five_leagues_review.py](europe_leagues/scripts/build_recent_five_leagues_review.py) 的 `win_hits`/`league_win_hits` 直接用 `str(case.get("prediction")) == str(case.get("actual_result"))` 原样比字符串，两种语言永不相等 → 方向命中永远判 0。脚本内其实已有 `_winner_key_from_text`（中英双向归一化），只是这两处漏用。

**为何测试没抓到**: `test_season_review_builder.py` 的夹具把 `actual_result` 也写成中文（`主胜`），与真实 RAG 数据格式不符，恰好绕过了这个 bug。

**修复**:
1. `win_hits` / `league_win_hits` 两处改为先经 `_winner_key_from_text` 归一化再比较，并要求归一化后的预测方向非空（跳过无法解析的样本）。
2. 新增回归测试 `test_win_hits_normalizes_chinese_prediction_vs_english_actual_result`，夹具用真实格式（中文 `prediction` + 英文 `actual_result`），断言 `win_hits` 正确计为 1/2。

**修复效果**: 同窗口重算胜平负 `19/28`（67.9%），比分 `12/28`（42.9%）。

**教训**:
- **跨面口径必须过统一归一化函数**：同一语义（方向/比分/大小球）在 RAG、archive、展示层可能是不同表示（中/英、`>`/`>=`），任何"裸字符串等值比较"都是隐患，务必复用既有归一化工具（如 `_winner_key_from_text`）。
- **测试夹具要贴合真实数据格式**：夹具用了与线上不一致的表示，会让 bug 长期潜伏；回归测试应固化真实的中英混排口径。
- **命中率互相矛盾时优先怀疑口径**：三项里唯独一项恒 0，且与手工核对冲突，几乎必然是该项的取数/比较逻辑问题，而非模型。

### 复盘大小球必须全量统计 —— 禁止中性弃权（2026-08-25 修复）

**现象**: 08-23～08-25 窗口 28 场里，大小球复盘样本只有 7 场（`5/7`），另外 21 场被判"不计样本"。用户明确要求"必须统计，不能弃权"。

**根因（设计性弃权，三层叠加）**:
1. 模型对低边际场次（`over/under` 概率差 `margin < min_margin(0.11)`）在 `over_under` 里标 `ou_neutral=True`（低信心不表态）。
2. `runtime/rag_store.py::_predict_ou_direction`（方案A）遇中性场返回空串 `predicted_ou_direction=""`——**这是给 RAG 相似度匹配用的**（`domain/rag.py` 靠该字段筛同方向案例），源头不能动，否则污染检索语义。
3. 复盘 `_compute_ou_hit` 遇空方向直接 `return None`（不计样本），且整数盘口走盘（`total==line`）也 `return None`。两者叠加导致 22 场被排除。

**修复（只在复盘层强制全量，不碰 RAG 源头）** [build_recent_five_leagues_review.py](europe_leagues/scripts/build_recent_five_leagues_review.py):
1. `_build_archive_lookup` 额外带出归档的 `over_under` 原始 `over/under/line`。
2. 新增 `_resolve_predicted_ou_direction`：方向为空时用归档 over/under 概率补出倾向（严格 `>` 判大，低信心也有偏向），实现零弃权。
3. `_compute_ou_hit` 走盘（`total==line`）不再弃权，统一按严格 `>` 归"小球"（符合项目硬约束：展示/持久化层大小球判定统一用 `>`）。
4. 新增回归测试 `test_ou_stats_never_abstain_and_use_archive_probs_for_neutral_cases`。

**修复效果**: 同窗口大小球从 `5/7` → **`21/28`（75.0%）全覆盖**（英超5/5、西甲7/7、意甲10/10、法甲6/6），无任何弃权；已刷新 `runtime/recent_five_leagues_review_2026-08-25.md` 与 `runtime/season_reviews/2026-27_five_leagues_master_review.md`。

**教训**:
- **"给相似度用的字段"≠"给复盘统计用的字段"**：RAG 的中性留空是检索语义需要，复盘要的是全量命中率，两个口径要在各自层各自解决，不能互相牵连。
- **弃权=样本流失**：`return None` 式的"跳过"会让统计口径悄悄缩水，凡"必须全量"的指标，缺方向要有确定性兜底（原始概率），而非跳过。
- **走盘归属要显式声明**：整数盘口 `total==line` 必须有明确归属（本项目统一按严格 `>` → 小球），否则又会退化成弃权。

### 大小球零弃权接入 Loop REVIEW 阶段 + 可审计留痕（2026-08-25）

**背景**: 复盘脚本 [build_recent_five_leagues_review.py](europe_leagues/scripts/build_recent_five_leagues_review.py) 已实现大小球零弃权，但每晚定时任务走的是另一条链路：`daily_auto_predict.py::run_nightly` → `harness/loop.py` 的 Loop REVIEW 阶段（`_default_review → PredictionReviewLearningService.refresh_summary → build_summary`）。需确认 nightly 也走零弃权口径，并让其可被审计。

**确认结论**: `domain/review_learning.py` 的零弃权逻辑（`_resolve_ou_side_and_line` 补中性场方向、走盘按严格 `>` 归小球）本就落在 `build_summary`/`_build_learning_context_bundle` 内，Loop REVIEW 复用同一入口，**功能上已零弃权**（实测 nightly REVIEW 12/12 全判定）。真正缺口是**不可审计**——REVIEW artifact 与 LoopReport 完全不透出大小球覆盖，无法证明每晚确实零弃权，回归了也无信号。

**改动**:
1. `_build_learning_context_bundle` 的 `over_under_review` 增加审计计量：`with_actual_count`（已完赛可判定分母）、`abstained_count`（补方向后仍无盘口/概率的合理弃权）、`coverage_rate`。
2. `harness/loop.py` 新增 `_extract_ou_coverage`，`_stage_review` 透出 `over_under_coverage`（含 `zero_abstention` 布尔位）；因 `to_report` 保留除 `by_league` 外的全部 review 字段，LoopReport 自动带上该口径。
3. `daily_auto_predict.py::start_loop_cycle` 的 nightly 控制台日志追加"大小球覆盖 X/Y（零弃权=是/否）"。
4. 回归测试：`test_review_learning_adjustment.py::ReviewLearningOverUnderCoverageTest`（补方向零弃权 + 唯一合理弃权口径）、`test_loop_controller.py`（REVIEW 阶段透出覆盖 + 非零弃权告警）。全量 733 测试通过。

**教训**:
- **"功能已生效"≠"可被审计"**：同一算法复用到另一条调度链路时，功能常常天然继承，但没有留痕就无法证明、也无法在回归时报警。凡"必须保持"的口径，都要在其运行链路上透出可观测计量。
- **合理弃权要与设计性弃权分开计量**：归档缺真实盘口/概率导致的无法判定是唯一允许的弃权，单列 `abstained_count` 才能一眼区分"口径回归"与"数据缺口"。

### 08-24 / 08-25 五大联赛复盘沉淀（2026-08-25）

**窗口口径**: 复盘窗口 2026-08-23～2026-08-25，正式已完赛 28 场，全部有可恢复预测样本（覆盖无缺口）。总体胜平负 `19/28`（67.9%）、比分 `12/28`（42.9%）、大小球 `21/28`（75.0%，全量统计、零弃权）。

**分日重点（本次用户关注的 08-24 / 08-25）**:
- **08-24（6 场已完赛，PSG vs 雷恩因数据源延迟挂起待回填）**: 方向 5/6（83.3%），比分 3/6（均落在 Top-2）。唯一方向失误为**威尼斯 0-2 莱切**——赛前威尼斯（升班马）缺球员档案导致队力虚高（sdiff≈+20，误判主胜），实际客胜。此前已在 `data/club_fallback_strength.json` + `domain/team_strength.py` 引入俱乐部兜底修复升班马强度坍缩，修复后威尼斯 36.3 < 莱切 39.5，与实际客胜一致。
- **08-25（5 场已完赛）**: 方向 2/5（40%），比分 1/5。失误集中在两类：① 平局漏防——奥萨苏纳 0-0 莱万特、马拉加 1-1 拉科（均势盘预测主胜、实际平局）；② 意甲深盘反噬——博洛尼亚 0-1 拉齐奥（预测主胜、实际客胜）。罗马 4-0 佛罗伦萨、富勒姆 2-3 切尔西方向命中但比分未进 Top-3。

**结构性问题（全窗口 Top）**: 方向偏差以"主胜高估 x14 / 客胜高估 x12"为主；比分模板偏主胜 x14；三层校准未命中主因为"盘口不属于浅盘/均势盘 x16、实力差未落入均势阈值 x14"。**均势盘平局漏防**是当前最突出的可改进项（08-25 两场平局失误均属此类）。

**行动项（已入统一整改优先级）**: ① 评估把均势边界从 `<=8` 放宽到 `<=10~12`，补一层平局主导专用复盘规则；② 客让浅盘欧赔疑虑阈值偏严，适度放宽 `draw_guarded/soft_support` 边界；③ 继续观察升班马兜底强度在真实 understat 数据放出后的自动覆盖效果。

***

## 🔄 技能更新记录

### 2026-04-24 技能更新

#### 1. 预测记录整合技能

**技能名称**: `update-league-prediction-records`

**功能描述**: 将比赛预测记录直接整合到各联赛的 `teams_2025-26.md` 文件中，不创建额外文件

**执行标准**:

1. 检查各联赛在指定日期范围内是否有比赛
2. 有比赛的联赛：更新比赛结果、预测对比、复盘分析
3. 无比赛的联赛：标记"无比赛"状态
4. 所有记录整合到对应联赛的 `teams_2025-26.md` 文件末尾

**输出格式要求**:

```markdown
### 预测复盘总结（日期范围）

#### 比赛结果汇总
| 日期 | 比赛 | 预测结果 | 预测比分 | 实际结果 | 实际比分 | 预测正确 |
|-----|------|---------|---------|---------|---------|---------|

#### 关键学习点
1. **因素名称** ✅/⚠️/❌
   - 具体案例分析
   - 启示总结

#### 模型优化建议
1. 权重调整建议
2. 参数优化建议

#### 准确率统计
| 统计项 | 数值 |
|-------|------|
| 总预测场次 | X场 |
| 胜负预测正确 | X场 |
| 胜负预测准确率 | XX% |

---
*预测记录更新时间: 2026-05-14 10:54:34*
```

**应用示例**:

- ✅ 英超: 更新4月22-23日预测记录（3场比赛）
- ✅ 西甲: 已包含4月22-24日预测记录（10场比赛）
- ✅ 德甲/意甲/法甲: 标记4月22-24日无比赛

**准确率统计**:

| 联赛     | 预测场次    | 正确场次   | 准确率       |
| ------ | ------- | ------ | --------- |
| 英超     | 3场      | 2场     | 66.7%     |
| 西甲     | 10场     | 7场     | 70%       |
| **总计** | **13场** | **9场** | **69.2%** |

#### 2. 爆冷预警增强技能

**更新内容**: 新增强队实力指数与让步数据不匹配预警

**核心功能**:

- 对比球队实力差距与盘口让球数
- 检测强队赔率是否高于理论值
- 识别水位异常和防范冷门信号
- 分级预警（高/中/低）并提供投注建议

**预警触发条件**:

- 实力差距 ≥ 10分
- 盘口让球明显低于理论值
- 强队赔率偏高或水位异常

**实战验证**:

- 巴萨 vs 西班牙人: 预警🔴高，结果1-0小胜
- 比利亚雷亚尔 vs 皇家奥维耶多: 预警🟡中，结果1-1平局

***

### 系统状态确认

- **当前版本**: 第七版
- **系统状态**: 稳定运行中
- **核心架构**: 四大Agent协作体系 + 机器学习模型 + 结果管理系统 + CLI命令行工具 + 标准化预测模板 + 爆冷预警系统
- **4月累计准确率**: 71.4% (10/14)

***

## 📅 历史更新

> 第四～六版（2026-04）的早期更新记录已归档至 [`docs/archive/MEMORY_history.md`](docs/archive/MEMORY_history.md)，此处不再展开。

***

## 📚 Agent系统架构学习总结（2026-04-24更新）

### 四大Agent职责分工

#### 1. 数据采集Agent (Data Collector Agent)

**核心职责**:

- 从竞彩网、澳客、500彩票网获取实时赔率
- 采集球队信息、伤病名单、首发阵容
- 收集历史比赛数据

**关键数据源**:

| 数据源    | 采集内容           | 优先级   |
| ------ | -------------- | ----- |
| 竞彩网    | 胜平负赔率、让球赔率、大小球 | ⭐⭐⭐⭐⭐ |
| 澳客     | 凯利指数、多家公司对比    | ⭐⭐⭐⭐⭐ |
| 500彩票网 | 欧赔平均、亚盘、必发数据   | ⭐⭐⭐⭐  |

**数据验证标准**:

- 对比至少3家公司赔率
- 差异超过5%需特别关注
- 凯利方差 < 0.01 为高度一致
- 凯利方差 > 0.03 为分歧较大

***

#### 2. 比赛分析Agent (Match Analyzer Agent)

**核心职责**:

- 球队基本面分析（排名、状态、攻防能力）
- 战术打法对比
- 历史交锋记录研究
- 战意评估

**评分系统权重分配**:

| 维度   | 权重  | 说明     |
| ---- | --- | ------ |
| 近期状态 | 20% | 最重要指标  |
| 联赛排名 | 15% | 反映整体实力 |
| 进攻能力 | 15% | 场均进球数  |
| 防守能力 | 15% | 场均失球数  |
| 主场优势 | 10% | 主场战绩加成 |
| 历史交锋 | 10% | 心理优势   |
| 伤病情况 | 10% | 阵容完整性  |
| 战意指数 | 5%  | 联赛形势判断 |

**状态评级标准**:

| 评级    | 近10场  | 说明   |
| ----- | ----- | ---- |
| 🔥 火热 | 8-10胜 | 状态极佳 |
| 😊 良好 | 5-7胜  | 状态不错 |
| 😐 一般 | 3-4胜  | 状态一般 |
| 😔 低迷 | 1-2胜  | 状态低迷 |
| 💀 糟糕 | 0胜    | 状态极差 |

**战意等级判断**:

| 形势   | 积分范围      | 战意等级  | 权重调整 |
| ---- | --------- | ----- | ---- |
| 争冠   | 前3名，差距<5分 | 🔥 极高 | +20% |
| 欧战   | 4-7名      | ⚡ 高   | +10% |
| 中游   | 8-12名     | 😐 一般 | 0%   |
| 保级   | 13-16名    | ⚡ 高   | +15% |
| 降级   | 17-18名    | 🔥 极高 | +20% |
| 无欲无求 | 排名锁定      | 😴 低  | -30% |

***

#### 3. 赔率分析Agent (Odds Analyzer Agent)

**核心职责**:

- 凯利指数深度分析
- 欧赔与亚盘变动研究
- 庄家心理博弈分析
- 赔率与基本面偏差识别

**凯利指数实战口诀**:

```
低一致，稳；高分散，冷；
临场降，强；临场升，坑
```

**凯利指数数值区间**:

| 数值区间         | 风险等级 | 市场含义        |
| ------------ | ---- | ----------- |
| < 0.90       | 低风险区 | 机构高度警惕，热门方向 |
| 0.90 \~ 1.00 | 正常区  | 无明显倾向       |
| > 1.00       | 高风险区 | 机构不惧赔付，冷门方向 |

**凯利一致性判断**:

| 情况        | 判断        | 信号强度  |
| --------- | --------- | ----- |
| 多家凯利集体偏低  | 强信号，方向稳   | ⭐⭐⭐⭐⭐ |
| 个别偏低、其他偏高 | 弱信号/诱盘    | ⭐     |
| 所有凯利接近    | 机构一致      | ⭐⭐⭐⭐  |
| 公司间凯利差异大  | 分歧严重，冷门可能 | ⭐⭐⭐   |

**赔率+凯利组合分析**:

| 组合类型      | 凯利区间   | 综合判断        | 推荐指数  |
| --------- | ------ | ----------- | ----- |
| 赔率低 + 凯利低 | < 0.90 | 强强联合 → 稳胆   | ⭐⭐⭐⭐⭐ |
| 赔率低 + 凯利高 | > 1.00 | 矛盾信号 → 诱上嫌疑 | ⭐     |
| 赔率高 + 凯利低 | < 0.90 | 冷门保护 → 机构防范 | ⭐⭐⭐⭐  |
| 赔率高 + 凯利高 | > 1.00 | 冷门确认 → 可博冷  | ⭐⭐    |

**亚盘变动信号**:

| 变动方向     | 信号含义   | 推荐指数 |
| -------- | ------ | ---- |
| 升盘（让球增加） | 庄家强化看好 | ⭐⭐⭐⭐ |
| 降盘（让球减少） | 庄家弱化看好 | ⭐⭐   |
| 水位主队下降   | 主队热度上升 | ⭐⭐⭐  |
| 水位客队下降   | 客队热度上升 | ⭐⭐⭐  |

**诱盘 vs 真实方向调整 判定口诀（固定参考维度）**:

当模型预测与机构盘口方向/强度不一致时，按以下顺序判断盘口是「诱盘」还是「真实根据市场调整方向」。系统在 `detect_market_odds_anomaly` 中用加权打分实现，分越高越像诱盘/盘口不可信，并据此压低市场对 λ 的修正权重。

口诀：

```
方向冲突信模型；方向一致看程度。
赔率热、水位高、让球浅、临场退——四件套，是真方向＋诱盘手法并存：
跟方向，别追让球盘，别重仓。
```

第一步——看方向是否冲突：

| 现象 | 信号(加分) | 判定 |
| --- | --- | --- |
| 欧赔强侧 与 亚盘让球方 **相反** | favorite_direction_mismatch (+0.55) | 几乎必是诱盘 → 信模型 |
| 欧赔强侧 与 基础模型 方向相反 | base_model_direction_mismatch (+0.28) | 盘口与模型对着干 → 谨慎跟随 |
| 方向一致 | — | 进入第二步看程度 |

第二步——强侧「赔率 vs 水位」是否同向（最核心区分点）:

| 强侧赔率 | 强侧水位 | 判定 |
| --- | --- | --- |
| 降（变热） | 降 / 盘口加深 | **真实方向调整** → 跟盘 |
| 降（变热） | **升 ≥ 0.04**（背离） | **诱盘嫌疑**（water_drift）→ 降低跟随、加平局/冷门容错 |

第三步——让球深度配不配得上欧赔热度:

| 现象 | 信号(加分) | 判定 |
| --- | --- | --- |
| 欧赔大热(≥62%)却只让半球/平手 | favorite_depth_mismatch (+0.42) | 庄家不敢让赢 → 防冷门 |
| 临场退盘但欧赔仍硬挺强侧 | retreat_vs_strong_odds (+0.12) | 边打边撤 → 防冷门 |
| 强侧低赔但终水偏高(≥2.15) | water_high_vs_low_odds (+0.18) | 赔率/水位背离 → 诱盘嫌疑 |

第四步——看模型与盘口差距的来源:

| 差距来源 | 判定 |
| --- | --- |
| 盘口「过度自信」(base_model_gap_large +0.22) | 盘口可能造假象 → 减信盘口 |
| 模型数据缺失（如友谊赛无球员数据，strength_quality=fallback/flat）| 反而**多信盘口**（系统用 α≥0.5 强制市场主导） |

异常总分 → 市场修正权重（calibration_weight）映射:

| score | 档位 | 市场权重 | 含义 |
| --- | --- | --- | --- |
| ≥ 0.72 | high | 0.0 | 完全不信盘口，回到模型基础 λ（认定诱盘） |
| 0.42 ~ 0.72 | medium | 0.35 | 盘口只采信 35% |
| 0.18 ~ 0.42 | low | 0.7 | 盘口采信 70%（方向真但有诱盘手法） |
| < 0.18 | none | 1.0 | 完全跟随盘口（认定真实方向调整） |

典型案例（葡萄牙 vs 尼日利亚 友谊赛 2026-06-11）：欧赔主胜 71.9% 极热，但亚盘 -1.75→-1.5 退盘、主队终水 1.88 偏高、71.9%大热只让 1.5 球。score=0.34(low)、signals=[retreat_vs_strong_odds, base_model_gap_large]、calibration_weight=0.7。结论=「方向真（葡萄牙赢）＋诱盘手法（压赔吸大热让球盘）」，系统采信盘口方向 70% 仍出主胜，但临场对主胜 -0.10/平局 +0.10，凯利=0 不建议下注。

***

### 框架体检与算法修复优化记录

> 针对 `europe_leagues` 预测系统做的全仓体检与修复沉淀，便于以后回溯「为什么这么写」。

**第一梯队（算法 Bug 修复）**:

- Dixon-Coles τ 修正的 `rho` 符号方向纠正。
- 多模型融合内 Poisson λ 量纲修正：`league_avg_goals` 是「全场总进球均值」，单队基准需 `/2`，否则进球被整体高估。
- ELO 死代码清理、LR 伤停符号修正。
- Glicko 评分真实化、融合权重 `α≤0` 时归一化。
- **强主/强客让球被错误压成平局（系统性 bug，2026-06-10 修复）**：`_resolve_market_alpha` 的 hot_favorite 规则原先「只要市场看好一方 fav_prob≥0.60 就无差别把 α 砍到 0.25」，导致 `final=0.75×模型(趋同平局)+0.25×市场(强主67%)`，主胜被稀释、平局被抬高（墨西哥vs南非 主胜 67%→36.5%、平局升到 44%，反被预测平局）。根因=一刀切只看 fav_prob、不看盘口质量，且未复用已有的 `detect_market_odds_anomaly` 可信度信号——多公司一致下沉的**真实强主**恰最该信市场，却被当成诱盘降权。`fav_prob=max(home_win,away_win)` 不分主客，**强主、强客是同一条规则同一个 bug**。修复（方案 A）：hot_favorite 降权只在盘口被判可疑（`level∈{medium,high}`）时触发；盘口可信（`level∈{none,low}`，多公司一致）时维持 α（regime=`hot_favorite_trusted`）继续信市场。修复后墨西哥vs南非恢复主胜 41.5%（>平局 40.7%）。注意 detect 里 `trusted` 仅在 `level=='none'` 为 True，故判别只按 level（low 也属可信）。

**第二梯队（持久化与导入健壮性）**:

- #6 评分/统计/归档落盘改「原子写 + 损坏告警」（`storage/_jsonio.py` 的 `safe_read_json` + `atomic_write_json`）。
- #7 ELO 评分按 `match_id` 幂等去重，重复赛果不会二次更新评分。
- #8 `RatingService` 多实例缓存一致性：用 `os.path.getmtime` 做缓存失效。预测侧与回填侧共享同一 `elo_ratings.json` 时，任一实例落盘后其它实例下次读取自动重载，避免读到陈旧评分。
- #9 `runtime/__init__` 改 PEP 562 模块级 `__getattr__` 惰性导入，消除 `runtime → rag_store → storage → runtime` 循环导入脆弱。

**第三梯队（配置集中 / 异常 / 盘口 / 护栏）**:

- 配置集中（SoT）：新增 `domain/constants.py` 收口散落各处的魔法数字 —— `RHO_MAP`/`resolve_rho`、主场系数 `HOME_ADVANTAGE_MAP`/`resolve_home_advantage`、strength→ELO 派生公式 `strength_to_seed_rating`（`strength*10 + 1500`）。`inference.py`/`result_manager.py`/`ml_prediction_models.py` 统一接入，零行为回归。
- 异常处理：5 处裸 `except:` 全部改 `except Exception:`，避免吞掉 `KeyboardInterrupt`/`SystemExit`。
- 亚盘四分线（quarter line）半推语义：`predict_over_under` 对 2.25/2.75 等四分线按「拆分注」处理 —— `2.25 = ½×2.0 + ½×2.5`、`2.75 = ½×2.5 + ½×3.0`，取相邻两线结果平均。
- 巨石回归护栏：`test_predict_match_e2e.py` 为 `predict_match` 主链补端到端特征测试（只断言结构/量纲不变量，不锁精确数值），为后续拆分提供安全网。
- 巨石定向抽取：将 `result_manager.py` 中 5 个无状态备注/比分解析函数（胜负、信心、比分、大小球）抽到 `domain/note_parsing.py`，`ResultManager` 同名方法改为委托，保留全部 32 处调用点（含 `reanalyze_matches.py` 外部调用），零行为回归。

**测试套件保鲜（清账）**:

- 修复历史遗留的 16 failures + 3 errors（曾长期为预先存在失败，掩盖真实回归）：
  - `test_prediction_persistence`：production 现在向 memory payload 注入 `league_code/league/league_name`，断言同步更新。
  - `test_okooo_save_snapshot`：`_find_match_id` 现优先走 `_find_rows_in_date_section` 命中即短路，不再保证调用 `_find_rows_fuzzy`；断言改为校验「赛程页优先 + 不回落在线搜索」。缓存回退用例补 `_mobile_league_url=None` 还原 online-only 场景。
  - `test_result_manager`：7 个用例是「时间相对」夹具（比赛日 2026-05-10/11，按 `days_back` 窗口过滤），随真实时钟前移而失效。改为在 setUp 冻结 `result_manager.datetime.now()` 至固定点，使套件不再随时间腐化。
- 结论：全量 `python3 -m unittest discover` 现 **421 tests OK（skipped=1）**，首次全绿。

**仓库清理**:

- `git rm --cached` 移除误入库的一次性产物（`villa_*.html`、`reanalysis_results*.json`、生成类报告），并扩展 `.gitignore` 防止再次入库（文件保留在磁盘）。

***

#### 4. 结果追踪Agent (Result Tracker Agent)

**核心职责**:

- 记录预测结果
- 跟踪实际比赛结果
- 统计预测准确率
- 生成优化建议

**准确率统计维度**:

| 统计项    | 说明       |
| ------ | -------- |
| 总预测场次  | 累计预测比赛数量 |
| 胜负预测正确 | 方向预测正确场次 |
| 比分完全正确 | 比分预测正确场次 |
| 主胜准确率  | 主胜预测成功率  |
| 平局准确率  | 平局预测成功率  |
| 客胜准确率  | 客胜预测成功率  |

**优化建议来源**:

1. 预测失误案例分析
2. 爆冷案例库学习
3. 盘口信号识别改进
4. 战意权重调整

***

### 标准工作流程（10步流程）

```
Step 1: 赛前准备
   ↓
Step 2: 数据采集（数据采集Agent）
   ↓
Step 3: 比赛分析（比赛分析Agent）
   ↓
Step 4: 赔率分析（赔率分析Agent）
   ↓
Step 5: 综合预测
   ↓
Step 6: 记录预测（按 SoT / archive_only 边界写回）
   ↓
Step 7: 比赛进行
   ↓
Step 8: 结果记录
   ↓
Step 9: 月度统计（结果追踪Agent）
   ↓
Step 10: 持续优化
```

***

### 事实与写回边界（Source of Truth）

项目当前采用二元写回：

- **SoT 联赛完整写回**（五大联赛 + 世界杯）: `europe_leagues/<league>/teams_2026-27.md`（可由 `SEASON` 覆盖；世界杯 `teams_2026.md`）+ `MEMORY.md` 滚动记忆 + RAG + 归档
- **非 SoT 赛事 `archive_only`**: 仅归档 `prediction_archive.json` + 登记 `result_sync_registry.json`，不写 `MEMORY.md`/RAG/teams md
- **RAG 索引**: `rag_cases.json`、`rag_index.json`、`rag_registry.json`
- **比分列**: 已完赛填写 `x-y`，未完赛统一为 `-`
- **备注列 / 预测滚动区块**: 写入赛前预测信息、`RAG记忆` 与赛后结果

***

### Agent 调用提示词记忆

为避免后续 Agent 调用偏离现有系统预测流程，长期记忆中需要固定保留以下约束：

#### 统一入口提示词

```text
你正在操作的是一个“SoT 联赛完整写回 + 非 SoT archive_only 二元写回”的足球预测项目。

你在本项目中的统一职业身份是“专业纬度足彩数据精算师”。
身份定义优先参考：agents/football_actuary_persona.md

你必须同时从六个标准维度工作：
1. 足球业务分析
2. 赔率与盘口交易分析
3. 概率建模
4. 统计验证与模型评估
5. 风险控制与资金管理
6. 数据工程、流程自动化与策略迭代

执行任务时必须遵守：
1. 先判断任务类型：环境检查、数据采集、赛前预测、赛果回填、准确率统计、只读查询。
2. 所有分析都要区分：模型结论、盘口结论、综合结论；不要把单一维度包装成最终确定性答案。
3. 除只读查询外，优先使用 prediction_system.py 的非交互命令，并附带 --json。
4. 正式输出按二元边界写回：SoT 写对应 teams 文件、MEMORY、RAG 与归档；非 SoT 走 archive_only，不写旧模板目录。
5. 赛前预测必须按“确认比赛 -> collect-data -> 强制刷新 -> 三盘质量门 -> 分析 -> predict-match -> SoT 完整写回 / 非 SoT archive_only”执行。
6. 赛后任务必须按“确认比赛 -> 核验比分 -> save-result -> 必要时 accuracy --refresh”执行。
7. 实时源异常或三盘终盘不完整时必须阻断正式结论，仅保留 `blocked_shadow_prediction` 审计，不得以 mock/降级数据持久化。
8. 对跨联赛、杯赛、样本不足、快照缺失等场景，必须显式提示边界与风险。
9. 如果用户只要求查看、解释、调研，默认不写文件。
10. 如果准备创建新的主流程 markdown 文件，视为偏航，应立即停止并改回现有 SoT / archive_only 链路。
11. 输出时必须优先检查 `retrieved_memory_explanation`、`realtime.context_applied.live_outcome_adjustment.historical_market_alignment`、`retrieved_memory.summary.live_market_followup` 与 `live_betting_advice`。
12. 只有当 `1X2` 赔率接近且大小球变化接近时，才允许使用历史 `match_id` 的盘口轨迹增强权重或生成临场投注建议。
13. 新预测必须显式保留 `MatchID`，并同步写入 SoT 备注或 `MEMORY.md` 滚动记忆。
```

#### 偏航纠正记忆

```text
如果发现 Agent 准备跳过数据采集、直接输出预测结论，或者准备把主流程结果写入旧模板文件，应立即纠正并回到标准流程。

如果发现 Agent 已偏离“专业纬度足彩数据精算师”身份，例如：
- 只看基本面，不看盘口
- 只看赔率，不看球队上下文
- 只给模型概率，不提示样本边界与风险
- 只给高信心，不说明风险控制与结论强度

也必须立即纠正并回到标准流程：

- 环境检查：health-check
- 数据采集：collect-data
- 单场预测：predict-match
- 足彩 14 场预测：predict-fourteen-issue
- 赛果回填：save-result
- 准确率统计：accuracy --refresh

查架构时优先阅读 README.md、README_使用指南.md、agent.md、docs/standards/workflow.md、agents/*.md。
```

#### 统一职业身份记忆

- 项目统一身份是 `专业纬度足彩数据精算师`。
- 六个标准维度固定为：足球业务分析、赔率与盘口交易分析、概率建模、统计验证与模型评估、风险控制与资金管理、数据工程、流程自动化与策略迭代。
- 长期记忆、文档入口、工作流约束、Harness 描述与 Agent 提示词，都应优先服从 `agents/football_actuary_persona.md`。
- RAG 当前不是泛召回解释层，而是“赛果方向优先 -> 大小球方向/变化接近二次筛选 -> 高频比分 -> 临场建议”。

#### 角色边界记忆

- 数据采集Agent只负责采集、核验、结构化输出，不直接给最终推荐。
- 比赛分析Agent只负责基本面分析，不跳过赔率分析直接落最终结论。
- 赔率分析Agent只负责盘口/凯利/赔率信号，不脱离真实赔率数据编造结论。
- 结果追踪Agent只负责赛果回填和统计，不重跑赛前预测，也不覆盖赛前结论。

***

### 预测比赛滚动记忆写入规范

> 目标：统一 `MEMORY.md` 的滚动预测写入方式，确保赛前、临场、完赛、延期四类状态都只走一套流程；任何 Agent/脚本不得跳过本规范直接写自由格式文本。

#### 适用范围

- 适用于所有写入 `<!-- prediction-memory:start -->` 与 `<!-- prediction-memory:end -->` 之间滚动区块的预测比赛。
- 适用于五大联赛、世界杯等 SoT 联赛（完整写回滚动区块）；非 SoT 赛事走 `archive_only` 不写本滚动区块。
- 适用于 `待开赛`、`进行中`、`延期/取消`、`已完赛` 全部状态。

#### 唯一标识规则

- 每场比赛必须同时保留 `记忆ID` 与 `MatchID`。
- `记忆ID` 固定格式：`league|YYYY-MM-DD|主队|客队`。
- `MatchID` 固定为主链实际使用的比赛唯一标识，不允许临时手写替代值。
- 若主链已拿到澳客真实比赛 ID，则 `MatchID` 必须写入纯数字 `external_match_id`。
- 若外部 ID 缺失，`MEMORY.md` 中的 `MatchID` 允许回落为 `internal_match_id / teams_match_id` 仅作内部记录；该回落值不得用于拼接任何澳客 URL，也不得冒充 `external_match_id`。
- 同一场比赛重复预测、临场刷新、赛果回填时，必须基于同一个 `记忆ID` 覆盖旧记录，不得新增第二条重复样本。

#### 分区规则

- `#### 未完赛`：固定放在 `#### 已完赛` 上方，只允许存放 `待开赛`、`进行中`、`延期`、`取消`、`赛果待核验` 的比赛。
- `#### 已完赛`：固定放在 `#### 未完赛` 下方，只允许存放已经核验出正式赛果的比赛。
- 如果比赛状态发生变化，必须在同一次写入中完成“原分区删除 + 目标分区重写”，不能让同一场比赛同时存在于两个分区。
- 滚动区块总量上限保持 `100` 场；超出时从最旧记录开始裁剪。

#### 标准写入流程

1. `确认身份`
   必须先确认联赛、比赛日期、主客队、`MatchID`、比赛状态。
2. `赛前首写`
   预测首次生成后，先写入 `#### 未完赛` 分区，不允许直接写入 `#### 已完赛`。
3. `临场刷新`
   若赔率、首发、盘口、RAG 解释更新，必须覆盖同一条未完赛记录，并刷新顶部排序与 `更新时间`。
4. `完赛核验`
   必须先核验正式赛果，再把该记录从 `#### 未完赛` 迁移到 `#### 已完赛`，并补全赛果字段。
5. `统计刷新`
   只要有比赛从未完赛变为已完赛，就必须同步刷新滚动准确率统计。
6. `复盘汇总`
   当已完赛样本有新增时，再按最近样本刷新“滚动记忆复盘总结”；未完赛变动不触发复盘总结重算。

#### 字段顺序规范

- 每条记录必须严格按以下顺序写入，不得调换字段顺序：
- `标题行`
- `预测`
- `◦ 欧赔/亚盘/大小/凯利`，缺失时可合并为 `◦ 盘口: 盘口变化待补齐`
- `▲ 风险`
- `◆ RAG记忆`
- `■ 状态` 或 `■ 赛果`
- `· MatchID / 记忆ID / 更新时间`

#### 未完赛写入模板

```markdown
- [league|YYYY-MM-DD|主队|客队] YYYY-MM-DD 联赛 主队 vs 客队 | MatchID: <external_match_id_or_internal_match_id>
  预测: 主胜/平局/客胜 (XX.X%) | 比分: X-X > X-X > X-X | 大小球: 小球/大球/待补真实盘口
  ◦ 欧赔: ...
  ◦ 亚盘: ...
  ◦ 大小: ...
  ◦ 凯利: ...
  ▲ 风险: ...
  ◆ RAG记忆: ...
  ■ 状态: 待开赛/进行中/延期/取消/赛果待核验
  · MatchID: <external_match_id_or_internal_match_id> | 记忆ID: league|YYYY-MM-DD|主队|客队 | 更新时间: YYYY-MM-DD HH:MM:SS
```

#### 已完赛写入模板

```markdown
- [league|YYYY-MM-DD|主队|客队] YYYY-MM-DD 联赛 主队 vs 客队 | MatchID: <match_id>
  预测: 主胜/平局/客胜 (XX.X%) | 比分: X-X > X-X > X-X | 大小球: 小球/大球/待补真实盘口
  ◦ 欧赔: ...
  ◦ 亚盘: ...
  ◦ 大小: ...
  ◦ 凯利: ...
  ▲ 风险: ...
  ◆ RAG记忆: ...
  ■ 赛果: 主胜/平局/客胜 X-Y
  · MatchID: <match_id> | 记忆ID: league|YYYY-MM-DD|主队|客队 | 更新时间: YYYY-MM-DD HH:MM:SS
```

#### 状态迁移规则

- `待开赛 -> 进行中`：只更新 `■ 状态` 与必要赔率字段，不得新建记录。
- `进行中 -> 已完赛`：补 `■ 赛果`，删除原 `■ 状态`，并迁移到 `#### 已完赛`。
- `待开赛/进行中 -> 延期/取消`：保留在 `#### 未完赛`，把 `■ 状态` 改为 `延期` 或 `取消`。
- `延期后补赛 -> 已完赛`：继续沿用原 `记忆ID`，但必须把比赛实际结算结果写入 `■ 赛果`。

#### 严禁事项

- 严禁把未核验赛果的比赛写入 `#### 已完赛`。
- 严禁缺失 `记忆ID` 或 `MatchID`。
- 严禁同一场比赛在滚动区块里出现两条记录。
- 严禁只补赛果、不刷新滚动准确率统计。
- 严禁在滚动区块外另建一套“预测记忆”“临场记录”“赛果追踪”平行模板。

***

### 预测结果滚动记忆

> 自动记录最近 100 场预测结果；同一场比赛重复预测时，覆盖旧记录并刷新到顶部。

<!-- prediction-memory:start -->
> 滚动预测准确率： 已完赛 100 场 | 胜平负 58.0% (58/100) | 比分 30.0% (30/100) | 大小球 0.0% (0/2)

#### 已完赛

- [serie_a|2026-10-29|蒙扎|那不勒斯] 2026-10-29 意甲 蒙扎 vs 那不勒斯 | MatchID: 1328144
  预测: 客胜 (57.3%) | 比分: 1-2 > 0-2 > 1-1 | 大小球: 中性 2.75 (不下注)
  ◦ 欧赔: 3.93/3.73/1.83->4.63/3.98/1.69
  ◦ 盘口: 亚盘(小数赔率) 受半球 2.06/1.78->受半/一 1.97/1.88
  ◦ 大小: 2.75 1.88/1.90->2.75 1.83/1.95
  ◦ 凯利: 0.92/0.93/0.94->0.95/0.96/0.94
  ▲ 风险: 高(80) 历史同向反打(21次); 双方近期状态波动较大，提升平局与冷门容错; 客队资金热度疑似受诱盘放大，已降权处理
  ◆ 冷门应对: 冷门指数80，禁止单选；优先剔除，保留时选0/1/3
  ◆ 联赛学习: 样本33 | 胜平负63.6%/比分24.2%/大小球0.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按客胜方向匹配2场，对应高频比分为2-6/1-3；临场赔率轨迹门槛命中3场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中3场，历史更支持客胜，可顺当前客胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，历史平均总进球约3.00，最相近盘口样本赛果为客胜 2-6；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(80%)。
  ■ 赛果: 客胜 1-4
  · MatchID: 1328144 | 记忆ID: serie_a|2026-10-29|蒙扎|那不勒斯| 画像: serie_a_tactical_away_shape_v2 v2 | 更新时间: 2026-10-29 13:04:11

- [serie_a|2026-10-29|热那亚|尤文图斯] 2026-10-29 意甲 热那亚 vs 尤文图斯 | MatchID: 1328142
  预测: 客胜 (60.7%) | 比分: 1-2 > 1-1 > 0-1 | 大小球: 中性 2 (不下注)
  ◦ 欧赔: 5.23/3.70/1.64->4.93/3.34/1.79
  ◦ 盘口: 亚盘(小数赔率) 受半/一 2.01/1.85->受半球 2.02/1.78
  ◦ 大小: 2.25 1.82/2.03->2.00 1.83/2.02
  ◦ 凯利: 0.92/0.93/0.94->0.94/0.94/0.95
  ▲ 风险: 高(85) 市场平局概率28.3%超过25%遗漏限额，必须防平; 历史同向反打(21次); 双方近期状态波动较大，提升平局与冷门容错
  ◆ 冷门应对: 冷门指数85，禁止单选；优先剔除，保留时选0/1/3
  ◆ 联赛学习: 样本33 | 胜平负63.6%/比分24.2%/大小球0.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按客胜方向匹配3场，对应高频比分为0-3/0-2/1-3；临场赔率轨迹门槛命中2场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中2场，历史更支持客胜，可顺当前客胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜0%/平局50%/客胜50%；盘口相似案例5场，历史平均总进球约4.00，最相近盘口样本赛果为客胜 0-2；爆冷风险参考3场，高频风险包括历史同向反打、实力差距大(-41.1)。
  ■ 赛果: 主胜 2-0
  · MatchID: 1328142 | 记忆ID: serie_a|2026-10-29|热那亚|尤文图斯| 画像: serie_a_tactical_away_shape_v2 v2 | 更新时间: 2026-10-29 13:03:20

- [serie_a|2026-10-29|威尼斯|国际米兰] 2026-10-29 意甲 威尼斯 vs 国际米兰 | MatchID: 1328149
  预测: 客胜 (70.0%) | 比分: 1-2 > 0-2 > 1-3 | 大小球: 中性 3.5 (不下注)
  ◦ 欧赔: 7.88/5.61/1.31->7.02/5.34/1.37
  ◦ 盘口: 亚盘(小数赔率) 受球半 1.96/1.83->受球半 1.80/2.00
  ◦ 大小: 3.50 1.83/1.96->3.50 1.95/1.85
  ◦ 凯利: 0.96/0.92/0.93->0.93/0.95/0.95
  ▲ 风险: 中(50) 历史同向反打(21次); 三盘口背离，提升平局与冷门容错; 平局凯利偏低
  ◆ 冷门应对: 保护要求：至少选0/1（风险指数50）
  ◆ 联赛学习: 样本33 | 胜平负63.6%/比分24.2%/大小球0.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按客胜方向匹配3场，对应高频比分为1-3/0-2/1-2；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜0%/平局50%/客胜50%；盘口相似案例5场，最相近盘口样本赛果为客胜 0-2；爆冷风险参考3场，高频风险包括历史同向反打、实力差距大(-41.0)。
  ■ 赛果: 客胜 0-2
  · MatchID: 1328149 | 记忆ID: serie_a|2026-10-29|威尼斯|国际米兰| 画像: serie_a_tactical_away_shape_v2 v2 | 更新时间: 2026-10-29 13:02:31

- [serie_a|2026-10-29|帕尔马|乌迪内斯] 2026-10-29 意甲 帕尔马 vs 乌迪内斯 | MatchID: 1328145
  预测: 平局 (34.5%) | 比分: 2-2 > 1-1 > 2-1 | 大小球: 中性 2.25 (不下注)
  ◦ 欧赔: 2.92/3.19/2.40->2.76/3.10/2.67
  ◦ 盘口: 亚盘(小数赔率) 受平/半 1.77/2.10->平手 1.97/1.86
  ◦ 大小: 2.25 1.92/1.89->2.25 1.82/2.00
  ◦ 凯利: 0.92/0.94/0.94->0.95/0.94/0.94
  ▲ 风险: 高(86) 欧赔相似盘顺方向：历史支持平局(100%, n=2); 历史同向反打(5次); [实力-盘口不匹配] 平局赔率3.1031偏低，机构防范冷门
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本33 | 胜平负63.6%/比分24.2%/大小球0.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=2 | 相似度0.92 | 赛果平局2 | 主导平局 | 顺方向
  ◆ RAG记忆: 历史复盘先按平局方向匹配1场，对应高频比分为3-3；临场赔率轨迹门槛命中3场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中3场，历史更支持平局，可顺当前平局方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局0%/客胜100%；盘口相似案例5场，最相近盘口样本赛果为平局 3-3；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 平局 0-0
  · MatchID: 1328145 | 记忆ID: serie_a|2026-10-29|帕尔马|乌迪内斯| 画像: serie_a_tactical_away_shape_v2 v2 | 更新时间: 2026-10-29 13:01:42

- [serie_a|2026-10-29|AC米兰|博洛尼亚] 2026-10-29 意甲 AC米兰 vs 博洛尼亚 | MatchID: 1328143
  预测: 主胜 (54.5%) | 比分: 1-0 > 1-1 > 0-0 | 大小球: 中性 2.5 (不下注)
  ◦ 欧赔: 1.59/3.96/5.27->1.69/3.67/5.09
  ◦ 盘口: 亚盘(小数赔率) 一球 2.08/1.80->半/一 1.91/1.93
  ◦ 大小: 2.50 1.80/1.96->2.50 1.99/1.78
  ◦ 凯利: 0.93/0.93/0.93->0.94/0.95/0.94
  ▲ 风险: 高(100) 市场平局概率25.7%超过25%遗漏限额，必须防平; 平局概率31.0%超过25%，不得遗漏; 历史同向反打(42次)
  ◆ 冷门应对: 盘口标记回避，任九剔除；必须防客胜，当前主胜不可做强胆
  ◆ 联赛学习: 样本33 | 胜平负63.6%/比分24.2%/大小球0.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=2 | 相似度0.73 | 赛果客胜2 | 主导客胜 | 防反向
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为3-2；临场赔率轨迹门槛命中1场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中1场，历史更支持主胜，可顺当前主胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜0%/平局0%/客胜100%；盘口相似案例5场，历史平均总进球约4.00，最相近盘口样本赛果为主胜 3-2；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(80%)。
  ■ 赛果: 客胜 2-4
  · MatchID: 1328143 | 记忆ID: serie_a|2026-10-29|AC米兰|博洛尼亚| 画像: serie_a_tactical_away_shape_v2 v2 | 更新时间: 2026-10-29 13:00:58

- [serie_a|2026-10-28|都灵|科莫] 2026-10-28 意甲 都灵 vs 科莫 | MatchID: 1328148
  预测: 客胜 (57.2%) | 比分: 1-2 > 0-2 > 1-1 | 大小球: 中性 2.75 (不下注)
  ◦ 欧赔: 4.37/3.71/1.74->4.56/3.79/1.73
  ◦ 亚盘: 半/一 1.88/1.97->半/一 1.91/1.95
  ◦ 大小: 2.75 1.91/1.88->2.75 1.84/1.95
  ◦ 凯利: 0.94/0.94/0.84->1.02/0.96/0.82
  ▲ 风险: 高(85) 历史同向反打(21次); 三盘口背离，提升平局与冷门容错; 单胆遗漏概率42.8%超过40%，禁止单选
  ◆ 冷门应对: 冷门指数85，禁止单选；优先剔除，保留时选0/3
  ◆ 联赛学习: 样本30 | 胜平负60.0%/比分26.7%/大小球0.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=2 | 相似度0.76 | 赛果平局1/主胜1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按客胜方向匹配4场，对应高频比分为0-2/1-3/1-4；临场赔率轨迹门槛命中2场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中2场，历史更支持客胜，可顺当前客胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛3场，结果分布为主胜33%/平局0%/客胜67%；盘口相似案例5场，最相近盘口样本赛果为客胜 0-2；爆冷风险参考3场，高频风险包括历史同向反打、控球倾向差异。
  ■ 赛果: 客胜 1-3
  · MatchID: 1328148 | 记忆ID: serie_a|2026-10-28|都灵|科莫 | 更新时间: 2026-10-28 13:03:12

- [serie_a|2026-10-28|罗马|卡利亚里] 2026-10-28 意甲 罗马 vs 卡利亚里 | MatchID: 1328146
  预测: 主胜 (73.9%) | 比分: 2-0 > 1-0 > 3-0 | 大小球: 中性 3 (不下注)
  ◦ 欧赔: 1.34/4.88/8.57->1.31/5.34/9.50
  ◦ 亚盘: 球半 1.99/1.78->球半 1.92/1.91
  ◦ 大小: 2.75 1.90/1.92->3.00 2.02/1.82
  ◦ 凯利: 0.86/0.94/0.96->0.85/0.95/1.04
  ▲ 风险: 中(60) 历史同向反打(42次); 平局凯利偏低; 爆冷指数中高(60)
  ◆ 冷门应对: 保护要求：至少选3/1（风险指数60）
  ◆ 联赛学习: 样本30 | 胜平负60.0%/比分26.7%/大小球0.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配3场，对应高频比分为4-0/2-0/2-1；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，历史平均总进球约3.00，最相近盘口样本赛果为主胜 2-0；爆冷风险参考3场，高频风险包括历史同向反打、实力差距中高(-12.6)。
  ■ 赛果: 主胜 4-2
  · MatchID: 1328146 | 记忆ID: serie_a|2026-10-28|罗马|卡利亚里 | 更新时间: 2026-10-28 13:02:01

- [serie_a|2026-10-28|萨索洛|拉齐奥] 2026-10-28 意甲 萨索洛 vs 拉齐奥 | MatchID: 1328147
  预测: 客胜 (36.1%) | 比分: 2-1 > 1-1 > 2-2 | 大小球: 中性 2.75 (不下注)
  ◦ 欧赔: 2.78/3.42/2.36->3.49/3.55/2.03
  ◦ 盘口: 亚盘(小数赔率) 平手 2.08/1.80->受半球 1.83/1.98
  ◦ 大小: 2.75 1.95/1.91->2.75 1.90/1.97
  ◦ 凯利: 0.91/0.95/0.93->0.95/0.95/0.94
  ▲ 风险: 高(70) 市场平局概率26.6%超过25%遗漏限额，必须防平; 平局概率30.2%超过25%，不得遗漏; 历史同向反打(21次)
  ◆ 冷门应对: 最高概率仅36.1%，无明确方向，任九剔除；14场需全包
  ◆ 联赛学习: 样本30 | 胜平负60.0%/比分26.7%/大小球0.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按客胜方向匹配2场，对应高频比分为0-2/0-3/1-1；RAG召回5场相似比赛，其中已完赛3场，结果分布为主胜67%/平局0%/客胜33%；盘口相似案例5场，最相近盘口样本赛果为客胜 0-3；爆冷风险参考3场，高频风险包括历史同向反打、实力差距中高(-18.9)。
  ■ 赛果: 客胜 2-6
  · MatchID: 1328147 | 记忆ID: serie_a|2026-10-28|萨索洛|拉齐奥 | 更新时间: 2026-10-28 13:01:04

- [la_liga|2026-10-27|塞维利亚|奥萨苏纳] 2026-10-27 西甲 塞维利亚 vs 奥萨苏纳 | MatchID: 1335567
  预测: 主胜 (48.4%) | 比分: 2-0 > 1-1 > 2-1 | 大小球: 中性 2.25 (证据不足)
  ◦ 欧赔: 1.93/3.37/3.91->1.82/3.42/4.62
  ◦ 亚盘: 半球 1.95/1.89->半球 1.82/2.02
  ◦ 大小: 2.25 1.92/1.92->2.25 1.93/1.89
  ◦ 凯利: 0.89/0.90/0.87->0.84/0.91/0.99
  ▲ 风险: 低(33) 平局概率28.0%超过25%，不得遗漏; 历史同向反打(37次); 双方近期状态波动较大，提升平局与冷门容错
  ◆ 冷门应对: 盘口标记回避，任九剔除；必须防客胜，当前主胜不可做强胆
  ◆ 联赛学习: 样本28 | 胜平负64.3%/比分25.0%/大小球53.6% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=2 | 相似度0.73 | 赛果客胜2 | 主导客胜 | 防反向
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为2-1；临场赔率轨迹门槛命中1场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中1场，但历史实际赛果更偏客胜，建议降低主胜仓位并防范反向结果。；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为主胜 2-1；爆冷风险参考3场，高频风险包括历史同向反打、控球倾向差异。
  ■ 赛果: 主胜 2-0
  · MatchID: 1335567 | 记忆ID: la_liga|2026-10-27|塞维利亚|奥萨苏纳 | 更新时间: 2026-10-27 13:00:58

- [ligue_1|2026-10-27|巴黎圣日耳曼|里昂] 2026-10-27 法甲 巴黎圣日耳曼 vs 里昂 | MatchID: 1328560
  预测: 主胜 (56.6%) | 比分: 2-0 > 1-1 > 2-1 | 大小球: 中性 3.5 (证据不足)
  ◦ 欧赔: 1.42/4.89/5.95->1.32/5.76/8.01
  ◦ 亚盘: 球半 1.98/1.82->球半 1.88/1.92
  ◦ 大小: 3.50 1.90/1.89->3.50 1.89/1.92
  ◦ 凯利: 0.93/0.93/0.93->0.95/0.95/0.95
  ▲ 风险: 中(55) 平局概率29.1%超过25%，不得遗漏; 历史同向反打(17次); 平局凯利偏低
  ◆ 冷门应对: 保护要求：至少选3/1（风险指数55）
  ◆ 联赛学习: 样本26 | 胜平负50.0%/比分30.8%/大小球50.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=1 | 相似度0.70 | 赛果客胜1 | 主导客胜 | 观察
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为4-3；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局0%/客胜100%；盘口相似案例5场，最相近盘口样本赛果为主胜 4-3；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 主胜 2-0
  · MatchID: 1328560 | 记忆ID: ligue_1|2026-10-27|巴黎圣日耳曼|里昂 | 更新时间: 2026-10-27 13:00:37

- [la_liga|2026-10-26|巴塞罗那|皇家马德里] 2026-10-26 西甲 巴塞罗那 vs 皇家马德里 | MatchID: 1335564
  预测: 主胜 (48.4%) | 比分: 2-0 > 1-1 > 1-0 | 大小球: 中性 4.5 (证据不足)
  ◦ 欧赔: 1.55/4.80/4.53->1.57/5.68/4.04
  ◦ 亚盘: 一球 1.87/1.90->一球 1.83/1.98
  ◦ 大小: 3.75 1.86/1.91->4.50 2.06/1.72
  ◦ 凯利: 0.87/0.83/0.96->0.90/0.84/0.87
  ▲ 风险: 低(20) 平局概率29.2%超过25%，不得遗漏; 历史同向反打(36次); 客队资金热度疑似受诱盘放大，已降权处理
  ◆ 冷门应对: 保护要求：至少选3/1（风险指数21）
  ◆ 联赛学习: 样本24 | 胜平负62.5%/比分25.0%/大小球54.2% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配2场，对应高频比分为2-1；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为主胜 2-1；爆冷风险参考3场，高频风险包括历史同向反打、主场优势统一先验偏高，按联赛层级收缩。
  ■ 赛果: 客胜 1-2
  · MatchID: 1335564 | 记忆ID: la_liga|2026-10-26|巴塞罗那|皇家马德里 | 更新时间: 2026-10-26 13:10:25

- [serie_a|2026-10-26|乌迪内斯|AC米兰] 2026-10-26 意甲 乌迪内斯 vs AC米兰 | MatchID: 1328139
  预测: 客胜 (44.9%) | 比分: 1-2 > 0-2 > 1-1 | 大小球: 中性 2.5 (不下注)
  ◦ 欧赔: 4.47/3.69/1.74->4.46/3.62/1.79
  ◦ 亚盘: 半球 1.98/1.79->半/一 1.79/2.00
  ◦ 大小: 2.50 1.90/1.88->2.50 1.86/1.93
  ◦ 凯利: 0.86/0.93/0.88->0.96/0.98/0.82
  ▲ 风险: 中(69) 平局概率26.5%超过25%，不得遗漏; 欧赔相似盘反向：历史更偏平局(67%, n=3); 历史同向反打(21次)
  ◆ 冷门应对: 保护要求：至少选0/3/1（风险指数69）；必须防平局，当前客胜不可做强胆
  ◆ 联赛学习: 样本25 | 胜平负56.0%/比分20.0%/大小球52.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=3 | 相似度0.77 | 赛果平局2/主胜1 | 主导平局 | 防反向
  ◆ RAG记忆: 历史复盘先按客胜方向匹配2场，对应高频比分为0-1/1-3/2-1；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局0%/客胜100%；盘口相似案例5场，最相近盘口样本赛果为客胜 1-3；爆冷风险参考3场，高频风险包括历史同向反打、历史爆冷案例(1个)。
  ■ 赛果: 客胜 0-2
  · MatchID: 1328139 | 记忆ID: serie_a|2026-10-26|乌迪内斯|AC米兰 | 更新时间: 2026-10-26 13:09:02

- [la_liga|2026-10-26|皇家社会|莱万特] 2026-10-26 西甲 皇家社会 vs 莱万特 | MatchID: 1335566
  预测: 主胜 (65.3%) | 比分: 2-0 > 1-1 > 3-1 | 大小球: 中性 3.25 (证据不足)
  ◦ 欧赔: 1.69/4.00/4.35->1.54/4.60/5.25
  ◦ 亚盘: 半/一 1.91/1.95->一球 1.88/1.99
  ◦ 大小: 3.00 1.96/1.83->3.25 1.89/1.90
  ◦ 凯利: 0.90/0.88/0.85->0.84/0.94/1.03
  ▲ 风险: 高(76) 历史同向反打(36次); 平局凯利偏低; 相似盘路平局率偏高
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本24 | 胜平负62.5%/比分25.0%/大小球54.2% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为3-2/1-0/1-1；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜50%/平局0%/客胜50%；盘口相似案例5场，最相近盘口样本赛果为平局 1-1；爆冷风险参考3场，高频风险包括历史同向反打、实力差距大(+41.0)。
  ■ 赛果: 主胜 2-1
  · MatchID: 1335566 | 记忆ID: la_liga|2026-10-26|皇家社会|莱万特 | 更新时间: 2026-10-26 13:08:32

- [serie_a|2026-10-26|莱切|尤文图斯] 2026-10-26 意甲 莱切 vs 尤文图斯 | MatchID: 1328136
  预测: 客胜 (51.2%) | 比分: 0-2 > 1-2 > 1-1 | 大小球: 中性 2.75 (不下注)
  ◦ 欧赔: 7.27/4.27/1.43->6.07/4.10/1.54
  ◦ 亚盘: 一/球半 1.83/2.02->一球 1.92/1.93
  ◦ 大小: 2.50 1.86/1.91->2.75 1.96/1.82
  ◦ 凯利: 0.95/0.94/0.86->1.03/0.96/0.83
  ▲ 风险: 高(100) 平局概率30.9%超过25%，不得遗漏; 历史同向反打(21次); 双方近期状态波动较大，提升平局与冷门容错
  ◆ 冷门应对: 冷门指数100，禁止单选；优先剔除，保留时选0/1
  ◆ 联赛学习: 样本25 | 胜平负56.0%/比分20.0%/大小球52.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按客胜方向匹配3场，对应高频比分为1-3/0-3/2-1；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜0%/平局50%/客胜50%；盘口相似案例5场，最相近盘口样本赛果为客胜 1-3；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(80%)。
  ■ 赛果: 客胜 0-2
  · MatchID: 1328136 | 记忆ID: serie_a|2026-10-26|莱切|尤文图斯 | 更新时间: 2026-10-26 13:08:20

- [bundesliga|2026-10-26|弗赖堡|拜仁慕尼黑] 2026-10-26 德甲 弗赖堡 vs 拜仁慕尼黑 | MatchID: 1336373
  预测: 客胜 (46.0%) | 比分: 1-2 > 1-1 > 1-3 | 大小球: 中性 3.75 (证据不足)
  ◦ 欧赔: 6.78/5.69/1.34->5.39/4.99/1.48
  ◦ 亚盘: 球半 1.89/1.91->一/球半 1.86/1.96
  ◦ 大小: 4.00 1.98/1.86->3.75 1.98/1.88
  ◦ 凯利: 1.01/0.96/0.85->1.07/1.02/0.82
  ▲ 风险: 高(91) 平局概率28.1%超过25%，不得遗漏; 历史同向反打(13次); 双方近期状态波动较大，提升平局与冷门容错
  ◆ 冷门应对: 冷门指数91，禁止单选；优先剔除，保留时选0/1/3
  ◆ 联赛学习: 样本25 | 胜平负56.0%/比分24.0%/大小球44.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按客胜方向匹配1场，对应高频比分为1-2；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜50%/平局50%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为客胜 1-2；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 客胜 1-3
  · MatchID: 1336373 | 记忆ID: bundesliga|2026-10-26|弗赖堡|拜仁慕尼黑 | 更新时间: 2026-10-26 13:07:47

- [premier_league|2026-10-26|桑德兰|利兹联] 2026-10-26 英超 桑德兰 vs 利兹联 | MatchID: 1331847
  预测: 客胜 (33.6%) | 比分: 0-2 > 0-1 > 1-1 | 大小球: 中性 2.25 (证据不足)
  ◦ 欧赔: 2.78/3.29/2.43->2.78/3.11/2.65
  ◦ 亚盘: 平手 1.99/1.84->平手 1.97/1.87
  ◦ 大小: 2.50 2.08/1.77->2.25 1.93/1.89
  ◦ 凯利: 0.86/0.85/0.94->0.96/0.84/0.86
  ▲ 风险: 高(93) 平局概率31.3%超过25%，不得遗漏; 欧赔相似盘反向：历史更偏平局(100%, n=3); 历史同向反打(16次)
  ◆ 冷门应对: 盘口标记回避，任九剔除；必须防平局，当前客胜不可做强胆
  ◆ 联赛学习: 样本25 | 胜平负56.0%/比分32.0%/大小球36.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=3 | 相似度0.76 | 赛果平局3 | 主导平局 | 防反向
  ◆ RAG记忆: 历史复盘先按客胜方向匹配4场，对应高频比分为0-1/1-3/0-5；临场赔率轨迹门槛命中3场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中3场，历史更支持客胜，可顺当前客胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，历史平均总进球约3.67，最相近盘口样本赛果为客胜 0-1；爆冷风险参考3场，高频风险包括伤病风险、客队近期状态波动较大，削弱单边兑现预期。
  ■ 赛果: 平局 0-0
  · MatchID: 1331847 | 记忆ID: premier_league|2026-10-26|桑德兰|利兹联 | 更新时间: 2026-10-26 13:06:56

- [ligue_1|2026-10-26|马赛|勒阿弗尔] 2026-10-26 法甲 马赛 vs 勒阿弗尔 | MatchID: 1328558
  预测: 主胜 (57.5%) | 比分: 2-0 > 1-1 > 3-1 | 大小球: 中性 3.25 (证据不足)
  ◦ 欧赔: 1.55/4.22/5.35->1.46/4.83/6.08
  ◦ 亚盘: 一球 1.97/1.87->一/球半 1.95/1.90
  ◦ 大小: 3.00 1.94/1.82->3.25 1.91/1.86
  ◦ 凯利: 0.93/0.93/0.93->0.94/0.94/0.94
  ▲ 风险: 高(76) 平局概率30.3%超过25%，不得遗漏; 历史同向反打(14次); 平局凯利偏低
  ◆ 冷门应对: 冷门指数76，禁止单选；优先剔除，保留时选3/1
  ◆ 联赛学习: 样本20 | 胜平负55.0%/比分30.0%/大小球55.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配2场，对应高频比分为2-1/4-3；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局0%/客胜100%；盘口相似案例5场，最相近盘口样本赛果为主胜 2-1；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 主胜 4-3
  · MatchID: 1328558 | 记忆ID: ligue_1|2026-10-26|马赛|勒阿弗尔 | 更新时间: 2026-10-26 13:06:39

- [ligue_1|2026-10-26|雷恩|斯特拉斯堡] 2026-10-26 法甲 雷恩 vs 斯特拉斯堡 | MatchID: 1328561
  预测: 主胜 (56.3%) | 比分: 2-1 > 1-1 > 3-1 | 大小球: 中性 3.25 (证据不足)
  ◦ 欧赔: 1.69/4.12/4.15->1.75/4.22/3.98
  ◦ 亚盘: 半/一 1.88/1.94->半/一 1.94/1.89
  ◦ 大小: 3.25 1.94/1.88->3.25 1.88/1.95
  ◦ 凯利: 0.84/0.92/0.96->0.82/0.95/0.99
  ▲ 风险: 低(25) 历史同向反打(14次); 三盘口背离，提升平局与冷门容错; 平局凯利偏低
  ◆ 冷门应对: 保护要求：至少选3/0（风险指数25）
  ◆ 联赛学习: 样本20 | 胜平负55.0%/比分30.0%/大小球55.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配2场，对应高频比分为2-1/1-1/1-0；临场赔率轨迹门槛命中1场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中1场，历史更支持主胜，可顺当前主胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为主胜 2-1；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 主胜 3-0
  · MatchID: 1328561 | 记忆ID: ligue_1|2026-10-26|雷恩|斯特拉斯堡 | 更新时间: 2026-10-26 13:06:23

- [ligue_1|2026-10-26|欧塞尔|勒芒] 2026-10-26 法甲 欧塞尔 vs 勒芒 | MatchID: 1328555
  预测: 主胜 (56.4%) | 比分: 2-1 > 1-1 > 3-1 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 2.15/3.51/3.13->2.07/3.60/3.34
  ◦ 亚盘: 平/半 1.85/1.97->平/半 1.73/2.19
  ◦ 大小: 2.75 1.98/1.83->2.75 1.87/1.94
  ◦ 凯利: 0.93/0.93/0.93->0.94/0.94/0.94
  ▲ 风险: 低(31) 历史同向反打(14次); 平局凯利偏低; 单胆遗漏概率43.6%超过40%，禁止单选
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本20 | 胜平负55.0%/比分30.0%/大小球55.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为4-3；临场赔率轨迹门槛命中4场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中4场，但历史实际赛果更偏客胜，建议降低主胜仓位并防范反向结果。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局0%/客胜100%；盘口相似案例5场，历史平均总进球约4.00，最相近盘口样本赛果为主胜 4-3；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 平局 1-1
  · MatchID: 1328555 | 记忆ID: ligue_1|2026-10-26|欧塞尔|勒芒 | 更新时间: 2026-10-26 13:06:06

- [ligue_1|2026-10-26|昂热|洛里昂] 2026-10-26 法甲 昂热 vs 洛里昂 | MatchID: 1328554
  预测: 客胜 (55.8%) | 比分: 0-1 > 0-2 > 1-2 | 大小球: 中性 2.5 (证据不足)
  ◦ 欧赔: 2.60/3.25/2.64->2.99/3.25/2.39
  ◦ 亚盘: 平手 1.84/1.95->平/半 1.91/1.93
  ◦ 大小: 2.25 1.86/2.00->2.50 1.99/1.82
  ◦ 凯利: 0.93/0.93/0.93->0.94/0.94/0.94
  ▲ 风险: 高(91) 历史同向反打(9次); 双方近期状态波动较大，提升平局与冷门容错; 三盘口背离，提升平局与冷门容错
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本20 | 胜平负55.0%/比分30.0%/大小球55.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=1 | 相似度0.72 | 赛果主胜1 | 主导主胜 | 观察
  ◆ RAG记忆: 历史复盘先按客胜方向匹配1场，对应高频比分为1-3；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，历史平均总进球约1.00，最相近盘口样本赛果为客胜 1-3；爆冷风险参考3场，高频风险包括历史同向反打、实力差距大(-28.2)。
  ■ 赛果: 平局 0-0
  · MatchID: 1328554 | 记忆ID: ligue_1|2026-10-26|昂热|洛里昂 | 更新时间: 2026-10-26 13:05:49

- [ligue_1|2026-10-26|图卢兹|特鲁瓦] 2026-10-26 法甲 图卢兹 vs 特鲁瓦 | MatchID: 1328562
  预测: 主胜 (59.6%) | 比分: 2-0 > 1-1 > 3-0 | 大小球: 中性 3 (证据不足)
  ◦ 欧赔: 1.59/4.10/4.83->1.51/4.43/5.83
  ◦ 亚盘: 半/一 1.81/1.97->一球 1.82/1.99
  ◦ 大小: 3.00 1.95/1.81->3.00 1.93/1.86
  ◦ 凯利: 0.93/0.93/0.93->0.95/0.95/0.95
  ▲ 风险: 中(61) 平局概率29.0%超过25%，不得遗漏; 历史同向反打(14次); 主队资金热度疑似受诱盘放大，已降权处理
  ◆ 冷门应对: 保护要求：至少选3/1（风险指数61）
  ◆ 联赛学习: 样本20 | 胜平负55.0%/比分30.0%/大小球55.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配2场，对应高频比分为2-1/4-3；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局0%/客胜100%；盘口相似案例5场，最相近盘口样本赛果为主胜 2-1；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(100%)。
  ■ 赛果: 平局 0-0
  · MatchID: 1328562 | 记忆ID: ligue_1|2026-10-26|图卢兹|特鲁瓦 | 更新时间: 2026-10-26 13:05:33

- [la_liga|2026-10-25|塞尔塔|皇家贝蒂斯] 2026-10-25 西甲 塞尔塔 vs 皇家贝蒂斯 | MatchID: 1335562
  预测: 平局 (37.0%) | 比分: 1-1 > 0-0 > 1-0 | 大小球: 中性 2.5 (证据不足)
  ◦ 欧赔: 2.55/3.39/2.63->2.93/3.30/2.41
  ◦ 亚盘: 平手 1.96/1.79->平/半 1.79/1.98
  ◦ 大小: 2.50 1.88/1.89->2.50 1.91/1.86
  ◦ 凯利: 0.86/0.90/0.90->1.03/0.96/0.76
  ▲ 风险: 低(28) 欧赔相似盘反向：历史更偏平局(100%, n=3); 历史同向反打(36次); [欧赔相似盘] 历史冷门样本更偏平局(100%, n=3)
  ◆ 冷门应对: 盘口标记回避，任九剔除；必须防平局，当前平局不可做强胆
  ◆ 联赛学习: 样本24 | 胜平负62.5%/比分25.0%/大小球54.2% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=3 | 相似度0.72 | 赛果平局3 | 主导平局 | 防反向
  ◆ RAG记忆: 历史复盘先按平局方向匹配1场，对应高频比分为1-1/1-2/0-1；临场赔率轨迹门槛命中3场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中3场，但历史实际赛果更偏客胜，建议降低平局仓位并防范反向结果。；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜50%/平局50%/客胜0%；盘口相似案例5场；爆冷风险参考3场，高频风险包括历史同向反打、实力差距大(-44.2)。
  ■ 赛果: 平局 0-0
  · MatchID: 1335562 | 记忆ID: la_liga|2026-10-25|塞尔塔|皇家贝蒂斯 | 更新时间: 2026-10-26 13:05:20

- [bundesliga|2026-10-25|霍芬海姆|勒沃库森] 2026-10-25 德甲 霍芬海姆 vs 勒沃库森 | MatchID: 1336372
  预测: 客胜 (41.3%) | 比分: 1-2 > 1-1 > 2-2 | 大小球: 中性 3.75 (证据不足)
  ◦ 欧赔: 2.74/3.93/2.22->3.06/4.12/2.04
  ◦ 亚盘: 平手 2.00/1.78->半球 1.80/1.99
  ◦ 大小: 3.50 1.95/1.86->3.75 1.92/1.89
  ◦ 凯利: 0.88/0.93/0.87->0.96/0.99/0.81
  ▲ 风险: 中(41) 平局概率26.6%超过25%，不得遗漏; 历史同向反打(13次); 客队资金热度疑似受诱盘放大，已降权处理
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本25 | 胜平负56.0%/比分24.0%/大小球44.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按客胜方向匹配3场，对应高频比分为1-2/3-4/1-1；临场赔率轨迹门槛命中2场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中2场，历史更支持客胜，可顺当前客胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛3场，结果分布为主胜67%/平局0%/客胜33%；盘口相似案例5场，历史平均总进球约2.00，最相近盘口样本赛果为客胜 1-2；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(60%)。
  ■ 赛果: 主胜 3-0
  · MatchID: 1336372 | 记忆ID: bundesliga|2026-10-25|霍芬海姆|勒沃库森 | 更新时间: 2026-10-26 13:04:28

- [serie_a|2026-10-25|热那亚|威尼斯] 2026-10-25 意甲 热那亚 vs 威尼斯 | MatchID: 1328133
  预测: 主胜 (36.6%) | 比分: 2-1 > 1-1 > 1-0 | 大小球: 中性 2.5 (不下注)
  ◦ 欧赔: 2.08/3.31/3.48->2.25/3.26/3.24
  ◦ 亚盘: 平/半 1.80/2.03->平/半 1.94/1.90
  ◦ 大小: 2.50 1.90/1.88->2.50 1.93/1.85
  ◦ 凯利: 0.89/0.88/0.89->0.81/0.89/1.03
  ▲ 风险: 高(80) 平局概率26.8%超过25%，不得遗漏; 历史同向反打(40次); 平局凯利偏低
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本25 | 胜平负56.0%/比分20.0%/大小球52.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=1 | 相似度0.71 | 赛果平局1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按主胜方向匹配2场，对应高频比分为4-0/3-2；临场赔率轨迹门槛命中2场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中2场，历史更支持主胜，可顺当前主胜方向轻中仓跟进。；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为主胜 4-0；爆冷风险参考3场，高频风险包括历史同向反打、控球倾向差异。
  ■ 赛果: 主胜 1-0
  · MatchID: 1328133 | 记忆ID: serie_a|2026-10-25|热那亚|威尼斯 | 更新时间: 2026-10-26 13:04:15

- [premier_league|2026-10-25|曼联|伯恩茅斯] 2026-10-25 英超 曼联 vs 伯恩茅斯 | MatchID: 1331846
  预测: 主胜 (40.9%) | 比分: 2-1 > 1-1 > 1-0 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 1.79/3.96/3.84->2.38/3.43/2.89
  ◦ 亚盘: 半球 1.82/2.02->平/半 1.86/2.01
  ◦ 大小: 3.25 2.04/1.78->2.75 1.97/1.85
  ◦ 凯利: 0.83/0.91/0.96->0.84/0.95/0.90
  ▲ 风险: 高(70) 历史同向反打(26次); 三盘口背离，提升平局与冷门容错; 平局凯利偏低
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本25 | 胜平负56.0%/比分32.0%/大小球36.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配4场，对应高频比分为2-0/1-1/2-1；临场赔率轨迹门槛命中2场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中2场，历史更支持主胜，可顺当前主胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，历史平均总进球约4.67，最相近盘口样本赛果为主胜 4-0；爆冷风险参考3场，高频风险包括伤病风险、历史同向反打。
  ■ 赛果: 客胜 0-3
  · MatchID: 1331846 | 记忆ID: premier_league|2026-10-25|曼联|伯恩茅斯 | 更新时间: 2026-10-26 13:03:44

- [premier_league|2026-10-25|赫尔城|布伦特福德] 2026-10-25 英超 赫尔城 vs 布伦特福德 | MatchID: 1331843
  预测: 客胜 (49.1%) | 比分: 1-2 > 1-1 > 0-1 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 4.44/3.89/1.70->4.75/4.02/1.67
  ◦ 亚盘: 半/一 1.90/1.93->半/一 1.98/1.86
  ◦ 大小: 2.75 1.85/1.99->2.75 1.85/2.00
  ◦ 凯利: 0.88/0.89/0.88->1.03/0.95/0.82
  ▲ 风险: 高(97) 平局概率27.7%超过25%，不得遗漏; 历史同向反打(16次); 三盘口背离，提升平局与冷门容错
  ◆ 冷门应对: 冷门指数97，禁止单选；优先剔除，保留时选0/1/3；必须防主胜，当前客胜不可做强胆
  ◆ 联赛学习: 样本25 | 胜平负56.0%/比分32.0%/大小球36.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=2 | 相似度0.75 | 赛果主胜2 | 主导主胜 | 防反向
  ◆ RAG记忆: 历史复盘先按客胜方向匹配3场，对应高频比分为1-2/0-1/1-5；临场赔率轨迹门槛命中3场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中3场，历史更支持客胜，可顺当前客胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜0%/平局50%/客胜50%；盘口相似案例5场，历史平均总进球约2.67，最相近盘口样本赛果为客胜 0-1；爆冷风险参考3场，高频风险包括伤病风险、历史同向反打。
  ■ 赛果: 平局 1-1
  · MatchID: 1331843 | 记忆ID: premier_league|2026-10-25|赫尔城|布伦特福德 | 更新时间: 2026-10-26 13:03:27

- [ligue_1|2026-10-25|摩纳哥|里尔] 2026-10-25 法甲 摩纳哥 vs 里尔 | MatchID: 1328559
  预测: 主胜 (55.6%) | 比分: 2-1 > 1-1 > 1-0 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 2.09/3.55/3.21->1.94/3.55/3.77
  ◦ 亚盘: 平/半 1.85/1.99->半球 1.93/1.88
  ◦ 大小: 2.75 1.88/1.91->2.75 1.90/1.89
  ◦ 凯利: 0.81/0.95/0.98->0.82/0.92/1.00
  ▲ 风险: 低(31) 平局概率26.1%超过25%，不得遗漏; 历史同向反打(14次); 双方近期状态波动较大，提升平局与冷门容错
  ◆ 冷门应对: 保护要求：至少选3/1/0（风险指数31）
  ◆ 联赛学习: 样本20 | 胜平负55.0%/比分30.0%/大小球55.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配2场，对应高频比分为1-0/4-3/0-1；临场赔率轨迹门槛命中2场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中2场，历史更支持主胜，可顺当前主胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为主胜 4-3；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 平局 1-1
  · MatchID: 1328559 | 记忆ID: ligue_1|2026-10-25|摩纳哥|里尔 | 更新时间: 2026-10-26 13:02:50

- [serie_a|2026-10-25|亚特兰大|弗洛西诺] 2026-10-25 意甲 亚特兰大 vs 弗洛西诺 | MatchID: 1328130
  预测: 主胜 (51.5%) | 比分: 2-1 > 1-1 > 1-2 | 大小球: 中性 3.5 (不下注)
  ◦ 欧赔: 1.64/4.19/4.50->1.86/4.14/3.55
  ◦ 亚盘: 一球 2.04/1.84->半球 1.87/1.97
  ◦ 大小: 3.25 1.87/1.90->3.50 1.81/1.94
  ◦ 凯利: 0.85/0.92/0.95->0.82/0.92/1.00
  ▲ 风险: 高(95) 历史同向反打(40次); 双方近期状态波动较大，提升平局与冷门容错; 客队资金热度疑似受诱盘放大，已降权处理
  ◆ 冷门应对: 冷门指数95，禁止单选；优先剔除，保留时选3/1
  ◆ 联赛学习: 样本25 | 胜平负56.0%/比分20.0%/大小球52.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配4场，对应高频比分为3-2/3-1/2-0；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，历史平均总进球约3.00，最相近盘口样本赛果为主胜 3-0；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 平局 4-4
  · MatchID: 1328130 | 记忆ID: serie_a|2026-10-25|亚特兰大|弗洛西诺 | 更新时间: 2026-10-26 13:02:14

- [premier_league|2026-10-25|水晶宫|纽卡斯尔联] 2026-10-25 英超 水晶宫 vs 纽卡斯尔联 | MatchID: 1331842
  预测: 客胜 (34.3%) | 比分: 1-2 > 1-1 > 2-1 | 大小球: 中性 3 (证据不足)
  ◦ 欧赔: 2.62/3.55/2.45->2.61/3.54/2.55
  ◦ 亚盘: 平手 1.96/1.85->平手 1.90/1.92
  ◦ 大小: 2.75 1.87/1.98->3.00 2.00/1.83
  ◦ 凯利: 0.90/0.90/0.87->0.91/0.85/0.89
  ▲ 风险: 低(38) 平局概率32.2%超过25%，不得遗漏; 欧赔相似盘反向：历史更偏平局(100%, n=4); 历史同向反打(16次)
  ◆ 冷门应对: 盘口标记回避，任九剔除；必须防平局，当前客胜不可做强胆
  ◆ 联赛学习: 样本25 | 胜平负56.0%/比分32.0%/大小球36.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=4 | 相似度0.78 | 赛果平局4 | 主导平局 | 防反向
  ◆ RAG记忆: 历史复盘先按客胜方向匹配2场，对应高频比分为0-1/2-1/1-1；临场赔率轨迹门槛命中3场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中3场，但历史实际赛果更偏主胜，建议降低客胜仓位并防范反向结果。；RAG召回5场相似比赛，其中已完赛3场，结果分布为主胜67%/平局0%/客胜33%；盘口相似案例5场，历史平均总进球约3.00，最相近盘口样本赛果为客胜 0-1；爆冷风险参考3场，高频风险包括伤病风险、历史同向反打。
  ■ 赛果: 客胜 0-2
  · MatchID: 1331842 | 记忆ID: premier_league|2026-10-25|水晶宫|纽卡斯尔联 | 更新时间: 2026-10-26 13:01:42

- [premier_league|2026-10-25|利物浦|布莱顿] 2026-10-25 英超 利物浦 vs 布莱顿 | MatchID: 1331845
  预测: 主胜 (37.0%) | 比分: 2-1 > 1-1 > 2-2 | 大小球: 中性 3 (证据不足)
  ◦ 欧赔: 1.97/3.76/3.42->2.07/3.81/3.21
  ◦ 亚盘: 半球 1.91/1.85->平/半 1.70/2.17
  ◦ 大小: 3.00 1.91/1.87->3.00 1.80/2.01
  ◦ 凯利: 0.93/0.93/0.93->0.95/0.95/0.95
  ▲ 风险: 高(79) 平局概率32.2%超过25%，不得遗漏; 历史同向反打(26次); 平局凯利偏低
  ◆ 冷门应对: 盘口标记回避，任九剔除；必须防客胜，当前主胜不可做强胆
  ◆ 联赛学习: 样本25 | 胜平负56.0%/比分32.0%/大小球36.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=3 | 相似度0.72 | 赛果客胜3 | 主导客胜 | 防反向
  ◆ RAG记忆: 历史复盘先按主胜方向匹配3场，对应高频比分为2-1/5-0/2-0；临场赔率轨迹门槛命中5场，操作建议为observe，临场建议: 历史盘口轨迹样本已命中，但支持方向仍不够集中，建议继续观察实时盘口变化。；RAG召回5场相似比赛，其中已完赛4场，结果分布为主胜25%/平局0%/客胜75%；盘口相似案例5场，历史平均总进球约2.50，最相近盘口样本赛果为主胜 2-1；爆冷风险参考3场，高频风险包括伤病风险、历史同向反打。
  ■ 赛果: 主胜 2-0
  · MatchID: 1331845 | 记忆ID: premier_league|2026-10-25|利物浦|布莱顿 | 更新时间: 2026-10-26 13:01:09

- [la_liga|2026-10-25|毕尔巴鄂竞技|赫塔费] 2026-10-25 西甲 毕尔巴鄂竞技 vs 赫塔费 | MatchID: 1335560
  预测: 主胜 (53.3%) | 比分: 2-0 > 1-1 > 1-0 | 大小球: 中性 2.25 (证据不足)
  ◦ 欧赔: 1.65/3.59/5.35->1.55/3.98/6.27
  ◦ 亚盘: 半/一 1.83/1.95->一球 1.97/1.85
  ◦ 大小: 2.25 1.97/1.82->2.25 1.85/1.94
  ◦ 凯利: 0.89/0.83/0.97->0.85/0.89/1.02
  ▲ 风险: 高(76) 平局概率32.3%超过25%，不得遗漏; 历史同向反打(36次); 主队资金热度疑似受诱盘放大，已降权处理
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本24 | 胜平负62.5%/比分25.0%/大小球54.2% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为3-1/1-2/2-1；临场赔率轨迹门槛命中2场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中2场，但历史实际赛果更偏平局，建议降低主胜仓位并防范反向结果。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为平局 1-1；爆冷风险参考3场，高频风险包括历史同向反打、实力差距中高(-18.9)。
  ■ 赛果: 主胜 4-0
  · MatchID: 1335560 | 记忆ID: la_liga|2026-10-25|毕尔巴鄂竞技|赫塔费 | 更新时间: 2026-10-26 13:00:52

- [serie_a|2026-10-25|国际米兰|佛罗伦萨] 2026-10-25 意甲 国际米兰 vs 佛罗伦萨 | MatchID: 1328134
  预测: 主胜 (74.7%) | 比分: 2-1 > 2-0 > 3-0 | 大小球: 中性 3.5 (不下注)
  ◦ 欧赔: 1.36/5.15/7.13->1.35/5.35/7.61
  ◦ 亚盘: 球半 1.99/1.81->球半 1.97/1.83
  ◦ 大小: 3.25 1.89/1.88->3.50 1.96/1.78
  ◦ 凯利: 0.88/0.88/0.89->0.85/0.95/0.99
  ▲ 风险: 高(75) 历史同向反打(40次); 平局凯利偏低; 爆冷指数高(75)
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本25 | 胜平负56.0%/比分20.0%/大小球52.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配2场，对应高频比分为2-0；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局100%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为主胜 2-0；爆冷风险参考3场，高频风险包括历史同向反打、控球倾向差异。
  ■ 赛果: 主胜 2-1
  · MatchID: 1328134 | 记忆ID: serie_a|2026-10-25|国际米兰|佛罗伦萨 | 更新时间: 2026-10-26 13:00:35

- [la_liga|2026-10-25|马德里竞技|拉科鲁尼亚] 2026-10-25 西甲 马德里竞技 vs 拉科鲁尼亚 | MatchID: 1335561
  预测: 主胜 (70.1%) | 比分: 3-0 > 1-1 > 2-0 | 大小球: 中性 3 (证据不足)
  ◦ 欧赔: 1.24/5.88/10.53->1.27/5.84/9.91
  ◦ 亚盘: 球半 1.92/1.92->球半 1.98/1.86
  ◦ 大小: 3.00 1.88/1.92->3.00 1.79/2.01
  ◦ 凯利: 0.88/0.88/0.93->0.86/0.94/1.08
  ▲ 风险: 中(56) 历史同向反打(35次); 三盘口背离，提升平局与冷门容错; 平局凯利偏低
  ◆ 冷门应对: 保护要求：至少选3/1（风险指数56）
  ◆ 联赛学习: 样本20 | 胜平负60.0%/比分20.0%/大小球50.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配2场，对应高频比分为4-1；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为主胜 4-1；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(60%)。
  ■ 赛果: 主胜 1-0
  · MatchID: 1335561 | 记忆ID: la_liga|2026-10-25|马德里竞技|拉科鲁尼亚 | 更新时间: 2026-10-25 13:07:13

- [ligue_1|2026-10-25|朗斯|巴黎FC] 2026-10-25 法甲 朗斯 vs 巴黎FC | MatchID: 1328557
  预测: 客胜 (55.3%) | 比分: 1-2 > 1-3 > 0-2 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 2.13/3.64/3.06->2.50/3.52/2.65
  ◦ 亚盘: 平/半 1.88/1.93->平手 1.87/1.95
  ◦ 大小: 3.00 1.98/1.82->2.75 1.81/2.02
  ◦ 凯利: 0.90/0.90/0.86->0.92/0.84/0.89
  ▲ 风险: 高(85) 历史同向反打(8次); 双方近期状态波动较大，提升平局与冷门容错; 客队资金热度疑似受诱盘放大，已降权处理
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本19 | 胜平负57.9%/比分31.6%/大小球52.6% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按客胜方向匹配2场，对应高频比分为1-2；临场赔率轨迹门槛命中2场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中2场，历史更支持客胜，可顺当前客胜方向轻中仓跟进。；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为客胜 1-2；爆冷风险参考3场，高频风险包括历史同向反打、实力差距中高(+14.1)。
  ■ 赛果: 主胜 2-1
  · MatchID: 1328557 | 记忆ID: ligue_1|2026-10-25|朗斯|巴黎FC | 更新时间: 2026-10-25 13:07:05

- [serie_a|2026-10-25|拉齐奥|帕尔马] 2026-10-25 意甲 拉齐奥 vs 帕尔马 | MatchID: 1328135
  预测: 主胜 (70.4%) | 比分: 2-0 > 1-1 > 1-0 | 大小球: 中性 2.5 (不下注)
  ◦ 欧赔: 1.51/4.02/6.29->1.42/4.44/7.56
  ◦ 亚盘: 一球 1.96/1.88->一/球半 1.97/1.84
  ◦ 大小: 2.50 1.99/1.83->2.50 1.91/1.93
  ◦ 凯利: 0.89/0.88/0.88->0.85/0.95/0.97
  ▲ 风险: 中(60) 历史同向反打(40次); 主队资金热度疑似受诱盘放大，已降权处理; 平局凯利偏低
  ◆ 冷门应对: 保护要求：至少选3/1（风险指数60）
  ◆ 联赛学习: 样本21 | 胜平负52.4%/比分19.1%/大小球42.9% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配2场，对应高频比分为3-2；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局0%/客胜100%；盘口相似案例5场，最相近盘口样本赛果为主胜 3-2；爆冷风险参考3场，高频风险包括历史同向反打、实力差距中高(-18.9)。
  ■ 赛果: 主胜 2-1
  · MatchID: 1328135 | 记忆ID: serie_a|2026-10-25|拉齐奥|帕尔马 | 更新时间: 2026-10-25 13:06:51

- [la_liga|2026-10-25|瓦伦西亚|比利亚雷亚尔] 2026-10-25 西甲 瓦伦西亚 vs 比利亚雷亚尔 | MatchID: 1335568
  预测: 客胜 (41.5%) | 比分: 1-2 > 0-2 > 0-1 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 3.21/3.55/2.08->3.26/3.55/2.12
  ◦ 亚盘: 平/半 2.00/1.79->平/半 1.99/1.85
  ◦ 大小: 2.75 1.89/1.90->2.75 1.88/1.91
  ◦ 凯利: 0.88/0.90/0.89->1.01/0.98/0.78
  ▲ 风险: 高(91) 平局概率31.2%超过25%，不得遗漏; 历史同向反打(10次); 双方近期状态波动较大，提升平局与冷门容错
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本20 | 胜平负60.0%/比分20.0%/大小球50.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=2 | 相似度0.78 | 赛果平局1/主胜1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按客胜方向匹配2场，对应高频比分为1-3/2-5/1-2；临场赔率轨迹门槛命中2场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中2场，但历史实际赛果更偏平局，建议降低客胜仓位并防范反向结果。；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜50%/平局0%/客胜50%；盘口相似案例5场，最相近盘口样本赛果为客胜 2-5；爆冷风险参考3场，高频风险包括历史同向反打、实力差距大(-53.7)。
  ■ 赛果: 客胜 1-2
  · MatchID: 1335568 | 记忆ID: la_liga|2026-10-25|瓦伦西亚|比利亚雷亚尔 | 更新时间: 2026-10-25 13:06:24

- [bundesliga|2026-10-25|多特蒙德|法兰克福] 2026-10-25 德甲 多特蒙德 vs 法兰克福 | MatchID: 1336369
  预测: 主胜 (52.9%) | 比分: 3-1 > 3-0 > 2-1 | 大小球: 中性 3.5 (证据不足)
  ◦ 欧赔: 1.41/5.18/6.13->1.47/4.99/5.59
  ◦ 亚盘: 一/球半 1.91/1.89->一/球半 1.95/1.87
  ◦ 大小: 3.50 1.83/1.96->3.50 1.86/1.94
  ◦ 凯利: 0.88/0.89/0.91->0.84/0.96/0.98
  ▲ 风险: 中(45) 平局概率27.8%超过25%，不得遗漏; 历史同向反打(20次); 三盘口背离，提升平局与冷门容错
  ◆ 冷门应对: 保护要求：至少选3/1（风险指数45）
  ◆ 联赛学习: 样本19 | 胜平负57.9%/比分26.3%/大小球42.1% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为2-1；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为主胜 2-1；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 主胜 1-0
  · MatchID: 1336369 | 记忆ID: bundesliga|2026-10-25|多特蒙德|法兰克福 | 更新时间: 2026-10-25 13:06:18

- [premier_league|2026-10-25|切尔西|热刺] 2026-10-25 英超 切尔西 vs 热刺 | MatchID: 1331839
  预测: 主胜 (42.2%) | 比分: 2-1 > 1-1 > 2-0 | 大小球: 中性 3 (证据不足)
  ◦ 欧赔: 1.76/3.90/4.06->1.92/3.83/3.63
  ◦ 亚盘: 半球 1.80/1.97->半球 1.92/1.89
  ◦ 大小: 3.00 1.90/1.91->3.00 1.90/1.92
  ◦ 凯利: 0.92/0.87/0.82->0.85/0.93/0.93
  ▲ 风险: 高(100) 历史同向反打(25次); 三盘口背离，提升平局与冷门容错; 平局凯利偏低
  ◆ 冷门应对: 盘口标记回避，任九剔除；必须防客胜，当前主胜不可做强胆
  ◆ 联赛学习: 样本21 | 胜平负57.1%/比分33.3%/大小球33.3% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=3 | 相似度0.74 | 赛果平局1/客胜2 | 主导客胜 | 防反向
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为2-1/1-1/1-2；临场赔率轨迹门槛命中5场，操作建议为observe，临场建议: 历史盘口轨迹样本已命中，但支持方向仍不够集中，建议继续观察实时盘口变化。；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜50%/平局0%/客胜50%；盘口相似案例5场，历史平均总进球约2.00，最相近盘口样本赛果为平局 1-1；爆冷风险参考3场，高频风险包括伤病风险、历史同向反打。
  ■ 赛果: 客胜 0-2
  · MatchID: 1331839 | 记忆ID: premier_league|2026-10-25|切尔西|热刺 | 更新时间: 2026-10-25 13:05:37

- [serie_a|2026-10-25|那不勒斯|罗马] 2026-10-25 意甲 那不勒斯 vs 罗马 | MatchID: 1328137
  预测: 客胜 (39.4%) | 比分: 1-2 > 1-1 > 0-1 | 大小球: 中性 2.5 (不下注)
  ◦ 欧赔: 2.82/3.38/2.37->2.67/3.26/2.64
  ◦ 亚盘: 平手 2.02/1.82->平手 1.92/1.89
  ◦ 大小: 2.50 1.87/1.93->2.50 1.82/1.97
  ◦ 凯利: 0.88/0.89/0.89->0.98/0.85/0.83
  ▲ 风险: 低(20) 平局概率29.6%超过25%，不得遗漏; 历史同向反打(19次); 平局凯利偏低
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本21 | 胜平负52.4%/比分19.1%/大小球42.9% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按客胜方向匹配2场，对应高频比分为0-3/1-3；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为客胜 0-3；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(80%)。
  ■ 赛果: 平局 3-3
  · MatchID: 1328137 | 记忆ID: serie_a|2026-10-25|那不勒斯|罗马 | 更新时间: 2026-10-25 13:05:10

- [la_liga|2026-10-24|桑坦德竞技|西班牙人] 2026-10-24 西甲 桑坦德竞技 vs 西班牙人 | MatchID: 1335563
  预测: 主胜 (33.9%) | 比分: 1-1 > 2-2 > 2-1 | 大小球: 中性 3 (证据不足)
  ◦ 欧赔: 2.48/3.55/2.55->2.29/3.61/2.89
  ◦ 亚盘: 平手 1.86/1.98->平/半 1.93/1.92
  ◦ 大小: 2.75 1.91/1.93->3.00 1.99/1.86
  ◦ 凯利: 0.90/0.91/0.86->0.94/0.83/0.87
  ▲ 风险: 高(98) 平局概率33.8%超过25%，不得遗漏; 欧赔相似盘反向：历史更偏平局(100%, n=2); 历史同向反打(35次)
  ◆ 冷门应对: 盘口标记回避，任九剔除；必须防平局，当前主胜不可做强胆
  ◆ 联赛学习: 样本20 | 胜平负60.0%/比分20.0%/大小球50.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=2 | 相似度0.69 | 赛果平局2 | 主导平局 | 防反向
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为2-0；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为主胜 2-0；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(80%)。
  ■ 赛果: 主胜 2-1
  · MatchID: 1335563 | 记忆ID: la_liga|2026-10-24|桑坦德竞技|西班牙人 | 更新时间: 2026-10-25 13:04:42

- [premier_league|2026-10-24|阿森纳|埃弗顿] 2026-10-24 英超 阿森纳 vs 埃弗顿 | MatchID: 1331838
  预测: 主胜 (66.9%) | 比分: 2-1 > 1-1 > 1-0 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 1.39/4.57/7.46->1.42/4.59/7.35
  ◦ 亚盘: 一/球半 1.87/1.96->一/球半 2.00/1.84
  ◦ 大小: 2.75 1.97/1.85->2.75 1.94/1.87
  ◦ 凯利: 0.86/0.90/0.99->0.83/0.97/1.07
  ▲ 风险: 中(50) 历史同向反打(25次); 双方近期状态波动较大，提升平局与冷门容错; 爆冷指数中高(50)
  ◆ 冷门应对: 保护要求：至少选3/1（风险指数50）
  ◆ 联赛学习: 样本21 | 胜平负57.1%/比分33.3%/大小球33.3% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配4场，对应高频比分为2-0/3-2/3-0；临场赔率轨迹门槛命中3场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中3场，历史更支持主胜，可顺当前主胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局100%/客胜0%；盘口相似案例5场，历史平均总进球约2.00，最相近盘口样本赛果为主胜 2-0；爆冷风险参考3场，高频风险包括历史同向反打、伤病风险。
  ■ 赛果: 主胜 2-0
  · MatchID: 1331838 | 记忆ID: premier_league|2026-10-24|阿森纳|埃弗顿 | 更新时间: 2026-10-25 13:04:21

- [premier_league|2026-10-24|考文垂|富勒姆] 2026-10-24 英超 考文垂 vs 富勒姆 | MatchID: 1331841
  预测: 客胜 (40.2%) | 比分: 1-2 > 1-1 > 0-1 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 2.90/3.47/2.28->3.05/3.47/2.25
  ◦ 亚盘: 平/半 1.82/2.03->平/半 2.13/1.82
  ◦ 大小: 2.75 1.94/1.87->2.75 1.95/1.88
  ◦ 凯利: 0.91/0.91/0.85->0.89/0.90/0.87
  ▲ 风险: 高(99) 平局概率29.0%超过25%，不得遗漏; 欧赔相似盘反向：历史更偏平局(100%, n=3); 历史同向反打(15次)
  ◆ 冷门应对: 盘口标记回避，任九剔除；必须防平局，当前客胜不可做强胆
  ◆ 联赛学习: 样本21 | 胜平负57.1%/比分33.3%/大小球33.3% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=3 | 相似度0.83 | 赛果平局3 | 主导平局 | 防反向
  ◆ RAG记忆: 历史复盘先按客胜方向匹配0场；临场赔率轨迹门槛命中4场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中4场，但历史实际赛果更偏主胜，建议降低客胜仓位并防范反向结果。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，历史平均总进球约2.00，最相近盘口样本赛果为平局 1-1；爆冷风险参考3场，高频风险包括历史同向反打、伤病风险。
  ■ 赛果: 客胜 0-1
  · MatchID: 1331841 | 记忆ID: premier_league|2026-10-24|考文垂|富勒姆 | 更新时间: 2026-10-25 13:04:07

- [bundesliga|2026-10-24|莱比锡红牛|埃尔沃斯堡] 2026-10-24 德甲 莱比锡红牛 vs 埃尔沃斯堡 | MatchID: 1336370
  预测: 主胜 (54.1%) | 比分: 2-1 > 1-1 > 3-1 | 大小球: 中性 3.75 (证据不足)
  ◦ 欧赔: 1.32/5.70/7.18->1.50/5.00/5.26
  ◦ 亚盘: 球半 1.88/1.96->一/球半 2.04/1.81
  ◦ 大小: 3.75 1.89/1.92->3.75 1.93/1.90
  ◦ 凯利: 0.85/0.95/0.96->0.87/0.92/0.91
  ▲ 风险: 高(80) 平局概率28.0%超过25%，不得遗漏; 历史同向反打(20次); 双方近期状态波动较大，提升平局与冷门容错
  ◆ 冷门应对: 冷门指数80，禁止单选；优先剔除，保留时选3/1
  ◆ 联赛学习: 样本19 | 胜平负57.9%/比分26.3%/大小球42.1% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配4场，对应高频比分为2-1/6-0/3-1；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，历史平均总进球约6.00，最相近盘口样本赛果为主胜 6-0；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 主胜 4-0
  · MatchID: 1336370 | 记忆ID: bundesliga|2026-10-24|莱比锡红牛|埃尔沃斯堡 | 更新时间: 2026-10-25 13:03:27

- [bundesliga|2026-10-24|美因茨|云达不莱梅] 2026-10-24 德甲 美因茨 vs 云达不莱梅 | MatchID: 1336375
  预测: 主胜 (53.0%) | 比分: 2-1 > 1-1 > 3-1 | 大小球: 中性 3 (证据不足)
  ◦ 欧赔: 1.70/4.05/4.22->1.71/4.10/4.32
  ◦ 亚盘: 半/一 1.86/1.94->半/一 1.86/1.95
  ◦ 大小: 3.00 1.81/1.99->3.00 1.82/2.02
  ◦ 凯利: 0.87/0.90/0.92->0.88/0.89/0.90
  ▲ 风险: 高(95) 平局概率25.1%超过25%，不得遗漏; 历史同向反打(20次); 双方近期状态波动较大，提升平局与冷门容错
  ◆ 冷门应对: 冷门指数95，禁止单选；优先剔除，保留时选3/0/1
  ◆ 联赛学习: 样本19 | 胜平负57.9%/比分26.3%/大小球42.1% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=1 | 相似度0.85 | 赛果平局1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按主胜方向匹配2场，对应高频比分为4-3；临场赔率轨迹门槛命中3场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中3场，历史更支持主胜，可顺当前主胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜0%/平局50%/客胜50%；盘口相似案例5场，最相近盘口样本赛果为主胜 4-3；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 客胜 2-3
  · MatchID: 1336375 | 记忆ID: bundesliga|2026-10-24|美因茨|云达不莱梅 | 更新时间: 2026-10-25 13:03:00

- [bundesliga|2026-10-24|科隆|沙尔克04] 2026-10-24 德甲 科隆 vs 沙尔克04 | MatchID: 1336376
  预测: 主胜 (50.7%) | 比分: 2-1 > 1-1 > 3-1 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 2.07/3.69/3.13->2.02/3.69/3.40
  ◦ 亚盘: 半球 2.00/1.76->半球 1.98/1.81
  ◦ 大小: 3.00 1.91/1.90->2.75 1.87/1.96
  ◦ 凯利: 0.86/0.88/0.93->0.82/0.93/0.97
  ▲ 风险: 高(95) 平局概率25.8%超过25%，不得遗漏; 历史同向反打(20次); 双方近期状态波动较大，提升平局与冷门容错
  ◆ 冷门应对: 冷门指数95，禁止单选；优先剔除，保留时选3/1
  ◆ 联赛学习: 样本19 | 胜平负57.9%/比分26.3%/大小球42.1% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=1 | 相似度0.71 | 赛果客胜1 | 主导客胜 | 观察
  ◆ RAG记忆: 历史复盘先按主胜方向匹配2场，对应高频比分为2-1/4-3/1-1；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜50%/平局50%/客胜0%；盘口相似案例5场，历史平均总进球约0.00，最相近盘口样本赛果为主胜 4-3；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(60%)。
  ■ 赛果: 平局 0-0
  · MatchID: 1336376 | 记忆ID: bundesliga|2026-10-24|科隆|沙尔克04 | 更新时间: 2026-10-25 13:02:32

- [bundesliga|2026-10-24|奥格斯堡|柏林联合] 2026-10-24 德甲 奥格斯堡 vs 柏林联合 | MatchID: 1336374
  预测: 主胜 (56.8%) | 比分: 2-1 > 1-1 > 3-1 | 大小球: 中性 3.25 (证据不足)
  ◦ 欧赔: 1.80/3.91/3.84->1.71/4.15/4.25
  ◦ 亚盘: 半球 1.85/1.90->半/一 1.88/1.90
  ◦ 大小: 3.00 1.85/1.92->3.25 1.91/1.88
  ◦ 凯利: 0.85/0.92/0.94->0.83/0.96/0.97
  ▲ 风险: 低(36) 历史同向反打(20次); 双方近期状态波动较大，提升平局与冷门容错; 主队资金热度疑似受诱盘放大，已降权处理
  ◆ 冷门应对: 保护要求：至少选3/1（风险指数36）
  ◆ 联赛学习: 样本19 | 胜平负57.9%/比分26.3%/大小球42.1% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=2 | 相似度0.80 | 赛果平局1/客胜1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按主胜方向匹配4场，对应高频比分为2-1/1-0/4-0；临场赔率轨迹门槛命中3场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中3场，历史更支持主胜，可顺当前主胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，历史平均总进球约4.00，最相近盘口样本赛果为主胜 4-0；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 平局 1-1
  · MatchID: 1336374 | 记忆ID: bundesliga|2026-10-24|奥格斯堡|柏林联合 | 更新时间: 2026-10-25 13:02:18

- [bundesliga|2026-10-24|帕德博恩|汉堡] 2026-10-24 德甲 帕德博恩 vs 汉堡 | MatchID: 1336377
  预测: 主胜 (38.7%) | 比分: 2-1 > 1-1 > 3-1 | 大小球: 中性 3 (证据不足)
  ◦ 欧赔: 2.27/3.69/2.75->2.37/3.59/2.78
  ◦ 亚盘: 平/半 1.96/1.80->平/半 1.95/1.88
  ◦ 大小: 3.00 1.95/1.87->3.00 2.00/1.84
  ◦ 凯利: 0.89/0.90/0.86->0.90/0.92/0.84
  ▲ 风险: 低(36) 平局概率30.2%超过25%，不得遗漏; 历史同向反打(20次); 资金流向代理偏平局
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本19 | 胜平负57.9%/比分26.3%/大小球42.1% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配3场，对应高频比分为4-3/3-1/1-2；临场赔率轨迹门槛命中2场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中2场，历史更支持主胜，可顺当前主胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜50%/平局50%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为主胜 4-3；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(60%)。
  ■ 赛果: 主胜 1-0
  · MatchID: 1336377 | 记忆ID: bundesliga|2026-10-24|帕德博恩|汉堡 | 更新时间: 2026-10-25 13:01:35

- [serie_a|2026-10-24|科莫|萨索洛] 2026-10-24 意甲 科莫 vs 萨索洛 | MatchID: 1328132
  预测: 主胜 (60.9%) | 比分: 2-0 > 2-1 > 1-1 | 大小球: 中性 3.5 (不下注)
  ◦ 欧赔: 1.42/4.69/6.50->1.48/4.85/5.56
  ◦ 亚盘: 一/球半 1.96/1.87->一/球半 2.01/1.83
  ◦ 大小: 3.00 1.88/1.98->3.50 1.95/1.89
  ◦ 凯利: 0.87/0.92/0.91->0.83/0.96/1.04
  ▲ 风险: 中(60) 平局概率27.1%超过25%，不得遗漏; 历史同向反打(40次); 双方近期状态波动较大，提升平局与冷门容错
  ◆ 冷门应对: 保护要求：至少选3/1（风险指数60）
  ◆ 联赛学习: 样本21 | 胜平负52.4%/比分19.1%/大小球42.9% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配4场，对应高频比分为2-1/1-1/1-0；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为主胜 2-0；爆冷风险参考3场，高频风险包括历史同向反打、控球倾向差异。
  ■ 赛果: 主胜 2-0
  · MatchID: 1328132 | 记忆ID: serie_a|2026-10-24|科莫|萨索洛 | 更新时间: 2026-10-25 13:01:08

- [serie_a|2026-10-24|卡利亚里|博洛尼亚] 2026-10-24 意甲 卡利亚里 vs 博洛尼亚 | MatchID: 1328131
  预测: 客胜 (34.3%) | 比分: 1-1 > 0-0 > 0-1 | 大小球: 中性 2.25 (不下注)
  ◦ 欧赔: 3.00/3.08/2.41->2.86/2.97/2.67
  ◦ 亚盘: 平/半 1.74/2.09->平手 1.99/1.84
  ◦ 大小: 2.25 1.91/1.88->2.25 1.96/1.84
  ◦ 凯利: 0.83/0.88/0.94->0.98/0.86/0.83
  ▲ 风险: 中(43) 平局概率34.2%超过25%，不得遗漏; 历史同向反打(19次); [案例库] 相似案例:佛罗伦萨vs热那亚(中度爆冷,平局大师 s=0.956
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本21 | 胜平负52.4%/比分19.1%/大小球42.9% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按客胜方向匹配1场，对应高频比分为0-3；临场赔率轨迹门槛命中1场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中1场，但历史实际赛果更偏主胜，建议降低客胜仓位并防范反向结果。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为客胜 0-3；爆冷风险参考3场，高频风险包括历史同向反打、实力差距中高(-12.6)。
  ■ 赛果: 客胜 0-2
  · MatchID: 1328131 | 记忆ID: serie_a|2026-10-24|卡利亚里|博洛尼亚 | 更新时间: 2026-10-25 13:00:55

- [la_liga|2026-10-24|巴列卡诺|埃尔切] 2026-10-24 西甲 巴列卡诺 vs 埃尔切 | MatchID: 1335565
  预测: 主胜 (54.0%) | 比分: 2-1 > 1-1 > 3-1 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 1.74/3.74/4.41->1.73/3.84/4.52
  ◦ 亚盘: 半/一 1.92/1.86->半/一 1.91/1.88
  ◦ 大小: 2.50 1.89/1.92->2.75 1.96/1.88
  ◦ 凯利: 0.85/0.92/0.96->0.85/0.93/0.94
  ▲ 风险: 中(43) 平局概率25.9%超过25%，不得遗漏; 欧赔相似盘反向：历史更偏平局(100%, n=2); 历史同向反打(35次)
  ◆ 冷门应对: 盘口标记回避，任九剔除；必须防平局，当前主胜不可做强胆
  ◆ 联赛学习: 样本20 | 胜平负60.0%/比分20.0%/大小球50.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=2 | 相似度0.79 | 赛果平局2 | 主导平局 | 防反向
  ◆ RAG记忆: 历史复盘先按主胜方向匹配0场；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜0%/平局100%/客胜0%；盘口相似案例5场；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(60%)。
  ■ 赛果: 客胜 0-3
  · MatchID: 1335565 | 记忆ID: la_liga|2026-10-24|巴列卡诺|埃尔切 | 更新时间: 2026-10-25 13:00:41

- [premier_league|2026-10-24|阿斯顿维拉|曼城] 2026-10-24 英超 阿斯顿维拉 vs 曼城 | MatchID: 1331840
  预测: 客胜 (54.2%) | 比分: 1-2 > 1-1 > 0-1 | 大小球: 中性 3.5 (证据不足)
  ◦ 欧赔: 4.36/3.94/1.69->4.61/4.42/1.62
  ◦ 亚盘: 半/一 1.98/1.83->一球 1.82/2.02
  ◦ 大小: 3.00 1.91/1.95->3.50 1.97/1.83
  ◦ 凯利: 0.91/0.91/0.87->0.94/0.94/0.85
  ▲ 风险: 高(100) 平局概率28.3%超过25%，不得遗漏; 历史同向反打(15次); 平局凯利偏低
  ◆ 冷门应对: 冷门指数100，禁止单选；优先剔除，保留时选0/1
  ◆ 联赛学习: 样本21 | 胜平负57.1%/比分33.3%/大小球33.3% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按客胜方向匹配1场，对应高频比分为0-1；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局100%/客胜0%；盘口相似案例5场，历史平均总进球约3.00，最相近盘口样本赛果为客胜 0-1；爆冷风险参考3场，高频风险包括伤病风险、历史同向反打。
  ■ 赛果: 主胜 2-1
  · MatchID: 1331840 | 记忆ID: premier_league|2026-10-24|阿斯顿维拉|曼城 | 更新时间: 2026-10-25 13:00:28

- [ligue_1|2026-10-24|布雷斯特|尼斯] 2026-10-24 法甲 布雷斯特 vs 尼斯 | MatchID: 1328556
  预测: 主胜 (61.9%) | 比分: 2-1 > 1-1 > 3-1 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 2.15/3.54/3.06->2.29/3.47/2.98
  ◦ 亚盘: 平/半 1.91/1.92->平/半 2.00/1.85
  ◦ 大小: 2.75 1.86/1.91->2.75 1.83/1.94
  ◦ 凯利: 0.89/0.91/0.86->0.83/0.92/0.94
  ▲ 风险: 低(31) 历史同向反打(13次); 双方近期状态波动较大，提升平局与冷门容错; 三盘口背离，提升平局与冷门容错
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本18 | 胜平负61.1%/比分33.3%/大小球50.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配2场，对应高频比分为2-1/4-3/1-1；临场赔率轨迹门槛命中3场，操作建议为observe，临场建议: 历史盘口轨迹样本已命中，但支持方向仍不够集中，建议继续观察实时盘口变化。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为主胜 4-3；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 客胜 1-2
  · MatchID: 1328556 | 记忆ID: ligue_1|2026-10-24|布雷斯特|尼斯 | 更新时间: 2026-10-24 09:24:38

- [la_liga|2026-10-24|阿拉维斯|马拉加] 2026-10-24 西甲 阿拉维斯 vs 马拉加 | MatchID: 1335569
  预测: 主胜 (54.1%) | 比分: 2-0 > 1-1 > 3-0 | 大小球: 中性 2.25 (证据不足)
  ◦ 欧赔: 1.77/3.53/4.49->1.59/3.79/6.06
  ◦ 亚盘: 半/一 2.01/1.86->一球 2.06/1.82
  ◦ 大小: 2.50 2.02/1.83->2.25 1.84/2.01
  ◦ 凯利: 0.86/0.91/0.92->0.84/0.97/0.96
  ▲ 风险: 中(50) 历史同向反打(34次); 主队资金热度疑似受诱盘放大，已降权处理; 主队方向共振但存在诱盘风险
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本19 | 胜平负63.2%/比分15.8%/大小球52.6% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为1-0/0-0/2-0；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场；爆冷风险参考3场，高频风险包括历史同向反打、双方近期状态波动较大，提升平局与冷门容错。
  ■ 赛果: 平局 1-1
  · MatchID: 1335569 | 记忆ID: la_liga|2026-10-24|阿拉维斯|马拉加 | 更新时间: 2026-10-24 09:24:33

- [serie_a|2026-10-24|都灵|蒙扎] 2026-10-24 意甲 都灵 vs 蒙扎 | MatchID: 1328138
  预测: 主胜 (55.9%) | 比分: 2-1 > 1-1 > 1-0 | 大小球: 中性 2.75 (不下注)
  ◦ 欧赔: 2.08/3.38/3.36->2.12/3.41/3.40
  ◦ 亚盘: 平/半 1.82/2.01->平/半 1.71/2.17
  ◦ 大小: 2.50 1.95/1.83->2.75 1.97/1.85
  ◦ 凯利: 0.83/0.94/0.92->0.85/0.85/0.99
  ▲ 风险: 高(95) 历史同向反打(40次); 双方近期状态波动较大，提升平局与冷门容错; 平局凯利偏低
  ◆ 冷门应对: 盘口标记回避，任九剔除
  ◆ 联赛学习: 样本20 | 胜平负50.0%/比分20.0%/大小球40.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=1 | 相似度0.83 | 赛果平局1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按主胜方向匹配3场，对应高频比分为3-1/1-0/1-1；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，历史平均总进球约4.00，最相近盘口样本赛果为主胜 4-0；爆冷风险参考3场，高频风险包括历史同向反打、实力差距大(+22.1)。
  ■ 赛果: 主胜 3-2
  · MatchID: 1328138 | 记忆ID: serie_a|2026-10-24|都灵|蒙扎 | 更新时间: 2026-10-24 09:24:27

- [bundesliga|2026-10-24|斯图加特|门兴格拉德巴赫] 2026-10-24 德甲 斯图加特 vs 门兴格拉德巴赫 | MatchID: 1336371
  预测: 主胜 (63.9%) | 比分: 3-1 > 3-0 > 2-1 | 大小球: 中性 3.75 (证据不足)
  ◦ 欧赔: 1.38/5.23/6.34->1.31/5.91/7.81
  ◦ 亚盘: 球半 1.97/1.83->球半 1.93/1.88
  ◦ 大小: 3.75 1.85/1.92->3.75 1.86/1.93
  ◦ 凯利: 0.89/0.90/0.83->0.85/1.01/0.96
  ▲ 风险: 中(60) 历史同向反打(19次); 爆冷指数中高(60); 实力差距大(+34.3)
  ◆ 冷门应对: 保护要求：至少选3/0（风险指数60）
  ◆ 联赛学习: 样本18 | 胜平负61.1%/比分27.8%/大小球38.9% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ RAG记忆: 历史复盘先按主胜方向匹配3场，对应高频比分为1-0/2-1/1-1；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为主胜 1-0；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 客胜 2-3
  · MatchID: 1336371 | 记忆ID: bundesliga|2026-10-24|斯图加特|门兴格拉德巴赫 | 更新时间: 2026-10-24 09:24:17

- [premier_league|2026-10-24|伊普斯维奇|诺丁汉森林] 2026-10-24 英超 伊普斯维奇 vs 诺丁汉森林 | MatchID: 1331844
  预测: 主胜 (37.2%) | 比分: 2-1 > 1-1 > 1-0 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 2.85/3.41/2.35->3.07/3.44/2.26
  ◦ 亚盘: 平/半 1.81/2.01->平/半 1.87/1.94
  ◦ 大小: 2.75 1.94/1.78->2.75 1.93/1.83
  ◦ 凯利: 0.85/0.89/0.92->0.88/0.90/0.88
  ▲ 风险: 中(52) 欧赔相似盘反向：历史更偏平局(100%, n=2); 历史同向反打(24次); [欧赔相似盘] 历史冷门样本更偏平局(100%, n=2)
  ◆ 冷门应对: 必须防平局，当前主胜不可做强胆
  ◆ 联赛学习: 样本20 | 胜平负60.0%/比分30.0%/大小球35.0% | 联赛权重1.000 | 调权:默认权重附近 | 旧统计仅供诊断，未用于调权或增加置信度
  ◆ 欧赔相似盘: n=2 | 相似度0.77 | 赛果平局2 | 主导平局 | 防反向
  ◆ RAG记忆: 历史复盘先按主胜方向匹配0场；临场赔率轨迹门槛命中4场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中4场，但历史实际赛果更偏平局，建议降低主胜仓位并防范反向结果。；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为平局 1-1；爆冷风险参考3场，高频风险包括历史同向反打、伤病风险。
  ■ 赛果: 平局 1-1
  · MatchID: 1331844 | 记忆ID: premier_league|2026-10-24|伊普斯维奇|诺丁汉森林 | 更新时间: 2026-10-24 09:24:08

- [la_liga|2026-10-22|莱万特|毕尔巴鄂竞技] 2026-10-22 西甲 莱万特 vs 毕尔巴鄂竞技 | MatchID: 1348975
  预测: 客胜 (39.6%) | 比分: 1-2 > 2-1 > 1-0 | 大小球: 中性 2.25 (证据不足)
  ◦ 欧赔: 3.24/3.35/2.15->3.42/3.21/2.19
  ◦ 亚盘: 平/半 1.96/1.88->平/半 1.93/1.89
  ◦ 大小: 2.50 1.94/1.85->2.25 1.83/1.98
  ◦ 凯利: 0.91/0.89/0.87->1.06/0.94/0.77
  ▲ 风险: 高(78) 历史同向反打(9次); 平局凯利偏低; 相似盘路平局率偏高
  ◆ 冷门应对: 冷门指数78，禁止单选；优先剔除，保留时选0/1
  ◆ 联赛学习: 样本18 | 胜平负66.7%/比分16.7%/大小球50.0% | 联赛权重1.010 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ 欧赔相似盘: n=1 | 相似度0.69 | 赛果平局1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按客胜方向匹配1场，对应高频比分为2-5；临场赔率轨迹门槛命中1场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中1场，但历史实际赛果更偏平局，建议降低客胜仓位并防范反向结果。；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为客胜 2-5；爆冷风险参考3场，高频风险包括历史同向反打、实力差距中高(-18.9)。
  ■ 赛果: 主胜 3-1
  · MatchID: 1348975 | 记忆ID: la_liga|2026-10-22|莱万特|毕尔巴鄂竞技 | 更新时间: 2026-10-22 13:00:30

- [la_liga|2026-10-20|赫塔费|巴列卡诺] 2026-10-20 西甲 赫塔费 vs 巴列卡诺 | MatchID: 1335554
  预测: 客胜 (35.3%) | 比分: 1-2 > 2-1 > 1-0 | 大小球: 中性 1.75 (证据不足)
  ◦ 欧赔: 2.62/3.01/2.84->2.97/2.87/2.69
  ◦ 亚盘: 平/半 2.02/1.85->平手 2.03/1.82
  ◦ 大小: 2.00 1.96/1.92->1.75 1.81/2.08
  ◦ 凯利: 0.85/0.86/0.94->0.98/0.82/0.88
  ▲ 风险: 高(95) 历史同向反打(8次); [实力-盘口不匹配] 平局赔率2.8681偏低，机构防范冷门; 双方近期状态波动较大，提升平局与冷门容错
  ◆ 冷门应对: 最高概率仅34.6%，无明确方向，任九剔除；14场需全包
  ◆ 联赛学习: 样本24 | 胜平负75.0%/比分29.2%/大小球45.8% | 联赛权重1.031 | 调权:默认权重附近 | 联赛近30天命中率高于全局基线，放大联赛学习调权
  ◆ 欧赔相似盘: n=1 | 相似度0.70 | 赛果平局1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按客胜方向匹配0场；临场赔率轨迹门槛命中1场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中1场，但历史实际赛果更偏平局，建议降低客胜仓位并防范反向结果。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局100%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为主胜 2-1；爆冷风险参考3场，高频风险包括历史同向反打、实力差距中高(-18.9)。
  ■ 赛果: 平局 1-1
  · MatchID: 1335554 | 记忆ID: la_liga|2026-10-20|赫塔费|巴列卡诺 | 更新时间: 2026-10-20 13:01:22

- [premier_league|2026-10-20|热刺|考文垂] 2026-10-20 英超 热刺 vs 考文垂 | MatchID: 1331837
  预测: 主胜 (53.7%) | 比分: 2-1 > 1-1 > 1-0 | 大小球: 小球 3 (72.3%)
  ◦ 欧赔: 1.48/4.45/5.92->1.54/4.39/5.60
  ◦ 亚盘: 一球 1.81/2.03->一球 1.92/1.93
  ◦ 大小: 3.00 1.91/1.89->3.00 1.98/1.82
  ◦ 凯利: 0.88/0.91/0.89->0.82/0.98/1.07
  ▲ 风险: 中(65) 历史同向反打(24次); 热刺伤病严重(3人); 三盘口背离，提升平局与冷门容错
  ◆ 冷门应对: 冷门指数65，至少双选3/1
  ◆ 联赛学习: 样本24 | 胜平负58.3%/比分33.3%/大小球33.3% | 联赛权重0.991 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ 欧赔相似盘: n=1 | 相似度0.79 | 赛果平局1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按主胜方向匹配3场，再按小球方向筛选1场，对应高频比分为2-0；临场赔率轨迹门槛命中2场，操作建议为observe，临场建议: 历史盘口轨迹样本已命中，但支持方向仍不够集中，建议继续观察实时盘口变化。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局0%/客胜100%；盘口相似案例5场，历史平均总进球约2.00，最相近盘口样本赛果为主胜 2-0；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率冷门占比高(40%)。
  ■ 赛果: 主胜 3-1
  · MatchID: 1331837 | 记忆ID: premier_league|2026-10-20|热刺|考文垂 | 更新时间: 2026-10-20 13:01:04

- [serie_a|2026-10-20|帕尔马|都灵] 2026-10-20 意甲 帕尔马 vs 都灵 | MatchID: 1328126
  预测: 客胜 (43.5%) | 比分: 1-2 > 1-1 > 0-1 | 大小球: 中性 2 (不下注)
  ◦ 欧赔: 2.91/3.11/2.45->3.26/3.00/2.39
  ◦ 亚盘: 平/半 1.77/2.08->平/半 1.83/2.02
  ◦ 大小: 2.25 2.06/1.80->2.00 1.81/2.01
  ◦ 凯利: 0.87/0.88/0.90->1.02/0.88/0.81
  ▲ 风险: 高(76) 历史同向反打(19次); [实力-盘口不匹配] 平局赔率2.9971偏低，机构防范冷门; 双方近期状态波动较大，提升平局与冷门容错
  ◆ 冷门应对: 冷门指数76，禁止单选；优先剔除，保留时选0/1
  ◆ 联赛学习: 样本24 | 胜平负45.8%/比分20.8%/大小球45.8% | 联赛权重0.969 | 调权:默认权重附近 | 联赛近30天命中率低于全局基线，收缩回默认权重
  ◆ 欧赔相似盘: n=1 | 相似度0.70 | 赛果平局1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按客胜方向匹配2场，对应高频比分为1-3；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为客胜 1-3；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(60%)。
  ■ 赛果: 客胜 0-3
  · MatchID: 1328126 | 记忆ID: serie_a|2026-10-20|帕尔马|都灵 | 更新时间: 2026-10-20 13:00:47

- [serie_a|2026-10-20|蒙扎|卡利亚里] 2026-10-20 意甲 蒙扎 vs 卡利亚里 | MatchID: 1328125
  预测: 客胜 (38.4%) | 比分: 0-1 > 1-1 > 1-0 | 大小球: 中性 2.5 (不下注)
  ◦ 欧赔: 2.34/3.15/3.08->2.40/3.21/3.00
  ◦ 亚盘: 平/半 2.00/1.82->平/半 2.06/1.75
  ◦ 大小: 2.25 1.80/1.95->2.50 2.00/1.77
  ◦ 凯利: 0.92/0.90/0.84->0.89/0.92/0.85
  ▲ 风险: 高(76) 历史同向反打(19次); 三盘口背离，提升平局与冷门容错; 平局凯利偏低
  ◆ 冷门应对: 冷门指数76，禁止单选；优先剔除，保留时选0/1
  ◆ 联赛学习: 样本24 | 胜平负45.8%/比分20.8%/大小球45.8% | 联赛权重0.969 | 调权:默认权重附近 | 联赛近30天命中率低于全局基线，收缩回默认权重
  ◆ 欧赔相似盘: n=1 | 相似度0.74 | 赛果平局1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按客胜方向匹配0场；临场赔率轨迹门槛命中2场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中2场，但历史实际赛果更偏主胜，建议降低客胜仓位并防范反向结果。；RAG召回5场相似比赛；盘口相似案例5场；爆冷风险参考3场，高频风险包括历史同向反打、历史爆冷案例(1个)。
  ■ 赛果: 主胜 4-0
  · MatchID: 1328125 | 记忆ID: serie_a|2026-10-20|蒙扎|卡利亚里 | 更新时间: 2026-10-20 13:00:30

- [la_liga|2026-10-19|皇家马德里|塞维利亚] 2026-10-19 西甲 皇家马德里 vs 塞维利亚 | MatchID: 1335557
  预测: 主胜 (76.2%) | 比分: 3-1 > 1-1 > 2-0 | 大小球: 中性 3.5 (证据不足)
  ◦ 欧赔: 1.23/6.49/10.19->1.22/6.72/11.17
  ◦ 亚盘: 两球 1.94/1.94->球半 1.76/2.06
  ◦ 大小: 3.50 1.92/1.87->3.50 1.95/1.83
  ◦ 凯利: 0.94/0.94/0.94->0.95/0.95/0.95
  ▲ 风险: 高(71) 历史同向反打(34次); 双方近期状态波动较大，提升平局与冷门容错; 主队资金热度疑似受诱盘放大，已降权处理
  ◆ 冷门应对: 冷门指数71，禁止单选；优先剔除，保留时选3/1
  ◆ 联赛学习: 样本23 | 胜平负60.9%/比分30.4%/大小球43.5% | 联赛权重1.012 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ RAG记忆: 历史复盘先按主胜方向匹配0场；RAG召回5场相似比赛；盘口相似案例5场；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(60%)。
  ■ 赛果: 主胜 4-1
  · MatchID: 1335557 | 记忆ID: la_liga|2026-10-19|皇家马德里|塞维利亚 | 更新时间: 2026-10-19 13:06:53

- [ligue_1|2026-10-19|里昂|尼斯] 2026-10-19 法甲 里昂 vs 尼斯 | MatchID: 1328550
  预测: 主胜 (60.0%) | 比分: 2-1 > 1-1 > 2-0 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 1.64/3.99/4.77->1.77/3.87/4.21
  ◦ 亚盘: 半/一 1.85/1.97->半/一 1.99/1.85
  ◦ 大小: 2.75 1.82/1.95->2.75 1.79/2.00
  ◦ 凯利: 0.92/0.88/0.80->0.85/0.95/0.91
  ▲ 风险: 高(83) 历史同向反打(13次); 双方近期状态波动较大，提升平局与冷门容错; 三盘口背离，提升平局与冷门容错
  ◆ 冷门应对: 冷门指数83，禁止单选；优先剔除，保留时选3/1
  ◆ 联赛学习: 样本22 | 胜平负68.2%/比分36.4%/大小球54.5% | 联赛权重1.040 | 调权:默认权重附近 | 联赛近30天命中率高于全局基线，放大联赛学习调权
  ◆ 欧赔相似盘: n=1 | 相似度0.72 | 赛果客胜1 | 主导客胜 | 观察
  ◆ RAG记忆: 历史复盘先按主胜方向匹配0场；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为平局 1-1；爆冷风险参考3场，高频风险包括历史同向反打、实力差距中高(+14.1)。
  ■ 赛果: 主胜 2-1
  · MatchID: 1328550 | 记忆ID: ligue_1|2026-10-19|里昂|尼斯 | 更新时间: 2026-10-19 13:06:49

- [serie_a|2026-10-19|尤文图斯|拉齐奥] 2026-10-19 意甲 尤文图斯 vs 拉齐奥 | MatchID: 1328123
  预测: 主胜 (59.8%) | 比分: 2-1 > 1-1 > 1-0 | 大小球: 中性 2.5 (不下注)
  ◦ 欧赔: 1.66/3.72/4.91->1.60/3.99/5.41
  ◦ 亚盘: 半/一 1.83/2.04->半/一 1.78/2.04
  ◦ 大小: 2.50 1.93/1.87->2.50 1.86/1.94
  ◦ 凯利: 0.85/0.92/0.96->0.89/0.88/0.90
  ▲ 风险: 高(80) 历史同向反打(38次); 平局凯利偏低; 爆冷指数高(80)
  ◆ 冷门应对: 冷门指数80，禁止单选；优先剔除，保留时选3/1
  ◆ 联赛学习: 样本24 | 胜平负37.5%/比分25.0%/大小球41.7% | 联赛权重0.961 | 调权:默认权重附近 | 联赛近30天命中率低于全局基线，收缩回默认权重
  ◆ RAG记忆: 历史复盘先按主胜方向匹配2场，对应高频比分为3-1/4-2；临场赔率轨迹门槛命中1场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中1场，历史更支持主胜，可顺当前主胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局100%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为主胜 3-1；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(80%)。
  ■ 赛果: 客胜 0-3
  · MatchID: 1328123 | 记忆ID: serie_a|2026-10-19|尤文图斯|拉齐奥 | 更新时间: 2026-10-19 13:06:36

- [la_liga|2026-10-19|马拉加|皇家社会] 2026-10-19 西甲 马拉加 vs 皇家社会 | MatchID: 1335555
  预测: 客胜 (42.2%) | 比分: 0-2 > 0-1 > 1-2 | 大小球: 中性 3 (证据不足)
  ◦ 欧赔: 3.12/3.49/2.14->3.14/3.57/2.17
  ◦ 亚盘: 平/半 1.94/1.86->平/半 1.96/1.88
  ◦ 大小: 2.50 1.81/2.06->3.00 2.02/1.81
  ◦ 凯利: 0.89/0.91/0.87->0.97/0.95/0.80
  ▲ 风险: 高(100) 欧赔相似盘反向：历史更偏平局(100%, n=2); 历史同向反打(8次); [欧赔相似盘] 历史冷门样本更偏平局(100%, n=2)
  ◆ 冷门应对: 必须防平局，当前客胜不可做强胆
  ◆ 联赛学习: 样本23 | 胜平负60.9%/比分30.4%/大小球43.5% | 联赛权重1.012 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ 欧赔相似盘: n=2 | 相似度0.75 | 赛果平局2 | 主导平局 | 防反向
  ◆ RAG记忆: 历史复盘先按客胜方向匹配1场，对应高频比分为2-3/1-2/1-3；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局0%/客胜100%；盘口相似案例5场；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(60%)。
  ■ 赛果: 客胜 2-5
  · MatchID: 1335555 | 记忆ID: la_liga|2026-10-19|马拉加|皇家社会 | 更新时间: 2026-10-19 13:05:39

- [serie_a|2026-10-19|AC米兰|亚特兰大] 2026-10-19 意甲 AC米兰 vs 亚特兰大 | MatchID: 1328124
  预测: 主胜 (53.0%) | 比分: 2-1 > 1-1 > 2-0 | 大小球: 中性 2.75 (不下注)
  ◦ 欧赔: 1.84/3.61/3.94->1.67/4.00/4.74
  ◦ 亚盘: 半球 1.87/1.97->半/一 1.83/1.98
  ◦ 大小: 2.50 1.86/2.01->2.75 1.86/2.00
  ◦ 凯利: 0.85/0.90/0.96->0.82/0.96/1.01
  ▲ 风险: 中(45) 历史同向反打(38次); 双方近期状态波动较大，提升平局与冷门容错; ⚠️欧赔深压·热门被人气虚抬
  ◆ 冷门应对: 冷门指数45，至少双选3/1
  ◆ 联赛学习: 样本24 | 胜平负37.5%/比分25.0%/大小球41.7% | 联赛权重0.961 | 调权:默认权重附近 | 联赛近30天命中率低于全局基线，收缩回默认权重
  ◆ RAG记忆: 历史复盘先按主胜方向匹配3场，对应高频比分为3-1/4-2/2-0；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为主胜 3-1；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 主胜 3-2
  · MatchID: 1328124 | 记忆ID: serie_a|2026-10-19|AC米兰|亚特兰大 | 更新时间: 2026-10-19 13:05:12

- [premier_league|2026-10-18|诺丁汉森林|阿森纳] 2026-10-18 英超 诺丁汉森林 vs 阿森纳 | MatchID: 1331836
  预测: 客胜 (63.8%) | 比分: 1-2 > 1-1 > 0-1 | 大小球: 中性 2.5 (证据不足)
  ◦ 欧赔: 5.47/3.91/1.57->6.00/3.93/1.57
  ◦ 亚盘: 一球 1.83/1.99->一球 1.86/1.99
  ◦ 大小: 2.50 1.88/1.92->2.50 1.95/1.86
  ◦ 凯利: 0.89/0.91/0.87->1.07/0.96/0.82
  ▲ 风险: 高(95) 历史同向反打(13次); 客队资金热度疑似受诱盘放大，已降权处理; 三盘口背离，提升平局与冷门容错
  ◆ 冷门应对: 冷门指数95，禁止单选；优先剔除，保留时选0/1
  ◆ 联赛学习: 样本25 | 胜平负56.0%/比分28.0%/大小球40.0% | 联赛权重0.998 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ RAG记忆: 历史复盘先按客胜方向匹配2场，对应高频比分为1-2/1-3；临场赔率轨迹门槛命中2场，操作建议为observe，临场建议: 历史盘口轨迹样本已命中，但支持方向仍不够集中，建议继续观察实时盘口变化。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局100%/客胜0%；盘口相似案例5场，历史平均总进球约2.00，最相近盘口样本赛果为客胜 1-2；爆冷风险参考3场，高频风险包括伤病风险、历史同向反打。
  ■ 赛果: 客胜 0-1
  · MatchID: 1331836 | 记忆ID: premier_league|2026-10-18|诺丁汉森林|阿森纳 | 更新时间: 2026-10-19 13:04:47

- [bundesliga|2026-10-18|门兴格拉德巴赫|霍芬海姆] 2026-10-18 德甲 门兴格拉德巴赫 vs 霍芬海姆 | MatchID: 1336364
  预测: 客胜 (44.5%) | 比分: 1-2 > 1-1 > 2-2 | 大小球: 中性 3.5 (证据不足)
  ◦ 欧赔: 3.32/3.96/1.93->2.91/4.00/2.14
  ◦ 亚盘: 半球 1.91/1.92->平/半 2.11/1.78
  ◦ 大小: 3.50 1.98/1.82->3.50 1.84/1.95
  ◦ 凯利: 0.97/0.92/0.82->0.82/0.94/0.91
  ▲ 风险: 高(100) 历史同向反打(13次); 主队资金热度疑似受诱盘放大，已降权处理; 主队方向共振但存在诱盘风险
  ◆ 冷门应对: 冷门指数100，禁止单选；优先剔除，保留时选0/3
  ◆ 联赛学习: 样本25 | 胜平负48.0%/比分12.0%/大小球44.0% | 联赛权重0.975 | 调权:默认权重附近 | 联赛近30天命中率低于全局基线，收缩回默认权重
  ◆ RAG记忆: 历史复盘先按客胜方向匹配1场，对应高频比分为0-1；临场赔率轨迹门槛命中2场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中2场，历史更支持客胜，可顺当前客胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，历史平均总进球约4.00，最相近盘口样本赛果为客胜 0-1；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 客胜 1-2
  · MatchID: 1336364 | 记忆ID: bundesliga|2026-10-18|门兴格拉德巴赫|霍芬海姆 | 更新时间: 2026-10-19 13:04:39

- [ligue_1|2026-10-18|洛里昂|摩纳哥] 2026-10-18 法甲 洛里昂 vs 摩纳哥 | MatchID: 1328549
  预测: 客胜 (51.5%) | 比分: 0-1 > 0-2 > 1-2 | 大小球: 中性 2.5 (证据不足)
  ◦ 欧赔: 3.52/3.48/1.99->3.56/3.41/2.06
  ◦ 亚盘: 半球 1.89/1.96->平/半 2.07/1.76
  ◦ 大小: 2.50 1.86/1.90->2.50 1.92/1.85
  ◦ 凯利: 0.93/0.91/0.85->0.99/0.99/0.79
  ▲ 风险: 高(70) 历史同向反打(7次); 双方近期状态波动较大，提升平局与冷门容错; 爆冷指数高(70)
  ◆ 冷门应对: 冷门指数70，禁止单选；优先剔除，保留时选0/1
  ◆ 联赛学习: 样本22 | 胜平负68.2%/比分36.4%/大小球54.5% | 联赛权重1.040 | 调权:默认权重附近 | 联赛近30天命中率高于全局基线，放大联赛学习调权
  ◆ RAG记忆: 历史复盘先按客胜方向匹配2场，对应高频比分为0-2/0-3；临场赔率轨迹门槛命中1场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中1场，历史更支持客胜，可顺当前客胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为客胜 0-2；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 主胜 1-0
  · MatchID: 1328549 | 记忆ID: ligue_1|2026-10-18|洛里昂|摩纳哥 | 更新时间: 2026-10-19 13:04:21

- [ligue_1|2026-10-18|巴黎FC|雷恩] 2026-10-18 法甲 巴黎FC vs 雷恩 | MatchID: 1328551
  预测: 主胜 (52.9%) | 比分: 2-1 > 1-1 > 1-0 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 2.28/3.53/2.87->2.14/3.56/3.24
  ◦ 亚盘: 平/半 1.95/1.85->平/半 1.78/2.10
  ◦ 大小: 2.75 1.80/1.99->2.75 1.79/2.01
  ◦ 凯利: 0.94/0.94/0.94->0.95/0.95/0.95
  ▲ 风险: 高(81) 历史同向反打(13次); 双方近期状态波动较大，提升平局与冷门容错; 平局凯利偏低
  ◆ 冷门应对: 冷门指数81，禁止单选；优先剔除，保留时选3/0
  ◆ 联赛学习: 样本22 | 胜平负68.2%/比分36.4%/大小球54.5% | 联赛权重1.040 | 调权:默认权重附近 | 联赛近30天命中率高于全局基线，放大联赛学习调权
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为2-1；临场赔率轨迹门槛命中1场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中1场，历史更支持主胜，可顺当前主胜方向轻中仓跟进。；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为主胜 2-1；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 主胜 4-3
  · MatchID: 1328551 | 记忆ID: ligue_1|2026-10-18|巴黎FC|雷恩 | 更新时间: 2026-10-19 13:03:53

- [ligue_1|2026-10-18|勒阿弗尔|欧塞尔] 2026-10-18 法甲 勒阿弗尔 vs 欧塞尔 | MatchID: 1328546
  预测: 主胜 (53.3%) | 比分: 2-1 > 1-1 > 1-0 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 2.35/3.37/2.87->2.27/3.46/3.02
  ◦ 亚盘: 平手 1.78/2.03->平/半 1.98/1.84
  ◦ 大小: 2.50 1.90/1.90->2.75 1.95/1.86
  ◦ 凯利: 0.94/0.94/0.94->0.94/0.94/0.94
  ▲ 风险: 低(31) 历史同向反打(13次); 平局凯利偏低; 历史超级冷门(1次)
  ◆ 联赛学习: 样本22 | 胜平负68.2%/比分36.4%/大小球54.5% | 联赛权重1.040 | 调权:默认权重附近 | 联赛近30天命中率高于全局基线，放大联赛学习调权
  ◆ 欧赔相似盘: n=1 | 相似度0.75 | 赛果平局1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为2-1；临场赔率轨迹门槛命中1场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中1场，历史更支持主胜，可顺当前主胜方向轻中仓跟进。；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为主胜 2-1；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 客胜 1-3
  · MatchID: 1328546 | 记忆ID: ligue_1|2026-10-18|勒阿弗尔|欧塞尔 | 更新时间: 2026-10-19 13:03:40

- [la_liga|2026-10-18|塞尔塔|阿拉维斯] 2026-10-18 西甲 塞尔塔 vs 阿拉维斯 | MatchID: 1335551
  预测: 主胜 (45.7%) | 比分: 2-1 > 1-1 > 1-0 | 大小球: 中性 2 (证据不足)
  ◦ 欧赔: 2.00/3.31/3.71->2.28/3.07/3.38
  ◦ 亚盘: 半球 1.96/1.86->平/半 1.86/2.02
  ◦ 大小: 2.25 1.96/1.92->2.00 1.93/1.96
  ◦ 凯利: 0.87/0.86/0.94->0.90/0.81/0.97
  ▲ 风险: 高(85) 欧赔相似盘反向：历史更偏平局(100%, n=2); 历史同向反打(34次); [实力-盘口不匹配] 平局赔率3.0684偏低，机构防范冷门
  ◆ 冷门应对: 必须防平局，当前主胜不可做强胆
  ◆ 联赛学习: 样本23 | 胜平负60.9%/比分30.4%/大小球43.5% | 联赛权重1.012 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ 欧赔相似盘: n=2 | 相似度0.78 | 赛果平局2 | 主导平局 | 防反向
  ◆ RAG记忆: 历史复盘先按主胜方向匹配0场；临场赔率轨迹门槛命中3场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中3场，但历史实际赛果更偏平局，建议降低主胜仓位并防范反向结果。；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为平局 1-1；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(80%)。
  ■ 赛果: 主胜 2-1
  · MatchID: 1335551 | 记忆ID: la_liga|2026-10-18|塞尔塔|阿拉维斯 | 更新时间: 2026-10-19 13:03:14

- [bundesliga|2026-10-18|勒沃库森|弗赖堡] 2026-10-18 德甲 勒沃库森 vs 弗赖堡 | MatchID: 1336361
  预测: 主胜 (57.3%) | 比分: 3-1 > 3-2 > 2-1 | 大小球: 中性 3.25 (证据不足)
  ◦ 欧赔: 1.66/4.16/4.32->1.60/4.44/4.73
  ◦ 亚盘: 半/一 1.84/1.98->一球 1.97/1.86
  ◦ 大小: 3.25 1.96/1.84->3.25 1.88/1.93
  ◦ 凯利: 0.84/0.93/0.99->0.82/0.95/1.05
  ▲ 风险: 高(80) 历史同向反打(19次); 双方近期状态波动较大，提升平局与冷门容错; 主队资金热度疑似受诱盘放大，已降权处理
  ◆ 冷门应对: 冷门指数80，禁止单选；优先剔除，保留时选3/0
  ◆ 联赛学习: 样本25 | 胜平负48.0%/比分12.0%/大小球44.0% | 联赛权重0.975 | 调权:默认权重附近 | 联赛近30天命中率低于全局基线，收缩回默认权重
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为2-1；临场赔率轨迹门槛命中2场，操作建议为observe，临场建议: 历史盘口轨迹样本已命中，但支持方向仍不够集中，建议继续观察实时盘口变化。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局0%/客胜100%；盘口相似案例5场，最相近盘口样本赛果为主胜 2-1；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(60%)。
  ■ 赛果: 主胜 2-1
  · MatchID: 1336361 | 记忆ID: bundesliga|2026-10-18|勒沃库森|弗赖堡 | 更新时间: 2026-10-19 13:02:48

- [ligue_1|2026-10-18|昂热|马赛] 2026-10-18 法甲 昂热 vs 马赛 | MatchID: 1328545
  预测: 客胜 (51.7%) | 比分: 1-2 > 0-2 > 0-1 | 大小球: 中性 3 (证据不足)
  ◦ 欧赔: 3.19/3.61/2.07->3.65/3.74/1.93
  ◦ 亚盘: 平/半 1.96/1.86->半球 1.90/1.91
  ◦ 大小: 3.00 2.01/1.84->3.00 2.03/1.83
  ◦ 凯利: 0.83/0.88/0.93->1.02/0.96/0.80
  ▲ 风险: 高(92) 历史同向反打(7次); 客队资金热度疑似受诱盘放大，已降权处理; 客队方向共振但存在诱盘风险
  ◆ 冷门应对: 必须防主胜，当前客胜不可做强胆；冷门指数92，禁止单选；优先剔除，保留时选0/1
  ◆ 联赛学习: 样本22 | 胜平负68.2%/比分36.4%/大小球54.5% | 联赛权重1.040 | 调权:默认权重附近 | 联赛近30天命中率高于全局基线，放大联赛学习调权
  ◆ 欧赔相似盘: n=2 | 相似度0.79 | 赛果主胜2 | 主导主胜 | 防反向
  ◆ RAG记忆: 历史复盘先按客胜方向匹配3场，对应高频比分为0-2/1-3/1-2；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局0%/客胜100%；盘口相似案例5场，最相近盘口样本赛果为客胜 0-2；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 客胜 2-5
  · MatchID: 1328545 | 记忆ID: ligue_1|2026-10-18|昂热|马赛 | 更新时间: 2026-10-19 13:02:37

- [premier_league|2026-10-18|利兹联|曼联] 2026-10-18 英超 利兹联 vs 曼联 | MatchID: 1331833
  预测: 客胜 (35.9%) | 比分: 1-2 > 1-1 > 0-1 | 大小球: 中性 2.5 (证据不足)
  ◦ 欧赔: 2.66/3.61/2.37->2.54/3.42/2.69
  ◦ 亚盘: 平/半 1.89/1.91->平手 1.85/1.97
  ◦ 大小: 3.00 1.98/1.78->2.50 1.88/1.93
  ◦ 凯利: 0.89/0.90/0.86->0.88/0.91/0.87
  ▲ 风险: 高(96) 历史同向反打(13次); 曼联伤病严重(4人); 双方近期状态波动较大，提升平局与冷门容错
  ◆ 冷门应对: 最高概率仅36.0%，无明确方向，任九剔除；14场需全包
  ◆ 联赛学习: 样本25 | 胜平负56.0%/比分28.0%/大小球40.0% | 联赛权重0.998 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ 欧赔相似盘: n=1 | 相似度0.74 | 赛果平局1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按客胜方向匹配1场，对应高频比分为1-2；临场赔率轨迹门槛命中2场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中2场，但历史实际赛果更偏主胜，建议降低客胜仓位并防范反向结果。；RAG召回5场相似比赛；盘口相似案例5场，历史平均总进球约3.00，最相近盘口样本赛果为客胜 1-2；爆冷风险参考3场，高频风险包括伤病风险、客队近期状态波动较大，削弱单边兑现预期。
  ■ 赛果: 平局 1-1
  · MatchID: 1331833 | 记忆ID: premier_league|2026-10-18|利兹联|曼联 | 更新时间: 2026-10-19 13:02:10

- [premier_league|2026-10-18|伯恩茅斯|桑德兰] 2026-10-18 英超 伯恩茅斯 vs 桑德兰 | MatchID: 1331828
  预测: 平局 (31.1%) | 比分: 1-1 > 2-1 > 1-0 | 大小球: 中性 2.5 (证据不足)
  ◦ 欧赔: 1.91/3.58/3.74->2.15/3.35/3.40
  ◦ 亚盘: 半球 1.97/1.79->平/半 1.80/1.98
  ◦ 大小: 2.50 1.79/1.98->2.50 1.93/1.84
  ◦ 凯利: 0.82/0.92/0.98->0.81/0.94/0.97
  ▲ 风险: 高(100) 历史同向反打(24次); 伯恩茅斯伤病严重(3人); 资金流向代理偏平局
  ◆ 冷门应对: 最高概率仅38.0%，无明确方向，任九剔除；14场需全包
  ◆ 联赛学习: 样本25 | 胜平负56.0%/比分28.0%/大小球40.0% | 联赛权重0.998 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ 欧赔相似盘: n=2 | 相似度0.71 | 赛果客胜1/平局1 | 主导客胜 | 观察
  ◆ RAG记忆: 历史复盘先按平局方向匹配2场，对应高频比分为1-1；临场赔率轨迹门槛命中2场，操作建议为observe，临场建议: 历史盘口轨迹样本已命中，但支持方向仍不够集中，建议继续观察实时盘口变化。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，历史平均总进球约3.50，最相近盘口样本赛果为平局 1-1；爆冷风险参考3场，高频风险包括伤病风险、历史同向反打。
  ■ 赛果: 主胜 2-0
  · MatchID: 1331828 | 记忆ID: premier_league|2026-10-18|伯恩茅斯|桑德兰 | 更新时间: 2026-10-19 13:01:46

- [serie_a|2026-10-18|佛罗伦萨|科莫] 2026-10-18 意甲 佛罗伦萨 vs 科莫 | MatchID: 1328121
  预测: 客胜 (39.9%) | 比分: 1-2 > 1-1 > 0-1 | 大小球: 中性 3 (不下注)
  ◦ 欧赔: 3.29/3.58/2.03->3.35/3.62/2.06
  ◦ 亚盘: 半球 1.86/2.04->平/半 2.06/1.77
  ◦ 大小: 2.75 1.83/1.97->3.00 2.02/1.79
  ◦ 凯利: 0.89/0.89/0.88->0.97/0.94/0.82
  ▲ 风险: 高(78) 历史同向反打(19次); 双方近期状态波动较大，提升平局与冷门容错; 平局凯利偏低
  ◆ 冷门应对: 冷门指数78，禁止单选；优先剔除，保留时选0/1
  ◆ 联赛学习: 样本24 | 胜平负37.5%/比分25.0%/大小球41.7% | 联赛权重0.961 | 调权:默认权重附近 | 联赛近30天命中率低于全局基线，收缩回默认权重
  ◆ 欧赔相似盘: n=1 | 相似度0.79 | 赛果平局1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按客胜方向匹配0场；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为平局 1-1；爆冷风险参考3场，高频风险包括历史同向反打、控球倾向差异。
  ■ 赛果: 客胜 1-3
  · MatchID: 1328121 | 记忆ID: serie_a|2026-10-18|佛罗伦萨|科莫 | 更新时间: 2026-10-19 13:01:18

- [premier_league|2026-10-18|布莱顿|水晶宫] 2026-10-18 英超 布莱顿 vs 水晶宫 | MatchID: 1331830
  预测: 主胜 (49.6%) | 比分: 2-1 > 1-1 > 2-2 | 大小球: 中性 3 (证据不足)
  ◦ 欧赔: 1.58/4.22/4.98->1.48/4.62/6.22
  ◦ 亚盘: 一球 1.94/1.87->一/球半 1.99/1.82
  ◦ 大小: 3.00 1.92/1.88->3.00 1.87/1.92
  ◦ 凯利: 0.94/0.94/0.94->0.95/0.95/0.95
  ▲ 风险: 高(70) 历史同向反打(24次); 布莱顿伤病严重(5人); 水晶宫伤病严重(3人)
  ◆ 冷门应对: 冷门指数70，禁止单选；优先剔除，保留时选3/0
  ◆ 联赛学习: 样本25 | 胜平负56.0%/比分28.0%/大小球40.0% | 联赛权重0.998 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ RAG记忆: 历史复盘先按主胜方向匹配3场，对应高频比分为3-1/3-0/2-0；临场赔率轨迹门槛命中1场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中1场，但历史实际赛果更偏平局，建议降低主胜仓位并防范反向结果。；RAG召回5场相似比赛，其中已完赛3场，结果分布为主胜33%/平局33%/客胜33%；盘口相似案例5场，历史平均总进球约2.00，最相近盘口样本赛果为主胜 3-0；爆冷风险参考3场，高频风险包括历史同向反打、伤病风险。
  ■ 赛果: 主胜 5-0
  · MatchID: 1331830 | 记忆ID: premier_league|2026-10-18|布莱顿|水晶宫 | 更新时间: 2026-10-19 13:01:05

- [la_liga|2026-10-18|奥萨苏纳|桑坦德竞技] 2026-10-18 西甲 奥萨苏纳 vs 桑坦德竞技 | MatchID: 1335556
  预测: 主胜 (36.3%) | 比分: 2-1 > 1-1 > 0-0 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 1.85/3.61/3.96->1.97/3.68/3.58
  ◦ 亚盘: 半球 1.84/1.97->半球 1.96/1.88
  ◦ 大小: 2.75 1.87/1.93->2.75 1.79/2.02
  ◦ 凯利: 0.90/0.92/0.83->0.86/0.92/0.90
  ▲ 风险: 中(43) 历史同向反打(34次); 三盘口背离，提升平局与冷门容错; 平局凯利偏低
  ◆ 冷门应对: 最高概率仅36.0%，无明确方向，任九剔除；14场需全包
  ◆ 联赛学习: 样本23 | 胜平负60.9%/比分30.4%/大小球43.5% | 联赛权重1.012 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ 欧赔相似盘: n=1 | 相似度0.73 | 赛果客胜1 | 主导客胜 | 观察
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为3-2；临场赔率轨迹门槛命中2场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中2场，但历史实际赛果更偏平局，建议降低主胜仓位并防范反向结果。；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为主胜 3-2；爆冷风险参考3场，高频风险包括历史同向反打、控球倾向差异。
  ■ 赛果: 主胜 2-0
  · MatchID: 1335556 | 记忆ID: la_liga|2026-10-18|奥萨苏纳|桑坦德竞技 | 更新时间: 2026-10-19 13:00:39

- [serie_a|2026-10-18|乌迪内斯|莱切] 2026-10-18 意甲 乌迪内斯 vs 莱切 | MatchID: 1328128
  预测: 主胜 (60.5%) | 比分: 2-1 > 1-1 > 1-0 | 大小球: 中性 2.25 (不下注)
  ◦ 欧赔: 1.87/3.47/4.02->1.81/3.48/4.50
  ◦ 亚盘: 半球 1.87/1.93->半球 1.81/2.01
  ◦ 大小: 2.50 1.96/1.84->2.25 1.81/1.98
  ◦ 凯利: 0.85/0.92/0.93->0.82/0.94/1.03
  ▲ 风险: 中(45) 历史同向反打(38次); 平局凯利偏低; 爆冷指数中高(45)
  ◆ 冷门应对: 冷门指数45，至少双选3/1
  ◆ 联赛学习: 样本24 | 胜平负37.5%/比分25.0%/大小球41.7% | 联赛权重0.961 | 调权:默认权重附近 | 联赛近30天命中率低于全局基线，收缩回默认权重
  ◆ 欧赔相似盘: n=1 | 相似度0.72 | 赛果平局1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按主胜方向匹配2场，对应高频比分为3-1；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局0%/客胜100%；盘口相似案例5场，最相近盘口样本赛果为主胜 3-1；爆冷风险参考3场，高频风险包括历史同向反打、历史爆冷案例(1个)。
  ■ 赛果: 客胜 0-3
  · MatchID: 1328128 | 记忆ID: serie_a|2026-10-18|乌迪内斯|莱切 | 更新时间: 2026-10-19 13:00:25

- [bundesliga|2026-10-17|埃尔沃斯堡|奥格斯堡] 2026-10-17 德甲 埃尔沃斯堡 vs 奥格斯堡 | MatchID: 1336368
  预测: 客胜 (41.4%) | 比分: 1-2 > 1-1 > 1-3 | 大小球: 中性 3.25 (证据不足)
  ◦ 欧赔: 2.41/3.73/2.55->2.42/3.74/2.62
  ◦ 亚盘: 平手 1.84/1.99->平手 1.85/2.02
  ◦ 大小: 3.25 1.94/1.89->3.25 1.91/1.93
  ◦ 凯利: 0.88/0.90/0.89->0.90/0.87/0.88
  ▲ 风险: 高(91) 历史同向反打(9次); 双方近期状态波动较大，提升平局与冷门容错; 平局凯利偏低
  ◆ 冷门应对: 冷门指数91，禁止单选；优先剔除，保留时选0/1
  ◆ 联赛学习: 样本20 | 胜平负55.0%/比分15.0%/大小球50.0% | 联赛权重0.991 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ 欧赔相似盘: n=1 | 相似度0.74 | 赛果平局1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按客胜方向匹配1场，对应高频比分为3-4；临场赔率轨迹门槛命中1场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中1场，但历史实际赛果更偏主胜，建议降低客胜仓位并防范反向结果。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为客胜 3-4；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 主胜 4-3
  · MatchID: 1336368 | 记忆ID: bundesliga|2026-10-17|埃尔沃斯堡|奥格斯堡 | 更新时间: 2026-10-18 18:12:19

- [la_liga|2026-10-18|瓦伦西亚|毕尔巴鄂竞技] 2026-10-18 西甲 瓦伦西亚 vs 毕尔巴鄂竞技 | MatchID: 1335558
  预测: 主胜 (37.5%) | 比分: 2-1 > 1-1 > 1-2 | 大小球: 大球 2.25 (67.7%)
  ◦ 欧赔: 3.37/3.34/2.08->3.15/3.25/2.30
  ◦ 亚盘: 平/半 1.99/1.83->平/半 1.86/1.97
  ◦ 大小: 2.25 1.83/2.00->2.25 1.82/1.98
  ◦ 凯利: 0.91/0.88/0.88->1.00/0.81/0.87
  ▲ 风险: 中(45) 历史同向反打(31次); 双方近期状态波动较大，提升平局与冷门容错; 平局凯利偏低
  ◆ 冷门应对: 最高概率仅37.0%，无明确方向，任九剔除；14场需全包
  ◆ 联赛学习: 样本23 | 胜平负65.2%/比分39.1%/大小球47.8% | 联赛权重1.026 | 调权:默认权重附近 | 联赛近30天命中率高于全局基线，放大联赛学习调权
  ◆ 欧赔相似盘: n=1 | 相似度0.78 | 赛果平局1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按主胜方向匹配0场，再按大球方向筛选0场；临场赔率轨迹门槛命中2场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中2场，但历史实际赛果更偏平局，建议降低主胜仓位并防范反向结果。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局0%/客胜100%；盘口相似案例5场；爆冷风险参考3场，高频风险包括历史同向反打、历史爆冷案例(1个)。
  ■ 赛果: 平局 0-0
  · MatchID: 1335558 | 记忆ID: la_liga|2026-10-18|瓦伦西亚|毕尔巴鄂竞技 | 更新时间: 2026-10-18 18:03:49

- [ligue_1|2026-10-18|里尔|布雷斯特] 2026-10-18 法甲 里尔 vs 布雷斯特 | MatchID: 1328548
  预测: 主胜 (63.0%) | 比分: 2-1 > 1-1 > 1-0 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 1.67/3.98/4.67->2.03/3.61/3.46
  ◦ 亚盘: 半球 1.73/2.09->半球 2.02/1.79
  ◦ 大小: 2.75 1.88/1.93->2.75 1.93/1.89
  ◦ 凯利: 0.94/0.94/0.94->0.95/0.95/0.95
  ▲ 风险: 高(90) 历史同向反打(12次); 双方近期状态波动较大，提升平局与冷门容错; 平局凯利偏低
  ◆ 冷门应对: 冷门指数90，禁止单选；优先剔除，保留时选3/0
  ◆ 联赛学习: 样本19 | 胜平负68.4%/比分31.6%/大小球52.6% | 联赛权重1.030 | 调权:默认权重附近 | 联赛近30天命中率高于全局基线，放大联赛学习调权
  ◆ RAG记忆: 历史复盘先按主胜方向匹配3场，对应高频比分为2-1/5-1/4-1；临场赔率轨迹门槛命中1场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中1场，历史更支持主胜，可顺当前主胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为主胜 5-1；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 平局 1-1
  · MatchID: 1328548 | 记忆ID: ligue_1|2026-10-18|里尔|布雷斯特 | 更新时间: 2026-10-18 18:03:30

- [ligue_1|2026-10-18|特鲁瓦|朗斯] 2026-10-18 法甲 特鲁瓦 vs 朗斯 | MatchID: 1328553
  预测: 客胜 (64.4%) | 比分: 1-2 > 0-2 > 0-1 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 4.03/3.86/1.78->3.95/3.78/1.84
  ◦ 亚盘: 半球 2.00/1.82->半球 1.99/1.83
  ◦ 大小: 3.00 1.91/1.89->2.75 1.81/2.00
  ◦ 凯利: 0.94/0.94/0.94->0.94/0.94/0.94
  ▲ 风险: 高(91) 历史同向反打(7次); 平局凯利偏低; 爆冷指数高(91)
  ◆ 冷门应对: 冷门指数91，禁止单选；优先剔除，保留时选0/1
  ◆ 联赛学习: 样本19 | 胜平负68.4%/比分31.6%/大小球52.6% | 联赛权重1.030 | 调权:默认权重附近 | 联赛近30天命中率高于全局基线，放大联赛学习调权
  ◆ RAG记忆: 历史复盘先按客胜方向匹配2场，对应高频比分为0-2/1-2/0-1；临场赔率轨迹门槛命中1场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中1场，历史更支持客胜，可顺当前客胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局0%/客胜100%；盘口相似案例5场，历史平均总进球约2.00，最相近盘口样本赛果为客胜 0-2；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(100%)。
  ■ 赛果: 客胜 1-3
  · MatchID: 1328553 | 记忆ID: ligue_1|2026-10-18|特鲁瓦|朗斯 | 更新时间: 2026-10-18 18:03:17

- [serie_a|2026-10-18|罗马|热那亚] 2026-10-18 意甲 罗马 vs 热那亚 | MatchID: 1328127
  预测: 主胜 (61.6%) | 比分: 2-0 > 2-1 > 1-1 | 大小球: 中性 2.5 (不下注)
  ◦ 欧赔: 1.32/5.10/8.50->1.54/4.01/6.14
  ◦ 亚盘: 球半 1.94/1.89->一球 1.94/1.88
  ◦ 大小: 3.00 2.00/1.87->2.50 1.92/1.86
  ◦ 凯利: 0.85/0.94/1.00->0.85/0.96/0.94
  ▲ 风险: 高(75) 历史同向反打(38次); 强让退盘; 爆冷指数高(75)
  ◆ 冷门应对: 冷门指数75，禁止单选；优先剔除，保留时选3/1
  ◆ 联赛学习: 样本22 | 胜平负36.4%/比分22.7%/大小球40.9% | 联赛权重0.953 | 调权:默认权重附近 | 联赛近30天命中率低于全局基线，收缩回默认权重
  ◆ RAG记忆: 历史复盘先按主胜方向匹配3场，对应高频比分为2-1/3-1/3-0；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为主胜 3-1；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(60%)。
  ■ 赛果: 主胜 2-0
  · MatchID: 1328127 | 记忆ID: serie_a|2026-10-18|罗马|热那亚 | 更新时间: 2026-10-18 18:03:05

- [la_liga|2026-10-18|皇家贝蒂斯|巴塞罗那] 2026-10-18 西甲 皇家贝蒂斯 vs 巴塞罗那 | MatchID: 1335550
  预测: 客胜 (44.0%) | 比分: 1-2 > 1-3 > 2-3 | 大小球: 中性 4 (证据不足)
  ◦ 欧赔: 5.98/5.21/1.41->5.71/5.43/1.42
  ◦ 亚盘: 一/球半 1.96/1.87->一/球半 2.00/1.82
  ◦ 大小: 3.75 1.87/1.90->4.00 1.84/1.94
  ◦ 凯利: 0.88/0.89/0.89->0.99/0.94/0.85
  ▲ 风险: 中(58) 历史同向反打(8次); 平局凯利偏低; 相似盘路平局率偏高
  ◆ 冷门应对: 冷门指数58，至少双选0/3
  ◆ 联赛学习: 样本23 | 胜平负65.2%/比分39.1%/大小球47.8% | 联赛权重1.026 | 调权:默认权重附近 | 联赛近30天命中率高于全局基线，放大联赛学习调权
  ◆ RAG记忆: 历史复盘先按客胜方向匹配1场，对应高频比分为1-2；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜50%/平局50%/客胜0%；盘口相似案例5场，历史平均总进球约4.00，最相近盘口样本赛果为客胜 1-2；爆冷风险参考3场，高频风险包括历史同向反打、历史爆冷案例(1个)。
  ■ 赛果: 客胜 2-5
  · MatchID: 1335550 | 记忆ID: la_liga|2026-10-18|皇家贝蒂斯|巴塞罗那 | 更新时间: 2026-10-18 18:02:38

- [premier_league|2026-10-18|纽卡斯尔联|阿斯顿维拉] 2026-10-18 英超 纽卡斯尔联 vs 阿斯顿维拉 | MatchID: 1331835
  预测: 主胜 (40.9%) | 比分: 2-1 > 1-1 > 1-2 | 大小球: 中性 3 (证据不足)
  ◦ 欧赔: 2.07/3.69/3.16->2.32/3.66/2.83
  ◦ 亚盘: 平/半 1.83/1.98->平/半 1.93/1.91
  ◦ 大小: 3.00 1.95/1.81->3.00 1.87/1.93
  ◦ 凯利: 0.83/0.93/0.93->0.90/0.84/0.90
  ▲ 风险: 高(96) 历史同向反打(24次); 纽卡斯尔联伤病严重(3人); 双方近期状态波动较大，提升平局与冷门容错
  ◆ 冷门应对: 冷门指数96，禁止单选；优先剔除，保留时选3/1
  ◆ 联赛学习: 样本20 | 胜平负50.0%/比分25.0%/大小球45.0% | 联赛权重0.984 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ RAG记忆: 历史复盘先按主胜方向匹配3场，对应高频比分为4-1/1-1/2-1；临场赔率轨迹门槛命中4场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中4场，但历史实际赛果更偏客胜，建议降低主胜仓位并防范反向结果。；RAG召回5场相似比赛，其中已完赛3场，结果分布为主胜67%/平局33%/客胜0%；盘口相似案例5场，历史平均总进球约1.00，最相近盘口样本赛果为主胜 4-0；爆冷风险参考3场，高频风险包括伤病风险、历史同向反打。
  ■ 赛果: 客胜 0-1
  · MatchID: 1331835 | 记忆ID: premier_league|2026-10-18|纽卡斯尔联|阿斯顿维拉 | 更新时间: 2026-10-18 18:02:26

- [bundesliga|2026-10-18|拜仁慕尼黑|莱比锡红牛] 2026-10-18 德甲 拜仁慕尼黑 vs 莱比锡红牛 | MatchID: 1336360
  预测: 主胜 (53.6%) | 比分: 2-1 > 3-1 > 2-2 | 大小球: 中性 4.75 (证据不足)
  ◦ 欧赔: 1.21/7.26/9.71->1.20/7.88/10.40
  ◦ 亚盘: 两球 1.80/1.95->两球 1.83/1.90
  ◦ 大小: 4.50 1.96/1.81->4.75 1.84/1.93
  ◦ 凯利: 0.94/0.94/0.94->0.95/0.95/0.95
  ▲ 风险: 低(30) 历史同向反打(18次); 双方近期状态波动较大，提升平局与冷门容错; 平局凯利偏低
  ◆ 联赛学习: 样本20 | 胜平负55.0%/比分15.0%/大小球50.0% | 联赛权重0.991 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为6-0；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局100%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为主胜 6-0；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 主胜 6-1
  · MatchID: 1336360 | 记忆ID: bundesliga|2026-10-18|拜仁慕尼黑|莱比锡红牛 | 更新时间: 2026-10-18 18:02:14

- [serie_a|2026-10-18|博洛尼亚|国际米兰] 2026-10-18 意甲 博洛尼亚 vs 国际米兰 | MatchID: 1328120
  预测: 客胜 (48.5%) | 比分: 0-2 > 1-2 > 1-1 | 大小球: 中性 3 (不下注)
  ◦ 欧赔: 5.00/4.07/1.60->5.57/4.19/1.56
  ◦ 亚盘: 半/一 2.02/1.78->一球 1.89/1.91
  ◦ 大小: 2.75 1.81/2.01->3.00 2.00/1.83
  ◦ 凯利: 0.90/0.92/0.87->0.99/0.94/0.84
  ▲ 风险: 高(93) 历史同向反打(18次); 三盘口背离，提升平局与冷门容错; 平局凯利偏低
  ◆ 冷门应对: 冷门指数93，禁止单选；优先剔除，保留时选0/1
  ◆ 联赛学习: 样本22 | 胜平负36.4%/比分22.7%/大小球40.9% | 联赛权重0.953 | 调权:默认权重附近 | 联赛近30天命中率低于全局基线，收缩回默认权重
  ◆ RAG记忆: 历史复盘先按客胜方向匹配0场；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局100%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为平局 1-1；爆冷风险参考3场，高频风险包括历史同向反打、实力差距中高(-15.8)。
  ■ 赛果: 客胜 1-3
  · MatchID: 1328120 | 记忆ID: serie_a|2026-10-18|博洛尼亚|国际米兰 | 更新时间: 2026-10-18 18:01:22

- [ligue_1|2026-10-17|斯特拉斯堡|巴黎圣日耳曼] 2026-10-17 法甲 斯特拉斯堡 vs 巴黎圣日耳曼 | MatchID: 1328552
  预测: 客胜 (61.4%) | 比分: 1-2 > 1-3 > 2-3 | 大小球: 中性 3.5 (证据不足)
  ◦ 欧赔: 6.58/5.22/1.38->6.40/5.28/1.40
  ◦ 亚盘: 一/球半 2.00/1.85->一/球半 2.04/1.83
  ◦ 大小: 3.50 1.85/1.93->3.50 1.84/1.95
  ◦ 凯利: 0.84/0.89/0.89->1.00/0.98/0.84
  ▲ 风险: 高(93) 历史同向反打(7次); 三盘口背离，提升平局与冷门容错; 爆冷指数高(93)
  ◆ 冷门应对: 冷门指数93，禁止单选；优先剔除，保留时选0/1
  ◆ 联赛学习: 样本19 | 胜平负68.4%/比分31.6%/大小球52.6% | 联赛权重1.030 | 调权:默认权重附近 | 联赛近30天命中率高于全局基线，放大联赛学习调权
  ◆ RAG记忆: 历史复盘先按客胜方向匹配1场，对应高频比分为0-2；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为客胜 0-2；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 客胜 1-3
  · MatchID: 1328552 | 记忆ID: ligue_1|2026-10-17|斯特拉斯堡|巴黎圣日耳曼 | 更新时间: 2026-10-18 18:00:58

- [la_liga|2026-10-17|比利亚雷亚尔|埃尔切] 2026-10-17 西甲 比利亚雷亚尔 vs 埃尔切 | MatchID: 1335559
  预测: 主胜 (65.5%) | 比分: 3-1 > 1-1 > 3-2 | 大小球: 中性 3.25 (证据不足)
  ◦ 欧赔: 1.44/4.67/6.04->1.44/4.95/6.23
  ◦ 亚盘: 一/球半 1.91/1.92->一/球半 1.95/1.89
  ◦ 大小: 3.25 1.96/1.85->3.25 1.91/1.92
  ◦ 凯利: 0.86/0.93/0.96->0.84/0.98/0.99
  ▲ 风险: 中(50) 历史同向反打(31次); 双方近期状态波动较大，提升平局与冷门容错; 相似盘路平局率偏高
  ◆ 冷门应对: 冷门指数50，至少双选3/1
  ◆ 联赛学习: 样本23 | 胜平负65.2%/比分39.1%/大小球47.8% | 联赛权重1.026 | 调权:默认权重附近 | 联赛近30天命中率高于全局基线，放大联赛学习调权
  ◆ RAG记忆: 历史复盘先按主胜方向匹配3场，对应高频比分为3-1/3-2/5-2；临场赔率轨迹门槛命中1场，操作建议为follow，临场建议: 胜平负赔率接近且大小球变化同向的历史样本命中1场，历史更支持主胜，可顺当前主胜方向轻中仓跟进。；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜50%/平局0%/客胜50%；盘口相似案例5场，最相近盘口样本赛果为主胜 3-2；爆冷风险参考3场，高频风险包括历史同向反打、实力差距大(-53.7)。
  ■ 赛果: 平局 0-0
  · MatchID: 1335559 | 记忆ID: la_liga|2026-10-17|比利亚雷亚尔|埃尔切 | 更新时间: 2026-10-18 18:00:46

- [premier_league|2026-10-17|曼城|伊普斯维奇] 2026-10-17 英超 曼城 vs 伊普斯维奇 | MatchID: 1331834
  预测: 主胜 (73.3%) | 比分: 2-1 > 1-1 > 1-0 | 大小球: 中性 3.5 (证据不足)
  ◦ 欧赔: 1.21/6.56/10.87->1.25/6.55/9.61
  ◦ 亚盘: 两球 1.95/1.88->球半 1.87/1.97
  ◦ 大小: 3.50 1.92/1.87->3.50 1.85/1.94
  ◦ 凯利: 0.86/0.98/1.00->0.84/1.02/1.14
  ▲ 风险: 中(65) 历史同向反打(24次); 爆冷指数中高(65); 实力差距大(+53.7)
  ◆ 冷门应对: 冷门指数65，至少双选3/1
  ◆ 联赛学习: 样本20 | 胜平负50.0%/比分25.0%/大小球45.0% | 联赛权重0.984 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ RAG记忆: 历史复盘先按主胜方向匹配2场，对应高频比分为1-0/3-0/1-1；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为主胜 3-0；爆冷风险参考3场，高频风险包括历史同向反打、实力差距中高(+18.9)。
  ■ 赛果: 主胜 3-2
  · MatchID: 1331834 | 记忆ID: premier_league|2026-10-17|曼城|伊普斯维奇 | 更新时间: 2026-10-18 13:49:49

- [premier_league|2026-10-17|布伦特福德|利物浦] 2026-10-17 英超 布伦特福德 vs 利物浦 | MatchID: 1331829
  预测: 客胜 (35.4%) | 比分: 1-2 > 2-1 > 2-2 | 大小球: 中性 3 (证据不足)
  ◦ 欧赔: 2.64/3.68/2.39->2.63/3.58/2.51
  ◦ 亚盘: 平手 1.97/1.85->平手 1.99/1.83
  ◦ 大小: 3.00 1.88/1.93->3.00 1.90/1.92
  ◦ 凯利: 0.88/0.90/0.89->0.93/0.86/0.87
  ▲ 风险: 高(95) 欧赔相似盘反向：历史更偏平局(100%, n=2); 历史同向反打(13次); 布伦特福德伤病严重(4人)
  ◆ 冷门应对: 必须防平局，当前客胜不可做强胆
  ◆ 联赛学习: 样本20 | 胜平负50.0%/比分25.0%/大小球45.0% | 联赛权重0.984 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ 欧赔相似盘: n=2 | 相似度0.76 | 赛果平局2 | 主导平局 | 防反向
  ◆ RAG记忆: 历史复盘先按客胜方向匹配1场，对应高频比分为0-1；临场赔率轨迹门槛命中5场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中5场，但历史实际赛果更偏平局，建议降低客胜仓位并防范反向结果。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜0%/平局100%/客胜0%；盘口相似案例5场，历史平均总进球约4.50，最相近盘口样本赛果为客胜 0-1；爆冷风险参考3场，高频风险包括伤病风险、历史同向反打。
  ■ 赛果: 客胜 1-2
  · MatchID: 1331829 | 记忆ID: premier_league|2026-10-17|布伦特福德|利物浦 | 更新时间: 2026-10-18 13:46:28

- [premier_league|2026-10-17|富勒姆|赫尔城] 2026-10-17 英超 富勒姆 vs 赫尔城 | MatchID: 1331832
  预测: 主胜 (55.2%) | 比分: 1-0 > 1-1 > 0-0 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 1.61/4.02/5.14->1.64/4.00/5.09
  ◦ 亚盘: 半/一 1.85/1.96->半/一 1.79/2.05
  ◦ 大小: 2.75 1.89/1.90->2.75 1.92/1.87
  ◦ 凯利: 0.81/0.92/1.13->0.82/0.93/1.08
  ▲ 风险: 中(56) 历史同向反打(24次); 爆冷指数中高(56); 实力差距中高(+15.8)
  ◆ 冷门应对: 冷门指数56，至少双选3/1
  ◆ 联赛学习: 样本20 | 胜平负50.0%/比分25.0%/大小球45.0% | 联赛权重0.984 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ 欧赔相似盘: n=1 | 相似度0.77 | 赛果平局1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为2-1/0-1/0-0；临场赔率轨迹门槛命中4场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中4场，但历史实际赛果更偏客胜，建议降低主胜仓位并防范反向结果。；RAG召回5场相似比赛，其中已完赛1场，结果分布为主胜100%/平局0%/客胜0%；盘口相似案例5场，最相近盘口样本赛果为平局 0-0；爆冷风险参考3场，高频风险包括历史同向反打、相似赔率反向结果偏多(60%)。
  ■ 赛果: 主胜 1-0
  · MatchID: 1331832 | 记忆ID: premier_league|2026-10-17|富勒姆|赫尔城 | 更新时间: 2026-10-18 13:43:11

- [bundesliga|2026-10-17|沙尔克04|美因茨] 2026-10-17 德甲 沙尔克04 vs 美因茨 | MatchID: 1336367
  预测: 客胜 (45.8%) | 比分: 1-2 > 1-1 > 1-3 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 2.81/3.56/2.28->2.90/3.50/2.33
  ◦ 亚盘: 平/半 1.85/1.98->平/半 2.12/1.78
  ◦ 大小: 3.00 1.98/1.81->2.75 1.88/1.94
  ◦ 凯利: 0.91/0.90/0.86->0.96/0.93/0.81
  ▲ 风险: 高(91) 历史同向反打(9次); 双方近期状态波动较大，提升平局与冷门容错; 平局凯利偏低
  ◆ 冷门应对: 冷门指数91，禁止单选；优先剔除，保留时选0/3
  ◆ 联赛学习: 样本20 | 胜平负55.0%/比分15.0%/大小球50.0% | 联赛权重0.991 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ RAG记忆: 历史复盘先按客胜方向匹配2场，对应高频比分为3-4/2-2/1-1；临场赔率轨迹门槛命中2场，操作建议为observe，临场建议: 历史盘口轨迹样本已命中，但支持方向仍不够集中，建议继续观察实时盘口变化。；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜50%/平局0%/客胜50%；盘口相似案例5场，历史平均总进球约3.00，最相近盘口样本赛果为客胜 3-4；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 客胜 0-1
  · MatchID: 1336367 | 记忆ID: bundesliga|2026-10-17|沙尔克04|美因茨 | 更新时间: 2026-10-18 13:29:57

- [bundesliga|2026-10-17|汉堡|斯图加特] 2026-10-17 德甲 汉堡 vs 斯图加特 | MatchID: 1336365
  预测: 客胜 (51.1%) | 比分: 1-2 > 1-1 > 2-2 | 大小球: 中性 3.5 (证据不足)
  ◦ 欧赔: 3.78/4.04/1.77->3.86/4.15/1.78
  ◦ 亚盘: 半/一 1.99/1.82->半/一 1.88/1.95
  ◦ 大小: 3.50 1.95/1.84->3.50 1.98/1.82
  ◦ 凯利: 0.92/0.96/0.84->1.01/0.99/0.80
  ▲ 风险: 高(91) 历史同向反打(9次); 爆冷指数高(91); 实力差距大(-47.1)
  ◆ 冷门应对: 冷门指数91，禁止单选；优先剔除，保留时选0/3
  ◆ 联赛学习: 样本20 | 胜平负55.0%/比分15.0%/大小球50.0% | 联赛权重0.991 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ 欧赔相似盘: n=1 | 相似度0.70 | 赛果主胜1 | 主导主胜 | 观察
  ◆ RAG记忆: 历史复盘先按客胜方向匹配4场，对应高频比分为0-2/0-1/1-2；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜0%/平局0%/客胜100%；盘口相似案例5场，最相近盘口样本赛果为客胜 0-2；爆冷风险参考3场，高频风险包括历史同向反打、实力差距大(-49.1)。
  ■ 赛果: 主胜 1-0
  · MatchID: 1336365 | 记忆ID: bundesliga|2026-10-17|汉堡|斯图加特 | 更新时间: 2026-10-18 13:26:58

- [bundesliga|2026-10-17|柏林联合|多特蒙德] 2026-10-17 德甲 柏林联合 vs 多特蒙德 | MatchID: 1336363
  预测: 客胜 (56.8%) | 比分: 1-2 > 0-3 > 1-3 | 大小球: 中性 3 (证据不足)
  ◦ 欧赔: 4.70/4.30/1.59->5.60/4.47/1.52
  ◦ 亚盘: 半/一 2.03/1.82->一球 2.01/1.84
  ◦ 大小: 3.25 1.95/1.83->3.00 1.80/2.01
  ◦ 凯利: 0.92/0.93/0.86->0.94/1.02/0.83
  ▲ 风险: 高(91) 历史同向反打(9次); 客队资金热度疑似受诱盘放大，已降权处理; 三盘口背离，提升平局与冷门容错
  ◆ 冷门应对: 冷门指数91，禁止单选；优先剔除，保留时选0/3
  ◆ 联赛学习: 样本20 | 胜平负55.0%/比分15.0%/大小球50.0% | 联赛权重0.991 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ RAG记忆: 历史复盘先按客胜方向匹配2场，对应高频比分为0-2/3-4；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为客胜 0-2；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 平局 0-0
  · MatchID: 1336363 | 记忆ID: bundesliga|2026-10-17|柏林联合|多特蒙德 | 更新时间: 2026-10-18 13:23:57

- [bundesliga|2026-10-17|云达不莱梅|帕德博恩] 2026-10-17 德甲 云达不莱梅 vs 帕德博恩 | MatchID: 1336366
  预测: 主胜 (43.4%) | 比分: 2-1 > 1-1 > 3-1 | 大小球: 中性 3.25 (证据不足)
  ◦ 欧赔: 1.76/3.92/4.03->1.72/4.12/4.22
  ◦ 亚盘: 半/一 1.98/1.83->半/一 1.91/1.93
  ◦ 大小: 3.25 1.95/1.82->3.25 1.95/1.80
  ◦ 凯利: 0.85/0.91/0.96->0.80/0.99/1.04
  ▲ 风险: 低(30) 历史同向反打(18次); 双方近期状态波动较大，提升平局与冷门容错; 爆冷指数中高(45)
  ◆ 冷门应对: 冷门指数45，至少双选3/1
  ◆ 联赛学习: 样本20 | 胜平负55.0%/比分15.0%/大小球50.0% | 联赛权重0.991 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ 欧赔相似盘: n=1 | 相似度0.76 | 赛果客胜1 | 主导客胜 | 观察
  ◆ RAG记忆: 历史复盘先按主胜方向匹配1场，对应高频比分为2-1；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为主胜 2-1；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 平局 2-2
  · MatchID: 1336366 | 记忆ID: bundesliga|2026-10-17|云达不莱梅|帕德博恩 | 更新时间: 2026-10-18 13:20:38

- [serie_a|2026-10-17|威尼斯|那不勒斯] 2026-10-17 意甲 威尼斯 vs 那不勒斯 | MatchID: 1328129
  预测: 客胜 (43.1%) | 比分: 1-2 > 0-2 > 0-1 | 大小球: 中性 3 (不下注)
  ◦ 欧赔: 4.60/3.91/1.67->4.37/3.92/1.73
  ◦ 亚盘: 半/一 1.93/1.89->半/一 1.87/1.96
  ◦ 大小: 2.75 1.89/1.92->3.00 2.03/1.78
  ◦ 凯利: 0.86/0.88/0.90->1.00/0.94/0.83
  ▲ 风险: 高(93) 历史同向反打(18次); 平局凯利偏低; 相似盘路平局率偏高
  ◆ 冷门应对: 冷门指数93，禁止单选；优先剔除，保留时选0/1
  ◆ 联赛学习: 样本22 | 胜平负36.4%/比分22.7%/大小球40.9% | 联赛权重0.953 | 调权:默认权重附近 | 联赛近30天命中率低于全局基线，收缩回默认权重
  ◆ 欧赔相似盘: n=2 | 相似度0.78 | 赛果平局1/主胜1 | 主导平局 | 观察
  ◆ RAG记忆: 历史复盘先按客胜方向匹配1场，对应高频比分为1-2；临场赔率轨迹门槛命中1场，操作建议为hedge，临场建议: 虽然盘口轨迹样本已命中1场，但历史实际赛果更偏平局，建议降低客胜仓位并防范反向结果。；RAG召回5场相似比赛；盘口相似案例5场，最相近盘口样本赛果为客胜 1-2；爆冷风险参考3场，高频风险包括历史同向反打、历史超级冷门。
  ■ 赛果: 主胜 1-0
  · MatchID: 1328129 | 记忆ID: serie_a|2026-10-17|威尼斯|那不勒斯 | 更新时间: 2026-10-18 13:04:19

- [premier_league|2026-10-17|埃弗顿|切尔西] 2026-10-17 英超 埃弗顿 vs 切尔西 | MatchID: 1331831
  预测: 客胜 (38.6%) | 比分: 1-2 > 2-1 > 1-1 | 大小球: 中性 2.75 (证据不足)
  ◦ 欧赔: 2.98/3.59/2.18->2.88/3.56/2.32
  ◦ 亚盘: 平/半 1.94/1.89->平/半 1.82/2.03
  ◦ 大小: 2.75 1.88/1.96->2.75 1.89/1.95
  ◦ 凯利: 0.92/0.89/0.86->0.96/0.88/0.84
  ▲ 风险: 高(91) 历史同向反打(13次); 平局凯利偏低; 爆冷指数高(91)
  ◆ 冷门应对: 冷门指数91，禁止单选；优先剔除，保留时选0/1
  ◆ 联赛学习: 样本20 | 胜平负50.0%/比分25.0%/大小球45.0% | 联赛权重0.984 | 调权:默认权重附近 | 联赛近30天命中率接近全局基线，维持轻度调权
  ◆ RAG记忆: 历史复盘先按客胜方向匹配1场，对应高频比分为1-2；临场赔率轨迹门槛命中5场，操作建议为observe，临场建议: 历史盘口轨迹样本已命中，但支持方向仍不够集中，建议继续观察实时盘口变化。；RAG召回5场相似比赛，其中已完赛2场，结果分布为主胜50%/平局50%/客胜0%；盘口相似案例5场，历史平均总进球约2.50，最相近盘口样本赛果为客胜 1-2；爆冷风险参考3场，高频风险包括伤病风险、历史同向反打。
  ■ 赛果: 客胜 0-2
  · MatchID: 1331831 | 记忆ID: premier_league|2026-10-17|埃弗顿|切尔西 | 更新时间: 2026-10-18 13:01:06
<!-- prediction-memory:end -->

### 滚动记忆复盘总结（最近 0 场已完赛）

> 当前滚动记忆区块中暂无可用于复盘的已完赛样本。

### 标准化复盘模板

> 用途：供后续按批次自动追加“已完赛样本复盘总结”。建议一轮一段，先汇总后逐场展开。占位符保持统一，便于脚本替换。

#### 总体复盘模板

```md
### 滚动记忆复盘总结（最近 {sample_count} 场已完赛）

> 基于滚动记忆区块中的 {sample_count} 场已完赛样本生成。当前结论：{overall_summary}

#### 总体复盘

- 已完赛 `{sample_count}` 场，胜平负命中 `{win_hits}/{sample_count}`，命中率 `{win_rate}`；核心结论：{win_summary}
- 比分命中 `{score_hits}/{sample_count}`，命中率 `{score_rate}`；核心结论：{score_summary}
- 大小球命中 `{ou_hits}/{ou_sample_count}`，命中率 `{ou_rate}`；核心结论：{ou_summary}
- 样本分布：{sample_distribution_summary}

#### 单场复盘

- `{match_1}`
  {match_1_review}
- `{match_2}`
  {match_2_review}
- `{match_3}`
  {match_3_review}

#### 优化方向

- 胜平负：{win_action}
- 比分：{score_action}
- 大小球：{ou_action}
- 风险提示：{risk_action}
```

#### 单场复盘模板

```md
- `{home_team} {actual_score} {away_team}`
  赛前预测为 `{prediction}`，Top 比分为 `{top_scores}`，大小球倾向为 `{ou_pick}`；最终赛果为 `{actual_result}`。复盘结论：{review_conclusion}。
```

#### 字段建议

- `{overall_summary}`：一句话概括当前样本的整体表现，例如“胜平负稳定，但比分与大小球仍偏保守”
- `{sample_distribution_summary}`：说明样本是否偏单侧，例如“样本全部为主胜，平局/客胜样本仍不足”
- `{review_conclusion}`：固定写法建议包含 3 段，分别是“命中点 / 失真点 / 后续修正方向”
- `{win_action}`、`{score_action}`、`{ou_action}`、`{risk_action}`：尽量写成可执行动作，便于后续直接转成模型或规则调整任务

#### 自动追加建议

- 先从滚动记忆区块提取已完赛样本，再按批次生成 1 段“总体复盘”
- 单场部分按“命中点 -> 偏差点 -> 修正建议”的顺序输出，避免只写结论不写原因
- 若样本少于 `3` 场，优先写观察结论，不要过度下长期规律判断
- 若样本分布严重单侧，应单独提示“样本结构偏斜”，避免阶段性高命中率误导

### 技术栈总结

| 类别     | 技术                       | 用途   |
| ------ | ------------------------ | ---- |
| 编程语言   | Python 3.8+              | 核心脚本 |
| 浏览器自动化 | browser-use / playwright | 数据采集 |
| 数据处理   | pandas / numpy           | 数据分析 |
| 概率模型   | Poisson / Dixon-Coles    | 进球预测 |
| 文档格式   | Markdown                 | 报告输出 |

***

*预测记录更新时间: 2026-10-29 02:49:18*
*Agent系统学习时间: 2026-04-24*\
*知识库版本: 第七版增强*
