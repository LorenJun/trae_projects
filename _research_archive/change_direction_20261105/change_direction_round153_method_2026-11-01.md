# 第153轮：平局过程几何与主客方向双输入

真实三盘历史1433场，完整目标258场、88折。新增最高148/258；继承历史最高153/258；目标至少168/258。
风险：绝对差可能损失有用方向信息，平局头还移除了28维调整状态字段；不能把结果差归因为单一绝对值效果。小校准段和共享OOF训练资料仍有方差与相关性。重复研究258场的选择偏差未校正，没有未触碰留出集；整日bootstrap仅为描述。
平局头54/118维：两队24维过程均值与绝对差、两组预期过程总和与绝对差、两项合计变化；扩展比分状态暴露前48维差取绝对值，后16维均值保留。主客条件头保持58/122维原始方向输入及非平局监督。过程摘要交换不变是代数性质，不代表真实主客比赛或最终三类预测等价。
日期、资格及选择协议保持第152轮：每个历史北京日仅用同联赛严格更早数据训练并冻结六检查点。外层仅消费本季目标日前历史日，以75%日期边界选轮/校准，至少3日、两段各至少5行，每个历史日拟合至少30行且三类齐全，资格不足精确market。两个二元NLL树，旧季权重0.25，学习率0.05、叶L2=0.3、有效叶25、截断2、种子143。联合NLL选轮和连续收缩；13档平局偏移在NLL增加≤0.01内最大化命中率−0.05×改判率。最后完整过去重拟合。较早标签允许进入较晚历史日训练；校准标签不能影响较早选轮。校准到选轮污染验收为12组合成模型，真实窗口另逐项核对身份，不冒称352组该项实验。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_geometry153_compact_depth1 | 136 | 52.7132 | 0.967129 | 0.574754 | 0.055026 | 5/30 |
| market_geometry153_compact_depth1_market25 | 140 | 54.2636 | 0.960112 | 0.569191 | 0.065670 | 4/28 |
| market_geometry153_compact_depth1_round94_25 | 147 | 56.9767 | 0.959739 | 0.569114 | 0.059284 | 3/25 |
| market_geometry153_compact_depth2 | 135 | 52.3256 | 0.973823 | 0.577570 | 0.042726 | 5/28 |
| market_geometry153_compact_depth2_market25 | 138 | 53.4884 | 0.961025 | 0.569614 | 0.063287 | 5/27 |
| market_geometry153_compact_depth2_round94_25 | 144 | 55.8140 | 0.960027 | 0.569307 | 0.065390 | 3/24 |
| market_geometry153_expanded_depth1 | 137 | 53.1008 | 0.964887 | 0.572641 | 0.060397 | 6/30 |
| market_geometry153_expanded_depth1_market25 | 141 | 54.6512 | 0.958848 | 0.568423 | 0.067574 | 5/28 |
| market_geometry153_expanded_depth1_round94_25 | 148 | 57.3643 | 0.957797 | 0.567996 | 0.058516 | 3/27 |
| market_geometry153_expanded_depth2 | 133 | 51.5504 | 0.968966 | 0.576767 | 0.045226 | 7/33 |
| market_geometry153_expanded_depth2_market25 | 142 | 55.0388 | 0.959378 | 0.568985 | 0.065084 | 5/26 |
| market_geometry153_expanded_depth2_round94_25 | 145 | 56.2016 | 0.958673 | 0.568895 | 0.045793 | 4/27 |

| 模型 | 学习折/88 | 0/5/10/20/40/80折数 | 0权重目标 | 资格不足目标 |
|---|---:|---|---:|---:|
| market_geometry153_compact_depth1 | 63 | 36/8/3/15/20/6 | 115 | 82 |
| market_geometry153_compact_depth2 | 63 | 48/0/13/6/14/7 | 155 | 82 |
| market_geometry153_expanded_depth1 | 63 | 31/18/7/4/2/26 | 99 | 82 |
| market_geometry153_expanded_depth2 | 63 | 28/13/5/6/1/35 | 91 | 82 |

