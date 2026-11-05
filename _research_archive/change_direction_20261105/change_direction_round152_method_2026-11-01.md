# 第152轮：本赛季逐日样本外检查点

真实三盘历史1433场，完整目标258场、88折。新增最高148/258；继承历史最高153/258；目标至少168/258。
风险：共享历史训练资料的逐日样本外预测并非独立同分布样本；小校准段仍有高方差。重复研究258场的选择偏差未校正，没有未触碰留出集；整日bootstrap仅为描述。
同联赛每个历史北京日仅使用严格更早历史，训练六检查点并冻结一次缓存。外层仅消费目标赛季、目标北京日前的逐日样本外记录；按75%本季历史日边界划分选轮与校准。至少3日，两段各至少5行；每个被消费历史日训练至少30行且三类齐全。资格不足精确保持盘口并计入完整分母。两级二元NLL树，旧季权重0.25，学习率0.05、叶L2=0.3、有效叶25、截断2、种子143。选轮与连续收缩联合最小化NLL，13档平局偏移在NLL增加≤0.01内最大化命中率−0.05×改判率，最后完整过去重拟合。
较早标签可以进入较晚历史日训练；校准标签不能影响更早选轮检查点。真实缓存逐叶标量及同日污染逐日核验；校准到选轮污染验收为12个合成模型，真实窗口另逐项核对训练和消费身份，不冒称352次该项污染实验。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_prequential152_compact_depth1 | 136 | 52.7132 | 0.972778 | 0.577636 | 0.065158 | 5/24 |
| market_prequential152_compact_depth1_market25 | 140 | 54.2636 | 0.962100 | 0.570428 | 0.084108 | 5/26 |
| market_prequential152_compact_depth1_round94_25 | 147 | 56.9767 | 0.961534 | 0.570304 | 0.057191 | 4/26 |
| market_prequential152_compact_depth2 | 140 | 54.2636 | 0.977486 | 0.578824 | 0.063102 | 7/27 |
| market_prequential152_compact_depth2_market25 | 138 | 53.4884 | 0.961766 | 0.570160 | 0.087358 | 5/27 |
| market_prequential152_compact_depth2_round94_25 | 145 | 56.2016 | 0.960944 | 0.570162 | 0.074030 | 4/26 |
| market_prequential152_expanded_depth1 | 139 | 53.8760 | 0.965405 | 0.572835 | 0.080939 | 4/25 |
| market_prequential152_expanded_depth1_market25 | 141 | 54.6512 | 0.959841 | 0.568897 | 0.093206 | 5/26 |
| market_prequential152_expanded_depth1_round94_25 | 148 | 57.3643 | 0.958831 | 0.568597 | 0.061033 | 4/28 |
| market_prequential152_expanded_depth2 | 132 | 51.1628 | 0.978352 | 0.582345 | 0.051229 | 5/25 |
| market_prequential152_expanded_depth2_market25 | 142 | 55.0388 | 0.961950 | 0.570371 | 0.074662 | 4/25 |
| market_prequential152_expanded_depth2_round94_25 | 146 | 56.5891 | 0.960448 | 0.569877 | 0.048485 | 3/25 |

| 模型 | 学习折/88 | 0/5/10/20/40/80折数 | 0权重目标 | 资格不足目标 |
|---|---:|---|---:|---:|
| market_prequential152_compact_depth1 | 63 | 47/6/2/11/6/16 | 139 | 82 |
| market_prequential152_compact_depth2 | 63 | 62/2/0/5/5/14 | 185 | 82 |
| market_prequential152_expanded_depth1 | 63 | 42/5/4/1/13/23 | 127 | 82 |
| market_prequential152_expanded_depth2 | 63 | 41/3/2/2/24/16 | 123 | 82 |

