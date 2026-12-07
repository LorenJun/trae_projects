---
title: 仓库变更日志
owner: trae_projects
version: v1
last_updated: 2026-11-11
---

# CHANGELOG

本文记录当前仓库最近一轮与 `europe_leagues` 澳客赔率链、正式预测链、访问策略和文档口径同步相关的重要变更。

范围：
- 代码：`/Users/bytedance/trae_projects/europe_leagues`
- 技能：`/Users/bytedance/trae_projects/.trae/skills`
- 文档：仓库根与 `europe_leagues/` 下相关 `md`

---

## 2026-11-11 SQLite machine SoT 正式切换

- 按当前代码整体重构 `europe_leagues/docs/ARCHITECTURE.md`，统一入口、正式单场
  时序、多级发布门、SQLite schema v5 状态机、事务/outbox、证据隔离、赛果闭环、
  nightly/prematch/14 场调度及故障语义；清除 teams Markdown 仍为事实源的旧口径。
- 新增 SQLite schema v5 存储层与 `SotPersistenceFacade`，统一记录原始采集、
  三盘质量、冻结预测、赛果、审计事件和 outbox；在线采集、阻断预测、正式预测及
  赛果写入均已接线。
- 完成历史迁移、候选重建、硬门核验、正式切换、自动回滚与重新切换演练。
  当前状态为 `sqlite_primary`、`machine_sot=true`，正式库为
  `.okooo-scraper/runtime/prediction_sot.sqlite3`。
- 最终核验：`quick_check=ok`、外键错误 0、1438/1438 来源记录、
  674/674 归档键、非赛果字段差异 0、赛果冲突 0、非冻结预测 0；
  670 项差异均为经核验赛果补全。
- 286 项历史质量缺口继续显式隔离（问题记录数，不是比赛数）；保留原始证据，
  禁止进入训练、回放、RAG 调权、正式准确率和预测结论。只有补齐可独立核验的
  真实来源证据并重过全部质量门及切换硬门后，才允许解除单项隔离。
- 修复 facade 在无状态临时目录中提前创建 runtime 路径的问题。最终全量回归
  2250 项通过、0 失败、0 错误、1 跳过，用时 699.649 秒。
- JSON/Markdown 调整为证据、兼容写回与回滚导出；正式主读由 SQLite 归档视图提供。
  迁移详情见
  [`prediction_database_sot_migration_execution_20261111.md`](../prediction_database_sot_migration_execution_20261111.md)。

---

## 2026-11-06 单场身份与临场出卡兼容修复

- 新赛事身份登记后按真实完成时点复读，后续消费沿用 `checked_at`；
  历史查询和开球后的登记继续阻断。采集失败向调度器保留真实原因。
- 两个自动预测wrapper默认固定已验证的 `iphone_13_17_6` 配置。
- FotMob意甲赛程接受已核实的同站、联赛55、同赛季 `serie-a` → `serie`
  规范化，分别留存请求与最终URL；原文身份、HTTP、时间和散列继续核验。
- 只追加兼容依赖版本和既有自动候选交付授权；模型参数、训练截止、
  旧冻结原文不变，五联赛交付健康检查恢复 `READY`。
- nightly补跑四场，意甲独立重新抓取并补发，合计五场卡及五张截图获飞书接口接受。
  最终回归及临场窗口见 [修复报告](../single_match_identity_repair_20261106.md)。

## 2026-10-18 定时预测与当前文档同步

- 核验本机nightly/prematch实际plist、wrapper、共享venv和正式CLI转发链；当前队力修复已在正式代码。
- nightly全局按开球时间执行后分联赛发送；每次执行/重试前复查未开赛，显式local-chrome。
- 拒绝空/非法预测data；nightly脚本保留失败退出码；忽略运行锁文件。
- 同步入口/架构/流程/模型/技能说明，撤销旧247场回放作为当前严格基线的引用。
- 新增调度回归并运行全量unittest。配置、证据和验收结果见
  [调度现状](../europe_leagues/docs/SCHEDULER_CURRENT.md)。
- 独立xG/xGA与融合候选仍限影子验证；本次不宣称实战准确率提升。

## 2026-08-04

### 0. 西甲 draw 规则收敛为 suppression-only（`europe_leagues/domain/inference.py` / `europe_leagues/domain/postprocess.py`）

西甲近一轮 draw 规则实验完成收敛：

- `source compensation` 已从正式链路移除，不再作为当前 live rewrite 规则保留；
- 保留的是更保守的 `false-draw suppression`，用于压缩已识别的坏平局簇；
- `ultra-near promotion` 在 replay 与文档同步评估后已回退，不再作为当前正式方案对外描述；
- 其他联赛本轮无新增正式策略变更。

### 1. 文档与联赛说明口径同步

