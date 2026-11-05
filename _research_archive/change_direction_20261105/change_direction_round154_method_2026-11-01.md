# 第154轮：平局与条件主客分别选轮收缩

完整258场、88个联赛/北京日窗口；三盘历史1433场。新增最高146/258；历史最高153/258；达标要求至少168/258。
风险：分支分别选轮和收缩增加选择自由度，条件主客选轮监督较少；重复研究258场的选择偏差未校正，没有未触碰留出集，整日bootstrap仅为描述。
继承153几何平局54/118维、条件方向58/122维，平局头仍移除28维调整状态。严格同联赛、更早北京日训练；本季OOF按75%日期边界分选轮和校准。各分支独立最小化二元NLL选择0/5/10/20/40/80轮和凸连续概率收缩。条件方向只监督非平局；完整过去训练至两分支所选轮数最大值，各取对应检查点。资格不足精确保持market仍计入258分母。13档平局偏移和NLL增加≤0.01约束不变。学习率.05、旧季权重.25、叶L2=.3、有效叶25、截断2、种子143不变。
校准到选轮污染为12组合成模型；真实窗口另核对身份与逐日缓存。352次外层独立重拟合不冒称352次校准污染实验。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_separate154_compact_depth1 | 137 | 53.1008 | 0.970291 | 0.576561 | 0.053268 | 5/29 |
| market_separate154_compact_depth1_market25 | 138 | 53.4884 | 0.960427 | 0.569421 | 0.081844 | 4/28 |
| market_separate154_compact_depth1_round94_25 | 145 | 56.2016 | 0.960440 | 0.569683 | 0.062419 | 3/25 |
| market_separate154_compact_depth2 | 134 | 51.9380 | 0.977741 | 0.581814 | 0.074383 | 5/30 |
| market_separate154_compact_depth2_market25 | 140 | 54.2636 | 0.962044 | 0.570477 | 0.060309 | 5/27 |
| market_separate154_compact_depth2_round94_25 | 145 | 56.2016 | 0.962168 | 0.570894 | 0.082443 | 4/27 |
| market_separate154_expanded_depth1 | 130 | 50.3876 | 0.976086 | 0.579784 | 0.061055 | 6/32 |
| market_separate154_expanded_depth1_market25 | 140 | 54.2636 | 0.961242 | 0.569901 | 0.091931 | 5/28 |
| market_separate154_expanded_depth1_round94_25 | 146 | 56.5891 | 0.960834 | 0.570015 | 0.056853 | 3/27 |
| market_separate154_expanded_depth2 | 130 | 50.3876 | 0.991860 | 0.589352 | 0.056953 | 6/32 |
| market_separate154_expanded_depth2_market25 | 138 | 53.4884 | 0.962685 | 0.570915 | 0.071821 | 5/27 |
| market_separate154_expanded_depth2_round94_25 | 145 | 56.2016 | 0.962383 | 0.571312 | 0.047075 | 4/28 |

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_separate154_compact_depth1 | market_geometry153_compact_depth1 | 4/3 | 1 | 0.003162 | 0.001807 |
| market_separate154_compact_depth1_market25 | market_geometry153_compact_depth1_market25 | 0/2 | -2 | 0.000315 | 0.000230 |
| market_separate154_compact_depth1_round94_25 | market_geometry153_compact_depth1_round94_25 | 1/3 | -2 | 0.000701 | 0.000569 |
| market_separate154_compact_depth2 | market_geometry153_compact_depth2 | 6/7 | -1 | 0.003918 | 0.004244 |
| market_separate154_compact_depth2_market25 | market_geometry153_compact_depth2_market25 | 2/0 | 2 | 0.001019 | 0.000863 |
| market_separate154_compact_depth2_round94_25 | market_geometry153_compact_depth2_round94_25 | 2/1 | 1 | 0.002141 | 0.001587 |
| market_separate154_expanded_depth1 | market_geometry153_expanded_depth1 | 2/9 | -7 | 0.011199 | 0.007143 |
| market_separate154_expanded_depth1_market25 | market_geometry153_expanded_depth1_market25 | 1/2 | -1 | 0.002394 | 0.001478 |
| market_separate154_expanded_depth1_round94_25 | market_geometry153_expanded_depth1_round94_25 | 1/3 | -2 | 0.003037 | 0.002019 |
| market_separate154_expanded_depth2 | market_geometry153_expanded_depth2 | 8/11 | -3 | 0.022894 | 0.012585 |
| market_separate154_expanded_depth2_market25 | market_geometry153_expanded_depth2_market25 | 1/5 | -4 | 0.003307 | 0.001930 |
| market_separate154_expanded_depth2_round94_25 | market_geometry153_expanded_depth2_round94_25 | 2/2 | 0 | 0.003710 | 0.002417 |

