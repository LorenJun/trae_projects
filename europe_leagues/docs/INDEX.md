#!/usr/bin/env markdown
# europe_leagues 文档导航路由

> 本页是 **纯导航页**：只告诉你"哪个场景该读哪个文件、读哪一节"，不展开具体内容。
> 弱模型/新 agent 请 **先读本页(<120 行)**，再按指向精确跳转目标文件，不要全文吞长文档。

---

## 一、我想做什么 → 该读哪个文件

| 你的目标 | 去读 | 关键章节 |
|---|---|---|
| 单场 LangGraph 国家队核验与三盘补缺试点 | [`PREMATCH_LANGGRAPH_PILOT.md`](./PREMATCH_LANGGRAPH_PILOT.md) | 显式启用、定向补抓、期限、未知与资格 |
| 14场热门赢球/赢盘数据异常、爆冷知识库与反例 | [`FOURTEEN_MARKET_TRIAL.md`](./FOURTEEN_MARKET_TRIAL.md) · [`数据检测`](./FAVORITE_DATA_ANOMALY_RUNTIME.md) | 五态概率、定价差、入库时间隔离与资格 |
| 国家队归来负荷、首场单胆保护与赢球输盘风险 | [`INTERNATIONAL_RETURN_RUNTIME.md`](./INTERNATIONAL_RETURN_RUNTIME.md) | 原生证据、阈值、分联赛学习与冻结 |
| 当前状态、模型资格、最近修复与实际验证来源 | [`PROJECT_STATE_CURRENT.md`](./PROJECT_STATE_CURRENT.md) · [`JSON快照`](./project_state_current.json) | 当前状态表与证据 |
| 采集失败状态、批量回填、滚动监测、文档检查与回归退出 | [`MAINTENANCE_RELIABILITY.md`](./MAINTENANCE_RELIABILITY.md) | 实现边界与维护命令 |
| 完整赛前决策冻结、数量/方向/排序约束与票池统一选择器 | [`DECISION_FREEZE_SELECTION.md`](./DECISION_FREEZE_SELECTION.md) | 时间、候选/阻断分账、兼容及验证 |
| 赛前盘口过程新信号、采集后自动观察、真实时钟冻结与样本缺口 | [`MARKET_PROCESS_OBSERVATION.md`](./MARKET_PROCESS_OBSERVATION.md) | 时间边界、固定公司面板、过程特征与模型准入 |
| 最新14场预测、旧批次及变动对照 | [`14场目录`](../fourteen_matches/README.md) | 目录内最新期号与历史边界 |
| 14场授权盘口试运行、完整刷新、断点恢复与冻结投递 | [`FOURTEEN_MARKET_TRIAL.md`](./FOURTEEN_MARKET_TRIAL.md) · [`采集交付审计`](./OKOOO_SOURCE_ADAPTER.md) | 刷新、概率语义、发送前核验 |
| 飞书卡片精简布局、风险保护与实际归档预览 | [`FEISHU_CARD_LAYOUT.md`](./FEISHU_CARD_LAYOUT.md) | 全文 |
| 查文件保留、历史报告归档、可删除缓存与整理清单 | [`WORKSPACE_RETENTION.md`](./WORKSPACE_RETENTION.md) | 保留表、归档规则、验证入口 |
| 取消盘口合同/未来目标补证门、27赛季逐日重训回溯 | [`ADMISSION_POLICY_CURRENT.md`](./ADMISSION_POLICY_CURRENT.md) | 全文 |
| 启用143/257固定联赛组合、复读执行状态与候选回执 | [`LEAGUE_MARKET_RUNTIME.md`](./LEAGUE_MARKET_RUNTIME.md) | 全文 |
| 当前完整候选链、分联赛经验、无信号联合投影与旧回执边界 | [`LEAGUE_TOTALS_RUNTIME.md`](./LEAGUE_TOTALS_RUNTIME.md) | 经验调权与可复用接线校验 |
| 查当前源码/路由、各联赛实际联合策略版本与历史回执缺层 | [`research_current_prediction_chain.py`](../scripts/research/research_current_prediction_chain.py) | 只读状态与版本统计；可选未过期候选JSON复算 |
| 英超清洗射门组合与三轴联合自动候选路由 | [`LEAGUE_CLEAN_SHOT_RUNTIME.md`](./LEAGUE_CLEAN_SHOT_RUNTIME.md) | 全文 |
| 联赛独立比分执行与胜平负一致性 | [`LEAGUE_SCORE_RUNTIME.md`](./LEAGUE_SCORE_RUNTIME.md) | 全文 |
| 对子赔率自动参考调权、样本门槛与不可变交付 | [`PAIRED_ODDS_RUNTIME.md`](./PAIRED_ODDS_RUNTIME.md) | 全文 |
| 查每个源码的职责、实际入口、外部调度和结构检查 | [`SOURCE_LAYOUT.md`](./SOURCE_LAYOUT.md) · [`全量索引`](./SOURCE_INVENTORY.md) | 职责表、运行链、逐文件表 |
| 独立交付与全新核心环境回归 | [`audit_source_checkout.py`](../scripts/audit_source_checkout.py) · [`核心依赖锁`](../../requirements-core.lock.txt) | 临时源码根、工作区支持文件、帮助入口和 unittest |
| 查看2.0工程进度、已验证批次与未通过资格 | [`V2_IMPLEMENTATION_STATUS.md`](./V2_IMPLEMENTATION_STATUS.md) | 顶部与对应批次 |
| 查看原生ID、UTC、90分钟比分、阵容及跨源身份边界 | [`NATIVE_FACT_PROTOCOL.md`](./NATIVE_FACT_PROTOCOL.md) | 全文 |
| 历史单源资格、取消双源/独立90分钟补证要求 | [`HISTORICAL_NATIVE.md`](./HISTORICAL_NATIVE.md) | 全文 |
| FotMob 五联赛全量历史xG、来源迁移、独立重训和刷新审计 | [`FOTMOB_HISTORY.md`](./FOTMOB_HISTORY.md) | 全文 |
| 查看逐维值重算缺口与下一批变换/四窗口训练实施契约 | [`FEATURE_TRANSFORM_PROTOCOL.md`](./FEATURE_TRANSFORM_PROTOCOL.md) | 待实现边界与验证次序 |
| 查看独立候选冻结、收据与正式控制命令 | [`CANDIDATE_EVALUATION_PROTOCOL.md`](./CANDIDATE_EVALUATION_PROTOCOL.md) | 全文 |
| 查看欧赔、机构凯利/仓位、港水/小数赔率、变化符号、同公司面板及落盘口径 | [`WATER_DATA_CONTRACT.md`](./WATER_DATA_CONTRACT.md) | 全文（统一定义） |
| 按联赛研究大小球升降盘与水位、逐日消融、候选与撤回 | [`LEAGUE_TOTALS_WATER_RESEARCH.md`](./LEAGUE_TOTALS_WATER_RESEARCH.md) | 入口、分母、结果与资格 |
| 查看当前完整预测链 / 三盘门 / 联赛策略 / 正式与影子验证边界 | [`PREDICTION_FLOW_CURRENT.md`](./PREDICTION_FLOW_CURRENT.md) | 全文（当前运行真相源） |
| 查看2026-10-28平局链工程整改、测试、收益未通过原因及当前复算 | [`整改报告`](../../_research_archive/workspace_20261105/draw_pipeline_repair_2026-10-28/report.md) | 全文 |
| 查看正式独立平局模型、分联赛应用范围、训练截止与概率预算 | [`DRAW_MARKET_MODEL.md`](./DRAW_MARKET_MODEL.md) | 全文 |
| 按相同盘口消融活跃模型/后验来源，研究保留预算和锁的统一候选仲裁 | [`DRAW_ABLATION_RESEARCH.md`](./DRAW_ABLATION_RESEARCH.md) | 研究入口与证据边界 |
| 查看定时预测是否使用最新代码 / 本机 launchd / 超时重试 / 夜间中断恢复 / 更新验收 | [`SCHEDULER_CURRENT.md`](./SCHEDULER_CURRENT.md) | 全文 |
| 了解系统总览 / 入口 / 架构边界 | [`../README.md`](../README.md) | 顶部「速读摘要」+「入口与权威链」 |
| AI 助手上手 / 命令 / 编码约定 / 避坑 | [`../AGENTS.md`](../AGENTS.md) | 全文（新会话先读） |
| 理解系统分层 / 数据流 / 核心数据流生命周期 / 设计约束 | [`ARCHITECTURE.md`](./ARCHITECTURE.md) | 第 2、3、6 节 |
| 学怎么跑命令 / 日常工作流 | [`../README_使用指南.md`](../README_使用指南.md) | 「默认工作流」 |
| 理解产品边界 / SoT 治理语义 | [`PRD_足球预测系统_2026.md`](./PRD_足球预测系统_2026.md) | 顶部「速读摘要」+ 第 2、5 节 |
| 理解世界杯淘汰赛预测口径 / 参考上下文如何进入模型 | [`PRD_足球预测系统_2026.md`](./PRD_足球预测系统_2026.md) | 顶部「速读摘要」+ 第 4.4、6.1 节 |
| 查看通用基础模型画像与历史holdout/replay | [`league_model_profiles_guide.md`](./league_model_profiles_guide.md) | 顶部范围与历史数据 |
| 查看通用基础市场模型、O-U风格与历史Top3分桶 | [`five_leagues_market_model_overview.md`](./five_leagues_market_model_overview.md) | 顶部范围与历史策略 |
| 查看英超基础策略与历史深盘/Top3分桶 | [`premier_league_market_model.md`](./premier_league_market_model.md) | 历史研究 |
| 查看西甲基础策略与历史强主/强客亚盘分桶 | [`la_liga_market_model.md`](./la_liga_market_model.md) | 历史研究 |
| 查看德甲基础策略与历史深盘/浅盘/大小球分桶 | [`bundesliga_market_model.md`](./bundesliga_market_model.md) | 历史研究 |
| 查看法甲基础策略与历史深盘/浅盘保护 | [`ligue_1_market_model.md`](./ligue_1_market_model.md) | 历史研究 |
| 查看意甲全赛季（318 场有效样本）市场模型规则 / S-A-B-C-D 分级 / 主推与回避逻辑 | [`serie_a_fullseason_market_model.md`](./serie_a_fullseason_market_model.md) | 全文 |
| 抓澳客盘口 / 欧赔凯利解析 / 排障 | [`../ODDS_FETCH_GUIDE.md`](../ODDS_FETCH_GUIDE.md) | 「盘口抓取链路」「解析规则」 |
| 抓盘口反复撞验证墙 / 固定 IP 单机抗封 | [`../ODDS_FETCH_GUIDE.md`](../ODDS_FETCH_GUIDE.md) | 「固定 IP 单机抗封三道防线」 |
| 爆冷预警怎么用 | [`upset_warning_guide.md`](./upset_warning_guide.md) | 全文 |
| 三轴诊断/临场资金质检层口径 | [`../../docs/architecture/europe_leagues_architecture.md`](../../docs/architecture/europe_leagues_architecture.md) | 第 3.7 节 |
| 看历史爆冷案例 | [`../爆冷案例库.md`](../爆冷案例库.md) | 按联赛/类型检索 |
| 管理盘口模式、历史复盘、LLMWiki 与知识质量 | [`KNOWLEDGE_MANAGEMENT.md`](./KNOWLEDGE_MANAGEMENT.md) · [`本地 LLMWiki`](../../football_llmwiki/README.md) | 三层职责、时间隔离、更新流程、质量指标与阶段计划 |
| 查看五大联赛优化历史说明 / 分辨哪些结论已是历史快照 | [`../runtime/five_leagues_shared_optimization_notes_2026-08-03.md`](../runtime/five_leagues_shared_optimization_notes_2026-08-03.md) | 顶部“当前状态注记” + 第 3、5、7 节 |