同步更新了项目内当前状态说明：
- `europe_leagues/README.md`
- `europe_leagues/README_使用指南.md`
- `europe_leagues/docs/INDEX.md`
- `europe_leagues/docs/league_model_profiles_guide.md`
- `docs/architecture/europe_leagues_architecture.md`
- `europe_leagues/runtime/five_leagues_shared_optimization_notes_2026-08-03.md`
- `europe_leagues/runtime/recent_five_leagues_review_2026-05-11.md`
- `europe_leagues/runtime/recent_five_leagues_review_2026-05-13.md`
- `europe_leagues/runtime/recent_five_leagues_review_2026-05-14.md`
- `europe_leagues/runtime/recent_five_leagues_review_2026-05-15.md`
- `europe_leagues/runtime/season_reviews/2025-26_five_leagues_master_review.md`
- `europe_leagues/runtime/ligue1_model_adaptation_summary_2026-08-03.md`
- `europe_leagues/la_liga/teams_2025-26.md`

原则：权威文档直接写当前状态；历史/运行档案保留时间上下文，只补充“截至当前”的状态说明，避免旧结论被误读为当前 live 规则。

---

## 2026-06-29

### 0. 世界杯淘汰赛参考上下文进入正式预测链（`enhanced_prediction_workflow.py`）

按淘汰赛口径补齐世界杯预测主链：预测仍只针对 **90 分钟常规时间**；常规时间胜者晋级，90 分钟打平进入 30 分钟加时（上下半场各 15 分钟），加时仍平进入点球大战；无客场进球规则，单场定生死。该信息不再只用于网页展示，而是在 `InferencePipelineService.run(...)` 之前写入 `analysis_context`。

- 新增 `world_cup_reference` 上下文块：包含淘汰赛晋级路线、90 分钟平局进入加时/点球窗口、小组赛常规阵容/首发参考、阵容身价/位置结构/伤停、小组赛近期表现、战术节奏与单场淘汰战意。
- 小组赛表现量化为正式输入：从 `world_cup/teams_2026.md` 解析小组赛战绩并生成 `home_form` / `away_form`；淘汰赛自动设置 `home_motivation=90.0`、`away_motivation=90.0`、`single_elimination=True`、`draw_after_90_goes_extra_time=True`。
- 预测结果暴露审计字段：`world_cup_reference_context`、`analysis_context.world_cup_reference`、`realtime.context_applied.world_cup_reference`，供 RAG、写回、定时器和网页复用。

### 1. 世界杯每日预测网页新增参考预测分析（`scripts/build_world_cup_daily_html.py`）

- 日期进入淘汰赛阶段后页面标题与顶部横幅自动切换为「世界杯淘汰赛」口径，并提示 90 分钟/加时/点球规则。
- 每场卡片新增「参考预测分析」模块，固定展示：人员配置、小组赛状态、战术倾向、常规时间比分预测、爆冷/对冲比分及理由。
- 该模块消费正式 `predict-match` 输出与已注入上下文，不再允许脱离正式主链手写展示层结论。

### 2. 文档与数据口径同步

- `AGENT.md` / `agent.md` / `README.md` / `CLAUDE.md` / `MEMORY.md` / `europe_leagues/README.md` / `europe_leagues/docs/PRD_足球预测系统_2026.md` / `europe_leagues/docs/INDEX.md` 同步补充 `world_cup_reference` 正式流程说明。
- `world_cup/teams_2026.md` 在赛事说明中补齐淘汰赛晋级路线与正式预测上下文口径。

关联文件：
- `europe_leagues/enhanced_prediction_workflow.py`、`europe_leagues/domain/postprocess.py`
- `europe_leagues/scripts/build_world_cup_daily_html.py`、`europe_leagues/scripts/world_cup_prediction_timer.py`
- `europe_leagues/world_cup/teams_2026.md`
- `AGENT.md`、`agent.md`、`README.md`、`CLAUDE.md`、`MEMORY.md`、`europe_leagues/README.md`

---

## 2026-06-23

### 0. λ 校准联合拟合大小球盘口线（治本：缓解比分系统性偏小，`domain/inference.py`）

归因诊断（`diag_score_attribution.py`）证实比分低估主因在 **λ 质量（H1，占 67%）**：`calibrate_lambdas_from_market` 的网格 `cost = cost_prob(权重1.0) + cost_base(0.08) + cost_total(0.04)`，`cost_prob` 远大于 `cost_total`，为拟合均势 1X2 的高平局形态会系统性压低总进球（2022 世界杯 λ 总进球偏差 −0.096、低估 30/64）。

- 新增可调常量 `LAMBDA_OU_ANCHOR_COST = 0.10`，在 `cost` 中加入 `cost_anchor = LAMBDA_OU_ANCHOR_COST * (total_goals - anchor_total) ** 2`，其中 `anchor_total` 为**大小球盘口终盘线 + 去水概率反解的市场隐含总进球**（`_implied_total_from_ou_line`）。让 λ 总量同时贴合 1X2 与市场对总进球的定价。
- `calibrate_lambdas_from_market` 新增 `market_total_anchor` 参数（仅在 0.8~6.0 合理量级生效），网格上下界随锢点适度放宽避免被边界截断；`run` 内从 `extract_over_under_market_signal` 取终盘线与 over/under 概率计算锢点后传入。
- **不影响融合层 1X2**：calibrated λ 只走「显示比分 + 大小球」链路，1X2 由独立 `market_alpha` 凸组合对齐，结构上零回归。诊断写入 `realtime.context_applied.lambda_calibration.market_total_anchor`。

