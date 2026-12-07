# 足球预测系统（Europe Leagues）

> ## 速读摘要（TL;DR）
> 即使读不全本文件，看完这 30 行也能拿到 80% 信息。
>
> - **这是什么**：仓库里真正运行的足球预测应用，目录 `europe_leagues/`。
> - **入口真相源**：`prediction_system.py` 只是兼容/发现入口；真正的命令面、参数、JSON 输出 **以 `app/cli.py` 为准**。文档与代码冲突时信代码。
> - **最常用命令**：
>   - 正式预测（唯一预测入口，可注入战术/首发 context）：`predict-match`
>   - 抓盘口快照：`okooo_save_snapshot.py`（可加 `--odds-only` 单独补抓欧赔）
> - **盘口四盘**：欧赔 / 凯利 / 亚盘 / 大小球，走单会话 hub 真实导航一次拿回；解析规则与排障见 [`ODDS_FETCH_GUIDE.md`](ODDS_FETCH_GUIDE.md)。
> - **正式三盘质量门**：欧赔终盘 / 亚值终盘 / 大小球终盘缺一不可；失败只保留 `blocked_shadow_prediction` 审计证据，清空正式结论并禁止持久化。
> - **澳客共享限频**：进程内基础间隔默认2.5秒，实际访问还受跨进程共享8秒闸门控制；临场任务优先，访问验证继续阻断。配置与恢复见 [`ODDS_FETCH_GUIDE.md`](ODDS_FETCH_GUIDE.md)。
> - **机器 SoT**：SQLite schema v5 已完成正式切换，当前状态为 `sqlite_primary` / `machine_sot=true`；JSON 与 teams Markdown 保留证据、兼容写回和回滚导出。切换硬门与命令见 [`docs/PREDICTION_FLOW_CURRENT.md`](docs/PREDICTION_FLOW_CURRENT.md)。
> - **历史证据隔离**：迁移时识别的 286 项质量缺口是“问题记录数”，不是 286 场比赛；原始证据继续保留，但在补齐可独立核验的时间、身份、三盘或赛果证据前，不得进入训练、回放、RAG 调权、正式准确率或预测结论。
> - **持久化边界（已收敛为二元）**：只有 SoT-backed 正式联赛（五大联赛 + 世界杯）走完整写回（teams md / `MEMORY.md` 滚动记忆 / RAG / 归档 / 赛果同步）；其余一切赛事（杯赛、欧战、友谊赛等）走 `archive_only`——**仅归档预测 + 登记赛果同步 + 刷新准确率，不写 MEMORY/RAG/teams md**（`persisted.archive_only=True`、`memory_updated=False`）。详见 [`docs/PRD_足球预测系统_2026.md`](docs/PRD_足球预测系统_2026.md) 第 5 节。
> - **盘口知识管理**：本地 LLMWiki 只读编译当前事实与历史复盘，按联赛/赛季链接模式、案例、反例和缺口；截至 2026-11-12 为 674 条归档、94 条回顾样本、5 条严格赛前样本、77 个模式。它不参与在线预测或自动调权，见 [`知识管理契约`](docs/KNOWLEDGE_MANAGEMENT.md)。
> - **世界杯淘汰赛上下文**：`world_cup` 预测会在核心推理前自动注入 `analysis_context.world_cup_reference`（90 分钟/加时/点球规则、小组赛状态、首发/常规阵容、战术节奏与单场淘汰战意），并写入 `realtime.context_applied.world_cup_reference` 供审计。
> - **五联赛当前候选链（2026-11-09）**：独立方向/比分/大小球基础模型、英超清洗射门、欧亚配对/两档经验、联合矩阵与分联赛大小球经验；无信号也同步比分与大小球，生产资格仍false。详见 [`自动交付契约`](docs/LEAGUE_TOTALS_RUNTIME.md)。
> - **找文档**：先看当前运行真相页 [`docs/PREDICTION_FLOW_CURRENT.md`](docs/PREDICTION_FLOW_CURRENT.md)，再由 [`docs/INDEX.md`](docs/INDEX.md) 跳转到专项与历史研究文档。
> - **凯利解析关键不变量**：逐公司保留主/平/客指数与返还率，核对原始单元格映射；三路因两位小数舍入而相等不构成错误，定义见 [`水位数据契约`](docs/WATER_DATA_CONTRACT.md)。
>
> 详细内容见下文分节。