| 模型 | 选轮行数最小/中位/最大 | 校准行数最小/中位/最大 |
|---|---|---|
| market_geometry153_compact_depth1 | 6/25/51 | 5/10/18 |
| market_geometry153_compact_depth2 | 6/25/51 | 5/10/18 |
| market_geometry153_expanded_depth1 | 6/25/51 | 5/10/18 |
| market_geometry153_expanded_depth2 | 6/25/51 | 5/10/18 |

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_geometry153_compact_depth1 | market_prequential152_compact_depth1 | 6/6 | 0 | -0.005649 | -0.002882 |
| market_geometry153_compact_depth1_market25 | market_prequential152_compact_depth1_market25 | 1/1 | 0 | -0.001988 | -0.001237 |
| market_geometry153_compact_depth1_round94_25 | market_prequential152_compact_depth1_round94_25 | 3/3 | 0 | -0.001795 | -0.001190 |
| market_geometry153_compact_depth2 | market_prequential152_compact_depth2 | 4/9 | -5 | -0.003663 | -0.001254 |
| market_geometry153_compact_depth2_market25 | market_prequential152_compact_depth2_market25 | 1/1 | 0 | -0.000741 | -0.000546 |
| market_geometry153_compact_depth2_round94_25 | market_prequential152_compact_depth2_round94_25 | 0/1 | -1 | -0.000917 | -0.000855 |
| market_geometry153_expanded_depth1 | market_prequential152_expanded_depth1 | 4/6 | -2 | -0.000518 | -0.000194 |
| market_geometry153_expanded_depth1_market25 | market_prequential152_expanded_depth1_market25 | 1/1 | 0 | -0.000993 | -0.000474 |
| market_geometry153_expanded_depth1_round94_25 | market_prequential152_expanded_depth1_round94_25 | 0/0 | 0 | -0.001034 | -0.000601 |
| market_geometry153_expanded_depth2 | market_prequential152_expanded_depth2 | 10/9 | 1 | -0.009386 | -0.005578 |
| market_geometry153_expanded_depth2_market25 | market_prequential152_expanded_depth2_market25 | 1/1 | 0 | -0.002572 | -0.001386 |
| market_geometry153_expanded_depth2_round94_25 | market_prequential152_expanded_depth2_round94_25 | 1/2 | -1 | -0.001775 | -0.000982 |