> 权重选型：0.15 vs 0.10 在 2022 64 场对比中，0.10 用「少修复一点点低估」换回一场大小球与更小副作用，更均衡，故定为 **0.10**。

### 1. 修复两个失效子模型（`ml_prediction_models.py`）

模型审查发现两个「死模型」——名义参与融合但输出与输入无关：

- **BayesianModel**：`update_with_evidence` 早期实现的后验只由固定先验×固定权重算出，**完全忽略传入的 home/away/draw 证据**，任何对阵都输出同一组常数。改为 `posterior = (1-conf)·prior + conf·evidence` 凸组合，证据归一化后真正驱动后验，证据置信度由三个权重均值夹紧到 `[0,1]`。
- **RandomForestModel**：`self.trees` 从不参与预测，`predict` 只调一次单规则桩并返回**离散硬编码概率桶**（0.7/0.2/0.1 等），实力差 9 与 11 之间概率跳变。改为对实力差与状态差连续打分，经 sigmoid + 均势平局先验映射为连续概率。
- 顺手删除 `MultiModelFusion.predict` 中 `dc = self.models['dixon_coles']` 的重复赋值。

### 2. 回测验证（2022 样本外 + 2026 同口径重放）

- **2022 世界杯 64 场样本外 A/B**（`backtest_overall.py`，HEAD 基线 vs 当前代码 via git stash）：1X2 命中 54.7%→56.2%（+1.5%），比分 top1 9.4%→10.9%（+1.5%），总进球偏差 −0.096→−0.05（低估缓解约 48%），均势场子集（9 场） 1X2 与比分 top1 各 +11.1%，1X2 零回归。
- **2026 世界杯 35 场同口径重放**（`reanalyze_matches.py --league world_cup`，`persist=False`，44 场中 9 场缺历史快照跳过）：1X2 持平 57.14%（0 改善 0 回归），比分 top3 31.43%→34.29%（+2.86%），「1-0 顶 top1」从 3 次降到 1 次（比分偏小肉眼缓解）。

### 3. 世界杯小组积分榜随复盘自动重算（`domain/world_cup_standings.py`）

`teams_2026.md` 此前只有「小组信息」分组名单与赛程比分，没有积分榜。新增独立「小组积分榜」章节，并接入结果闭环让其随赛果自动刷新，不再手工维护：

- 新增 `domain/world_cup_standings.py`：从 SoT 解析 12 组名单 + 已回填比分，按 FIFA 规则（胜 3 / 平 1 / 负 0）统计，排序按 积分 → 净胜球 → 进球数，幂等就地替换「小组积分榜」章节（首次无章节则插在「赛程信息」前）。
- `app/cli.py` 的 `sync-pending-results-review` 在复盘总结后调用 `update_world_cup_standings`，回填后自动重算写回，并在 JSON/文本输出附 `world_cup_standings` 摘要。
- 同步更新 `.trae/skills/sync-pending-results-review/SKILL.md`「结果闭环后应看到什么」。

关联文件：
- `europe_leagues/ml_prediction_models.py`、`europe_leagues/domain/inference.py`
- `europe_leagues/domain/world_cup_standings.py`、`europe_leagues/app/cli.py`、`europe_leagues/world_cup/teams_2026.md`
- `europe_leagues/backtest_overall.py`、`europe_leagues/backtest_score_ab.py`、`europe_leagues/diag_score_attribution.py`
- `docs/architecture/europe_leagues_architecture.md` 3.4.2 节

---

## 2026-06-22

### 0. 中立场地子模型场地中立化（世界杯非东道主，零联赛回归）

世界杯合办赛事非东道主对阵在中立场地进行，`resolve_home_advantage('world_cup', 非东道主)` 返回 `1.0`。此前多个子模型仍硬编码主场偏置，系统性低估平局。新增**仅在中立场地（`home_advantage<=1.0`）生效**的子模型中立化（联赛 1.12 / 友谊赛 1.03 / 东道主 1.08 均不触发）：

- `ml_prediction_models.py`：Elo/Glicko 评级 `predict_match` 新增 `home_advantage` 覆盖参数，中立场地传 `0.0` 取消主场评级加分；LR `predict` 中立场地不计 `home_advantage` 项；xG `predict_from_xg` 中立场地不施加 ×1.1/×0.9；Bayesian `update_with_evidence` 中立场地主客先验对称化。
- `MultiModelFusion.predict` 派生 `venue_neutral = home_advantage is not None and float(home_advantage) <= 1.0 + 1e-9` 并透传到各子模型。

### 1. 平局接近触发（`domain/inference.py` 的 `_apply_draw_proximity_promotion`）