本目录是当前仓库里真正运行的足球预测应用。

2026-11-05 文件同步后的当前状态、模型资格、最近代码验证及最新14场产物统一见
[PROJECT_STATE_CURRENT](docs/PROJECT_STATE_CURRENT.md)；历史批次保留原文。
2026-11-06 的批量回填、失败观测、滚动证据、文档检查及回归退出边界见
[维护与验证链](docs/MAINTENANCE_RELIABILITY.md)。
盘口模式、历史案例、证据缺口和 LLM 解读采用独立只读知识层管理，入口见
[盘口知识管理契约](docs/KNOWLEDGE_MANAGEMENT.md)和
[本地 LLMWiki](../football_llmwiki/README.md)。
2026-11-07 盘口采集已接自动过程观察与实际时钟冻结；
单次采集的展示初终盘不算两个时点，缺失特征不补零，见
[盘口过程观察](docs/MARKET_PROCESS_OBSERVATION.md)。过程特征尚未进入概率模型。
抓盘浏览器默认无窗口；14场专项盘口试运行使用固定SFC成员，强制刷新并冻结每场结论，
仅保存本期Markdown/JSON，不授予生产资格，见 [14场试运行](docs/FOURTEEN_MARKET_TRIAL.md)。

五联赛方向路由支持 FotMob 历史xG来源：当前来源通过
`app/cli.py direction-model-status --json` 复读不可变路由确认。
全量覆盖、独立重训、刷新与审计入口见
[FOTMOB_HISTORY](docs/FOTMOB_HISTORY.md)。来源接线与模型生产资格分别核验。

2026-10-30 源码归属与入口统一见 [SOURCE_LAYOUT](docs/SOURCE_LAYOUT.md)和
[逐文件索引](docs/SOURCE_INVENTORY.md)。结构检查命令为
`../.venv/bin/python3 -B scripts/check_source_layout.py`。
命令、API 或源码存在不表示生产合格；当前观察消费及发布阻断边界见
[V2_IMPLEMENTATION_STATUS](docs/V2_IMPLEMENTATION_STATUS.md)。

2026-10-18 定时流程核验：nightly 与 prematch 均调用当前正式链，强制抓最新三盘，
使用本机独立浏览器。nightly 已改为全局按开球时间排队；执行/重试前拦截已开赛场次。
超时360秒、瞬时故障最多重试一次。本机周末18:00/工作日20:00运行 nightly，
临场每10分钟、复盘每天13:00。配置、验证与正式/影子模型边界见
[调度现状](docs/SCHEDULER_CURRENT.md)。

## 入口与权威链

当前正式入口分两层：

- `prediction_system.py`：兼容 / 发现入口
- `app/cli.py`：真实 CLI 路由、JSON 输出与命令实现
- `python -m app.api_server`：从应用根启动本地 API 的模块入口，需要宿主身份配置

不要把 `prediction_system.py` 误当成业务主逻辑；真正的命令面、参数和输出约定以 `app/cli.py` 为准。

## 当前正式能力

当前正式 CLI 子命令包括：

- 基础：`list-leagues`、`health-check`、`setup-openclaw`
- 采集与预测：`collect-data`、`predict-match`、`predict-fourteen-issue`
- 结果同步：`pending-results`、`save-result`、`auto-sync-results`、`result-sync-daemon`
- 复盘与治理：`accuracy`、`replay-latest-accuracy`、`apply-reanalysis`、`rag-replay-eval`、`sync-pending-results-review`、`build-season-master-review`
- 内部候选：`candidate-evaluate`（预注册、冻结与验收，登记不自动上线）
- 文档与清理：`refresh-repo-docs`、`purge-nonreal-data`
- RAG：`rag-rebuild`、`rag-diagnose`、`sync-memory-rag`
- 归档与运行：`migrate-archive`、`harness-list`、`harness-run`

