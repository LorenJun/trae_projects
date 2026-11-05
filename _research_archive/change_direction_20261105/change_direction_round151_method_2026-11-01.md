# 第151轮：本赛季连续历史选轮与校准

真实三盘训练池1433场，完整目标258场、88折。新增最高147/258，继承历史最高153/258；目标至少168/258。
风险：选择/校准段可低至5行，方差高；资格不足保持盘口，仍纳入258分母。同一队列已反复研究，选择偏差未校正，没有未触碰留出集；整日bootstrap仅为描述。
同联赛严格目标北京日前历史；仅用目标赛季日期60%/80%边界划分连续三段。旧季仅进入更早调参段。本季至少3个历史日，调参至少30行且三类齐全，选择与校准各至少5行。两级二元NLL树，旧季权重0.25，学习率0.05、叶L2=0.3、叶25、截断2；选择段联合选0/5/10/20/40/80轮和连续收缩。校准段选13档平局偏移，NLL增加≤0.01，最大化命中率−0.05×改判率。完整历史重拟合；目标赛季只作一致身份输入，不是标签污染字段。四纯模型、八固定融合，306方案全部258目标输出。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_current151_compact_depth1 | 139 | 53.8760 | 0.959348 | 0.569879 | 0.069477 | 4/24 |
| market_current151_compact_depth1_market25 | 139 | 53.8760 | 0.959154 | 0.568770 | 0.085615 | 4/26 |
| market_current151_compact_depth1_round94_25 | 145 | 56.2016 | 0.958416 | 0.568578 | 0.087949 | 3/25 |
| market_current151_compact_depth2 | 138 | 53.4884 | 0.966922 | 0.575042 | 0.071021 | 4/26 |
| market_current151_compact_depth2_market25 | 140 | 54.2636 | 0.960711 | 0.569769 | 0.067458 | 4/26 |
| market_current151_compact_depth2_round94_25 | 146 | 56.5891 | 0.959814 | 0.569315 | 0.070059 | 3/25 |
| market_current151_expanded_depth1 | 137 | 53.1008 | 0.963032 | 0.571772 | 0.108909 | 4/27 |
| market_current151_expanded_depth1_market25 | 140 | 54.2636 | 0.959810 | 0.569172 | 0.078198 | 4/27 |
| market_current151_expanded_depth1_round94_25 | 147 | 56.9767 | 0.958754 | 0.568745 | 0.067969 | 3/26 |
| market_current151_expanded_depth2 | 136 | 52.7132 | 0.966157 | 0.574483 | 0.065401 | 5/26 |
| market_current151_expanded_depth2_market25 | 140 | 54.2636 | 0.960223 | 0.569591 | 0.091874 | 4/26 |
| market_current151_expanded_depth2_round94_25 | 146 | 56.5891 | 0.959146 | 0.569313 | 0.071737 | 3/26 |

| 模型 | 学习折/88 | 0/5/10/20/40/80折数 | 0权重目标 | 资格不足目标 |
|---|---:|---|---:|---:|
| market_current151_compact_depth1 | 43 | 71/1/0/5/4/7 | 218 | 147 |
| market_current151_compact_depth2 | 43 | 73/1/1/2/4/7 | 215 | 147 |
| market_current151_expanded_depth1 | 43 | 69/1/1/2/4/11 | 205 | 147 |
| market_current151_expanded_depth2 | 43 | 68/0/3/4/7/6 | 201 | 147 |

| 模型 | 学习选轮行数最小/中位/最大 | 学习校准行数最小/中位/最大 |
|---|---|---|
| market_current151_compact_depth1 | 5/8/15 | 5/9/15 |
| market_current151_compact_depth2 | 5/8/15 | 5/9/15 |
| market_current151_expanded_depth1 | 5/8/15 | 5/9/15 |
| market_current151_expanded_depth2 | 5/8/15 | 5/9/15 |