| 范围 | 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---|---:|---:|---:|---:|---:|
| by_league | bundesliga | market_separate154_compact_depth1 | 36 | 20 | 1.029860 | 0.620800 | 0.150825 |
| by_league | bundesliga | market_separate154_compact_depth1_market25 | 36 | 20 | 1.029860 | 0.620800 | 0.150825 |
| by_league | bundesliga | market_separate154_compact_depth1_round94_25 | 36 | 21 | 1.020485 | 0.614965 | 0.186819 |
| by_league | bundesliga | market_separate154_compact_depth2 | 36 | 20 | 1.029860 | 0.620800 | 0.150825 |
| by_league | bundesliga | market_separate154_compact_depth2_market25 | 36 | 20 | 1.029860 | 0.620800 | 0.150825 |
| by_league | bundesliga | market_separate154_compact_depth2_round94_25 | 36 | 21 | 1.020485 | 0.614965 | 0.186819 |
| by_league | bundesliga | market_separate154_expanded_depth1 | 36 | 18 | 1.056067 | 0.639361 | 0.175380 |
| by_league | bundesliga | market_separate154_expanded_depth1_market25 | 36 | 20 | 1.033688 | 0.623819 | 0.205103 |
| by_league | bundesliga | market_separate154_expanded_depth1_round94_25 | 36 | 21 | 1.024763 | 0.618891 | 0.213436 |
| by_league | bundesliga | market_separate154_expanded_depth2 | 36 | 18 | 1.104660 | 0.661053 | 0.237563 |
| by_league | bundesliga | market_separate154_expanded_depth2_market25 | 36 | 20 | 1.040005 | 0.627665 | 0.203707 |
| by_league | bundesliga | market_separate154_expanded_depth2_round94_25 | 36 | 21 | 1.030804 | 0.623232 | 0.243907 |
| by_league | la_liga | market_separate154_compact_depth1 | 69 | 38 | 0.925766 | 0.550998 | 0.079615 |
| by_league | la_liga | market_separate154_compact_depth1_market25 | 69 | 36 | 0.930075 | 0.551358 | 0.169548 |
| by_league | la_liga | market_separate154_compact_depth1_round94_25 | 69 | 43 | 0.939490 | 0.556657 | 0.139479 |
| by_league | la_liga | market_separate154_compact_depth2 | 69 | 38 | 0.931513 | 0.555462 | 0.097202 |
| by_league | la_liga | market_separate154_compact_depth2_market25 | 69 | 37 | 0.931370 | 0.552280 | 0.150723 |
| by_league | la_liga | market_separate154_compact_depth2_round94_25 | 69 | 42 | 0.940587 | 0.557169 | 0.105313 |
| by_league | la_liga | market_separate154_expanded_depth1 | 69 | 35 | 0.927266 | 0.549866 | 0.086265 |
| by_league | la_liga | market_separate154_expanded_depth1_market25 | 69 | 37 | 0.928649 | 0.550150 | 0.145661 |
| by_league | la_liga | market_separate154_expanded_depth1_round94_25 | 69 | 43 | 0.936093 | 0.554378 | 0.147670 |
| by_league | la_liga | market_separate154_expanded_depth2 | 69 | 35 | 0.912706 | 0.544167 | 0.161598 |
| by_league | la_liga | market_separate154_expanded_depth2_market25 | 69 | 38 | 0.925763 | 0.548649 | 0.090373 |
| by_league | la_liga | market_separate154_expanded_depth2_round94_25 | 69 | 42 | 0.933667 | 0.553598 | 0.122697 |
| by_league | ligue_1 | market_separate154_compact_depth1 | 43 | 23 | 0.927477 | 0.545379 | 0.169108 |
| by_league | ligue_1 | market_separate154_compact_depth1_market25 | 43 | 25 | 0.903952 | 0.529322 | 0.154707 |
| by_league | ligue_1 | market_separate154_compact_depth1_round94_25 | 43 | 24 | 0.919377 | 0.535412 | 0.172131 |
| by_league | ligue_1 | market_separate154_compact_depth2 | 43 | 23 | 0.932145 | 0.551115 | 0.108048 |
| by_league | ligue_1 | market_separate154_compact_depth2_market25 | 43 | 25 | 0.906141 | 0.530834 | 0.111551 |
| by_league | ligue_1 | market_separate154_compact_depth2_round94_25 | 43 | 24 | 0.920589 | 0.536996 | 0.196641 |
| by_league | ligue_1 | market_separate154_expanded_depth1 | 43 | 23 | 0.916459 | 0.539252 | 0.147890 |
| by_league | ligue_1 | market_separate154_expanded_depth1_market25 | 43 | 25 | 0.901916 | 0.527912 | 0.156548 |
| by_league | ligue_1 | market_separate154_expanded_depth1_round94_25 | 43 | 25 | 0.917525 | 0.534488 | 0.150283 |
| by_league | ligue_1 | market_separate154_expanded_depth2 | 43 | 23 | 0.925012 | 0.546113 | 0.122418 |
| by_league | ligue_1 | market_separate154_expanded_depth2_market25 | 43 | 25 | 0.903431 | 0.529035 | 0.126699 |
| by_league | ligue_1 | market_separate154_expanded_depth2_round94_25 | 43 | 24 | 0.918776 | 0.535658 | 0.153694 |
| by_league | premier_league | market_separate154_compact_depth1 | 50 | 24 | 1.032543 | 0.622006 | 0.136070 |
| by_league | premier_league | market_separate154_compact_depth1_market25 | 50 | 23 | 1.027792 | 0.618700 | 0.101833 |
| by_league | premier_league | market_separate154_compact_depth1_round94_25 | 50 | 25 | 1.027859 | 0.620298 | 0.080442 |
| by_league | premier_league | market_separate154_compact_depth2 | 50 | 21 | 1.046289 | 0.631159 | 0.127320 |
| by_league | premier_league | market_separate154_compact_depth2_market25 | 50 | 24 | 1.030842 | 0.620472 | 0.077924 |
| by_league | premier_league | market_separate154_compact_depth2_round94_25 | 50 | 26 | 1.031858 | 0.622667 | 0.051744 |
| by_league | premier_league | market_separate154_expanded_depth1 | 50 | 21 | 1.038919 | 0.627212 | 0.156243 |
| by_league | premier_league | market_separate154_expanded_depth1_market25 | 50 | 23 | 1.028541 | 0.619158 | 0.107177 |
| by_league | premier_league | market_separate154_expanded_depth1_round94_25 | 50 | 24 | 1.028801 | 0.621078 | 0.032845 |
| by_league | premier_league | market_separate154_expanded_depth2 | 50 | 22 | 1.054578 | 0.635354 | 0.090910 |
| by_league | premier_league | market_separate154_expanded_depth2_market25 | 50 | 22 | 1.027239 | 0.618627 | 0.085044 |
| by_league | premier_league | market_separate154_expanded_depth2_round94_25 | 50 | 25 | 1.027678 | 0.620526 | 0.058724 |
| by_league | serie_a | market_separate154_compact_depth1 | 60 | 32 | 0.964559 | 0.563892 | 0.090689 |
| by_league | serie_a | market_separate154_compact_depth1_market25 | 60 | 34 | 0.938006 | 0.547039 | 0.066298 |
| by_league | serie_a | market_separate154_compact_depth1_round94_25 | 60 | 32 | 0.921752 | 0.539876 | 0.097616 |
| by_league | serie_a | market_separate154_compact_depth2 | 60 | 32 | 0.975187 | 0.569607 | 0.098374 |
| by_league | serie_a | market_separate154_compact_depth2_market25 | 60 | 34 | 0.939360 | 0.547958 | 0.053186 |
| by_league | serie_a | market_separate154_compact_depth2_round94_25 | 60 | 32 | 0.923717 | 0.541386 | 0.159346 |
| by_league | serie_a | market_separate154_expanded_depth1 | 60 | 33 | 0.974611 | 0.567969 | 0.106883 |
| by_league | serie_a | market_separate154_expanded_depth1_market25 | 60 | 35 | 0.941690 | 0.549306 | 0.059393 |
| by_league | serie_a | market_separate154_expanded_depth1_round94_25 | 60 | 33 | 0.925329 | 0.541579 | 0.106208 |
| by_league | serie_a | market_separate154_expanded_depth2 | 60 | 32 | 1.010849 | 0.590948 | 0.067173 |
| by_league | serie_a | market_separate154_expanded_depth2_market25 | 60 | 33 | 0.947425 | 0.552723 | 0.070972 |
| by_league | serie_a | market_separate154_expanded_depth2_round94_25 | 60 | 33 | 0.931191 | 0.545074 | 0.097198 |
| by_month | 2026-09 | market_separate154_compact_depth1 | 106 | 47 | 1.004157 | 0.603080 | 0.090143 |
| by_month | 2026-09 | market_separate154_compact_depth1_market25 | 106 | 47 | 1.001766 | 0.600235 | 0.141466 |
| by_month | 2026-09 | market_separate154_compact_depth1_round94_25 | 106 | 53 | 1.001676 | 0.599689 | 0.053073 |
| by_month | 2026-09 | market_separate154_compact_depth2 | 106 | 46 | 1.017221 | 0.612932 | 0.116467 |
| by_month | 2026-09 | market_separate154_compact_depth2_market25 | 106 | 48 | 1.004330 | 0.601880 | 0.106826 |
| by_month | 2026-09 | market_separate154_compact_depth2_round94_25 | 106 | 52 | 1.004750 | 0.601772 | 0.085743 |
| by_month | 2026-09 | market_separate154_expanded_depth1 | 106 | 46 | 1.024540 | 0.612869 | 0.103131 |
| by_month | 2026-09 | market_separate154_expanded_depth1_market25 | 106 | 48 | 1.005651 | 0.601998 | 0.125760 |
| by_month | 2026-09 | market_separate154_expanded_depth1_round94_25 | 106 | 53 | 1.005131 | 0.601123 | 0.056367 |
| by_month | 2026-09 | market_separate154_expanded_depth2 | 106 | 48 | 1.008629 | 0.605662 | 0.129968 |
| by_month | 2026-09 | market_separate154_expanded_depth2_market25 | 106 | 49 | 1.002265 | 0.600294 | 0.090960 |
| by_month | 2026-09 | market_separate154_expanded_depth2_round94_25 | 106 | 52 | 1.001568 | 0.599602 | 0.048407 |
| by_month | 2026-10 | market_separate154_compact_depth1 | 152 | 90 | 0.946674 | 0.558067 | 0.079357 |
| by_month | 2026-10 | market_separate154_compact_depth1_market25 | 152 | 91 | 0.931598 | 0.547933 | 0.081879 |
| by_month | 2026-10 | market_separate154_compact_depth1_round94_25 | 152 | 92 | 0.931683 | 0.548758 | 0.112097 |
| by_month | 2026-10 | market_separate154_compact_depth2 | 152 | 88 | 0.950209 | 0.560113 | 0.091632 |
| by_month | 2026-10 | market_separate154_compact_depth2_market25 | 152 | 92 | 0.932554 | 0.548577 | 0.089068 |
| by_month | 2026-10 | market_separate154_compact_depth2_round94_25 | 152 | 93 | 0.932472 | 0.549361 | 0.091965 |
| by_month | 2026-10 | market_separate154_expanded_depth1 | 152 | 84 | 0.942295 | 0.556712 | 0.057809 |
| by_month | 2026-10 | market_separate154_expanded_depth1_market25 | 152 | 92 | 0.930272 | 0.547517 | 0.085218 |
| by_month | 2026-10 | market_separate154_expanded_depth1_round94_25 | 152 | 93 | 0.929943 | 0.548321 | 0.092141 |
| by_month | 2026-10 | market_separate154_expanded_depth2 | 152 | 82 | 0.980166 | 0.577978 | 0.015156 |
| by_month | 2026-10 | market_separate154_expanded_depth2_market25 | 152 | 89 | 0.935084 | 0.550426 | 0.084457 |
| by_month | 2026-10 | market_separate154_expanded_depth2_round94_25 | 152 | 93 | 0.935056 | 0.551584 | 0.083788 |