---

## 二、权威入口（代码真相源）

文档可能滞后，**实现以代码为准**：

- 兼容 / 发现入口：[`../prediction_system.py`](../prediction_system.py)
- 真实 CLI 实现：[`../app/cli.py`](../app/cli.py)
- API 模块启动：`python -m app.api_server`；入口注册和调用路线见 [`SOURCE_LAYOUT.md`](./SOURCE_LAYOUT.md)
- 预测持久化编排：[`../domain/persistence.py`](../domain/persistence.py)
- 结果同步与轮询：[`../runtime/result_sync.py`](../runtime/result_sync.py)
- 结果归档与准确率：[`../result_manager.py`](../result_manager.py)

---

## 三、正式命令面（速查）

完整参数见 [`../app/cli.py`](../app/cli.py)；自动提取的42个正式子命令见
[`源码索引`](./SOURCE_INVENTORY.md#正式-cli-子命令)。以下仅列日常常用子命令：

`list-leagues` · `predict-match` · `predict-fourteen-issue` · `candidate-evaluate` · `collect-data` · `pending-results` · `save-result` · `auto-sync-results` · `result-sync-daemon` · `accuracy` · `replay-latest-accuracy` · `apply-reanalysis` · `rag-replay-eval` · `sync-pending-results-review` · `build-season-master-review` · `refresh-repo-docs` · `purge-nonreal-data` · `rag-rebuild` · `rag-diagnose` · `sync-memory-rag` · `health-check` · `migrate-archive` · `setup-openclaw` · `harness-list` · `harness-run`

---

## 四、写回边界（速查，细节见 PRD 第 5 节）

写回边界已收敛为二元：**只有 SoT-backed 正式联赛走完整写回；其余赛事走 `archive_only`（仅归档 + 赛果同步 + 准确率，不写 MEMORY/RAG/teams md）。**

| 类别 | competition | 写回行为 |
|---|---|---|
| **SoT-backed（完整写回）** | premier_league / la_liga / serie_a / bundesliga / ligue_1 / world_cup | `predict-match` 写回 archive + 滚动记忆 + RAG + `<league>/teams_*.md`（五大联赛当前默认 `teams_2026-27.md`，世界杯 `teams_2026.md`）+ 赛果同步登记 |
| **其余一切赛事** | europa_league / champions_league / conference_league / 其他杯赛 / 友谊赛（`friendly`）/ 任何非上述六联赛 | 走 `archive_only`（`persist=True, archive_only=True`）：**仅归档预测 + 登记赛果同步 + 刷新准确率，不写 MEMORY/RAG/teams md**，结果标 `persisted.archive_only=True`、`memory_updated=False` |

足彩 14 场是独立批处理语义：逐场固定 `persist=False`，默认只追加整期 Markdown；
`--no-write` 仅关闭整期 Markdown 写出。

---

## 五、技能位置

仓库根 skills：[`/Users/bytedance/trae_projects/.trae/skills/`](/Users/bytedance/trae_projects/.trae/skills/)

与本项目高相关：`football-match-analysis` · `okooo-match-finder` · `sync-pending-results-review` · `update-five-leagues-schedules` · `update-five-leagues-players`

世界杯高相关：`world-cup-daily-predictions-page` · `world-cup-prediction-timer`。后者当前仅提供手工流程路由，因为仓库内定时器脚本已不存在；淘汰赛参考分析必须来自正式 `world_cup_reference` 上下文。

---

## 索引维护原则

本文件**只做路由、不展开内容**。新增/删除文档时只更新本页的「目标→文件」映射；具体技术口径一律写进目标文件自身的「速读摘要」头部，不要回流到本页，避免索引膨胀成第二份正文。