在最终 argmax 之后、置信度校准之前调用，与既有 `_apply_draw_confirmation_guard` 相互独立。当平局排第 2 且与最高差 `<= gap_threshold`（默认 0.05）、且市场欧赔隐含平局 `>= market_draw_floor`（默认 0.27）时，把平局提为 top-1（只改选边、不改概率），诊断写入 `realtime.context_applied.draw_proximity_promotion`。仅中立场地（`home_advantage<=1.0`）生效，否则早退 `venue_not_neutral`。

### 2. 虚热诱下回撤力度参数化（`apply_market_sentiment_adjustment`）

把虚热诱下回撤强度从硬编码抽成可调实例属性 `sentiment_retreat_coef` / `sentiment_retreat_cap` / `sentiment_retreat_draw_share`，默认值与原硬编码一致（0.10 / 0.07 / 0.6），零回归，留作未来大样本再调。回撤量 `take = min(cap, strength * coef)`，按 `draw_share` 比例分给平局、其余给冷门。

> 方案 B 试验（调高回撤力度 coef0.25/cap0.16/ds0.75）：2026 已完赛 13 场命中率提升到 76.9%，但回归 2022 64 场样本净 -1（误改 2 个原本正确的主胜）。结论：**不采用 B2，保留默认零回归**，参数已留好待样本更大时再调。

### 3. 回测验证与 2026 6-23 四场预测

- 2022 世界杯 64 场样本外回测（`backtest_wc2022.py`，桩掉 review_learning/RAG、stakes 中性、`OKOOO_REFRESH_LIVE=0`/`ENABLE_TEAM_CONTEXT=0`/`persist=False`）：1X2 命中 50.0%→53.1%，平局召回 6.7%→20.0%，无原本正确预测被改错。
- 2026 已完赛 13 场 A/B（ON/OFF/OLD）：三者持平 69.2%，平局接近触发未误触发（强弱分明的小组赛平局 gap 远超触发窗口，符合「不硬塞平局」设计）；比利时 0-0 经诊断为市场情绪确有捕获（strength 0.32 / 回撤 0.032），但 gap 0.058>0.05 且市场隐含平局 20%<27% 双重门槛挡住。
- 用官方 CLI（`predict-match`，真实多公司盘口）重跑世界杯 6-23 四场预测并按 SoT 写回 `MEMORY.md` / RAG / `world_cup/teams_2026.md`：阿根廷vs奥地利（主胜 52.1%）、法国vs伊拉克（主胜 66.6%）、挪威vs塞内加尔（主胜 44.0%）、约旦vs阿尔及利亚（客胜 49.2%）。

关联文件：
- `europe_leagues/ml_prediction_models.py`、`europe_leagues/domain/inference.py`
- `europe_leagues/backtest_wc2022.py`
- `MEMORY.md`、`europe_leagues/world_cup/teams_2026.md`
- `docs/architecture/europe_leagues_architecture.md` 3.4.1 节

---

## 2026-06-18


### 0. 比分方向改由亚值让球口诀驱动 + OU 6 规则定大小球（`domain/score_projection.py`）

此前比分方向 `direction_of` 取模型 1X2 概率最高方向。按用户要求改为：**亚值让球口诀(verdict_dir)定比分方向，OU 操盘 6 规则定大球/小球**，再在交集内按方向概率选比分。

- 新增 `_VERDICT_DIR_INTENT` 映射：印证类（`block_up_home_genuine`/`lure_dog_no_point`/`block_down_dog_hard`）→ `fav`（让球方获胜方向）；诱导类（`lure_up_home_fade`/`lure_up_hot_death`/`protect_dog_genuine`）→ `fade`（强侧不赢）。
- 新增 `_direction_handicap`：优先 `tri_axis_consistency.direction_handicap`，回退 `realtime.context_applied.market_operation_pattern.direction_handicap_matrix`。
- `direction_of`：口诀触发时——印证类取强侧获胜；诱导类在 平局/弱侧 中取模型概率更高者（用户选「平局+弱侧都放行」）。`allowed_outcomes`：印证类仅放行强侧获胜，诱导类放行 平局+弱侧（爆冷中/高时再全放行）。
- **未触发口诀时回退模型 1X2**（用户选择），保留原有平局达标/平局方向扩张/爆冷放行逻辑。
- `project_scores_for_side` 尾部 top3 补足改为仅在 `allowed_outcomes` 内取，不再无视方向从全 1X2 拉取，避免泄漏越界比分。
- OU 侧维持既有 `_build` 大小球同侧硬约束（6 规则经 `over_under` 概率体现）；候选不足 3 个时尾部允许放宽 OU 凑满 top3（既有契约）。

新增 `test_score_projection_direction.py`（8 例）覆盖印证/诱导/无口诀回退/OU 约束/来源回退。全量 456 测试通过。

### 1. 让球方向 6 口诀常开偏置：冷启动也能驱动胜平负概率（`domain/inference.py`）

此前 `apply_market_operation_adjustment` 只消费第二层历史学习权重（`operation_weight_learner`），而世界杯样本量 < `MIN_SAMPLES=80` → 各信号 `reliability=0` → 让球方向矩阵 6 口诀（`direction_handicap_matrix.verdict_dir`）只作为标签透传，**从不改胜平负概率**。

