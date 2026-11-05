# 第141轮：目标市场邻域的联赛独立趋势NLL

真实三盘历史池1433场；完整目标258场。新增最高148/258，继承历史最高153/258；超过65%至少需要168命中。
固定58/122维，两核宽0.5/1.0，ridge0.3，截距L2为0.1。所有历史ID保留，按赛前欧赔clr距离和季节权重加权，不按目标赛果取邻居。
同联赛严格早于目标北京日；历史数和ESS均至少30且三类齐全方可拟合。局部均值、方差、NLL仅用历史权重；不足时原样保留真实market并公开原因。
目标label/比分/xG污染不得改变权重或预测；未独立校准的NLL概率不证明未来命中率。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_local141_compact_h0.5 | 119 | 46.1240 | 1.009648 | 0.604715 | 0.101810 | 8/39 |
| market_local141_compact_h0.5_market25 | 140 | 54.2636 | 0.960922 | 0.570299 | 0.063284 | 4/30 |
| market_local141_compact_h0.5_round94_25 | 144 | 55.8140 | 0.964623 | 0.573131 | 0.053870 | 4/27 |
| market_local141_compact_h1.0 | 125 | 48.4496 | 1.005768 | 0.599372 | 0.070529 | 9/40 |
| market_local141_compact_h1.0_market25 | 136 | 52.7132 | 0.961873 | 0.570417 | 0.079163 | 5/29 |
| market_local141_compact_h1.0_round94_25 | 148 | 57.3643 | 0.965398 | 0.573057 | 0.065159 | 3/26 |
| market_local141_expanded_h0.5 | 123 | 47.6744 | 1.054428 | 0.629297 | 0.132198 | 23/68 |
| market_local141_expanded_h0.5_market25 | 145 | 56.2016 | 0.959410 | 0.570230 | 0.040189 | 4/32 |
| market_local141_expanded_h0.5_round94_25 | 143 | 55.4264 | 0.963530 | 0.573602 | 0.045668 | 4/33 |
| market_local141_expanded_h1.0 | 123 | 47.6744 | 1.029664 | 0.612887 | 0.121933 | 14/58 |
| market_local141_expanded_h1.0_market25 | 144 | 55.8140 | 0.956507 | 0.568068 | 0.047751 | 4/33 |
| market_local141_expanded_h1.0_round94_25 | 143 | 55.4264 | 0.960723 | 0.571454 | 0.035799 | 4/32 |

| 模型 | 原始历史行数范围 | ESS范围 | 已学习/258 | 冷启动数 |
|---|---|---|---:|---:|
| market_local141_compact_h0.5 | [197, 330] | [7.110685265097054, 209.09393403347377] | 248 | 10 |
| market_local141_compact_h1.0 | [197, 330] | [74.15383079153523, 267.5071480167673] | 258 | 0 |
| market_local141_expanded_h0.5 | [197, 330] | [7.110685265097054, 209.09393403347377] | 248 | 10 |
| market_local141_expanded_h1.0 | [197, 330] | [74.15383079153523, 267.5071480167673] | 258 | 0 |

## 同设计对139全联赛权重

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_local141_compact_h0.5 | market_exposure139_compact_ridge0.3 | 9/19 | -10 | 0.008163 | 0.008786 |
| market_local141_expanded_h0.5 | market_exposure139_expanded_ridge0.3 | 8/14 | -6 | 0.048612 | 0.030782 |
| market_local141_compact_h0.5_market25 | market_exposure139_compact_ridge0.3_market25 | 5/0 | 5 | -0.001109 | 0.000068 |
| market_local141_expanded_h0.5_market25 | market_exposure139_expanded_ridge0.3_market25 | 4/5 | -1 | 0.006168 | 0.004541 |
| market_local141_compact_h0.5_round94_25 | market_exposure139_compact_ridge0.3_round94_25 | 1/5 | -4 | -0.000510 | 0.000535 |
| market_local141_expanded_h0.5_round94_25 | market_exposure139_expanded_ridge0.3_round94_25 | 4/4 | 0 | 0.006401 | 0.004865 |
| market_local141_compact_h1.0 | market_exposure139_compact_ridge0.3 | 3/7 | -4 | 0.004283 | 0.003443 |
| market_local141_expanded_h1.0 | market_exposure139_expanded_ridge0.3 | 1/7 | -6 | 0.023848 | 0.014372 |
| market_local141_compact_h1.0_market25 | market_exposure139_compact_ridge0.3_market25 | 1/0 | 1 | -0.000158 | 0.000186 |
| market_local141_expanded_h1.0_market25 | market_exposure139_expanded_ridge0.3_market25 | 1/3 | -2 | 0.003265 | 0.002379 |
| market_local141_compact_h1.0_round94_25 | market_exposure139_compact_ridge0.3_round94_25 | 1/1 | 0 | 0.000265 | 0.000461 |
| market_local141_expanded_h1.0_round94_25 | market_exposure139_expanded_ridge0.3_round94_25 | 1/1 | 0 | 0.003594 | 0.002717 |