| 模型 | 选轮行数最小/中位/最大 | 校准行数最小/中位/最大 |
|---|---|---|
| market_prequential152_compact_depth1 | 6/25/51 | 5/10/18 |
| market_prequential152_compact_depth2 | 6/25/51 | 5/10/18 |
| market_prequential152_expanded_depth1 | 6/25/51 | 5/10/18 |
| market_prequential152_expanded_depth2 | 6/25/51 | 5/10/18 |

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_prequential152_compact_depth1 | market_current151_compact_depth1 | 3/6 | -3 | 0.013430 | 0.007757 |
| market_prequential152_compact_depth1 | market_decision149_compact_depth1 | 17/16 | 1 | -0.013633 | -0.008692 |
| market_prequential152_compact_depth1_market25 | market_current151_compact_depth1_market25 | 1/0 | 1 | 0.002946 | 0.001658 |
| market_prequential152_compact_depth1_market25 | market_decision149_compact_depth1_market25 | 3/1 | 2 | -0.001163 | -0.000629 |
| market_prequential152_compact_depth1_round94_25 | market_current151_compact_depth1_round94_25 | 3/1 | 2 | 0.003118 | 0.001726 |
| market_prequential152_compact_depth1_round94_25 | market_decision149_compact_depth1_round94_25 | 3/2 | 1 | -0.001480 | -0.000789 |
| market_prequential152_compact_depth2 | market_current151_compact_depth2 | 5/3 | 2 | 0.010564 | 0.003782 |
| market_prequential152_compact_depth2 | market_decision149_compact_depth2 | 17/10 | 7 | -0.022889 | -0.017659 |
| market_prequential152_compact_depth2_market25 | market_current151_compact_depth2_market25 | 1/3 | -2 | 0.001055 | 0.000391 |
| market_prequential152_compact_depth2_market25 | market_decision149_compact_depth2_market25 | 1/5 | -4 | -0.005748 | -0.003537 |
| market_prequential152_compact_depth2_round94_25 | market_current151_compact_depth2_round94_25 | 2/3 | -1 | 0.001130 | 0.000847 |
| market_prequential152_compact_depth2_round94_25 | market_decision149_compact_depth2_round94_25 | 4/3 | 1 | -0.006314 | -0.003599 |
| market_prequential152_expanded_depth1 | market_current151_expanded_depth1 | 7/5 | 2 | 0.002373 | 0.001063 |
| market_prequential152_expanded_depth1 | market_decision149_expanded_depth1 | 19/14 | 5 | -0.023255 | -0.014822 |
| market_prequential152_expanded_depth1_market25 | market_current151_expanded_depth1_market25 | 2/1 | 1 | 0.000031 | -0.000275 |
| market_prequential152_expanded_depth1_market25 | market_decision149_expanded_depth1_market25 | 4/1 | 3 | -0.003887 | -0.002406 |
| market_prequential152_expanded_depth1_round94_25 | market_current151_expanded_depth1_round94_25 | 2/1 | 1 | 0.000077 | -0.000148 |
| market_prequential152_expanded_depth1_round94_25 | market_decision149_expanded_depth1_round94_25 | 7/2 | 5 | -0.004204 | -0.002832 |
| market_prequential152_expanded_depth2 | market_current151_expanded_depth2 | 7/11 | -4 | 0.012195 | 0.007862 |
| market_prequential152_expanded_depth2 | market_decision149_expanded_depth2 | 11/18 | -7 | -0.000722 | 0.000518 |
| market_prequential152_expanded_depth2_market25 | market_current151_expanded_depth2_market25 | 3/1 | 2 | 0.001727 | 0.000780 |
| market_prequential152_expanded_depth2_market25 | market_decision149_expanded_depth2_market25 | 2/2 | 0 | -0.000029 | 0.000163 |
| market_prequential152_expanded_depth2_round94_25 | market_current151_expanded_depth2_round94_25 | 1/1 | 0 | 0.001302 | 0.000564 |
| market_prequential152_expanded_depth2_round94_25 | market_decision149_expanded_depth2_round94_25 | 4/3 | 1 | -0.000220 | -0.000063 |

