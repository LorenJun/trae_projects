# 第149轮：三段历史选择与平局决策偏移

真实三盘训练池1433场，完整目标258场、88折。新增最高146/258，继承历史最高153/258；目标至少168/258。
风险：同一队列已反复研究，选择偏差未校正，没有未触碰留出集；平局偏移可能增加误报，并损伤NLL。整日bootstrap仅为描述，不证明泛化。
同联赛严格目标北京日前历史按唯一日期60%/80%边界分为调参、选择、校准三段，每段至少30行，调参段须三类齐全。旧季权重0.25；两个二元趋势树拟合平局及条件主胜。选择段以加权三类NLL选择0/5/10/20/40/80轮与连续收缩；校准段只选-0.4至0.8、步长0.1的平局logit偏移，保持条件主客比例。校准目标为加权命中率减0.05倍改判率，NLL最多增加0.01；同分取绝对值较小偏移。全部此前历史按选定轮数重拟合；资格不足精确market。0权重仍可采用历史选定偏移，因此0权重不等同于零偏移。四个纯模型及八项固定融合，282方案全目标输出。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_decision149_compact_depth1 | 135 | 52.3256 | 0.986411 | 0.586328 | 0.031321 | 2/22 |
| market_decision149_compact_depth1_market25 | 138 | 53.4884 | 0.963263 | 0.571057 | 0.083141 | 3/23 |
| market_decision149_compact_depth1_round94_25 | 146 | 56.5891 | 0.963014 | 0.571093 | 0.062314 | 2/22 |
| market_decision149_compact_depth2 | 133 | 51.5504 | 1.000375 | 0.596483 | 0.063929 | 5/28 |
| market_decision149_compact_depth2_market25 | 142 | 55.0388 | 0.967514 | 0.573697 | 0.034574 | 3/24 |
| market_decision149_compact_depth2_round94_25 | 144 | 55.8140 | 0.967258 | 0.573761 | 0.073730 | 5/26 |
| market_decision149_expanded_depth1 | 134 | 51.9380 | 0.988660 | 0.587657 | 0.024261 | 4/27 |
| market_decision149_expanded_depth1_market25 | 138 | 53.4884 | 0.963728 | 0.571303 | 0.095631 | 3/26 |
| market_decision149_expanded_depth1_round94_25 | 143 | 55.4264 | 0.963035 | 0.571429 | 0.056764 | 2/26 |
| market_decision149_expanded_depth2 | 139 | 53.8760 | 0.979074 | 0.581827 | 0.039730 | 3/32 |
| market_decision149_expanded_depth2_market25 | 142 | 55.0388 | 0.961979 | 0.570208 | 0.067064 | 3/27 |
| market_decision149_expanded_depth2_round94_25 | 145 | 56.2016 | 0.960668 | 0.569940 | 0.067821 | 3/25 |

| 模型 | 学习折/88 | 0/5/10/20/40/80折数 | 0权重目标 | 资格不足目标 |
|---|---:|---|---:|---:|
| market_decision149_compact_depth1 | 88 | 17/7/7/11/13/33 | 52 | 0 |
| market_decision149_compact_depth2 | 88 | 14/9/16/16/17/16 | 39 | 0 |
| market_decision149_expanded_depth1 | 88 | 24/8/1/5/8/42 | 72 | 0 |
| market_decision149_expanded_depth2 | 88 | 22/9/9/11/2/35 | 63 | 0 |