| 模型 | 偏移:折数 |
|---|---|
| market_current151_compact_depth1 | -0.4:0, -0.3:0, -0.2:0, -0.1:2, 0.0:71, 0.1:4, 0.2:1, 0.3:3, 0.4:1, 0.5:3, 0.6:3, 0.7:0, 0.8:0 |
| market_current151_compact_depth2 | -0.4:0, -0.3:0, -0.2:1, -0.1:1, 0.0:68, 0.1:5, 0.2:1, 0.3:1, 0.4:1, 0.5:5, 0.6:3, 0.7:1, 0.8:1 |
| market_current151_expanded_depth1 | -0.4:0, -0.3:0, -0.2:0, -0.1:2, 0.0:71, 0.1:5, 0.2:2, 0.3:2, 0.4:1, 0.5:1, 0.6:3, 0.7:1, 0.8:0 |
| market_current151_expanded_depth2 | -0.4:0, -0.3:0, -0.2:2, -0.1:0, 0.0:72, 0.1:3, 0.2:1, 0.3:3, 0.4:1, 0.5:1, 0.6:4, 0.7:1, 0.8:0 |

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_current151_compact_depth1 | market_decision149_compact_depth1 | 20/16 | 4 | -0.027063 | -0.016449 |
| market_current151_compact_depth1 | market_hierarchy148_compact_depth1 | 5/6 | -1 | -0.005347 | -0.001931 |
| market_current151_compact_depth1_market25 | market_decision149_compact_depth1_market25 | 2/1 | 1 | -0.004109 | -0.002287 |
| market_current151_compact_depth1_market25 | market_hierarchy148_compact_depth1_market25 | 1/0 | 1 | -0.001441 | -0.000674 |
| market_current151_compact_depth1_round94_25 | market_decision149_compact_depth1_round94_25 | 2/3 | -1 | -0.004598 | -0.002515 |
| market_current151_compact_depth1_round94_25 | market_hierarchy148_compact_depth1_round94_25 | 2/2 | 0 | -0.001498 | -0.000419 |
| market_current151_compact_depth2 | market_decision149_compact_depth2 | 18/13 | 5 | -0.033453 | -0.021441 |
| market_current151_compact_depth2 | market_hierarchy148_compact_depth2 | 6/7 | -1 | -0.001265 | 0.000036 |
| market_current151_compact_depth2_market25 | market_decision149_compact_depth2_market25 | 2/4 | -2 | -0.006803 | -0.003928 |
| market_current151_compact_depth2_market25 | market_hierarchy148_compact_depth2_market25 | 2/0 | 2 | -0.000688 | -0.000410 |
| market_current151_compact_depth2_round94_25 | market_decision149_compact_depth2_round94_25 | 7/5 | 2 | -0.007444 | -0.004446 |
| market_current151_compact_depth2_round94_25 | market_hierarchy148_compact_depth2_round94_25 | 2/2 | 0 | -0.001023 | -0.000467 |
| market_current151_expanded_depth1 | market_decision149_expanded_depth1 | 15/12 | 3 | -0.025628 | -0.015885 |
| market_current151_expanded_depth1 | market_hierarchy148_expanded_depth1 | 4/6 | -2 | -0.002031 | -0.000394 |
| market_current151_expanded_depth1_market25 | market_decision149_expanded_depth1_market25 | 4/2 | 2 | -0.003918 | -0.002131 |
| market_current151_expanded_depth1_market25 | market_hierarchy148_expanded_depth1_market25 | 3/2 | 1 | -0.000690 | -0.000211 |
| market_current151_expanded_depth1_round94_25 | market_decision149_expanded_depth1_round94_25 | 7/3 | 4 | -0.004281 | -0.002684 |
| market_current151_expanded_depth1_round94_25 | market_hierarchy148_expanded_depth1_round94_25 | 1/3 | -2 | -0.000982 | -0.000295 |
| market_current151_expanded_depth2 | market_decision149_expanded_depth2 | 10/13 | -3 | -0.012917 | -0.007344 |
| market_current151_expanded_depth2 | market_hierarchy148_expanded_depth2 | 6/11 | -5 | 0.002376 | 0.002129 |
| market_current151_expanded_depth2_market25 | market_decision149_expanded_depth2_market25 | 2/4 | -2 | -0.001756 | -0.000617 |
| market_current151_expanded_depth2_market25 | market_hierarchy148_expanded_depth2_market25 | 2/3 | -1 | 0.000181 | 0.000296 |
| market_current151_expanded_depth2_round94_25 | market_decision149_expanded_depth2_round94_25 | 4/3 | 1 | -0.001522 | -0.000627 |
| market_current151_expanded_depth2_round94_25 | market_hierarchy148_expanded_depth2_round94_25 | 1/2 | -1 | -0.000343 | 0.000349 |

