# 第150轮：平局成对排序趋势树

真实三盘训练池1433场，完整目标258场、88折。新增最高147/258，继承历史最高153/258；目标至少168/258。
风险：同一队列已反复研究，选择偏差未校正，没有未触碰留出集；成对排序不确定平局发生率，可能损伤三类NLL；整日bootstrap仅为描述，不证明泛化。
同联赛严格目标北京日前历史，唯一日期60%/80%三段。平局头以季权重成对logistic损失拟合，树权重将两类总质量平衡；叶更新减全部历史季权重均值固定截距。条件主客头只拟合非平局，保留全部历史身份。学习率0.05、叶L2=0.3、叶25、截断2；旧季权重0.25。选择段三类NLL联合选0/5/10/20/40/80轮与连续收缩；校准段选-0.4至0.8的13档平局偏移，NLL增加≤0.01，最大化加权命中率−0.05×改判率；保持条件主客比例。完整历史重拟合。资格不足精确盘口；0权重仍可用非零历史偏移。四纯模型、八固定融合，294方案全目标。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_rank150_compact_depth1 | 143 | 55.4264 | 0.971727 | 0.576168 | 0.054543 | 2/21 |
| market_rank150_compact_depth1_market25 | 139 | 53.8760 | 0.960662 | 0.569312 | 0.077467 | 3/24 |
| market_rank150_compact_depth1_round94_25 | 147 | 56.9767 | 0.960260 | 0.569165 | 0.070564 | 2/22 |
| market_rank150_compact_depth2 | 137 | 53.1008 | 0.982899 | 0.582891 | 0.088297 | 5/26 |
| market_rank150_compact_depth2_market25 | 141 | 54.6512 | 0.963586 | 0.570972 | 0.064270 | 3/25 |
| market_rank150_compact_depth2_round94_25 | 146 | 56.5891 | 0.963266 | 0.570833 | 0.067733 | 4/25 |
| market_rank150_expanded_depth1 | 136 | 52.7132 | 0.979264 | 0.581589 | 0.018806 | 3/26 |
| market_rank150_expanded_depth1_market25 | 140 | 54.2636 | 0.961988 | 0.570154 | 0.065835 | 3/26 |
| market_rank150_expanded_depth1_round94_25 | 147 | 56.9767 | 0.961259 | 0.570161 | 0.057117 | 3/27 |
| market_rank150_expanded_depth2 | 142 | 55.0388 | 0.974982 | 0.579314 | 0.058775 | 3/26 |
| market_rank150_expanded_depth2_market25 | 140 | 54.2636 | 0.960783 | 0.569701 | 0.065611 | 3/27 |
| market_rank150_expanded_depth2_round94_25 | 145 | 56.2016 | 0.960231 | 0.569634 | 0.066745 | 4/27 |

| 模型 | 学习折/88 | 0/5/10/20/40/80折数 | 0权重目标 | 资格不足目标 |
|---|---:|---|---:|---:|
| market_rank150_compact_depth1 | 88 | 38/7/5/8/6/24 | 112 | 0 |
| market_rank150_compact_depth2 | 88 | 20/14/21/12/7/14 | 55 | 0 |
| market_rank150_expanded_depth1 | 88 | 34/4/2/7/8/33 | 103 | 0 |
| market_rank150_expanded_depth2 | 88 | 25/14/11/7/8/23 | 67 | 0 |