## 当前架构

核心运行链路：

1. `prediction_system.py` 接收命令并转发到 `app/cli.py`
2. `domain/predictor.py` 暴露稳定预测外壳
3. `enhanced_prediction_workflow.py` 负责主编排
4. `domain/*` 提供 inference / postprocess / live / rag / persistence 等领域服务
5. `domain/persistence.py` 负责预测落盘 side effects
6. `runtime/result_sync.py` 与 `result_manager.py` 负责赛果同步、结果闭环与衍生数据更新

> **三轴影子诊断层**：`domain/inference.py` 在主预测之外产出 `tri_axis_consistency`（方向轴/大小球轴/操盘轴 + 临场资金轴）。操盘轴含「让球方向手法矩阵」（亚盘升降盘 × 水位档位 × 欧赔方向 → 阻上/诱上/防客/诱客/阻下，以「让球口诀」并入研判文本）。临场资金轴 = 封盘热门赔率漂移，带置信度质检层（欧赔走冷用亚值/凯利同向共振印证，`drift_confidence` high/low/n/a，过滤单家抓取噪声）。三轴层本身**纯标记、不改概率**，随归档持久化供回测。技术口径见 [`docs/architecture/europe_leagues_architecture.md`](../docs/architecture/europe_leagues_architecture.md) 第 3.7 节。
>
> **2026-10-29 盘口证据修复**：让球 6 口诀、情绪回撤及固定“大小球→平局”映射恢复为诊断提示，不再在缺少留出验证时修改胜平负或覆盖比分方向。同一共振的平局贡献只计一次。操盘学习器只读本联赛、严格早于比赛日、执行与盘口均已认证的冻结版本；全样本 AUC 及候选可靠度仅供诊断，生产可靠度为零。当前没有已验证的信市场/反市场新增规则，输出 `insufficient_evidence`。比分仍共用 `score_projection`，各渠道一致。
>
> **2026-06-29 起世界杯淘汰赛参考信息进入正式预测链**：`EnhancedPredictor._inject_world_cup_reference_context` 会在 `InferencePipelineService.run(...)` 前读取 `world_cup/teams_2026.md` 小组赛表现与实时快照 `阵容` 块，生成 `analysis_context['world_cup_reference']`，并把 `home_form` / `away_form`、淘汰赛 `home_motivation=90` / `away_motivation=90`、`single_elimination=True` 送入模型。网页「参考预测分析」只消费正式结果，不再作为独立展示层口径。

### 共享基础模块（单一事实源 / 无状态工具）

为避免魔法数字与纯逻辑散落在巨石文件里，下列模块集中收口可复用基础能力：

- `domain/constants.py`：算法参数的单一事实源（SoT），收口 Dixon-Coles `RHO_MAP` / `resolve_rho`、主场系数 `HOME_ADVANTAGE_MAP` / `resolve_home_advantage`、strength→ELO 播种公式 `strength_to_seed_rating`。`inference.py` / `result_manager.py` / `ml_prediction_models.py` 统一从这里取值，避免各处复制常量产生漂移。
- `domain/note_parsing.py`：teams md 备注列与比分文本的无状态解析函数（胜负 / 信心 / 比分 / 大小球）。`ResultManager` 的同名 `_parse_*` 方法委托到此处，便于复用与单测。
- `storage/_jsonio.py`：JSON 落盘的原子写（`atomic_write_json`）与带损坏告警的安全读取（`safe_read_json`）。评分（`storage/ratings.py`）、准确率（`storage/accuracy.py`）、归档（`storage/archive.py`）统一走原子写，避免半写文件损坏数据。
- `storage/sot_store.py`：SQLite schema v5、WAL/外键/事务、追加证据、冻结预测版本、质量隔离与 outbox。
- `storage/sot_persistence.py`：在线采集、预测、赛果写入及归档主读门面；按 `sot_state.json` 执行影子、双写、SQLite 主读或 JSON 回滚模式。
- `scripts/manage_sot_cutover.py`：机器 SoT 的硬门核验、切换、回滚和 JSON 证据导出。
- JSON读改写共用 `json_transaction()`；调用方不要先手工 `flock` 同一路径再进入共享接口。
  MEMORY文本写入共用 `storage/_textio.py` 的事务锁与原子替换，锁内重读合并差异。
  Harness业务返回阻断时停止后续依赖阶段；可选观测异常隔离不允许绕过业务阻断。
  亚洲四分之一盘由共享结算逻辑拆注；世界杯历史输入也按北京比赛日严格同日排除。

