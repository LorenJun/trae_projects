# FotMob 历史xG与方向来源路由

2026-11-02 用户授权验证五联赛三赛季全量覆盖，并迁移方向模型历史来源。
当前实际来源以 `app/cli.py direction-model-status --json` 为准。
本批五联赛均已选择 `fotmob`，切换后真实联网刷新通过；模型激活记录仍为0，
正式CLI的 `NO_GO` 指生产资格尚未通过，不表示历史来源刷新失败。
覆盖与训练的最终证据分别保存在工作区
`fotmob_full_history_2026-11-02/audit.json`、
`fotmob_direction_training_2026-11-02/summary.json`、
`fotmob_direction_runtime_audit_2026-11-02.json`。

本批原文全量覆盖3,950场，15个联赛/赛季分组均通过；
两季2,199场中的合格训练1,901场，冷启动排除289场、北京同日排除9场。
2026/27可回溯294场是仅特征诊断分母，不能混称此前258场真实三盘研究结果。
赛季列表4506360多记一秒的记录经双方、比分与两个比赛UTC字段核实后
单条纠错，原队列、原失败、原始/更正时间和来源散列均保留。
其他时间冲突仍阻断，不设置通用时间容差。
独立12特征逐日诊断137/294（46.60%），无三盘验收分母，不证明准确率提升。
最终独立审计通过1,901场特征（误差0）、99日期折/294目标模型重拟合，
以及五联赛隔离未来候选执行；未授予LIVE或生产发布资格。

采集读取 FotMob 官方联赛赛季页的固定赛事队列和原生比赛页；
xG 取 `Periods.All` 公布的双方 `expected_goals`，射门级求和只作诊断。
原文字节、SHA256、UTC采集时间、原生联赛/赛事/球队ID、开球时间、主客顺序、
比分和状态共同复核。比分标为 `provider_unspecified`，不冒称独立90分钟证明。
未开赛、取消和判罚赛事单列，不纳入正常完赛训练分母。

入口：

```bash
../.venv/bin/python3 -B scripts/capture_fotmob_history.py \
  --output /absolute/path/to/coverage --workers 4
../.venv/bin/python3 -B scripts/capture_fotmob_history.py \
  --output /absolute/path/to/coverage --audit-only
../.venv/bin/python3 -B scripts/train_fotmob_direction_models.py \
  --coverage-dir /absolute/path/to/coverage --output /absolute/path/to/new_training --connect
../.venv/bin/python3 -B scripts/audit_fotmob_runtime.py \
  --training-dir /absolute/path/to/new_training --output /absolute/path/to/audit.json
```

训练入口先复读全部原文与固定分母；不足全量则阻断接线。
2025/26 与2026/27重算各自赛季窗口，2024/25留作覆盖存档。
保持既有12特征、旧季权重 `.25`、L2 `.15`、180步和五联赛独立拟合。
逐日扩展训练排除目标北京日当天及之后标签；最终模型不能反测训练截止日前目标。
历史诊断分母与真实三盘、线上冻结分母分列，不倒签历史赛前可用时间。

旧 Understat 球队绑定通过同联赛、相同UTC时间、双方与比分一致的多个赛事
迁移至 FotMob 原生ID。显式别名用于对齐赛事名称，不根据名称猜ID，
不以两站xG相等作为身份条件，不混合两站训练序列。
五联赛路由在同一事务内追加，保留旧路由引用；不会创建 `model_activation`。
路由、训练候选、执行指纹与独立线上验收分别记录。

`domain.direction_runtime.refresh_history` 根据实际选择路由分发。
FotMob 刷新取得最新官方赛程，重新核验已完成赛事不可变原文；
新完赛或时间、比分、身份变更的赛事必须取得新原文。
失败不回退旧赛程、不登记刷新成功；HTTP拒绝与访问验证保持阻断。
`calculate_runtime` 同时复核目标原生ID、双方、开球时间与最新赛程。
独立审计从不可变原文复算全量特征、逐日模型及全部未来联赛候选入口。

来源接线不等于模型已获生产资格：真实三盘、当前字段匹配、严格时间隔离、
风险与比分分布、线上冻结验收等既有门仍保留。
2026-11-02 新增真实三盘与同比分候选 `independent_league_market_score_training_v1`，
输入版本为 `direction_market_score_window_v1`。固定27项：
原12项历史特征、9项真实三盘特征、6项同比分/总量均衡特征。
欧赔采用固定power去抽水，数学层为 `log(市场先验)+标准化基本面残差`；
亚盘读取原文让球数值/文本并统一水位，大小球读取真实线与双边水位。
同比分特征为独立Poisson的0–0、1–1、2–2、3–3及以上尾部、
总平局质量和总量×实力差；λ只由严格前日历史推导，不读取目标比分。
尾部不代表比分产品已经完成相关进球或比分分布验收。

入口：

```bash
../.venv/bin/python3 -B scripts/train_fotmob_market_score_models.py \
  --history-dir /absolute/path/to/fotmob_training \
  --bindings /absolute/path/to/verified/predictions.json \
  --snapshots /absolute/path/to/audited_inputs.json.gz \
  --output /absolute/path/to/new_market_score_training
../.venv/bin/python3 -B scripts/audit_fotmob_market_score.py \
  --training-dir /absolute/path/to/new_market_score_training \
  --history-dir /absolute/path/to/fotmob_training
```

训练入口复读不可变FotMob原文批次与历史行，按已有迁移ID、精确开球时间、
主客顺序、日期与赛果绑定已核验澳客快照；任何未绑定场次单列。
不将纯xG旧季样本补作市场训练；同联赛前日三盘样本少于20场时，
历史诊断明确使用真实市场先验，不伪称执行了残差模型。
`--connect`还要求同分母命中、NLL和Brier优于两基线，未通过则保留原路由；
即使通过也只选择无生产资格候选，不创建激活记录。
正式候选推理与收据重算均消费冻结三盘；缺一盘仍阻断。

最终本批257/294场可绑定三盘，37场未绑定，其中3场精确开球时间冲突单列。
共同分母旧xG117/257、新候选119/257、市场138/257；新候选平局7/63，
误报20场，NLL1.106323、Brier0.648680均劣于两基线。
因此未替换当前12特征执行路由。该研究使用历史观测盘口，
不是线上赛前冻结验收，也不证明65%目标达成。
最终结构化结果在工作区 `fotmob_market_score_verified_2026-11-02/`。
独立审计257行、88个联赛日期折及五联赛冻结收据通过；
缺三盘和当前盘口主客错配都保持阻断，未改变原路由或激活数量。
FotMob 网站公开页面的自动服务及系统性使用声明已记录在迁移报告；
技术接线不代表提供方授予长期使用许可。
