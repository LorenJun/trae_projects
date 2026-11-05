# 平局消融与统一候选仲裁研究入口

研究入口仍是 `app/cli.py replay-latest-accuracy`，每场实际调用正式
`predict-match`，在隔离目录注入不可变盘口并禁止联网与写回。
正式实时预测必须刷新三盘，不能用本页的历史输入代替实时盘口。

## 模型消融

```bash
../.venv/bin/python3 -B app/cli.py replay-latest-accuracy \
  --inputs <research_inputs.json.gz> --output <新目录> --disable-model elo
```

可选组件为 `poisson`、`dixon_coles`、`elo`、`glicko`、
`logistic_regression`、`random_forest`、`xg`、`bayesian`、`expert`。
每次融合前停用目标权重并归一化其他权重，随后重新执行全部下游处理。
`fusion_component_audit.active_components` 是实际执行证据；
动态权重建议本身不代表停用后实际权重。
`ensemble` 默认已退役，意甲逻辑回归已退役，不能将这些无效干预算作新增收益。

## 后验来源消融

```bash
../.venv/bin/python3 -B app/cli.py replay-latest-accuracy \
  --inputs <research_inputs.json.gz> --output <新目录> --disable-source review_learning
```

可选来源为 `historical_market_similarity`、`review_learning`、
`match_intelligence`、`totals_market`、`market_movement`、
`outcome_temperature_calibration`、`league_direction_guard`、
`final_direction_arbitration`、`draw_market_confirmation`。
同一来源跨阶段的账本1X2概率与方向贡献全部停用，原始情报、比分与大小球入口继续执行，
以测量该后验贡献对完整最终输出的影响。
账本记录 `research_source_disabled`，执行清单记录干预参数。

## 统一候选仲裁

```bash
../.venv/bin/python3 -B app/cli.py replay-latest-accuracy \
  --inputs <research_inputs.json.gz> --output <新目录> --candidate-arbitration
```

仅研究worker替换为 `CandidateArbitrationLedger`；正式实时预测使用原始
`AdjustmentLedger`。同方向概率调整沿用原账本，获授权的翻边请求先收集。
同一来源只保留一个候选，已实际贡献概率的来源不能再次贡献方向。

在最终平局门槛复查之后、比分装配之前，先检查经验锁及原账本预算。
已有联赛门槛合格的最终平局规则优先；其他候选按预算投影后方向优势比较，
弱于当前保留方向的候选不提交。最后通过原账本提交一次。
这是固定的研究优先级假设，并非训练过的独立证据评分。
没有清空 `flip_target`；提交后再次跨方向仍会被原账本拦截。
完整候选、预算探测及最终提交见 `context_applied.candidate_arbitration`。

## 证据与验收

每组必须使用同一输入、主客身份、比赛日和三盘门，读取历史数据严格早于比赛日，
隔离同日标签。模型消融核实实际组件缺席；来源消融核实该来源没有accepted贡献。
统计按最终正式方向计命中，概率误差仍使用真实概率，方向与argmax不同不能交换概率。

同时报告平局召回、精确率、误报、总体命中、NLL、Brier，并列联赛与日期切片。
赛后重抓数据只允许机制研究，不允许用于生产训练或发布赛前实战增益。
重复使用同一历史队列的最优实验不能自动晋升；生产概率与规则变更仍需
联赛独立、严格同日隔离的认证赛前expanding walk-forward验收。
