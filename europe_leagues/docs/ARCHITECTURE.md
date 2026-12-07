# 足球预测系统架构设计说明书

> 文档状态：当前架构
>
> 最后更新：2026-11-12
>
> 适用范围：`europe_leagues/` 正式预测、数据持久化、赛果闭环与自动调度
>
> 当前机器事实源：`.okooo-scraper/runtime/prediction_sot.sqlite3`（schema v5）
> 当前运行模式：`sqlite_primary`，`machine_sot=true`

本文件按当前代码实现描述系统，不保留已经退出正式链路的历史设计。代码与文档出现
差异时，以 `app/cli.py`、`enhanced_prediction_workflow.py`、
`storage/sot_persistence.py` 和 `storage/sot_store.py` 的运行语义为准。

相关文档：

- [项目当前状态](PROJECT_STATE_CURRENT.md)
- [当前预测流程](PREDICTION_FLOW_CURRENT.md)
- [调度器现状](SCHEDULER_CURRENT.md)
- [闭环工程设计](loop_engineering_design.md)
- [源码布局](SOURCE_LAYOUT.md)
- [文档导航](INDEX.md)
- [盘口知识管理](KNOWLEDGE_MANAGEMENT.md)

---

## 1. 架构目标

系统围绕一条可审计闭环构建：

> 真实数据采集 → 输入冻结 → 模型推理 → 风险与发布门禁 → 冻结持久化 →
> 赛果回填 → 准确率与复盘 → 受控学习

架构必须同时满足以下不变量：

1. **真实盘口优先**：正式结论必须具备实时刷新的欧赔、亚盘和大小球终盘。
2. **时间因果安全**：训练、回放、RAG 和相似盘只能读取严格早于比赛时间的证据。
3. **输入可重现**：一次推理所用输入先冻结并绑定，发布时复核输入快照及消费回执。
4. **预测不可变**：正式预测按版本冻结，SQLite 触发器禁止原地更新。
5. **质量缺口隔离**：证据不充分的数据可保留审计，但不得进入正式结论和学习链。
6. **联赛独立建模**：公共推理骨架复用，联赛参数、规则和校准保持独立。
7. **机器事实单一**：SQLite 是 machine SoT；JSON/Markdown 只承担证据、兼容展示和回滚导出。
8. **闭环故障隔离**：复盘学习和观测异常不能破坏 nightly 正式预测主任务。
9. **运行代码稳定**：长任务由代码版本守卫检测源码漂移，运行中禁止悄然换码。

---

## 2. 系统边界与分层

```mermaid
flowchart TB
    subgraph Entry["入口与接口"]
        COMPAT["prediction_system.py<br/>兼容/发现入口"]
        CLI["app/cli.py<br/>命令定义与分发"]
        DP["domain/predictor.py<br/>DomainPredictor"]
        COMPAT --> CLI --> DP
    end

    subgraph Acquisition["采集与身份"]
        SCHEDULE["赛程与 MatchID"]
        LIVE["domain/live.py<br/>实时盘口刷新"]
        INTEL["球队、阵容、伤停、xG 情报"]
        MANIFEST["证据 manifest / 输入快照"]
    end

    subgraph Engine["预测编排"]
        EP["EnhancedPredictor"]
        INF["InferencePipelineService"]
        MODEL["Poisson / Dixon-Coles / Elo<br/>多模型融合"]
        STRATEGY["league_strategies/<br/>联赛独立策略"]
        POST["后处理 / RAG / 投注决策"]
    end

    subgraph Gates["发布门禁"]
        SNAP["输入快照门"]
        MARKET["三盘质量门"]
        RISK["风险审查门"]
        RECEIPT["推理消费回执门"]
        PUB["publication 综合门"]
        TIME["持久化时间门"]
    end

    subgraph Persistence["持久化与事实源"]
        FACADE["SotPersistenceFacade"]
        DB["prediction_sot.sqlite3<br/>schema v5"]
        OUTBOX["outbox_events"]
        EXPORT["JSON / Markdown<br/>证据与回滚导出"]
    end

    subgraph Feedback["赛后闭环"]
        RESULT["赛果同步与版本化"]
        ACC["准确率 / 复盘"]
        LOOP["SYNC → REVIEW → GATE"]
        RAG["RAG / 学习乘数"]
    end

    subgraph Knowledge["只读知识管理"]
        COMPILER["football_llmwiki 编译器"]
        VAULT["内容寻址证据 / 模式 / 案例"]
        QUERY["cutoff-safe 查询与人工解读"]
    end

    DP --> EP
    SCHEDULE --> LIVE --> EP
    INTEL --> EP
    MANIFEST --> EP
    EP --> INF --> MODEL
    INF --> STRATEGY --> POST
    POST --> SNAP --> MARKET --> RISK --> RECEIPT --> PUB --> TIME
    TIME --> FACADE --> DB
    FACADE --> OUTBOX --> EXPORT
    DB --> RESULT --> ACC --> LOOP --> RAG
    RAG --> EP
    DB -.只读主读.-> COMPILER
    RESULT -.team SoT复核.-> COMPILER
    COMPILER --> VAULT --> QUERY
```