| 模型 | 偏移:折数 |
|---|---|
| market_decision149_compact_depth1 | -0.4:0, -0.3:0, -0.2:6, -0.1:1, 0.0:23, 0.1:2, 0.2:8, 0.3:18, 0.4:15, 0.5:8, 0.6:4, 0.7:2, 0.8:1 |
| market_decision149_compact_depth2 | -0.4:0, -0.3:0, -0.2:6, -0.1:2, 0.0:31, 0.1:4, 0.2:7, 0.3:16, 0.4:14, 0.5:1, 0.6:6, 0.7:1, 0.8:0 |
| market_decision149_expanded_depth1 | -0.4:0, -0.3:1, -0.2:3, -0.1:10, 0.0:23, 0.1:6, 0.2:7, 0.3:17, 0.4:9, 0.5:4, 0.6:6, 0.7:2, 0.8:0 |
| market_decision149_expanded_depth2 | -0.4:0, -0.3:1, -0.2:3, -0.1:10, 0.0:33, 0.1:3, 0.2:6, 0.3:11, 0.4:11, 0.5:4, 0.6:5, 0.7:0, 0.8:1 |

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_decision149_compact_depth1 | market_hierarchy148_compact_depth1 | 18/23 | -5 | 0.021716 | 0.014518 |
| market_decision149_compact_depth1 | market_draw147_compact_depth1 | 21/24 | -3 | 0.027542 | 0.016392 |
| market_decision149_compact_depth1_market25 | market_hierarchy148_compact_depth1_market25 | 1/1 | 0 | 0.002668 | 0.001613 |
| market_decision149_compact_depth1_market25 | market_draw147_compact_depth1_market25 | 1/1 | 0 | 0.004328 | 0.002393 |
| market_decision149_compact_depth1_round94_25 | market_hierarchy148_compact_depth1_round94_25 | 3/2 | 1 | 0.003100 | 0.002096 |
| market_decision149_compact_depth1_round94_25 | market_draw147_compact_depth1_round94_25 | 4/3 | 1 | 0.004209 | 0.002380 |
| market_decision149_compact_depth2 | market_hierarchy148_compact_depth2 | 12/18 | -6 | 0.032188 | 0.021477 |
| market_decision149_compact_depth2 | market_draw147_compact_depth2 | 13/18 | -5 | 0.047028 | 0.029736 |
| market_decision149_compact_depth2_market25 | market_hierarchy148_compact_depth2_market25 | 4/0 | 4 | 0.006115 | 0.003518 |
| market_decision149_compact_depth2_market25 | market_draw147_compact_depth2_market25 | 4/0 | 4 | 0.009918 | 0.005834 |
| market_decision149_compact_depth2_round94_25 | market_hierarchy148_compact_depth2_round94_25 | 3/5 | -2 | 0.006421 | 0.003979 |
| market_decision149_compact_depth2_round94_25 | market_draw147_compact_depth2_round94_25 | 3/8 | -5 | 0.010023 | 0.006002 |
| market_decision149_expanded_depth1 | market_hierarchy148_expanded_depth1 | 11/16 | -5 | 0.023597 | 0.015491 |
| market_decision149_expanded_depth1 | market_draw147_expanded_depth1 | 12/19 | -7 | 0.032885 | 0.020632 |
| market_decision149_expanded_depth1_market25 | market_hierarchy148_expanded_depth1_market25 | 2/3 | -1 | 0.003228 | 0.001920 |
| market_decision149_expanded_depth1_market25 | market_draw147_expanded_depth1_market25 | 2/4 | -2 | 0.005584 | 0.003290 |
| market_decision149_expanded_depth1_round94_25 | market_hierarchy148_expanded_depth1_round94_25 | 2/8 | -6 | 0.003299 | 0.002389 |
| market_decision149_expanded_depth1_round94_25 | market_draw147_expanded_depth1_round94_25 | 4/7 | -3 | 0.005180 | 0.003413 |
| market_decision149_expanded_depth2 | market_hierarchy148_expanded_depth2 | 10/12 | -2 | 0.015293 | 0.009473 |
| market_decision149_expanded_depth2 | market_draw147_expanded_depth2 | 13/14 | -1 | 0.025672 | 0.015492 |
| market_decision149_expanded_depth2_market25 | market_hierarchy148_expanded_depth2_market25 | 2/1 | 1 | 0.001937 | 0.000913 |
| market_decision149_expanded_depth2_market25 | market_draw147_expanded_depth2_market25 | 3/2 | 1 | 0.004276 | 0.002387 |
| market_decision149_expanded_depth2_round94_25 | market_hierarchy148_expanded_depth2_round94_25 | 2/4 | -2 | 0.001179 | 0.000976 |
| market_decision149_expanded_depth2_round94_25 | market_draw147_expanded_depth2_round94_25 | 5/6 | -1 | 0.003625 | 0.002287 |