## 当前实时盘口回流链

当前正式预测链已经把“赛程抓取、MatchID 定位、快照落盘、预测前注水、缺失盘口补抓”串成闭环：

1. `collect-data` 可优先读取澳客赛程与已存在快照
2. `okooo_fetch_daily_schedule.py` 可自动翻月到目标年月，并按日期分组抽取整天赛程
3. `okooo_save_snapshot.py` 可按 `日期 + 主客队 + 时间` 精确锁定比赛行并抓取 `欧赔 / 亚值 / 大小球 / 凯利`
4. `domain/live.py` 与 `domain/odds.py` 会在预测前注入快照，必要时补抓真实盘口线
5. 预测输出中的 `over_under.line_source=snapshot_final` 代表真实盘口已成功接入正式链
6. 当前五联赛候选比分读取 `candidate_score_projection.global_top3` / `display_text`，来自完整联合交付复算；基础正式链的 `比分参考 (Top N)` 读取 `top_scores`。不能用上游比分回执覆盖最终经验调权后的排序
7. 世界杯淘汰赛会额外检查 `world_cup_reference_context` / `analysis_context.world_cup_reference`：小组赛状态、阵容身价/伤停、常规阵容、90 分钟/加时/点球规则必须先注入预测，再用于网页参考分析

当前身份字段约定也已收敛：

- `external_match_id` 只表示澳客真实比赛 ID，必须是纯数字
- `internal_match_id` 表示项目内部比赛键，可为 `league_YYYYMMDD_主队_客队`
- `teams_match_id` 表示 SoT 行身份，通常与 canonical 内部比赛键一致
- 访问澳客赔率页、历史页、快照页时，只允许使用纯数字 `external_match_id`
- 盘口抓取统一走单会话 hub 真实导航：暖首页 → 落地 hub 页 `history.php` → 点 `亚指`/`欧指` 整页跳转 → 页内点 `大小球`/`凯利` tab，一次会话拿回四盘；已移除所有深链回退路径
- 当前正式移动端页面形态：
  - hub 入口（盘口导航起点）：`https://m.okooo.com/match/history.php?MatchID=<external_match_id>`
  - 欧赔 / 凯利落地页（由 hub 点 `欧指` 跳转到达）：`https://m.okooo.com/match/odds.php?MatchID=<external_match_id>`
  - 亚值 / 大小球落地页（由 hub 点 `亚指` 跳转到达，大小球为页内 tab）：`https://m.okooo.com/match/handicap.php?MatchID=<external_match_id>`

当前链路已显式防御：

- 错误月份导致的日期定位失败
- 同日多场比赛误点
- 错误 `match_id` 导致的串场快照
- `match_id` 命中但主客队/日期不一致的旧文件复用
- 图形验证页/滑块验证页误判为正常页面
- 命中验证页后在同一路径上持续重试打转

关键文件：

- `app/cli.py`
- `prediction_system.py`
- `domain/predictor.py`
- `enhanced_prediction_workflow.py`
- `domain/persistence.py`
- `runtime/result_sync.py`
- `result_manager.py`

## SoT 写回边界（二元）