按「始终叠加」改造，新增常开矩阵偏置路（不依赖历史样本量）：
- 新增类常量 `_DIRECTION_MATRIX_BIAS`：6 口诀 → 强侧视角有符号偏置（`block_up_home_genuine`+0.16 / `lure_up_home_fade`−0.22 / `lure_up_hot_death`−0.26 / `protect_dog_genuine`−0.20 / `lure_dog_no_point`+0.16 / `block_down_dog_hard`+0.14），幅度沿用 classifier 内各口诀软分量级；
- 新增 `_direction_matrix_bias` classmethod 从 `pattern_diag` 取出口诀偏置；
- 重写 `apply_market_operation_adjustment`：`delta_learned`（历史权重路，样本足才非 0）+ `delta_matrix`（口诀路，常开，`±0.04` 封顶 = bias×0.18）两路同向求和，合成 `delta` 再 `±0.06` 封顶；正=印证强侧（从平局让给强侧），负=诱导（从强侧回撤，60% 给平局、40% 给冷门）。两路皆 0 时早退 `no_signal_label_only`（原 `no_reliable_signal_label_only`，因含义已扩为「学习权重与口诀均无信号」）。

OU 操盘 6 规则本就经 `pace_shift → target_total → λ`（`inference.py`）驱动比分与大小球概率，无需改动；本次只补齐让球 6 口诀对胜平负概率的缺失链路。新增 2 个冷启动单测（`weights={}` 下 `lure_up_hot_death` 压低强侧、`block_up_home_genuine` 抬升强侧）。全量 448 测试通过。

### 1. 比分口径单一数据源：网页 / MEMORY / teams_2026.md 统一（`domain/score_projection.py`）

此前网页卡片用 `_scores_for_side` 按「方向 + 大小球」从泊松网格重算比分，而 MEMORY.md 与 teams_2026.md 的 `比分:` 直接取模型原始 `top_scores`，导致同一场比赛三处比分对不上（如加拿大 vs 卡塔尔：网页 3-0/2-1/3-1，记忆 1-1/2-0/2-1）。

将重算逻辑（`direction_of` / `allowed_outcomes` / `project_scores_for_side`）抽到新模块 `domain/score_projection.py` 作为唯一数据源：
- 网页 `scripts/build_world_cup_daily_html.py` 删除本地重复实现，改为 import；
- 写回侧 `domain/persistence.py`（MEMORY 条目 `score_summary` + 持久化 payload `predicted_scores`）与 `domain/writeback.py`（teams_2026.md `format_score_ou_note`）均改用 `project_scores_for_side`，模型原始 `top_scores` 作为兜底。

至此三处比分完全一致，复盘/护栏修正也能体现在网页与记忆中。446 测试通过。

> 补充：方向判定为「平局」且大小球判「大球」时，平局比分（对角线 0-0/1-1…）与「大球同侧（总进球>盘线）」硬约束求交集会塌缩到 2-2/3-3/4-4 等大比分。`allowed_outcomes` 增加：方向为平局时额外并入胜平负**第二高方向**的比分（如第二高为主胜则补 2-1/3-0/3-1），避免失真。

### 2. 大小球低线均势偏小修正（`ou_low_line_balanced_under_nudge`）

复盘 24 场已完赛世界杯小组赛大小球（命中 11/24=45.8%，押大押小各约 46%，接近抛硬币）。结构化水位特征显示：

- 降盘 + over 侧低水（暗钱买大）→ 实际走大 4/4=100%（引擎既有 `ou_line_down_low_water_over_trap` 已正确捕捉）；
- 关键盲点：低盘线（≤2.5，小组赛常见）+ 中性水位（大小赔率差 < 0.04，庄家无倾向）+ 盘口未升、无暗钱买大信号 → 实际几乎一边倒走小（3/3），但模型仅命中 1/3。

`domain/postprocess.py` 的 `extract_over_under_market_signal` 新增与既有 `balanced_high_line_over_nudge`（高线均势诱大）对称的规则：`goal_pressure == balanced` 且终盘线 ≤2.5、`|bias_final| ≤ 0.02`、未升盘、无任何 over 暗钱/背离/诱多加成时，给一个小幅负 `pace_shift`（−0.008 ～ −0.016）把比分往小格局收，追加信号 `ou_low_line_balanced_under_nudge`。回测在 24 场上触发 1 场（巴西vs摩洛哥），方向正确，零误报。

### 3. 澳客阵容（首发身价 + 缺阵）永久接入预测链并驱动 λ（`form.php` → 身价/缺阵 → 主客 λ）

把澳客「阵容」标签（`https://m.okooo.com/match/form.php?MatchID=<id>`）正式接入快照采集与正式预测链，用首发身价对比与缺阵损失微调主客进攻强度 λ，让实力差/临场减员能体现到胜平负、比分与大小球概率上。