## by_league

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| bundesliga | market_geometry153_compact_depth1 | 36 | 20 | 1.029860 | 0.620800 | 0.150825 |
| bundesliga | market_geometry153_compact_depth1_market25 | 36 | 20 | 1.029860 | 0.620800 | 0.150825 |
| bundesliga | market_geometry153_compact_depth1_round94_25 | 36 | 21 | 1.020485 | 0.614965 | 0.186819 |
| bundesliga | market_geometry153_compact_depth2 | 36 | 20 | 1.029860 | 0.620800 | 0.150825 |
| bundesliga | market_geometry153_compact_depth2_market25 | 36 | 20 | 1.029860 | 0.620800 | 0.150825 |
| bundesliga | market_geometry153_compact_depth2_round94_25 | 36 | 21 | 1.020485 | 0.614965 | 0.186819 |
| bundesliga | market_geometry153_expanded_depth1 | 36 | 19 | 1.036085 | 0.628057 | 0.116919 |
| bundesliga | market_geometry153_expanded_depth1_market25 | 36 | 20 | 1.030324 | 0.621643 | 0.150049 |
| bundesliga | market_geometry153_expanded_depth1_round94_25 | 36 | 21 | 1.021563 | 0.616354 | 0.187377 |
| bundesliga | market_geometry153_expanded_depth2 | 36 | 18 | 1.062874 | 0.646308 | 0.110833 |
| bundesliga | market_geometry153_expanded_depth2_market25 | 36 | 20 | 1.033766 | 0.624614 | 0.180081 |
| bundesliga | market_geometry153_expanded_depth2_round94_25 | 36 | 21 | 1.025324 | 0.619508 | 0.217531 |
| la_liga | market_geometry153_compact_depth1 | 69 | 38 | 0.921035 | 0.547672 | 0.066430 |
| la_liga | market_geometry153_compact_depth1_market25 | 69 | 37 | 0.928703 | 0.550679 | 0.172875 |
| la_liga | market_geometry153_compact_depth1_round94_25 | 69 | 44 | 0.937780 | 0.555741 | 0.154118 |
| la_liga | market_geometry153_compact_depth2 | 69 | 37 | 0.933539 | 0.553930 | 0.093639 |
| la_liga | market_geometry153_compact_depth2_market25 | 69 | 36 | 0.930763 | 0.551762 | 0.166459 |
| la_liga | market_geometry153_compact_depth2_round94_25 | 69 | 41 | 0.939593 | 0.556388 | 0.111924 |
| la_liga | market_geometry153_expanded_depth1 | 69 | 37 | 0.923395 | 0.547959 | 0.058353 |
| la_liga | market_geometry153_expanded_depth1_market25 | 69 | 38 | 0.925809 | 0.548654 | 0.113022 |
| la_liga | market_geometry153_expanded_depth1_round94_25 | 69 | 42 | 0.933823 | 0.553204 | 0.119678 |
| la_liga | market_geometry153_expanded_depth2 | 69 | 35 | 0.919025 | 0.545287 | 0.097278 |
| la_liga | market_geometry153_expanded_depth2_market25 | 69 | 39 | 0.926602 | 0.549069 | 0.074719 |
| la_liga | market_geometry153_expanded_depth2_round94_25 | 69 | 42 | 0.934367 | 0.553628 | 0.112719 |
| ligue_1 | market_geometry153_compact_depth1 | 43 | 25 | 0.878098 | 0.512681 | 0.209532 |
| ligue_1 | market_geometry153_compact_depth1_market25 | 43 | 25 | 0.893592 | 0.522125 | 0.131916 |
| ligue_1 | market_geometry153_compact_depth1_round94_25 | 43 | 26 | 0.907011 | 0.527133 | 0.125366 |
| ligue_1 | market_geometry153_compact_depth2 | 43 | 25 | 0.897790 | 0.524485 | 0.128705 |
| ligue_1 | market_geometry153_compact_depth2_market25 | 43 | 25 | 0.899898 | 0.526014 | 0.129536 |
| ligue_1 | market_geometry153_compact_depth2_round94_25 | 43 | 25 | 0.911213 | 0.529760 | 0.154485 |
| ligue_1 | market_geometry153_expanded_depth1 | 43 | 25 | 0.889188 | 0.519885 | 0.170455 |
| ligue_1 | market_geometry153_expanded_depth1_market25 | 43 | 25 | 0.897063 | 0.524495 | 0.128919 |
| ligue_1 | market_geometry153_expanded_depth1_round94_25 | 43 | 26 | 0.909097 | 0.528707 | 0.130255 |
| ligue_1 | market_geometry153_expanded_depth2 | 43 | 25 | 0.890197 | 0.520081 | 0.150236 |
| ligue_1 | market_geometry153_expanded_depth2_market25 | 43 | 25 | 0.897596 | 0.524650 | 0.128231 |
| ligue_1 | market_geometry153_expanded_depth2_round94_25 | 43 | 25 | 0.909401 | 0.528843 | 0.152883 |
| premier_league | market_geometry153_compact_depth1 | 50 | 22 | 1.045019 | 0.629879 | 0.111854 |
| premier_league | market_geometry153_compact_depth1_market25 | 50 | 23 | 1.030663 | 0.620247 | 0.092949 |
| premier_league | market_geometry153_compact_depth1_round94_25 | 50 | 24 | 1.031037 | 0.622194 | 0.035853 |
| premier_league | market_geometry153_compact_depth2 | 50 | 22 | 1.040510 | 0.626832 | 0.127024 |
| premier_league | market_geometry153_compact_depth2_market25 | 50 | 23 | 1.029851 | 0.619750 | 0.093104 |
| premier_league | market_geometry153_compact_depth2_round94_25 | 50 | 25 | 1.030390 | 0.621704 | 0.030073 |
| premier_league | market_geometry153_expanded_depth1 | 50 | 22 | 1.036487 | 0.624210 | 0.115757 |
| premier_league | market_geometry153_expanded_depth1_market25 | 50 | 23 | 1.028685 | 0.619025 | 0.093718 |
| premier_league | market_geometry153_expanded_depth1_round94_25 | 50 | 24 | 1.028953 | 0.620852 | 0.034605 |
| premier_league | market_geometry153_expanded_depth2 | 50 | 23 | 1.044387 | 0.635636 | 0.155101 |
| premier_league | market_geometry153_expanded_depth2_market25 | 50 | 23 | 1.028384 | 0.619824 | 0.121848 |
| premier_league | market_geometry153_expanded_depth2_round94_25 | 50 | 24 | 1.028681 | 0.622222 | 0.062458 |
| serie_a | market_geometry153_compact_depth1 | 60 | 31 | 0.981397 | 0.576821 | 0.111435 |
| serie_a | market_geometry153_compact_depth1_market25 | 60 | 35 | 0.943266 | 0.550700 | 0.064063 |
| serie_a | market_geometry153_compact_depth1_round94_25 | 60 | 32 | 0.926918 | 0.542833 | 0.126971 |
| serie_a | market_geometry153_compact_depth2 | 60 | 31 | 0.985445 | 0.575809 | 0.090146 |
| serie_a | market_geometry153_compact_depth2_market25 | 60 | 34 | 0.940980 | 0.548896 | 0.086550 |
| serie_a | market_geometry153_compact_depth2_round94_25 | 60 | 32 | 0.923601 | 0.541446 | 0.102119 |
| serie_a | market_geometry153_expanded_depth1 | 60 | 34 | 0.964468 | 0.562611 | 0.065681 |
| serie_a | market_geometry153_expanded_depth1_market25 | 60 | 35 | 0.940037 | 0.548539 | 0.086553 |
| serie_a | market_geometry153_expanded_depth1_round94_25 | 60 | 35 | 0.922713 | 0.540103 | 0.072180 |
| serie_a | market_geometry153_expanded_depth2 | 60 | 32 | 0.963652 | 0.562810 | 0.116585 |
| serie_a | market_geometry153_expanded_depth2_market25 | 60 | 35 | 0.939212 | 0.547917 | 0.100741 |
| serie_a | market_geometry153_expanded_depth2_round94_25 | 60 | 33 | 0.923607 | 0.540350 | 0.113613 |