当前持久化边界已收敛为二元：**只有 SoT-backed 正式联赛走完整写回（teams md + MEMORY + RAG + 归档 + 赛果同步）；其余赛事走 `archive_only`（仅归档 + 赛果同步 + 准确率刷新，不写 MEMORY/RAG/teams md）。**

### 1. SoT-backed competitions（唯一允许写回）

以下且仅以下比赛类型允许写回 teams md / `MEMORY.md` 滚动记忆 / RAG / 赛果同步登记：

- `premier_league`
- `la_liga`
- `serie_a`
- `bundesliga`
- `ligue_1`
- `world_cup`

对应主事实源：

- 五大联赛：`<league>/teams_{season}.md`（当前默认 `teams_2026-27.md`，可由 `SEASON` 覆盖）
- 世界杯：`world_cup/teams_2026.md`

判定逻辑见 `app/cli.py` 的 `SOT_BACKED_LEAGUE_CODES` 与 `is_sot_backed_league()`。

### 2. 其余一切赛事（仅归档同步，不写 MEMORY/RAG/teams md）

杯赛、欧战（`europa_league` / `champions_league` / `conference_league`）、友谊赛（`friendly`）以及任何非上述六个联赛的 competition：`predict-match` 走 `archive_only` 路径（`persist=True, archive_only=True`），**只归档预测 + 登记赛果同步 + 刷新准确率/仪表盘，不写 teams md、不写 `MEMORY.md`、不进 RAG**。

- 结果标 `persisted.archive_only = True`、`persisted.memory_updated = False`、`persisted.archived = True`
- 对应实现：`domain/persistence.py` 的 `persist_archive_only_prediction()`
- 直接跑 `okooo_save_snapshot.py` 快照脚本本就不写 `MEMORY.md`

> 注意：**世界杯属于 SoT-backed 正式联赛**，`predict-match` 会写回 [`world_cup/teams_2026.md`](world_cup/teams_2026.md) + 滚动记忆 + 赛果同步登记。

### 1.1 世界杯淘汰赛预测上下文

世界杯 `world_cup` 在淘汰赛阶段采用 90 分钟常规时间预测口径：常规时间胜者晋级；常规时间打平进入 30 分钟加时；加时仍平进入点球；无客场进球规则。正式预测链会把该规则与两队小组赛常规阵容/首发大名单、小组赛近期表现、阵容实力差距、伤停、战术节奏和赛事战意一起注入 `analysis_context['world_cup_reference']`，并同步暴露到 `result['world_cup_reference_context']`。

该信息会影响：

- `home_form` / `away_form`：由小组赛积分与表现派生，进入模型输入；
- `home_motivation` / `away_motivation`：淘汰赛默认提升到 `90.0`，反映单场出局压力；
- `single_elimination` / `draw_after_90_goes_extra_time`：供推理、RAG 和网页审计识别 90 分钟平局进入加时/点球窗口；
- 网页 `参考预测分析`：展示人员配置、小组赛状态、战术倾向、常规时间比分预测、爆冷/对冲比分及理由。

### 1.2 世界杯调度现状

世界杯赛程抓取与安全写回能力仍由 `domain/world_cup_schedule_fetch.py`、
`domain/world_cup_schedule_writeback.py` 和 `okooo_fetch_daily_schedule.py` 提供，但
`scripts/world_cup_prediction_timer.py` 当前不存在。旧文档中的 timer daemon、
`refresh-schedule` 与 worldcuptimer launchd 命令不可执行；恢复独立定时器前，世界杯预测
应通过正式 `collect-data` / `predict-match` 链手工触发。

## 预测与结果闭环

预测 side effects 由 `domain/persistence.py` 统一编排，通常会联动：

- SoT 完整写回，或非 SoT 的 `archive_only` 归档
- `MEMORY.md` 滚动记忆更新
- prediction archive 更新
- RAG 样本 / 索引同步
- result sync registry 登记

赛后结果闭环由下列入口负责：

