# 生产准入：双源时间与球队映射修复

2026-10-30。球队名称绑定与历史样本归属已修复，取得第一场合格历史赛果/xG，
并为中文目标重算五项历史特征。**正式生产准入仍阻断**：巴黎对里昂的原始改期
迁移证据不足，双队完整历史窗口、联赛分母及模型验收也尚未齐备。

## 已落地的修复

1. Sofascore 同一主客球队对象中的原生 `shortName` 可以证明跨源名称绑定，
   例如 `Lyon` / `Olympique Lyonnais`、`Marseille` / `Olympique de Marseille`。
   消费端从原文重算球队 ID、字段值及 JSON pointer，并核对完整绑定。
   不使用静态缩写表；错侧短名、伪造绑定及开球冲突仍拒绝。
2. 每场身份独立通过后，历史样本按 **Understat 与 Sofascore 两源球队 ID**
   共同归属。合法原文名称变化不再误拒绝同队；仅一源 ID 相同、规范化同名但
   不同 ID，以及重复赛事仍阻断。联赛分母保留全窗口、同赛日和完整叶校验。
3. 开球不一致独立返回 `native_mapping_kickoff_conflict`，便于区分名称和时间缺口。
   没有增加时间容差，也没有用第三来源投票来覆盖原始时间。
4. 已有 `scripts/capture_sofascore_fixture_identity.py` 新增 `--historical`，
   使用项目 Chrome for Testing 重新采集，追加双源身份、90 分钟赛果、xG 与冻结。
   当前观察、入账和可用时间由程序产生；不能授予过去预测截止点资格。
   默认赛前模式及中文翻译参数保持原有语义。

## 真实历史补证与特征

马赛 vs 勒阿弗尔：Understat **32007**、Sofascore **16310988**。
两源均为 **2026-10-25 16:15 UTC**，北京时间 10 月 26 日 00:15。
双方位置、联赛、赛季和完赛状态一致；Sofascore 明确 90 分钟 **4–3**，
与 Understat 比分一致。

马赛原生 ID 为 Understat 164 / Sofascore 1641。Sofascore 同队
`name=Olympique de Marseille`、`shortName=Marseille` 直接证明名称绑定。
勒阿弗尔 ID 为 Understat 282 / Sofascore 1662，与中文目标身份中的两源 ID 一致。

新增两份身份分别绑定 xG 主来源和 90 分钟赛果主来源，新增一条合格 xG 叶、
一条合格赛果叶；历史冻结 `4ec9b5b8-ca3c-4b47-887c-135216396012`。
记录可用时间为本次 10 月 30 日采集入账时间，没有倒签到比赛日。

消费目标：勒阿弗尔 vs 巴黎圣日耳曼，Understat 32012 / Sofascore 16310993，
北京时间 10 月 31 日 02:00。沿用此前通过原文核验的中文身份与赛事修订。
固定截止日 2026-10-31，窗口起点 2026-08-01；历史球队在客场位置，消费者按
双源 ID 正确转换为本场主队的统计。

| 本场主队特征 | 原文重算值 | 单位 | 样本 |
|---|---:|---|---:|
| xG 进攻均值 | 2.71435 | expected_goals_per_match | 1 |
| xG 防守均值 | 1.81154 | expected_goals_per_match | 1 |
| 进球均值 | 3 | goals_per_match | 1 |
| 失球均值 | 4 | goals_per_match | 1 |
| 赛果样本数 | 1 | matches | 1 |

五条特征均独立复读通过；每条依赖门返回 17 项引用，包含目标中文翻译闭包、
历史双源身份/原文、叶及固定变换代码。范围为 `explicit_frozen_native_sample_queue`。
**单场均值不是完整近期历史或联赛相对强度，未用它补位四维 relative_rate。**

## 仍未解决的时间冲突

巴黎 vs 里昂，Understat 32011 / Sofascore 16310990：

| 核验项 | Understat 原文 | Sofascore 原文 / 官方观察 |
|---|---|---|
| 客队名称 | Lyon / 178 | Olympique Lyonnais / 1649，同队 shortName=Lyon |
| 开球 UTC | 2026-10-25 19:45 | 2026-10-26 19:30 |
| 北京时间赛日 | 10 月 26 日 | 10 月 27 日 |
| 状态、90 分钟比分 | 完赛，2–0；比分口径未声明 | finished，normaltime 2–0 |