- 采集（`okooo_save_snapshot.py`）：`local-chrome` 点开「阵容」标签 → 8× `scrollBy` 触发懒加载 → 回滚顶部解析 `document.body.innerText`，抽出首发身价/总身价/缺阵人数与身价损失/首发名单（统一归一到「万」）。修复 `_extract_all_markets_with_fallback`（`main()` 实际入口）重建 bundle 时丢掉 `lineup` 的问题，在校验返回与正常返回两路都带上 `lineup`，payload 新增 `阵容` 键。
- 传输（`okooo_live_snapshot.py`）：`extract_current_odds` 把快照 `阵容` 归一到 `current_odds["阵容"]`（`found` → `available`），随 `match.odds_data` 流入正式预测链。
- 调 λ（`domain/intelligence.py`）：新增 `_derive_lineup_edge`——首发身价对数比 `log(hv/av)*0.05`（封顶 ±0.06）得 `value_edge`，缺阵按「对方缺阵助我」计 `人数×0.006 + 身价损失/max身价×0.20`（封顶 ±0.05）得 `injury_edge`，合成主客 `home_adv/away_adv` 增量并入 `quant_adjustment`，最终 `home/away_lambda_scale = clip(1.0 + adv×0.6, 0.90~1.10)`；`quant_adjustment.lineup_edge` 落诊断字段，并把「首发身价/缺阵」摘要追加为研判 signal。
- 验证：捷克 vs 南非（`MatchID=1315854`）首发身价 8938万 vs 1345万（~6.6x）、南非缺阵 2 人 → `home_lambda_scale=1.0454 / away_lambda_scale=0.9546`（主胜 49.6%→45.6% 后随其他链路收敛，记忆条目追加风险行）。

新增 `test_lineup_lambda_adjustment.py`（12 例）覆盖传输（含未找到/缺字段跳过）与 λ-edge（等身价无偏置/强弱单调+封顶/缺阵助对手+封顶/不可用安全/真实捷克南非）。全量 470 测试通过（skipped=1）。

关联文件：
- `europe_leagues/okooo_save_snapshot.py`、`europe_leagues/okooo_live_snapshot.py`
- `europe_leagues/domain/intelligence.py`、`europe_leagues/test_lineup_lambda_adjustment.py`

---

## 2026-06-17

### 1. 让球方向操盘手法矩阵（升降盘 × 水位 × 欧赔方向）

`domain/inference.py` 的 `classify_market_operation_pattern` 新增「亚盘升降盘 × 让球方水位档位 × 欧赔方向」方向手法矩阵，6 条规则映射阻上/诱上/防客/诱客/阻下，输出 `direction_handicap_matrix`。世界杯无伤病数据，用欧赔热门方升/降代理「有无利空」。水位字段存小数赔率全值，判档前转港水（`赔率-1`）。矩阵只产软性 deception/corroboration 分 + 方向标签，不单独加权改概率。

口诀标签经 `compute_tri_axis_consistency` 透传到 `tri_axis_consistency.direction_handicap`，由 `_compose_tri_axis_verdict` 以「让球口诀[…]」并入研判文本，并在世界杯日报网页「临场资金」研判行展示。

### 2. 临场压盘诱多识别（`ou_line_down_low_water_trap`）

`domain/postprocess.py` 的 `extract_over_under_market_signal` 新增：赛前格局被压（降盘）但 over 侧静态处中低水位时，判「压盘诱小、暗里防大」，给 over 侧 `pace_shift` 加成（上限 0.10，按水位档位缩放），把比分推向大格局，追加信号 `ou_line_down_low_water_over_trap`。与盘水背离加成互斥。

### 3. 定时器完赛自动回填 + 刷新

`scripts/world_cup_prediction_timer.py` 新增 `auto_sync_results()`，`run_cycle` 每轮对「已开赛未回填」的比赛调用正式结果闭环 `auto-sync-results`，回填成功后把对应日期并入刷新集合，自动把终场比分 + 最新大小球/欧赔/亚盘水位刷上网页。

### 4. 世界杯日报比分/总进球渲染口径收口

`scripts/build_world_cup_daily_html.py`：
- `_scores_for_side`：方向硬约束（绝不出反向爆冷比分）+ 大小球同侧 + 爆冷/平局放行（`_allowed_outcomes`）+ 候选集内条件归一化；不足 3 个时按胜平负第二高方向补足，仍空才回退到概率最高一侧。
- `_total_goals_row`：「最可能总进球」只列与大小球判定同侧的总进球档并重新归一化，消除「3 球众数 vs 小球累积」的展示口径矛盾。

### 5. 澳客队名别名补齐

`okooo_team_aliases.json` 的 `world_cup` / `世界杯` 区块补「刚果民主共和国」（民主刚果/刚果(金)/刚果金/DR刚果…）与「乌兹别克斯坦」别名，修复长队名前缀截断导致赛事匹配失败、抓不到真实盘口（`missing_real_market_line`）的问题。

关联文件：
- `europe_leagues/domain/inference.py`、`europe_leagues/domain/postprocess.py`
- `europe_leagues/scripts/world_cup_prediction_timer.py`、`europe_leagues/scripts/build_world_cup_daily_html.py`
- `europe_leagues/okooo_team_aliases.json`、`europe_leagues/test_review_learning_adjustment.py`
- `docs/architecture/europe_leagues_architecture.md` 3.7 节
- `.trae/skills/world-cup-daily-predictions-page/SKILL.md`、`.trae/skills/world-cup-prediction-timer/SKILL.md`

