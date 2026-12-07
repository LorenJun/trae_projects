# 英超清洗射门联合候选自动路由

2026-11-03 用户明确切换英超固定 `clean_joint` 分支。保持候选自动试运行，
`production_qualified=false`；历史复算不等价于线上赛前验收。

```sh
../.venv/bin/python3 -B app/cli.py enable-league-clean-shot-model --cutoff 2026-11-03 --json
../.venv/bin/python3 -B app/cli.py league-clean-shot-model-status --json
```

`daily_auto_predict.py → app/cli.py predict-match → enhanced_prediction_workflow.py`
先取得真实三盘和已刷新 FotMob 赛程/历史，执行已冻结的143组合及比分基线，
随后 `domain/league_clean_shot_runtime.py` 生成独立联合回执。交付时
`domain/league_trial_delivery.py` 重读授权、原方向、原比分和清洗联合回执，
离线复算后统一投影到胜平负、比分及大小球。公共对象、网页与卡片共用该结果。
当前交付还顺序执行欧亚配对/两档经验与分联赛大小球经验；
联合策略`v2`复现清洗矩阵后继续在它上面调权，不能用新方向另建比分形状。
清洗回执是上游基线，最终显示消费完整交付投影，见
[自动交付契约](LEAGUE_TOTALS_RUNTIME.md#可复用接线校验)。

五项特征固定为 `np_attack_edge`、`np_defense_edge`、`np_total_ratio`、
`eleven_total_ratio`、`tied_fraction`。原研究的岭回归、20场最低训练量、
`n/(n+40)` 收缩及方向/平局/总量位移上限保持一致；只用同联赛严格前日训练。
英超49场可用训练记录逐条复算窗口、基线概率和总量，再用BFGS复核新冻结模型。

历史旧赛季清洗事实冻结到不可变对象。当前赛季全部来自本次方向回执的
FotMob batch 原文，重新解析射门与进球/红牌时间线；目标北京日及之后赛事
排除，球队按真实同源ID取最多10场前日窗口。双方不足3场、原文缺失、
解析错误或新回执缺失时阻断联合交付，并记录具体原因。

三轴从同一个51×51比分矩阵输出。矩阵精确匹配清洗组合后的1X2边际和
期望总进球，比分为无条件绝对概率，首选方向与防守比分分列。
大小球四分之一盘口按拆分注计算半赢、半输和走水；报价用同公司真实终赔。
`goal_intensities` 在此路由表示矩阵主客进球期望，不能另作独立Poisson参数
重新生成大小球。其他联赛继续使用此前已选路由。

历史49场中，比分Top1/2/3为5/11/15（基线5/10/14），胜平负24/49，
大小球21/46；比分NLL从3.109431降至3.082461。小样本历史增益只支持试运行，
后续须以新比赛赛前冻结记录验收，不自动授予正式生产资格。

独立审计入口：`scripts/audit_league_clean_shot_runtime.py --cutoff <日期> --output <报告JSON>`。
它复算全部49场及拆分注分布，并在隔离账本冻结训练包，不修改自动路由。