## by_league

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| bundesliga | market_current151_compact_depth1 | 36 | 20 | 1.031987 | 0.622773 | 0.138708 |
| bundesliga | market_current151_compact_depth1_market25 | 36 | 20 | 1.030335 | 0.621208 | 0.151530 |
| bundesliga | market_current151_compact_depth1_round94_25 | 36 | 21 | 1.021106 | 0.615491 | 0.185970 |
| bundesliga | market_current151_compact_depth2 | 36 | 20 | 1.035128 | 0.625724 | 0.136673 |
| bundesliga | market_current151_compact_depth2_market25 | 36 | 20 | 1.031063 | 0.621813 | 0.151654 |
| bundesliga | market_current151_compact_depth2_round94_25 | 36 | 20 | 1.021833 | 0.616102 | 0.166992 |
| bundesliga | market_current151_expanded_depth1 | 36 | 20 | 1.029901 | 0.621197 | 0.140013 |
| bundesliga | market_current151_expanded_depth1_market25 | 36 | 20 | 1.029850 | 0.620870 | 0.150983 |
| bundesliga | market_current151_expanded_depth1_round94_25 | 36 | 21 | 1.020539 | 0.615008 | 0.186472 |
| bundesliga | market_current151_expanded_depth2 | 36 | 20 | 1.029773 | 0.620828 | 0.150770 |
| bundesliga | market_current151_expanded_depth2_market25 | 36 | 20 | 1.029838 | 0.620783 | 0.150811 |
| bundesliga | market_current151_expanded_depth2_round94_25 | 36 | 21 | 1.020462 | 0.614911 | 0.186833 |
| la_liga | market_current151_compact_depth1 | 69 | 37 | 0.928959 | 0.551567 | 0.164566 |
| la_liga | market_current151_compact_depth1_market25 | 69 | 36 | 0.932634 | 0.553076 | 0.171736 |
| la_liga | market_current151_compact_depth1_round94_25 | 69 | 41 | 0.941381 | 0.557774 | 0.109696 |
| la_liga | market_current151_compact_depth2 | 69 | 37 | 0.931450 | 0.554925 | 0.218086 |
| la_liga | market_current151_compact_depth2_market25 | 69 | 37 | 0.931883 | 0.552982 | 0.179733 |
| la_liga | market_current151_compact_depth2_round94_25 | 69 | 41 | 0.941423 | 0.558051 | 0.116718 |
| la_liga | market_current151_expanded_depth1 | 69 | 36 | 0.935284 | 0.554047 | 0.233394 |
| la_liga | market_current151_expanded_depth1_market25 | 69 | 37 | 0.933099 | 0.553335 | 0.166153 |
| la_liga | market_current151_expanded_depth1_round94_25 | 69 | 42 | 0.941549 | 0.557911 | 0.132767 |
| la_liga | market_current151_expanded_depth2 | 69 | 34 | 0.949130 | 0.566061 | 0.204615 |
| la_liga | market_current151_expanded_depth2_market25 | 69 | 37 | 0.936273 | 0.555961 | 0.208758 |
| la_liga | market_current151_expanded_depth2_round94_25 | 69 | 41 | 0.944778 | 0.560593 | 0.117462 |
| ligue_1 | market_current151_compact_depth1 | 43 | 25 | 0.902908 | 0.528584 | 0.103554 |
| ligue_1 | market_current151_compact_depth1_market25 | 43 | 25 | 0.900980 | 0.526823 | 0.129435 |
| ligue_1 | market_current151_compact_depth1_round94_25 | 43 | 24 | 0.912674 | 0.530893 | 0.176836 |
| ligue_1 | market_current151_compact_depth2 | 43 | 25 | 0.900618 | 0.526541 | 0.129813 |
| ligue_1 | market_current151_compact_depth2_market25 | 43 | 25 | 0.900618 | 0.526541 | 0.129813 |
| ligue_1 | market_current151_compact_depth2_round94_25 | 43 | 25 | 0.911865 | 0.530231 | 0.154870 |
| ligue_1 | market_current151_expanded_depth1 | 43 | 25 | 0.900665 | 0.526048 | 0.125763 |
| ligue_1 | market_current151_expanded_depth1_market25 | 43 | 25 | 0.900400 | 0.526265 | 0.128800 |
| ligue_1 | market_current151_expanded_depth1_round94_25 | 43 | 25 | 0.911978 | 0.530136 | 0.153857 |
| ligue_1 | market_current151_expanded_depth2 | 43 | 25 | 0.897119 | 0.524051 | 0.127802 |
| ligue_1 | market_current151_expanded_depth2_market25 | 43 | 25 | 0.899693 | 0.525862 | 0.129310 |
| ligue_1 | market_current151_expanded_depth2_round94_25 | 43 | 25 | 0.911012 | 0.529642 | 0.154367 |
| premier_league | market_current151_compact_depth1 | 50 | 22 | 1.049189 | 0.633562 | 0.126097 |
| premier_league | market_current151_compact_depth1_market25 | 50 | 23 | 1.031696 | 0.621209 | 0.091969 |
| premier_league | market_current151_compact_depth1_round94_25 | 50 | 24 | 1.032421 | 0.623476 | 0.043407 |
| premier_league | market_current151_compact_depth2 | 50 | 22 | 1.040479 | 0.626963 | 0.142970 |
| premier_league | market_current151_compact_depth2_market25 | 50 | 23 | 1.029831 | 0.619768 | 0.093070 |
| premier_league | market_current151_compact_depth2_round94_25 | 50 | 25 | 1.030337 | 0.621695 | 0.030125 |
| premier_league | market_current151_expanded_depth1 | 50 | 22 | 1.046035 | 0.629828 | 0.126679 |
| premier_league | market_current151_expanded_depth1_market25 | 50 | 23 | 1.030956 | 0.620312 | 0.109592 |
| premier_league | market_current151_expanded_depth1_round94_25 | 50 | 24 | 1.031129 | 0.622101 | 0.050725 |
| premier_league | market_current151_expanded_depth2 | 50 | 22 | 1.057078 | 0.637937 | 0.093312 |
| premier_league | market_current151_expanded_depth2_market25 | 50 | 23 | 1.032957 | 0.621894 | 0.124701 |
| premier_league | market_current151_expanded_depth2_round94_25 | 50 | 24 | 1.033058 | 0.623993 | 0.050510 |
| serie_a | market_current151_compact_depth1 | 60 | 35 | 0.916294 | 0.535727 | 0.105445 |
| serie_a | market_current151_compact_depth1_market25 | 60 | 35 | 0.928184 | 0.541720 | 0.102791 |
| serie_a | market_current151_compact_depth1_round94_25 | 60 | 35 | 0.911504 | 0.534116 | 0.133269 |
| serie_a | market_current151_compact_depth2 | 60 | 34 | 0.953012 | 0.559259 | 0.092460 |
| serie_a | market_current151_compact_depth2_market25 | 60 | 35 | 0.937119 | 0.547160 | 0.069377 |
| serie_a | market_current151_compact_depth2_round94_25 | 60 | 35 | 0.919344 | 0.538559 | 0.104372 |
| serie_a | market_current151_expanded_depth1 | 60 | 34 | 0.930346 | 0.546889 | 0.087181 |
| serie_a | market_current151_expanded_depth1_market25 | 60 | 35 | 0.931794 | 0.544497 | 0.073376 |
| serie_a | market_current151_expanded_depth1_round94_25 | 60 | 35 | 0.914678 | 0.536655 | 0.077409 |
| serie_a | market_current151_expanded_depth2 | 60 | 35 | 0.921279 | 0.539625 | 0.076357 |
| serie_a | market_current151_expanded_depth2_market25 | 60 | 35 | 0.928766 | 0.542305 | 0.081766 |
| serie_a | market_current151_expanded_depth2_round94_25 | 60 | 35 | 0.911784 | 0.534847 | 0.119011 |