## by_month

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| 2026-09 | market_geometry153_compact_depth1 | 106 | 47 | 1.008278 | 0.606640 | 0.096510 |
| 2026-09 | market_geometry153_compact_depth1_market25 | 106 | 48 | 1.003106 | 0.601136 | 0.132377 |
| 2026-09 | market_geometry153_compact_depth1_round94_25 | 106 | 54 | 1.002988 | 0.600523 | 0.061034 |
| 2026-09 | market_geometry153_compact_depth2 | 106 | 48 | 1.014938 | 0.609844 | 0.097460 |
| 2026-09 | market_geometry153_compact_depth2_market25 | 106 | 47 | 1.003429 | 0.601293 | 0.117223 |
| 2026-09 | market_geometry153_compact_depth2_round94_25 | 106 | 52 | 1.003355 | 0.600522 | 0.076327 |
| 2026-09 | market_geometry153_expanded_depth1 | 106 | 46 | 1.027864 | 0.614243 | 0.103416 |
| 2026-09 | market_geometry153_expanded_depth1_market25 | 106 | 49 | 1.006329 | 0.602390 | 0.098702 |
| 2026-09 | market_geometry153_expanded_depth1_round94_25 | 106 | 53 | 1.005622 | 0.601327 | 0.045005 |
| 2026-09 | market_geometry153_expanded_depth2 | 106 | 48 | 0.999674 | 0.598374 | 0.093483 |
| 2026-09 | market_geometry153_expanded_depth2_market25 | 106 | 50 | 0.999910 | 0.598732 | 0.072713 |
| 2026-09 | market_geometry153_expanded_depth2_round94_25 | 106 | 53 | 0.999086 | 0.597607 | 0.027822 |
| 2026-10 | market_geometry153_compact_depth1 | 152 | 89 | 0.938434 | 0.552519 | 0.067778 |
| 2026-10 | market_geometry153_compact_depth1_market25 | 152 | 92 | 0.930130 | 0.546914 | 0.089427 |
| 2026-10 | market_geometry153_compact_depth1_round94_25 | 152 | 93 | 0.929578 | 0.547210 | 0.089281 |
| 2026-10 | market_geometry153_compact_depth2 | 152 | 87 | 0.945151 | 0.555063 | 0.074779 |
| 2026-10 | market_geometry153_compact_depth2_market25 | 152 | 91 | 0.931455 | 0.547521 | 0.082642 |
| 2026-10 | market_geometry153_compact_depth2_round94_25 | 152 | 92 | 0.929812 | 0.547539 | 0.096369 |
| 2026-10 | market_geometry153_expanded_depth1 | 152 | 91 | 0.920968 | 0.543629 | 0.074198 |
| 2026-10 | market_geometry153_expanded_depth1_market25 | 152 | 92 | 0.925736 | 0.544735 | 0.088823 |
| 2026-10 | market_geometry153_expanded_depth1_round94_25 | 152 | 95 | 0.924445 | 0.544753 | 0.095962 |
| 2026-10 | market_geometry153_expanded_depth2 | 152 | 85 | 0.947551 | 0.561698 | 0.030997 |
| 2026-10 | market_geometry153_expanded_depth2_market25 | 152 | 92 | 0.931113 | 0.548240 | 0.089288 |
| 2026-10 | market_geometry153_expanded_depth2_round94_25 | 152 | 92 | 0.930491 | 0.548872 | 0.076504 |