| 层 | 主要模块 | 边界 |
|---|---|---|
| 入口层 | `prediction_system.py`、`app/cli.py` | 前者只做兼容转发；`FORMAL_COMMANDS` 和解析器是 CLI 真相。 |
| 接口层 | `domain/predictor.py` | 对调用方提供稳定预测接口，屏蔽引擎内部装配。 |
| 采集层 | `collectors/`、`domain/live.py`、`okooo_*.py` | 赛程、身份、欧赔、亚盘、大小球、凯利及球队情报采集。 |
| 模型层 | `ml_prediction_models.py`、`models/` | 基础模型和融合概率，不负责发布资格判断。 |
| 领域层 | `domain/` | 推理阶段、联赛策略、概率校准、比分、风险、质量门、RAG 和写回。 |
| 编排层 | `enhanced_prediction_workflow.py` | 单场正式链的顺序、输入冻结、门禁和持久化协调。 |
| 存储层 | `storage/sot_store.py`、`storage/sot_persistence.py` | SQLite schema、事务、幂等、冻结、outbox、主读和证据导出。 |
| 闭环层 | `result_manager*.py`、`harness/` | 赛果版本、准确率、复盘、学习乘数快照与回滚。 |
| 调度层 | `daily_auto_predict.py`、`run_*predict.sh` | nightly、临场任务、预算、重试、发送与代码版本守卫。 |
| 展示层 | `feishu_*.py`、`presentation/` | 消费已发布结果，生成卡片、网页和截图，不重算结论。 |
| 知识层 | `../football_llmwiki/` | 只读编译事实、规则和历史复盘；提供模式/案例检索，不回写 SoT、不参与在线调权。 |

---

## 3. 正式单场预测时序

`predict-match` 的真实调用入口为：

```text
prediction_system.py
  -> app/cli.py
  -> DomainPredictor
  -> EnhancedPredictor.predict_match()
```

```mermaid
sequenceDiagram
    participant C as app/cli.py
    participant D as DomainPredictor
    participant E as EnhancedPredictor
    participant L as LiveRefreshService
    participant F as Frozen Inputs
    participant I as InferencePipelineService
    participant P as Postprocess / RAG
    participant G as Publication Gates
    participant S as SotPersistenceFacade
    participant DB as SQLite machine SoT

    C->>D: predict-match 参数
    D->>E: predict_match(...)
    E->>L: 刷新身份与三盘
    L->>S: record_raw_capture()
    S->>DB: raw_captures 追加
    L-->>E: 实时盘口、时间、来源证据
    E->>F: freeze_run_inputs() + bind_snapshot()
    E->>I: run(冻结输入、模型、联赛策略)
    I-->>E: 概率、比分、大小球、诊断
    E->>P: 投注决策、RAG、结果装配
    E->>G: 快照门 → 三盘门 → 风险门
    G->>G: 消费回执门 → publication 门
    alt 任一门失败
        G-->>E: prediction_blocked
        E->>S: record_blocked_prediction()
        S->>DB: blocked_prediction_audits / quality_events
    else 全部门通过
        G-->>E: publication qualified
        E->>S: 持久化时间门 + record_prediction_entry()
        S->>DB: market_snapshot + frozen prediction + outbox
        DB-->>E: prediction version / receipt
    end
    E-->>C: 正式结果或明确阻断结果
```