## by_league

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| bundesliga | market_decision149_compact_depth1 | 36 | 20 | 1.055006 | 0.635066 | 0.117926 |
| bundesliga | market_decision149_compact_depth1_market25 | 36 | 20 | 1.034797 | 0.623371 | 0.168482 |
| bundesliga | market_decision149_compact_depth1_round94_25 | 36 | 21 | 1.025168 | 0.617667 | 0.181931 |
| bundesliga | market_decision149_compact_depth2 | 36 | 20 | 1.070746 | 0.643925 | 0.147783 |
| bundesliga | market_decision149_compact_depth2_market25 | 36 | 20 | 1.038157 | 0.625318 | 0.166087 |
| bundesliga | market_decision149_compact_depth2_round94_25 | 36 | 21 | 1.028341 | 0.619578 | 0.184913 |
| bundesliga | market_decision149_expanded_depth1 | 36 | 21 | 1.044298 | 0.625159 | 0.166652 |
| bundesliga | market_decision149_expanded_depth1_market25 | 36 | 20 | 1.031978 | 0.620850 | 0.139415 |
| bundesliga | market_decision149_expanded_depth1_round94_25 | 36 | 21 | 1.022343 | 0.615189 | 0.214302 |
| bundesliga | market_decision149_expanded_depth2 | 36 | 20 | 1.028977 | 0.618386 | 0.135501 |
| bundesliga | market_decision149_expanded_depth2_market25 | 36 | 20 | 1.028581 | 0.619589 | 0.139013 |
| bundesliga | market_decision149_expanded_depth2_round94_25 | 36 | 21 | 1.018768 | 0.613828 | 0.214012 |
| la_liga | market_decision149_compact_depth1 | 69 | 36 | 0.959552 | 0.568573 | 0.093895 |
| la_liga | market_decision149_compact_depth1_market25 | 69 | 36 | 0.937946 | 0.555763 | 0.201812 |
| la_liga | market_decision149_compact_depth1_round94_25 | 69 | 42 | 0.948721 | 0.561401 | 0.135682 |
| la_liga | market_decision149_compact_depth2 | 69 | 37 | 0.986614 | 0.591486 | 0.106525 |
| la_liga | market_decision149_compact_depth2_market25 | 69 | 38 | 0.945504 | 0.561107 | 0.123325 |
| la_liga | market_decision149_compact_depth2_round94_25 | 69 | 41 | 0.955140 | 0.566247 | 0.095121 |
| la_liga | market_decision149_expanded_depth1 | 69 | 35 | 0.963645 | 0.573736 | 0.100320 |
| la_liga | market_decision149_expanded_depth1_market25 | 69 | 35 | 0.939005 | 0.556494 | 0.192094 |
| la_liga | market_decision149_expanded_depth1_round94_25 | 69 | 40 | 0.949189 | 0.562304 | 0.130194 |
| la_liga | market_decision149_expanded_depth2 | 69 | 36 | 0.950672 | 0.566892 | 0.116228 |
| la_liga | market_decision149_expanded_depth2_market25 | 69 | 37 | 0.935811 | 0.554554 | 0.163404 |
| la_liga | market_decision149_expanded_depth2_round94_25 | 69 | 41 | 0.944647 | 0.559663 | 0.108061 |
| ligue_1 | market_decision149_compact_depth1 | 43 | 26 | 0.906620 | 0.533680 | 0.116392 |
| ligue_1 | market_decision149_compact_depth1_market25 | 43 | 25 | 0.899463 | 0.526460 | 0.151575 |
| ligue_1 | market_decision149_compact_depth1_round94_25 | 43 | 25 | 0.912228 | 0.531198 | 0.156245 |
| ligue_1 | market_decision149_compact_depth2 | 43 | 21 | 0.962668 | 0.571375 | 0.225657 |
| ligue_1 | market_decision149_compact_depth2_market25 | 43 | 25 | 0.912662 | 0.534467 | 0.129776 |
| ligue_1 | market_decision149_compact_depth2_round94_25 | 43 | 25 | 0.926434 | 0.539670 | 0.156459 |
| ligue_1 | market_decision149_expanded_depth1 | 43 | 25 | 0.926887 | 0.547728 | 0.112777 |
| ligue_1 | market_decision149_expanded_depth1_market25 | 43 | 25 | 0.904387 | 0.529695 | 0.153667 |
| ligue_1 | market_decision149_expanded_depth1_round94_25 | 43 | 25 | 0.914345 | 0.533236 | 0.179034 |
| ligue_1 | market_decision149_expanded_depth2 | 43 | 25 | 0.927939 | 0.548158 | 0.112033 |
| ligue_1 | market_decision149_expanded_depth2_market25 | 43 | 25 | 0.904653 | 0.529814 | 0.153853 |
| ligue_1 | market_decision149_expanded_depth2_round94_25 | 43 | 25 | 0.914615 | 0.533408 | 0.178905 |
| premier_league | market_decision149_compact_depth1 | 50 | 21 | 1.057906 | 0.637935 | 0.053337 |
| premier_league | market_decision149_compact_depth1_market25 | 50 | 23 | 1.027756 | 0.618500 | 0.089031 |
| premier_league | market_decision149_compact_depth1_round94_25 | 50 | 24 | 1.027792 | 0.620345 | 0.042881 |
| premier_league | market_decision149_compact_depth2 | 50 | 21 | 1.047677 | 0.631572 | 0.113775 |
| premier_league | market_decision149_compact_depth2_market25 | 50 | 23 | 1.029238 | 0.619598 | 0.096307 |
| premier_league | market_decision149_compact_depth2_round94_25 | 50 | 25 | 1.029499 | 0.621276 | 0.029735 |
| premier_league | market_decision149_expanded_depth1 | 50 | 21 | 1.035494 | 0.624386 | 0.133940 |
| premier_league | market_decision149_expanded_depth1_market25 | 50 | 23 | 1.026652 | 0.617988 | 0.074897 |
| premier_league | market_decision149_expanded_depth1_round94_25 | 50 | 24 | 1.026483 | 0.619582 | 0.027989 |
| premier_league | market_decision149_expanded_depth2 | 50 | 22 | 1.022142 | 0.618025 | 0.138498 |
| premier_league | market_decision149_expanded_depth2_market25 | 50 | 24 | 1.023488 | 0.616627 | 0.050090 |
| premier_league | market_decision149_expanded_depth2_round94_25 | 50 | 24 | 1.023234 | 0.618193 | 0.028355 |
| serie_a | market_decision149_compact_depth1 | 60 | 32 | 0.973745 | 0.572230 | 0.124305 |
| serie_a | market_decision149_compact_depth1_market25 | 60 | 34 | 0.941437 | 0.549683 | 0.074811 |
| serie_a | market_decision149_compact_depth1_round94_25 | 60 | 34 | 0.924574 | 0.541843 | 0.120362 |
| serie_a | market_decision149_compact_depth2 | 60 | 34 | 0.961583 | 0.562516 | 0.124407 |
| serie_a | market_decision149_compact_depth2_market25 | 60 | 36 | 0.938312 | 0.547068 | 0.091212 |
| serie_a | market_decision149_compact_depth2_round94_25 | 60 | 32 | 0.921933 | 0.539750 | 0.190730 |
| serie_a | market_decision149_expanded_depth1 | 60 | 32 | 0.989285 | 0.579173 | 0.043993 |
| serie_a | market_decision149_expanded_depth1_market25 | 60 | 35 | 0.941303 | 0.549518 | 0.103044 |
| serie_a | market_decision149_expanded_depth1_round94_25 | 60 | 33 | 0.925394 | 0.542909 | 0.079374 |
| serie_a | market_decision149_expanded_depth2 | 60 | 36 | 0.982551 | 0.571033 | 0.092081 |
| serie_a | market_decision149_expanded_depth2_market25 | 60 | 36 | 0.941939 | 0.548846 | 0.090905 |
| serie_a | market_decision149_expanded_depth2_round94_25 | 60 | 34 | 0.925099 | 0.541395 | 0.109589 |