---

## 2026-06-06

### 1. 正式 URL 构造收口到纯数字 external_match_id

本轮补齐了澳客移动端 URL 的统一构造入口，避免内部比赛键被误拼进 `MatchID`。

当前固定口径：
- 正式主动访问的移动端 URL 统一走 `runtime.match_ids.build_okooo_match_url()`
- 仅允许纯数字 `external_match_id`
- `internal_match_id / teams_match_id` 仅保留给项目内部定位、归档和写回，不再允许直接访问澳客页面

当前正式页面形态：
- 欧赔：`https://m.okooo.com/match/odds.php?MatchID=<external_match_id>`
- 亚值：`https://m.okooo.com/match/handicap.php?MatchID=<external_match_id>`
- 历史：`https://m.okooo.com/match/history.php?MatchID=<external_match_id>`
- `overunder.php` / `daxiao.php` 只保留为大小球 fallback

关联文件：
- `europe_leagues/runtime/match_ids.py`
- `europe_leagues/okooo_save_snapshot.py`
- `europe_leagues/runtime/result_sync.py`
- `europe_leagues/okooo_playwright_helper.py`

### 2. 澳客验证页识别扩展

本轮把澳客风控识别从“只看文字阻断页”扩展到“同时识别图形验证页”。

新增识别范围：
- `请进行验证`
- `滑动到最右边`
- `拖动滑块`
- `请按住滑块`
- `验证码`
- `canvas / verify iframe / 大图验证` 等 DOM 特征

并修正导航行为：
- `navigate()` 命中疑似验证页后会刷新一次
- 刷新后仍是验证页则直接返回失败，不再误当作成功页面继续解析

关联文件：
- `europe_leagues/runtime/okooo_access.py`
- `europe_leagues/okooo_playwright_helper.py`
- `europe_leagues/okooo_match_finder.py`
- `europe_leagues/test_okooo_save_snapshot.py`
- `europe_leagues/test_result_sync.py`

---

## 2026-05-20

### 1. 澳客访问策略收敛

本轮变更把 `m.okooo.com` 的正式访问口径统一收敛到同一套策略，避免“浏览器能打开、脚本抓不到”或“桌面请求被拦截”的分裂行为。

当前固定口径：
- 默认快照 driver：`local-chrome`
- 默认请求特征：`iPhone Safari UA + Referer: https://m.okooo.com/`
- 默认 no-cache 头
- 默认 cache-bust 参数
- 公共移动 profile 入口：`europe_leagues/okooo_mobile_access.py`

已验证结论：
- 单独移动端 UA 不足以放行
- 单独 `Referer` 不足以放行
- `移动端 UA + Referer` 组合是当前通过风控的关键条件

关联文件：
- `europe_leagues/okooo_mobile_access.py`
- `europe_leagues/okooo_save_snapshot.py`
- `debug-local-odds-access.md`

### 2. 本机访问排障结论固化

已完成对“其他设备正常、唯独本机访问不了 `odds.php`”问题的排障，并将结论转化为正式链路策略。

确认结果：
- 不是系统代理问题
- 不是 DNS 解析异常问题
- 不是整站不可达问题
- 更像是默认请求特征触发了站点/WAF 风控

典型现象：
- 默认桌面请求常见 `403/405`
- 带移动端 UA + `Referer` 后可稳定 `200`

关联文档：
- `debug-local-odds-access.md`
- `europe_leagues/ODDS_FETCH_GUIDE.md`

### 3. 快照链首次导航修复

`okooo_save_snapshot.py` 中的 `LocalChromeSession` 已修正首次打开页面的方式：

旧行为：
- 冷启动直接打开 `odds.php`

新行为：
- 先开 `about:blank`
- 应用移动 profile
- 再通过 `Page.navigate(..., referrer=...)` 进入目标页

这项变更直接解决了“快照层看起来刷新成功，但实际没拿到真实赔率表”的问题。

关联文件：
- `europe_leagues/okooo_save_snapshot.py`

### 4. 欧赔解析器修复

欧赔解析链已补齐两类关键问题：

1. 紧凑赔率串解析
- 支持将 `2.243.093.27` 这类压缩格式拆成 `2.24 / 3.09 / 3.27`

2. 干扰字符公司名解析
- 支持处理 `威!廉#希!尔`、`b!e#t365` 这类带扰动字符的公司名

新增能力：
- `99家平均` 紧凑 fallback 可完整拆出 `home/draw/away` 的初赔与即赔
- 页面正文中的多公司欧赔明细可被正确识别

关联文件：
- `europe_leagues/okooo_save_snapshot.py`
- `europe_leagues/test_okooo_save_snapshot.py`

### 5. 欧赔升级为多公司共识优先

欧赔链路不再优先停留在 `99家平均` fallback，而是升级为“多公司共识优先”方案。