### 3.1 输入准备

输入准备不是简单读取缓存，而是完成以下工作：

- 核验赛事身份、主客队、联赛和 MatchID；
- 强制刷新最新盘口，记录来源时间和抓取时间；
- 采集欧赔、亚盘、大小球及必要的凯利/公司明细；
- 组装球队实力、近期状态、阵容、伤停、多线负荷等上下文；
- 生成或校验 manifest、feature evidence 和输入来源链；
- 将原始采集立即追加到 `raw_captures`，即使后续预测被阻断也保留证据。

访问验证、滑块或反爬导致的抓取失败必须显式阻断，不能退化为缓存盘口继续发布。

### 3.2 输入冻结与推理

`storage/frozen_inputs.py` 为一次运行建立隔离输入视图：

- `freeze_run_inputs()` 固化本次输入；
- `bind_snapshot()` 将后续读取绑定到同一快照；
- 推理完成或失败后释放绑定；
- 发布门再次校验快照完整性，防止推理前后证据漂移。

`InferencePipelineService.run()` 负责领域推理，主要阶段包括：

1. 球队实力、近期状态和主客场上下文；
2. λ 与比分联合分布；
3. Poisson、Dixon-Coles、Elo/Glicko、xG 及其他子模型融合；
4. 欧赔、亚盘、大小球市场信号提取与校准；
5. 联赛独立策略和 cutoff-safe 历史校准；
6. 方向、比分、大小球联合一致性；
7. 三轴研判、爆冷信号、盘口真伪与风险诊断。

模型输出只是候选结果。没有通过发布门禁时，不得把候选概率包装成正式预测。

### 3.3 后处理

推理后依次完成：

- `apply_betting_decision()` 生成投注与风控策略；
- RAG 检索严格执行 `source_date < match_date`；
- 历史变盘桶仅在样本数 `>=3` 且历史错失率 `>=45%` 时参与调权；
- `PredictionPostprocessService` 组装统一结果结构；
- 结果保留模型结论、盘口结论、综合结论和应对策略；
- `market_review_snapshot` 记录欧赔、亚盘、大小球变化与欧亚一致/背离。

---

## 4. 发布与持久化门禁

正式发布采用逐层收紧，不允许上层短路绕过底层校验。

| 门禁 | 核验内容 | 失败语义 |
|---|---|---|
| 身份门 | 联赛、队伍、MatchID、比赛时间的唯一映射 | 阻断并记录身份质量事件 |
| 输入快照门 | 冻结输入、manifest、特征证据、来源链完整 | 阻断，不持久化正式结论 |
| 三盘质量门 | 欧赔终盘、亚盘终盘、大小球终盘、实时刷新状态 | 清空正式结论，转存 `blocked_shadow_prediction` |
| 风险审查门 | 风险结构、冷门提示、应对策略和 schema | 阻断发布 |
| 消费回执门 | 推理实际消费了已冻结且获准的输入 | 阻断发布 |
| publication 门 | 时间、过期、联合分布、market chain、manifest 等综合资格 | 阻断发布 |
| 持久化时间门 | `as_of_time` 与比赛时间满足因果约束 | 仅审计，不冻结预测 |

三盘门由 `domain/market_quality.py` 执行。任一市场缺失时：

```text
prediction_blocked = true
persist = false
正式结论字段清空
候选模型输出迁入 blocked_shadow_prediction
阻断原因写入审计与隔离记录
```