## by_league

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| bundesliga | market_prequential152_compact_depth1 | 36 | 20 | 1.029860 | 0.620800 | 0.150825 |
| bundesliga | market_prequential152_compact_depth1_market25 | 36 | 20 | 1.029860 | 0.620800 | 0.150825 |
| bundesliga | market_prequential152_compact_depth1_round94_25 | 36 | 21 | 1.020485 | 0.614965 | 0.186819 |
| bundesliga | market_prequential152_compact_depth2 | 36 | 20 | 1.029860 | 0.620800 | 0.150825 |
| bundesliga | market_prequential152_compact_depth2_market25 | 36 | 20 | 1.029860 | 0.620800 | 0.150825 |
| bundesliga | market_prequential152_compact_depth2_round94_25 | 36 | 21 | 1.020485 | 0.614965 | 0.186819 |
| bundesliga | market_prequential152_expanded_depth1 | 36 | 18 | 1.030506 | 0.625435 | 0.166383 |
| bundesliga | market_prequential152_expanded_depth1_market25 | 36 | 20 | 1.028090 | 0.620341 | 0.210236 |
| bundesliga | market_prequential152_expanded_depth1_round94_25 | 36 | 21 | 1.018758 | 0.615080 | 0.187175 |
| bundesliga | market_prequential152_expanded_depth2 | 36 | 15 | 1.085699 | 0.662141 | 0.205451 |
| bundesliga | market_prequential152_expanded_depth2_market25 | 36 | 20 | 1.039542 | 0.628034 | 0.204717 |
| bundesliga | market_prequential152_expanded_depth2_round94_25 | 36 | 21 | 1.029442 | 0.622927 | 0.219676 |
| la_liga | market_prequential152_compact_depth1 | 69 | 36 | 0.959275 | 0.568740 | 0.102328 |
| la_liga | market_prequential152_compact_depth1_market25 | 69 | 37 | 0.939039 | 0.556704 | 0.168880 |
| la_liga | market_prequential152_compact_depth1_round94_25 | 69 | 41 | 0.948225 | 0.561710 | 0.108100 |
| la_liga | market_prequential152_compact_depth2 | 69 | 39 | 0.958705 | 0.568028 | 0.075670 |
| la_liga | market_prequential152_compact_depth2_market25 | 69 | 37 | 0.938509 | 0.556495 | 0.168570 |
| la_liga | market_prequential152_compact_depth2_round94_25 | 69 | 41 | 0.946946 | 0.561179 | 0.099502 |
| la_liga | market_prequential152_expanded_depth1 | 69 | 38 | 0.939865 | 0.556526 | 0.079054 |
| la_liga | market_prequential152_expanded_depth1_market25 | 69 | 38 | 0.933256 | 0.552751 | 0.149017 |
| la_liga | market_prequential152_expanded_depth1_round94_25 | 69 | 42 | 0.941562 | 0.557729 | 0.130440 |
| la_liga | market_prequential152_expanded_depth2 | 69 | 35 | 0.950037 | 0.564880 | 0.088604 |
| la_liga | market_prequential152_expanded_depth2_market25 | 69 | 39 | 0.934268 | 0.553484 | 0.172075 |
| la_liga | market_prequential152_expanded_depth2_round94_25 | 69 | 41 | 0.941679 | 0.558243 | 0.120649 |
| ligue_1 | market_prequential152_compact_depth1 | 43 | 25 | 0.897645 | 0.524947 | 0.152275 |
| ligue_1 | market_prequential152_compact_depth1_market25 | 43 | 25 | 0.899763 | 0.526045 | 0.128494 |
| ligue_1 | market_prequential152_compact_depth1_round94_25 | 43 | 26 | 0.911683 | 0.530120 | 0.129977 |
| ligue_1 | market_prequential152_compact_depth2 | 43 | 24 | 0.900449 | 0.526501 | 0.153094 |
| ligue_1 | market_prequential152_compact_depth2_market25 | 43 | 24 | 0.900575 | 0.526528 | 0.153044 |
| ligue_1 | market_prequential152_compact_depth2_round94_25 | 43 | 25 | 0.911810 | 0.530202 | 0.154822 |
| ligue_1 | market_prequential152_expanded_depth1 | 43 | 25 | 0.897720 | 0.524496 | 0.150036 |
| ligue_1 | market_prequential152_expanded_depth1_market25 | 43 | 25 | 0.899569 | 0.525841 | 0.128556 |
| ligue_1 | market_prequential152_expanded_depth1_round94_25 | 43 | 26 | 0.911787 | 0.530067 | 0.129233 |
| ligue_1 | market_prequential152_expanded_depth2 | 43 | 25 | 0.899816 | 0.525925 | 0.130524 |
| ligue_1 | market_prequential152_expanded_depth2_market25 | 43 | 25 | 0.900408 | 0.526374 | 0.129991 |
| ligue_1 | market_prequential152_expanded_depth2_round94_25 | 43 | 25 | 0.911775 | 0.530206 | 0.154820 |
| premier_league | market_prequential152_compact_depth1 | 50 | 23 | 1.045540 | 0.632039 | 0.112540 |
| premier_league | market_prequential152_compact_depth1_market25 | 50 | 23 | 1.030416 | 0.620362 | 0.084742 |
| premier_league | market_prequential152_compact_depth1_round94_25 | 50 | 25 | 1.031235 | 0.622741 | 0.063192 |
| premier_league | market_prequential152_compact_depth2 | 50 | 23 | 1.042761 | 0.628509 | 0.114481 |
| premier_league | market_prequential152_compact_depth2_market25 | 50 | 23 | 1.030335 | 0.620115 | 0.092475 |
| premier_league | market_prequential152_compact_depth2_round94_25 | 50 | 26 | 1.030967 | 0.622112 | 0.050618 |
| premier_league | market_prequential152_expanded_depth1 | 50 | 23 | 1.037008 | 0.624510 | 0.120841 |
| premier_league | market_prequential152_expanded_depth1_market25 | 50 | 23 | 1.027962 | 0.618430 | 0.104336 |
| premier_league | market_prequential152_expanded_depth1_round94_25 | 50 | 24 | 1.028138 | 0.620370 | 0.050519 |
| premier_league | market_prequential152_expanded_depth2 | 50 | 22 | 1.030419 | 0.623805 | 0.134858 |
| premier_league | market_prequential152_expanded_depth2_market25 | 50 | 23 | 1.024557 | 0.616848 | 0.080754 |
| premier_league | market_prequential152_expanded_depth2_round94_25 | 50 | 24 | 1.024232 | 0.618335 | 0.057621 |
| serie_a | market_prequential152_compact_depth1 | 60 | 32 | 0.947269 | 0.554391 | 0.112144 |
| serie_a | market_prequential152_compact_depth1_market25 | 60 | 35 | 0.935710 | 0.546184 | 0.085561 |
| serie_a | market_prequential152_compact_depth1_round94_25 | 60 | 34 | 0.919111 | 0.538492 | 0.106912 |
| serie_a | market_prequential152_compact_depth2 | 60 | 34 | 0.968474 | 0.562148 | 0.041312 |
| serie_a | market_prequential152_compact_depth2_market25 | 60 | 34 | 0.934367 | 0.545133 | 0.065935 |
| serie_a | market_prequential152_compact_depth2_round94_25 | 60 | 32 | 0.918176 | 0.538957 | 0.108123 |
| serie_a | market_prequential152_expanded_depth1 | 60 | 35 | 0.944556 | 0.551611 | 0.117689 |
| serie_a | market_prequential152_expanded_depth1_market25 | 60 | 35 | 0.935889 | 0.546178 | 0.101718 |
| serie_a | market_prequential152_expanded_depth1_round94_25 | 60 | 35 | 0.918694 | 0.537674 | 0.090612 |
| serie_a | market_prequential152_expanded_depth2 | 60 | 35 | 0.959401 | 0.560437 | 0.116524 |
| serie_a | market_prequential152_expanded_depth2_market25 | 60 | 35 | 0.939162 | 0.547991 | 0.106559 |
| serie_a | market_prequential152_expanded_depth2_round94_25 | 60 | 35 | 0.922364 | 0.539473 | 0.074790 |