- `save-result`
- `auto-sync-results`
- `result-sync-daemon`
- `sync-pending-results-review`

结果命中后，`runtime/result_sync.py` 与 `result_manager.py` 会协同刷新：

- SoT 比分/备注
- `MEMORY.md`
- `prediction_archive.json`
- 准确率统计
- RAG / 记忆样本 / review-learning 相关衍生数据

`accuracy --refresh` 仍然可用，但更多是显式重建入口，不是唯一的日常闭环方式。

对 replay / reanalysis 场景，正式维护流新增了 `apply-reanalysis`：它会把选中的 replay 预测显式写回正式统计数据源。对 SoT-backed 联赛，这一步会同步更新 prediction archive 与当前 `<league>/teams_{season}.md` 备注中的预测片段；这不是自动发生的，也不是 `accuracy --refresh` 的隐式副作用。

## 官方准确率与 replay 准确率

`accuracy` 默认读取 `runtime/latest_accuracy_source.json` 指定并通过代码及输入指纹核验的
最新 CLI 复算；指针待完成或证据过期时阻断，不回退旧目录或历史归档。
`accuracy --historical` 才读取历史混合版本归档，不能代替最新统计。
赛后重抓复算标为 `postmatch_refetch_research`，不得称为赛前实战准确率。
`reanalysis_report` 与 `apply-reanalysis` 是独立维护路径，不会切换最新统计指针。

## 常用命令

### 环境检查

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py setup-openclaw --json
python3 prediction_system.py health-check --json
python3 prediction_system.py list-leagues --json
```

### 安装独立抓盘浏览器（首次部署必做）

抓盘链路默认使用**独立 Chrome for Testing**，而非用户日常的 `/Applications/Google Chrome.app`。独立构建不含 Google Keystone / GoogleUpdater，频繁冷启动抓盘时不会再唤醒 Google 更新器、触发「未打开 GoogleUpdater」的 Gatekeeper 弹窗，也天然更适合自动化（无个人 profile / 扩展 / 登录态污染）。约 150MB 二进制不入库（见 `.gitignore` 的 `.browser/`），**各机器首次部署时自行安装**：

```bash
cd /Users/bytedance/trae_projects/europe_leagues
# 用 @puppeteer/browsers 把 Chrome for Testing 安装进项目内 .browser/（不入库）
npx -y @puppeteer/browsers install chrome@stable --path "$(pwd)/.browser"