当前行为：
- 优先解析多家公司欧赔明细
- 优先生成 `multi_company_consensus`
- `99家平均` 仅作为保底 fallback

当前已验证到的公司样本包括：
- `Bet365`
- `皇冠`
- `Pinnacle`
- `澳门彩票`
- `威廉希尔`
- `易胜博`
- `立博`
- `12BET`
- `Bwin`
- `Interwetten`
- `利记`
- `伟德`
- `香港马会`

关联文件：
- `europe_leagues/okooo_save_snapshot.py`
- `europe_leagues/.okooo-scraper/snapshots/la_liga/埃尔切vs赫塔费.json`

### 6. 正式 predict-match 已验证打通

已使用正式 CLI 对当前链路完成验证，确认不是“局部抓取脚本成功”，而是“正式预测链已打通真实赔率数据”。

验证样例：
- `league`: `la_liga`
- 比赛：`埃尔切 vs 赫塔费`
- `MatchID=1302914`

正式链路验证结果：
- 欧赔：`multi_company_consensus`
- 亚值：真实盘口可用
- 大小球：真实盘口线与水位可用
- 凯利：初始 / 即时可用

已做稳定性检查：
- 在随机设备池模式下连续运行 `predict-match`，样例可稳定拿到真实数据

关联入口：
- `europe_leagues/prediction_system.py`
- `europe_leagues/app/cli.py`

### 7. 公共移动设备池扩容

`okooo_mobile_access.py` 中的公共移动设备池已连续扩容：

阶段变化：
- 先从混合池收敛为纯 `iPhone Safari`
- 再扩到 `20` 组
- 再扩到 `50` 组
- 再扩到 `100` 组
- 当前扩到 `500` 组（`5` 个 iPhone device pool × `100` 个版本组合）

当前设备池特征：
- 全部为 `iPhone Safari` 风格 UA
- 分布在 `5` 个真实 iPhone device pool（iPhone SE / 12 / 13 mini / 14 Plus / 15 Pro）
- 每个 device pool 使用各自真实的 `viewport` 与 `device_scale_factor`（如 iPhone SE 为 `375x667` / DPR `2`，iPhone 15 Pro 为 `393x852` / DPR `3`），不再统一成单一 viewport
- 每次访问通过 `random_mobile_profile()` 随机选择一个 profile

当前影响范围：
- 所有通过公共层 `random_mobile_profile()` 访问 `m.okooo.com` 的正式脚本
- 浏览器链、requests 链、快照链、批量回填链、正式预测链

关联文件：
- `europe_leagues/okooo_mobile_access.py`
- `europe_leagues/test_okooo_mobile_access.py`

### 8. 代理验证脚本与正式链对齐

`scripts/validate_okooo_proxies.py` 已从“按索引轮转 profile”改为“每次请求随机选一个公共 profile”，与正式预测链保持一致。

当前行为：
- 直连模式和代理模式都会随机取公共移动设备 profile
- 访问头、缓存参数、`Referer` 和快照链保持统一口径

关联文件：
- `europe_leagues/scripts/validate_okooo_proxies.py`

### 9. 文档同步

以下文档已同步本轮最新结论：

- `README.md`
- `debug-local-odds-access.md`
- `europe_leagues/README.md`
- `europe_leagues/README_使用指南.md`
- `europe_leagues/ODDS_FETCH_GUIDE.md`
- `europe_leagues/docs/INDEX.md`

同步内容包括：
- `local-chrome` 默认链路
- `iPhone Safari + Referer` 放行条件
- `500` 设备池
- 欧赔 `multi_company_consensus`
- 正式 `predict-match` 已验证可拿到真实数据
- `build-season-master-review` 示例命令与当前 CLI 参数对齐

### 10. Skill 同步

以下技能文件已同步更新：

- `.trae/skills/football-match-analysis/SKILL.md`
- `.trae/skills/okooo-match-finder/SKILL.md`
- `.trae/skills/football-prediction-live-update/SKILL.md`
- `.trae/skills/sync-pending-results-review/SKILL.md`

同步内容包括：
- 当前澳客访问口径
- 公共移动设备池规模
- 欧赔解析优先级
- 正式预测链已验证的真实数据能力

---

## 当前稳定口径

截至本次更新，仓库关于澳客赔率链与正式预测链的稳定口径如下：

- `prediction_system.py` 是兼容 / 发现入口
- `app/cli.py` 是真实命令实现入口
- `local-chrome` 是当前默认快照 driver
- `iPhone Safari UA + Referer` 是当前默认访问特征
- `500` 组随机移动 profile 是当前公共访问池
- 欧赔优先输出 `multi_company_consensus`
- 正式 `predict-match` 已验证可稳定拿到真实欧赔、亚值、大小球、凯利

如果后续代码与本文冲突，以当前代码实现为准，优先参考：
- `europe_leagues/app/cli.py`
- `europe_leagues/okooo_mobile_access.py`
- `europe_leagues/okooo_save_snapshot.py`
- `europe_leagues/domain/persistence.py`
- `europe_leagues/runtime/result_sync.py`