## by_month

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| 2026-09 | market_current151_compact_depth1 | 106 | 47 | 1.005386 | 0.602303 | 0.140855 |
| 2026-09 | market_current151_compact_depth1_market25 | 106 | 47 | 1.003281 | 0.600854 | 0.148393 |
| 2026-09 | market_current151_compact_depth1_round94_25 | 106 | 52 | 1.002632 | 0.600006 | 0.092487 |
| 2026-09 | market_current151_compact_depth2 | 106 | 47 | 1.010634 | 0.606043 | 0.159731 |
| 2026-09 | market_current151_compact_depth2_market25 | 106 | 47 | 1.004252 | 0.601610 | 0.157528 |
| 2026-09 | market_current151_compact_depth2_round94_25 | 106 | 52 | 1.003768 | 0.600854 | 0.091934 |
| 2026-09 | market_current151_expanded_depth1 | 106 | 47 | 1.010226 | 0.604712 | 0.169836 |
| 2026-09 | market_current151_expanded_depth1_market25 | 106 | 47 | 1.003834 | 0.601289 | 0.148429 |
| 2026-09 | market_current151_expanded_depth1_round94_25 | 106 | 53 | 1.003145 | 0.600460 | 0.082835 |
| 2026-09 | market_current151_expanded_depth2 | 106 | 45 | 1.020306 | 0.612863 | 0.159513 |
| 2026-09 | market_current151_expanded_depth2_market25 | 106 | 47 | 1.006203 | 0.603164 | 0.176575 |
| 2026-09 | market_current151_expanded_depth2_round94_25 | 106 | 52 | 1.005445 | 0.602354 | 0.073047 |
| 2026-10 | market_current151_compact_depth1 | 152 | 92 | 0.927243 | 0.547268 | 0.097358 |
| 2026-10 | market_current151_compact_depth1_market25 | 152 | 92 | 0.928382 | 0.546396 | 0.095510 |
| 2026-10 | market_current151_compact_depth1_round94_25 | 152 | 93 | 0.927582 | 0.546662 | 0.095853 |
| 2026-10 | market_current151_compact_depth2 | 152 | 91 | 0.936439 | 0.553423 | 0.086967 |
| 2026-10 | market_current151_compact_depth2_market25 | 152 | 93 | 0.930347 | 0.547563 | 0.096725 |
| 2026-10 | market_current151_compact_depth2_round94_25 | 152 | 94 | 0.929161 | 0.547321 | 0.091141 |
| 2026-10 | market_current151_expanded_depth1 | 152 | 90 | 0.930120 | 0.548801 | 0.085453 |
| 2026-10 | market_current151_expanded_depth1_market25 | 152 | 93 | 0.929110 | 0.546774 | 0.095279 |
| 2026-10 | market_current151_expanded_depth1_round94_25 | 152 | 94 | 0.927797 | 0.546628 | 0.090190 |
| 2026-10 | market_current151_expanded_depth2 | 152 | 91 | 0.928395 | 0.547717 | 0.092629 |
| 2026-10 | market_current151_expanded_depth2_market25 | 152 | 93 | 0.928159 | 0.546179 | 0.095124 |
| 2026-10 | market_current151_expanded_depth2_round94_25 | 152 | 94 | 0.926859 | 0.546271 | 0.092728 |