# 验证：应打印出 .browser/ 下解析到的独立浏览器路径（而非系统 Google Chrome）
python3 -c "from runtime.browser import resolve_chrome_path; print(resolve_chrome_path())"
```

浏览器路径解析优先级（`runtime/browser.py:resolve_chrome_path`，取第一个存在的）：

1. 环境变量 `OKOOO_CHROME_PATH` —— 运维显式覆盖，最高优先级
2. 项目内 `.browser/` 下由 `@puppeteer/browsers` 安装的 Chrome for Testing（上面命令的产物）
3. 本机已安装的独立 Chromium / Chrome for Testing（`/Applications` 常见路径）
4. 回退到系统 Google Chrome（保持旧行为，仍会触发弹窗，仅兜底）

> 说明：用 `npx`/`curl` 命令行下载解压的独立浏览器不带 `com.apple.quarantine` 隔离标记，故不会触发 Gatekeeper 弹窗——这正是方案 3 能根治弹窗的关键。若需临时指定别处的浏览器，导出 `OKOOO_CHROME_PATH=/path/to/chrome` 即可覆盖，无需改代码。

### 采集与预测

```bash
python3 prediction_system.py collect-data --league premier_league --date 2026-05-11 --json
python3 prediction_system.py predict-match --league premier_league --home-team 曼联 --away-team 切尔西 --date 2026-05-11 --json
../.venv/bin/python3 -B app/cli.py predict-fourteen-issue --issue 26159 --issue-source sfc --json
python3 prediction_system.py harness-run --pipeline match_prediction --league premier_league --home-team 曼联 --away-team 切尔西 --date 2026-05-11 --json
```

> 具体日期和期号是语法示例，执行时替换为目标未开球比赛。14场授权试运行参数及最新产物见
> [14场导航](fourteen_matches/README.md)。`predict-match` 是默认单场入口，
> Harness共享写回/阻断语义，用于阶段审计。

### 结果同步与复盘

```bash
python3 prediction_system.py pending-results --days-back 14 --json
python3 prediction_system.py auto-sync-results --json
python3 prediction_system.py save-result --match-id premier_league_20260511_曼联_切尔西 --home-score 2 --away-score 1 --json
python3 prediction_system.py result-sync-daemon --json
python3 prediction_system.py sync-pending-results-review --days-back 30 --limit 20 --json
python3 prediction_system.py accuracy --refresh --json
```

### 高级维护：Replay / Reanalysis Apply

```bash
python3 prediction_system.py apply-reanalysis --league la_liga --dry-run --json
python3 prediction_system.py apply-reanalysis --league bundesliga --only-improved --json
python3 prediction_system.py apply-reanalysis --league ligue_1 --only-improved --refresh-accuracy --json
python3 prediction_system.py rag-replay-eval --league ligue_1 --since 2026-08-01 --json
```

推荐顺序是：先准备 `reanalysis_results_<league>.json`，再用 `--dry-run` 预览候选，确认后用 `--only-improved` 做保守 apply，需要时再附带 `--refresh-accuracy`。这条链路属于受控维护动作，不应被当作默认日常赛后闭环。

### RAG 与仓库治理

```bash
python3 prediction_system.py rag-rebuild --json
python3 prediction_system.py rag-diagnose --json
python3 prediction_system.py sync-memory-rag --json
python3 prediction_system.py purge-nonreal-data --json
python3 prediction_system.py refresh-repo-docs --json
```

LLMWiki 与运行时 RAG 是两个独立系统：RAG 可参与正式推理但受 cutoff 和新鲜度门控制；
LLMWiki 仅用于研究、检索和带来源解读，不写模型或 SoT。维护命令和当前质量指标见
[`docs/KNOWLEDGE_MANAGEMENT.md`](docs/KNOWLEDGE_MANAGEMENT.md)。

## 目录概览

```text
europe_leagues/
├── app/cli.py
├── prediction_system.py
├── enhanced_prediction_workflow.py
├── domain/
├── runtime/
├── storage/
├── harness/
├── collectors/
├── .okooo-scraper/
├── premier_league/
├── la_liga/
├── serie_a/
├── bundesliga/
├── ligue_1/
└── world_cup/
```

## 相关文档

本子目录当前仍有效的高价值文档：

- `README_使用指南.md`
- `ODDS_FETCH_GUIDE.md`
- `docs/INDEX.md`
- `docs/PREDICTION_FLOW_CURRENT.md`
- `docs/PRD_足球预测系统_2026.md`
- `docs/league_model_profiles_guide.md`
- `docs/five_leagues_market_model_overview.md`
- `docs/premier_league_market_model.md`
- `docs/la_liga_market_model.md`
- `docs/bundesliga_market_model.md`
- `docs/ligue_1_market_model.md`
- `docs/serie_a_fullseason_market_model.md`
- `runtime/five_leagues_shared_optimization_notes_2026-08-03.md`
- `docs/upset_warning_guide.md`
- `../debug-local-odds-access.md`

当前 okooo 相关自动化测试命令：

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 -m unittest test_okooo_save_snapshot test_okooo_mobile_access test_okooo_fetch_daily_schedule test_okooo_browser
```