## by_month

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| 2026-09 | market_decision149_compact_depth1 | 106 | 47 | 1.029625 | 0.619017 | 0.101130 |
| 2026-09 | market_decision149_compact_depth1_market25 | 106 | 47 | 1.005591 | 0.602489 | 0.149843 |
| 2026-09 | market_decision149_compact_depth1_round94_25 | 106 | 52 | 1.005338 | 0.602325 | 0.069306 |
| 2026-09 | market_decision149_compact_depth2 | 106 | 46 | 1.060351 | 0.639670 | 0.104742 |
| 2026-09 | market_decision149_compact_depth2_market25 | 106 | 51 | 1.014537 | 0.607715 | 0.068111 |
| 2026-09 | market_decision149_compact_depth2_round94_25 | 106 | 53 | 1.014651 | 0.607601 | 0.078976 |
| 2026-09 | market_decision149_expanded_depth1 | 106 | 45 | 1.048708 | 0.632787 | 0.096348 |
| 2026-09 | market_decision149_expanded_depth1_market25 | 106 | 49 | 1.009601 | 0.605329 | 0.134736 |
| 2026-09 | market_decision149_expanded_depth1_round94_25 | 106 | 52 | 1.009767 | 0.605243 | 0.071733 |
| 2026-09 | market_decision149_expanded_depth2 | 106 | 50 | 1.024874 | 0.617149 | 0.100668 |
| 2026-09 | market_decision149_expanded_depth2_market25 | 106 | 51 | 1.005195 | 0.602454 | 0.138425 |
| 2026-09 | market_decision149_expanded_depth2_round94_25 | 106 | 53 | 1.004661 | 0.601899 | 0.065471 |
| 2026-10 | market_decision149_compact_depth1 | 152 | 88 | 0.956274 | 0.563532 | 0.071433 |
| 2026-10 | market_decision149_compact_depth1_market25 | 152 | 91 | 0.933745 | 0.549138 | 0.087436 |
| 2026-10 | market_decision149_compact_depth1_round94_25 | 152 | 94 | 0.933499 | 0.549313 | 0.095250 |
| 2026-10 | market_decision149_compact_depth2 | 152 | 87 | 0.958550 | 0.566365 | 0.070971 |
| 2026-10 | market_decision149_compact_depth2_market25 | 152 | 91 | 0.934721 | 0.549975 | 0.084404 |
| 2026-10 | market_decision149_compact_depth2_round94_25 | 152 | 91 | 0.934207 | 0.550163 | 0.110669 |
| 2026-10 | market_decision149_expanded_depth1 | 152 | 89 | 0.946784 | 0.556184 | 0.067297 |
| 2026-10 | market_decision149_expanded_depth1_market25 | 152 | 89 | 0.931739 | 0.547574 | 0.092227 |
| 2026-10 | market_decision149_expanded_depth1_round94_25 | 152 | 91 | 0.930446 | 0.547848 | 0.084951 |
| 2026-10 | market_decision149_expanded_depth2 | 152 | 89 | 0.947135 | 0.557195 | 0.061703 |
| 2026-10 | market_decision149_expanded_depth2_market25 | 152 | 91 | 0.931842 | 0.547720 | 0.078636 |
| 2026-10 | market_decision149_expanded_depth2_round94_25 | 152 | 92 | 0.929989 | 0.547653 | 0.085680 |