| 排序方案 | 主胜AUC | 平局AUC | 客胜AUC |
|---|---:|---:|---:|
| market | 0.719189 | 0.654701 | 0.730143 |
| round94_best | 0.717676 | 0.608628 | 0.732439 |
| market_separate154_compact_depth1 | 0.707930 | 0.620594 | 0.711990 |
| market_separate154_compact_depth1_market25 | 0.718705 | 0.646724 | 0.726483 |
| market_separate154_compact_depth1_round94_25 | 0.719431 | 0.612454 | 0.733228 |
| market_separate154_compact_depth2 | 0.709685 | 0.616117 | 0.702447 |
| market_separate154_compact_depth2_market25 | 0.722215 | 0.640863 | 0.725838 |
| market_separate154_compact_depth2_round94_25 | 0.720400 | 0.608547 | 0.731004 |
| market_separate154_expanded_depth1 | 0.706295 | 0.602605 | 0.706680 |
| market_separate154_expanded_depth1_market25 | 0.720763 | 0.637932 | 0.727631 |
| market_separate154_expanded_depth1_round94_25 | 0.720521 | 0.607652 | 0.729569 |
| market_separate154_expanded_depth2 | 0.696731 | 0.608059 | 0.700653 |
| market_separate154_expanded_depth2_market25 | 0.718402 | 0.633293 | 0.729210 |
| market_separate154_expanded_depth2_round94_25 | 0.717433 | 0.606756 | 0.727273 |