阻断记录不是正式预测，也不能被训练、回放、RAG、准确率或展示渠道误读。

`domain/publication.py` 的综合资格检查还覆盖：

- 比赛身份与证据时间；
- 输入是否过期；
- 联合概率分布是否合法；
- market chain 是否完整；
- manifest 与风险结构是否符合协议；
- 推理输入消费回执是否与冻结快照一致。

---

## 5. Machine SoT 与数据模型

### 5.1 当前事实源

正式机器事实源为：

```text
.okooo-scraper/runtime/prediction_sot.sqlite3
```

当前 schema 为 v5。`.okooo-scraper/runtime/sot_state.json` 记录运行模式，
当前状态为：

```text
mode = sqlite_primary
machine_sot = true
```

`storage/sot_persistence.py` 提供 `SotPersistenceFacade`，是在线写入和归档主读门面；
`storage/sot_store.py` 负责 schema、WAL、外键、事务、幂等和冻结约束。

### 5.2 核心表

| 表 | 作用 |
|---|---|
| `schema_metadata` | schema 版本与数据库元信息 |
| `migration_runs` | 历史迁移和切换执行记录 |
| `source_snapshots` | 来源文件/载荷的哈希与投影状态 |
| `matches` | 规范化赛事身份 |
| `raw_captures` | 采集后立即追加的原始证据 |
| `legacy_source_records` | 历史 JSON/Markdown 来源记录 |
| `market_snapshots` | 按时间追加的结构化盘口快照 |
| `prediction_versions` | 不可变预测版本 |
| `blocked_prediction_audits` | 阻断候选与原因 |
| `results` | 当前有效赛果 |
| `result_versions` | 赛果版本和冲突审计 |
| `quality_events` | 质量门事件 |
| `quarantine_records` | 证据不足或冲突数据隔离 |
| `outbox_events` | 与冻结事务同提交的待导出事件 |
| `export_manifests` | JSON/Markdown 证据导出清单 |

`prediction_versions` 由数据库触发器禁止 UPDATE。修正预测必须创建新版本，不能覆盖
已冻结版本。`freeze_prediction` 与 `prediction.frozen` outbox 事件在同一事务提交，
避免“数据库已写、导出事件丢失”。

### 5.3 SoT 状态机

```mermaid
stateDiagram-v2
    [*] --> shadow
    shadow --> dual_write: 候选库通过迁移与硬门
    dual_write --> sqlite_primary: 双写对账通过
    sqlite_primary --> json_rollback: 回滚演练/故障切换
    json_rollback --> sqlite_primary: 重建、核验、重新切换
    dual_write --> shadow: 对账失败
```

| 状态 | 读路径 | 写路径 | 用途 |
|---|---|---|---|
| `shadow` | JSON/Markdown | 原路径 + SQLite 影子投影 | 迁移前验证 |
| `dual_write` | 原主读 | 原路径与 SQLite | 逐条对账 |
| `sqlite_primary` | SQLite | SQLite 事务 + outbox 导出 | 当前正式状态 |
| `json_rollback` | 回滚导出 | 受控兼容路径 | 灾备演练 |

`scripts/manage_sot_cutover.py` 的切换硬门包括：

1. SQLite `quick_check`；
2. 外键检查；
3. schema 版本；
4. 来源记录数量；
5. 冻结预测约束；
6. 赛果冲突；
7. 归档键一致性；
8. 非赛果字段一致性。

### 5.4 JSON 与 Markdown 的定位

JSON/Markdown 已不再承担 machine SoT：

- JSON 用于原始证据、跨系统交换和回滚导出；
- teams Markdown 用于人工阅读、赛程展示和兼容写回；
- `MEMORY.md` 与 RAG 是受控学习材料，不是赛事事实主库；
- `storage/archive.py` 在 `sqlite_primary` 下从 SQLite archive view 主读。

任何模块不得因为 Markdown 中存在一行预测，就绕过 SQLite 查询和发布资格。

---

## 6. 写入接点与事务边界

`SotPersistenceFacade` 已接入四条在线路径：