算法 / 持久化 / 评分相关核心测试（本轮体检后全套绿）：

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 -m unittest test_algorithm_fixes test_market_fusion test_rating_service test_json_io test_predict_match_e2e test_result_manager
# 或一键全量
python3 -m unittest discover -s . -p "test_*.py"
```

如需显式运行 Playwright 烟雾测试：

```bash
cd /Users/bytedance/trae_projects/europe_leagues
OKOOO_BROWSER_E2E=1 python3 -m unittest test_okooo_browser
```

其中与澳客访问和实时赔率最相关的当前结论是：

- 正式快照链默认走 `local-chrome`
- 默认访问口径是 `iPhone Safari UA + Referer: https://m.okooo.com/`
- 公共移动设备池由 `okooo_mobile_access.py` 统一维护，当前为 `500` 组 `iPhone Safari` profile，分布在多个 iPhone device pool 上
- 命中验证页后，当前入口路径会快速返回 `verification_required` 并停止本路径重试；同时会打开基于 `match_id + market_family` 的 TTL breaker，并在市场页访问前执行最小间隔节流，避免持续撞验证页
- hub 链路在整页跳转后及解析结束复查阻断；正式预测遇到访问验证停止批次并保留具体原因，不能解释为没开盘
- 强阻断判定 `_page_blocked_now` 带「赔率数字逃生阀」：页面已渲染出 ≥6 个 `x.xx` 赔率数字时一律判为正常页、绝不判墙（真实滑块/验证墙不会渲染完整赔率表），避免把解析得到的真实数据误判吞掉
- 采集器保留旧欧赔恢复参数；14场授权试运行显式使用 `--no-odds-fresh-session`，访问验证不自动换池重入。已取得的真实亚盘/大小球可留作审计，三盘未齐仍阻断
- 快照脚本可选盘口参数：`--market-dwell`（每盘解析前停留秒数，默认 5，等价 `OKOOO_MARKET_DWELL`）、`--ouzhi-retry-waits`（等价 `OKOOO_OUZHI_RETRY_WAITS`）、`--odds-only`（独立冷会话只抓欧赔/凯利）
- 固定 IP 单机抗封（默认全开、无需代理）由三道防线兜底，与代理路线互补：
  - **跨进程共享频控**：正式Chrome的导航及触发请求的页面动作经JSON事务锁
    串行预留时点，共享下限默认8秒（`OKOOO_SHARED_MIN_REQUEST_INTERVAL`）。
    HTTP403/405/429或验证页触发默认30分钟全站本地冷却
    （`OKOOO_ACCESS_COOLDOWN_SECONDS`）；SFC启动浏览器前检查，旧逐场600秒熔断另保留。
  - **节奏随机抖动** `_jittered(±35%)`：把所有等待/间隔（暖站、重试、市场节流闸）打散成非固定值，规避「机械等长间隔」这一机器人特征
  - **stealth 指纹屏蔽** `_install_stealth_script`：在 `_connect_if_needed` 内经 CDP `Page.addScriptToEvaluateOnNewDocument` 于文档启动前注入，抹掉 `navigator.webdriver`、补 `window.chrome` / `navigator.languages` / permissions，best-effort try/except 不阻断主链
  - 正常新会话从移动配置池选择参数；同一会话内保持设备配置，不随导航换机型。
  - 本地冷却用于停止连续失败请求；到期不证明站点已解封，403保持访问拒绝，
    验证页仍需人工处理。完整三盘与最新采集要求不变。
- 正式 `predict-match` 已验证可稳定拿到真实欧赔、亚值、大小球、凯利数据
- `premier_league / 伯恩利 vs 狼队 / 2026-05-24 / MatchID=1296105` 已验证真实盘口回流后可修正最终预测方向

仓库根下的 skills 位于：

- `/Users/bytedance/trae_projects/.trae/skills/`

如果文档、skill 与代码冲突，以当前代码实现为准，优先看：

- `app/cli.py`
- `domain/persistence.py`
- `runtime/result_sync.py`
- `result_manager.py`
- `domain/writeback.py`

2026-10-23 新增的冻结赛前证据、同日隔离、轻量修正验收、任九预算保护及阵容时效契约见
[赛前证据与选择门槛](docs/PREDICTION_EVIDENCE_GATES.md)。未经认证的旧样本不参与新调权；
轻量修正未通过分联赛验证时保持真实市场概率基线。