## 同核宽扩展对紧凑设计

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_local141_expanded_h0.5 | market_local141_compact_h0.5 | 19/15 | 4 | 0.044780 | 0.024582 |
| market_local141_expanded_h0.5_market25 | market_local141_compact_h0.5_market25 | 10/5 | 5 | -0.001512 | -0.000069 |
| market_local141_expanded_h0.5_round94_25 | market_local141_compact_h0.5_round94_25 | 5/6 | -1 | -0.001093 | 0.000471 |
| market_local141_expanded_h1.0 | market_local141_compact_h1.0 | 18/20 | -2 | 0.023896 | 0.013515 |
| market_local141_expanded_h1.0_market25 | market_local141_compact_h1.0_market25 | 10/2 | 8 | -0.005366 | -0.002349 |
| market_local141_expanded_h1.0_round94_25 | market_local141_compact_h1.0_round94_25 | 5/10 | -5 | -0.004675 | -0.001603 |

## 各联赛完整分母

| 联赛 | 新方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| bundesliga | market_local141_compact_h0.5 | 36 | 16 | 1.046405 | 0.635094 | 0.115403 |
| bundesliga | market_local141_compact_h0.5_market25 | 36 | 20 | 1.025058 | 0.617520 | 0.211061 |
| bundesliga | market_local141_compact_h0.5_round94_25 | 36 | 20 | 1.019990 | 0.614655 | 0.135377 |
| bundesliga | market_local141_compact_h1.0 | 36 | 16 | 1.118455 | 0.661625 | 0.126279 |
| bundesliga | market_local141_compact_h1.0_market25 | 36 | 19 | 1.039514 | 0.623994 | 0.161698 |
| bundesliga | market_local141_compact_h1.0_round94_25 | 36 | 20 | 1.034505 | 0.620960 | 0.129341 |
| bundesliga | market_local141_expanded_h0.5 | 36 | 19 | 0.989054 | 0.584760 | 0.126364 |
| bundesliga | market_local141_expanded_h0.5_market25 | 36 | 21 | 1.000860 | 0.601722 | 0.181849 |
| bundesliga | market_local141_expanded_h0.5_round94_25 | 36 | 21 | 0.994693 | 0.597949 | 0.202052 |
| bundesliga | market_local141_expanded_h1.0 | 36 | 19 | 1.062968 | 0.605335 | 0.195493 |
| bundesliga | market_local141_expanded_h1.0_market25 | 36 | 21 | 1.013707 | 0.607782 | 0.203528 |
| bundesliga | market_local141_expanded_h1.0_round94_25 | 36 | 21 | 1.007804 | 0.604119 | 0.158579 |
| la_liga | market_local141_compact_h0.5 | 69 | 34 | 0.941244 | 0.562278 | 0.111344 |
| la_liga | market_local141_compact_h0.5_market25 | 69 | 37 | 0.927812 | 0.550164 | 0.091367 |
| la_liga | market_local141_compact_h0.5_round94_25 | 69 | 38 | 0.939595 | 0.556788 | 0.059608 |
| la_liga | market_local141_compact_h1.0 | 69 | 36 | 0.930187 | 0.556259 | 0.093169 |
| la_liga | market_local141_compact_h1.0_market25 | 69 | 36 | 0.926379 | 0.549793 | 0.100721 |
| la_liga | market_local141_compact_h1.0_round94_25 | 69 | 40 | 0.938613 | 0.556640 | 0.086738 |
| la_liga | market_local141_expanded_h0.5 | 69 | 37 | 0.965642 | 0.588522 | 0.111592 |
| la_liga | market_local141_expanded_h0.5_market25 | 69 | 40 | 0.925546 | 0.550633 | 0.085530 |
| la_liga | market_local141_expanded_h0.5_round94_25 | 69 | 41 | 0.937831 | 0.557643 | 0.103787 |
| la_liga | market_local141_expanded_h1.0 | 69 | 37 | 0.933460 | 0.573302 | 0.108585 |
| la_liga | market_local141_expanded_h1.0_market25 | 69 | 39 | 0.919176 | 0.547526 | 0.103426 |
| la_liga | market_local141_expanded_h1.0_round94_25 | 69 | 40 | 0.932325 | 0.555224 | 0.082417 |
| ligue_1 | market_local141_compact_h0.5 | 43 | 21 | 1.005995 | 0.594497 | 0.123114 |
| ligue_1 | market_local141_compact_h0.5_market25 | 43 | 25 | 0.910869 | 0.533732 | 0.111796 |
| ligue_1 | market_local141_compact_h0.5_round94_25 | 43 | 25 | 0.931786 | 0.543183 | 0.179860 |
| ligue_1 | market_local141_compact_h1.0 | 43 | 23 | 0.985077 | 0.580039 | 0.123848 |
| ligue_1 | market_local141_compact_h1.0_market25 | 43 | 25 | 0.910677 | 0.533009 | 0.103993 |
| ligue_1 | market_local141_compact_h1.0_round94_25 | 43 | 26 | 0.930397 | 0.541763 | 0.130586 |
| ligue_1 | market_local141_expanded_h0.5 | 43 | 20 | 1.065313 | 0.621593 | 0.176661 |
| ligue_1 | market_local141_expanded_h0.5_market25 | 43 | 25 | 0.910207 | 0.532107 | 0.094069 |
| ligue_1 | market_local141_expanded_h0.5_round94_25 | 43 | 25 | 0.931553 | 0.542333 | 0.116457 |
| ligue_1 | market_local141_expanded_h1.0 | 43 | 21 | 1.028264 | 0.596528 | 0.187037 |
| ligue_1 | market_local141_expanded_h1.0_market25 | 43 | 25 | 0.904631 | 0.528817 | 0.111046 |
| ligue_1 | market_local141_expanded_h1.0_round94_25 | 43 | 26 | 0.925482 | 0.538648 | 0.095775 |
| premier_league | market_local141_compact_h0.5 | 50 | 16 | 1.160269 | 0.710107 | 0.214770 |
| premier_league | market_local141_compact_h0.5_market25 | 50 | 23 | 1.049086 | 0.633905 | 0.067423 |
| premier_league | market_local141_compact_h0.5_round94_25 | 50 | 26 | 1.049348 | 0.635819 | 0.155957 |
| premier_league | market_local141_compact_h1.0 | 50 | 17 | 1.133055 | 0.691473 | 0.161495 |
| premier_league | market_local141_compact_h1.0_market25 | 50 | 22 | 1.045729 | 0.630946 | 0.135859 |
| premier_league | market_local141_compact_h1.0_round94_25 | 50 | 27 | 1.046152 | 0.632952 | 0.116328 |
| premier_league | market_local141_expanded_h0.5 | 50 | 16 | 1.207760 | 0.747959 | 0.261435 |
| premier_league | market_local141_expanded_h0.5_market25 | 50 | 23 | 1.047727 | 0.636046 | 0.080424 |
| premier_league | market_local141_expanded_h0.5_round94_25 | 50 | 23 | 1.047550 | 0.638616 | 0.087031 |
| premier_league | market_local141_expanded_h1.0 | 50 | 16 | 1.167192 | 0.718845 | 0.235026 |
| premier_league | market_local141_expanded_h1.0_market25 | 50 | 23 | 1.045006 | 0.632632 | 0.050222 |
| premier_league | market_local141_expanded_h1.0_round94_25 | 50 | 23 | 1.044517 | 0.635181 | 0.130148 |
| serie_a | market_local141_compact_h0.5 | 60 | 32 | 0.943358 | 0.554788 | 0.109358 |
| serie_a | market_local141_compact_h0.5_market25 | 60 | 35 | 0.922917 | 0.538321 | 0.115765 |
| serie_a | market_local141_compact_h0.5_round94_25 | 60 | 35 | 0.913116 | 0.536236 | 0.064107 |
| serie_a | market_local141_compact_h1.0 | 60 | 33 | 0.933830 | 0.548704 | 0.079246 |
| serie_a | market_local141_compact_h1.0_market25 | 60 | 34 | 0.922917 | 0.538357 | 0.082824 |
| serie_a | market_local141_compact_h1.0_round94_25 | 60 | 35 | 0.912527 | 0.535708 | 0.051109 |
| serie_a | market_local141_expanded_h0.5 | 60 | 31 | 1.060180 | 0.609545 | 0.146297 |
| serie_a | market_local141_expanded_h0.5_market25 | 60 | 36 | 0.935150 | 0.546345 | 0.147702 |
| serie_a | market_local141_expanded_h0.5_round94_25 | 60 | 33 | 0.927285 | 0.545580 | 0.117100 |
| serie_a | market_local141_expanded_h1.0 | 60 | 30 | 1.006712 | 0.586367 | 0.130225 |
| serie_a | market_local141_expanded_h1.0_market25 | 60 | 36 | 0.928545 | 0.542190 | 0.092525 |
| serie_a | market_local141_expanded_h1.0_round94_25 | 60 | 33 | 0.920562 | 0.540924 | 0.100891 |

## 核验与限制

1032次完整独立重拟合；全坐标数值梯度276276项，最大误差2.59e-09，标量梯度最大误差2.78e-16。目标污染及零系数市场还原各1032组。
新增最高market_local141_compact_h1.0_round94_25的整日bootstrap95%描述区间50.9258%至63.2589%；混淆矩阵[[98, 1, 19], [36, 5, 22], [31, 1, 45]]。
174项全量/联赛/月共1392组指标已独立复算；全量置信桶、错判ID、整日bootstrap和逐目标权重诊断保存于风险JSON。
队列反复查看，多轮搜索未校正，未触碰留出集不存在。历史事后重抓市场仅用于研究；94仅作固定目标融合对照。不筛样、不拼接联赛赢家、不自动激活生产。

## 证据文件

- [逐目标独立核验](file:///Users/bytedance/trae_projects/change_direction_round141_verification_2026-11-01.json)
- [独立概率指标](file:///Users/bytedance/trae_projects/change_direction_round141_metrics_2026-11-01.json)
- [风险与全量来源散列](file:///Users/bytedance/trae_projects/change_direction_round141_day_risk_audit_2026-11-01.json)