| 排序方案 | 主胜AUC | 平局AUC | 客胜AUC |
|---|---:|---:|---:|
| market | 0.719189 | 0.654701 | 0.730143 |
| round94_best | 0.717676 | 0.608628 | 0.732439 |
| market_geometry153_compact_depth1 | 0.718160 | 0.601709 | 0.720815 |
| market_geometry153_compact_depth1_market25 | 0.721610 | 0.635572 | 0.728780 |
| market_geometry153_compact_depth1_round94_25 | 0.721308 | 0.606838 | 0.734591 |
| market_geometry153_compact_depth2 | 0.719189 | 0.606268 | 0.716080 |
| market_geometry153_compact_depth2_market25 | 0.721368 | 0.636956 | 0.726699 |
| market_geometry153_compact_depth2_round94_25 | 0.722518 | 0.607163 | 0.733372 |
| market_geometry153_expanded_depth1 | 0.715012 | 0.625478 | 0.732511 |
| market_geometry153_expanded_depth1_market25 | 0.721247 | 0.645665 | 0.731219 |
| market_geometry153_expanded_depth1_round94_25 | 0.722821 | 0.612861 | 0.737318 |
| market_geometry153_expanded_depth2 | 0.708838 | 0.613105 | 0.725551 |
| market_geometry153_expanded_depth2_market25 | 0.720823 | 0.640537 | 0.731076 |
| market_geometry153_expanded_depth2_round94_25 | 0.721065 | 0.616850 | 0.736026 |

外层352次独立复算，缓存额外332次独立拟合与标量核验；3088次历史日身份核对，5732项全池双头输入复算。
选轮收缩1512组、偏移3276组、外层目标污染352组。最大外层标量误差1.11e-16，缓存概率误差3.33e-16。
新增最高market_geometry153_expanded_depth1_round94_25整日bootstrap95%描述区间50.2165%至64.5614%；混淆矩阵[[96, 0, 22], [36, 8, 19], [31, 2, 44]]。
330方案全量/联赛/月2640组概率指标独立复算；bootstrap固定覆盖12项新增及2项基线。不筛目标、不拼接联赛赢家、不自动激活生产。