| 模型 | 偏移:折数 |
|---|---|
| market_rank150_compact_depth1 | -0.4:0, -0.3:0, -0.2:6, -0.1:3, 0.0:18, 0.1:5, 0.2:17, 0.3:17, 0.4:9, 0.5:5, 0.6:8, 0.7:0, 0.8:0 |
| market_rank150_compact_depth2 | -0.4:0, -0.3:0, -0.2:5, -0.1:5, 0.0:19, 0.1:9, 0.2:14, 0.3:15, 0.4:12, 0.5:8, 0.6:1, 0.7:0, 0.8:0 |
| market_rank150_expanded_depth1 | -0.4:2, -0.3:1, -0.2:9, -0.1:9, 0.0:19, 0.1:4, 0.2:8, 0.3:15, 0.4:13, 0.5:2, 0.6:6, 0.7:0, 0.8:0 |
| market_rank150_expanded_depth2 | -0.4:0, -0.3:2, -0.2:10, -0.1:8, 0.0:12, 0.1:6, 0.2:12, 0.3:23, 0.4:7, 0.5:0, 0.6:8, 0.7:0, 0.8:0 |

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_rank150_compact_depth1 | market_decision149_compact_depth1 | 14/6 | 8 | -0.014684 | -0.010160 |
| market_rank150_compact_depth1 | market_hierarchy148_compact_depth1 | 15/12 | 3 | 0.007032 | 0.004358 |
| market_rank150_compact_depth1_market25 | market_decision149_compact_depth1_market25 | 2/1 | 1 | -0.002601 | -0.001745 |
| market_rank150_compact_depth1_market25 | market_hierarchy148_compact_depth1_market25 | 2/1 | 1 | 0.000067 | -0.000132 |
| market_rank150_compact_depth1_round94_25 | market_decision149_compact_depth1_round94_25 | 2/1 | 1 | -0.002754 | -0.001928 |
| market_rank150_compact_depth1_round94_25 | market_hierarchy148_compact_depth1_round94_25 | 3/1 | 2 | 0.000346 | 0.000168 |
| market_rank150_compact_depth2 | market_decision149_compact_depth2 | 9/5 | 4 | -0.017476 | -0.013592 |
| market_rank150_compact_depth2 | market_hierarchy148_compact_depth2 | 13/15 | -2 | 0.014712 | 0.007885 |
| market_rank150_compact_depth2_market25 | market_decision149_compact_depth2_market25 | 0/1 | -1 | -0.003928 | -0.002725 |
| market_rank150_compact_depth2_market25 | market_hierarchy148_compact_depth2_market25 | 3/0 | 3 | 0.002187 | 0.000793 |
| market_rank150_compact_depth2_round94_25 | market_decision149_compact_depth2_round94_25 | 2/0 | 2 | -0.003992 | -0.002928 |
| market_rank150_compact_depth2_round94_25 | market_hierarchy148_compact_depth2_round94_25 | 3/3 | 0 | 0.002429 | 0.001051 |
| market_rank150_expanded_depth1 | market_decision149_expanded_depth1 | 6/4 | 2 | -0.009396 | -0.006068 |
| market_rank150_expanded_depth1 | market_hierarchy148_expanded_depth1 | 12/15 | -3 | 0.014201 | 0.009423 |
| market_rank150_expanded_depth1_market25 | market_decision149_expanded_depth1_market25 | 2/0 | 2 | -0.001740 | -0.001149 |
| market_rank150_expanded_depth1_market25 | market_hierarchy148_expanded_depth1_market25 | 3/2 | 1 | 0.001488 | 0.000771 |
| market_rank150_expanded_depth1_round94_25 | market_decision149_expanded_depth1_round94_25 | 4/0 | 4 | -0.001776 | -0.001268 |
| market_rank150_expanded_depth1_round94_25 | market_hierarchy148_expanded_depth1_round94_25 | 2/4 | -2 | 0.001523 | 0.001121 |
| market_rank150_expanded_depth2 | market_decision149_expanded_depth2 | 11/8 | 3 | -0.004092 | -0.002513 |
| market_rank150_expanded_depth2 | market_hierarchy148_expanded_depth2 | 15/14 | 1 | 0.011201 | 0.006960 |
| market_rank150_expanded_depth2_market25 | market_decision149_expanded_depth2_market25 | 1/3 | -2 | -0.001196 | -0.000507 |
| market_rank150_expanded_depth2_market25 | market_hierarchy148_expanded_depth2_market25 | 1/2 | -1 | 0.000741 | 0.000406 |
| market_rank150_expanded_depth2_round94_25 | market_decision149_expanded_depth2_round94_25 | 2/2 | 0 | -0.000437 | -0.000306 |
| market_rank150_expanded_depth2_round94_25 | market_hierarchy148_expanded_depth2_round94_25 | 2/4 | -2 | 0.000742 | 0.000670 |