| 纯模型 | 北京日 | 联赛 | 学习 | 平局/方向轮数 | 平局/方向权重 | 偏移 | 平局/方向监督数 | 校准数 |
|---|---|---|---|---|---|---|---|---|
| market_separate154_compact_depth1 | 2026-09-04 | la_liga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth1 | 2026-09-05 | la_liga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth1 | 2026-09-06 | la_liga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth1 | 2026-09-07 | la_liga | False | 0/0 | 0/0 | 0.0 | 3/2 | 3 |
| market_separate154_compact_depth1 | 2026-09-08 | la_liga | False | 0/0 | 0/0 | 0.0 | 6/5 | 3 |
| market_separate154_compact_depth1 | 2026-09-12 | la_liga | True | 40/40 | 1/1 | 0.4 | 6/5 | 5 |
| market_separate154_compact_depth1 | 2026-09-12 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth1 | 2026-09-12 | premier_league | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth1 | 2026-09-12 | serie_a | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth1 | 2026-09-13 | la_liga | True | 40/80 | 1/1 | 0.0 | 9/6 | 5 |
| market_separate154_compact_depth1 | 2026-09-13 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth1 | 2026-09-13 | premier_league | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth1 | 2026-09-13 | serie_a | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth1 | 2026-09-14 | la_liga | True | 0/40 | 0/1 | 0.0 | 11/7 | 7 |
| market_separate154_compact_depth1 | 2026-09-14 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth1 | 2026-09-14 | serie_a | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth1 | 2026-09-15 | la_liga | True | 0/40 | 0/1 | 0.1 | 14/10 | 6 |
| market_separate154_compact_depth1 | 2026-09-15 | premier_league | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth1 | 2026-09-15 | serie_a | False | 0/0 | 0/0 | 0.0 | 5/3 | 2 |
| market_separate154_compact_depth1 | 2026-09-16 | la_liga | True | 0/40 | 0/1 | 0.1 | 14/10 | 7 |
| market_separate154_compact_depth1 | 2026-09-17 | la_liga | True | 80/40 | 0.615038212346/1 | 0.0 | 18/12 | 6 |
| market_separate154_compact_depth1 | 2026-09-18 | la_liga | True | 10/40 | 1/1 | 0.0 | 20/13 | 7 |
| market_separate154_compact_depth1 | 2026-09-19 | bundesliga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth1 | 2026-09-19 | la_liga | True | 80/40 | 0.564564693759/1 | 0.0 | 21/14 | 8 |
| market_separate154_compact_depth1 | 2026-09-19 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 8/3 | 1 |
| market_separate154_compact_depth1 | 2026-09-19 | premier_league | False | 0/0 | 0/0 | 0.0 | 9/5 | 1 |
| market_separate154_compact_depth1 | 2026-09-19 | serie_a | False | 0/0 | 0/0 | 0.0 | 7/5 | 3 |
| market_separate154_compact_depth1 | 2026-09-20 | bundesliga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth1 | 2026-09-20 | la_liga | True | 80/40 | 0.564564693759/1 | 0.0 | 21/14 | 11 |
| market_separate154_compact_depth1 | 2026-09-20 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 9/4 | 2 |
| market_separate154_compact_depth1 | 2026-09-20 | premier_league | True | 5/10 | 1/1 | 0.0 | 10/6 | 5 |
| market_separate154_compact_depth1 | 2026-09-20 | serie_a | True | 20/80 | 1/1 | 0.0 | 7/5 | 6 |
| market_separate154_compact_depth1 | 2026-09-21 | bundesliga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth1 | 2026-09-21 | la_liga | True | 80/20 | 0.559518058412/1 | 0.0 | 24/17 | 12 |
| market_separate154_compact_depth1 | 2026-09-21 | ligue_1 | True | 0/0 | 0/0 | 0.0 | 9/4 | 8 |
| market_separate154_compact_depth1 | 2026-09-21 | serie_a | True | 20/80 | 1/1 | 0.0 | 10/8 | 8 |
| market_separate154_compact_depth1 | 2026-10-10 | bundesliga | False | 0/0 | 0/0 | 0.0 | 8/6 | 1 |
| market_separate154_compact_depth1 | 2026-10-10 | la_liga | True | 10/40 | 1/1 | 0.0 | 27/20 | 12 |
| market_separate154_compact_depth1 | 2026-10-10 | ligue_1 | True | 5/80 | 0.80808283991/1 | 0.0 | 11/6 | 7 |
| market_separate154_compact_depth1 | 2026-10-10 | premier_league | True | 5/10 | 1/1 | 0.0 | 10/6 | 10 |
| market_separate154_compact_depth1 | 2026-10-10 | serie_a | True | 10/40 | 1/1 | 0.7 | 13/10 | 7 |
| market_separate154_compact_depth1 | 2026-10-11 | bundesliga | True | 0/0 | 0/0 | 0.0 | 9/7 | 6 |
| market_separate154_compact_depth1 | 2026-10-11 | la_liga | True | 10/20 | 1/1 | 0.5 | 29/22 | 12 |
| market_separate154_compact_depth1 | 2026-10-11 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 17/12 | 3 |
| market_separate154_compact_depth1 | 2026-10-11 | premier_league | True | 0/5 | 0/1 | 0.0 | 15/11 | 10 |
| market_separate154_compact_depth1 | 2026-10-11 | serie_a | False | 0/0 | 0/0 | 0.0 | 18/13 | 3 |
| market_separate154_compact_depth1 | 2026-10-12 | la_liga | True | 10/20 | 1/1 | 0.5 | 29/22 | 16 |
| market_separate154_compact_depth1 | 2026-10-12 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 18/13 | 8 |
| market_separate154_compact_depth1 | 2026-10-12 | serie_a | True | 10/80 | 1/1 | 0.0 | 18/13 | 8 |
| market_separate154_compact_depth1 | 2026-10-13 | la_liga | True | 80/40 | 0.261447136301/0.655694979745 | 0.5 | 32/23 | 15 |
| market_separate154_compact_depth1 | 2026-10-13 | premier_league | True | 5/20 | 1/1 | 0.0 | 20/14 | 9 |
| market_separate154_compact_depth1 | 2026-10-13 | serie_a | True | 10/40 | 1/1 | 0.6 | 20/15 | 8 |
| market_separate154_compact_depth1 | 2026-10-17 | bundesliga | True | 0/0 | 0/0 | 0.0 | 9/7 | 9 |
| market_separate154_compact_depth1 | 2026-10-17 | la_liga | True | 80/40 | 0.265452650944/1 | 0.5 | 36/27 | 12 |
| market_separate154_compact_depth1 | 2026-10-17 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 18/13 | 9 |
| market_separate154_compact_depth1 | 2026-10-17 | premier_league | True | 5/20 | 1/1 | 0.0 | 25/18 | 5 |
| market_separate154_compact_depth1 | 2026-10-17 | serie_a | True | 10/40 | 1/1 | 0.6 | 21/16 | 9 |
| market_separate154_compact_depth1 | 2026-10-18 | bundesliga | True | 0/0 | 0/0 | 0.0 | 15/11 | 9 |
| market_separate154_compact_depth1 | 2026-10-18 | la_liga | True | 80/40 | 0.479959081474/0.559721152526 | 0.8 | 39/29 | 12 |
| market_separate154_compact_depth1 | 2026-10-18 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 20/15 | 9 |
| market_separate154_compact_depth1 | 2026-10-18 | premier_league | True | 5/20 | 1/1 | 0.0 | 25/18 | 9 |
| market_separate154_compact_depth1 | 2026-10-18 | serie_a | True | 10/40 | 1/1 | 0.7 | 26/20 | 6 |
| market_separate154_compact_depth1 | 2026-10-19 | la_liga | True | 80/40 | 0.479959081474/0.559721152526 | 0.3 | 39/29 | 16 |
| market_separate154_compact_depth1 | 2026-10-19 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 26/20 | 9 |
| market_separate154_compact_depth1 | 2026-10-19 | serie_a | True | 10/40 | 1/1 | 0.0 | 26/20 | 10 |
| market_separate154_compact_depth1 | 2026-10-20 | la_liga | True | 80/40 | 0.186414670572/0.519100314749 | 0.4 | 41/30 | 16 |
| market_separate154_compact_depth1 | 2026-10-20 | premier_league | True | 0/0 | 0/0 | 0.0 | 29/20 | 10 |
| market_separate154_compact_depth1 | 2026-10-20 | serie_a | True | 10/40 | 0.545993207194/1 | 0.0 | 28/20 | 10 |
| market_separate154_compact_depth1 | 2026-10-22 | la_liga | True | 10/40 | 0.247181003664/0.662674323554 | 0.6 | 45/33 | 13 |
| market_separate154_compact_depth1 | 2026-10-24 | bundesliga | True | 0/0 | 0/0 | 0.0 | 18/14 | 9 |
| market_separate154_compact_depth1 | 2026-10-24 | la_liga | True | 10/40 | 0.206603776379/0.62514837778 | 0.3 | 47/34 | 12 |
| market_separate154_compact_depth1 | 2026-10-24 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 27/21 | 9 |
| market_separate154_compact_depth1 | 2026-10-24 | premier_league | True | 0/0 | 0/0 | 0.0 | 30/21 | 10 |
| market_separate154_compact_depth1 | 2026-10-24 | serie_a | True | 10/40 | 0.910414906385/1 | -0.3 | 30/22 | 10 |
| market_separate154_compact_depth1 | 2026-10-25 | bundesliga | True | 0/0 | 0/0 | 0.0 | 24/18 | 9 |
| market_separate154_compact_depth1 | 2026-10-25 | la_liga | True | 10/40 | 0.206603776379/0.62514837778 | 0.3 | 47/34 | 15 |
| market_separate154_compact_depth1 | 2026-10-25 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 27/21 | 10 |
| market_separate154_compact_depth1 | 2026-10-25 | premier_league | True | 0/0 | 0/0 | 0.0 | 34/25 | 10 |
| market_separate154_compact_depth1 | 2026-10-25 | serie_a | True | 10/40 | 1/1 | -0.3 | 32/24 | 11 |
| market_separate154_compact_depth1 | 2026-10-26 | bundesliga | True | 0/0 | 0/0 | 0.0 | 24/18 | 11 |
| market_separate154_compact_depth1 | 2026-10-26 | la_liga | True | 10/40 | 0.661448816574/0.62514837778 | 0.4 | 48/34 | 18 |
| market_separate154_compact_depth1 | 2026-10-26 | ligue_1 | True | 0/20 | 0/1 | 0.0 | 29/23 | 10 |
| market_separate154_compact_depth1 | 2026-10-26 | premier_league | True | 0/0 | 0/0 | 0.0 | 34/25 | 15 |
| market_separate154_compact_depth1 | 2026-10-26 | serie_a | True | 10/40 | 1/1 | -0.3 | 32/24 | 16 |
| market_separate154_compact_depth1 | 2026-10-27 | la_liga | True | 40/40 | 0.656477086295/0.698315553338 | 0.0 | 51/35 | 17 |
| market_separate154_compact_depth1 | 2026-10-28 | serie_a | True | 10/40 | 1/1 | -0.3 | 36/28 | 14 |
| market_separate154_compact_depth1 | 2026-10-29 | serie_a | True | 10/40 | 1/1 | -0.3 | 38/30 | 15 |
| market_separate154_compact_depth1 | 2026-10-30 | serie_a | True | 10/40 | 0.995867686834/1 | 0.0 | 40/32 | 18 |
| market_separate154_compact_depth2 | 2026-09-04 | la_liga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth2 | 2026-09-05 | la_liga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth2 | 2026-09-06 | la_liga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth2 | 2026-09-07 | la_liga | False | 0/0 | 0/0 | 0.0 | 3/2 | 3 |
| market_separate154_compact_depth2 | 2026-09-08 | la_liga | False | 0/0 | 0/0 | 0.0 | 6/5 | 3 |
| market_separate154_compact_depth2 | 2026-09-12 | la_liga | True | 80/20 | 1/1 | 0.5 | 6/5 | 5 |
| market_separate154_compact_depth2 | 2026-09-12 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth2 | 2026-09-12 | premier_league | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth2 | 2026-09-12 | serie_a | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth2 | 2026-09-13 | la_liga | True | 10/80 | 1/1 | 0.0 | 9/6 | 5 |
| market_separate154_compact_depth2 | 2026-09-13 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth2 | 2026-09-13 | premier_league | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth2 | 2026-09-13 | serie_a | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth2 | 2026-09-14 | la_liga | True | 0/20 | 0/1 | 0.0 | 11/7 | 7 |
| market_separate154_compact_depth2 | 2026-09-14 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth2 | 2026-09-14 | serie_a | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth2 | 2026-09-15 | la_liga | True | 0/20 | 0/1 | 0.1 | 14/10 | 6 |
| market_separate154_compact_depth2 | 2026-09-15 | premier_league | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth2 | 2026-09-15 | serie_a | False | 0/0 | 0/0 | 0.0 | 5/3 | 2 |
| market_separate154_compact_depth2 | 2026-09-16 | la_liga | True | 0/20 | 0/1 | 0.1 | 14/10 | 7 |
| market_separate154_compact_depth2 | 2026-09-17 | la_liga | True | 5/20 | 1/1 | 0.0 | 18/12 | 6 |
| market_separate154_compact_depth2 | 2026-09-18 | la_liga | True | 5/20 | 1/1 | -0.2 | 20/13 | 7 |
| market_separate154_compact_depth2 | 2026-09-19 | bundesliga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth2 | 2026-09-19 | la_liga | True | 5/20 | 1/1 | -0.2 | 21/14 | 8 |
| market_separate154_compact_depth2 | 2026-09-19 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 8/3 | 1 |
| market_separate154_compact_depth2 | 2026-09-19 | premier_league | False | 0/0 | 0/0 | 0.0 | 9/5 | 1 |
| market_separate154_compact_depth2 | 2026-09-19 | serie_a | False | 0/0 | 0/0 | 0.0 | 7/5 | 3 |
| market_separate154_compact_depth2 | 2026-09-20 | bundesliga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth2 | 2026-09-20 | la_liga | True | 5/20 | 1/1 | -0.2 | 21/14 | 11 |
| market_separate154_compact_depth2 | 2026-09-20 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 9/4 | 2 |
| market_separate154_compact_depth2 | 2026-09-20 | premier_league | True | 0/20 | 0/1 | 0.0 | 10/6 | 5 |
| market_separate154_compact_depth2 | 2026-09-20 | serie_a | True | 20/40 | 1/1 | 0.0 | 7/5 | 6 |
| market_separate154_compact_depth2 | 2026-09-21 | bundesliga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_compact_depth2 | 2026-09-21 | la_liga | True | 5/20 | 1/1 | -0.2 | 24/17 | 12 |
| market_separate154_compact_depth2 | 2026-09-21 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 9/4 | 8 |
| market_separate154_compact_depth2 | 2026-09-21 | serie_a | True | 20/40 | 1/1 | 0.0 | 10/8 | 8 |
| market_separate154_compact_depth2 | 2026-10-10 | bundesliga | False | 0/0 | 0/0 | 0.0 | 8/6 | 1 |
| market_separate154_compact_depth2 | 2026-10-10 | la_liga | True | 5/20 | 0.963887528794/1 | 0.0 | 27/20 | 12 |
| market_separate154_compact_depth2 | 2026-10-10 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 11/6 | 7 |
| market_separate154_compact_depth2 | 2026-10-10 | premier_league | True | 0/20 | 0/1 | 0.0 | 10/6 | 10 |
| market_separate154_compact_depth2 | 2026-10-10 | serie_a | True | 20/40 | 1/1 | 0.0 | 13/10 | 7 |
| market_separate154_compact_depth2 | 2026-10-11 | bundesliga | True | 0/0 | 0/0 | 0.0 | 9/7 | 6 |
| market_separate154_compact_depth2 | 2026-10-11 | la_liga | True | 5/20 | 0.82960371526/1 | 0.4 | 29/22 | 12 |
| market_separate154_compact_depth2 | 2026-10-11 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 17/12 | 3 |
| market_separate154_compact_depth2 | 2026-10-11 | premier_league | True | 0/40 | 0/0.173632911815 | 0.0 | 15/11 | 10 |
| market_separate154_compact_depth2 | 2026-10-11 | serie_a | False | 0/0 | 0/0 | 0.0 | 18/13 | 3 |
| market_separate154_compact_depth2 | 2026-10-12 | la_liga | True | 5/20 | 0.82960371526/1 | 0.4 | 29/22 | 16 |
| market_separate154_compact_depth2 | 2026-10-12 | ligue_1 | True | 0/10 | 0/1 | 0.0 | 18/13 | 8 |
| market_separate154_compact_depth2 | 2026-10-12 | serie_a | True | 5/40 | 1/1 | 0.0 | 18/13 | 8 |
| market_separate154_compact_depth2 | 2026-10-13 | la_liga | True | 5/20 | 0.496879345499/1 | 0.5 | 32/23 | 15 |
| market_separate154_compact_depth2 | 2026-10-13 | premier_league | True | 0/20 | 0/0.142950905826 | 0.5 | 20/14 | 9 |
| market_separate154_compact_depth2 | 2026-10-13 | serie_a | True | 5/40 | 1/1 | 0.7 | 20/15 | 8 |
| market_separate154_compact_depth2 | 2026-10-17 | bundesliga | True | 0/0 | 0/0 | 0.0 | 9/7 | 9 |
| market_separate154_compact_depth2 | 2026-10-17 | la_liga | True | 5/40 | 0.39807794984/1 | 0.7 | 36/27 | 12 |
| market_separate154_compact_depth2 | 2026-10-17 | ligue_1 | True | 0/10 | 0/1 | 0.0 | 18/13 | 9 |
| market_separate154_compact_depth2 | 2026-10-17 | premier_league | True | 0/0 | 0/0 | 0.5 | 25/18 | 5 |
| market_separate154_compact_depth2 | 2026-10-17 | serie_a | True | 5/40 | 1/1 | 0.7 | 21/16 | 9 |
| market_separate154_compact_depth2 | 2026-10-18 | bundesliga | True | 0/0 | 0/0 | 0.0 | 15/11 | 9 |
| market_separate154_compact_depth2 | 2026-10-18 | la_liga | True | 80/20 | 0.400397106021/0.681729879636 | 0.5 | 39/29 | 12 |
| market_separate154_compact_depth2 | 2026-10-18 | ligue_1 | True | 0/40 | 0/1 | 0.0 | 20/15 | 9 |
| market_separate154_compact_depth2 | 2026-10-18 | premier_league | True | 0/0 | 0/0 | 0.0 | 25/18 | 9 |
| market_separate154_compact_depth2 | 2026-10-18 | serie_a | True | 10/40 | 1/1 | 0.5 | 26/20 | 6 |
| market_separate154_compact_depth2 | 2026-10-19 | la_liga | True | 80/20 | 0.400397106021/0.681729879636 | 0.5 | 39/29 | 16 |
| market_separate154_compact_depth2 | 2026-10-19 | ligue_1 | True | 0/20 | 0/1 | 0.0 | 26/20 | 9 |
| market_separate154_compact_depth2 | 2026-10-19 | serie_a | True | 10/40 | 1/1 | 0.0 | 26/20 | 10 |
| market_separate154_compact_depth2 | 2026-10-20 | la_liga | True | 5/20 | 1/0.53419633332 | 0.5 | 41/30 | 16 |
| market_separate154_compact_depth2 | 2026-10-20 | premier_league | True | 0/0 | 0/0 | 0.0 | 29/20 | 10 |
| market_separate154_compact_depth2 | 2026-10-20 | serie_a | True | 10/40 | 0.303329277604/1 | 0.0 | 28/20 | 10 |
| market_separate154_compact_depth2 | 2026-10-22 | la_liga | True | 5/20 | 1/0.719954453158 | 0.2 | 45/33 | 13 |
| market_separate154_compact_depth2 | 2026-10-24 | bundesliga | True | 0/0 | 0/0 | 0.0 | 18/14 | 9 |
| market_separate154_compact_depth2 | 2026-10-24 | la_liga | True | 5/20 | 1/0.646760859586 | 0.2 | 47/34 | 12 |
| market_separate154_compact_depth2 | 2026-10-24 | ligue_1 | True | 0/10 | 0/1 | 0.0 | 27/21 | 9 |
| market_separate154_compact_depth2 | 2026-10-24 | premier_league | True | 0/0 | 0/0 | 0.0 | 30/21 | 10 |
| market_separate154_compact_depth2 | 2026-10-24 | serie_a | True | 10/40 | 0.536354264444/1 | 0.0 | 30/22 | 10 |
| market_separate154_compact_depth2 | 2026-10-25 | bundesliga | True | 0/0 | 0/0 | 0.0 | 24/18 | 9 |
| market_separate154_compact_depth2 | 2026-10-25 | la_liga | True | 5/20 | 1/0.646760859586 | 0.2 | 47/34 | 15 |
| market_separate154_compact_depth2 | 2026-10-25 | ligue_1 | True | 0/10 | 0/1 | 0.0 | 27/21 | 10 |
| market_separate154_compact_depth2 | 2026-10-25 | premier_league | True | 0/0 | 0/0 | 0.0 | 34/25 | 10 |
| market_separate154_compact_depth2 | 2026-10-25 | serie_a | True | 10/40 | 0.895174070043/1 | 0.0 | 32/24 | 11 |
| market_separate154_compact_depth2 | 2026-10-26 | bundesliga | True | 0/0 | 0/0 | 0.0 | 24/18 | 11 |
| market_separate154_compact_depth2 | 2026-10-26 | la_liga | True | 5/20 | 1/0.646760859586 | 0.3 | 48/34 | 18 |
| market_separate154_compact_depth2 | 2026-10-26 | ligue_1 | True | 0/10 | 0/1 | 0.0 | 29/23 | 10 |
| market_separate154_compact_depth2 | 2026-10-26 | premier_league | True | 0/0 | 0/0 | 0.0 | 34/25 | 15 |
| market_separate154_compact_depth2 | 2026-10-26 | serie_a | True | 10/40 | 0.895174070043/1 | 0.0 | 32/24 | 16 |
| market_separate154_compact_depth2 | 2026-10-27 | la_liga | True | 80/20 | 0.692745655027/0.617361179844 | -0.3 | 51/35 | 17 |
| market_separate154_compact_depth2 | 2026-10-28 | serie_a | True | 5/40 | 1/1 | 0.0 | 36/28 | 14 |
| market_separate154_compact_depth2 | 2026-10-29 | serie_a | True | 5/80 | 1/0.957654603268 | 0.0 | 38/30 | 15 |
| market_separate154_compact_depth2 | 2026-10-30 | serie_a | True | 10/40 | 0.229880539715/0.912506142325 | 0.0 | 40/32 | 18 |
| market_separate154_expanded_depth1 | 2026-09-04 | la_liga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth1 | 2026-09-05 | la_liga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth1 | 2026-09-06 | la_liga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth1 | 2026-09-07 | la_liga | False | 0/0 | 0/0 | 0.0 | 3/2 | 3 |
| market_separate154_expanded_depth1 | 2026-09-08 | la_liga | False | 0/0 | 0/0 | 0.0 | 6/5 | 3 |
| market_separate154_expanded_depth1 | 2026-09-12 | la_liga | True | 80/40 | 1/1 | 0.6 | 6/5 | 5 |
| market_separate154_expanded_depth1 | 2026-09-12 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth1 | 2026-09-12 | premier_league | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth1 | 2026-09-12 | serie_a | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth1 | 2026-09-13 | la_liga | True | 80/40 | 1/1 | 0.0 | 9/6 | 5 |
| market_separate154_expanded_depth1 | 2026-09-13 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth1 | 2026-09-13 | premier_league | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth1 | 2026-09-13 | serie_a | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth1 | 2026-09-14 | la_liga | True | 80/40 | 0.259316979058/1 | 0.7 | 11/7 | 7 |
| market_separate154_expanded_depth1 | 2026-09-14 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth1 | 2026-09-14 | serie_a | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth1 | 2026-09-15 | la_liga | True | 80/40 | 0.272729240033/1 | 0.0 | 14/10 | 6 |
| market_separate154_expanded_depth1 | 2026-09-15 | premier_league | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth1 | 2026-09-15 | serie_a | False | 0/0 | 0/0 | 0.0 | 5/3 | 2 |
| market_separate154_expanded_depth1 | 2026-09-16 | la_liga | True | 80/40 | 0.272729240033/1 | 0.0 | 14/10 | 7 |
| market_separate154_expanded_depth1 | 2026-09-17 | la_liga | True | 80/40 | 0.806078361791/1 | -0.1 | 18/12 | 6 |
| market_separate154_expanded_depth1 | 2026-09-18 | la_liga | True | 80/40 | 1/1 | -0.2 | 20/13 | 7 |
| market_separate154_expanded_depth1 | 2026-09-19 | bundesliga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth1 | 2026-09-19 | la_liga | True | 80/40 | 1/1 | -0.2 | 21/14 | 8 |
| market_separate154_expanded_depth1 | 2026-09-19 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 8/3 | 1 |
| market_separate154_expanded_depth1 | 2026-09-19 | premier_league | False | 0/0 | 0/0 | 0.0 | 9/5 | 1 |
| market_separate154_expanded_depth1 | 2026-09-19 | serie_a | False | 0/0 | 0/0 | 0.0 | 7/5 | 3 |
| market_separate154_expanded_depth1 | 2026-09-20 | bundesliga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth1 | 2026-09-20 | la_liga | True | 80/40 | 1/1 | -0.2 | 21/14 | 11 |
| market_separate154_expanded_depth1 | 2026-09-20 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 9/4 | 2 |
| market_separate154_expanded_depth1 | 2026-09-20 | premier_league | True | 0/80 | 0/1 | 0.0 | 10/6 | 5 |
| market_separate154_expanded_depth1 | 2026-09-20 | serie_a | True | 20/80 | 1/1 | 0.0 | 7/5 | 6 |
| market_separate154_expanded_depth1 | 2026-09-21 | bundesliga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth1 | 2026-09-21 | la_liga | True | 80/40 | 0.986158212231/1 | 0.0 | 24/17 | 12 |
| market_separate154_expanded_depth1 | 2026-09-21 | ligue_1 | True | 10/80 | 0.188324659247/1 | 0.0 | 9/4 | 8 |
| market_separate154_expanded_depth1 | 2026-09-21 | serie_a | True | 20/80 | 1/1 | 0.0 | 10/8 | 8 |
| market_separate154_expanded_depth1 | 2026-10-10 | bundesliga | False | 0/0 | 0/0 | 0.0 | 8/6 | 1 |
| market_separate154_expanded_depth1 | 2026-10-10 | la_liga | True | 80/40 | 0.839763245987/1 | 0.0 | 27/20 | 12 |
| market_separate154_expanded_depth1 | 2026-10-10 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 11/6 | 7 |
| market_separate154_expanded_depth1 | 2026-10-10 | premier_league | True | 0/80 | 0/1 | 0.0 | 10/6 | 10 |
| market_separate154_expanded_depth1 | 2026-10-10 | serie_a | True | 10/80 | 1/1 | 0.6 | 13/10 | 7 |
| market_separate154_expanded_depth1 | 2026-10-11 | bundesliga | True | 5/80 | 1/1 | 0.0 | 9/7 | 6 |
| market_separate154_expanded_depth1 | 2026-10-11 | la_liga | True | 80/40 | 0.935264255059/1 | 0.0 | 29/22 | 12 |
| market_separate154_expanded_depth1 | 2026-10-11 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 17/12 | 3 |
| market_separate154_expanded_depth1 | 2026-10-11 | premier_league | True | 0/5 | 0/1 | 0.0 | 15/11 | 10 |
| market_separate154_expanded_depth1 | 2026-10-11 | serie_a | False | 0/0 | 0/0 | 0.0 | 18/13 | 3 |
| market_separate154_expanded_depth1 | 2026-10-12 | la_liga | True | 80/40 | 0.935264255059/1 | 0.1 | 29/22 | 16 |
| market_separate154_expanded_depth1 | 2026-10-12 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 18/13 | 8 |
| market_separate154_expanded_depth1 | 2026-10-12 | serie_a | True | 10/80 | 1/0.610629050712 | 0.0 | 18/13 | 8 |
| market_separate154_expanded_depth1 | 2026-10-13 | la_liga | True | 80/40 | 0.279601581998/1 | 0.4 | 32/23 | 15 |
| market_separate154_expanded_depth1 | 2026-10-13 | premier_league | True | 0/80 | 0/0.899099772098 | 0.4 | 20/14 | 9 |
| market_separate154_expanded_depth1 | 2026-10-13 | serie_a | True | 10/80 | 1/0.503010010144 | 0.0 | 20/15 | 8 |
| market_separate154_expanded_depth1 | 2026-10-17 | bundesliga | True | 5/80 | 1/1 | 0.0 | 9/7 | 9 |
| market_separate154_expanded_depth1 | 2026-10-17 | la_liga | True | 80/80 | 0.484701746776/1 | 0.7 | 36/27 | 12 |
| market_separate154_expanded_depth1 | 2026-10-17 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 18/13 | 9 |
| market_separate154_expanded_depth1 | 2026-10-17 | premier_league | True | 5/80 | 0.166766554242/0.809680626412 | 0.4 | 25/18 | 5 |
| market_separate154_expanded_depth1 | 2026-10-17 | serie_a | True | 10/80 | 1/0.445304155155 | 0.0 | 21/16 | 9 |
| market_separate154_expanded_depth1 | 2026-10-18 | bundesliga | True | 0/80 | 0/1 | 0.0 | 15/11 | 9 |
| market_separate154_expanded_depth1 | 2026-10-18 | la_liga | True | 80/80 | 0.46686101108/0.752839632163 | 0.6 | 39/29 | 12 |
| market_separate154_expanded_depth1 | 2026-10-18 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 20/15 | 9 |
| market_separate154_expanded_depth1 | 2026-10-18 | premier_league | True | 5/80 | 0.166766554242/0.809680626412 | 0.0 | 25/18 | 9 |
| market_separate154_expanded_depth1 | 2026-10-18 | serie_a | True | 10/80 | 1/0.54885884189 | 0.0 | 26/20 | 6 |
| market_separate154_expanded_depth1 | 2026-10-19 | la_liga | True | 80/80 | 0.46686101108/0.752839632163 | 0.6 | 39/29 | 16 |
| market_separate154_expanded_depth1 | 2026-10-19 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 26/20 | 9 |
| market_separate154_expanded_depth1 | 2026-10-19 | serie_a | True | 10/80 | 1/0.54885884189 | 0.0 | 26/20 | 10 |
| market_separate154_expanded_depth1 | 2026-10-20 | la_liga | True | 80/80 | 0.316062883385/0.725010864276 | 0.3 | 41/30 | 16 |
| market_separate154_expanded_depth1 | 2026-10-20 | premier_league | True | 5/5 | 0.12455054989/1 | 0.0 | 29/20 | 10 |
| market_separate154_expanded_depth1 | 2026-10-20 | serie_a | True | 5/80 | 0.668631523659/0.54885884189 | 0.0 | 28/20 | 10 |
| market_separate154_expanded_depth1 | 2026-10-22 | la_liga | True | 80/80 | 0.429690887435/0.812625659655 | 0.3 | 45/33 | 13 |
| market_separate154_expanded_depth1 | 2026-10-24 | bundesliga | True | 0/80 | 0/0.822510449476 | 0.0 | 18/14 | 9 |
| market_separate154_expanded_depth1 | 2026-10-24 | la_liga | True | 80/80 | 0.36199633931/0.797558312624 | 0.3 | 47/34 | 12 |
| market_separate154_expanded_depth1 | 2026-10-24 | ligue_1 | True | 0/40 | 0/1 | 0.0 | 27/21 | 9 |
| market_separate154_expanded_depth1 | 2026-10-24 | premier_league | True | 0/5 | 0/1 | 0.0 | 30/21 | 10 |
| market_separate154_expanded_depth1 | 2026-10-24 | serie_a | True | 5/80 | 1/0.510211950305 | -0.1 | 30/22 | 10 |
| market_separate154_expanded_depth1 | 2026-10-25 | bundesliga | True | 0/80 | 0/1 | 0.0 | 24/18 | 9 |
| market_separate154_expanded_depth1 | 2026-10-25 | la_liga | True | 80/80 | 0.36199633931/0.797558312624 | 0.3 | 47/34 | 15 |
| market_separate154_expanded_depth1 | 2026-10-25 | ligue_1 | True | 0/40 | 0/1 | 0.0 | 27/21 | 10 |
| market_separate154_expanded_depth1 | 2026-10-25 | premier_league | True | 0/5 | 0/0.415329525287 | 0.0 | 34/25 | 10 |
| market_separate154_expanded_depth1 | 2026-10-25 | serie_a | True | 5/80 | 1/0.861491845394 | 0.0 | 32/24 | 11 |
| market_separate154_expanded_depth1 | 2026-10-26 | bundesliga | True | 0/80 | 0/1 | 0.0 | 24/18 | 11 |
| market_separate154_expanded_depth1 | 2026-10-26 | la_liga | True | 80/80 | 0.464861932177/0.797558312624 | 0.2 | 48/34 | 18 |
| market_separate154_expanded_depth1 | 2026-10-26 | ligue_1 | True | 0/20 | 0/1 | 0.0 | 29/23 | 10 |
| market_separate154_expanded_depth1 | 2026-10-26 | premier_league | True | 0/5 | 0/0.415329525287 | 0.0 | 34/25 | 15 |
| market_separate154_expanded_depth1 | 2026-10-26 | serie_a | True | 5/80 | 1/0.861491845394 | 0.0 | 32/24 | 16 |
| market_separate154_expanded_depth1 | 2026-10-27 | la_liga | True | 80/80 | 0.619569853529/0.856428812938 | 0.0 | 51/35 | 17 |
| market_separate154_expanded_depth1 | 2026-10-28 | serie_a | True | 5/80 | 1/0.809032352141 | 0.0 | 36/28 | 14 |
| market_separate154_expanded_depth1 | 2026-10-29 | serie_a | True | 10/80 | 1/0.371491384329 | -0.1 | 38/30 | 15 |
| market_separate154_expanded_depth1 | 2026-10-30 | serie_a | True | 10/80 | 1/0.374325294997 | 0.0 | 40/32 | 18 |
| market_separate154_expanded_depth2 | 2026-09-04 | la_liga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth2 | 2026-09-05 | la_liga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth2 | 2026-09-06 | la_liga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth2 | 2026-09-07 | la_liga | False | 0/0 | 0/0 | 0.0 | 3/2 | 3 |
| market_separate154_expanded_depth2 | 2026-09-08 | la_liga | False | 0/0 | 0/0 | 0.0 | 6/5 | 3 |
| market_separate154_expanded_depth2 | 2026-09-12 | la_liga | True | 80/40 | 1/1 | 0.2 | 6/5 | 5 |
| market_separate154_expanded_depth2 | 2026-09-12 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth2 | 2026-09-12 | premier_league | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth2 | 2026-09-12 | serie_a | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth2 | 2026-09-13 | la_liga | True | 80/80 | 0.27889198093/1 | 0.0 | 9/6 | 5 |
| market_separate154_expanded_depth2 | 2026-09-13 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth2 | 2026-09-13 | premier_league | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth2 | 2026-09-13 | serie_a | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth2 | 2026-09-14 | la_liga | True | 0/40 | 0/1 | 0.0 | 11/7 | 7 |
| market_separate154_expanded_depth2 | 2026-09-14 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth2 | 2026-09-14 | serie_a | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth2 | 2026-09-15 | la_liga | True | 0/40 | 0/1 | 0.1 | 14/10 | 6 |
| market_separate154_expanded_depth2 | 2026-09-15 | premier_league | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth2 | 2026-09-15 | serie_a | False | 0/0 | 0/0 | 0.0 | 5/3 | 2 |
| market_separate154_expanded_depth2 | 2026-09-16 | la_liga | True | 0/40 | 0/1 | 0.1 | 14/10 | 7 |
| market_separate154_expanded_depth2 | 2026-09-17 | la_liga | True | 80/40 | 0.186621716103/1 | 0.0 | 18/12 | 6 |
| market_separate154_expanded_depth2 | 2026-09-18 | la_liga | True | 80/40 | 0.363349626514/1 | 0.0 | 20/13 | 7 |
| market_separate154_expanded_depth2 | 2026-09-19 | bundesliga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth2 | 2026-09-19 | la_liga | True | 80/40 | 0.405869237304/1 | 0.0 | 21/14 | 8 |
| market_separate154_expanded_depth2 | 2026-09-19 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 8/3 | 1 |
| market_separate154_expanded_depth2 | 2026-09-19 | premier_league | False | 0/0 | 0/0 | 0.0 | 9/5 | 1 |
| market_separate154_expanded_depth2 | 2026-09-19 | serie_a | False | 0/0 | 0/0 | 0.0 | 7/5 | 3 |
| market_separate154_expanded_depth2 | 2026-09-20 | bundesliga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth2 | 2026-09-20 | la_liga | True | 80/40 | 0.405869237304/1 | 0.0 | 21/14 | 11 |
| market_separate154_expanded_depth2 | 2026-09-20 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 9/4 | 2 |
| market_separate154_expanded_depth2 | 2026-09-20 | premier_league | True | 0/80 | 0/1 | 0.0 | 10/6 | 5 |
| market_separate154_expanded_depth2 | 2026-09-20 | serie_a | True | 10/80 | 1/1 | 0.0 | 7/5 | 6 |
| market_separate154_expanded_depth2 | 2026-09-21 | bundesliga | False | 0/0 | 0/0 | 0.0 | 0/0 | 0 |
| market_separate154_expanded_depth2 | 2026-09-21 | la_liga | True | 80/40 | 0.325416232842/1 | 0.0 | 24/17 | 12 |
| market_separate154_expanded_depth2 | 2026-09-21 | ligue_1 | True | 5/80 | 1/1 | 0.0 | 9/4 | 8 |
| market_separate154_expanded_depth2 | 2026-09-21 | serie_a | True | 10/80 | 1/1 | 0.0 | 10/8 | 8 |
| market_separate154_expanded_depth2 | 2026-10-10 | bundesliga | False | 0/0 | 0/0 | 0.0 | 8/6 | 1 |
| market_separate154_expanded_depth2 | 2026-10-10 | la_liga | True | 80/40 | 0.31401575313/1 | 0.0 | 27/20 | 12 |
| market_separate154_expanded_depth2 | 2026-10-10 | ligue_1 | True | 5/80 | 0.80324504779/1 | 0.0 | 11/6 | 7 |
| market_separate154_expanded_depth2 | 2026-10-10 | premier_league | True | 0/80 | 0/1 | 0.0 | 10/6 | 10 |
| market_separate154_expanded_depth2 | 2026-10-10 | serie_a | True | 5/80 | 1/1 | 0.0 | 13/10 | 7 |
| market_separate154_expanded_depth2 | 2026-10-11 | bundesliga | True | 5/80 | 1/1 | 0.0 | 9/7 | 6 |
| market_separate154_expanded_depth2 | 2026-10-11 | la_liga | True | 80/40 | 0.360885584843/1 | 0.7 | 29/22 | 12 |
| market_separate154_expanded_depth2 | 2026-10-11 | ligue_1 | False | 0/0 | 0/0 | 0.0 | 17/12 | 3 |
| market_separate154_expanded_depth2 | 2026-10-11 | premier_league | True | 0/20 | 0/1 | 0.7 | 15/11 | 10 |
| market_separate154_expanded_depth2 | 2026-10-11 | serie_a | False | 0/0 | 0/0 | 0.0 | 18/13 | 3 |
| market_separate154_expanded_depth2 | 2026-10-12 | la_liga | True | 80/40 | 0.360885584843/1 | 0.3 | 29/22 | 16 |
| market_separate154_expanded_depth2 | 2026-10-12 | ligue_1 | True | 0/80 | 0/0.875388919603 | 0.0 | 18/13 | 8 |
| market_separate154_expanded_depth2 | 2026-10-12 | serie_a | True | 5/80 | 1/0.875245764493 | 0.0 | 18/13 | 8 |
| market_separate154_expanded_depth2 | 2026-10-13 | la_liga | True | 80/40 | 0.08916625559/1 | 0.4 | 32/23 | 15 |
| market_separate154_expanded_depth2 | 2026-10-13 | premier_league | True | 80/80 | 0.0932030965767/0.835992832778 | 0.5 | 20/14 | 9 |
| market_separate154_expanded_depth2 | 2026-10-13 | serie_a | True | 5/80 | 1/0.801474552152 | 0.8 | 20/15 | 8 |
| market_separate154_expanded_depth2 | 2026-10-17 | bundesliga | True | 5/80 | 1/1 | 0.0 | 9/7 | 9 |
| market_separate154_expanded_depth2 | 2026-10-17 | la_liga | True | 80/80 | 0.173788701686/1 | 0.8 | 36/27 | 12 |
| market_separate154_expanded_depth2 | 2026-10-17 | ligue_1 | True | 0/80 | 0/0.875388919603 | 0.0 | 18/13 | 9 |
| market_separate154_expanded_depth2 | 2026-10-17 | premier_league | True | 0/80 | 0/0.950265528341 | 0.7 | 25/18 | 5 |
| market_separate154_expanded_depth2 | 2026-10-17 | serie_a | True | 5/80 | 1/0.716748511521 | 0.8 | 21/16 | 9 |
| market_separate154_expanded_depth2 | 2026-10-18 | bundesliga | True | 0/80 | 0/1 | 0.0 | 15/11 | 9 |
| market_separate154_expanded_depth2 | 2026-10-18 | la_liga | True | 80/80 | 0.25026896313/0.774893591625 | 0.6 | 39/29 | 12 |
| market_separate154_expanded_depth2 | 2026-10-18 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 20/15 | 9 |
| market_separate154_expanded_depth2 | 2026-10-18 | premier_league | True | 0/80 | 0/0.950265528341 | 0.0 | 25/18 | 9 |
| market_separate154_expanded_depth2 | 2026-10-18 | serie_a | True | 5/80 | 1/0.839366636739 | 0.8 | 26/20 | 6 |
| market_separate154_expanded_depth2 | 2026-10-19 | la_liga | True | 80/80 | 0.25026896313/0.774893591625 | 0.6 | 39/29 | 16 |
| market_separate154_expanded_depth2 | 2026-10-19 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 26/20 | 9 |
| market_separate154_expanded_depth2 | 2026-10-19 | serie_a | True | 5/80 | 1/0.839366636739 | 0.0 | 26/20 | 10 |
| market_separate154_expanded_depth2 | 2026-10-20 | la_liga | True | 80/80 | 0.166127071313/0.750465845439 | 0.5 | 41/30 | 16 |
| market_separate154_expanded_depth2 | 2026-10-20 | premier_league | True | 0/80 | 0/0.695567149835 | 0.0 | 29/20 | 10 |
| market_separate154_expanded_depth2 | 2026-10-20 | serie_a | True | 5/80 | 1/0.839366636739 | 0.0 | 28/20 | 10 |
| market_separate154_expanded_depth2 | 2026-10-22 | la_liga | True | 80/80 | 0.184763647264/0.821177619327 | 0.6 | 45/33 | 13 |
| market_separate154_expanded_depth2 | 2026-10-24 | bundesliga | True | 0/80 | 0/1 | 0.0 | 18/14 | 9 |
| market_separate154_expanded_depth2 | 2026-10-24 | la_liga | True | 80/80 | 0.161425252834/0.808754584752 | 0.5 | 47/34 | 12 |
| market_separate154_expanded_depth2 | 2026-10-24 | ligue_1 | True | 0/10 | 0/1 | 0.0 | 27/21 | 9 |
| market_separate154_expanded_depth2 | 2026-10-24 | premier_league | True | 0/80 | 0/0.653373477849 | 0.0 | 30/21 | 10 |
| market_separate154_expanded_depth2 | 2026-10-24 | serie_a | True | 5/80 | 1/0.737870418053 | 0.0 | 30/22 | 10 |
| market_separate154_expanded_depth2 | 2026-10-25 | bundesliga | True | 0/80 | 0/0.777618962581 | 0.0 | 24/18 | 9 |
| market_separate154_expanded_depth2 | 2026-10-25 | la_liga | True | 80/80 | 0.161425252834/0.808754584752 | 0.3 | 47/34 | 15 |
| market_separate154_expanded_depth2 | 2026-10-25 | ligue_1 | True | 0/10 | 0/1 | 0.0 | 27/21 | 10 |
| market_separate154_expanded_depth2 | 2026-10-25 | premier_league | True | 0/80 | 0/0.312542517787 | 0.0 | 34/25 | 10 |
| market_separate154_expanded_depth2 | 2026-10-25 | serie_a | True | 5/80 | 1/1 | 0.0 | 32/24 | 11 |
| market_separate154_expanded_depth2 | 2026-10-26 | bundesliga | True | 0/80 | 0/0.777618962581 | 0.0 | 24/18 | 11 |
| market_separate154_expanded_depth2 | 2026-10-26 | la_liga | True | 80/80 | 0.254339592489/0.808754584752 | 0.3 | 48/34 | 18 |
| market_separate154_expanded_depth2 | 2026-10-26 | ligue_1 | True | 0/10 | 0/1 | 0.0 | 29/23 | 10 |
| market_separate154_expanded_depth2 | 2026-10-26 | premier_league | True | 0/80 | 0/0.312542517787 | 0.0 | 34/25 | 15 |
| market_separate154_expanded_depth2 | 2026-10-26 | serie_a | True | 5/80 | 1/1 | 0.0 | 32/24 | 16 |
| market_separate154_expanded_depth2 | 2026-10-27 | la_liga | True | 80/80 | 0.35526922732/0.872565820365 | 0.0 | 51/35 | 17 |
| market_separate154_expanded_depth2 | 2026-10-28 | serie_a | True | 5/80 | 1/0.875934526321 | 0.0 | 36/28 | 14 |
| market_separate154_expanded_depth2 | 2026-10-29 | serie_a | True | 5/80 | 1/0.525295440897 | 0.0 | 38/30 | 15 |
| market_separate154_expanded_depth2 | 2026-10-30 | serie_a | True | 5/80 | 1/0.484718967968 | 0.1 | 40/32 | 18 |

新增最高market_separate154_expanded_depth1_round94_25混淆矩阵[[96, 0, 22], [36, 8, 19], [33, 2, 42]]；平局命中8，误报2。
整日bootstrap：{'method': 'resample_whole_Beijing_days_across_leagues_with_replacement', 'repetitions': 10000, 'seed': 731, 'blocks': 31, 'denominator': 'variable_bootstrap_size_original_evaluation_remains_258', 'accuracy_percentile95_percent': [49.50373977615153, 63.63636363636363], 'accuracy_delta_vs_round94_percentile95_points': [-4.545454545454546, -0.4016064257028112], 'positive_delta_fraction_descriptive_only': 0.0106, 'selection_bias_corrected': False, 'not_future_success_probability': True}。
外层独立352次；额外OOF唯一拟合332次；二元收缩3024组，偏移3276组，NLL分解252组，最大标量误差5.22e-15。
342方案全量/五联赛/两月2736组指标全部复算；不筛目标、不拼接联赛赢家、不激活生产。