| 排序方案 | 主胜AUC | 平局AUC | 客胜AUC |
|---|---:|---:|---:|
| market | 0.719189 | 0.654701 | 0.730143 |
| round94_best | 0.717676 | 0.608628 | 0.732439 |
| market_current151_compact_depth1 | 0.716768 | 0.648352 | 0.722394 |
| market_current151_compact_depth1_market25 | 0.719976 | 0.659748 | 0.728493 |
| market_current151_compact_depth1_round94_25 | 0.722337 | 0.620920 | 0.733874 |
| market_current151_compact_depth2 | 0.715981 | 0.619943 | 0.719093 |
| market_current151_compact_depth2_market25 | 0.719370 | 0.638584 | 0.728421 |
| market_current151_compact_depth2_round94_25 | 0.721671 | 0.609117 | 0.733228 |
| market_current151_expanded_depth1 | 0.717252 | 0.630037 | 0.723398 |
| market_current151_expanded_depth1_market25 | 0.720218 | 0.651201 | 0.729354 |
| market_current151_expanded_depth1_round94_25 | 0.722397 | 0.616606 | 0.734448 |
| market_current151_expanded_depth2 | 0.711562 | 0.643630 | 0.714788 |
| market_current151_expanded_depth2_market25 | 0.719007 | 0.655596 | 0.726914 |
| market_current151_expanded_depth2_round94_25 | 0.721368 | 0.623687 | 0.732152 |

352次独立重拟合，1032组收缩、2236组偏移；目标污染352组，选择/校准监督隔离各172组。标量概率误差1.11e-16；调参/重拟合概率误差3.33e-16/3.33e-16。
新增最高market_current151_expanded_depth1_round94_25整日bootstrap95%描述区间50.0000%至63.7452%；混淆矩阵[[96, 0, 22], [37, 7, 19], [31, 2, 44]]。
2448组全量/联赛/月指标独立复算；完整分段身份、资格理由、选轮、权重与偏移见风险JSON。不筛目标、不拼接联赛赢家、不自动激活生产。
