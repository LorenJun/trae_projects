# 第158轮：本季趋势训练的旧季总权重上限

完整258场、88个联赛/北京日窗口、1433场三盘历史；新增最高147/258，历史最高153/258，目标至少168/258。
风险：本季小样本波动和历史迁移差异；降低旧季权重也会增强叶L2的相对正则强度。重复研究同一258场的选择偏差未校正，没有未触碰留出集；整日bootstrap仅描述，不自动激活生产。
唯一训练变化：每次严格过去拟合独立计数O/C，C=0时旧季每行0.25；C>0且O>0时旧季每行min(0.25,(C+25)/O)，本季每行1；O=0不除法。25固定未搜索。两个分支共享原始计数权重，条件主客头平局监督为0；新权重用于曲率分裂、Newton叶G/H和三分类训练NLL。每个OOF日重新计数，不用外层日计数。保留157特征、四规格、曲率平方误差分裂、叶L2=0.3及[-2,2]限幅，最近20可用日75%选轮/校准、验证和校准旧季0.25/本季1、rho=1/(本季分支监督行数+8)、13档偏移及两项固定25%融合。训练、选轮、校准及跨日期缓存严格排除目标北京日与未来；不筛场、不拼接联赛赢家。
11组权重手算，36组树合成、48组根分裂穷举及28组篡改控制，完整合成模型、逐日权重及缓存/污染控制先于真实拟合。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_season_cap158_compact_depth1 | 137 | 53.1008 | 0.967524 | 0.575698 | 0.034308 | 4/27 |
| market_season_cap158_compact_depth1_market25 | 142 | 55.0388 | 0.960229 | 0.569583 | 0.082299 | 4/26 |
| market_season_cap158_compact_depth1_round94_25 | 146 | 56.5891 | 0.959584 | 0.569405 | 0.081136 | 4/27 |
| market_season_cap158_compact_depth2 | 137 | 53.1008 | 0.972335 | 0.579292 | 0.041054 | 6/27 |
| market_season_cap158_compact_depth2_market25 | 141 | 54.6512 | 0.961250 | 0.570258 | 0.073927 | 4/26 |
| market_season_cap158_compact_depth2_round94_25 | 145 | 56.2016 | 0.960752 | 0.570147 | 0.071582 | 4/26 |
| market_season_cap158_expanded_depth1 | 142 | 55.0388 | 0.969124 | 0.576234 | 0.037423 | 4/27 |
| market_season_cap158_expanded_depth1_market25 | 141 | 54.6512 | 0.960398 | 0.569566 | 0.082338 | 4/26 |
| market_season_cap158_expanded_depth1_round94_25 | 147 | 56.9767 | 0.959580 | 0.569236 | 0.061213 | 3/26 |
| market_season_cap158_expanded_depth2 | 132 | 51.1628 | 0.969321 | 0.576068 | 0.036888 | 4/29 |
| market_season_cap158_expanded_depth2_market25 | 142 | 55.0388 | 0.959636 | 0.569100 | 0.070032 | 4/26 |
| market_season_cap158_expanded_depth2_round94_25 | 145 | 56.2016 | 0.958768 | 0.568939 | 0.059762 | 3/26 |

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_season_cap158_compact_depth1 | market_curvature157_compact_depth1 | 1/1 | 0 | 0.000323 | 0.000050 |
| market_season_cap158_compact_depth1_market25 | market_curvature157_compact_depth1_market25 | 1/0 | 1 | 0.000050 | -0.000003 |
| market_season_cap158_compact_depth1_round94_25 | market_curvature157_compact_depth1_round94_25 | 0/1 | -1 | 0.000018 | 0.000014 |
| market_season_cap158_compact_depth2 | market_curvature157_compact_depth2 | 1/1 | 0 | -0.002764 | -0.001877 |
| market_season_cap158_compact_depth2_market25 | market_curvature157_compact_depth2_market25 | 0/1 | -1 | -0.000633 | -0.000391 |
| market_season_cap158_compact_depth2_round94_25 | market_curvature157_compact_depth2_round94_25 | 0/0 | 0 | -0.000575 | -0.000323 |
| market_season_cap158_expanded_depth1 | market_curvature157_expanded_depth1 | 4/0 | 4 | -0.000748 | -0.000598 |
| market_season_cap158_expanded_depth1_market25 | market_curvature157_expanded_depth1_market25 | 1/0 | 1 | -0.000037 | -0.000070 |
| market_season_cap158_expanded_depth1_round94_25 | market_curvature157_expanded_depth1_round94_25 | 0/0 | 0 | -0.000032 | -0.000068 |
| market_season_cap158_expanded_depth2 | market_curvature157_expanded_depth2 | 0/6 | -6 | 0.003600 | 0.002716 |
| market_season_cap158_expanded_depth2_market25 | market_curvature157_expanded_depth2_market25 | 2/2 | 0 | 0.000713 | 0.000492 |
| market_season_cap158_expanded_depth2_round94_25 | market_curvature157_expanded_depth2_round94_25 | 0/0 | 0 | 0.000787 | 0.000495 |

| 范围 | 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---|---:|---:|---:|---:|---:|
| by_league | bundesliga | market_season_cap158_compact_depth1 | 36 | 20 | 1.042395 | 0.629129 | 0.203352 |
| by_league | bundesliga | market_season_cap158_compact_depth1_market25 | 36 | 20 | 1.032935 | 0.622806 | 0.151325 |
| by_league | bundesliga | market_season_cap158_compact_depth1_round94_25 | 36 | 21 | 1.023618 | 0.617157 | 0.187541 |
| by_league | bundesliga | market_season_cap158_compact_depth2 | 36 | 20 | 1.049712 | 0.633553 | 0.175763 |
| by_league | bundesliga | market_season_cap158_compact_depth2_market25 | 36 | 20 | 1.034649 | 0.623772 | 0.151475 |
| by_league | bundesliga | market_season_cap158_compact_depth2_round94_25 | 36 | 21 | 1.025285 | 0.618154 | 0.187553 |
| by_league | bundesliga | market_season_cap158_expanded_depth1 | 36 | 20 | 1.043839 | 0.628532 | 0.179746 |
| by_league | bundesliga | market_season_cap158_expanded_depth1_market25 | 36 | 20 | 1.032963 | 0.622529 | 0.151942 |
| by_league | bundesliga | market_season_cap158_expanded_depth1_round94_25 | 36 | 21 | 1.023691 | 0.616943 | 0.186558 |
| by_league | bundesliga | market_season_cap158_expanded_depth2 | 36 | 19 | 1.047094 | 0.630547 | 0.217840 |
| by_league | bundesliga | market_season_cap158_expanded_depth2_market25 | 36 | 20 | 1.033488 | 0.622845 | 0.152649 |
| by_league | bundesliga | market_season_cap158_expanded_depth2_round94_25 | 36 | 21 | 1.024360 | 0.617473 | 0.186096 |
| by_league | la_liga | market_season_cap158_compact_depth1 | 69 | 37 | 0.929861 | 0.553378 | 0.079814 |
| by_league | la_liga | market_season_cap158_compact_depth1_market25 | 69 | 39 | 0.930590 | 0.552010 | 0.120475 |
| by_league | la_liga | market_season_cap158_compact_depth1_round94_25 | 69 | 41 | 0.939404 | 0.557088 | 0.105483 |
| by_league | la_liga | market_season_cap158_compact_depth2 | 69 | 36 | 0.944155 | 0.566243 | 0.120948 |
| by_league | la_liga | market_season_cap158_compact_depth2_market25 | 69 | 39 | 0.933884 | 0.554624 | 0.119575 |
| by_league | la_liga | market_season_cap158_compact_depth2_round94_25 | 69 | 42 | 0.942874 | 0.559506 | 0.101783 |
| by_league | la_liga | market_season_cap158_expanded_depth1 | 69 | 40 | 0.930632 | 0.551983 | 0.094496 |
| by_league | la_liga | market_season_cap158_expanded_depth1_market25 | 69 | 39 | 0.930312 | 0.551281 | 0.119733 |
| by_league | la_liga | market_season_cap158_expanded_depth1_round94_25 | 69 | 42 | 0.939217 | 0.556047 | 0.130879 |
| by_league | la_liga | market_season_cap158_expanded_depth2 | 69 | 35 | 0.927439 | 0.550738 | 0.079288 |
| by_league | la_liga | market_season_cap158_expanded_depth2_market25 | 69 | 41 | 0.929508 | 0.550908 | 0.137236 |
| by_league | la_liga | market_season_cap158_expanded_depth2_round94_25 | 69 | 42 | 0.937904 | 0.555500 | 0.111482 |
| by_league | ligue_1 | market_season_cap158_compact_depth1 | 43 | 26 | 0.918131 | 0.541750 | 0.105647 |
| by_league | ligue_1 | market_season_cap158_compact_depth1_market25 | 43 | 25 | 0.901855 | 0.528119 | 0.176525 |
| by_league | ligue_1 | market_season_cap158_compact_depth1_round94_25 | 43 | 25 | 0.914282 | 0.532911 | 0.154711 |
| by_league | ligue_1 | market_season_cap158_compact_depth2 | 43 | 26 | 0.915818 | 0.540534 | 0.108201 |
| by_league | ligue_1 | market_season_cap158_compact_depth2_market25 | 43 | 25 | 0.901671 | 0.528018 | 0.149018 |
| by_league | ligue_1 | market_season_cap158_compact_depth2_round94_25 | 43 | 25 | 0.914038 | 0.532760 | 0.154913 |
| by_league | ligue_1 | market_season_cap158_expanded_depth1 | 43 | 26 | 0.912593 | 0.538455 | 0.107040 |
| by_league | ligue_1 | market_season_cap158_expanded_depth1_market25 | 43 | 25 | 0.900676 | 0.527431 | 0.177072 |
| by_league | ligue_1 | market_season_cap158_expanded_depth1_round94_25 | 43 | 26 | 0.913168 | 0.532219 | 0.131532 |
| by_league | ligue_1 | market_season_cap158_expanded_depth2 | 43 | 26 | 0.918149 | 0.543335 | 0.105567 |
| by_league | ligue_1 | market_season_cap158_expanded_depth2_market25 | 43 | 25 | 0.902142 | 0.528603 | 0.177057 |
| by_league | ligue_1 | market_season_cap158_expanded_depth2_round94_25 | 43 | 25 | 0.914547 | 0.533478 | 0.153981 |
| by_league | premier_league | market_season_cap158_compact_depth1 | 50 | 21 | 1.038269 | 0.627327 | 0.106297 |
| by_league | premier_league | market_season_cap158_compact_depth1_market25 | 50 | 23 | 1.028984 | 0.619719 | 0.078231 |
| by_league | premier_league | market_season_cap158_compact_depth1_round94_25 | 50 | 25 | 1.029401 | 0.621395 | 0.039942 |
| by_league | premier_league | market_season_cap158_compact_depth2 | 50 | 22 | 1.033309 | 0.623666 | 0.090783 |
| by_league | premier_league | market_season_cap158_compact_depth2_market25 | 50 | 23 | 1.027824 | 0.618919 | 0.078471 |
| by_league | premier_league | market_season_cap158_compact_depth2_round94_25 | 50 | 25 | 1.028218 | 0.620587 | 0.039600 |
| by_league | premier_league | market_season_cap158_expanded_depth1 | 50 | 23 | 1.045291 | 0.632272 | 0.047962 |
| by_league | premier_league | market_season_cap158_expanded_depth1_market25 | 50 | 23 | 1.030349 | 0.620768 | 0.070528 |
| by_league | premier_league | market_season_cap158_expanded_depth1_round94_25 | 50 | 24 | 1.030158 | 0.622299 | 0.020958 |
| by_league | premier_league | market_season_cap158_expanded_depth2 | 50 | 20 | 1.047763 | 0.632088 | 0.130566 |
| by_league | premier_league | market_season_cap158_expanded_depth2_market25 | 50 | 22 | 1.028276 | 0.619630 | 0.089171 |
| by_league | premier_league | market_season_cap158_expanded_depth2_round94_25 | 50 | 24 | 1.027972 | 0.621259 | 0.040891 |
| by_league | serie_a | market_season_cap158_compact_depth1 | 60 | 33 | 0.942360 | 0.550614 | 0.085036 |
| by_league | serie_a | market_season_cap158_compact_depth1_market25 | 60 | 35 | 0.935229 | 0.545793 | 0.103010 |
| by_league | serie_a | market_season_cap158_compact_depth1_round94_25 | 60 | 34 | 0.918657 | 0.537750 | 0.140461 |
| by_league | serie_a | market_season_cap158_compact_depth2 | 60 | 33 | 0.948010 | 0.552540 | 0.068840 |
| by_league | serie_a | market_season_cap158_compact_depth2_market25 | 60 | 34 | 0.935902 | 0.545849 | 0.104569 |
| by_league | serie_a | market_season_cap158_compact_depth2_round94_25 | 60 | 32 | 0.919850 | 0.538343 | 0.117747 |
| by_league | serie_a | market_season_cap158_expanded_depth1 | 60 | 33 | 0.945602 | 0.553123 | 0.083996 |
| by_league | serie_a | market_season_cap158_expanded_depth1_market25 | 60 | 34 | 0.935968 | 0.546347 | 0.086139 |
| by_league | serie_a | market_season_cap158_expanded_depth1_round94_25 | 60 | 34 | 0.918979 | 0.538089 | 0.120027 |
| by_league | serie_a | market_season_cap158_expanded_depth2 | 60 | 32 | 0.942128 | 0.549283 | 0.102876 |
| by_league | serie_a | market_season_cap158_expanded_depth2_market25 | 60 | 34 | 0.933975 | 0.544689 | 0.064968 |
| by_league | serie_a | market_season_cap158_expanded_depth2_round94_25 | 60 | 33 | 0.917427 | 0.537085 | 0.136364 |
| by_month | 2026-09 | market_season_cap158_compact_depth1 | 106 | 45 | 1.022567 | 0.616299 | 0.123639 |
| by_month | 2026-09 | market_season_cap158_compact_depth1_market25 | 106 | 49 | 1.005852 | 0.602948 | 0.123996 |
| by_month | 2026-09 | market_season_cap158_compact_depth1_round94_25 | 106 | 53 | 1.005722 | 0.602320 | 0.056879 |
| by_month | 2026-09 | market_season_cap158_compact_depth2 | 106 | 47 | 1.026703 | 0.620035 | 0.092634 |
| by_month | 2026-09 | market_season_cap158_compact_depth2_market25 | 106 | 49 | 1.006656 | 0.603587 | 0.142134 |
| by_month | 2026-09 | market_season_cap158_compact_depth2_round94_25 | 106 | 53 | 1.006456 | 0.602778 | 0.065107 |
| by_month | 2026-09 | market_season_cap158_expanded_depth1 | 106 | 48 | 1.021409 | 0.614125 | 0.099216 |
| by_month | 2026-09 | market_season_cap158_expanded_depth1_market25 | 106 | 49 | 1.005303 | 0.602214 | 0.123822 |
| by_month | 2026-09 | market_season_cap158_expanded_depth1_round94_25 | 106 | 53 | 1.004901 | 0.601409 | 0.056472 |
| by_month | 2026-09 | market_season_cap158_expanded_depth2 | 106 | 46 | 1.010666 | 0.608341 | 0.117951 |
| by_month | 2026-09 | market_season_cap158_expanded_depth2_market25 | 106 | 51 | 1.001447 | 0.600175 | 0.122366 |
| by_month | 2026-09 | market_season_cap158_expanded_depth2_round94_25 | 106 | 53 | 1.000910 | 0.599330 | 0.080288 |
| by_month | 2026-10 | market_season_cap158_compact_depth1 | 152 | 92 | 0.929139 | 0.547384 | 0.081133 |
| by_month | 2026-10 | market_season_cap158_compact_depth1_market25 | 152 | 93 | 0.928413 | 0.546315 | 0.094425 |
| by_month | 2026-10 | market_season_cap158_compact_depth1_round94_25 | 152 | 93 | 0.927409 | 0.546452 | 0.107113 |
| by_month | 2026-10 | market_season_cap158_compact_depth2 | 152 | 90 | 0.934421 | 0.550879 | 0.076167 |
| by_month | 2026-10 | market_season_cap158_compact_depth2_market25 | 152 | 92 | 0.929586 | 0.547015 | 0.087857 |
| by_month | 2026-10 | market_season_cap158_compact_depth2_round94_25 | 152 | 92 | 0.928880 | 0.547392 | 0.100647 |
| by_month | 2026-10 | market_season_cap158_expanded_depth1 | 152 | 94 | 0.932662 | 0.549811 | 0.096834 |
| by_month | 2026-10 | market_season_cap158_expanded_depth1_market25 | 152 | 92 | 0.929084 | 0.546799 | 0.088539 |
| by_month | 2026-10 | market_season_cap158_expanded_depth1_round94_25 | 152 | 94 | 0.927975 | 0.546799 | 0.089013 |
| by_month | 2026-10 | market_season_cap158_expanded_depth2 | 152 | 86 | 0.940489 | 0.553561 | 0.084313 |
| by_month | 2026-10 | market_season_cap158_expanded_depth2_market25 | 152 | 91 | 0.930478 | 0.547429 | 0.081290 |
| by_month | 2026-10 | market_season_cap158_expanded_depth2_round94_25 | 152 | 92 | 0.929380 | 0.547744 | 0.084633 |

| 排序方案 | 主胜AUC | 平局AUC | 客胜AUC |
|---|---:|---:|---:|
| market | 0.719189 | 0.654701 | 0.730143 |
| round94_best | 0.717676 | 0.608628 | 0.732439 |
| market_season_cap158_compact_depth1 | 0.704843 | 0.610663 | 0.728851 |
| market_season_cap158_compact_depth1_market25 | 0.717312 | 0.639235 | 0.730502 |
| market_season_cap158_compact_depth1_round94_25 | 0.720521 | 0.608059 | 0.736385 |
| market_season_cap158_compact_depth2 | 0.696731 | 0.600895 | 0.726842 |
| market_season_cap158_compact_depth2_market25 | 0.715557 | 0.635572 | 0.730502 |
| market_season_cap158_compact_depth2_round94_25 | 0.718765 | 0.605942 | 0.734520 |
| market_season_cap158_expanded_depth1 | 0.703148 | 0.603337 | 0.729282 |
| market_season_cap158_expanded_depth1_market25 | 0.716646 | 0.635328 | 0.731650 |
| market_season_cap158_expanded_depth1_round94_25 | 0.720157 | 0.604558 | 0.735668 |
| market_season_cap158_expanded_depth2 | 0.704540 | 0.624908 | 0.715649 |
| market_season_cap158_expanded_depth2_market25 | 0.718220 | 0.641840 | 0.728493 |
| market_season_cap158_expanded_depth2_round94_25 | 0.720157 | 0.613675 | 0.730860 |