## by_month

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| 2026-09 | market_prequential152_compact_depth1 | 106 | 45 | 1.024400 | 0.614078 | 0.113979 |
| 2026-09 | market_prequential152_compact_depth1_market25 | 106 | 48 | 1.006942 | 0.603163 | 0.134121 |
| 2026-09 | market_prequential152_compact_depth1_round94_25 | 106 | 52 | 1.006617 | 0.602525 | 0.060478 |
| 2026-09 | market_prequential152_compact_depth2 | 106 | 48 | 1.024778 | 0.615502 | 0.090523 |
| 2026-09 | market_prequential152_compact_depth2_market25 | 106 | 48 | 1.006385 | 0.603084 | 0.120666 |
| 2026-09 | market_prequential152_compact_depth2_round94_25 | 106 | 52 | 1.006097 | 0.602582 | 0.077861 |
| 2026-09 | market_prequential152_expanded_depth1 | 106 | 49 | 1.017986 | 0.609692 | 0.079614 |
| 2026-09 | market_prequential152_expanded_depth1_market25 | 106 | 49 | 1.005116 | 0.601797 | 0.119465 |
| 2026-09 | market_prequential152_expanded_depth1_round94_25 | 106 | 53 | 1.004225 | 0.601033 | 0.044027 |
| 2026-09 | market_prequential152_expanded_depth2 | 106 | 48 | 1.021960 | 0.612417 | 0.081322 |
| 2026-09 | market_prequential152_expanded_depth2_market25 | 106 | 50 | 1.004854 | 0.601584 | 0.132205 |
| 2026-09 | market_prequential152_expanded_depth2_round94_25 | 106 | 53 | 1.003735 | 0.600747 | 0.048707 |
| 2026-10 | market_prequential152_compact_depth1 | 152 | 91 | 0.936779 | 0.552222 | 0.089533 |
| 2026-10 | market_prequential152_compact_depth1_market25 | 152 | 92 | 0.930829 | 0.547600 | 0.092303 |
| 2026-10 | market_prequential152_compact_depth1_round94_25 | 152 | 95 | 0.930094 | 0.547834 | 0.097538 |
| 2026-10 | market_prequential152_compact_depth2 | 152 | 92 | 0.944507 | 0.553246 | 0.088369 |
| 2026-10 | market_prequential152_compact_depth2_market25 | 152 | 90 | 0.930650 | 0.547200 | 0.081652 |
| 2026-10 | market_prequential152_compact_depth2_round94_25 | 152 | 93 | 0.929455 | 0.547553 | 0.106341 |
| 2026-10 | market_prequential152_expanded_depth1 | 152 | 90 | 0.928737 | 0.547132 | 0.091732 |
| 2026-10 | market_prequential152_expanded_depth1_market25 | 152 | 92 | 0.928267 | 0.545953 | 0.101006 |
| 2026-10 | market_prequential152_expanded_depth1_round94_25 | 152 | 95 | 0.927175 | 0.545977 | 0.096283 |
| 2026-10 | market_prequential152_expanded_depth2 | 152 | 84 | 0.947942 | 0.561373 | 0.081045 |
| 2026-10 | market_prequential152_expanded_depth2_market25 | 152 | 92 | 0.932030 | 0.548603 | 0.087040 |
| 2026-10 | market_prequential152_expanded_depth2_round94_25 | 152 | 93 | 0.930261 | 0.548348 | 0.081746 |