## by_league

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| bundesliga | market_rank150_compact_depth1 | 36 | 21 | 1.049359 | 0.630822 | 0.160897 |
| bundesliga | market_rank150_compact_depth1_market25 | 36 | 20 | 1.033027 | 0.622273 | 0.163123 |
| bundesliga | market_rank150_compact_depth1_round94_25 | 36 | 21 | 1.023335 | 0.616535 | 0.182003 |
| bundesliga | market_rank150_compact_depth2 | 36 | 20 | 1.062774 | 0.638621 | 0.158121 |
| bundesliga | market_rank150_compact_depth2_market25 | 36 | 20 | 1.036362 | 0.624116 | 0.170454 |
| bundesliga | market_rank150_compact_depth2_round94_25 | 36 | 21 | 1.026592 | 0.618365 | 0.183878 |
| bundesliga | market_rank150_expanded_depth1 | 36 | 21 | 1.033714 | 0.621993 | 0.192196 |
| bundesliga | market_rank150_expanded_depth1_market25 | 36 | 20 | 1.029214 | 0.620128 | 0.139541 |
| bundesliga | market_rank150_expanded_depth1_round94_25 | 36 | 21 | 1.019432 | 0.614392 | 0.214285 |
| bundesliga | market_rank150_expanded_depth2 | 36 | 20 | 1.031666 | 0.621215 | 0.135279 |
| bundesliga | market_rank150_expanded_depth2_market25 | 36 | 20 | 1.028985 | 0.620153 | 0.139051 |
| bundesliga | market_rank150_expanded_depth2_round94_25 | 36 | 21 | 1.019114 | 0.614345 | 0.186094 |
| la_liga | market_rank150_compact_depth1 | 69 | 41 | 0.937760 | 0.553670 | 0.128988 |
| la_liga | market_rank150_compact_depth1_market25 | 69 | 37 | 0.934466 | 0.553374 | 0.142989 |
| la_liga | market_rank150_compact_depth1_round94_25 | 69 | 42 | 0.944371 | 0.558557 | 0.136472 |
| la_liga | market_rank150_compact_depth2 | 69 | 38 | 0.940162 | 0.557986 | 0.050714 |
| la_liga | market_rank150_compact_depth2_market25 | 69 | 37 | 0.935427 | 0.554468 | 0.154215 |
| la_liga | market_rank150_compact_depth2_round94_25 | 69 | 41 | 0.945005 | 0.559552 | 0.101972 |
| la_liga | market_rank150_expanded_depth1 | 69 | 36 | 0.948997 | 0.562548 | 0.116233 |
| la_liga | market_rank150_expanded_depth1_market25 | 69 | 37 | 0.935794 | 0.554099 | 0.161051 |
| la_liga | market_rank150_expanded_depth1_round94_25 | 69 | 41 | 0.944861 | 0.559626 | 0.132210 |
| la_liga | market_rank150_expanded_depth2 | 69 | 41 | 0.946141 | 0.561953 | 0.132803 |
| la_liga | market_rank150_expanded_depth2_market25 | 69 | 37 | 0.934478 | 0.553886 | 0.142294 |
| la_liga | market_rank150_expanded_depth2_round94_25 | 69 | 40 | 0.944785 | 0.559726 | 0.090935 |
| ligue_1 | market_rank150_compact_depth1 | 43 | 26 | 0.910969 | 0.537039 | 0.116824 |
| ligue_1 | market_rank150_compact_depth1_market25 | 43 | 25 | 0.900466 | 0.527204 | 0.152028 |
| ligue_1 | market_rank150_compact_depth1_round94_25 | 43 | 25 | 0.913229 | 0.531811 | 0.156841 |
| ligue_1 | market_rank150_compact_depth2 | 43 | 22 | 0.953118 | 0.563400 | 0.172163 |
| ligue_1 | market_rank150_compact_depth2_market25 | 43 | 25 | 0.911842 | 0.534039 | 0.130109 |
| ligue_1 | market_rank150_compact_depth2_round94_25 | 43 | 25 | 0.925666 | 0.539085 | 0.175503 |
| ligue_1 | market_rank150_expanded_depth1 | 43 | 25 | 0.928111 | 0.548318 | 0.112761 |
| ligue_1 | market_rank150_expanded_depth1_market25 | 43 | 25 | 0.904687 | 0.529853 | 0.153670 |
| ligue_1 | market_rank150_expanded_depth1_round94_25 | 43 | 25 | 0.914643 | 0.533413 | 0.179004 |
| ligue_1 | market_rank150_expanded_depth2 | 43 | 25 | 0.927385 | 0.547862 | 0.112778 |
| ligue_1 | market_rank150_expanded_depth2_market25 | 43 | 25 | 0.904471 | 0.529715 | 0.153789 |
| ligue_1 | market_rank150_expanded_depth2_round94_25 | 43 | 25 | 0.914434 | 0.533303 | 0.178755 |
| premier_league | market_rank150_compact_depth1 | 50 | 21 | 1.039184 | 0.625575 | 0.072880 |
| premier_league | market_rank150_compact_depth1_market25 | 50 | 23 | 1.025314 | 0.616942 | 0.113495 |
| premier_league | market_rank150_compact_depth1_round94_25 | 50 | 24 | 1.025586 | 0.619015 | 0.060008 |
| premier_league | market_rank150_compact_depth2 | 50 | 21 | 1.042697 | 0.625372 | 0.149726 |
| premier_league | market_rank150_compact_depth2_market25 | 50 | 23 | 1.026183 | 0.616955 | 0.106539 |
| premier_league | market_rank150_compact_depth2_round94_25 | 50 | 25 | 1.026159 | 0.618621 | 0.055682 |
| premier_league | market_rank150_expanded_depth1 | 50 | 21 | 1.040424 | 0.627977 | 0.144543 |
| premier_league | market_rank150_expanded_depth1_market25 | 50 | 23 | 1.027892 | 0.618776 | 0.066322 |
| premier_league | market_rank150_expanded_depth1_round94_25 | 50 | 25 | 1.028240 | 0.620579 | 0.063591 |
| premier_league | market_rank150_expanded_depth2 | 50 | 21 | 1.023653 | 0.616790 | 0.121465 |
| premier_league | market_rank150_expanded_depth2_market25 | 50 | 23 | 1.022817 | 0.615766 | 0.064802 |
| premier_league | market_rank150_expanded_depth2_round94_25 | 50 | 24 | 1.022939 | 0.617388 | 0.034068 |
| serie_a | market_rank150_compact_depth1 | 60 | 34 | 0.951539 | 0.556121 | 0.107259 |
| serie_a | market_rank150_compact_depth1_market25 | 60 | 34 | 0.936633 | 0.546349 | 0.085534 |
| serie_a | market_rank150_compact_depth1_round94_25 | 60 | 35 | 0.919953 | 0.538173 | 0.123449 |
| serie_a | market_rank150_compact_depth2 | 60 | 36 | 0.955631 | 0.556661 | 0.135227 |
| serie_a | market_rank150_compact_depth2_market25 | 60 | 36 | 0.937224 | 0.546214 | 0.096522 |
| serie_a | market_rank150_compact_depth2_round94_25 | 60 | 34 | 0.920806 | 0.538218 | 0.166420 |
| serie_a | market_rank150_expanded_depth1 | 60 | 33 | 0.967094 | 0.564429 | 0.056264 |
| serie_a | market_rank150_expanded_depth1_market25 | 60 | 35 | 0.937922 | 0.546997 | 0.070392 |
| serie_a | market_rank150_expanded_depth1_round94_25 | 60 | 35 | 0.922803 | 0.540057 | 0.079060 |
| serie_a | market_rank150_expanded_depth2 | 60 | 35 | 0.967690 | 0.565450 | 0.066088 |
| serie_a | market_rank150_expanded_depth2_market25 | 60 | 35 | 0.938775 | 0.547885 | 0.086306 |
| serie_a | market_rank150_expanded_depth2_round94_25 | 60 | 35 | 0.923228 | 0.540443 | 0.114644 |