| 模型 | 北京日 | 联赛 | 学习 | 分支 | 轮数 | alpha | 本季监督 | rho | NLL | J |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| market_season_cap158_compact_depth1 | 2026-09-04 | la_liga | True | 0 | 80 | 0.276670175208 | 0 | 0.125 | 0.478933918999 | 0.488502217231 |
| market_season_cap158_compact_depth1 | 2026-09-04 | la_liga | True | 1 | 40 | 0.0732887236286 | 0 | 0.125 | 0.604411168599 | 0.605082573225 |
| market_season_cap158_compact_depth1 | 2026-09-05 | la_liga | True | 0 | 80 | 0.312139964305 | 0 | 0.125 | 0.443206914583 | 0.455385834247 |
| market_season_cap158_compact_depth1 | 2026-09-05 | la_liga | True | 1 | 0 | 0 | 0 | 0.125 | 0.666823814245 | 0.666823814245 |
| market_season_cap158_compact_depth1 | 2026-09-06 | la_liga | True | 0 | 80 | 0.337973118815 | 0 | 0.125 | 0.465235147832 | 0.479513376463 |
| market_season_cap158_compact_depth1 | 2026-09-06 | la_liga | True | 1 | 5 | 0.00754295338722 | 0 | 0.125 | 0.593323128284 | 0.593330240302 |
| market_season_cap158_compact_depth1 | 2026-09-07 | la_liga | True | 0 | 80 | 0.288966678995 | 0 | 0.125 | 0.466748980817 | 0.477186698514 |
| market_season_cap158_compact_depth1 | 2026-09-07 | la_liga | True | 1 | 80 | 0.126417569039 | 0 | 0.125 | 0.547655342187 | 0.549653017408 |
| market_season_cap158_compact_depth1 | 2026-09-08 | la_liga | True | 0 | 80 | 0.325883991156 | 0 | 0.125 | 0.45461027528 | 0.467885322242 |
| market_season_cap158_compact_depth1 | 2026-09-08 | la_liga | True | 1 | 80 | 0.16577696242 | 0 | 0.125 | 0.556660477874 | 0.560095728032 |
| market_season_cap158_compact_depth1 | 2026-09-12 | la_liga | True | 0 | 80 | 0.329230506465 | 0 | 0.125 | 0.451515336029 | 0.465064426827 |
| market_season_cap158_compact_depth1 | 2026-09-12 | la_liga | True | 1 | 80 | 0.162233385888 | 0 | 0.125 | 0.548551412817 | 0.551841371755 |
| market_season_cap158_compact_depth1 | 2026-09-12 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.686589150168 | 0.686589150168 |
| market_season_cap158_compact_depth1 | 2026-09-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.521337667389 | 0.521337667389 |
| market_season_cap158_compact_depth1 | 2026-09-12 | premier_league | True | 0 | 80 | 0.0414067738042 | 0 | 0.125 | 0.606061754844 | 0.606276069958 |
| market_season_cap158_compact_depth1 | 2026-09-12 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.447243940429 | 0.447243940429 |
| market_season_cap158_compact_depth1 | 2026-09-12 | serie_a | True | 0 | 20 | 0.00397555511185 | 0 | 0.125 | 0.730212007731 | 0.730213983361 |
| market_season_cap158_compact_depth1 | 2026-09-12 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.720788475066 | 0.720788475066 |
| market_season_cap158_compact_depth1 | 2026-09-13 | la_liga | True | 0 | 80 | 0.228208335712 | 1 | 0.111111111111 | 0.534615228041 | 0.54040178854 |
| market_season_cap158_compact_depth1 | 2026-09-13 | la_liga | True | 1 | 80 | 0.162233385888 | 0 | 0.125 | 0.548551412817 | 0.551841371755 |
| market_season_cap158_compact_depth1 | 2026-09-13 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.685199714231 | 0.685199714231 |
| market_season_cap158_compact_depth1 | 2026-09-13 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.480632149409 | 0.480632149409 |
| market_season_cap158_compact_depth1 | 2026-09-13 | premier_league | True | 0 | 80 | 0.0768239771483 | 0 | 0.125 | 0.631144056216 | 0.631881796649 |
| market_season_cap158_compact_depth1 | 2026-09-13 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.452831397614 | 0.452831397614 |
| market_season_cap158_compact_depth1 | 2026-09-13 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.739502017028 | 0.739502017028 |
| market_season_cap158_compact_depth1 | 2026-09-13 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.620011566469 | 0.620011566469 |
| market_season_cap158_compact_depth1 | 2026-09-14 | la_liga | True | 0 | 80 | 0.338880810984 | 3 | 0.0909090909091 | 0.487481407079 | 0.49792142563 |
| market_season_cap158_compact_depth1 | 2026-09-14 | la_liga | True | 1 | 40 | 0.383230364016 | 2 | 0.1 | 0.674085637213 | 0.688772188404 |
| market_season_cap158_compact_depth1 | 2026-09-14 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.676637884525 | 0.676637884525 |
| market_season_cap158_compact_depth1 | 2026-09-14 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.455451946413 | 0.455451946413 |
| market_season_cap158_compact_depth1 | 2026-09-14 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.750874953037 | 0.750874953037 |
| market_season_cap158_compact_depth1 | 2026-09-14 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.61502486193 | 0.61502486193 |
| market_season_cap158_compact_depth1 | 2026-09-15 | la_liga | True | 0 | 80 | 0.463881624957 | 6 | 0.0714285714286 | 0.409176143596 | 0.424546583737 |
| market_season_cap158_compact_depth1 | 2026-09-15 | la_liga | True | 1 | 80 | 0.578445531161 | 5 | 0.0769230769231 | 0.658446334074 | 0.684184736575 |
| market_season_cap158_compact_depth1 | 2026-09-15 | premier_league | True | 0 | 80 | 0.0740292878754 | 0 | 0.125 | 0.611304995544 | 0.611990037477 |
| market_season_cap158_compact_depth1 | 2026-09-15 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.464290173309 | 0.464290173309 |
| market_season_cap158_compact_depth1 | 2026-09-15 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.74375871928 | 0.74375871928 |
| market_season_cap158_compact_depth1 | 2026-09-15 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.660568619224 | 0.660568619224 |
| market_season_cap158_compact_depth1 | 2026-09-16 | la_liga | True | 0 | 80 | 0.688966200983 | 9 | 0.0588235294118 | 0.477106129343 | 0.505028154407 |
| market_season_cap158_compact_depth1 | 2026-09-16 | la_liga | True | 1 | 80 | 0.665631661651 | 6 | 0.0714285714286 | 0.638460923066 | 0.670108459422 |
| market_season_cap158_compact_depth1 | 2026-09-17 | la_liga | True | 0 | 80 | 0.319280251186 | 11 | 0.0526315789474 | 0.546023962074 | 0.551389218852 |
| market_season_cap158_compact_depth1 | 2026-09-17 | la_liga | True | 1 | 80 | 0.39710591658 | 7 | 0.0666666666667 | 0.659592802493 | 0.670105676425 |
| market_season_cap158_compact_depth1 | 2026-09-18 | la_liga | True | 0 | 80 | 0.281595902391 | 14 | 0.0454545454545 | 0.52922895666 | 0.532833331762 |
| market_season_cap158_compact_depth1 | 2026-09-18 | la_liga | True | 1 | 40 | 0.530311435321 | 10 | 0.0555555555556 | 0.65197131987 | 0.667595220894 |
| market_season_cap158_compact_depth1 | 2026-09-19 | bundesliga | True | 0 | 80 | 0.196113447208 | 0 | 0.125 | 0.572022477944 | 0.576830038466 |
| market_season_cap158_compact_depth1 | 2026-09-19 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.63488202501 | 0.63488202501 |
| market_season_cap158_compact_depth1 | 2026-09-19 | la_liga | True | 0 | 80 | 0.54633652341 | 18 | 0.0384615384615 | 0.556334625136 | 0.567814763475 |
| market_season_cap158_compact_depth1 | 2026-09-19 | la_liga | True | 1 | 40 | 0.443344739866 | 12 | 0.05 | 0.600022214889 | 0.609849942808 |
| market_season_cap158_compact_depth1 | 2026-09-19 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.675061312197 | 0.675061312197 |
| market_season_cap158_compact_depth1 | 2026-09-19 | ligue_1 | True | 1 | 10 | 0.00491926120359 | 0 | 0.125 | 0.465433119395 | 0.465436144286 |
| market_season_cap158_compact_depth1 | 2026-09-19 | premier_league | True | 0 | 80 | 0.119464748657 | 0 | 0.125 | 0.608552577499 | 0.61033655577 |
| market_season_cap158_compact_depth1 | 2026-09-19 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.466112052176 | 0.466112052176 |
| market_season_cap158_compact_depth1 | 2026-09-19 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.753143486127 | 0.753143486127 |
| market_season_cap158_compact_depth1 | 2026-09-19 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.618065071758 | 0.618065071758 |
| market_season_cap158_compact_depth1 | 2026-09-20 | bundesliga | True | 0 | 80 | 0.118590080762 | 0 | 0.125 | 0.555962145259 | 0.557720096166 |
| market_season_cap158_compact_depth1 | 2026-09-20 | bundesliga | True | 1 | 80 | 0.00797628567759 | 0 | 0.125 | 0.661261897706 | 0.661269850348 |
| market_season_cap158_compact_depth1 | 2026-09-20 | la_liga | True | 0 | 80 | 0.499495147053 | 20 | 0.0357142857143 | 0.57427151207 | 0.583182062139 |
| market_season_cap158_compact_depth1 | 2026-09-20 | la_liga | True | 1 | 40 | 0.429508868995 | 13 | 0.047619047619 | 0.596163529784 | 0.604948190191 |
| market_season_cap158_compact_depth1 | 2026-09-20 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.684601016264 | 0.684601016264 |
| market_season_cap158_compact_depth1 | 2026-09-20 | ligue_1 | True | 1 | 80 | 0.0213478581252 | 0 | 0.125 | 0.475970336102 | 0.476027302483 |
| market_season_cap158_compact_depth1 | 2026-09-20 | premier_league | True | 0 | 80 | 0.0575304045267 | 0 | 0.125 | 0.619397333018 | 0.619811051449 |
| market_season_cap158_compact_depth1 | 2026-09-20 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.466112052176 | 0.466112052176 |
| market_season_cap158_compact_depth1 | 2026-09-20 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.691412388682 | 0.691412388682 |
| market_season_cap158_compact_depth1 | 2026-09-20 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.586809642028 | 0.586809642028 |
| market_season_cap158_compact_depth1 | 2026-09-21 | bundesliga | True | 0 | 80 | 0.0963069330207 | 0 | 0.125 | 0.537849809162 | 0.539009187331 |
| market_season_cap158_compact_depth1 | 2026-09-21 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.623006901668 | 0.623006901668 |
| market_season_cap158_compact_depth1 | 2026-09-21 | la_liga | True | 0 | 80 | 0.562065658734 | 21 | 0.0344827586207 | 0.552649972997 | 0.563543690401 |
| market_season_cap158_compact_depth1 | 2026-09-21 | la_liga | True | 1 | 40 | 0.47322888927 | 14 | 0.0454545454545 | 0.617408008232 | 0.627587352852 |
| market_season_cap158_compact_depth1 | 2026-09-21 | ligue_1 | True | 0 | 80 | 0.0102228904467 | 0 | 0.125 | 0.670885342901 | 0.670898406337 |
| market_season_cap158_compact_depth1 | 2026-09-21 | ligue_1 | True | 1 | 20 | 0.013435749531 | 0 | 0.125 | 0.551807848609 | 0.551830413529 |
| market_season_cap158_compact_depth1 | 2026-09-21 | serie_a | True | 0 | 20 | 0.0505855870576 | 2 | 0.1 | 0.724227277961 | 0.724483168123 |
| market_season_cap158_compact_depth1 | 2026-09-21 | serie_a | True | 1 | 20 | 0.0522890402264 | 1 | 0.111111111111 | 0.619272631613 | 0.619576425361 |
| market_season_cap158_compact_depth1 | 2026-10-10 | bundesliga | True | 0 | 40 | 0.0640704712821 | 0 | 0.125 | 0.537274222056 | 0.537787350218 |
| market_season_cap158_compact_depth1 | 2026-10-10 | bundesliga | True | 1 | 80 | 0.0822664580722 | 0 | 0.125 | 0.595357910802 | 0.596203882067 |
| market_season_cap158_compact_depth1 | 2026-10-10 | la_liga | True | 0 | 80 | 0.548243863922 | 24 | 0.03125 | 0.516675600252 | 0.52606845445 |
| market_season_cap158_compact_depth1 | 2026-10-10 | la_liga | True | 1 | 40 | 0.426541681181 | 17 | 0.04 | 0.634808384713 | 0.642085896945 |
| market_season_cap158_compact_depth1 | 2026-10-10 | ligue_1 | True | 0 | 0 | 0 | 2 | 0.1 | 0.715230259709 | 0.715230259709 |
| market_season_cap158_compact_depth1 | 2026-10-10 | ligue_1 | True | 1 | 0 | 0 | 1 | 0.111111111111 | 0.565265005605 | 0.565265005605 |
| market_season_cap158_compact_depth1 | 2026-10-10 | premier_league | True | 0 | 80 | 0.0617992953244 | 0 | 0.125 | 0.631139466462 | 0.631616860575 |
| market_season_cap158_compact_depth1 | 2026-10-10 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.54990317852 | 0.54990317852 |
| market_season_cap158_compact_depth1 | 2026-10-10 | serie_a | True | 0 | 20 | 0.0647417277495 | 5 | 0.0769230769231 | 0.690075951146 | 0.690398373555 |
| market_season_cap158_compact_depth1 | 2026-10-10 | serie_a | True | 1 | 40 | 0.105875627038 | 3 | 0.0909090909091 | 0.72630596047 | 0.727325019416 |
| market_season_cap158_compact_depth1 | 2026-10-11 | bundesliga | True | 0 | 40 | 0.0597729864274 | 0 | 0.125 | 0.536940954439 | 0.537387555677 |
| market_season_cap158_compact_depth1 | 2026-10-11 | bundesliga | True | 1 | 80 | 0.136877599359 | 0 | 0.125 | 0.624466200934 | 0.626808135584 |
| market_season_cap158_compact_depth1 | 2026-10-11 | la_liga | True | 0 | 80 | 0.473448008909 | 27 | 0.0285714285714 | 0.49830699302 | 0.504711364938 |
| market_season_cap158_compact_depth1 | 2026-10-11 | la_liga | True | 1 | 40 | 0.447655472148 | 20 | 0.0357142857143 | 0.583731065821 | 0.590888045169 |
| market_season_cap158_compact_depth1 | 2026-10-11 | ligue_1 | True | 0 | 0 | 0 | 8 | 0.0625 | 0.797321170198 | 0.797321170198 |
| market_season_cap158_compact_depth1 | 2026-10-11 | ligue_1 | True | 1 | 80 | 0.0173365850484 | 3 | 0.0909090909091 | 0.547250340337 | 0.547277663717 |
| market_season_cap158_compact_depth1 | 2026-10-11 | premier_league | True | 0 | 40 | 0.217598365359 | 5 | 0.0769230769231 | 0.826050273725 | 0.829692508233 |
| market_season_cap158_compact_depth1 | 2026-10-11 | premier_league | True | 1 | 20 | 0.0615880964197 | 2 | 0.1 | 0.67804452801 | 0.678423837372 |
| market_season_cap158_compact_depth1 | 2026-10-11 | serie_a | True | 0 | 20 | 0.105417495045 | 7 | 0.0666666666667 | 0.641435537101 | 0.642176393651 |
| market_season_cap158_compact_depth1 | 2026-10-11 | serie_a | True | 1 | 40 | 0.128375386655 | 5 | 0.0769230769231 | 0.777780827924 | 0.779048538685 |
| market_season_cap158_compact_depth1 | 2026-10-12 | la_liga | True | 0 | 80 | 0.450593164395 | 29 | 0.027027027027 | 0.484503023607 | 0.489990434412 |
| market_season_cap158_compact_depth1 | 2026-10-12 | la_liga | True | 1 | 40 | 0.317997087628 | 22 | 0.0333333333333 | 0.577086455076 | 0.580457193334 |
| market_season_cap158_compact_depth1 | 2026-10-12 | ligue_1 | True | 0 | 0 | 0 | 9 | 0.0588235294118 | 0.776839211642 | 0.776839211642 |
| market_season_cap158_compact_depth1 | 2026-10-12 | ligue_1 | True | 1 | 0 | 0 | 4 | 0.0833333333333 | 0.497571409612 | 0.497571409612 |
| market_season_cap158_compact_depth1 | 2026-10-12 | serie_a | True | 0 | 20 | 0.176868058272 | 10 | 0.0555555555556 | 0.543996206471 | 0.545734112584 |
| market_season_cap158_compact_depth1 | 2026-10-12 | serie_a | True | 1 | 20 | 0.0673362930505 | 8 | 0.0625 | 0.626994320397 | 0.627277706419 |
| market_season_cap158_compact_depth1 | 2026-10-13 | la_liga | True | 0 | 80 | 0.465870409103 | 32 | 0.025 | 0.529942682643 | 0.535368563595 |
| market_season_cap158_compact_depth1 | 2026-10-13 | la_liga | True | 1 | 80 | 0.234000325998 | 23 | 0.0322580645161 | 0.61666393395 | 0.618430261452 |
| market_season_cap158_compact_depth1 | 2026-10-13 | premier_league | True | 0 | 10 | 0.129430488816 | 9 | 0.0588235294118 | 0.776548655881 | 0.777534082436 |
| market_season_cap158_compact_depth1 | 2026-10-13 | premier_league | True | 1 | 20 | 0.113477249995 | 5 | 0.0769230769231 | 0.605499658589 | 0.606490203687 |
| market_season_cap158_compact_depth1 | 2026-10-13 | serie_a | True | 0 | 20 | 0.182649691001 | 13 | 0.047619047619 | 0.536795004229 | 0.538383618973 |
| market_season_cap158_compact_depth1 | 2026-10-13 | serie_a | True | 1 | 40 | 0.186852773488 | 10 | 0.0555555555556 | 0.650199893342 | 0.652139557728 |
| market_season_cap158_compact_depth1 | 2026-10-17 | bundesliga | True | 0 | 40 | 0.0837325477841 | 0 | 0.125 | 0.568195359868 | 0.569071752313 |
| market_season_cap158_compact_depth1 | 2026-10-17 | bundesliga | True | 1 | 80 | 0.111536907878 | 0 | 0.125 | 0.612034827223 | 0.61358988745 |
| market_season_cap158_compact_depth1 | 2026-10-17 | la_liga | True | 0 | 80 | 0.454308858235 | 36 | 0.0227272727273 | 0.507777290405 | 0.51246812083 |
| market_season_cap158_compact_depth1 | 2026-10-17 | la_liga | True | 1 | 80 | 0.40815243597 | 27 | 0.0285714285714 | 0.587581185331 | 0.592340854216 |
| market_season_cap158_compact_depth1 | 2026-10-17 | ligue_1 | True | 0 | 0 | 0 | 11 | 0.0526315789474 | 0.719382717374 | 0.719382717374 |
| market_season_cap158_compact_depth1 | 2026-10-17 | ligue_1 | True | 1 | 80 | 0.132330643954 | 6 | 0.0714285714286 | 0.484397350388 | 0.485648164626 |
| market_season_cap158_compact_depth1 | 2026-10-17 | premier_league | True | 0 | 10 | 0.110822455676 | 10 | 0.0555555555556 | 0.758577930151 | 0.759260242188 |
| market_season_cap158_compact_depth1 | 2026-10-17 | premier_league | True | 1 | 20 | 0.0740784616693 | 6 | 0.0714285714286 | 0.607474890762 | 0.607866863511 |
| market_season_cap158_compact_depth1 | 2026-10-17 | serie_a | True | 0 | 20 | 0.126315518054 | 18 | 0.0384615384615 | 0.568714951699 | 0.569328629011 |
| market_season_cap158_compact_depth1 | 2026-10-17 | serie_a | True | 1 | 40 | 0.500182650695 | 13 | 0.047619047619 | 0.665780407894 | 0.677693869039 |
| market_season_cap158_compact_depth1 | 2026-10-18 | bundesliga | True | 0 | 10 | 0.0522226608695 | 5 | 0.0769230769231 | 0.530702271236 | 0.530912056337 |
| market_season_cap158_compact_depth1 | 2026-10-18 | bundesliga | True | 1 | 80 | 0.129211377197 | 4 | 0.0833333333333 | 0.555217036644 | 0.556608334977 |
| market_season_cap158_compact_depth1 | 2026-10-18 | la_liga | True | 0 | 80 | 0.550207671037 | 39 | 0.0212765957447 | 0.513228180151 | 0.519669211667 |
| market_season_cap158_compact_depth1 | 2026-10-18 | la_liga | True | 1 | 80 | 0.247760886443 | 29 | 0.027027027027 | 0.585462940281 | 0.587122006683 |
| market_season_cap158_compact_depth1 | 2026-10-18 | ligue_1 | True | 0 | 0 | 0 | 17 | 0.04 | 0.623742112042 | 0.623742112042 |
| market_season_cap158_compact_depth1 | 2026-10-18 | ligue_1 | True | 1 | 80 | 0.620663572944 | 12 | 0.05 | 0.496934957845 | 0.516196121384 |
| market_season_cap158_compact_depth1 | 2026-10-18 | premier_league | True | 0 | 10 | 0.0376437791777 | 15 | 0.0434782608696 | 0.662922176905 | 0.662983787954 |
| market_season_cap158_compact_depth1 | 2026-10-18 | premier_league | True | 1 | 5 | 0.00561024418093 | 11 | 0.0526315789474 | 0.664832293401 | 0.664833949972 |
| market_season_cap158_compact_depth1 | 2026-10-18 | serie_a | True | 0 | 20 | 0.125951516462 | 20 | 0.0357142857143 | 0.544029801436 | 0.544596365168 |
| market_season_cap158_compact_depth1 | 2026-10-18 | serie_a | True | 1 | 40 | 0.498584283467 | 15 | 0.0434782608696 | 0.61918434109 | 0.629992440556 |
| market_season_cap158_compact_depth1 | 2026-10-19 | la_liga | True | 0 | 80 | 0.461624358261 | 40 | 0.0208333333333 | 0.508647152154 | 0.51308667399 |
| market_season_cap158_compact_depth1 | 2026-10-19 | la_liga | True | 1 | 80 | 0.219514112579 | 30 | 0.0263157894737 | 0.57869268172 | 0.579960746079 |
| market_season_cap158_compact_depth1 | 2026-10-19 | ligue_1 | True | 0 | 0 | 0 | 18 | 0.0384615384615 | 0.614475310987 | 0.614475310987 |
| market_season_cap158_compact_depth1 | 2026-10-19 | ligue_1 | True | 1 | 80 | 0.424264750496 | 13 | 0.047619047619 | 0.493892647989 | 0.502464104108 |
| market_season_cap158_compact_depth1 | 2026-10-19 | serie_a | True | 0 | 20 | 0.19543136242 | 21 | 0.0344827586207 | 0.512053581273 | 0.513370595666 |
| market_season_cap158_compact_depth1 | 2026-10-19 | serie_a | True | 1 | 40 | 0.55275722201 | 16 | 0.0416666666667 | 0.626505032257 | 0.63923588836 |
| market_season_cap158_compact_depth1 | 2026-10-20 | la_liga | True | 0 | 80 | 0.345871891099 | 42 | 0.02 | 0.520008572922 | 0.522401120223 |
| market_season_cap158_compact_depth1 | 2026-10-20 | la_liga | True | 1 | 80 | 0.123880409357 | 31 | 0.025641025641 | 0.501565906173 | 0.501959402476 |
| market_season_cap158_compact_depth1 | 2026-10-20 | premier_league | True | 0 | 10 | 0.135726379553 | 20 | 0.0357142857143 | 0.678557297304 | 0.679215213379 |
| market_season_cap158_compact_depth1 | 2026-10-20 | premier_league | True | 1 | 20 | 0.146605486074 | 14 | 0.0454545454545 | 0.683645559791 | 0.684622521998 |
| market_season_cap158_compact_depth1 | 2026-10-20 | serie_a | True | 0 | 20 | 0.2047202111 | 26 | 0.0294117647059 | 0.491377093553 | 0.492609751342 |
| market_season_cap158_compact_depth1 | 2026-10-20 | serie_a | True | 1 | 40 | 0.585294839407 | 20 | 0.0357142857143 | 0.56078923968 | 0.573023884288 |
| market_season_cap158_compact_depth1 | 2026-10-22 | la_liga | True | 0 | 80 | 0.14375319636 | 41 | 0.0204081632653 | 0.560193802531 | 0.560615536846 |
| market_season_cap158_compact_depth1 | 2026-10-22 | la_liga | True | 1 | 0 | 0 | 29 | 0.027027027027 | 0.466117401752 | 0.466117401752 |
| market_season_cap158_compact_depth1 | 2026-10-24 | bundesliga | True | 0 | 10 | 0.0316948344718 | 8 | 0.0625 | 0.540917012697 | 0.540979797855 |
| market_season_cap158_compact_depth1 | 2026-10-24 | bundesliga | True | 1 | 80 | 0.183628823532 | 6 | 0.0714285714286 | 0.555451713075 | 0.557860251992 |
| market_season_cap158_compact_depth1 | 2026-10-24 | la_liga | True | 0 | 80 | 0.0918708868865 | 39 | 0.0212765957447 | 0.547566251173 | 0.54774583117 |
| market_season_cap158_compact_depth1 | 2026-10-24 | la_liga | True | 1 | 0 | 0 | 28 | 0.0277777777778 | 0.464467752673 | 0.464467752673 |
| market_season_cap158_compact_depth1 | 2026-10-24 | ligue_1 | True | 0 | 0 | 0 | 20 | 0.0357142857143 | 0.564648667019 | 0.564648667019 |
| market_season_cap158_compact_depth1 | 2026-10-24 | ligue_1 | True | 1 | 80 | 0.635495937717 | 15 | 0.0434782608696 | 0.465712280722 | 0.483271197541 |
| market_season_cap158_compact_depth1 | 2026-10-24 | premier_league | True | 0 | 10 | 0.116561963379 | 25 | 0.030303030303 | 0.652298913262 | 0.65271063118 |
| market_season_cap158_compact_depth1 | 2026-10-24 | premier_league | True | 1 | 20 | 0.105487871839 | 18 | 0.0384615384615 | 0.640637491239 | 0.641065479358 |
| market_season_cap158_compact_depth1 | 2026-10-24 | serie_a | True | 0 | 10 | 0.0455846943962 | 28 | 0.0277777777778 | 0.550393932784 | 0.550451654016 |
| market_season_cap158_compact_depth1 | 2026-10-24 | serie_a | True | 1 | 40 | 0.60507199556 | 20 | 0.0357142857143 | 0.556797182624 | 0.569872615474 |
| market_season_cap158_compact_depth1 | 2026-10-25 | bundesliga | True | 0 | 10 | 0.023680834667 | 9 | 0.0588235294118 | 0.518477481569 | 0.518510468741 |
| market_season_cap158_compact_depth1 | 2026-10-25 | bundesliga | True | 1 | 80 | 0.114190935832 | 7 | 0.0666666666667 | 0.598618886414 | 0.599488191069 |
| market_season_cap158_compact_depth1 | 2026-10-25 | la_liga | True | 0 | 80 | 0.565139851762 | 40 | 0.0208333333333 | 0.559342897089 | 0.565996710674 |
| market_season_cap158_compact_depth1 | 2026-10-25 | la_liga | True | 1 | 80 | 0.0121655089926 | 28 | 0.0277777777778 | 0.457709148041 | 0.457713259142 |
| market_season_cap158_compact_depth1 | 2026-10-25 | ligue_1 | True | 0 | 0 | 0 | 26 | 0.0294117647059 | 0.536590515656 | 0.536590515656 |
| market_season_cap158_compact_depth1 | 2026-10-25 | ligue_1 | True | 1 | 80 | 0.805137345685 | 20 | 0.0357142857143 | 0.436341821547 | 0.459493469597 |
| market_season_cap158_compact_depth1 | 2026-10-25 | premier_league | True | 0 | 10 | 0.0323044721299 | 29 | 0.027027027027 | 0.667889831625 | 0.667918036461 |
| market_season_cap158_compact_depth1 | 2026-10-25 | premier_league | True | 1 | 0 | 0 | 20 | 0.0357142857143 | 0.639644626423 | 0.639644626423 |
| market_season_cap158_compact_depth1 | 2026-10-25 | serie_a | True | 0 | 10 | 0.0860152575059 | 30 | 0.0263157894737 | 0.534294636452 | 0.534489337097 |
| market_season_cap158_compact_depth1 | 2026-10-25 | serie_a | True | 1 | 40 | 0.57314893531 | 22 | 0.0333333333333 | 0.554520376063 | 0.565470366131 |
| market_season_cap158_compact_depth1 | 2026-10-26 | bundesliga | True | 0 | 10 | 0.0139435141618 | 15 | 0.0434782608696 | 0.607740175127 | 0.60774862824 |
| market_season_cap158_compact_depth1 | 2026-10-26 | bundesliga | True | 1 | 0 | 0 | 11 | 0.0526315789474 | 0.663815017246 | 0.663815017246 |
| market_season_cap158_compact_depth1 | 2026-10-26 | la_liga | True | 0 | 80 | 0.644912847587 | 41 | 0.0204081632653 | 0.564595737961 | 0.573083749817 |
| market_season_cap158_compact_depth1 | 2026-10-26 | la_liga | True | 1 | 80 | 0.144568603844 | 28 | 0.0277777777778 | 0.427161073084 | 0.427741630896 |
| market_season_cap158_compact_depth1 | 2026-10-26 | ligue_1 | True | 0 | 0 | 0 | 27 | 0.0285714285714 | 0.520428598618 | 0.520428598618 |
| market_season_cap158_compact_depth1 | 2026-10-26 | ligue_1 | True | 1 | 80 | 0.654569048826 | 21 | 0.0344827586207 | 0.453325669356 | 0.468100174173 |
| market_season_cap158_compact_depth1 | 2026-10-26 | premier_league | True | 0 | 10 | 0.0108703371968 | 30 | 0.0263157894737 | 0.658656767609 | 0.658659877194 |
| market_season_cap158_compact_depth1 | 2026-10-26 | premier_league | True | 1 | 0 | 0 | 21 | 0.0344827586207 | 0.658418476438 | 0.658418476438 |
| market_season_cap158_compact_depth1 | 2026-10-26 | serie_a | True | 0 | 10 | 0.116919479147 | 32 | 0.025 | 0.521661318411 | 0.522003072526 |
| market_season_cap158_compact_depth1 | 2026-10-26 | serie_a | True | 1 | 40 | 0.457261966637 | 24 | 0.03125 | 0.595392012686 | 0.601926028503 |
| market_season_cap158_compact_depth1 | 2026-10-27 | la_liga | True | 0 | 80 | 0.455495314492 | 39 | 0.0212765957447 | 0.538080315842 | 0.542494698427 |
| market_season_cap158_compact_depth1 | 2026-10-27 | la_liga | True | 1 | 80 | 0.212040372784 | 28 | 0.0277777777778 | 0.442255932651 | 0.443504852643 |
| market_season_cap158_compact_depth1 | 2026-10-28 | serie_a | True | 0 | 10 | 0.0925711404415 | 36 | 0.0227272727273 | 0.494920787065 | 0.49511554652 |
| market_season_cap158_compact_depth1 | 2026-10-28 | serie_a | True | 1 | 40 | 0.581608926834 | 28 | 0.0277777777778 | 0.57425880914 | 0.583655168689 |
| market_season_cap158_compact_depth1 | 2026-10-29 | serie_a | True | 0 | 10 | 0.112460865522 | 38 | 0.0217391304348 | 0.485831931819 | 0.486106876303 |
| market_season_cap158_compact_depth1 | 2026-10-29 | serie_a | True | 1 | 40 | 0.44746069157 | 30 | 0.0263157894737 | 0.603079971291 | 0.608348946831 |
| market_season_cap158_compact_depth1 | 2026-10-30 | serie_a | True | 0 | 5 | 0.0564495726403 | 40 | 0.0208333333333 | 0.487473272815 | 0.487539659361 |
| market_season_cap158_compact_depth1 | 2026-10-30 | serie_a | True | 1 | 40 | 0.488397560428 | 32 | 0.025 | 0.597818475392 | 0.603781779818 |
| market_season_cap158_compact_depth2 | 2026-09-04 | la_liga | True | 0 | 80 | 0.359481005379 | 0 | 0.125 | 0.462750302904 | 0.478903627057 |
| market_season_cap158_compact_depth2 | 2026-09-04 | la_liga | True | 1 | 20 | 0.102755063059 | 0 | 0.125 | 0.603098866676 | 0.604418692049 |
| market_season_cap158_compact_depth2 | 2026-09-05 | la_liga | True | 0 | 80 | 0.426115296816 | 0 | 0.125 | 0.417937414233 | 0.440634195005 |
| market_season_cap158_compact_depth2 | 2026-09-05 | la_liga | True | 1 | 20 | 0.00736096930971 | 0 | 0.125 | 0.666809467965 | 0.666816240949 |
| market_season_cap158_compact_depth2 | 2026-09-06 | la_liga | True | 0 | 80 | 0.458795289709 | 0 | 0.125 | 0.436154057355 | 0.462465697088 |
| market_season_cap158_compact_depth2 | 2026-09-06 | la_liga | True | 1 | 20 | 0.0588336782859 | 0 | 0.125 | 0.592421977059 | 0.592854652272 |
| market_season_cap158_compact_depth2 | 2026-09-07 | la_liga | True | 0 | 80 | 0.427992607889 | 0 | 0.125 | 0.437614122824 | 0.460511331875 |
| market_season_cap158_compact_depth2 | 2026-09-07 | la_liga | True | 1 | 20 | 0.159022240747 | 0 | 0.125 | 0.545438579539 | 0.548599588671 |
| market_season_cap158_compact_depth2 | 2026-09-08 | la_liga | True | 0 | 80 | 0.482744388766 | 0 | 0.125 | 0.418325422524 | 0.447455690635 |
| market_season_cap158_compact_depth2 | 2026-09-08 | la_liga | True | 1 | 20 | 0.150921895157 | 0 | 0.125 | 0.558394557622 | 0.561241734927 |
| market_season_cap158_compact_depth2 | 2026-09-12 | la_liga | True | 0 | 80 | 0.481761853756 | 0 | 0.125 | 0.41609809271 | 0.445109903176 |
| market_season_cap158_compact_depth2 | 2026-09-12 | la_liga | True | 1 | 40 | 0.149003175151 | 0 | 0.125 | 0.5497147756 | 0.552490018876 |
| market_season_cap158_compact_depth2 | 2026-09-12 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.686589150168 | 0.686589150168 |
| market_season_cap158_compact_depth2 | 2026-09-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.521337667389 | 0.521337667389 |
| market_season_cap158_compact_depth2 | 2026-09-12 | premier_league | True | 0 | 80 | 0.010280908311 | 0 | 0.125 | 0.606495334775 | 0.606508546909 |
| market_season_cap158_compact_depth2 | 2026-09-12 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.447243940429 | 0.447243940429 |
| market_season_cap158_compact_depth2 | 2026-09-12 | serie_a | True | 0 | 10 | 0.0558933971253 | 0 | 0.125 | 0.729409429501 | 0.729799938481 |
| market_season_cap158_compact_depth2 | 2026-09-12 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.720788475066 | 0.720788475066 |
| market_season_cap158_compact_depth2 | 2026-09-13 | la_liga | True | 0 | 80 | 0.467328390999 | 1 | 0.111111111111 | 0.49318858544 | 0.517454788221 |
| market_season_cap158_compact_depth2 | 2026-09-13 | la_liga | True | 1 | 40 | 0.149003175151 | 0 | 0.125 | 0.5497147756 | 0.552490018876 |
| market_season_cap158_compact_depth2 | 2026-09-13 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.685199714231 | 0.685199714231 |
| market_season_cap158_compact_depth2 | 2026-09-13 | ligue_1 | True | 1 | 10 | 0.000103488887232 | 0 | 0.125 | 0.48063214672 | 0.480632148059 |
| market_season_cap158_compact_depth2 | 2026-09-13 | premier_league | True | 0 | 0 | 0 | 0 | 0.125 | 0.632733484226 | 0.632733484226 |
| market_season_cap158_compact_depth2 | 2026-09-13 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.452831397614 | 0.452831397614 |
| market_season_cap158_compact_depth2 | 2026-09-13 | serie_a | True | 0 | 10 | 0.050092366784 | 0 | 0.125 | 0.738854024492 | 0.739167680144 |
| market_season_cap158_compact_depth2 | 2026-09-13 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.620011566469 | 0.620011566469 |
| market_season_cap158_compact_depth2 | 2026-09-14 | la_liga | True | 0 | 80 | 0.603958993393 | 3 | 0.0909090909091 | 0.435709203282 | 0.468869791073 |
| market_season_cap158_compact_depth2 | 2026-09-14 | la_liga | True | 1 | 40 | 0.345033809765 | 2 | 0.1 | 0.679000624006 | 0.690905456994 |
| market_season_cap158_compact_depth2 | 2026-09-14 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.676637884525 | 0.676637884525 |
| market_season_cap158_compact_depth2 | 2026-09-14 | ligue_1 | True | 1 | 20 | 0.037147619657 | 0 | 0.125 | 0.455102317551 | 0.455274810756 |
| market_season_cap158_compact_depth2 | 2026-09-14 | serie_a | True | 0 | 10 | 0.0566349620031 | 0 | 0.125 | 0.750045779009 | 0.750446718874 |
| market_season_cap158_compact_depth2 | 2026-09-14 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.61502486193 | 0.61502486193 |
| market_season_cap158_compact_depth2 | 2026-09-15 | la_liga | True | 0 | 80 | 0.732201994582 | 6 | 0.0714285714286 | 0.358178069166 | 0.3964723378 |
| market_season_cap158_compact_depth2 | 2026-09-15 | la_liga | True | 1 | 40 | 0.440640852508 | 5 | 0.0769230769231 | 0.687067291533 | 0.702003011602 |
| market_season_cap158_compact_depth2 | 2026-09-15 | premier_league | True | 0 | 0 | 0 | 0 | 0.125 | 0.612780906576 | 0.612780906576 |
| market_season_cap158_compact_depth2 | 2026-09-15 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.464290173309 | 0.464290173309 |
| market_season_cap158_compact_depth2 | 2026-09-15 | serie_a | True | 0 | 10 | 0.0304245671764 | 0 | 0.125 | 0.743519932779 | 0.743635639565 |
| market_season_cap158_compact_depth2 | 2026-09-15 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.660568619224 | 0.660568619224 |
| market_season_cap158_compact_depth2 | 2026-09-16 | la_liga | True | 0 | 80 | 0.844332706112 | 9 | 0.0588235294118 | 0.445703490195 | 0.487638650113 |
| market_season_cap158_compact_depth2 | 2026-09-16 | la_liga | True | 1 | 40 | 0.55158075824 | 6 | 0.0714285714286 | 0.66562988707 | 0.687361410846 |
| market_season_cap158_compact_depth2 | 2026-09-17 | la_liga | True | 0 | 80 | 0.380801157161 | 11 | 0.0526315789474 | 0.539702772701 | 0.547334852769 |
| market_season_cap158_compact_depth2 | 2026-09-17 | la_liga | True | 1 | 40 | 0.380284411924 | 7 | 0.0666666666667 | 0.664214708262 | 0.673855790525 |
| market_season_cap158_compact_depth2 | 2026-09-18 | la_liga | True | 0 | 80 | 0.253380374329 | 14 | 0.0454545454545 | 0.530467983535 | 0.533386238721 |
| market_season_cap158_compact_depth2 | 2026-09-18 | la_liga | True | 1 | 40 | 0.375838658375 | 10 | 0.0555555555556 | 0.67014503469 | 0.677992517864 |
| market_season_cap158_compact_depth2 | 2026-09-19 | bundesliga | True | 0 | 80 | 0.265969693184 | 0 | 0.125 | 0.560580011209 | 0.56942249592 |
| market_season_cap158_compact_depth2 | 2026-09-19 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.63488202501 | 0.63488202501 |
| market_season_cap158_compact_depth2 | 2026-09-19 | la_liga | True | 0 | 80 | 0.497252914222 | 18 | 0.0384615384615 | 0.558106226907 | 0.567616244627 |
| market_season_cap158_compact_depth2 | 2026-09-19 | la_liga | True | 1 | 40 | 0.310261768625 | 12 | 0.05 | 0.611829329184 | 0.616642447438 |
| market_season_cap158_compact_depth2 | 2026-09-19 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.675061312197 | 0.675061312197 |
| market_season_cap158_compact_depth2 | 2026-09-19 | ligue_1 | True | 1 | 20 | 0.0801106019108 | 0 | 0.125 | 0.463810640833 | 0.4646128544 |
| market_season_cap158_compact_depth2 | 2026-09-19 | premier_league | True | 0 | 0 | 0 | 0 | 0.125 | 0.612399648172 | 0.612399648172 |
| market_season_cap158_compact_depth2 | 2026-09-19 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.466112052176 | 0.466112052176 |
| market_season_cap158_compact_depth2 | 2026-09-19 | serie_a | True | 0 | 10 | 0.0293247999183 | 0 | 0.125 | 0.752921722019 | 0.753029215005 |
| market_season_cap158_compact_depth2 | 2026-09-19 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.618065071758 | 0.618065071758 |
| market_season_cap158_compact_depth2 | 2026-09-20 | bundesliga | True | 0 | 80 | 0.135479788329 | 0 | 0.125 | 0.554306100403 | 0.556600447034 |
| market_season_cap158_compact_depth2 | 2026-09-20 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.661280245933 | 0.661280245933 |
| market_season_cap158_compact_depth2 | 2026-09-20 | la_liga | True | 0 | 80 | 0.35331015734 | 20 | 0.0357142857143 | 0.584087956501 | 0.588546101761 |
| market_season_cap158_compact_depth2 | 2026-09-20 | la_liga | True | 1 | 40 | 0.342517501693 | 13 | 0.047619047619 | 0.603346436915 | 0.608933019723 |
| market_season_cap158_compact_depth2 | 2026-09-20 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.684601016264 | 0.684601016264 |
| market_season_cap158_compact_depth2 | 2026-09-20 | ligue_1 | True | 1 | 20 | 0.104976449177 | 0 | 0.125 | 0.473280236398 | 0.474657743258 |
| market_season_cap158_compact_depth2 | 2026-09-20 | premier_league | True | 0 | 0 | 0 | 0 | 0.125 | 0.620267971132 | 0.620267971132 |
| market_season_cap158_compact_depth2 | 2026-09-20 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.466112052176 | 0.466112052176 |
| market_season_cap158_compact_depth2 | 2026-09-20 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.691412388682 | 0.691412388682 |
| market_season_cap158_compact_depth2 | 2026-09-20 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.586809642028 | 0.586809642028 |
| market_season_cap158_compact_depth2 | 2026-09-21 | bundesliga | True | 0 | 80 | 0.127033351567 | 0 | 0.125 | 0.535575402603 | 0.537592586654 |
| market_season_cap158_compact_depth2 | 2026-09-21 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.623006901668 | 0.623006901668 |
| market_season_cap158_compact_depth2 | 2026-09-21 | la_liga | True | 0 | 80 | 0.38298972995 | 21 | 0.0344827586207 | 0.566063554484 | 0.571121524596 |
| market_season_cap158_compact_depth2 | 2026-09-21 | la_liga | True | 1 | 40 | 0.33457802627 | 14 | 0.0454545454545 | 0.629422540775 | 0.634510834214 |
| market_season_cap158_compact_depth2 | 2026-09-21 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.670915942284 | 0.670915942284 |
| market_season_cap158_compact_depth2 | 2026-09-21 | ligue_1 | True | 1 | 20 | 0.109203550173 | 0 | 0.125 | 0.54879537464 | 0.550286051561 |
| market_season_cap158_compact_depth2 | 2026-09-21 | serie_a | True | 0 | 10 | 0.0185538133436 | 2 | 0.1 | 0.724688629636 | 0.724723054035 |
| market_season_cap158_compact_depth2 | 2026-09-21 | serie_a | True | 1 | 20 | 0.0588857667178 | 1 | 0.111111111111 | 0.619077313975 | 0.619462595477 |
| market_season_cap158_compact_depth2 | 2026-10-10 | bundesliga | True | 0 | 40 | 0.0832858694486 | 0 | 0.125 | 0.536416856426 | 0.537283923433 |
| market_season_cap158_compact_depth2 | 2026-10-10 | bundesliga | True | 1 | 40 | 0.0510068520087 | 0 | 0.125 | 0.596567191613 | 0.596892403982 |
| market_season_cap158_compact_depth2 | 2026-10-10 | la_liga | True | 0 | 80 | 0.378653904557 | 24 | 0.03125 | 0.527921287031 | 0.532401873889 |
| market_season_cap158_compact_depth2 | 2026-10-10 | la_liga | True | 1 | 20 | 0.335139509948 | 17 | 0.04 | 0.642522246801 | 0.647014986446 |
| market_season_cap158_compact_depth2 | 2026-10-10 | ligue_1 | True | 0 | 0 | 0 | 2 | 0.1 | 0.715230259709 | 0.715230259709 |
| market_season_cap158_compact_depth2 | 2026-10-10 | ligue_1 | True | 1 | 20 | 0.122634572393 | 1 | 0.111111111111 | 0.561832834125 | 0.563503860608 |
| market_season_cap158_compact_depth2 | 2026-10-10 | premier_league | True | 0 | 0 | 0 | 0 | 0.125 | 0.632153602197 | 0.632153602197 |
| market_season_cap158_compact_depth2 | 2026-10-10 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.54990317852 | 0.54990317852 |
| market_season_cap158_compact_depth2 | 2026-10-10 | serie_a | True | 0 | 5 | 0.040644388719 | 5 | 0.0769230769231 | 0.690493960441 | 0.690621034775 |
| market_season_cap158_compact_depth2 | 2026-10-10 | serie_a | True | 1 | 20 | 0.207458909634 | 3 | 0.0909090909091 | 0.720159874349 | 0.724072528821 |
| market_season_cap158_compact_depth2 | 2026-10-11 | bundesliga | True | 0 | 40 | 0.0860974945457 | 0 | 0.125 | 0.535807873252 | 0.536734470573 |
| market_season_cap158_compact_depth2 | 2026-10-11 | bundesliga | True | 1 | 80 | 0.113971944869 | 0 | 0.125 | 0.6258054854 | 0.627429185927 |
| market_season_cap158_compact_depth2 | 2026-10-11 | la_liga | True | 0 | 80 | 0.317665595806 | 27 | 0.0285714285714 | 0.506558988139 | 0.509442171875 |
| market_season_cap158_compact_depth2 | 2026-10-11 | la_liga | True | 1 | 80 | 0.452128357377 | 20 | 0.0357142857143 | 0.581122642026 | 0.588423358153 |
| market_season_cap158_compact_depth2 | 2026-10-11 | ligue_1 | True | 0 | 0 | 0 | 8 | 0.0625 | 0.797321170198 | 0.797321170198 |
| market_season_cap158_compact_depth2 | 2026-10-11 | ligue_1 | True | 1 | 20 | 0.204034739019 | 3 | 0.0909090909091 | 0.539550767311 | 0.543335328649 |
| market_season_cap158_compact_depth2 | 2026-10-11 | premier_league | True | 0 | 20 | 0.135594659946 | 5 | 0.0769230769231 | 0.83098003229 | 0.832394333199 |
| market_season_cap158_compact_depth2 | 2026-10-11 | premier_league | True | 1 | 20 | 0.0260101681429 | 2 | 0.1 | 0.678671005557 | 0.678738658442 |
| market_season_cap158_compact_depth2 | 2026-10-11 | serie_a | True | 0 | 5 | 0.0741444279794 | 7 | 0.0666666666667 | 0.642246549625 | 0.642613042705 |
| market_season_cap158_compact_depth2 | 2026-10-11 | serie_a | True | 1 | 40 | 0.26637385711 | 5 | 0.0769230769231 | 0.767961174967 | 0.773419254332 |
| market_season_cap158_compact_depth2 | 2026-10-12 | la_liga | True | 0 | 80 | 0.285538112527 | 29 | 0.027027027027 | 0.492409949461 | 0.494613517399 |
| market_season_cap158_compact_depth2 | 2026-10-12 | la_liga | True | 1 | 80 | 0.413884482374 | 22 | 0.0333333333333 | 0.569631264938 | 0.575341277096 |
| market_season_cap158_compact_depth2 | 2026-10-12 | ligue_1 | True | 0 | 0 | 0 | 9 | 0.0588235294118 | 0.776839211642 | 0.776839211642 |
| market_season_cap158_compact_depth2 | 2026-10-12 | ligue_1 | True | 1 | 20 | 0.164350255378 | 4 | 0.0833333333333 | 0.49295280234 | 0.495203719543 |
| market_season_cap158_compact_depth2 | 2026-10-12 | serie_a | True | 0 | 5 | 0.0907062214103 | 10 | 0.0555555555556 | 0.546696514294 | 0.547153604216 |
| market_season_cap158_compact_depth2 | 2026-10-12 | serie_a | True | 1 | 40 | 0.295519058806 | 8 | 0.0625 | 0.61511590072 | 0.620574120352 |
| market_season_cap158_compact_depth2 | 2026-10-13 | la_liga | True | 0 | 80 | 0.267530186532 | 32 | 0.025 | 0.538890133711 | 0.540679443728 |
| market_season_cap158_compact_depth2 | 2026-10-13 | la_liga | True | 1 | 80 | 0.421821382719 | 23 | 0.0322580645161 | 0.605535720547 | 0.611275503738 |
| market_season_cap158_compact_depth2 | 2026-10-13 | premier_league | True | 0 | 5 | 0.0233264669155 | 9 | 0.0588235294118 | 0.778511337977 | 0.778543345275 |
| market_season_cap158_compact_depth2 | 2026-10-13 | premier_league | True | 1 | 20 | 0.0505753397059 | 5 | 0.0769230769231 | 0.607112079311 | 0.607308838156 |
| market_season_cap158_compact_depth2 | 2026-10-13 | serie_a | True | 0 | 5 | 0.0846468820567 | 13 | 0.047619047619 | 0.539436911183 | 0.539778106166 |
| market_season_cap158_compact_depth2 | 2026-10-13 | serie_a | True | 1 | 40 | 0.430795363866 | 10 | 0.0555555555556 | 0.630555715447 | 0.640865973531 |
| market_season_cap158_compact_depth2 | 2026-10-17 | bundesliga | True | 0 | 40 | 0.077984064781 | 0 | 0.125 | 0.568360945273 | 0.569121134568 |
| market_season_cap158_compact_depth2 | 2026-10-17 | bundesliga | True | 1 | 80 | 0.0966266643906 | 0 | 0.125 | 0.612756256413 | 0.613923345447 |
| market_season_cap158_compact_depth2 | 2026-10-17 | la_liga | True | 0 | 80 | 0.1853342364 | 36 | 0.0227272727273 | 0.51814601201 | 0.518926666083 |
| market_season_cap158_compact_depth2 | 2026-10-17 | la_liga | True | 1 | 80 | 0.57767058394 | 27 | 0.0285714285714 | 0.574823682271 | 0.584358062373 |
| market_season_cap158_compact_depth2 | 2026-10-17 | ligue_1 | True | 0 | 0 | 0 | 11 | 0.0526315789474 | 0.719382717374 | 0.719382717374 |
| market_season_cap158_compact_depth2 | 2026-10-17 | ligue_1 | True | 1 | 40 | 0.297131778831 | 6 | 0.0714285714286 | 0.473279785201 | 0.479586020487 |
| market_season_cap158_compact_depth2 | 2026-10-17 | premier_league | True | 0 | 5 | 0.0294024466666 | 10 | 0.0555555555556 | 0.759885545387 | 0.75993357338 |
| market_season_cap158_compact_depth2 | 2026-10-17 | premier_league | True | 1 | 5 | 0.0467820238185 | 6 | 0.0714285714286 | 0.607961810927 | 0.608118136481 |
| market_season_cap158_compact_depth2 | 2026-10-17 | serie_a | True | 0 | 5 | 0.085396311058 | 18 | 0.0384615384615 | 0.569455478229 | 0.56973596015 |
| market_season_cap158_compact_depth2 | 2026-10-17 | serie_a | True | 1 | 40 | 0.723348419256 | 13 | 0.047619047619 | 0.629735029033 | 0.654650883111 |
| market_season_cap158_compact_depth2 | 2026-10-18 | bundesliga | True | 0 | 0 | 0 | 5 | 0.0769230769231 | 0.531128906164 | 0.531128906164 |
| market_season_cap158_compact_depth2 | 2026-10-18 | bundesliga | True | 1 | 80 | 0.177354497623 | 4 | 0.0833333333333 | 0.551849918463 | 0.554471136615 |
| market_season_cap158_compact_depth2 | 2026-10-18 | la_liga | True | 0 | 80 | 0.347571833492 | 39 | 0.0212765957447 | 0.522598272185 | 0.525168616429 |
| market_season_cap158_compact_depth2 | 2026-10-18 | la_liga | True | 1 | 80 | 0.312516146443 | 29 | 0.027027027027 | 0.582605476079 | 0.585245106938 |
| market_season_cap158_compact_depth2 | 2026-10-18 | ligue_1 | True | 0 | 0 | 0 | 17 | 0.04 | 0.623742112042 | 0.623742112042 |
| market_season_cap158_compact_depth2 | 2026-10-18 | ligue_1 | True | 1 | 20 | 0.612042095992 | 12 | 0.05 | 0.50018527042 | 0.518915046784 |
| market_season_cap158_compact_depth2 | 2026-10-18 | premier_league | True | 0 | 0 | 0 | 15 | 0.0434782608696 | 0.66304953404 | 0.66304953404 |
| market_season_cap158_compact_depth2 | 2026-10-18 | premier_league | True | 1 | 0 | 0 | 11 | 0.0526315789474 | 0.664835622753 | 0.664835622753 |
| market_season_cap158_compact_depth2 | 2026-10-18 | serie_a | True | 0 | 5 | 0.0784854454873 | 20 | 0.0357142857143 | 0.54479221842 | 0.545012217175 |
| market_season_cap158_compact_depth2 | 2026-10-18 | serie_a | True | 1 | 40 | 0.665784467083 | 15 | 0.0434782608696 | 0.594687706007 | 0.613960269338 |
| market_season_cap158_compact_depth2 | 2026-10-19 | la_liga | True | 0 | 80 | 0.253796538253 | 40 | 0.0208333333333 | 0.517290202737 | 0.51863213363 |
| market_season_cap158_compact_depth2 | 2026-10-19 | la_liga | True | 1 | 80 | 0.225891867524 | 30 | 0.0263157894737 | 0.57849580432 | 0.579838623683 |
| market_season_cap158_compact_depth2 | 2026-10-19 | ligue_1 | True | 0 | 0 | 0 | 18 | 0.0384615384615 | 0.614475310987 | 0.614475310987 |
| market_season_cap158_compact_depth2 | 2026-10-19 | ligue_1 | True | 1 | 20 | 0.486689558458 | 13 | 0.047619047619 | 0.489511116151 | 0.500790484071 |
| market_season_cap158_compact_depth2 | 2026-10-19 | serie_a | True | 0 | 20 | 0.119723179499 | 21 | 0.0344827586207 | 0.513781423135 | 0.514275686573 |
| market_season_cap158_compact_depth2 | 2026-10-19 | serie_a | True | 1 | 40 | 0.71725173773 | 16 | 0.0416666666667 | 0.600923660996 | 0.622359079966 |
| market_season_cap158_compact_depth2 | 2026-10-20 | la_liga | True | 0 | 5 | 0.288148501762 | 42 | 0.02 | 0.523876127197 | 0.525536718378 |
| market_season_cap158_compact_depth2 | 2026-10-20 | la_liga | True | 1 | 80 | 0.213948796106 | 31 | 0.025641025641 | 0.499201180098 | 0.500374874645 |
| market_season_cap158_compact_depth2 | 2026-10-20 | premier_league | True | 0 | 5 | 0.110556785559 | 20 | 0.0357142857143 | 0.67903556987 | 0.679472098542 |
| market_season_cap158_compact_depth2 | 2026-10-20 | premier_league | True | 1 | 20 | 0.00890167659945 | 14 | 0.0454545454545 | 0.685689241489 | 0.6856928433 |
| market_season_cap158_compact_depth2 | 2026-10-20 | serie_a | True | 0 | 20 | 0.168884142225 | 26 | 0.0294117647059 | 0.492179656779 | 0.493018534823 |
| market_season_cap158_compact_depth2 | 2026-10-20 | serie_a | True | 1 | 40 | 0.761083778173 | 20 | 0.0357142857143 | 0.535171349968 | 0.555858797018 |
| market_season_cap158_compact_depth2 | 2026-10-22 | la_liga | True | 0 | 5 | 0.214820800593 | 41 | 0.0204081632653 | 0.559485880718 | 0.560427676154 |
| market_season_cap158_compact_depth2 | 2026-10-22 | la_liga | True | 1 | 80 | 0.0286745982452 | 29 | 0.027027027027 | 0.466052639557 | 0.46607486206 |
| market_season_cap158_compact_depth2 | 2026-10-24 | bundesliga | True | 0 | 0 | 0 | 8 | 0.0625 | 0.541044531342 | 0.541044531342 |
| market_season_cap158_compact_depth2 | 2026-10-24 | bundesliga | True | 1 | 80 | 0.130414287398 | 6 | 0.0714285714286 | 0.558251550112 | 0.559466399138 |
| market_season_cap158_compact_depth2 | 2026-10-24 | la_liga | True | 0 | 80 | 0.106176239968 | 39 | 0.0212765957447 | 0.547092242609 | 0.547332102054 |
| market_season_cap158_compact_depth2 | 2026-10-24 | la_liga | True | 1 | 0 | 0 | 28 | 0.0277777777778 | 0.464467752673 | 0.464467752673 |
| market_season_cap158_compact_depth2 | 2026-10-24 | ligue_1 | True | 0 | 0 | 0 | 20 | 0.0357142857143 | 0.564648667019 | 0.564648667019 |
| market_season_cap158_compact_depth2 | 2026-10-24 | ligue_1 | True | 1 | 40 | 0.4983513456 | 15 | 0.0434782608696 | 0.48244900392 | 0.493247006688 |
| market_season_cap158_compact_depth2 | 2026-10-24 | premier_league | True | 0 | 5 | 0.206036375565 | 25 | 0.030303030303 | 0.650468341438 | 0.651754735015 |
| market_season_cap158_compact_depth2 | 2026-10-24 | premier_league | True | 1 | 0 | 0 | 18 | 0.0384615384615 | 0.641550967673 | 0.641550967673 |
| market_season_cap158_compact_depth2 | 2026-10-24 | serie_a | True | 0 | 5 | 0.0554845850234 | 28 | 0.0277777777778 | 0.550339750804 | 0.550425265781 |
| market_season_cap158_compact_depth2 | 2026-10-24 | serie_a | True | 1 | 40 | 0.794166568678 | 20 | 0.0357142857143 | 0.528499708145 | 0.551024727388 |
| market_season_cap158_compact_depth2 | 2026-10-25 | bundesliga | True | 0 | 0 | 0 | 9 | 0.0588235294118 | 0.518544477792 | 0.518544477792 |
| market_season_cap158_compact_depth2 | 2026-10-25 | bundesliga | True | 1 | 80 | 0.0498150015231 | 7 | 0.0666666666667 | 0.600351779093 | 0.600517214718 |
| market_season_cap158_compact_depth2 | 2026-10-25 | la_liga | True | 0 | 80 | 0.506500592703 | 40 | 0.0208333333333 | 0.558736042273 | 0.56408068499 |
| market_season_cap158_compact_depth2 | 2026-10-25 | la_liga | True | 1 | 80 | 0.118205499461 | 28 | 0.0277777777778 | 0.456683530357 | 0.457071656471 |
| market_season_cap158_compact_depth2 | 2026-10-25 | ligue_1 | True | 0 | 0 | 0 | 26 | 0.0294117647059 | 0.536590515656 | 0.536590515656 |
| market_season_cap158_compact_depth2 | 2026-10-25 | ligue_1 | True | 1 | 20 | 0.642762560277 | 20 | 0.0357142857143 | 0.460130920544 | 0.474886053005 |
| market_season_cap158_compact_depth2 | 2026-10-25 | premier_league | True | 0 | 5 | 0.14787865967 | 29 | 0.027027027027 | 0.666705286442 | 0.667296316117 |
| market_season_cap158_compact_depth2 | 2026-10-25 | premier_league | True | 1 | 0 | 0 | 20 | 0.0357142857143 | 0.639644626423 | 0.639644626423 |
| market_season_cap158_compact_depth2 | 2026-10-25 | serie_a | True | 0 | 5 | 0.0811918568989 | 30 | 0.0263157894737 | 0.534345667397 | 0.534519144176 |
| market_season_cap158_compact_depth2 | 2026-10-25 | serie_a | True | 1 | 40 | 0.612302966717 | 22 | 0.0333333333333 | 0.54552754221 | 0.558024706312 |
| market_season_cap158_compact_depth2 | 2026-10-26 | bundesliga | True | 0 | 0 | 0 | 15 | 0.0434782608696 | 0.607757371873 | 0.607757371873 |
| market_season_cap158_compact_depth2 | 2026-10-26 | bundesliga | True | 1 | 80 | 0.0635744779351 | 11 | 0.0526315789474 | 0.663244422912 | 0.663457144714 |
| market_season_cap158_compact_depth2 | 2026-10-26 | la_liga | True | 0 | 20 | 0.697291704661 | 41 | 0.0204081632653 | 0.566944470475 | 0.576867240299 |
| market_season_cap158_compact_depth2 | 2026-10-26 | la_liga | True | 1 | 80 | 0.236211024428 | 28 | 0.0277777777778 | 0.42440889611 | 0.425958775223 |
| market_season_cap158_compact_depth2 | 2026-10-26 | ligue_1 | True | 0 | 0 | 0 | 27 | 0.0285714285714 | 0.520428598618 | 0.520428598618 |
| market_season_cap158_compact_depth2 | 2026-10-26 | ligue_1 | True | 1 | 20 | 0.476012730398 | 21 | 0.0344827586207 | 0.473145179511 | 0.480958562943 |
| market_season_cap158_compact_depth2 | 2026-10-26 | premier_league | True | 0 | 5 | 0.118487738352 | 30 | 0.0263157894737 | 0.657883371859 | 0.658252828284 |
| market_season_cap158_compact_depth2 | 2026-10-26 | premier_league | True | 1 | 0 | 0 | 21 | 0.0344827586207 | 0.658418476438 | 0.658418476438 |
| market_season_cap158_compact_depth2 | 2026-10-26 | serie_a | True | 0 | 5 | 0.090278580563 | 32 | 0.025 | 0.5219565552 | 0.522160310753 |
| market_season_cap158_compact_depth2 | 2026-10-26 | serie_a | True | 1 | 40 | 0.518553227932 | 24 | 0.03125 | 0.586672142256 | 0.595075187575 |
| market_season_cap158_compact_depth2 | 2026-10-27 | la_liga | True | 0 | 20 | 0.498213904727 | 39 | 0.0212765957447 | 0.538550685927 | 0.543831900711 |
| market_season_cap158_compact_depth2 | 2026-10-27 | la_liga | True | 1 | 80 | 0.317371476366 | 28 | 0.0277777777778 | 0.437799046679 | 0.440596953735 |
| market_season_cap158_compact_depth2 | 2026-10-28 | serie_a | True | 0 | 5 | 0.0678966292943 | 36 | 0.0227272727273 | 0.495112120846 | 0.495216892489 |
| market_season_cap158_compact_depth2 | 2026-10-28 | serie_a | True | 1 | 40 | 0.582460145973 | 28 | 0.0277777777778 | 0.569417836719 | 0.578841720654 |
| market_season_cap158_compact_depth2 | 2026-10-29 | serie_a | True | 0 | 5 | 0.0820989344146 | 38 | 0.0217391304348 | 0.486105125257 | 0.486251652105 |
| market_season_cap158_compact_depth2 | 2026-10-29 | serie_a | True | 1 | 80 | 0.46320769536 | 30 | 0.0263157894737 | 0.597110044069 | 0.602756395886 |
| market_season_cap158_compact_depth2 | 2026-10-30 | serie_a | True | 0 | 5 | 0.0376247586554 | 40 | 0.0208333333333 | 0.487547732588 | 0.487577224722 |
| market_season_cap158_compact_depth2 | 2026-10-30 | serie_a | True | 1 | 80 | 0.429798164723 | 32 | 0.025 | 0.596637601819 | 0.601255763379 |
| market_season_cap158_expanded_depth1 | 2026-09-04 | la_liga | True | 0 | 80 | 0.249626740611 | 0 | 0.125 | 0.482785585867 | 0.490574774571 |
| market_season_cap158_expanded_depth1 | 2026-09-04 | la_liga | True | 1 | 10 | 0.0268820840509 | 0 | 0.125 | 0.605643440766 | 0.605733771571 |
| market_season_cap158_expanded_depth1 | 2026-09-05 | la_liga | True | 0 | 80 | 0.266812448668 | 0 | 0.125 | 0.450156056806 | 0.459054667152 |
| market_season_cap158_expanded_depth1 | 2026-09-05 | la_liga | True | 1 | 0 | 0 | 0 | 0.125 | 0.666823814245 | 0.666823814245 |
| market_season_cap158_expanded_depth1 | 2026-09-06 | la_liga | True | 0 | 80 | 0.322281611256 | 0 | 0.125 | 0.467975704754 | 0.480958884373 |
| market_season_cap158_expanded_depth1 | 2026-09-06 | la_liga | True | 1 | 10 | 0.00783970423284 | 0 | 0.125 | 0.593321873951 | 0.593329556571 |
| market_season_cap158_expanded_depth1 | 2026-09-07 | la_liga | True | 0 | 80 | 0.261379301539 | 0 | 0.125 | 0.470596948187 | 0.479136840596 |
| market_season_cap158_expanded_depth1 | 2026-09-07 | la_liga | True | 1 | 20 | 0.0766978613066 | 0 | 0.125 | 0.550580833976 | 0.551316154217 |
| market_season_cap158_expanded_depth1 | 2026-09-08 | la_liga | True | 0 | 80 | 0.313127376821 | 0 | 0.125 | 0.456467597096 | 0.46872369136 |
| market_season_cap158_expanded_depth1 | 2026-09-08 | la_liga | True | 1 | 20 | 0.0970282185901 | 0 | 0.125 | 0.56198893516 | 0.56316574456 |
| market_season_cap158_expanded_depth1 | 2026-09-12 | la_liga | True | 0 | 80 | 0.323791416536 | 0 | 0.125 | 0.45210874122 | 0.465213851397 |
| market_season_cap158_expanded_depth1 | 2026-09-12 | la_liga | True | 1 | 20 | 0.10155267213 | 0 | 0.125 | 0.553313594701 | 0.554602712853 |
| market_season_cap158_expanded_depth1 | 2026-09-12 | ligue_1 | True | 0 | 80 | 0.0142507370537 | 0 | 0.125 | 0.686529761152 | 0.68655514659 |
| market_season_cap158_expanded_depth1 | 2026-09-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.521337667389 | 0.521337667389 |
| market_season_cap158_expanded_depth1 | 2026-09-12 | premier_league | True | 0 | 5 | 0.0136602943528 | 0 | 0.125 | 0.606479046276 | 0.606502371731 |
| market_season_cap158_expanded_depth1 | 2026-09-12 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.447243940429 | 0.447243940429 |
| market_season_cap158_expanded_depth1 | 2026-09-12 | serie_a | True | 0 | 80 | 0.101240345613 | 0 | 0.125 | 0.727299152398 | 0.728580353345 |
| market_season_cap158_expanded_depth1 | 2026-09-12 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.720788475066 | 0.720788475066 |
| market_season_cap158_expanded_depth1 | 2026-09-13 | la_liga | True | 0 | 80 | 0.267758287617 | 1 | 0.111111111111 | 0.529926420773 | 0.537892476394 |
| market_season_cap158_expanded_depth1 | 2026-09-13 | la_liga | True | 1 | 20 | 0.10155267213 | 0 | 0.125 | 0.553313594701 | 0.554602712853 |
| market_season_cap158_expanded_depth1 | 2026-09-13 | ligue_1 | True | 0 | 5 | 0.00547367099086 | 0 | 0.125 | 0.68519217511 | 0.685195920245 |
| market_season_cap158_expanded_depth1 | 2026-09-13 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.480632149409 | 0.480632149409 |
| market_season_cap158_expanded_depth1 | 2026-09-13 | premier_league | True | 0 | 80 | 0.0224161333447 | 0 | 0.125 | 0.632597943159 | 0.632660753538 |
| market_season_cap158_expanded_depth1 | 2026-09-13 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.452831397614 | 0.452831397614 |
| market_season_cap158_expanded_depth1 | 2026-09-13 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.739502017028 | 0.739502017028 |
| market_season_cap158_expanded_depth1 | 2026-09-13 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.620011566469 | 0.620011566469 |
| market_season_cap158_expanded_depth1 | 2026-09-14 | la_liga | True | 0 | 80 | 0.380488049596 | 3 | 0.0909090909091 | 0.48144896343 | 0.494609977601 |
| market_season_cap158_expanded_depth1 | 2026-09-14 | la_liga | True | 1 | 40 | 0.348198587737 | 2 | 0.1 | 0.680141681388 | 0.692265907038 |
| market_season_cap158_expanded_depth1 | 2026-09-14 | ligue_1 | True | 0 | 5 | 0.0104938994675 | 0 | 0.125 | 0.67661018388 | 0.676623949121 |
| market_season_cap158_expanded_depth1 | 2026-09-14 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.455451946413 | 0.455451946413 |
| market_season_cap158_expanded_depth1 | 2026-09-14 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.750874953037 | 0.750874953037 |
| market_season_cap158_expanded_depth1 | 2026-09-14 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.61502486193 | 0.61502486193 |
| market_season_cap158_expanded_depth1 | 2026-09-15 | la_liga | True | 0 | 80 | 0.468592292558 | 6 | 0.0714285714286 | 0.408173753116 | 0.423857948591 |
| market_season_cap158_expanded_depth1 | 2026-09-15 | la_liga | True | 1 | 40 | 0.529651919813 | 5 | 0.0769230769231 | 0.673117476576 | 0.694696796281 |
| market_season_cap158_expanded_depth1 | 2026-09-15 | premier_league | True | 0 | 5 | 0.00258455136685 | 0 | 0.125 | 0.612779231835 | 0.612780066823 |
| market_season_cap158_expanded_depth1 | 2026-09-15 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.464290173309 | 0.464290173309 |
| market_season_cap158_expanded_depth1 | 2026-09-15 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.74375871928 | 0.74375871928 |
| market_season_cap158_expanded_depth1 | 2026-09-15 | serie_a | True | 1 | 10 | 0.00346793902102 | 0 | 0.125 | 0.660565590483 | 0.660567093808 |
| market_season_cap158_expanded_depth1 | 2026-09-16 | la_liga | True | 0 | 80 | 0.532256369952 | 9 | 0.0588235294118 | 0.501101659872 | 0.517766180069 |
| market_season_cap158_expanded_depth1 | 2026-09-16 | la_liga | True | 1 | 40 | 0.634426358968 | 6 | 0.0714285714286 | 0.651970192522 | 0.680719964304 |
| market_season_cap158_expanded_depth1 | 2026-09-17 | la_liga | True | 0 | 80 | 0.235233620686 | 11 | 0.0526315789474 | 0.551901507405 | 0.554813868263 |
| market_season_cap158_expanded_depth1 | 2026-09-17 | la_liga | True | 1 | 40 | 0.418069807794 | 7 | 0.0666666666667 | 0.660034866223 | 0.671687023835 |
| market_season_cap158_expanded_depth1 | 2026-09-18 | la_liga | True | 0 | 80 | 0.228093345077 | 14 | 0.0454545454545 | 0.532194840805 | 0.534559685081 |
| market_season_cap158_expanded_depth1 | 2026-09-18 | la_liga | True | 1 | 40 | 0.537175002191 | 10 | 0.0555555555556 | 0.649952493421 | 0.66598343692 |
| market_season_cap158_expanded_depth1 | 2026-09-19 | bundesliga | True | 0 | 80 | 0.131682655581 | 0 | 0.125 | 0.577964903018 | 0.580132443241 |
| market_season_cap158_expanded_depth1 | 2026-09-19 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.63488202501 | 0.63488202501 |
| market_season_cap158_expanded_depth1 | 2026-09-19 | la_liga | True | 0 | 80 | 0.499141714089 | 18 | 0.0384615384615 | 0.560796648014 | 0.570379049965 |
| market_season_cap158_expanded_depth1 | 2026-09-19 | la_liga | True | 1 | 40 | 0.448233016052 | 12 | 0.05 | 0.598838411677 | 0.608884053511 |
| market_season_cap158_expanded_depth1 | 2026-09-19 | ligue_1 | True | 0 | 5 | 0.012806613274 | 0 | 0.125 | 0.675020048606 | 0.675040549774 |
| market_season_cap158_expanded_depth1 | 2026-09-19 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.465439193877 | 0.465439193877 |
| market_season_cap158_expanded_depth1 | 2026-09-19 | premier_league | True | 0 | 5 | 0.0145489772187 | 0 | 0.125 | 0.612346576833 | 0.612373035925 |
| market_season_cap158_expanded_depth1 | 2026-09-19 | premier_league | True | 1 | 80 | 0.00515797080966 | 0 | 0.125 | 0.46610518709 | 0.466108512673 |
| market_season_cap158_expanded_depth1 | 2026-09-19 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.753143486127 | 0.753143486127 |
| market_season_cap158_expanded_depth1 | 2026-09-19 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.618065071758 | 0.618065071758 |
| market_season_cap158_expanded_depth1 | 2026-09-20 | bundesliga | True | 0 | 80 | 0.171661536178 | 0 | 0.125 | 0.551283714348 | 0.554967174724 |
| market_season_cap158_expanded_depth1 | 2026-09-20 | bundesliga | True | 1 | 80 | 0.00420639954369 | 0 | 0.125 | 0.661275261443 | 0.661277473168 |
| market_season_cap158_expanded_depth1 | 2026-09-20 | la_liga | True | 0 | 80 | 0.65656022691 | 20 | 0.0357142857143 | 0.553911517871 | 0.56930692257 |
| market_season_cap158_expanded_depth1 | 2026-09-20 | la_liga | True | 1 | 40 | 0.457688809135 | 13 | 0.047619047619 | 0.592551225937 | 0.602526418604 |
| market_season_cap158_expanded_depth1 | 2026-09-20 | ligue_1 | True | 0 | 5 | 0.0163635519196 | 0 | 0.125 | 0.684533637026 | 0.684567107755 |
| market_season_cap158_expanded_depth1 | 2026-09-20 | ligue_1 | True | 1 | 5 | 0.00225338686464 | 0 | 0.125 | 0.476086485785 | 0.476087120504 |
| market_season_cap158_expanded_depth1 | 2026-09-20 | premier_league | True | 0 | 5 | 0.0160976309403 | 0 | 0.125 | 0.620202996114 | 0.62023538783 |
| market_season_cap158_expanded_depth1 | 2026-09-20 | premier_league | True | 1 | 80 | 0.00515797080966 | 0 | 0.125 | 0.46610518709 | 0.466108512673 |
| market_season_cap158_expanded_depth1 | 2026-09-20 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.691412388682 | 0.691412388682 |
| market_season_cap158_expanded_depth1 | 2026-09-20 | serie_a | True | 1 | 10 | 0.0249100003731 | 0 | 0.125 | 0.586653351064 | 0.586730914579 |
| market_season_cap158_expanded_depth1 | 2026-09-21 | bundesliga | True | 0 | 80 | 0.11607596207 | 0 | 0.125 | 0.536480677428 | 0.53816488105 |
| market_season_cap158_expanded_depth1 | 2026-09-21 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.623006901668 | 0.623006901668 |
| market_season_cap158_expanded_depth1 | 2026-09-21 | la_liga | True | 0 | 80 | 0.703683577376 | 21 | 0.0344827586207 | 0.532737745527 | 0.549812593012 |
| market_season_cap158_expanded_depth1 | 2026-09-21 | la_liga | True | 1 | 40 | 0.552128291346 | 14 | 0.0454545454545 | 0.606895256714 | 0.620751877173 |
| market_season_cap158_expanded_depth1 | 2026-09-21 | ligue_1 | True | 0 | 5 | 0.0452722776921 | 0 | 0.125 | 0.670400369167 | 0.670656566558 |
| market_season_cap158_expanded_depth1 | 2026-09-21 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.551853397132 | 0.551853397132 |
| market_season_cap158_expanded_depth1 | 2026-09-21 | serie_a | True | 0 | 0 | 0 | 2 | 0.1 | 0.72475906333 | 0.72475906333 |
| market_season_cap158_expanded_depth1 | 2026-09-21 | serie_a | True | 1 | 0 | 0 | 1 | 0.111111111111 | 0.619885089776 | 0.619885089776 |
| market_season_cap158_expanded_depth1 | 2026-10-10 | bundesliga | True | 0 | 80 | 0.0932879019643 | 0 | 0.125 | 0.535824787719 | 0.536912616801 |
| market_season_cap158_expanded_depth1 | 2026-10-10 | bundesliga | True | 1 | 5 | 0.00305367365926 | 0 | 0.125 | 0.597303703846 | 0.597304869461 |
| market_season_cap158_expanded_depth1 | 2026-10-10 | la_liga | True | 0 | 80 | 0.627256947138 | 24 | 0.03125 | 0.505902066718 | 0.518197419147 |
| market_season_cap158_expanded_depth1 | 2026-10-10 | la_liga | True | 1 | 40 | 0.65719268524 | 17 | 0.04 | 0.608255519868 | 0.625531608889 |
| market_season_cap158_expanded_depth1 | 2026-10-10 | ligue_1 | True | 0 | 5 | 0.0167307139474 | 2 | 0.1 | 0.715173748403 | 0.715201740082 |
| market_season_cap158_expanded_depth1 | 2026-10-10 | ligue_1 | True | 1 | 80 | 0.113561096428 | 1 | 0.111111111111 | 0.562234680801 | 0.563667583315 |
| market_season_cap158_expanded_depth1 | 2026-10-10 | premier_league | True | 0 | 80 | 0.146970880507 | 0 | 0.125 | 0.626150189984 | 0.628850244949 |
| market_season_cap158_expanded_depth1 | 2026-10-10 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.54990317852 | 0.54990317852 |
| market_season_cap158_expanded_depth1 | 2026-10-10 | serie_a | True | 0 | 0 | 0 | 5 | 0.0769230769231 | 0.690750868178 | 0.690750868178 |
| market_season_cap158_expanded_depth1 | 2026-10-10 | serie_a | True | 1 | 80 | 0.143320880647 | 3 | 0.0909090909091 | 0.724241934593 | 0.72610928685 |
| market_season_cap158_expanded_depth1 | 2026-10-11 | bundesliga | True | 0 | 80 | 0.094202029816 | 0 | 0.125 | 0.535299487726 | 0.536408740529 |
| market_season_cap158_expanded_depth1 | 2026-10-11 | bundesliga | True | 1 | 80 | 0.0406992765818 | 0 | 0.125 | 0.629350894677 | 0.629557948567 |
| market_season_cap158_expanded_depth1 | 2026-10-11 | la_liga | True | 0 | 80 | 0.593766319808 | 27 | 0.0285714285714 | 0.485812363075 | 0.495885461433 |
| market_season_cap158_expanded_depth1 | 2026-10-11 | la_liga | True | 1 | 40 | 0.816423917793 | 20 | 0.0357142857143 | 0.540592274968 | 0.564397561166 |
| market_season_cap158_expanded_depth1 | 2026-10-11 | ligue_1 | True | 0 | 0 | 0 | 8 | 0.0625 | 0.797321170198 | 0.797321170198 |
| market_season_cap158_expanded_depth1 | 2026-10-11 | ligue_1 | True | 1 | 80 | 0.0832810636926 | 3 | 0.0909090909091 | 0.54596446507 | 0.546594986485 |
| market_season_cap158_expanded_depth1 | 2026-10-11 | premier_league | True | 0 | 80 | 0.226111921343 | 5 | 0.0769230769231 | 0.824578183258 | 0.828510998717 |
| market_season_cap158_expanded_depth1 | 2026-10-11 | premier_league | True | 1 | 80 | 0.253275175715 | 2 | 0.1 | 0.664841572391 | 0.671256403854 |
| market_season_cap158_expanded_depth1 | 2026-10-11 | serie_a | True | 0 | 20 | 0.0134439295901 | 7 | 0.0666666666667 | 0.642962843844 | 0.642974893127 |
| market_season_cap158_expanded_depth1 | 2026-10-11 | serie_a | True | 1 | 80 | 0.169707839778 | 5 | 0.0769230769231 | 0.775485371748 | 0.777700814123 |
| market_season_cap158_expanded_depth1 | 2026-10-12 | la_liga | True | 0 | 80 | 0.598081888685 | 29 | 0.027027027027 | 0.470704814435 | 0.480372434585 |
| market_season_cap158_expanded_depth1 | 2026-10-12 | la_liga | True | 1 | 40 | 0.692255004699 | 22 | 0.0333333333333 | 0.54406248104 | 0.560036380757 |
| market_season_cap158_expanded_depth1 | 2026-10-12 | ligue_1 | True | 0 | 0 | 0 | 9 | 0.0588235294118 | 0.776839211642 | 0.776839211642 |
| market_season_cap158_expanded_depth1 | 2026-10-12 | ligue_1 | True | 1 | 80 | 0.128866412738 | 4 | 0.0833333333333 | 0.494649617404 | 0.496033496765 |
| market_season_cap158_expanded_depth1 | 2026-10-12 | serie_a | True | 0 | 10 | 0.0694293280876 | 10 | 0.0555555555556 | 0.547072812322 | 0.547340614077 |
| market_season_cap158_expanded_depth1 | 2026-10-12 | serie_a | True | 1 | 80 | 0.129847243842 | 8 | 0.0625 | 0.625222322434 | 0.626276091605 |
| market_season_cap158_expanded_depth1 | 2026-10-13 | la_liga | True | 0 | 80 | 0.316680656921 | 32 | 0.025 | 0.536471374468 | 0.53897854043 |
| market_season_cap158_expanded_depth1 | 2026-10-13 | la_liga | True | 1 | 40 | 0.553618993383 | 23 | 0.0322580645161 | 0.595549859583 | 0.605436762481 |
| market_season_cap158_expanded_depth1 | 2026-10-13 | premier_league | True | 0 | 20 | 0.0826001427984 | 9 | 0.0588235294118 | 0.777719269798 | 0.778120610009 |
| market_season_cap158_expanded_depth1 | 2026-10-13 | premier_league | True | 1 | 80 | 0.431726387551 | 5 | 0.0769230769231 | 0.575465654785 | 0.589803168147 |
| market_season_cap158_expanded_depth1 | 2026-10-13 | serie_a | True | 0 | 10 | 0.0720465678892 | 13 | 0.047619047619 | 0.539619425409 | 0.539866601978 |
| market_season_cap158_expanded_depth1 | 2026-10-13 | serie_a | True | 1 | 80 | 0.607888122031 | 10 | 0.0555555555556 | 0.602194827865 | 0.622724159471 |
| market_season_cap158_expanded_depth1 | 2026-10-17 | bundesliga | True | 0 | 80 | 0.0789056095317 | 0 | 0.125 | 0.568260951079 | 0.569039212981 |
| market_season_cap158_expanded_depth1 | 2026-10-17 | bundesliga | True | 1 | 80 | 0.0408133142229 | 0 | 0.125 | 0.615225724817 | 0.615433940644 |
| market_season_cap158_expanded_depth1 | 2026-10-17 | la_liga | True | 0 | 80 | 0.380493020654 | 36 | 0.0227272727273 | 0.509819120558 | 0.513109460075 |
| market_season_cap158_expanded_depth1 | 2026-10-17 | la_liga | True | 1 | 80 | 0.502011818552 | 27 | 0.0285714285714 | 0.58005259096 | 0.587253044274 |
| market_season_cap158_expanded_depth1 | 2026-10-17 | ligue_1 | True | 0 | 0 | 0 | 11 | 0.0526315789474 | 0.719382717374 | 0.719382717374 |
| market_season_cap158_expanded_depth1 | 2026-10-17 | ligue_1 | True | 1 | 80 | 0.150062020335 | 6 | 0.0714285714286 | 0.483638645722 | 0.485247117861 |
| market_season_cap158_expanded_depth1 | 2026-10-17 | premier_league | True | 0 | 10 | 0.052316562329 | 10 | 0.0555555555556 | 0.759671326418 | 0.759823383234 |
| market_season_cap158_expanded_depth1 | 2026-10-17 | premier_league | True | 1 | 80 | 0.328132123374 | 6 | 0.0714285714286 | 0.590811113447 | 0.598501877047 |
| market_season_cap158_expanded_depth1 | 2026-10-17 | serie_a | True | 0 | 5 | 0.0208957104394 | 18 | 0.0384615384615 | 0.569991214869 | 0.570008008358 |
| market_season_cap158_expanded_depth1 | 2026-10-17 | serie_a | True | 1 | 80 | 0.283414905503 | 13 | 0.047619047619 | 0.683477460058 | 0.687302412851 |
| market_season_cap158_expanded_depth1 | 2026-10-18 | bundesliga | True | 0 | 20 | 0.0930803017628 | 5 | 0.0769230769231 | 0.529754007825 | 0.530420464946 |
| market_season_cap158_expanded_depth1 | 2026-10-18 | bundesliga | True | 1 | 80 | 0.309746928442 | 4 | 0.0833333333333 | 0.539494582375 | 0.547489845682 |
| market_season_cap158_expanded_depth1 | 2026-10-18 | la_liga | True | 0 | 80 | 0.36306015793 | 39 | 0.0212765957447 | 0.522324342279 | 0.525128867349 |
| market_season_cap158_expanded_depth1 | 2026-10-18 | la_liga | True | 1 | 80 | 0.317998719734 | 29 | 0.027027027027 | 0.581993369472 | 0.584726428547 |
| market_season_cap158_expanded_depth1 | 2026-10-18 | ligue_1 | True | 0 | 0 | 0 | 17 | 0.04 | 0.623742112042 | 0.623742112042 |
| market_season_cap158_expanded_depth1 | 2026-10-18 | ligue_1 | True | 1 | 80 | 0.555929689762 | 12 | 0.05 | 0.505701670495 | 0.521154561493 |
| market_season_cap158_expanded_depth1 | 2026-10-18 | premier_league | True | 0 | 0 | 0 | 15 | 0.0434782608696 | 0.66304953404 | 0.66304953404 |
| market_season_cap158_expanded_depth1 | 2026-10-18 | premier_league | True | 1 | 5 | 0.0254672339002 | 11 | 0.0526315789474 | 0.664766746784 | 0.664800882573 |
| market_season_cap158_expanded_depth1 | 2026-10-18 | serie_a | True | 0 | 5 | 0.0336799352653 | 20 | 0.0357142857143 | 0.545157072719 | 0.545197584792 |
| market_season_cap158_expanded_depth1 | 2026-10-18 | serie_a | True | 1 | 80 | 0.263058377231 | 15 | 0.0434782608696 | 0.636508439567 | 0.639517122603 |
| market_season_cap158_expanded_depth1 | 2026-10-19 | la_liga | True | 0 | 80 | 0.307990884886 | 40 | 0.0208333333333 | 0.515558992844 | 0.517535209202 |
| market_season_cap158_expanded_depth1 | 2026-10-19 | la_liga | True | 1 | 80 | 0.30735280215 | 30 | 0.0263157894737 | 0.574820046649 | 0.577305987306 |
| market_season_cap158_expanded_depth1 | 2026-10-19 | ligue_1 | True | 0 | 0 | 0 | 18 | 0.0384615384615 | 0.614475310987 | 0.614475310987 |
| market_season_cap158_expanded_depth1 | 2026-10-19 | ligue_1 | True | 1 | 80 | 0.386317695727 | 13 | 0.047619047619 | 0.497535659316 | 0.504642390841 |
| market_season_cap158_expanded_depth1 | 2026-10-19 | serie_a | True | 0 | 5 | 0.0679422463149 | 21 | 0.0344827586207 | 0.51453294875 | 0.514692126296 |
| market_season_cap158_expanded_depth1 | 2026-10-19 | serie_a | True | 1 | 80 | 0.269583886701 | 16 | 0.0416666666667 | 0.648334295605 | 0.65136244027 |
| market_season_cap158_expanded_depth1 | 2026-10-20 | la_liga | True | 0 | 80 | 0.289343430455 | 42 | 0.02 | 0.521636447977 | 0.523310840392 |
| market_season_cap158_expanded_depth1 | 2026-10-20 | la_liga | True | 1 | 80 | 0.204902951908 | 31 | 0.025641025641 | 0.499500157312 | 0.500576701407 |
| market_season_cap158_expanded_depth1 | 2026-10-20 | premier_league | True | 0 | 10 | 0.0288417207188 | 20 | 0.0357142857143 | 0.679880771762 | 0.679910480506 |
| market_season_cap158_expanded_depth1 | 2026-10-20 | premier_league | True | 1 | 80 | 0.239772856903 | 14 | 0.0454545454545 | 0.678808702573 | 0.681421930887 |
| market_season_cap158_expanded_depth1 | 2026-10-20 | serie_a | True | 0 | 5 | 0.0885707526774 | 26 | 0.0294117647059 | 0.493546495842 | 0.493777224613 |
| market_season_cap158_expanded_depth1 | 2026-10-20 | serie_a | True | 1 | 80 | 0.277097167627 | 20 | 0.0357142857143 | 0.582119140356 | 0.584861384652 |
| market_season_cap158_expanded_depth1 | 2026-10-22 | la_liga | True | 0 | 80 | 0.21322442506 | 41 | 0.0204081632653 | 0.558292161531 | 0.559220011642 |
| market_season_cap158_expanded_depth1 | 2026-10-22 | la_liga | True | 1 | 80 | 0.0288335173216 | 29 | 0.027027027027 | 0.466052720709 | 0.466075190215 |
| market_season_cap158_expanded_depth1 | 2026-10-24 | bundesliga | True | 0 | 20 | 0.234582713318 | 8 | 0.0625 | 0.533714402963 | 0.53715371855 |
| market_season_cap158_expanded_depth1 | 2026-10-24 | bundesliga | True | 1 | 80 | 0.410894979311 | 6 | 0.0714285714286 | 0.532199310043 | 0.54425893033 |
| market_season_cap158_expanded_depth1 | 2026-10-24 | la_liga | True | 0 | 80 | 0.251453706547 | 39 | 0.0212765957447 | 0.543467302925 | 0.544812600085 |
| market_season_cap158_expanded_depth1 | 2026-10-24 | la_liga | True | 1 | 0 | 0 | 28 | 0.0277777777778 | 0.464467752673 | 0.464467752673 |
| market_season_cap158_expanded_depth1 | 2026-10-24 | ligue_1 | True | 0 | 0 | 0 | 20 | 0.0357142857143 | 0.564648667019 | 0.564648667019 |
| market_season_cap158_expanded_depth1 | 2026-10-24 | ligue_1 | True | 1 | 80 | 0.614889155477 | 15 | 0.0434782608696 | 0.467725149669 | 0.484163787648 |
| market_season_cap158_expanded_depth1 | 2026-10-24 | premier_league | True | 0 | 20 | 0.00682167798938 | 25 | 0.030303030303 | 0.653166836478 | 0.653168246638 |
| market_season_cap158_expanded_depth1 | 2026-10-24 | premier_league | True | 1 | 80 | 0.210144898411 | 18 | 0.0384615384615 | 0.636973247299 | 0.638671742619 |
| market_season_cap158_expanded_depth1 | 2026-10-24 | serie_a | True | 0 | 5 | 0.0219830269195 | 28 | 0.0277777777778 | 0.55048668287 | 0.550500106577 |
| market_season_cap158_expanded_depth1 | 2026-10-24 | serie_a | True | 1 | 80 | 0.265983043554 | 20 | 0.0357142857143 | 0.580673042571 | 0.583199720409 |
| market_season_cap158_expanded_depth1 | 2026-10-25 | bundesliga | True | 0 | 20 | 0.141024820989 | 9 | 0.0588235294118 | 0.516046303051 | 0.517216185412 |
| market_season_cap158_expanded_depth1 | 2026-10-25 | bundesliga | True | 1 | 80 | 0.56036731406 | 7 | 0.0666666666667 | 0.546577782391 | 0.567511884168 |
| market_season_cap158_expanded_depth1 | 2026-10-25 | la_liga | True | 0 | 80 | 0.542932041486 | 40 | 0.0208333333333 | 0.559797984474 | 0.565939134509 |
| market_season_cap158_expanded_depth1 | 2026-10-25 | la_liga | True | 1 | 80 | 0.222803036727 | 28 | 0.0277777777778 | 0.454112496482 | 0.455491418515 |
| market_season_cap158_expanded_depth1 | 2026-10-25 | ligue_1 | True | 0 | 0 | 0 | 26 | 0.0294117647059 | 0.536590515656 | 0.536590515656 |
| market_season_cap158_expanded_depth1 | 2026-10-25 | ligue_1 | True | 1 | 80 | 0.729038500373 | 20 | 0.0357142857143 | 0.445268169023 | 0.464250209559 |
| market_season_cap158_expanded_depth1 | 2026-10-25 | premier_league | True | 0 | 20 | 0.0911097855466 | 29 | 0.027027027027 | 0.667401262961 | 0.667625614124 |
| market_season_cap158_expanded_depth1 | 2026-10-25 | premier_league | True | 1 | 80 | 0.0782576730093 | 20 | 0.0357142857143 | 0.639006172502 | 0.639224896194 |
| market_season_cap158_expanded_depth1 | 2026-10-25 | serie_a | True | 0 | 10 | 0.0676187178111 | 30 | 0.0263157894737 | 0.534449788816 | 0.534570112264 |
| market_season_cap158_expanded_depth1 | 2026-10-25 | serie_a | True | 1 | 80 | 0.249310198674 | 22 | 0.0333333333333 | 0.574735279776 | 0.576807132281 |
| market_season_cap158_expanded_depth1 | 2026-10-26 | bundesliga | True | 0 | 0 | 0 | 15 | 0.0434782608696 | 0.607757371873 | 0.607757371873 |
| market_season_cap158_expanded_depth1 | 2026-10-26 | bundesliga | True | 1 | 80 | 0.387878371701 | 11 | 0.0526315789474 | 0.641638917216 | 0.64955731886 |
| market_season_cap158_expanded_depth1 | 2026-10-26 | la_liga | True | 0 | 80 | 0.559605443709 | 41 | 0.0204081632653 | 0.570498300561 | 0.576889285309 |
| market_season_cap158_expanded_depth1 | 2026-10-26 | la_liga | True | 1 | 80 | 0.146376086276 | 28 | 0.0277777777778 | 0.427135623954 | 0.427730789472 |
| market_season_cap158_expanded_depth1 | 2026-10-26 | ligue_1 | True | 0 | 0 | 0 | 27 | 0.0285714285714 | 0.520428598618 | 0.520428598618 |
| market_season_cap158_expanded_depth1 | 2026-10-26 | ligue_1 | True | 1 | 40 | 0.601170613067 | 21 | 0.0344827586207 | 0.461466423936 | 0.473928703454 |
| market_season_cap158_expanded_depth1 | 2026-10-26 | premier_league | True | 0 | 20 | 0.0451566425103 | 30 | 0.0263157894737 | 0.658530728437 | 0.658584389551 |
| market_season_cap158_expanded_depth1 | 2026-10-26 | premier_league | True | 1 | 5 | 0.0584804954642 | 21 | 0.0344827586207 | 0.658175869453 | 0.658293799396 |
| market_season_cap158_expanded_depth1 | 2026-10-26 | serie_a | True | 0 | 10 | 0.107038987539 | 32 | 0.025 | 0.521777634045 | 0.522064067666 |
| market_season_cap158_expanded_depth1 | 2026-10-26 | serie_a | True | 1 | 80 | 0.431841158325 | 24 | 0.03125 | 0.594758157159 | 0.600585869223 |
| market_season_cap158_expanded_depth1 | 2026-10-27 | la_liga | True | 0 | 80 | 0.365535177424 | 39 | 0.0212765957447 | 0.542671224649 | 0.545514117541 |
| market_season_cap158_expanded_depth1 | 2026-10-27 | la_liga | True | 1 | 80 | 0.324441062852 | 28 | 0.0277777777778 | 0.438041538004 | 0.440965482539 |
| market_season_cap158_expanded_depth1 | 2026-10-28 | serie_a | True | 0 | 10 | 0.132906066105 | 36 | 0.0227272727273 | 0.494492063908 | 0.494893518963 |
| market_season_cap158_expanded_depth1 | 2026-10-28 | serie_a | True | 1 | 80 | 0.404409431955 | 28 | 0.0277777777778 | 0.584028931314 | 0.588571903221 |
| market_season_cap158_expanded_depth1 | 2026-10-29 | serie_a | True | 0 | 10 | 0.120788914549 | 38 | 0.0217391304348 | 0.485744900553 | 0.486062073637 |
| market_season_cap158_expanded_depth1 | 2026-10-29 | serie_a | True | 1 | 80 | 0.208779999275 | 30 | 0.0263157894737 | 0.612784659489 | 0.613931740754 |
| market_season_cap158_expanded_depth1 | 2026-10-30 | serie_a | True | 0 | 10 | 0.111390499384 | 40 | 0.0208333333333 | 0.487069284718 | 0.487327781454 |
| market_season_cap158_expanded_depth1 | 2026-10-30 | serie_a | True | 1 | 80 | 0.192644328159 | 32 | 0.025 | 0.610045042905 | 0.610972838834 |
| market_season_cap158_expanded_depth2 | 2026-09-04 | la_liga | True | 0 | 80 | 0.337170054046 | 0 | 0.125 | 0.466425565568 | 0.480636021236 |
| market_season_cap158_expanded_depth2 | 2026-09-04 | la_liga | True | 1 | 10 | 0.0413490074708 | 0 | 0.125 | 0.605388986305 | 0.605602703857 |
| market_season_cap158_expanded_depth2 | 2026-09-05 | la_liga | True | 0 | 80 | 0.273347404346 | 0 | 0.125 | 0.448065644484 | 0.457405494917 |
| market_season_cap158_expanded_depth2 | 2026-09-05 | la_liga | True | 1 | 0 | 0 | 0 | 0.125 | 0.666823814245 | 0.666823814245 |
| market_season_cap158_expanded_depth2 | 2026-09-06 | la_liga | True | 0 | 80 | 0.338758110487 | 0 | 0.125 | 0.463120500013 | 0.47746513219 |
| market_season_cap158_expanded_depth2 | 2026-09-06 | la_liga | True | 1 | 5 | 0.0211292963061 | 0 | 0.125 | 0.593224604518 | 0.593280410413 |
| market_season_cap158_expanded_depth2 | 2026-09-07 | la_liga | True | 0 | 80 | 0.319467717916 | 0 | 0.125 | 0.460304063429 | 0.473061516278 |
| market_season_cap158_expanded_depth2 | 2026-09-07 | la_liga | True | 1 | 10 | 0.0739860099799 | 0 | 0.125 | 0.550683435992 | 0.551367677201 |
| market_season_cap158_expanded_depth2 | 2026-09-08 | la_liga | True | 0 | 80 | 0.390629362322 | 0 | 0.125 | 0.440075485683 | 0.459149398021 |
| market_season_cap158_expanded_depth2 | 2026-09-08 | la_liga | True | 1 | 20 | 0.068689601545 | 0 | 0.125 | 0.563157351364 | 0.563747134034 |
| market_season_cap158_expanded_depth2 | 2026-09-12 | la_liga | True | 0 | 80 | 0.40887801757 | 0 | 0.125 | 0.433380402741 | 0.454278056897 |
| market_season_cap158_expanded_depth2 | 2026-09-12 | la_liga | True | 1 | 20 | 0.0901940243791 | 0 | 0.125 | 0.553805567062 | 0.554822437316 |
| market_season_cap158_expanded_depth2 | 2026-09-12 | ligue_1 | True | 0 | 10 | 0.017583313807 | 0 | 0.125 | 0.686509498628 | 0.686548145243 |
| market_season_cap158_expanded_depth2 | 2026-09-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.521337667389 | 0.521337667389 |
| market_season_cap158_expanded_depth2 | 2026-09-12 | premier_league | True | 0 | 80 | 0.0797628976807 | 0 | 0.125 | 0.604642658368 | 0.605437923349 |
| market_season_cap158_expanded_depth2 | 2026-09-12 | premier_league | True | 1 | 5 | 0.0257521867428 | 0 | 0.125 | 0.447077570269 | 0.44716046716 |
| market_season_cap158_expanded_depth2 | 2026-09-12 | serie_a | True | 0 | 20 | 0.118177938075 | 0 | 0.125 | 0.726383624911 | 0.728129378042 |
| market_season_cap158_expanded_depth2 | 2026-09-12 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.720788475066 | 0.720788475066 |
| market_season_cap158_expanded_depth2 | 2026-09-13 | la_liga | True | 0 | 80 | 0.320829775607 | 1 | 0.111111111111 | 0.520926458581 | 0.532363319127 |
| market_season_cap158_expanded_depth2 | 2026-09-13 | la_liga | True | 1 | 20 | 0.0901940243791 | 0 | 0.125 | 0.553805567062 | 0.554822437316 |
| market_season_cap158_expanded_depth2 | 2026-09-13 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.685199714231 | 0.685199714231 |
| market_season_cap158_expanded_depth2 | 2026-09-13 | ligue_1 | True | 1 | 5 | 0.00192325122396 | 0 | 0.125 | 0.480631217899 | 0.480631680261 |
| market_season_cap158_expanded_depth2 | 2026-09-13 | premier_league | True | 0 | 80 | 0.13895671585 | 0 | 0.125 | 0.627071420759 | 0.629485041869 |
| market_season_cap158_expanded_depth2 | 2026-09-13 | premier_league | True | 1 | 80 | 0.0423037691086 | 0 | 0.125 | 0.452355829468 | 0.452579530578 |
| market_season_cap158_expanded_depth2 | 2026-09-13 | serie_a | True | 0 | 20 | 0.0499978986222 | 0 | 0.125 | 0.738813109545 | 0.739125583278 |
| market_season_cap158_expanded_depth2 | 2026-09-13 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.620011566469 | 0.620011566469 |
| market_season_cap158_expanded_depth2 | 2026-09-14 | la_liga | True | 0 | 80 | 0.429818687956 | 3 | 0.0909090909091 | 0.470969018747 | 0.487763937339 |
| market_season_cap158_expanded_depth2 | 2026-09-14 | la_liga | True | 1 | 20 | 0.23944660259 | 2 | 0.1 | 0.694563244054 | 0.700296711603 |
| market_season_cap158_expanded_depth2 | 2026-09-14 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.676637884525 | 0.676637884525 |
| market_season_cap158_expanded_depth2 | 2026-09-14 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.455451946413 | 0.455451946413 |
| market_season_cap158_expanded_depth2 | 2026-09-14 | serie_a | True | 0 | 20 | 0.0427916977941 | 0 | 0.125 | 0.750369022189 | 0.750597913364 |
| market_season_cap158_expanded_depth2 | 2026-09-14 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.61502486193 | 0.61502486193 |
| market_season_cap158_expanded_depth2 | 2026-09-15 | la_liga | True | 0 | 80 | 0.471072259208 | 6 | 0.0714285714286 | 0.405550034079 | 0.421400682178 |
| market_season_cap158_expanded_depth2 | 2026-09-15 | la_liga | True | 1 | 20 | 0.358462733017 | 5 | 0.0769230769231 | 0.700782843547 | 0.710667115159 |
| market_season_cap158_expanded_depth2 | 2026-09-15 | premier_league | True | 0 | 80 | 0.0617540459992 | 0 | 0.125 | 0.611717459076 | 0.612194154351 |
| market_season_cap158_expanded_depth2 | 2026-09-15 | premier_league | True | 1 | 5 | 0.0326229942112 | 0 | 0.125 | 0.464023017259 | 0.464156049728 |
| market_season_cap158_expanded_depth2 | 2026-09-15 | serie_a | True | 0 | 5 | 0.0139629658077 | 0 | 0.125 | 0.743709286806 | 0.743733657358 |
| market_season_cap158_expanded_depth2 | 2026-09-15 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.660568619224 | 0.660568619224 |
| market_season_cap158_expanded_depth2 | 2026-09-16 | la_liga | True | 0 | 80 | 0.389621904162 | 9 | 0.0588235294118 | 0.515488902507 | 0.524418621813 |
| market_season_cap158_expanded_depth2 | 2026-09-16 | la_liga | True | 1 | 20 | 0.455644558231 | 6 | 0.0714285714286 | 0.685656590717 | 0.700486016677 |
| market_season_cap158_expanded_depth2 | 2026-09-17 | la_liga | True | 0 | 80 | 0.1265651112 | 11 | 0.0526315789474 | 0.556574024943 | 0.557417115857 |
| market_season_cap158_expanded_depth2 | 2026-09-17 | la_liga | True | 1 | 20 | 0.30354597402 | 7 | 0.0666666666667 | 0.674734 | 0.680876677223 |
| market_season_cap158_expanded_depth2 | 2026-09-18 | la_liga | True | 0 | 80 | 0.148730153807 | 14 | 0.0454545454545 | 0.535103047543 | 0.536108532027 |
| market_season_cap158_expanded_depth2 | 2026-09-18 | la_liga | True | 1 | 20 | 0.433162835252 | 10 | 0.0555555555556 | 0.666469632356 | 0.676893523569 |
| market_season_cap158_expanded_depth2 | 2026-09-19 | bundesliga | True | 0 | 80 | 0.171409908958 | 0 | 0.125 | 0.57414487142 | 0.577817541031 |
| market_season_cap158_expanded_depth2 | 2026-09-19 | bundesliga | True | 1 | 80 | 0.00912696935146 | 0 | 0.125 | 0.634856527344 | 0.63486694004 |
| market_season_cap158_expanded_depth2 | 2026-09-19 | la_liga | True | 0 | 80 | 0.368008132558 | 18 | 0.0384615384615 | 0.567693335572 | 0.572902181174 |
| market_season_cap158_expanded_depth2 | 2026-09-19 | la_liga | True | 1 | 20 | 0.345648628032 | 12 | 0.05 | 0.610476266586 | 0.616449915289 |
| market_season_cap158_expanded_depth2 | 2026-09-19 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.675061312197 | 0.675061312197 |
| market_season_cap158_expanded_depth2 | 2026-09-19 | ligue_1 | True | 1 | 5 | 0.00554651001031 | 0 | 0.125 | 0.465431440734 | 0.465435286206 |
| market_season_cap158_expanded_depth2 | 2026-09-19 | premier_league | True | 0 | 80 | 0.0861349081953 | 0 | 0.125 | 0.610312586018 | 0.611239988819 |
| market_season_cap158_expanded_depth2 | 2026-09-19 | premier_league | True | 1 | 40 | 0.0604324877856 | 0 | 0.125 | 0.465161603496 | 0.465618114193 |
| market_season_cap158_expanded_depth2 | 2026-09-19 | serie_a | True | 0 | 5 | 0.00900259792004 | 0 | 0.125 | 0.75312294084 | 0.753133071686 |
| market_season_cap158_expanded_depth2 | 2026-09-19 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.618065071758 | 0.618065071758 |
| market_season_cap158_expanded_depth2 | 2026-09-20 | bundesliga | True | 0 | 80 | 0.143253540035 | 0 | 0.125 | 0.553680132679 | 0.556245329771 |
| market_season_cap158_expanded_depth2 | 2026-09-20 | bundesliga | True | 1 | 80 | 0.0427012999796 | 0 | 0.125 | 0.660716446946 | 0.660944372074 |
| market_season_cap158_expanded_depth2 | 2026-09-20 | la_liga | True | 0 | 80 | 0.488686175676 | 20 | 0.0357142857143 | 0.565485640492 | 0.574014718288 |
| market_season_cap158_expanded_depth2 | 2026-09-20 | la_liga | True | 1 | 20 | 0.383106926753 | 13 | 0.047619047619 | 0.601670808426 | 0.608659899727 |
| market_season_cap158_expanded_depth2 | 2026-09-20 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.684601016264 | 0.684601016264 |
| market_season_cap158_expanded_depth2 | 2026-09-20 | ligue_1 | True | 1 | 20 | 0.0197437087084 | 0 | 0.125 | 0.475986732901 | 0.476035459655 |
| market_season_cap158_expanded_depth2 | 2026-09-20 | premier_league | True | 0 | 80 | 0.124178945361 | 0 | 0.125 | 0.615876123251 | 0.61780367456 |
| market_season_cap158_expanded_depth2 | 2026-09-20 | premier_league | True | 1 | 40 | 0.0604324877856 | 0 | 0.125 | 0.465161603496 | 0.465618114193 |
| market_season_cap158_expanded_depth2 | 2026-09-20 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.691412388682 | 0.691412388682 |
| market_season_cap158_expanded_depth2 | 2026-09-20 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.586809642028 | 0.586809642028 |
| market_season_cap158_expanded_depth2 | 2026-09-21 | bundesliga | True | 0 | 80 | 0.080759582003 | 0 | 0.125 | 0.538435145726 | 0.539250409487 |
| market_season_cap158_expanded_depth2 | 2026-09-21 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.623006901668 | 0.623006901668 |
| market_season_cap158_expanded_depth2 | 2026-09-21 | la_liga | True | 0 | 80 | 0.522408631353 | 21 | 0.0344827586207 | 0.545757795118 | 0.555168511605 |
| market_season_cap158_expanded_depth2 | 2026-09-21 | la_liga | True | 1 | 20 | 0.48911981715 | 14 | 0.0454545454545 | 0.617139386486 | 0.628013849919 |
| market_season_cap158_expanded_depth2 | 2026-09-21 | ligue_1 | True | 0 | 10 | 0.0157194914107 | 0 | 0.125 | 0.670852776112 | 0.670883663913 |
| market_season_cap158_expanded_depth2 | 2026-09-21 | ligue_1 | True | 1 | 20 | 0.0438737071636 | 0 | 0.125 | 0.551358652929 | 0.551599265702 |
| market_season_cap158_expanded_depth2 | 2026-09-21 | serie_a | True | 0 | 5 | 0.0520599301993 | 2 | 0.1 | 0.724208846112 | 0.724479869745 |
| market_season_cap158_expanded_depth2 | 2026-09-21 | serie_a | True | 1 | 0 | 0 | 1 | 0.111111111111 | 0.619885089776 | 0.619885089776 |
| market_season_cap158_expanded_depth2 | 2026-10-10 | bundesliga | True | 0 | 40 | 0.0788009447704 | 0 | 0.125 | 0.536603142776 | 0.537379341388 |
| market_season_cap158_expanded_depth2 | 2026-10-10 | bundesliga | True | 1 | 80 | 0.0540939538042 | 0 | 0.125 | 0.596415501942 | 0.596781271421 |
| market_season_cap158_expanded_depth2 | 2026-10-10 | la_liga | True | 0 | 80 | 0.459184611232 | 24 | 0.03125 | 0.516195794937 | 0.522784873286 |
| market_season_cap158_expanded_depth2 | 2026-10-10 | la_liga | True | 1 | 20 | 0.640772556935 | 17 | 0.04 | 0.614238978141 | 0.63066255693 |
| market_season_cap158_expanded_depth2 | 2026-10-10 | ligue_1 | True | 0 | 5 | 0.00955860910057 | 2 | 0.1 | 0.715211800824 | 0.715220937525 |
| market_season_cap158_expanded_depth2 | 2026-10-10 | ligue_1 | True | 1 | 40 | 0.204569734844 | 1 | 0.111111111111 | 0.555080235915 | 0.559730099961 |
| market_season_cap158_expanded_depth2 | 2026-10-10 | premier_league | True | 0 | 80 | 0.257490143482 | 0 | 0.125 | 0.612802455431 | 0.62109010218 |
| market_season_cap158_expanded_depth2 | 2026-10-10 | premier_league | True | 1 | 5 | 0.0161468091887 | 0 | 0.125 | 0.549837636395 | 0.549870226326 |
| market_season_cap158_expanded_depth2 | 2026-10-10 | serie_a | True | 0 | 5 | 0.0395633379079 | 5 | 0.0769230769231 | 0.690506798478 | 0.690627202917 |
| market_season_cap158_expanded_depth2 | 2026-10-10 | serie_a | True | 1 | 40 | 0.183596328659 | 3 | 0.0909090909091 | 0.72145255752 | 0.724516885874 |
| market_season_cap158_expanded_depth2 | 2026-10-11 | bundesliga | True | 0 | 40 | 0.0799739011455 | 0 | 0.125 | 0.536075051006 | 0.536874529114 |
| market_season_cap158_expanded_depth2 | 2026-10-11 | bundesliga | True | 1 | 80 | 0.101628001247 | 0 | 0.125 | 0.626715605892 | 0.628006637222 |
| market_season_cap158_expanded_depth2 | 2026-10-11 | la_liga | True | 0 | 80 | 0.42697630346 | 27 | 0.0285714285714 | 0.494945231626 | 0.500154053446 |
| market_season_cap158_expanded_depth2 | 2026-10-11 | la_liga | True | 1 | 20 | 0.764186544142 | 20 | 0.0357142857143 | 0.553303129122 | 0.574159596059 |
| market_season_cap158_expanded_depth2 | 2026-10-11 | ligue_1 | True | 0 | 5 | 0.0517715740367 | 8 | 0.0625 | 0.796978687134 | 0.797146205626 |
| market_season_cap158_expanded_depth2 | 2026-10-11 | ligue_1 | True | 1 | 80 | 0.248083176183 | 3 | 0.0909090909091 | 0.534458761329 | 0.540053785175 |
| market_season_cap158_expanded_depth2 | 2026-10-11 | premier_league | True | 0 | 80 | 0.41825661781 | 5 | 0.0769230769231 | 0.79427139486 | 0.807728210117 |
| market_season_cap158_expanded_depth2 | 2026-10-11 | premier_league | True | 1 | 80 | 0.513392487559 | 2 | 0.1 | 0.612377178146 | 0.638734362774 |
| market_season_cap158_expanded_depth2 | 2026-10-11 | serie_a | True | 0 | 5 | 0.0421214471541 | 7 | 0.0666666666667 | 0.642748085189 | 0.642866366276 |
| market_season_cap158_expanded_depth2 | 2026-10-11 | serie_a | True | 1 | 80 | 0.184804372907 | 5 | 0.0769230769231 | 0.773961267956 | 0.77658839536 |
| market_season_cap158_expanded_depth2 | 2026-10-12 | la_liga | True | 0 | 80 | 0.427299788224 | 29 | 0.027027027027 | 0.479730988722 | 0.484665721398 |
| market_season_cap158_expanded_depth2 | 2026-10-12 | la_liga | True | 1 | 20 | 0.676642283582 | 22 | 0.0333333333333 | 0.549921687315 | 0.56518317998 |
| market_season_cap158_expanded_depth2 | 2026-10-12 | ligue_1 | True | 0 | 5 | 0.034483381511 | 9 | 0.0588235294118 | 0.77669609074 | 0.776766038011 |
| market_season_cap158_expanded_depth2 | 2026-10-12 | ligue_1 | True | 1 | 80 | 0.318205760657 | 4 | 0.0833333333333 | 0.478490981863 | 0.486928890706 |
| market_season_cap158_expanded_depth2 | 2026-10-12 | serie_a | True | 0 | 5 | 0.0520029926902 | 10 | 0.0555555555556 | 0.547315267073 | 0.547465506587 |
| market_season_cap158_expanded_depth2 | 2026-10-12 | serie_a | True | 1 | 80 | 0.24605364847 | 8 | 0.0625 | 0.618450055035 | 0.622233954906 |
| market_season_cap158_expanded_depth2 | 2026-10-13 | la_liga | True | 0 | 80 | 0.180123555132 | 32 | 0.025 | 0.54093761738 | 0.541748729758 |
| market_season_cap158_expanded_depth2 | 2026-10-13 | la_liga | True | 1 | 20 | 0.555360593144 | 23 | 0.0322580645161 | 0.598245191865 | 0.608194397943 |
| market_season_cap158_expanded_depth2 | 2026-10-13 | premier_league | True | 0 | 80 | 0.0949826947002 | 9 | 0.0588235294118 | 0.77665063578 | 0.777181324739 |
| market_season_cap158_expanded_depth2 | 2026-10-13 | premier_league | True | 1 | 80 | 0.617351001511 | 5 | 0.0769230769231 | 0.531965758589 | 0.56128285544 |
| market_season_cap158_expanded_depth2 | 2026-10-13 | serie_a | True | 0 | 5 | 0.0738033672925 | 13 | 0.047619047619 | 0.539602874386 | 0.53986225234 |
| market_season_cap158_expanded_depth2 | 2026-10-13 | serie_a | True | 1 | 80 | 0.670093537044 | 10 | 0.0555555555556 | 0.584895649124 | 0.609841501813 |
| market_season_cap158_expanded_depth2 | 2026-10-17 | bundesliga | True | 0 | 40 | 0.0489547504923 | 0 | 0.125 | 0.569379357178 | 0.569678928128 |
| market_season_cap158_expanded_depth2 | 2026-10-17 | bundesliga | True | 1 | 80 | 0.0743120647776 | 0 | 0.125 | 0.61404077233 | 0.614731057701 |
| market_season_cap158_expanded_depth2 | 2026-10-17 | la_liga | True | 0 | 80 | 0.180612865501 | 36 | 0.0227272727273 | 0.517267530924 | 0.51800891745 |
| market_season_cap158_expanded_depth2 | 2026-10-17 | la_liga | True | 1 | 80 | 0.355173723254 | 27 | 0.0285714285714 | 0.590214836669 | 0.593819075917 |
| market_season_cap158_expanded_depth2 | 2026-10-17 | ligue_1 | True | 0 | 5 | 0.0329178357619 | 11 | 0.0526315789474 | 0.719265876015 | 0.719322906747 |
| market_season_cap158_expanded_depth2 | 2026-10-17 | ligue_1 | True | 1 | 80 | 0.236401000222 | 6 | 0.0714285714286 | 0.477804748956 | 0.481796565592 |
| market_season_cap158_expanded_depth2 | 2026-10-17 | premier_league | True | 0 | 80 | 0.107452635674 | 10 | 0.0555555555556 | 0.757652744014 | 0.758294192287 |
| market_season_cap158_expanded_depth2 | 2026-10-17 | premier_league | True | 1 | 80 | 0.529168445115 | 6 | 0.0714285714286 | 0.555557425906 | 0.575558800428 |
| market_season_cap158_expanded_depth2 | 2026-10-17 | serie_a | True | 0 | 5 | 0.0625669509443 | 18 | 0.0384615384615 | 0.569720753996 | 0.569871316432 |
| market_season_cap158_expanded_depth2 | 2026-10-17 | serie_a | True | 1 | 80 | 0.536624752862 | 13 | 0.047619047619 | 0.654686739557 | 0.668399412194 |
| market_season_cap158_expanded_depth2 | 2026-10-18 | bundesliga | True | 0 | 10 | 0.0279957673 | 5 | 0.0769230769231 | 0.53100458735 | 0.53106487681 |
| market_season_cap158_expanded_depth2 | 2026-10-18 | bundesliga | True | 1 | 80 | 0.41212584811 | 4 | 0.0833333333333 | 0.521999157087 | 0.53615313331 |
| market_season_cap158_expanded_depth2 | 2026-10-18 | la_liga | True | 0 | 80 | 0.197451603173 | 39 | 0.0212765957447 | 0.527748564369 | 0.528578077892 |
| market_season_cap158_expanded_depth2 | 2026-10-18 | la_liga | True | 1 | 80 | 0.179179516593 | 29 | 0.027027027027 | 0.587709587188 | 0.588577297976 |
| market_season_cap158_expanded_depth2 | 2026-10-18 | ligue_1 | True | 0 | 0 | 0 | 17 | 0.04 | 0.623742112042 | 0.623742112042 |
| market_season_cap158_expanded_depth2 | 2026-10-18 | ligue_1 | True | 1 | 40 | 0.370882099205 | 12 | 0.05 | 0.524260343983 | 0.531138020558 |
| market_season_cap158_expanded_depth2 | 2026-10-18 | premier_league | True | 0 | 40 | 0.0715140803592 | 15 | 0.0434782608696 | 0.662401933111 | 0.662624292402 |
| market_season_cap158_expanded_depth2 | 2026-10-18 | premier_league | True | 1 | 80 | 0.128059065875 | 11 | 0.0526315789474 | 0.662046904726 | 0.662910016534 |
| market_season_cap158_expanded_depth2 | 2026-10-18 | serie_a | True | 0 | 5 | 0.0664718576011 | 20 | 0.0357142857143 | 0.544919991874 | 0.545077795726 |
| market_season_cap158_expanded_depth2 | 2026-10-18 | serie_a | True | 1 | 80 | 0.471273608089 | 15 | 0.0434782608696 | 0.616813417231 | 0.626469887391 |
| market_season_cap158_expanded_depth2 | 2026-10-19 | la_liga | True | 0 | 20 | 0.25307326135 | 40 | 0.0208333333333 | 0.51857032351 | 0.519904616752 |
| market_season_cap158_expanded_depth2 | 2026-10-19 | la_liga | True | 1 | 80 | 0.181744039858 | 30 | 0.0263157894737 | 0.579742177403 | 0.580611411509 |
| market_season_cap158_expanded_depth2 | 2026-10-19 | ligue_1 | True | 0 | 0 | 0 | 18 | 0.0384615384615 | 0.614475310987 | 0.614475310987 |
| market_season_cap158_expanded_depth2 | 2026-10-19 | ligue_1 | True | 1 | 20 | 0.307293199822 | 13 | 0.047619047619 | 0.504157176806 | 0.508653801123 |
| market_season_cap158_expanded_depth2 | 2026-10-19 | serie_a | True | 0 | 5 | 0.0754222676546 | 21 | 0.0344827586207 | 0.51445814154 | 0.514654297349 |
| market_season_cap158_expanded_depth2 | 2026-10-19 | serie_a | True | 1 | 80 | 0.39616912933 | 16 | 0.0416666666667 | 0.637491618209 | 0.644031200669 |
| market_season_cap158_expanded_depth2 | 2026-10-20 | la_liga | True | 0 | 80 | 0.177919861553 | 42 | 0.02 | 0.524365381864 | 0.524998491407 |
| market_season_cap158_expanded_depth2 | 2026-10-20 | la_liga | True | 1 | 80 | 0.128815740875 | 31 | 0.025641025641 | 0.50138038929 | 0.501805863524 |
| market_season_cap158_expanded_depth2 | 2026-10-20 | premier_league | True | 0 | 80 | 0.114039374351 | 20 | 0.0357142857143 | 0.67809171144 | 0.678556174972 |
| market_season_cap158_expanded_depth2 | 2026-10-20 | premier_league | True | 1 | 80 | 0.432615846197 | 14 | 0.0454545454545 | 0.655985545627 | 0.664492657917 |
| market_season_cap158_expanded_depth2 | 2026-10-20 | serie_a | True | 0 | 10 | 0.227448515205 | 26 | 0.0294117647059 | 0.49087404852 | 0.492395602258 |
| market_season_cap158_expanded_depth2 | 2026-10-20 | serie_a | True | 1 | 80 | 0.458358452736 | 20 | 0.0357142857143 | 0.56733272822 | 0.574836030763 |
| market_season_cap158_expanded_depth2 | 2026-10-22 | la_liga | True | 0 | 80 | 0.139932490566 | 41 | 0.0204081632653 | 0.559541901951 | 0.559941516276 |
| market_season_cap158_expanded_depth2 | 2026-10-22 | la_liga | True | 1 | 80 | 0.0829288215778 | 29 | 0.027027027027 | 0.465531760606 | 0.465717630591 |
| market_season_cap158_expanded_depth2 | 2026-10-24 | bundesliga | True | 0 | 10 | 0.164907930695 | 8 | 0.0625 | 0.537444387114 | 0.539144051214 |
| market_season_cap158_expanded_depth2 | 2026-10-24 | bundesliga | True | 1 | 80 | 0.423481867373 | 6 | 0.0714285714286 | 0.528271226777 | 0.541081004776 |
| market_season_cap158_expanded_depth2 | 2026-10-24 | la_liga | True | 0 | 80 | 0.236016764226 | 39 | 0.0212765957447 | 0.542533642425 | 0.543718832063 |
| market_season_cap158_expanded_depth2 | 2026-10-24 | la_liga | True | 1 | 0 | 0 | 28 | 0.0277777777778 | 0.464467752673 | 0.464467752673 |
| market_season_cap158_expanded_depth2 | 2026-10-24 | ligue_1 | True | 0 | 0 | 0 | 20 | 0.0357142857143 | 0.564648667019 | 0.564648667019 |
| market_season_cap158_expanded_depth2 | 2026-10-24 | ligue_1 | True | 1 | 40 | 0.46632117608 | 15 | 0.0434782608696 | 0.484471539256 | 0.493926123572 |
| market_season_cap158_expanded_depth2 | 2026-10-24 | premier_league | True | 0 | 40 | 0.0498519549687 | 25 | 0.030303030303 | 0.65293440657 | 0.653009716189 |
| market_season_cap158_expanded_depth2 | 2026-10-24 | premier_league | True | 1 | 80 | 0.50316531936 | 18 | 0.0384615384615 | 0.606770593132 | 0.616508106156 |
| market_season_cap158_expanded_depth2 | 2026-10-24 | serie_a | True | 0 | 10 | 0.106547104416 | 28 | 0.0277777777778 | 0.549858784105 | 0.550174125368 |
| market_season_cap158_expanded_depth2 | 2026-10-24 | serie_a | True | 1 | 80 | 0.45434122174 | 20 | 0.0357142857143 | 0.565618967626 | 0.572991322832 |
| market_season_cap158_expanded_depth2 | 2026-10-25 | bundesliga | True | 0 | 10 | 0.0930900129298 | 9 | 0.0588235294118 | 0.517461851789 | 0.517971601819 |
| market_season_cap158_expanded_depth2 | 2026-10-25 | bundesliga | True | 1 | 80 | 0.573499923615 | 7 | 0.0666666666667 | 0.539559303387 | 0.561486114212 |
| market_season_cap158_expanded_depth2 | 2026-10-25 | la_liga | True | 0 | 80 | 0.528925414853 | 40 | 0.0208333333333 | 0.553958513595 | 0.559786890563 |
| market_season_cap158_expanded_depth2 | 2026-10-25 | la_liga | True | 1 | 80 | 0.267699818043 | 28 | 0.0277777777778 | 0.452040920265 | 0.454031564503 |
| market_season_cap158_expanded_depth2 | 2026-10-25 | ligue_1 | True | 0 | 0 | 0 | 26 | 0.0294117647059 | 0.536590515656 | 0.536590515656 |
| market_season_cap158_expanded_depth2 | 2026-10-25 | ligue_1 | True | 1 | 40 | 0.629209593483 | 20 | 0.0357142857143 | 0.457703680258 | 0.471843134277 |
| market_season_cap158_expanded_depth2 | 2026-10-25 | premier_league | True | 0 | 40 | 0.0705583855035 | 29 | 0.027027027027 | 0.667520273843 | 0.667654827513 |
| market_season_cap158_expanded_depth2 | 2026-10-25 | premier_league | True | 1 | 80 | 0.363367481201 | 20 | 0.0357142857143 | 0.620681107462 | 0.625396676262 |
| market_season_cap158_expanded_depth2 | 2026-10-25 | serie_a | True | 0 | 10 | 0.186681568265 | 30 | 0.0263157894737 | 0.532793825633 | 0.533710931105 |
| market_season_cap158_expanded_depth2 | 2026-10-25 | serie_a | True | 1 | 80 | 0.395963875611 | 22 | 0.0333333333333 | 0.564299372532 | 0.569525618892 |
| market_season_cap158_expanded_depth2 | 2026-10-26 | bundesliga | True | 0 | 0 | 0 | 15 | 0.0434782608696 | 0.607757371873 | 0.607757371873 |
| market_season_cap158_expanded_depth2 | 2026-10-26 | bundesliga | True | 1 | 80 | 0.524516402013 | 11 | 0.0526315789474 | 0.622803888551 | 0.637283754656 |
| market_season_cap158_expanded_depth2 | 2026-10-26 | la_liga | True | 0 | 80 | 0.527113746876 | 41 | 0.0204081632653 | 0.566479941793 | 0.572150327551 |
| market_season_cap158_expanded_depth2 | 2026-10-26 | la_liga | True | 1 | 80 | 0.202695710774 | 28 | 0.0277777777778 | 0.425264811893 | 0.426406077203 |
| market_season_cap158_expanded_depth2 | 2026-10-26 | ligue_1 | True | 0 | 0 | 0 | 27 | 0.0285714285714 | 0.520428598618 | 0.520428598618 |
| market_season_cap158_expanded_depth2 | 2026-10-26 | ligue_1 | True | 1 | 20 | 0.579361735884 | 21 | 0.0344827586207 | 0.464853795049 | 0.476428278532 |
| market_season_cap158_expanded_depth2 | 2026-10-26 | premier_league | True | 0 | 0 | 0 | 30 | 0.0263157894737 | 0.658663375013 | 0.658663375013 |
| market_season_cap158_expanded_depth2 | 2026-10-26 | premier_league | True | 1 | 80 | 0.361668224859 | 21 | 0.0344827586207 | 0.640173566715 | 0.644684046194 |
| market_season_cap158_expanded_depth2 | 2026-10-26 | serie_a | True | 0 | 10 | 0.236521129074 | 32 | 0.025 | 0.519462176899 | 0.520860733012 |
| market_season_cap158_expanded_depth2 | 2026-10-26 | serie_a | True | 1 | 80 | 0.683329737708 | 24 | 0.03125 | 0.56092288273 | 0.575514743056 |
| market_season_cap158_expanded_depth2 | 2026-10-27 | la_liga | True | 0 | 80 | 0.40367475407 | 39 | 0.0212765957447 | 0.538259002337 | 0.541726093976 |
| market_season_cap158_expanded_depth2 | 2026-10-27 | la_liga | True | 1 | 80 | 0.345595467186 | 28 | 0.0277777777778 | 0.435636051844 | 0.438953724814 |
| market_season_cap158_expanded_depth2 | 2026-10-28 | serie_a | True | 0 | 10 | 0.272590721576 | 36 | 0.0227272727273 | 0.491804551593 | 0.493493317536 |
| market_season_cap158_expanded_depth2 | 2026-10-28 | serie_a | True | 1 | 80 | 0.614556896168 | 28 | 0.0277777777778 | 0.558661747656 | 0.569152863729 |
| market_season_cap158_expanded_depth2 | 2026-10-29 | serie_a | True | 0 | 10 | 0.323267845384 | 38 | 0.0217391304348 | 0.48165837893 | 0.48393016371 |
| market_season_cap158_expanded_depth2 | 2026-10-29 | serie_a | True | 1 | 80 | 0.425490989294 | 30 | 0.0263157894737 | 0.597185171748 | 0.601949450221 |
| market_season_cap158_expanded_depth2 | 2026-10-30 | serie_a | True | 0 | 10 | 0.263851183112 | 40 | 0.0208333333333 | 0.484545724002 | 0.485996087478 |
| market_season_cap158_expanded_depth2 | 2026-10-30 | serie_a | True | 1 | 80 | 0.434889985242 | 32 | 0.025 | 0.592783651632 | 0.597511884114 |