| 排序方案 | 主胜AUC | 平局AUC | 客胜AUC |
|---|---:|---:|---:|
| market | 0.719189 | 0.654701 | 0.730143 |
| round94_best | 0.717676 | 0.608628 | 0.732439 |
| market_prequential152_compact_depth1 | 0.710533 | 0.599756 | 0.725622 |
| market_prequential152_compact_depth1_market25 | 0.718099 | 0.636956 | 0.730215 |
| market_prequential152_compact_depth1_round94_25 | 0.719734 | 0.607896 | 0.736457 |
| market_prequential152_compact_depth2 | 0.715557 | 0.601221 | 0.718519 |
| market_prequential152_compact_depth2_market25 | 0.720581 | 0.637932 | 0.727560 |
| market_prequential152_compact_depth2_round94_25 | 0.721005 | 0.607977 | 0.734089 |
| market_prequential152_expanded_depth1 | 0.714286 | 0.594221 | 0.732941 |
| market_prequential152_expanded_depth1_market25 | 0.720702 | 0.638095 | 0.732654 |
| market_prequential152_expanded_depth1_round94_25 | 0.722760 | 0.614652 | 0.737677 |
| market_prequential152_expanded_depth2 | 0.700969 | 0.581685 | 0.728708 |
| market_prequential152_expanded_depth2_market25 | 0.717191 | 0.624420 | 0.733372 |
| market_prequential152_expanded_depth2_round94_25 | 0.719976 | 0.603989 | 0.736529 |

外层352次独立复算，逐日缓存额外332次独立拟合与标量核验；3088次历史日消费身份核对。选轮收缩1512组，偏移3276组，外层目标污染352组。
最大外层标量误差1.67e-16，缓存概率误差3.33e-16。
新增最高market_prequential152_expanded_depth1_round94_25整日bootstrap95%描述区间50.2165%至64.5614%；混淆矩阵[[96, 1, 21], [36, 8, 19], [32, 1, 44]]。
318方案全量/联赛/月2544组概率指标独立复算；不筛目标、不拼接联赛赢家、不自动激活生产。