| 接点 | 调用位置 | 写入内容 |
|---|---|---|
| 原始采集 | `domain/live.py` | `raw_captures`，按采集时间追加 |
| 阻断预测 | `domain/persistence.py` | blocked audit、质量事件、隔离原因 |
| 正式预测 | `result_manager_archive.py` | 赛事、盘口、冻结预测、outbox |
| 赛果 | `result_manager_ratings.py` | result 版本、冲突检测、评级关联 |

`record_prediction_entry()` 只有在盘口快照合格且存在可信 `as_of_time` 时才冻结预测；
否则按 `audit_only` 写入阻断审计。正式预测事务至少保证：

```text
match identity
  + qualified market snapshot
  + immutable prediction version
  + prediction.frozen outbox event
```

同时成功或同时回滚。

outbox 消费负责证据导出，成功后写 `export_manifests` 并把事件标记为 done。
导出失败不撤销已冻结预测，但必须保留 pending/failed 状态供重试和告警。

---

## 7. 数据隔离策略

历史迁移中的 286 项是**质量问题记录数，不是 286 场比赛**：

| 类型 | 数量 | 处理 |
|---|---:|---|
| 缺 `as_of_time` | 168 | 无法证明赛前性，隔离 |
| 三盘不完整 | 75 | 不满足正式市场门，隔离 |
| 缺 teams MatchID | 33 | 身份链不完整，隔离 |
| 缺 external MatchID | 2 | 外部身份不可核验，隔离 |
| 赛果冲突/不足 | 8 | 不进入正式赛果与准确率 |
| **合计** | **286** | 保留证据，默认查询排除 |

隔离记录禁止进入：

- 正式预测结论；
- 模型训练和参数拟合；
- replay/backtest；
- RAG 和历史相似盘调权；
- 正式准确率；
- 面向用户的稳定结论。

只有补齐真实、可独立验证的来源证据，并重新通过身份门、时间门、三盘门、对账门和
切换硬门，才允许解除单项隔离。不得伪造时间戳或用推定数据补齐。

---

## 8. 写回边界

### 8.1 SoT-backed 赛事

以下赛事支持完整兼容写回：

- `premier_league`
- `la_liga`
- `serie_a`
- `bundesliga`
- `ligue_1`
- `world_cup`

正式机器记录先进入 SQLite；通过 outbox/导出链同步人工可读证据、归档和受控学习材料。

### 8.2 archive-only 赛事

其他欧战、杯赛、友谊赛或未登记赛事使用 `archive_only`：

- 保留正式 SQLite 归档和赛果同步登记；
- 可刷新准确率；
- 不写联赛 teams Markdown、滚动 MEMORY 或联赛 RAG；
- 不把临时赛事行为扩散到五大联赛策略。

### 8.3 足彩 14 场

`predict-fourteen-issue` 每场必须：

- 强制刷新最新盘口；
- 显式 `persist=False`；
- 不污染单场正式预测库；
- 整期产物按 14 场自己的冻结和发送协议管理；
- 遇到访问验证或三盘缺失时阻断对应场次，不使用陈旧缓存代替。

---

## 9. 赛果与复盘闭环

```mermaid
flowchart LR
    A["赛果抓取/人工确认"] --> B["身份与版本冲突检查"]
    B --> C["results + result_versions"]
    C --> D["准确率重算"]
    D --> E["复盘与 market_review_snapshot"]
    E --> F["历史桶 / RAG 标签"]
    F --> G["learning multipliers 候选"]
    G --> H["快照与 GATE"]
    H -->|通过| I["后续预测读取"]
    H -->|失败| J["回滚乘数/保留审计"]
```

赛果写入使用版本与并发冲突检测，避免多个回填任务互相覆盖。闭环读取默认来自 SQLite，
并继续执行 cutoff 约束。涉及盘口复盘的 RAG 条目必须带
`review-market-movement-correction` 标签。

`harness/loop.py` 的正式顺序为：

```text
SYNC → REVIEW → GATE
```