## by_month

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| 2026-09 | market_rank150_compact_depth1 | 106 | 51 | 1.016221 | 0.609252 | 0.086713 |
| 2026-09 | market_rank150_compact_depth1_market25 | 106 | 49 | 1.002668 | 0.600460 | 0.124595 |
| 2026-09 | market_rank150_compact_depth1_round94_25 | 106 | 52 | 1.002143 | 0.600088 | 0.062176 |
| 2026-09 | market_rank150_compact_depth2 | 106 | 45 | 1.036500 | 0.620905 | 0.090530 |
| 2026-09 | market_rank150_compact_depth2_market25 | 106 | 50 | 1.008446 | 0.603517 | 0.109128 |
| 2026-09 | market_rank150_compact_depth2_round94_25 | 106 | 53 | 1.007791 | 0.603140 | 0.080597 |
| 2026-09 | market_rank150_expanded_depth1 | 106 | 48 | 1.039344 | 0.624916 | 0.085731 |
| 2026-09 | market_rank150_expanded_depth1_market25 | 106 | 49 | 1.008123 | 0.604039 | 0.104110 |
| 2026-09 | market_rank150_expanded_depth1_round94_25 | 106 | 52 | 1.007999 | 0.603817 | 0.040854 |
| 2026-09 | market_rank150_expanded_depth2 | 106 | 49 | 1.018834 | 0.613563 | 0.103731 |
| 2026-09 | market_rank150_expanded_depth2_market25 | 106 | 50 | 1.003793 | 0.601629 | 0.117339 |
| 2026-09 | market_rank150_expanded_depth2_round94_25 | 106 | 51 | 1.003291 | 0.601251 | 0.068747 |
| 2026-10 | market_rank150_compact_depth1 | 152 | 92 | 0.940698 | 0.553097 | 0.103020 |
| 2026-10 | market_rank150_compact_depth1_market25 | 152 | 90 | 0.931368 | 0.547590 | 0.079825 |
| 2026-10 | market_rank150_compact_depth1_round94_25 | 152 | 95 | 0.931051 | 0.547601 | 0.101162 |
| 2026-10 | market_rank150_compact_depth2 | 152 | 92 | 0.945519 | 0.556381 | 0.155201 |
| 2026-10 | market_rank150_compact_depth2_market25 | 152 | 91 | 0.932303 | 0.548276 | 0.085373 |
| 2026-10 | market_rank150_compact_depth2_round94_25 | 152 | 93 | 0.932216 | 0.548304 | 0.095219 |
| 2026-10 | market_rank150_expanded_depth1 | 152 | 88 | 0.937366 | 0.551373 | 0.069880 |
| 2026-10 | market_rank150_expanded_depth1_market25 | 152 | 91 | 0.929815 | 0.546524 | 0.081436 |
| 2026-10 | market_rank150_expanded_depth1_round94_25 | 152 | 95 | 0.928664 | 0.546690 | 0.099550 |
| 2026-10 | market_rank150_expanded_depth2 | 152 | 93 | 0.944401 | 0.555430 | 0.099858 |
| 2026-10 | market_rank150_expanded_depth2_market25 | 152 | 90 | 0.930790 | 0.547435 | 0.075012 |
| 2026-10 | market_rank150_expanded_depth2_round94_25 | 152 | 94 | 0.930202 | 0.547585 | 0.092696 |