里昂名称绑定现可从原文重算，**赛事身份仍不合格**。时间相差 23 小时 45 分钟，
跨北京时间赛日，不能用“都在后续预测之前”来免除赛事身份与窗口日期校验。

重新通过项目 Chrome 取得巴黎官网单场主响应，保存原文字节、散列及本次观察时间。
官方固定赛事 ID `9y0jiudiqn2ra8svc97hafbis`，本地 ID 99970；
当前原生 `timeUtc` 与 typed `matchStartDateTime` 均为 10 月 26 日 19:30 UTC，
显式 `overriddenOptaKickOff=2026-10-26T20:30:00`。

该证据表明官方当前时间与 Sofascore 一致，但没有原文明确把 Understat 的
10 月 25 日 19:45 与新时间绑定为同一固定赛事的修订。旧 URL 中的日期、
相同比分及球队名称均不构成完整迁移证明。追加记录
`source_conflict_observation` 仅保全官方当前观察，`verified=false`，
不进入身份、叶、特征或预测消费。

已记录四项复查：赛事 ID 与双方身份、比赛状态、赛程时间、页面原生结构。
实际重新尝试身份追加得到 `native_mapping_kickoff_conflict`，事务回滚，
未追加合格身份或叶。原始响应、时间、旧新冻结及赛程 SoT 保持原样。

本次官网取得 200 原文不代表 Sofascore API 403 已解除，没有绕过访问限制。
其他未定位到合法原生赛事 ID 的页面探针只作失败诊断，未认定“没有真实数据”。

## 当前准入状态

法甲只读覆盖：合格身份记录 4 份（其中两份属于同一新增历史比赛，不能算四场），
合格 xG 叶 1 条、90 分钟赛果叶 1 条、历史特征 5 条。
中文目标身份通过，四维相对 xG 仍各为 0，模型门返回 `model_manifest_missing`。

剩余条件：有原生旧新事件绑定的时间迁移证据、双队完整捕获窗口与联赛分母、
球员/首发/伤停分钟/战术/负荷证据，以及四阶段训练谱系和严格隔离同日的
expanding walk-forward 验收。没有激活模型或生成、发布预测。

完整账本恢复门另有此前已定位的两条旧消费空引用缺口；
本次没有改旧账本、解除隔离或把证据保全结果冒充生产恢复通过。

## 验证与保全

专项 72 项通过，另新增的完赛补证/时间冲突拒绝两项通过。
独立核心环境全量回归 **1,691 项，0 失败、0 错误、1 跳过**，测试主体
281.341 秒，完整回归步骤 284.572 秒。结构、正式/兼容 CLI 及 API 模块入口
均通过；临时交付副本自动删除。结果见证据目录 `final_verification/`。
源码职责索引、维护入口和原生事实/来源适配/特征协议已同步。

独立复读确认旧英文身份、旧冻结、中文身份及中文冻结的引用散列不变，
新历史冻结与五项特征闭包有效。对照前批基线的 **3,563 个受保护文件均未变化**。
真实原生闭包保全通过：10 批来源、2,062 条观察事实、4 份身份、2 条原生叶及
5 条特征；`model_qualification_authorized=false`。
本次账本精确增加一条赛果叶、一条 xG 叶和五条特征，模型激活与预测发布均保持 0。
已删除两份临时探针、六个源码缓存目录及七份重复页面/投影；
保留定位失败原文及四项复查记录。未删除工作区外的既有检查证据。

证据目录：`production_time_mapping_2026-10-30/`。

- `qualified_history.json`：本次实际网络响应、双源身份、赛果/xG 叶与冻结引用。
- `qualified_features.json`：五项实际重算值、参数及完整收据。
- `official_time_observation.json`：官方当前赛程观察、原文对象与入账引用。
- `remaining_time_conflict.json`：里昂别名重算、旧新时间和四项复查结论。
- `final_coverage.json`：分阶段只读覆盖及模型阻断原因。
- `final_reverification.json`、`protected_data_verification.json`：冻结/闭包与数据保护核对。
- `native_closure_verification.json`、`qualification_write_audit.json`：真实闭包保全与追加计数。
- `capture_failures.json`、`strasbourg_psg.raw`：未定位赛事的失败诊断和原始响应。
- `cleanup.json`：缓存与临时产物清理记录。
- `final_verification/`：独立交付副本及核心环境全量验证。