- `SYNC`：同步新赛果和必要统计；
- `REVIEW`：生成复盘、错失归因和学习候选；
- `GATE`：检查样本、方向、准确率和稳定性，决定接受或回滚。

`config/loop_policy.json` 当前启用 `enforce=true`。三个阶段均采用
`continue_on_failure`，异常写入 `LoopReport`，但不阻断 nightly 的正式预测。
学习乘数应用前后都有快照，失败时可回滚；LoopReport 保留最近 60 份。

### 9.1 LLMWiki 只读知识层

运行时 RAG 与 LLMWiki 分属不同边界：

- RAG 是正式推理的受控输入，必须执行 cutoff、新鲜度和模型迁移预算；
- LLMWiki 是离线研究和解释层，只读主库、team SoT、结构化复盘及规则文档；
- Wiki 的回顾模式不会自动写回 RAG、模型概率、联赛策略或生产配置；
- `raw/` 使用内容寻址且只追加，生成页由 manifest 记录散列，人工解释只写
  `annotations/`；
- 同场多版本保留追溯，但统计只选择一个证据版本；
- 预测模式查询同时执行知识可用时间和比赛日期 cutoff，并重新计算选择集分布。

LLMWiki 的失败不会破坏 nightly，但陈旧或损坏的 Wiki 必须拒绝查询，不能继续使用旧聚合。
完整管理契约见 [KNOWLEDGE_MANAGEMENT](KNOWLEDGE_MANAGEMENT.md)。

---

## 10. 自动调度

### 10.1 Nightly

`daily_auto_predict.py` 的 nightly 模式：

1. 读取赛程并按全局 kickoff 排序；
2. 先运行 `SYNC → REVIEW → GATE`；
3. 复核比赛仍未开赛；
4. 执行实时采集和正式预测；
5. 按联赛组织交付；
6. 回填当轮 `PREDICT` 运行信息；
7. 发送卡片/网页并记录交付状态。

闭环异常被隔离，盘口、身份或发布门失败则阻断对应预测。

### 10.2 Prematch

prematch 任务按配置在开球前约 50 至 70 分钟进入候选窗口，并使用：

- 跨轮预算；
- 访问优先级；
- 未开赛复核；
- 实时盘口强制刷新；
- 独立 delivery worker；
- 失败重试和明确阻断原因。

调度器不拥有模型逻辑，也不能放宽发布门。它只选择“何时、哪些比赛”调用正式链。

### 10.3 代码版本守卫

`runtime/code_version.py` 在长任务启动时记录代码版本。运行期间若源码发生漂移，
守卫拒绝将混合版本结果视为已验证正式产物。全量回归和长跑任务期间同样要求保持
源码指纹稳定。

---

## 11. 并发、幂等与故障语义

### 11.1 幂等键

- `match_id` 唯一标识赛事；
- 盘口快照按来源时间追加，不覆盖历史；
- 预测以 match + version 冻结；
- 赛果通过 result version 处理并发；
- outbox 通过事件标识和状态重复消费；
- 来源投影通过 source hash 判断重建或更新。

### 11.2 故障分类

| 故障 | 系统行为 |
|---|---|
| 访问验证/抓取失败 | 阻断预测，保留失败证据 |
| 身份不唯一 | 隔离，不猜测 MatchID |
| 三盘缺失 | `blocked_shadow_prediction`，不发布 |
| 输入过期/时间非法 | audit-only，不冻结 |
| publication 不合格 | 阻断并记录具体 gate |
| SQLite 事务失败 | 整体回滚，不产生半冻结预测 |
| outbox 导出失败 | 正式记录保留，事件待重试 |
| 赛果并发冲突 | 生成冲突审计，不静默覆盖 |
| RAG/闭环异常 | 隔离并报告，不阻断 nightly 预测 |
| 代码版本漂移 | 当前运行结果不得标记为已验证 |

### 11.3 缓存

缓存只是性能层，不是事实源：