| 模型 | 北京日 | 联赛 | 学习 | O | C | 旧季每行权重 | 旧季总权重 | 封顶激活 |
|---|---|---|---|---:|---:|---:|---:|---|
| market_season_cap158_compact_depth1 | 2026-09-04 | la_liga | True | 239 | 0 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth1 | 2026-09-05 | la_liga | True | 239 | 1 | 0.108786610879 | 26 | True |
| market_season_cap158_compact_depth1 | 2026-09-06 | la_liga | True | 239 | 3 | 0.117154811715 | 28 | True |
| market_season_cap158_compact_depth1 | 2026-09-07 | la_liga | True | 239 | 6 | 0.129707112971 | 31 | True |
| market_season_cap158_compact_depth1 | 2026-09-08 | la_liga | True | 239 | 9 | 0.142259414226 | 34 | True |
| market_season_cap158_compact_depth1 | 2026-09-12 | la_liga | True | 239 | 11 | 0.150627615063 | 36 | True |
| market_season_cap158_compact_depth1 | 2026-09-12 | ligue_1 | True | 208 | 0 | 0.25 | 52 | False |
| market_season_cap158_compact_depth1 | 2026-09-12 | premier_league | True | 281 | 0 | 0.25 | 70.25 | False |
| market_season_cap158_compact_depth1 | 2026-09-12 | serie_a | True | 250 | 0 | 0.25 | 62.5 | False |
| market_season_cap158_compact_depth1 | 2026-09-13 | la_liga | True | 239 | 14 | 0.163179916318 | 39 | True |
| market_season_cap158_compact_depth1 | 2026-09-13 | ligue_1 | True | 208 | 2 | 0.129807692308 | 27 | True |
| market_season_cap158_compact_depth1 | 2026-09-13 | premier_league | True | 281 | 5 | 0.106761565836 | 30 | True |
| market_season_cap158_compact_depth1 | 2026-09-13 | serie_a | True | 250 | 2 | 0.108 | 27 | True |
| market_season_cap158_compact_depth1 | 2026-09-14 | la_liga | True | 239 | 18 | 0.179916317992 | 43 | True |
| market_season_cap158_compact_depth1 | 2026-09-14 | ligue_1 | True | 208 | 8 | 0.158653846154 | 33 | True |
| market_season_cap158_compact_depth1 | 2026-09-14 | serie_a | True | 250 | 5 | 0.12 | 30 | True |
| market_season_cap158_compact_depth1 | 2026-09-15 | la_liga | True | 239 | 20 | 0.188284518828 | 45 | True |
| market_season_cap158_compact_depth1 | 2026-09-15 | premier_league | True | 281 | 9 | 0.120996441281 | 34 | True |
| market_season_cap158_compact_depth1 | 2026-09-15 | serie_a | True | 250 | 7 | 0.128 | 32 | True |
| market_season_cap158_compact_depth1 | 2026-09-16 | la_liga | True | 239 | 21 | 0.192468619247 | 46 | True |
| market_season_cap158_compact_depth1 | 2026-09-17 | la_liga | True | 239 | 24 | 0.205020920502 | 49 | True |
| market_season_cap158_compact_depth1 | 2026-09-18 | la_liga | True | 239 | 27 | 0.217573221757 | 52 | True |
| market_season_cap158_compact_depth1 | 2026-09-19 | bundesliga | True | 197 | 0 | 0.25 | 49.25 | False |
| market_season_cap158_compact_depth1 | 2026-09-19 | la_liga | True | 239 | 29 | 0.225941422594 | 54 | True |
| market_season_cap158_compact_depth1 | 2026-09-19 | ligue_1 | True | 208 | 9 | 0.163461538462 | 34 | True |
| market_season_cap158_compact_depth1 | 2026-09-19 | premier_league | True | 281 | 10 | 0.124555160142 | 35 | True |
| market_season_cap158_compact_depth1 | 2026-09-19 | serie_a | True | 250 | 10 | 0.14 | 35 | True |
| market_season_cap158_compact_depth1 | 2026-09-20 | bundesliga | True | 197 | 5 | 0.152284263959 | 30 | True |
| market_season_cap158_compact_depth1 | 2026-09-20 | la_liga | True | 239 | 32 | 0.238493723849 | 57 | True |
| market_season_cap158_compact_depth1 | 2026-09-20 | ligue_1 | True | 208 | 11 | 0.173076923077 | 36 | True |
| market_season_cap158_compact_depth1 | 2026-09-20 | premier_league | True | 281 | 15 | 0.142348754448 | 40 | True |
| market_season_cap158_compact_depth1 | 2026-09-20 | serie_a | True | 250 | 13 | 0.152 | 38 | True |
| market_season_cap158_compact_depth1 | 2026-09-21 | bundesliga | True | 197 | 8 | 0.167512690355 | 33 | True |
| market_season_cap158_compact_depth1 | 2026-09-21 | la_liga | True | 239 | 36 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth1 | 2026-09-21 | ligue_1 | True | 208 | 17 | 0.201923076923 | 42 | True |
| market_season_cap158_compact_depth1 | 2026-09-21 | serie_a | True | 250 | 18 | 0.172 | 43 | True |
| market_season_cap158_compact_depth1 | 2026-10-10 | bundesliga | True | 197 | 9 | 0.172588832487 | 34 | True |
| market_season_cap158_compact_depth1 | 2026-10-10 | la_liga | True | 239 | 39 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth1 | 2026-10-10 | ligue_1 | True | 208 | 18 | 0.206730769231 | 43 | True |
| market_season_cap158_compact_depth1 | 2026-10-10 | premier_league | True | 281 | 20 | 0.160142348754 | 45 | True |
| market_season_cap158_compact_depth1 | 2026-10-10 | serie_a | True | 250 | 20 | 0.18 | 45 | True |
| market_season_cap158_compact_depth1 | 2026-10-11 | bundesliga | True | 197 | 15 | 0.203045685279 | 40 | True |
| market_season_cap158_compact_depth1 | 2026-10-11 | la_liga | True | 239 | 41 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth1 | 2026-10-11 | ligue_1 | True | 208 | 20 | 0.216346153846 | 45 | True |
| market_season_cap158_compact_depth1 | 2026-10-11 | premier_league | True | 281 | 25 | 0.17793594306 | 50 | True |
| market_season_cap158_compact_depth1 | 2026-10-11 | serie_a | True | 250 | 21 | 0.184 | 46 | True |
| market_season_cap158_compact_depth1 | 2026-10-12 | la_liga | True | 239 | 45 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth1 | 2026-10-12 | ligue_1 | True | 208 | 26 | 0.245192307692 | 51 | True |
| market_season_cap158_compact_depth1 | 2026-10-12 | serie_a | True | 250 | 26 | 0.204 | 51 | True |
| market_season_cap158_compact_depth1 | 2026-10-13 | la_liga | True | 239 | 47 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth1 | 2026-10-13 | premier_league | True | 281 | 29 | 0.192170818505 | 54 | True |
| market_season_cap158_compact_depth1 | 2026-10-13 | serie_a | True | 250 | 28 | 0.212 | 53 | True |
| market_season_cap158_compact_depth1 | 2026-10-17 | bundesliga | True | 197 | 18 | 0.218274111675 | 43 | True |
| market_season_cap158_compact_depth1 | 2026-10-17 | la_liga | True | 239 | 48 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth1 | 2026-10-17 | ligue_1 | True | 208 | 27 | 0.25 | 52 | False |
| market_season_cap158_compact_depth1 | 2026-10-17 | premier_league | True | 281 | 30 | 0.195729537367 | 55 | True |
| market_season_cap158_compact_depth1 | 2026-10-17 | serie_a | True | 250 | 30 | 0.22 | 55 | True |
| market_season_cap158_compact_depth1 | 2026-10-18 | bundesliga | True | 197 | 24 | 0.248730964467 | 49 | True |
| market_season_cap158_compact_depth1 | 2026-10-18 | la_liga | True | 239 | 51 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth1 | 2026-10-18 | ligue_1 | True | 208 | 29 | 0.25 | 52 | False |
| market_season_cap158_compact_depth1 | 2026-10-18 | premier_league | True | 281 | 34 | 0.209964412811 | 59 | True |
| market_season_cap158_compact_depth1 | 2026-10-18 | serie_a | True | 250 | 32 | 0.228 | 57 | True |
| market_season_cap158_compact_depth1 | 2026-10-19 | la_liga | True | 239 | 55 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth1 | 2026-10-19 | ligue_1 | True | 208 | 35 | 0.25 | 52 | False |
| market_season_cap158_compact_depth1 | 2026-10-19 | serie_a | True | 250 | 36 | 0.244 | 61 | True |
| market_season_cap158_compact_depth1 | 2026-10-20 | la_liga | True | 239 | 57 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth1 | 2026-10-20 | premier_league | True | 281 | 39 | 0.227758007117 | 64 | True |
| market_season_cap158_compact_depth1 | 2026-10-20 | serie_a | True | 250 | 38 | 0.25 | 62.5 | False |
| market_season_cap158_compact_depth1 | 2026-10-22 | la_liga | True | 239 | 58 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth1 | 2026-10-24 | bundesliga | True | 197 | 27 | 0.25 | 49.25 | False |
| market_season_cap158_compact_depth1 | 2026-10-24 | la_liga | True | 239 | 59 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth1 | 2026-10-24 | ligue_1 | True | 208 | 36 | 0.25 | 52 | False |
| market_season_cap158_compact_depth1 | 2026-10-24 | premier_league | True | 281 | 40 | 0.231316725979 | 65 | True |
| market_season_cap158_compact_depth1 | 2026-10-24 | serie_a | True | 250 | 40 | 0.25 | 62.5 | False |
| market_season_cap158_compact_depth1 | 2026-10-25 | bundesliga | True | 197 | 33 | 0.25 | 49.25 | False |
| market_season_cap158_compact_depth1 | 2026-10-25 | la_liga | True | 239 | 62 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth1 | 2026-10-25 | ligue_1 | True | 208 | 37 | 0.25 | 52 | False |
| market_season_cap158_compact_depth1 | 2026-10-25 | premier_league | True | 281 | 44 | 0.245551601423 | 69 | True |
| market_season_cap158_compact_depth1 | 2026-10-25 | serie_a | True | 250 | 43 | 0.25 | 62.5 | False |
| market_season_cap158_compact_depth1 | 2026-10-26 | bundesliga | True | 197 | 35 | 0.25 | 49.25 | False |
| market_season_cap158_compact_depth1 | 2026-10-26 | la_liga | True | 239 | 66 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth1 | 2026-10-26 | ligue_1 | True | 208 | 39 | 0.25 | 52 | False |
| market_season_cap158_compact_depth1 | 2026-10-26 | premier_league | True | 281 | 49 | 0.25 | 70.25 | False |
| market_season_cap158_compact_depth1 | 2026-10-26 | serie_a | True | 250 | 48 | 0.25 | 62.5 | False |
| market_season_cap158_compact_depth1 | 2026-10-27 | la_liga | True | 239 | 68 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth1 | 2026-10-28 | serie_a | True | 250 | 50 | 0.25 | 62.5 | False |
| market_season_cap158_compact_depth1 | 2026-10-29 | serie_a | True | 250 | 53 | 0.25 | 62.5 | False |
| market_season_cap158_compact_depth1 | 2026-10-30 | serie_a | True | 250 | 58 | 0.25 | 62.5 | False |
| market_season_cap158_compact_depth2 | 2026-09-04 | la_liga | True | 239 | 0 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth2 | 2026-09-05 | la_liga | True | 239 | 1 | 0.108786610879 | 26 | True |
| market_season_cap158_compact_depth2 | 2026-09-06 | la_liga | True | 239 | 3 | 0.117154811715 | 28 | True |
| market_season_cap158_compact_depth2 | 2026-09-07 | la_liga | True | 239 | 6 | 0.129707112971 | 31 | True |
| market_season_cap158_compact_depth2 | 2026-09-08 | la_liga | True | 239 | 9 | 0.142259414226 | 34 | True |
| market_season_cap158_compact_depth2 | 2026-09-12 | la_liga | True | 239 | 11 | 0.150627615063 | 36 | True |
| market_season_cap158_compact_depth2 | 2026-09-12 | ligue_1 | True | 208 | 0 | 0.25 | 52 | False |
| market_season_cap158_compact_depth2 | 2026-09-12 | premier_league | True | 281 | 0 | 0.25 | 70.25 | False |
| market_season_cap158_compact_depth2 | 2026-09-12 | serie_a | True | 250 | 0 | 0.25 | 62.5 | False |
| market_season_cap158_compact_depth2 | 2026-09-13 | la_liga | True | 239 | 14 | 0.163179916318 | 39 | True |
| market_season_cap158_compact_depth2 | 2026-09-13 | ligue_1 | True | 208 | 2 | 0.129807692308 | 27 | True |
| market_season_cap158_compact_depth2 | 2026-09-13 | premier_league | True | 281 | 5 | 0.106761565836 | 30 | True |
| market_season_cap158_compact_depth2 | 2026-09-13 | serie_a | True | 250 | 2 | 0.108 | 27 | True |
| market_season_cap158_compact_depth2 | 2026-09-14 | la_liga | True | 239 | 18 | 0.179916317992 | 43 | True |
| market_season_cap158_compact_depth2 | 2026-09-14 | ligue_1 | True | 208 | 8 | 0.158653846154 | 33 | True |
| market_season_cap158_compact_depth2 | 2026-09-14 | serie_a | True | 250 | 5 | 0.12 | 30 | True |
| market_season_cap158_compact_depth2 | 2026-09-15 | la_liga | True | 239 | 20 | 0.188284518828 | 45 | True |
| market_season_cap158_compact_depth2 | 2026-09-15 | premier_league | True | 281 | 9 | 0.120996441281 | 34 | True |
| market_season_cap158_compact_depth2 | 2026-09-15 | serie_a | True | 250 | 7 | 0.128 | 32 | True |
| market_season_cap158_compact_depth2 | 2026-09-16 | la_liga | True | 239 | 21 | 0.192468619247 | 46 | True |
| market_season_cap158_compact_depth2 | 2026-09-17 | la_liga | True | 239 | 24 | 0.205020920502 | 49 | True |
| market_season_cap158_compact_depth2 | 2026-09-18 | la_liga | True | 239 | 27 | 0.217573221757 | 52 | True |
| market_season_cap158_compact_depth2 | 2026-09-19 | bundesliga | True | 197 | 0 | 0.25 | 49.25 | False |
| market_season_cap158_compact_depth2 | 2026-09-19 | la_liga | True | 239 | 29 | 0.225941422594 | 54 | True |
| market_season_cap158_compact_depth2 | 2026-09-19 | ligue_1 | True | 208 | 9 | 0.163461538462 | 34 | True |
| market_season_cap158_compact_depth2 | 2026-09-19 | premier_league | True | 281 | 10 | 0.124555160142 | 35 | True |
| market_season_cap158_compact_depth2 | 2026-09-19 | serie_a | True | 250 | 10 | 0.14 | 35 | True |
| market_season_cap158_compact_depth2 | 2026-09-20 | bundesliga | True | 197 | 5 | 0.152284263959 | 30 | True |
| market_season_cap158_compact_depth2 | 2026-09-20 | la_liga | True | 239 | 32 | 0.238493723849 | 57 | True |
| market_season_cap158_compact_depth2 | 2026-09-20 | ligue_1 | True | 208 | 11 | 0.173076923077 | 36 | True |
| market_season_cap158_compact_depth2 | 2026-09-20 | premier_league | True | 281 | 15 | 0.142348754448 | 40 | True |
| market_season_cap158_compact_depth2 | 2026-09-20 | serie_a | True | 250 | 13 | 0.152 | 38 | True |
| market_season_cap158_compact_depth2 | 2026-09-21 | bundesliga | True | 197 | 8 | 0.167512690355 | 33 | True |
| market_season_cap158_compact_depth2 | 2026-09-21 | la_liga | True | 239 | 36 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth2 | 2026-09-21 | ligue_1 | True | 208 | 17 | 0.201923076923 | 42 | True |
| market_season_cap158_compact_depth2 | 2026-09-21 | serie_a | True | 250 | 18 | 0.172 | 43 | True |
| market_season_cap158_compact_depth2 | 2026-10-10 | bundesliga | True | 197 | 9 | 0.172588832487 | 34 | True |
| market_season_cap158_compact_depth2 | 2026-10-10 | la_liga | True | 239 | 39 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth2 | 2026-10-10 | ligue_1 | True | 208 | 18 | 0.206730769231 | 43 | True |
| market_season_cap158_compact_depth2 | 2026-10-10 | premier_league | True | 281 | 20 | 0.160142348754 | 45 | True |
| market_season_cap158_compact_depth2 | 2026-10-10 | serie_a | True | 250 | 20 | 0.18 | 45 | True |
| market_season_cap158_compact_depth2 | 2026-10-11 | bundesliga | True | 197 | 15 | 0.203045685279 | 40 | True |
| market_season_cap158_compact_depth2 | 2026-10-11 | la_liga | True | 239 | 41 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth2 | 2026-10-11 | ligue_1 | True | 208 | 20 | 0.216346153846 | 45 | True |
| market_season_cap158_compact_depth2 | 2026-10-11 | premier_league | True | 281 | 25 | 0.17793594306 | 50 | True |
| market_season_cap158_compact_depth2 | 2026-10-11 | serie_a | True | 250 | 21 | 0.184 | 46 | True |
| market_season_cap158_compact_depth2 | 2026-10-12 | la_liga | True | 239 | 45 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth2 | 2026-10-12 | ligue_1 | True | 208 | 26 | 0.245192307692 | 51 | True |
| market_season_cap158_compact_depth2 | 2026-10-12 | serie_a | True | 250 | 26 | 0.204 | 51 | True |
| market_season_cap158_compact_depth2 | 2026-10-13 | la_liga | True | 239 | 47 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth2 | 2026-10-13 | premier_league | True | 281 | 29 | 0.192170818505 | 54 | True |
| market_season_cap158_compact_depth2 | 2026-10-13 | serie_a | True | 250 | 28 | 0.212 | 53 | True |
| market_season_cap158_compact_depth2 | 2026-10-17 | bundesliga | True | 197 | 18 | 0.218274111675 | 43 | True |
| market_season_cap158_compact_depth2 | 2026-10-17 | la_liga | True | 239 | 48 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth2 | 2026-10-17 | ligue_1 | True | 208 | 27 | 0.25 | 52 | False |
| market_season_cap158_compact_depth2 | 2026-10-17 | premier_league | True | 281 | 30 | 0.195729537367 | 55 | True |
| market_season_cap158_compact_depth2 | 2026-10-17 | serie_a | True | 250 | 30 | 0.22 | 55 | True |
| market_season_cap158_compact_depth2 | 2026-10-18 | bundesliga | True | 197 | 24 | 0.248730964467 | 49 | True |
| market_season_cap158_compact_depth2 | 2026-10-18 | la_liga | True | 239 | 51 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth2 | 2026-10-18 | ligue_1 | True | 208 | 29 | 0.25 | 52 | False |
| market_season_cap158_compact_depth2 | 2026-10-18 | premier_league | True | 281 | 34 | 0.209964412811 | 59 | True |
| market_season_cap158_compact_depth2 | 2026-10-18 | serie_a | True | 250 | 32 | 0.228 | 57 | True |
| market_season_cap158_compact_depth2 | 2026-10-19 | la_liga | True | 239 | 55 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth2 | 2026-10-19 | ligue_1 | True | 208 | 35 | 0.25 | 52 | False |
| market_season_cap158_compact_depth2 | 2026-10-19 | serie_a | True | 250 | 36 | 0.244 | 61 | True |
| market_season_cap158_compact_depth2 | 2026-10-20 | la_liga | True | 239 | 57 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth2 | 2026-10-20 | premier_league | True | 281 | 39 | 0.227758007117 | 64 | True |
| market_season_cap158_compact_depth2 | 2026-10-20 | serie_a | True | 250 | 38 | 0.25 | 62.5 | False |
| market_season_cap158_compact_depth2 | 2026-10-22 | la_liga | True | 239 | 58 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth2 | 2026-10-24 | bundesliga | True | 197 | 27 | 0.25 | 49.25 | False |
| market_season_cap158_compact_depth2 | 2026-10-24 | la_liga | True | 239 | 59 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth2 | 2026-10-24 | ligue_1 | True | 208 | 36 | 0.25 | 52 | False |
| market_season_cap158_compact_depth2 | 2026-10-24 | premier_league | True | 281 | 40 | 0.231316725979 | 65 | True |
| market_season_cap158_compact_depth2 | 2026-10-24 | serie_a | True | 250 | 40 | 0.25 | 62.5 | False |
| market_season_cap158_compact_depth2 | 2026-10-25 | bundesliga | True | 197 | 33 | 0.25 | 49.25 | False |
| market_season_cap158_compact_depth2 | 2026-10-25 | la_liga | True | 239 | 62 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth2 | 2026-10-25 | ligue_1 | True | 208 | 37 | 0.25 | 52 | False |
| market_season_cap158_compact_depth2 | 2026-10-25 | premier_league | True | 281 | 44 | 0.245551601423 | 69 | True |
| market_season_cap158_compact_depth2 | 2026-10-25 | serie_a | True | 250 | 43 | 0.25 | 62.5 | False |
| market_season_cap158_compact_depth2 | 2026-10-26 | bundesliga | True | 197 | 35 | 0.25 | 49.25 | False |
| market_season_cap158_compact_depth2 | 2026-10-26 | la_liga | True | 239 | 66 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth2 | 2026-10-26 | ligue_1 | True | 208 | 39 | 0.25 | 52 | False |
| market_season_cap158_compact_depth2 | 2026-10-26 | premier_league | True | 281 | 49 | 0.25 | 70.25 | False |
| market_season_cap158_compact_depth2 | 2026-10-26 | serie_a | True | 250 | 48 | 0.25 | 62.5 | False |
| market_season_cap158_compact_depth2 | 2026-10-27 | la_liga | True | 239 | 68 | 0.25 | 59.75 | False |
| market_season_cap158_compact_depth2 | 2026-10-28 | serie_a | True | 250 | 50 | 0.25 | 62.5 | False |
| market_season_cap158_compact_depth2 | 2026-10-29 | serie_a | True | 250 | 53 | 0.25 | 62.5 | False |
| market_season_cap158_compact_depth2 | 2026-10-30 | serie_a | True | 250 | 58 | 0.25 | 62.5 | False |
| market_season_cap158_expanded_depth1 | 2026-09-04 | la_liga | True | 239 | 0 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth1 | 2026-09-05 | la_liga | True | 239 | 1 | 0.108786610879 | 26 | True |
| market_season_cap158_expanded_depth1 | 2026-09-06 | la_liga | True | 239 | 3 | 0.117154811715 | 28 | True |
| market_season_cap158_expanded_depth1 | 2026-09-07 | la_liga | True | 239 | 6 | 0.129707112971 | 31 | True |
| market_season_cap158_expanded_depth1 | 2026-09-08 | la_liga | True | 239 | 9 | 0.142259414226 | 34 | True |
| market_season_cap158_expanded_depth1 | 2026-09-12 | la_liga | True | 239 | 11 | 0.150627615063 | 36 | True |
| market_season_cap158_expanded_depth1 | 2026-09-12 | ligue_1 | True | 208 | 0 | 0.25 | 52 | False |
| market_season_cap158_expanded_depth1 | 2026-09-12 | premier_league | True | 281 | 0 | 0.25 | 70.25 | False |
| market_season_cap158_expanded_depth1 | 2026-09-12 | serie_a | True | 250 | 0 | 0.25 | 62.5 | False |
| market_season_cap158_expanded_depth1 | 2026-09-13 | la_liga | True | 239 | 14 | 0.163179916318 | 39 | True |
| market_season_cap158_expanded_depth1 | 2026-09-13 | ligue_1 | True | 208 | 2 | 0.129807692308 | 27 | True |
| market_season_cap158_expanded_depth1 | 2026-09-13 | premier_league | True | 281 | 5 | 0.106761565836 | 30 | True |
| market_season_cap158_expanded_depth1 | 2026-09-13 | serie_a | True | 250 | 2 | 0.108 | 27 | True |
| market_season_cap158_expanded_depth1 | 2026-09-14 | la_liga | True | 239 | 18 | 0.179916317992 | 43 | True |
| market_season_cap158_expanded_depth1 | 2026-09-14 | ligue_1 | True | 208 | 8 | 0.158653846154 | 33 | True |
| market_season_cap158_expanded_depth1 | 2026-09-14 | serie_a | True | 250 | 5 | 0.12 | 30 | True |
| market_season_cap158_expanded_depth1 | 2026-09-15 | la_liga | True | 239 | 20 | 0.188284518828 | 45 | True |
| market_season_cap158_expanded_depth1 | 2026-09-15 | premier_league | True | 281 | 9 | 0.120996441281 | 34 | True |
| market_season_cap158_expanded_depth1 | 2026-09-15 | serie_a | True | 250 | 7 | 0.128 | 32 | True |
| market_season_cap158_expanded_depth1 | 2026-09-16 | la_liga | True | 239 | 21 | 0.192468619247 | 46 | True |
| market_season_cap158_expanded_depth1 | 2026-09-17 | la_liga | True | 239 | 24 | 0.205020920502 | 49 | True |
| market_season_cap158_expanded_depth1 | 2026-09-18 | la_liga | True | 239 | 27 | 0.217573221757 | 52 | True |
| market_season_cap158_expanded_depth1 | 2026-09-19 | bundesliga | True | 197 | 0 | 0.25 | 49.25 | False |
| market_season_cap158_expanded_depth1 | 2026-09-19 | la_liga | True | 239 | 29 | 0.225941422594 | 54 | True |
| market_season_cap158_expanded_depth1 | 2026-09-19 | ligue_1 | True | 208 | 9 | 0.163461538462 | 34 | True |
| market_season_cap158_expanded_depth1 | 2026-09-19 | premier_league | True | 281 | 10 | 0.124555160142 | 35 | True |
| market_season_cap158_expanded_depth1 | 2026-09-19 | serie_a | True | 250 | 10 | 0.14 | 35 | True |
| market_season_cap158_expanded_depth1 | 2026-09-20 | bundesliga | True | 197 | 5 | 0.152284263959 | 30 | True |
| market_season_cap158_expanded_depth1 | 2026-09-20 | la_liga | True | 239 | 32 | 0.238493723849 | 57 | True |
| market_season_cap158_expanded_depth1 | 2026-09-20 | ligue_1 | True | 208 | 11 | 0.173076923077 | 36 | True |
| market_season_cap158_expanded_depth1 | 2026-09-20 | premier_league | True | 281 | 15 | 0.142348754448 | 40 | True |
| market_season_cap158_expanded_depth1 | 2026-09-20 | serie_a | True | 250 | 13 | 0.152 | 38 | True |
| market_season_cap158_expanded_depth1 | 2026-09-21 | bundesliga | True | 197 | 8 | 0.167512690355 | 33 | True |
| market_season_cap158_expanded_depth1 | 2026-09-21 | la_liga | True | 239 | 36 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth1 | 2026-09-21 | ligue_1 | True | 208 | 17 | 0.201923076923 | 42 | True |
| market_season_cap158_expanded_depth1 | 2026-09-21 | serie_a | True | 250 | 18 | 0.172 | 43 | True |
| market_season_cap158_expanded_depth1 | 2026-10-10 | bundesliga | True | 197 | 9 | 0.172588832487 | 34 | True |
| market_season_cap158_expanded_depth1 | 2026-10-10 | la_liga | True | 239 | 39 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth1 | 2026-10-10 | ligue_1 | True | 208 | 18 | 0.206730769231 | 43 | True |
| market_season_cap158_expanded_depth1 | 2026-10-10 | premier_league | True | 281 | 20 | 0.160142348754 | 45 | True |
| market_season_cap158_expanded_depth1 | 2026-10-10 | serie_a | True | 250 | 20 | 0.18 | 45 | True |
| market_season_cap158_expanded_depth1 | 2026-10-11 | bundesliga | True | 197 | 15 | 0.203045685279 | 40 | True |
| market_season_cap158_expanded_depth1 | 2026-10-11 | la_liga | True | 239 | 41 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth1 | 2026-10-11 | ligue_1 | True | 208 | 20 | 0.216346153846 | 45 | True |
| market_season_cap158_expanded_depth1 | 2026-10-11 | premier_league | True | 281 | 25 | 0.17793594306 | 50 | True |
| market_season_cap158_expanded_depth1 | 2026-10-11 | serie_a | True | 250 | 21 | 0.184 | 46 | True |
| market_season_cap158_expanded_depth1 | 2026-10-12 | la_liga | True | 239 | 45 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth1 | 2026-10-12 | ligue_1 | True | 208 | 26 | 0.245192307692 | 51 | True |
| market_season_cap158_expanded_depth1 | 2026-10-12 | serie_a | True | 250 | 26 | 0.204 | 51 | True |
| market_season_cap158_expanded_depth1 | 2026-10-13 | la_liga | True | 239 | 47 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth1 | 2026-10-13 | premier_league | True | 281 | 29 | 0.192170818505 | 54 | True |
| market_season_cap158_expanded_depth1 | 2026-10-13 | serie_a | True | 250 | 28 | 0.212 | 53 | True |
| market_season_cap158_expanded_depth1 | 2026-10-17 | bundesliga | True | 197 | 18 | 0.218274111675 | 43 | True |
| market_season_cap158_expanded_depth1 | 2026-10-17 | la_liga | True | 239 | 48 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth1 | 2026-10-17 | ligue_1 | True | 208 | 27 | 0.25 | 52 | False |
| market_season_cap158_expanded_depth1 | 2026-10-17 | premier_league | True | 281 | 30 | 0.195729537367 | 55 | True |
| market_season_cap158_expanded_depth1 | 2026-10-17 | serie_a | True | 250 | 30 | 0.22 | 55 | True |
| market_season_cap158_expanded_depth1 | 2026-10-18 | bundesliga | True | 197 | 24 | 0.248730964467 | 49 | True |
| market_season_cap158_expanded_depth1 | 2026-10-18 | la_liga | True | 239 | 51 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth1 | 2026-10-18 | ligue_1 | True | 208 | 29 | 0.25 | 52 | False |
| market_season_cap158_expanded_depth1 | 2026-10-18 | premier_league | True | 281 | 34 | 0.209964412811 | 59 | True |
| market_season_cap158_expanded_depth1 | 2026-10-18 | serie_a | True | 250 | 32 | 0.228 | 57 | True |
| market_season_cap158_expanded_depth1 | 2026-10-19 | la_liga | True | 239 | 55 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth1 | 2026-10-19 | ligue_1 | True | 208 | 35 | 0.25 | 52 | False |
| market_season_cap158_expanded_depth1 | 2026-10-19 | serie_a | True | 250 | 36 | 0.244 | 61 | True |
| market_season_cap158_expanded_depth1 | 2026-10-20 | la_liga | True | 239 | 57 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth1 | 2026-10-20 | premier_league | True | 281 | 39 | 0.227758007117 | 64 | True |
| market_season_cap158_expanded_depth1 | 2026-10-20 | serie_a | True | 250 | 38 | 0.25 | 62.5 | False |
| market_season_cap158_expanded_depth1 | 2026-10-22 | la_liga | True | 239 | 58 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth1 | 2026-10-24 | bundesliga | True | 197 | 27 | 0.25 | 49.25 | False |
| market_season_cap158_expanded_depth1 | 2026-10-24 | la_liga | True | 239 | 59 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth1 | 2026-10-24 | ligue_1 | True | 208 | 36 | 0.25 | 52 | False |
| market_season_cap158_expanded_depth1 | 2026-10-24 | premier_league | True | 281 | 40 | 0.231316725979 | 65 | True |
| market_season_cap158_expanded_depth1 | 2026-10-24 | serie_a | True | 250 | 40 | 0.25 | 62.5 | False |
| market_season_cap158_expanded_depth1 | 2026-10-25 | bundesliga | True | 197 | 33 | 0.25 | 49.25 | False |
| market_season_cap158_expanded_depth1 | 2026-10-25 | la_liga | True | 239 | 62 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth1 | 2026-10-25 | ligue_1 | True | 208 | 37 | 0.25 | 52 | False |
| market_season_cap158_expanded_depth1 | 2026-10-25 | premier_league | True | 281 | 44 | 0.245551601423 | 69 | True |
| market_season_cap158_expanded_depth1 | 2026-10-25 | serie_a | True | 250 | 43 | 0.25 | 62.5 | False |
| market_season_cap158_expanded_depth1 | 2026-10-26 | bundesliga | True | 197 | 35 | 0.25 | 49.25 | False |
| market_season_cap158_expanded_depth1 | 2026-10-26 | la_liga | True | 239 | 66 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth1 | 2026-10-26 | ligue_1 | True | 208 | 39 | 0.25 | 52 | False |
| market_season_cap158_expanded_depth1 | 2026-10-26 | premier_league | True | 281 | 49 | 0.25 | 70.25 | False |
| market_season_cap158_expanded_depth1 | 2026-10-26 | serie_a | True | 250 | 48 | 0.25 | 62.5 | False |
| market_season_cap158_expanded_depth1 | 2026-10-27 | la_liga | True | 239 | 68 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth1 | 2026-10-28 | serie_a | True | 250 | 50 | 0.25 | 62.5 | False |
| market_season_cap158_expanded_depth1 | 2026-10-29 | serie_a | True | 250 | 53 | 0.25 | 62.5 | False |
| market_season_cap158_expanded_depth1 | 2026-10-30 | serie_a | True | 250 | 58 | 0.25 | 62.5 | False |
| market_season_cap158_expanded_depth2 | 2026-09-04 | la_liga | True | 239 | 0 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth2 | 2026-09-05 | la_liga | True | 239 | 1 | 0.108786610879 | 26 | True |
| market_season_cap158_expanded_depth2 | 2026-09-06 | la_liga | True | 239 | 3 | 0.117154811715 | 28 | True |
| market_season_cap158_expanded_depth2 | 2026-09-07 | la_liga | True | 239 | 6 | 0.129707112971 | 31 | True |
| market_season_cap158_expanded_depth2 | 2026-09-08 | la_liga | True | 239 | 9 | 0.142259414226 | 34 | True |
| market_season_cap158_expanded_depth2 | 2026-09-12 | la_liga | True | 239 | 11 | 0.150627615063 | 36 | True |
| market_season_cap158_expanded_depth2 | 2026-09-12 | ligue_1 | True | 208 | 0 | 0.25 | 52 | False |
| market_season_cap158_expanded_depth2 | 2026-09-12 | premier_league | True | 281 | 0 | 0.25 | 70.25 | False |
| market_season_cap158_expanded_depth2 | 2026-09-12 | serie_a | True | 250 | 0 | 0.25 | 62.5 | False |
| market_season_cap158_expanded_depth2 | 2026-09-13 | la_liga | True | 239 | 14 | 0.163179916318 | 39 | True |
| market_season_cap158_expanded_depth2 | 2026-09-13 | ligue_1 | True | 208 | 2 | 0.129807692308 | 27 | True |
| market_season_cap158_expanded_depth2 | 2026-09-13 | premier_league | True | 281 | 5 | 0.106761565836 | 30 | True |
| market_season_cap158_expanded_depth2 | 2026-09-13 | serie_a | True | 250 | 2 | 0.108 | 27 | True |
| market_season_cap158_expanded_depth2 | 2026-09-14 | la_liga | True | 239 | 18 | 0.179916317992 | 43 | True |
| market_season_cap158_expanded_depth2 | 2026-09-14 | ligue_1 | True | 208 | 8 | 0.158653846154 | 33 | True |
| market_season_cap158_expanded_depth2 | 2026-09-14 | serie_a | True | 250 | 5 | 0.12 | 30 | True |
| market_season_cap158_expanded_depth2 | 2026-09-15 | la_liga | True | 239 | 20 | 0.188284518828 | 45 | True |
| market_season_cap158_expanded_depth2 | 2026-09-15 | premier_league | True | 281 | 9 | 0.120996441281 | 34 | True |
| market_season_cap158_expanded_depth2 | 2026-09-15 | serie_a | True | 250 | 7 | 0.128 | 32 | True |
| market_season_cap158_expanded_depth2 | 2026-09-16 | la_liga | True | 239 | 21 | 0.192468619247 | 46 | True |
| market_season_cap158_expanded_depth2 | 2026-09-17 | la_liga | True | 239 | 24 | 0.205020920502 | 49 | True |
| market_season_cap158_expanded_depth2 | 2026-09-18 | la_liga | True | 239 | 27 | 0.217573221757 | 52 | True |
| market_season_cap158_expanded_depth2 | 2026-09-19 | bundesliga | True | 197 | 0 | 0.25 | 49.25 | False |
| market_season_cap158_expanded_depth2 | 2026-09-19 | la_liga | True | 239 | 29 | 0.225941422594 | 54 | True |
| market_season_cap158_expanded_depth2 | 2026-09-19 | ligue_1 | True | 208 | 9 | 0.163461538462 | 34 | True |
| market_season_cap158_expanded_depth2 | 2026-09-19 | premier_league | True | 281 | 10 | 0.124555160142 | 35 | True |
| market_season_cap158_expanded_depth2 | 2026-09-19 | serie_a | True | 250 | 10 | 0.14 | 35 | True |
| market_season_cap158_expanded_depth2 | 2026-09-20 | bundesliga | True | 197 | 5 | 0.152284263959 | 30 | True |
| market_season_cap158_expanded_depth2 | 2026-09-20 | la_liga | True | 239 | 32 | 0.238493723849 | 57 | True |
| market_season_cap158_expanded_depth2 | 2026-09-20 | ligue_1 | True | 208 | 11 | 0.173076923077 | 36 | True |
| market_season_cap158_expanded_depth2 | 2026-09-20 | premier_league | True | 281 | 15 | 0.142348754448 | 40 | True |
| market_season_cap158_expanded_depth2 | 2026-09-20 | serie_a | True | 250 | 13 | 0.152 | 38 | True |
| market_season_cap158_expanded_depth2 | 2026-09-21 | bundesliga | True | 197 | 8 | 0.167512690355 | 33 | True |
| market_season_cap158_expanded_depth2 | 2026-09-21 | la_liga | True | 239 | 36 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth2 | 2026-09-21 | ligue_1 | True | 208 | 17 | 0.201923076923 | 42 | True |
| market_season_cap158_expanded_depth2 | 2026-09-21 | serie_a | True | 250 | 18 | 0.172 | 43 | True |
| market_season_cap158_expanded_depth2 | 2026-10-10 | bundesliga | True | 197 | 9 | 0.172588832487 | 34 | True |
| market_season_cap158_expanded_depth2 | 2026-10-10 | la_liga | True | 239 | 39 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth2 | 2026-10-10 | ligue_1 | True | 208 | 18 | 0.206730769231 | 43 | True |
| market_season_cap158_expanded_depth2 | 2026-10-10 | premier_league | True | 281 | 20 | 0.160142348754 | 45 | True |
| market_season_cap158_expanded_depth2 | 2026-10-10 | serie_a | True | 250 | 20 | 0.18 | 45 | True |
| market_season_cap158_expanded_depth2 | 2026-10-11 | bundesliga | True | 197 | 15 | 0.203045685279 | 40 | True |
| market_season_cap158_expanded_depth2 | 2026-10-11 | la_liga | True | 239 | 41 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth2 | 2026-10-11 | ligue_1 | True | 208 | 20 | 0.216346153846 | 45 | True |
| market_season_cap158_expanded_depth2 | 2026-10-11 | premier_league | True | 281 | 25 | 0.17793594306 | 50 | True |
| market_season_cap158_expanded_depth2 | 2026-10-11 | serie_a | True | 250 | 21 | 0.184 | 46 | True |
| market_season_cap158_expanded_depth2 | 2026-10-12 | la_liga | True | 239 | 45 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth2 | 2026-10-12 | ligue_1 | True | 208 | 26 | 0.245192307692 | 51 | True |
| market_season_cap158_expanded_depth2 | 2026-10-12 | serie_a | True | 250 | 26 | 0.204 | 51 | True |
| market_season_cap158_expanded_depth2 | 2026-10-13 | la_liga | True | 239 | 47 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth2 | 2026-10-13 | premier_league | True | 281 | 29 | 0.192170818505 | 54 | True |
| market_season_cap158_expanded_depth2 | 2026-10-13 | serie_a | True | 250 | 28 | 0.212 | 53 | True |
| market_season_cap158_expanded_depth2 | 2026-10-17 | bundesliga | True | 197 | 18 | 0.218274111675 | 43 | True |
| market_season_cap158_expanded_depth2 | 2026-10-17 | la_liga | True | 239 | 48 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth2 | 2026-10-17 | ligue_1 | True | 208 | 27 | 0.25 | 52 | False |
| market_season_cap158_expanded_depth2 | 2026-10-17 | premier_league | True | 281 | 30 | 0.195729537367 | 55 | True |
| market_season_cap158_expanded_depth2 | 2026-10-17 | serie_a | True | 250 | 30 | 0.22 | 55 | True |
| market_season_cap158_expanded_depth2 | 2026-10-18 | bundesliga | True | 197 | 24 | 0.248730964467 | 49 | True |
| market_season_cap158_expanded_depth2 | 2026-10-18 | la_liga | True | 239 | 51 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth2 | 2026-10-18 | ligue_1 | True | 208 | 29 | 0.25 | 52 | False |
| market_season_cap158_expanded_depth2 | 2026-10-18 | premier_league | True | 281 | 34 | 0.209964412811 | 59 | True |
| market_season_cap158_expanded_depth2 | 2026-10-18 | serie_a | True | 250 | 32 | 0.228 | 57 | True |
| market_season_cap158_expanded_depth2 | 2026-10-19 | la_liga | True | 239 | 55 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth2 | 2026-10-19 | ligue_1 | True | 208 | 35 | 0.25 | 52 | False |
| market_season_cap158_expanded_depth2 | 2026-10-19 | serie_a | True | 250 | 36 | 0.244 | 61 | True |
| market_season_cap158_expanded_depth2 | 2026-10-20 | la_liga | True | 239 | 57 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth2 | 2026-10-20 | premier_league | True | 281 | 39 | 0.227758007117 | 64 | True |
| market_season_cap158_expanded_depth2 | 2026-10-20 | serie_a | True | 250 | 38 | 0.25 | 62.5 | False |
| market_season_cap158_expanded_depth2 | 2026-10-22 | la_liga | True | 239 | 58 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth2 | 2026-10-24 | bundesliga | True | 197 | 27 | 0.25 | 49.25 | False |
| market_season_cap158_expanded_depth2 | 2026-10-24 | la_liga | True | 239 | 59 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth2 | 2026-10-24 | ligue_1 | True | 208 | 36 | 0.25 | 52 | False |
| market_season_cap158_expanded_depth2 | 2026-10-24 | premier_league | True | 281 | 40 | 0.231316725979 | 65 | True |
| market_season_cap158_expanded_depth2 | 2026-10-24 | serie_a | True | 250 | 40 | 0.25 | 62.5 | False |
| market_season_cap158_expanded_depth2 | 2026-10-25 | bundesliga | True | 197 | 33 | 0.25 | 49.25 | False |
| market_season_cap158_expanded_depth2 | 2026-10-25 | la_liga | True | 239 | 62 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth2 | 2026-10-25 | ligue_1 | True | 208 | 37 | 0.25 | 52 | False |
| market_season_cap158_expanded_depth2 | 2026-10-25 | premier_league | True | 281 | 44 | 0.245551601423 | 69 | True |
| market_season_cap158_expanded_depth2 | 2026-10-25 | serie_a | True | 250 | 43 | 0.25 | 62.5 | False |
| market_season_cap158_expanded_depth2 | 2026-10-26 | bundesliga | True | 197 | 35 | 0.25 | 49.25 | False |
| market_season_cap158_expanded_depth2 | 2026-10-26 | la_liga | True | 239 | 66 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth2 | 2026-10-26 | ligue_1 | True | 208 | 39 | 0.25 | 52 | False |
| market_season_cap158_expanded_depth2 | 2026-10-26 | premier_league | True | 281 | 49 | 0.25 | 70.25 | False |
| market_season_cap158_expanded_depth2 | 2026-10-26 | serie_a | True | 250 | 48 | 0.25 | 62.5 | False |
| market_season_cap158_expanded_depth2 | 2026-10-27 | la_liga | True | 239 | 68 | 0.25 | 59.75 | False |
| market_season_cap158_expanded_depth2 | 2026-10-28 | serie_a | True | 250 | 50 | 0.25 | 62.5 | False |
| market_season_cap158_expanded_depth2 | 2026-10-29 | serie_a | True | 250 | 53 | 0.25 | 62.5 | False |
| market_season_cap158_expanded_depth2 | 2026-10-30 | serie_a | True | 250 | 58 | 0.25 | 62.5 | False |

新增最高market_season_cap158_expanded_depth1_round94_25：混淆矩阵[[96, 0, 22], [36, 8, 19], [33, 1, 43]]，平局命中8、误报1。
整日bootstrap：{'method': 'resample_whole_Beijing_days_across_leagues_with_replacement', 'repetitions': 10000, 'seed': 731, 'blocks': 31, 'denominator': 'variable_bootstrap_size_original_evaluation_remains_258', 'accuracy_percentile95_percent': [50.0, 64.04972959591727], 'accuracy_delta_vs_round94_percentile95_points': [-4.38871473354232, 0.4694835680751174], 'positive_delta_fraction_descriptive_only': 0.0317, 'selection_bias_corrected': False, 'not_future_success_probability': True}。
352次外层独立重拟合，OOF唯一拟合732次；OOF曲率节点核验519816，外层曲率节点核验184860；390方案全量/五联赛/两月3120组指标全部复算。