| 排序方案 | 主胜AUC | 平局AUC | 客胜AUC |
|---|---:|---:|---:|
| market | 0.719189 | 0.654701 | 0.730143 |
| round94_best | 0.717676 | 0.608628 | 0.732439 |
| market_rank150_compact_depth1 | 0.712288 | 0.579162 | 0.736170 |
| market_rank150_compact_depth1_market25 | 0.718099 | 0.630688 | 0.733659 |
| market_rank150_compact_depth1_round94_25 | 0.722881 | 0.600163 | 0.736744 |
| market_rank150_compact_depth2 | 0.702966 | 0.566463 | 0.728923 |
| market_rank150_compact_depth2_market25 | 0.716162 | 0.624908 | 0.732367 |
| market_rank150_compact_depth2_round94_25 | 0.719431 | 0.591453 | 0.735883 |
| market_rank150_expanded_depth1 | 0.701211 | 0.551567 | 0.737461 |
| market_rank150_expanded_depth1_market25 | 0.717131 | 0.610256 | 0.733874 |
| market_rank150_expanded_depth1_round94_25 | 0.722276 | 0.595360 | 0.738394 |
| market_rank150_expanded_depth2 | 0.705327 | 0.584860 | 0.734017 |
| market_rank150_expanded_depth2_market25 | 0.718099 | 0.626536 | 0.734376 |
| market_rank150_expanded_depth2_round94_25 | 0.721852 | 0.600895 | 0.737318 |

352次独立重拟合，2112组收缩、4576组偏移、38105组中心化核验；目标污染352组，校准监督隔离352组。标量概率误差2.22e-16；调参/重拟合概率误差3.33e-16/3.33e-16；排序损失误差2.22e-16/2.22e-16。
新增最高market_rank150_compact_depth1_round94_25整日bootstrap95%描述区间49.7925%至64.1439%；混淆矩阵[[95, 1, 22], [37, 8, 18], [32, 1, 44]]。
2352组全量/联赛/月指标独立复算；完整分段身份、选轮、权重与偏移见风险JSON。不拼接联赛赢家，不自动激活生产。