- 读取历史/RAG 前必须做新鲜度检查；
- 实时预测不得用陈旧盘口缓存替代强制刷新；
- SQLite 投影必须幂等 upsert 或按来源清理后重建；
- 重建后必须重算摘要并对账，防止统计漂移。

---

## 12. 配置与可观测性

关键配置和状态来源：

| 路径 | 用途 |
|---|---|
| `.okooo-scraper/runtime/sot_state.json` | SoT 模式与 machine_sot 标记 |
| `config/loop_policy.json` | 闭环阶段、失败隔离与 GATE 策略 |
| `domain/constants.py` | 通用领域阈值 |
| `domain/league_strategies/` | 联赛独立规则 |
| `runtime/paths.py` | 运行目录和赛季路径 |
| `runtime/code_version.py` | 代码指纹与验证状态 |

正式预测输出必须可观测：

- 概率分布；
- 模型结论、盘口结论和综合结论；
- 三盘质量状态；
- `market_review_snapshot`；
- 三轴、爆冷与资金风险信号；
- 应对策略；
- 输入快照、manifest 和消费回执状态；
- 发布/阻断原因；
- SQLite prediction version 与持久化回执。

展示层必须消费同一份已发布结果，CLI、网页和飞书不得各自重算或改写结论。

---

## 13. 扩展规则

### 新增数据源

1. 在采集层实现结构化适配器；
2. 保留原始响应、来源 URL、抓取时间和内容哈希；
3. 映射到统一身份与市场 schema；
4. 接入 `raw_captures`；
5. 明确新鲜度、失败和访问验证语义；
6. 不得直接绕过门禁写 `prediction_versions`。

### 新增联赛

1. 注册联赛代码和身份映射；
2. 建立独立参数、基线、平局率和主客场策略；
3. 明确 `SoT-backed` 或 `archive_only`；
4. 补齐训练 cutoff、回放隔离和校准测试；
5. 接入调度和展示前先通过发布门及数据库契约测试。

### 新增模型或规则

1. 输出标准化概率或诊断，不直接持久化；
2. 声明使用的证据时间；
3. 通过联合分布和 publication 校验；
4. 用新赛季真实赛果滚动验证；
5. 禁止使用比赛日当天复盘摘要形成时间泄漏；
6. 规则只影响目标联赛，除非有跨联赛证据支持。

---

## 14. 验证基线与已知边界

截至 2026-11-11，SQLite machine SoT 正式切换后的验证结果：

- 全量测试：2250 passed，1 skipped，0 failed；
- 来源记录对账：1438 / 1438；
- 归档键对账：674 / 674；
- 非赛果字段差异：0；
- SQLite `quick_check=ok`；
- 外键错误：0；
- 非冻结正式预测：0；
- 文档一致性检查：71 份文档、1581 个链接、170 条 CLI，错误 0。

当前已知边界：

- 286 项历史证据缺口继续隔离，这是正确质量状态，不是未完成迁移；
- SQLite 已是 machine SoT，但 JSON/Markdown 导出仍需长期保留用于审计和灾备；
- 实战精度只能由严格 cutoff 的新赛季真实赛果滚动验证，历史 replay 不等价于上线提升；
- 外部站点访问验证可能阻断盘口采集，系统选择停止发布而不是降级猜测；
- 联赛模型仍按各联赛独立演进，不接受统一参数“一刀切”。

---

## 15. 架构结论

当前系统已经从“文件记录驱动的预测脚本”演进为以 SQLite schema v5 为机器事实源、
以冻结输入和不可变预测版本为核心、以多级发布门禁控制质量、以赛果版本和闭环护栏
驱动学习的可审计预测系统。

最重要的边界是：

1. 采集成功不等于可以发布；
2. 模型产出不等于正式预测；
3. 阻断审计不等于正式历史样本；
4. Markdown 展示不等于机器事实；
5. 回放提升不等于真实赛季提升；
6. 只有通过全部身份、时间、市场、风险、消费和持久化门禁的冻结版本，才是正式结论。