| 排序方案 | 主胜AUC | 平局AUC | 客胜AUC |
|---|---:|---:|---:|
| market | 0.719189 | 0.654701 | 0.730143 |
| round94_best | 0.717676 | 0.608628 | 0.732439 |
| market_decision149_compact_depth1 | 0.703148 | 0.548962 | 0.730502 |
| market_decision149_compact_depth1_market25 | 0.717010 | 0.612536 | 0.733515 |
| market_decision149_compact_depth1_round94_25 | 0.719976 | 0.592593 | 0.735524 |
| market_decision149_compact_depth2 | 0.686743 | 0.503297 | 0.725622 |
| market_decision149_compact_depth2_market25 | 0.713378 | 0.595035 | 0.730573 |
| market_decision149_compact_depth2_round94_25 | 0.715617 | 0.573871 | 0.736385 |
| market_decision149_expanded_depth1 | 0.691102 | 0.534310 | 0.741264 |
| market_decision149_expanded_depth1_market25 | 0.715073 | 0.604477 | 0.734807 |
| market_decision149_expanded_depth1_round94_25 | 0.720157 | 0.582906 | 0.740834 |
| market_decision149_expanded_depth2 | 0.704177 | 0.552300 | 0.732654 |
| market_decision149_expanded_depth2_market25 | 0.718523 | 0.608384 | 0.733013 |
| market_decision149_expanded_depth2_round94_25 | 0.722700 | 0.590965 | 0.737820 |

352次独立重拟合，2112组收缩与4576组偏移核验；目标污染352组，校准监督隔离352组。标量概率误差2.22e-16；调参/重拟合误差3.33e-16/3.33e-16。
新增最高market_decision149_compact_depth1_round94_25整日bootstrap95%描述区间49.4564%至63.3663%；混淆矩阵[[96, 1, 21], [39, 7, 17], [33, 1, 43]]。
2256组全量/联赛/月指标独立复算；完整分段身份、选轮、权重与偏移记录见风险JSON。不拼接联赛赢家，不自动激活生产。
