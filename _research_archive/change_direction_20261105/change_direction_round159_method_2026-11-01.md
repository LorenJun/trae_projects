# 第159轮：校准段限制趋势修正幅度

完整258场、88个联赛/北京日窗口、1433场三盘历史。新增最高148/258；继承最高153/258，目标至少168/258。
训练、选轮、OOF缓存及校准严格排除目标北京日与未来，不筛场、不拼接联赛赢家。
新增步骤：校准段求解两个分支的有界二元NLL收缩，alpha∈[0,选轮alpha]，rho=1/(本季校准分支监督行数+8)，旧季0.25/本季1。条件主客分支不使用平局监督；无监督时系数为零且NLL不适用。
风险：同一校准段同时用于收缩和13档偏移选择；重复研究258场的选择偏差未校正。整日bootstrap仅描述，没有未触碰留出验收，不自动激活生产。
仅改变选轮至偏移校准之间的收缩步骤；保留158的树、旧季训练权重上限、四规格、最近20日选轮/校准与两种固定25%融合。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_calibration_bound159_compact_depth1 | 139 | 53.8760 | 0.966170 | 0.574344 | 0.036844 | 4/25 |
| market_calibration_bound159_compact_depth1_market25 | 141 | 54.6512 | 0.960545 | 0.569680 | 0.081911 | 4/25 |
| market_calibration_bound159_compact_depth1_round94_25 | 148 | 57.3643 | 0.959475 | 0.569119 | 0.061276 | 3/24 |
| market_calibration_bound159_compact_depth2 | 137 | 53.1008 | 0.970493 | 0.577194 | 0.038971 | 5/25 |
| market_calibration_bound159_compact_depth2_market25 | 140 | 54.2636 | 0.961440 | 0.570214 | 0.075287 | 4/25 |
| market_calibration_bound159_compact_depth2_round94_25 | 147 | 56.9767 | 0.960495 | 0.569767 | 0.053991 | 3/24 |
| market_calibration_bound159_expanded_depth1 | 142 | 55.0388 | 0.964805 | 0.573405 | 0.034070 | 4/26 |
| market_calibration_bound159_expanded_depth1_market25 | 143 | 55.4264 | 0.959970 | 0.569308 | 0.071089 | 4/25 |
| market_calibration_bound159_expanded_depth1_round94_25 | 148 | 57.3643 | 0.958969 | 0.568774 | 0.059135 | 3/24 |
| market_calibration_bound159_expanded_depth2 | 138 | 53.4884 | 0.964564 | 0.572714 | 0.030009 | 3/24 |
| market_calibration_bound159_expanded_depth2_market25 | 143 | 55.4264 | 0.959515 | 0.568987 | 0.056007 | 4/25 |
| market_calibration_bound159_expanded_depth2_round94_25 | 147 | 56.9767 | 0.958445 | 0.568546 | 0.055958 | 2/23 |

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_calibration_bound159_compact_depth1 | market_season_cap158_compact_depth1 | 3/1 | 2 | -0.001354 | -0.001354 |
| market_calibration_bound159_compact_depth1_market25 | market_season_cap158_compact_depth1_market25 | 0/1 | -1 | 0.000316 | 0.000097 |
| market_calibration_bound159_compact_depth1_round94_25 | market_season_cap158_compact_depth1_round94_25 | 2/0 | 2 | -0.000109 | -0.000286 |
| market_calibration_bound159_compact_depth2 | market_season_cap158_compact_depth2 | 1/1 | 0 | -0.001842 | -0.002098 |
| market_calibration_bound159_compact_depth2_market25 | market_season_cap158_compact_depth2_market25 | 0/1 | -1 | 0.000190 | -0.000044 |
| market_calibration_bound159_compact_depth2_round94_25 | market_season_cap158_compact_depth2_round94_25 | 2/0 | 2 | -0.000257 | -0.000380 |
| market_calibration_bound159_expanded_depth1 | market_season_cap158_expanded_depth1 | 2/2 | 0 | -0.004319 | -0.002829 |
| market_calibration_bound159_expanded_depth1_market25 | market_season_cap158_expanded_depth1_market25 | 2/0 | 2 | -0.000428 | -0.000258 |
| market_calibration_bound159_expanded_depth1_round94_25 | market_season_cap158_expanded_depth1_round94_25 | 2/1 | 1 | -0.000611 | -0.000462 |
| market_calibration_bound159_expanded_depth2 | market_season_cap158_expanded_depth2 | 7/1 | 6 | -0.004757 | -0.003354 |
| market_calibration_bound159_expanded_depth2_market25 | market_season_cap158_expanded_depth2_market25 | 2/1 | 1 | -0.000121 | -0.000113 |
| market_calibration_bound159_expanded_depth2_round94_25 | market_season_cap158_expanded_depth2_round94_25 | 2/0 | 2 | -0.000323 | -0.000393 |

| 范围 | 分组 | 方案 | 分母 | 命中 | NLL | Brier |
|---|---|---|---:|---:|---:|---:|
| by_league | bundesliga | market_calibration_bound159_compact_depth1 | 36 | 20 | 1.029860 | 0.620800 |
| by_league | bundesliga | market_calibration_bound159_compact_depth1_market25 | 36 | 20 | 1.029860 | 0.620800 |
| by_league | bundesliga | market_calibration_bound159_compact_depth1_round94_25 | 36 | 21 | 1.020485 | 0.614965 |
| by_league | bundesliga | market_calibration_bound159_compact_depth2 | 36 | 20 | 1.029860 | 0.620800 |
| by_league | bundesliga | market_calibration_bound159_compact_depth2_market25 | 36 | 20 | 1.029860 | 0.620800 |
| by_league | bundesliga | market_calibration_bound159_compact_depth2_round94_25 | 36 | 21 | 1.020485 | 0.614965 |
| by_league | bundesliga | market_calibration_bound159_expanded_depth1 | 36 | 20 | 1.032661 | 0.622968 |
| by_league | bundesliga | market_calibration_bound159_expanded_depth1_market25 | 36 | 20 | 1.030493 | 0.621299 |
| by_league | bundesliga | market_calibration_bound159_expanded_depth1_round94_25 | 36 | 21 | 1.021181 | 0.615587 |
| by_league | bundesliga | market_calibration_bound159_expanded_depth2 | 36 | 20 | 1.033267 | 0.623172 |
| by_league | bundesliga | market_calibration_bound159_expanded_depth2_market25 | 36 | 20 | 1.030651 | 0.621353 |
| by_league | bundesliga | market_calibration_bound159_expanded_depth2_round94_25 | 36 | 21 | 1.021342 | 0.615680 |
| by_league | la_liga | market_calibration_bound159_compact_depth1 | 69 | 38 | 0.938355 | 0.557445 |
| by_league | la_liga | market_calibration_bound159_compact_depth1_market25 | 69 | 38 | 0.934426 | 0.554127 |
| by_league | la_liga | market_calibration_bound159_compact_depth1_round94_25 | 69 | 42 | 0.942929 | 0.558884 |
| by_league | la_liga | market_calibration_bound159_compact_depth2 | 69 | 35 | 0.954018 | 0.567922 |
| by_league | la_liga | market_calibration_bound159_compact_depth2_market25 | 69 | 38 | 0.937806 | 0.556156 |
| by_league | la_liga | market_calibration_bound159_compact_depth2_round94_25 | 69 | 42 | 0.946633 | 0.561089 |
| by_league | la_liga | market_calibration_bound159_expanded_depth1 | 69 | 40 | 0.930691 | 0.552399 |
| by_league | la_liga | market_calibration_bound159_expanded_depth1_market25 | 69 | 40 | 0.931696 | 0.552380 |
| by_league | la_liga | market_calibration_bound159_expanded_depth1_round94_25 | 69 | 42 | 0.940391 | 0.557053 |
| by_league | la_liga | market_calibration_bound159_expanded_depth2 | 69 | 36 | 0.936274 | 0.554795 |
| by_league | la_liga | market_calibration_bound159_expanded_depth2_market25 | 69 | 40 | 0.933401 | 0.553246 |
| by_league | la_liga | market_calibration_bound159_expanded_depth2_round94_25 | 69 | 42 | 0.941805 | 0.557876 |
| by_league | ligue_1 | market_calibration_bound159_compact_depth1 | 43 | 26 | 0.916270 | 0.539815 |
| by_league | ligue_1 | market_calibration_bound159_compact_depth1_market25 | 43 | 25 | 0.902179 | 0.528141 |
| by_league | ligue_1 | market_calibration_bound159_compact_depth1_round94_25 | 43 | 25 | 0.913431 | 0.532051 |
| by_league | ligue_1 | market_calibration_bound159_compact_depth2 | 43 | 26 | 0.915148 | 0.539498 |
| by_league | ligue_1 | market_calibration_bound159_compact_depth2_market25 | 43 | 25 | 0.901926 | 0.528039 |
| by_league | ligue_1 | market_calibration_bound159_compact_depth2_round94_25 | 43 | 25 | 0.913309 | 0.532110 |
| by_league | ligue_1 | market_calibration_bound159_expanded_depth1 | 43 | 26 | 0.915189 | 0.539241 |
| by_league | ligue_1 | market_calibration_bound159_expanded_depth1_market25 | 43 | 25 | 0.901897 | 0.527984 |
| by_league | ligue_1 | market_calibration_bound159_expanded_depth1_round94_25 | 43 | 25 | 0.913280 | 0.532042 |
| by_league | ligue_1 | market_calibration_bound159_expanded_depth2 | 43 | 26 | 0.917492 | 0.541577 |
| by_league | ligue_1 | market_calibration_bound159_expanded_depth2_market25 | 43 | 25 | 0.902368 | 0.528480 |
| by_league | ligue_1 | market_calibration_bound159_expanded_depth2_round94_25 | 43 | 25 | 0.913981 | 0.532734 |
| by_league | premier_league | market_calibration_bound159_compact_depth1 | 50 | 21 | 1.033920 | 0.624481 |
| by_league | premier_league | market_calibration_bound159_compact_depth1_market25 | 50 | 23 | 1.027959 | 0.619072 |
| by_league | premier_league | market_calibration_bound159_compact_depth1_round94_25 | 50 | 25 | 1.028435 | 0.620783 |
| by_league | premier_league | market_calibration_bound159_compact_depth2 | 50 | 22 | 1.032168 | 0.623008 |
| by_league | premier_league | market_calibration_bound159_compact_depth2_market25 | 50 | 23 | 1.027543 | 0.618758 |
| by_league | premier_league | market_calibration_bound159_compact_depth2_round94_25 | 50 | 25 | 1.028035 | 0.620467 |
| by_league | premier_league | market_calibration_bound159_expanded_depth1 | 50 | 22 | 1.032840 | 0.623511 |
| by_league | premier_league | market_calibration_bound159_expanded_depth1_market25 | 50 | 23 | 1.027702 | 0.618867 |
| by_league | premier_league | market_calibration_bound159_expanded_depth1_round94_25 | 50 | 25 | 1.028163 | 0.620570 |
| by_league | premier_league | market_calibration_bound159_expanded_depth2 | 50 | 22 | 1.023348 | 0.617321 |
| by_league | premier_league | market_calibration_bound159_expanded_depth2_market25 | 50 | 23 | 1.023385 | 0.616422 |
| by_league | premier_league | market_calibration_bound159_expanded_depth2_round94_25 | 50 | 24 | 1.023368 | 0.618181 |
| by_league | serie_a | market_calibration_bound159_compact_depth1 | 60 | 34 | 0.939246 | 0.548870 |
| by_league | serie_a | market_calibration_bound159_compact_depth1_market25 | 60 | 35 | 0.934642 | 0.545504 |
| by_league | serie_a | market_calibration_bound159_compact_depth1_round94_25 | 60 | 35 | 0.917427 | 0.536892 |
| by_league | serie_a | market_calibration_bound159_compact_depth2 | 60 | 34 | 0.942090 | 0.550529 |
| by_league | serie_a | market_calibration_bound159_compact_depth2_market25 | 60 | 34 | 0.935134 | 0.545799 |
| by_league | serie_a | market_calibration_bound159_compact_depth2_round94_25 | 60 | 34 | 0.917977 | 0.537364 |
| by_league | serie_a | market_calibration_bound159_expanded_depth1 | 60 | 34 | 0.942184 | 0.550554 |
| by_league | serie_a | market_calibration_bound159_expanded_depth1_market25 | 60 | 35 | 0.935348 | 0.545897 |
| by_league | serie_a | market_calibration_bound159_expanded_depth1_round94_25 | 60 | 35 | 0.918090 | 0.537326 |
| by_league | serie_a | market_calibration_bound159_expanded_depth2 | 60 | 34 | 0.940626 | 0.548187 |
| by_league | serie_a | market_calibration_bound159_expanded_depth2_market25 | 60 | 35 | 0.934595 | 0.545172 |
| by_league | serie_a | market_calibration_bound159_expanded_depth2_round94_25 | 60 | 35 | 0.917608 | 0.536840 |
| by_month | 2026-09 | market_calibration_bound159_compact_depth1 | 106 | 47 | 1.018410 | 0.612839 |
| by_month | 2026-09 | market_calibration_bound159_compact_depth1_market25 | 106 | 49 | 1.005121 | 0.602380 |
| by_month | 2026-09 | market_calibration_bound159_compact_depth1_round94_25 | 106 | 53 | 1.004556 | 0.601596 |
| by_month | 2026-09 | market_calibration_bound159_compact_depth2 | 106 | 47 | 1.022018 | 0.615332 |
| by_month | 2026-09 | market_calibration_bound159_compact_depth2_market25 | 106 | 49 | 1.005897 | 0.602807 |
| by_month | 2026-09 | market_calibration_bound159_compact_depth2_round94_25 | 106 | 53 | 1.005454 | 0.602084 |
| by_month | 2026-09 | market_calibration_bound159_expanded_depth1 | 106 | 49 | 1.018056 | 0.612033 |
| by_month | 2026-09 | market_calibration_bound159_expanded_depth1_market25 | 106 | 50 | 1.004634 | 0.601938 |
| by_month | 2026-09 | market_calibration_bound159_expanded_depth1_round94_25 | 106 | 53 | 1.004172 | 0.601097 |
| by_month | 2026-09 | market_calibration_bound159_expanded_depth2 | 106 | 47 | 1.012859 | 0.608737 |
| by_month | 2026-09 | market_calibration_bound159_expanded_depth2_market25 | 106 | 50 | 1.002703 | 0.600925 |
| by_month | 2026-09 | market_calibration_bound159_expanded_depth2_round94_25 | 106 | 53 | 1.001944 | 0.600081 |
| by_month | 2026-10 | market_calibration_bound159_compact_depth1 | 152 | 92 | 0.929739 | 0.547499 |
| by_month | 2026-10 | market_calibration_bound159_compact_depth1_market25 | 152 | 92 | 0.929458 | 0.546876 |
| by_month | 2026-10 | market_calibration_bound159_compact_depth1_round94_25 | 152 | 95 | 0.928036 | 0.546470 |
| by_month | 2026-10 | market_calibration_bound159_compact_depth2 | 152 | 90 | 0.934562 | 0.550597 |
| by_month | 2026-10 | market_calibration_bound159_compact_depth2_market25 | 152 | 91 | 0.930437 | 0.547484 |
| by_month | 2026-10 | market_calibration_bound159_compact_depth2_round94_25 | 152 | 94 | 0.929143 | 0.547230 |
| by_month | 2026-10 | market_calibration_bound159_expanded_depth1 | 152 | 93 | 0.927669 | 0.546467 |
| by_month | 2026-10 | market_calibration_bound159_expanded_depth1_market25 | 152 | 93 | 0.928824 | 0.546552 |
| by_month | 2026-10 | market_calibration_bound159_expanded_depth1_round94_25 | 152 | 95 | 0.927446 | 0.546233 |
| by_month | 2026-10 | market_calibration_bound159_expanded_depth2 | 152 | 91 | 0.930885 | 0.547592 |
| by_month | 2026-10 | market_calibration_bound159_expanded_depth2_market25 | 152 | 93 | 0.929397 | 0.546715 |
| by_month | 2026-10 | market_calibration_bound159_expanded_depth2_round94_25 | 152 | 94 | 0.928110 | 0.546555 |

| 模型 | 北京日 | 联赛 | 学习 | 分支 | 轮数 | 选轮上限 | 校准系数 | rho | 校准NLL | J |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| market_calibration_bound159_compact_depth1 | 2026-09-04 | la_liga | True | 0 | 80 | 0.276670175208 | 0.276670175208 | 0.125 | 0.416145969988 | 0.425714268219 |
| market_calibration_bound159_compact_depth1 | 2026-09-04 | la_liga | True | 1 | 40 | 0.0732887236286 | 0.0732887236286 | 0.125 | 0.556486639856 | 0.557158044482 |
| market_calibration_bound159_compact_depth2 | 2026-09-04 | la_liga | True | 0 | 80 | 0.359481005379 | 0.359481005379 | 0.125 | 0.388268782062 | 0.404422106216 |
| market_calibration_bound159_compact_depth2 | 2026-09-04 | la_liga | True | 1 | 20 | 0.102755063059 | 0.102755063059 | 0.125 | 0.556166465196 | 0.557486290569 |
| market_calibration_bound159_expanded_depth1 | 2026-09-04 | la_liga | True | 0 | 80 | 0.249626740611 | 0.249626740611 | 0.125 | 0.414624660351 | 0.422413849055 |
| market_calibration_bound159_expanded_depth1 | 2026-09-04 | la_liga | True | 1 | 10 | 0.0268820840509 | 0.0268820840509 | 0.125 | 0.559056092312 | 0.559146423117 |
| market_calibration_bound159_expanded_depth2 | 2026-09-04 | la_liga | True | 0 | 80 | 0.337170054046 | 0.337170054046 | 0.125 | 0.385477838267 | 0.399688293935 |
| market_calibration_bound159_expanded_depth2 | 2026-09-04 | la_liga | True | 1 | 10 | 0.0413490074708 | 0.0413490074708 | 0.125 | 0.558741142328 | 0.558954859881 |
| market_calibration_bound159_compact_depth1 | 2026-09-05 | la_liga | True | 0 | 80 | 0.312139964305 | 0.045188156336 | 0.111111111111 | 0.628799502231 | 0.629026387728 |
| market_calibration_bound159_compact_depth1 | 2026-09-05 | la_liga | True | 1 | 0 | 0 | 0 | 0.125 | 0.487585233494 | 0.487585233494 |
| market_calibration_bound159_compact_depth2 | 2026-09-05 | la_liga | True | 0 | 80 | 0.426115296816 | 0.338988647648 | 0.111111111111 | 0.60168296584 | 0.614451110644 |
| market_calibration_bound159_compact_depth2 | 2026-09-05 | la_liga | True | 1 | 20 | 0.00736096930971 | 0.00736096930971 | 0.125 | 0.486991835819 | 0.486998608802 |
| market_calibration_bound159_expanded_depth1 | 2026-09-05 | la_liga | True | 0 | 80 | 0.266812448668 | 0.20221862774 | 0.111111111111 | 0.619468567477 | 0.624012164522 |
| market_calibration_bound159_expanded_depth1 | 2026-09-05 | la_liga | True | 1 | 0 | 0 | 0 | 0.125 | 0.487585233494 | 0.487585233494 |
| market_calibration_bound159_expanded_depth2 | 2026-09-05 | la_liga | True | 0 | 80 | 0.273347404346 | 0.273347404346 | 0.111111111111 | 0.609472488547 | 0.617774577821 |
| market_calibration_bound159_expanded_depth2 | 2026-09-05 | la_liga | True | 1 | 0 | 0 | 0 | 0.125 | 0.487585233494 | 0.487585233494 |
| market_calibration_bound159_compact_depth1 | 2026-09-06 | la_liga | True | 0 | 80 | 0.337973118815 | 0.207171203553 | 0.0909090909091 | 0.51206852817 | 0.515970337951 |
| market_calibration_bound159_compact_depth1 | 2026-09-06 | la_liga | True | 1 | 5 | 0.00754295338722 | 0.00754295338722 | 0.1 | 0.777356688156 | 0.77736237777 |
| market_calibration_bound159_compact_depth2 | 2026-09-06 | la_liga | True | 0 | 80 | 0.458795289709 | 0.458795289709 | 0.0909090909091 | 0.475361435757 | 0.494497173744 |
| market_calibration_bound159_compact_depth2 | 2026-09-06 | la_liga | True | 1 | 20 | 0.0588336782859 | 0.0588336782859 | 0.1 | 0.769474060153 | 0.769820200323 |
| market_calibration_bound159_expanded_depth1 | 2026-09-06 | la_liga | True | 0 | 80 | 0.322281611256 | 0.322281611256 | 0.0909090909091 | 0.495893403452 | 0.505335715903 |
| market_calibration_bound159_expanded_depth1 | 2026-09-06 | la_liga | True | 1 | 10 | 0.00783970423284 | 0.00783970423284 | 0.1 | 0.777086628029 | 0.777092774125 |
| market_calibration_bound159_expanded_depth2 | 2026-09-06 | la_liga | True | 0 | 80 | 0.338758110487 | 0.338758110487 | 0.0909090909091 | 0.489801358666 | 0.500233818432 |
| market_calibration_bound159_expanded_depth2 | 2026-09-06 | la_liga | True | 1 | 5 | 0.0211292963061 | 0.0211292963061 | 0.1 | 0.776993860133 | 0.77703850485 |
| market_calibration_bound159_compact_depth1 | 2026-09-07 | la_liga | True | 0 | 80 | 0.288966678995 | 0.288966678995 | 0.0714285714286 | 0.405368248048 | 0.41133265816 |
| market_calibration_bound159_compact_depth1 | 2026-09-07 | la_liga | True | 1 | 80 | 0.126417569039 | 0.126417569039 | 0.0769230769231 | 0.812644574338 | 0.813873912935 |
| market_calibration_bound159_compact_depth2 | 2026-09-07 | la_liga | True | 0 | 80 | 0.427992607889 | 0.427992607889 | 0.0714285714286 | 0.375045017201 | 0.388129136659 |
| market_calibration_bound159_compact_depth2 | 2026-09-07 | la_liga | True | 1 | 20 | 0.159022240747 | 0.159022240747 | 0.0769230769231 | 0.821738220795 | 0.823683457183 |
| market_calibration_bound159_expanded_depth1 | 2026-09-07 | la_liga | True | 0 | 80 | 0.261379301539 | 0.261379301539 | 0.0714285714286 | 0.402971568031 | 0.40785150655 |
| market_calibration_bound159_expanded_depth1 | 2026-09-07 | la_liga | True | 1 | 20 | 0.0766978613066 | 0.0766978613066 | 0.0769230769231 | 0.830657536926 | 0.83111004169 |
| market_calibration_bound159_expanded_depth2 | 2026-09-07 | la_liga | True | 0 | 80 | 0.319467717916 | 0.319467717916 | 0.0714285714286 | 0.400038221947 | 0.407328195004 |
| market_calibration_bound159_expanded_depth2 | 2026-09-07 | la_liga | True | 1 | 10 | 0.0739860099799 | 0.0739860099799 | 0.0769230769231 | 0.835134963005 | 0.835556034518 |
| market_calibration_bound159_compact_depth1 | 2026-09-08 | la_liga | True | 0 | 80 | 0.325883991156 | 0.325883991156 | 0.0588235294118 | 0.560185223003 | 0.566432303926 |
| market_calibration_bound159_compact_depth1 | 2026-09-08 | la_liga | True | 1 | 80 | 0.16577696242 | 0.16577696242 | 0.0714285714286 | 0.820317473717 | 0.822280473808 |
| market_calibration_bound159_compact_depth2 | 2026-09-08 | la_liga | True | 0 | 80 | 0.482744388766 | 0.482744388766 | 0.0588235294118 | 0.543976868883 | 0.557685230347 |
| market_calibration_bound159_compact_depth2 | 2026-09-08 | la_liga | True | 1 | 20 | 0.150921895157 | 0.150921895157 | 0.0714285714286 | 0.838486397981 | 0.840113356441 |
| market_calibration_bound159_expanded_depth1 | 2026-09-08 | la_liga | True | 0 | 80 | 0.313127376821 | 0.313127376821 | 0.0588235294118 | 0.570092619045 | 0.575860192816 |
| market_calibration_bound159_expanded_depth1 | 2026-09-08 | la_liga | True | 1 | 20 | 0.0970282185901 | 0.0970282185901 | 0.0714285714286 | 0.846482689325 | 0.847155151839 |
| market_calibration_bound159_expanded_depth2 | 2026-09-08 | la_liga | True | 0 | 80 | 0.390629362322 | 0.230362420218 | 0.0588235294118 | 0.58735392554 | 0.590475504637 |
| market_calibration_bound159_expanded_depth2 | 2026-09-08 | la_liga | True | 1 | 20 | 0.068689601545 | 0.068689601545 | 0.0714285714286 | 0.849036541322 | 0.849373559991 |
| market_calibration_bound159_compact_depth1 | 2026-09-12 | la_liga | True | 0 | 80 | 0.329230506465 | 0.14962257718 | 0.0526315789474 | 0.616642681733 | 0.617820940449 |
| market_calibration_bound159_compact_depth1 | 2026-09-12 | la_liga | True | 1 | 80 | 0.162233385888 | 0.162233385888 | 0.0666666666667 | 0.792054444539 | 0.793809089305 |
| market_calibration_bound159_compact_depth2 | 2026-09-12 | la_liga | True | 0 | 80 | 0.481761853756 | 0.0558679397035 | 0.0526315789474 | 0.619155544382 | 0.619319819471 |
| market_calibration_bound159_compact_depth2 | 2026-09-12 | la_liga | True | 1 | 40 | 0.149003175151 | 0.149003175151 | 0.0666666666667 | 0.79719155686 | 0.798671686607 |
| market_calibration_bound159_expanded_depth1 | 2026-09-12 | la_liga | True | 0 | 80 | 0.323791416536 | 0.0631748312998 | 0.0526315789474 | 0.61905975237 | 0.619269808123 |
| market_calibration_bound159_expanded_depth1 | 2026-09-12 | la_liga | True | 1 | 20 | 0.10155267213 | 0.10155267213 | 0.0666666666667 | 0.803372254662 | 0.804059784343 |
| market_calibration_bound159_expanded_depth2 | 2026-09-12 | la_liga | True | 0 | 80 | 0.40887801757 | 0 | 0.0526315789474 | 0.61957260186 | 0.61957260186 |
| market_calibration_bound159_expanded_depth2 | 2026-09-12 | la_liga | True | 1 | 20 | 0.0901940243791 | 0.0901940243791 | 0.0666666666667 | 0.80380902341 | 0.804351354213 |
| market_calibration_bound159_compact_depth1 | 2026-09-12 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.503502462331 | 0.503502462331 |
| market_calibration_bound159_compact_depth1 | 2026-09-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.634658597068 | 0.634658597068 |
| market_calibration_bound159_compact_depth2 | 2026-09-12 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.503502462331 | 0.503502462331 |
| market_calibration_bound159_compact_depth2 | 2026-09-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.634658597068 | 0.634658597068 |
| market_calibration_bound159_expanded_depth1 | 2026-09-12 | ligue_1 | True | 0 | 80 | 0.0142507370537 | 0 | 0.125 | 0.503502462331 | 0.503502462331 |
| market_calibration_bound159_expanded_depth1 | 2026-09-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.634658597068 | 0.634658597068 |
| market_calibration_bound159_expanded_depth2 | 2026-09-12 | ligue_1 | True | 0 | 10 | 0.017583313807 | 0 | 0.125 | 0.503502462331 | 0.503502462331 |
| market_calibration_bound159_expanded_depth2 | 2026-09-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.634658597068 | 0.634658597068 |
| market_calibration_bound159_compact_depth1 | 2026-09-12 | premier_league | True | 0 | 80 | 0.0414067738042 | 0.0343772093355 | 0.125 | 0.664882298267 | 0.665030022332 |
| market_calibration_bound159_compact_depth1 | 2026-09-12 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.740281856071 | 0.740281856071 |
| market_calibration_bound159_compact_depth2 | 2026-09-12 | premier_league | True | 0 | 80 | 0.010280908311 | 0 | 0.125 | 0.66519875423 | 0.66519875423 |
| market_calibration_bound159_compact_depth2 | 2026-09-12 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.740281856071 | 0.740281856071 |
| market_calibration_bound159_expanded_depth1 | 2026-09-12 | premier_league | True | 0 | 5 | 0.0136602943528 | 0.0136602943528 | 0.125 | 0.664942823905 | 0.66496614936 |
| market_calibration_bound159_expanded_depth1 | 2026-09-12 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.740281856071 | 0.740281856071 |
| market_calibration_bound159_expanded_depth2 | 2026-09-12 | premier_league | True | 0 | 80 | 0.0797628976807 | 0.0797628976807 | 0.125 | 0.651869084604 | 0.652664349585 |
| market_calibration_bound159_expanded_depth2 | 2026-09-12 | premier_league | True | 1 | 5 | 0.0257521867428 | 0 | 0.125 | 0.740281856071 | 0.740281856071 |
| market_calibration_bound159_compact_depth1 | 2026-09-12 | serie_a | True | 0 | 20 | 0.00397555511185 | 0.00397555511185 | 0.125 | 0.422503211966 | 0.422505187596 |
| market_calibration_bound159_compact_depth1 | 2026-09-12 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.600043529131 | 0.600043529131 |
| market_calibration_bound159_compact_depth2 | 2026-09-12 | serie_a | True | 0 | 10 | 0.0558933971253 | 0.0295724558892 | 0.125 | 0.422362470899 | 0.422471787167 |
| market_calibration_bound159_compact_depth2 | 2026-09-12 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.600043529131 | 0.600043529131 |
| market_calibration_bound159_expanded_depth1 | 2026-09-12 | serie_a | True | 0 | 80 | 0.101240345613 | 0 | 0.125 | 0.422582077352 | 0.422582077352 |
| market_calibration_bound159_expanded_depth1 | 2026-09-12 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.600043529131 | 0.600043529131 |
| market_calibration_bound159_expanded_depth2 | 2026-09-12 | serie_a | True | 0 | 20 | 0.118177938075 | 0 | 0.125 | 0.422582077352 | 0.422582077352 |
| market_calibration_bound159_expanded_depth2 | 2026-09-12 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.600043529131 | 0.600043529131 |
| market_calibration_bound159_compact_depth1 | 2026-09-13 | la_liga | True | 0 | 80 | 0.228208335712 | 0.228208335712 | 0.047619047619 | 0.489551355687 | 0.492031310186 |
| market_calibration_bound159_compact_depth1 | 2026-09-13 | la_liga | True | 1 | 80 | 0.162233385888 | 0.162233385888 | 0.0555555555556 | 0.753995920807 | 0.755458124779 |
| market_calibration_bound159_compact_depth2 | 2026-09-13 | la_liga | True | 0 | 80 | 0.467328390999 | 0 | 0.047619047619 | 0.497177271198 | 0.497177271198 |
| market_calibration_bound159_compact_depth2 | 2026-09-13 | la_liga | True | 1 | 40 | 0.149003175151 | 0.149003175151 | 0.0555555555556 | 0.758459170236 | 0.759692611692 |
| market_calibration_bound159_expanded_depth1 | 2026-09-13 | la_liga | True | 0 | 80 | 0.267758287617 | 0.158455121788 | 0.047619047619 | 0.494298482262 | 0.49549410253 |
| market_calibration_bound159_expanded_depth1 | 2026-09-13 | la_liga | True | 1 | 20 | 0.10155267213 | 0.10155267213 | 0.0555555555556 | 0.759721322002 | 0.760294263403 |
| market_calibration_bound159_expanded_depth2 | 2026-09-13 | la_liga | True | 0 | 80 | 0.320829775607 | 0 | 0.047619047619 | 0.497177271198 | 0.497177271198 |
| market_calibration_bound159_expanded_depth2 | 2026-09-13 | la_liga | True | 1 | 20 | 0.0901940243791 | 0.0901940243791 | 0.0555555555556 | 0.760609384265 | 0.7610613266 |
| market_calibration_bound159_compact_depth1 | 2026-09-13 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.1 | 0.620150487086 | 0.620150487086 |
| market_calibration_bound159_compact_depth1 | 2026-09-13 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.111111111111 | 0.653315579449 | 0.653315579449 |
| market_calibration_bound159_compact_depth2 | 2026-09-13 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.1 | 0.620150487086 | 0.620150487086 |
| market_calibration_bound159_compact_depth2 | 2026-09-13 | ligue_1 | True | 1 | 10 | 0.000103488887232 | 0.000103488887232 | 0.111111111111 | 0.653312687268 | 0.653312688458 |
| market_calibration_bound159_expanded_depth1 | 2026-09-13 | ligue_1 | True | 0 | 5 | 0.00547367099086 | 0 | 0.1 | 0.620150487086 | 0.620150487086 |
| market_calibration_bound159_expanded_depth1 | 2026-09-13 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.111111111111 | 0.653315579449 | 0.653315579449 |
| market_calibration_bound159_expanded_depth2 | 2026-09-13 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.1 | 0.620150487086 | 0.620150487086 |
| market_calibration_bound159_expanded_depth2 | 2026-09-13 | ligue_1 | True | 1 | 5 | 0.00192325122396 | 0.00192325122396 | 0.111111111111 | 0.653255004944 | 0.653255415933 |
| market_calibration_bound159_compact_depth1 | 2026-09-13 | premier_league | True | 0 | 80 | 0.0768239771483 | 0.0768239771483 | 0.0769230769231 | 0.926330927793 | 0.926784921905 |
| market_calibration_bound159_compact_depth1 | 2026-09-13 | premier_league | True | 1 | 0 | 0 | 0 | 0.1 | 0.860181760102 | 0.860181760102 |
| market_calibration_bound159_compact_depth2 | 2026-09-13 | premier_league | True | 0 | 0 | 0 | 0 | 0.0769230769231 | 0.929364793466 | 0.929364793466 |
| market_calibration_bound159_compact_depth2 | 2026-09-13 | premier_league | True | 1 | 0 | 0 | 0 | 0.1 | 0.860181760102 | 0.860181760102 |
| market_calibration_bound159_expanded_depth1 | 2026-09-13 | premier_league | True | 0 | 80 | 0.0224161333447 | 0.0224161333447 | 0.0769230769231 | 0.927492891038 | 0.927531543579 |
| market_calibration_bound159_expanded_depth1 | 2026-09-13 | premier_league | True | 1 | 0 | 0 | 0 | 0.1 | 0.860181760102 | 0.860181760102 |
| market_calibration_bound159_expanded_depth2 | 2026-09-13 | premier_league | True | 0 | 80 | 0.13895671585 | 0.13895671585 | 0.0769230769231 | 0.903746299892 | 0.905231605191 |
| market_calibration_bound159_expanded_depth2 | 2026-09-13 | premier_league | True | 1 | 80 | 0.0423037691086 | 0.0423037691086 | 0.1 | 0.849567272398 | 0.849746233286 |
| market_calibration_bound159_compact_depth1 | 2026-09-13 | serie_a | True | 0 | 0 | 0 | 0 | 0.1 | 0.539912644018 | 0.539912644018 |
| market_calibration_bound159_compact_depth1 | 2026-09-13 | serie_a | True | 1 | 0 | 0 | 0 | 0.111111111111 | 0.661881989638 | 0.661881989638 |
| market_calibration_bound159_compact_depth2 | 2026-09-13 | serie_a | True | 0 | 10 | 0.050092366784 | 0.050092366784 | 0.1 | 0.53897601053 | 0.539226935051 |
| market_calibration_bound159_compact_depth2 | 2026-09-13 | serie_a | True | 1 | 0 | 0 | 0 | 0.111111111111 | 0.661881989638 | 0.661881989638 |
| market_calibration_bound159_expanded_depth1 | 2026-09-13 | serie_a | True | 0 | 0 | 0 | 0 | 0.1 | 0.539912644018 | 0.539912644018 |
| market_calibration_bound159_expanded_depth1 | 2026-09-13 | serie_a | True | 1 | 0 | 0 | 0 | 0.111111111111 | 0.661881989638 | 0.661881989638 |
| market_calibration_bound159_expanded_depth2 | 2026-09-13 | serie_a | True | 0 | 20 | 0.0499978986222 | 0.0499978986222 | 0.1 | 0.537597163838 | 0.537847142825 |
| market_calibration_bound159_expanded_depth2 | 2026-09-13 | serie_a | True | 1 | 0 | 0 | 0 | 0.111111111111 | 0.661881989638 | 0.661881989638 |
| market_calibration_bound159_compact_depth1 | 2026-09-14 | la_liga | True | 0 | 80 | 0.338880810984 | 0.338880810984 | 0.0434782608696 | 0.590101900969 | 0.595094953319 |
| market_calibration_bound159_compact_depth1 | 2026-09-14 | la_liga | True | 1 | 40 | 0.383230364016 | 0.142105033244 | 0.0555555555556 | 0.540004846007 | 0.541126726033 |
| market_calibration_bound159_compact_depth2 | 2026-09-14 | la_liga | True | 0 | 80 | 0.603958993393 | 0.252903426018 | 0.0434782608696 | 0.602367322998 | 0.605148198776 |
| market_calibration_bound159_compact_depth2 | 2026-09-14 | la_liga | True | 1 | 40 | 0.345033809765 | 0 | 0.0555555555556 | 0.542607606906 | 0.542607606906 |
| market_calibration_bound159_expanded_depth1 | 2026-09-14 | la_liga | True | 0 | 80 | 0.380488049596 | 0.380488049596 | 0.0434782608696 | 0.593335756341 | 0.599630154423 |
| market_calibration_bound159_expanded_depth1 | 2026-09-14 | la_liga | True | 1 | 40 | 0.348198587737 | 0.22019956068 | 0.0555555555556 | 0.535986769981 | 0.538680539232 |
| market_calibration_bound159_expanded_depth2 | 2026-09-14 | la_liga | True | 0 | 80 | 0.429818687956 | 0.248982633627 | 0.0434782608696 | 0.600758987484 | 0.603454307129 |
| market_calibration_bound159_expanded_depth2 | 2026-09-14 | la_liga | True | 1 | 20 | 0.23944660259 | 0.185000178526 | 0.0555555555556 | 0.538361893303 | 0.540263285862 |
| market_calibration_bound159_compact_depth1 | 2026-09-14 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0625 | 0.834554356682 | 0.834554356682 |
| market_calibration_bound159_compact_depth1 | 2026-09-14 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.0909090909091 | 0.607839332565 | 0.607839332565 |
| market_calibration_bound159_compact_depth2 | 2026-09-14 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0625 | 0.834554356682 | 0.834554356682 |
| market_calibration_bound159_compact_depth2 | 2026-09-14 | ligue_1 | True | 1 | 20 | 0.037147619657 | 0.037147619657 | 0.0909090909091 | 0.605846980871 | 0.605972430475 |
| market_calibration_bound159_expanded_depth1 | 2026-09-14 | ligue_1 | True | 0 | 5 | 0.0104938994675 | 0 | 0.0625 | 0.834554356682 | 0.834554356682 |
| market_calibration_bound159_expanded_depth1 | 2026-09-14 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.0909090909091 | 0.607839332565 | 0.607839332565 |
| market_calibration_bound159_expanded_depth2 | 2026-09-14 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0625 | 0.834554356682 | 0.834554356682 |
| market_calibration_bound159_expanded_depth2 | 2026-09-14 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.0909090909091 | 0.607839332565 | 0.607839332565 |
| market_calibration_bound159_compact_depth1 | 2026-09-14 | serie_a | True | 0 | 0 | 0 | 0 | 0.0769230769231 | 0.581527689235 | 0.581527689235 |
| market_calibration_bound159_compact_depth1 | 2026-09-14 | serie_a | True | 1 | 0 | 0 | 0 | 0.0909090909091 | 0.815667551344 | 0.815667551344 |
| market_calibration_bound159_compact_depth2 | 2026-09-14 | serie_a | True | 0 | 10 | 0.0566349620031 | 0.039430663615 | 0.0769230769231 | 0.581285717299 | 0.581405315548 |
| market_calibration_bound159_compact_depth2 | 2026-09-14 | serie_a | True | 1 | 0 | 0 | 0 | 0.0909090909091 | 0.815667551344 | 0.815667551344 |
| market_calibration_bound159_expanded_depth1 | 2026-09-14 | serie_a | True | 0 | 0 | 0 | 0 | 0.0769230769231 | 0.581527689235 | 0.581527689235 |
| market_calibration_bound159_expanded_depth1 | 2026-09-14 | serie_a | True | 1 | 0 | 0 | 0 | 0.0909090909091 | 0.815667551344 | 0.815667551344 |
| market_calibration_bound159_expanded_depth2 | 2026-09-14 | serie_a | True | 0 | 20 | 0.0427916977941 | 0.0427916977941 | 0.0769230769231 | 0.580624193704 | 0.580765049812 |
| market_calibration_bound159_expanded_depth2 | 2026-09-14 | serie_a | True | 1 | 0 | 0 | 0 | 0.0909090909091 | 0.815667551344 | 0.815667551344 |
| market_calibration_bound159_compact_depth1 | 2026-09-15 | la_liga | True | 0 | 80 | 0.463881624957 | 0.285249234625 | 0.0454545454545 | 0.696883360666 | 0.700581866387 |
| market_calibration_bound159_compact_depth1 | 2026-09-15 | la_liga | True | 1 | 80 | 0.578445531161 | 0 | 0.0625 | 0.455404198625 | 0.455404198625 |
| market_calibration_bound159_compact_depth2 | 2026-09-15 | la_liga | True | 0 | 80 | 0.732201994582 | 0 | 0.0454545454545 | 0.706892097603 | 0.706892097603 |
| market_calibration_bound159_compact_depth2 | 2026-09-15 | la_liga | True | 1 | 40 | 0.440640852508 | 0 | 0.0625 | 0.455404198625 | 0.455404198625 |
| market_calibration_bound159_expanded_depth1 | 2026-09-15 | la_liga | True | 0 | 80 | 0.468592292558 | 0.468592292558 | 0.0454545454545 | 0.672474998309 | 0.682455849975 |
| market_calibration_bound159_expanded_depth1 | 2026-09-15 | la_liga | True | 1 | 40 | 0.529651919813 | 0 | 0.0625 | 0.455404198625 | 0.455404198625 |
| market_calibration_bound159_expanded_depth2 | 2026-09-15 | la_liga | True | 0 | 80 | 0.471072259208 | 0.362301406683 | 0.0454545454545 | 0.68175505137 | 0.687721519974 |
| market_calibration_bound159_expanded_depth2 | 2026-09-15 | la_liga | True | 1 | 20 | 0.358462733017 | 0.0115339121141 | 0.0625 | 0.455386146563 | 0.455394461009 |
| market_calibration_bound159_compact_depth1 | 2026-09-15 | premier_league | True | 0 | 80 | 0.0740292878754 | 0 | 0.0588235294118 | 0.814976220526 | 0.814976220526 |
| market_calibration_bound159_compact_depth1 | 2026-09-15 | premier_league | True | 1 | 0 | 0 | 0 | 0.0769230769231 | 0.666010191142 | 0.666010191142 |
| market_calibration_bound159_compact_depth2 | 2026-09-15 | premier_league | True | 0 | 0 | 0 | 0 | 0.0588235294118 | 0.814976220526 | 0.814976220526 |
| market_calibration_bound159_compact_depth2 | 2026-09-15 | premier_league | True | 1 | 0 | 0 | 0 | 0.0769230769231 | 0.666010191142 | 0.666010191142 |
| market_calibration_bound159_expanded_depth1 | 2026-09-15 | premier_league | True | 0 | 5 | 0.00258455136685 | 0.00258455136685 | 0.0588235294118 | 0.814955122987 | 0.814955515923 |
| market_calibration_bound159_expanded_depth1 | 2026-09-15 | premier_league | True | 1 | 0 | 0 | 0 | 0.0769230769231 | 0.666010191142 | 0.666010191142 |
| market_calibration_bound159_expanded_depth2 | 2026-09-15 | premier_league | True | 0 | 80 | 0.0617540459992 | 0.0617540459992 | 0.0588235294118 | 0.813712209819 | 0.813936537007 |
| market_calibration_bound159_expanded_depth2 | 2026-09-15 | premier_league | True | 1 | 5 | 0.0326229942112 | 0.0326229942112 | 0.0769230769231 | 0.664591640573 | 0.664673506707 |
| market_calibration_bound159_compact_depth1 | 2026-09-15 | serie_a | True | 0 | 0 | 0 | 0 | 0.0666666666667 | 0.514798753226 | 0.514798753226 |
| market_calibration_bound159_compact_depth1 | 2026-09-15 | serie_a | True | 1 | 0 | 0 | 0 | 0.0769230769231 | 0.836400264418 | 0.836400264418 |
| market_calibration_bound159_compact_depth2 | 2026-09-15 | serie_a | True | 0 | 10 | 0.0304245671764 | 0.0304245671764 | 0.0666666666667 | 0.514215683485 | 0.514277393771 |
| market_calibration_bound159_compact_depth2 | 2026-09-15 | serie_a | True | 1 | 0 | 0 | 0 | 0.0769230769231 | 0.836400264418 | 0.836400264418 |
| market_calibration_bound159_expanded_depth1 | 2026-09-15 | serie_a | True | 0 | 0 | 0 | 0 | 0.0666666666667 | 0.514798753226 | 0.514798753226 |
| market_calibration_bound159_expanded_depth1 | 2026-09-15 | serie_a | True | 1 | 10 | 0.00346793902102 | 0.00346793902102 | 0.0769230769231 | 0.836372836966 | 0.836373762089 |
| market_calibration_bound159_expanded_depth2 | 2026-09-15 | serie_a | True | 0 | 5 | 0.0139629658077 | 0.0139629658077 | 0.0666666666667 | 0.514522754387 | 0.514535752015 |
| market_calibration_bound159_expanded_depth2 | 2026-09-15 | serie_a | True | 1 | 0 | 0 | 0 | 0.0769230769231 | 0.836400264418 | 0.836400264418 |
| market_calibration_bound159_compact_depth1 | 2026-09-16 | la_liga | True | 0 | 80 | 0.688966200983 | 0.124580429154 | 0.05 | 0.607316885392 | 0.608092899558 |
| market_calibration_bound159_compact_depth1 | 2026-09-16 | la_liga | True | 1 | 80 | 0.665631661651 | 0 | 0.0625 | 0.518179794029 | 0.518179794029 |
| market_calibration_bound159_compact_depth2 | 2026-09-16 | la_liga | True | 0 | 80 | 0.844332706112 | 0 | 0.05 | 0.609432016796 | 0.609432016796 |
| market_calibration_bound159_compact_depth2 | 2026-09-16 | la_liga | True | 1 | 40 | 0.55158075824 | 0 | 0.0625 | 0.518179794029 | 0.518179794029 |
| market_calibration_bound159_expanded_depth1 | 2026-09-16 | la_liga | True | 0 | 80 | 0.532256369952 | 0.529555595909 | 0.05 | 0.568329959502 | 0.58235141596 |
| market_calibration_bound159_expanded_depth1 | 2026-09-16 | la_liga | True | 1 | 40 | 0.634426358968 | 0 | 0.0625 | 0.518179794029 | 0.518179794029 |
| market_calibration_bound159_expanded_depth2 | 2026-09-16 | la_liga | True | 0 | 80 | 0.389621904162 | 0.389621904162 | 0.05 | 0.569841483774 | 0.577431745184 |
| market_calibration_bound159_expanded_depth2 | 2026-09-16 | la_liga | True | 1 | 20 | 0.455644558231 | 0.0482326121628 | 0.0625 | 0.517860869859 | 0.518006268914 |
| market_calibration_bound159_compact_depth1 | 2026-09-17 | la_liga | True | 0 | 80 | 0.319280251186 | 0.319280251186 | 0.047619047619 | 0.493627488157 | 0.4984817681 |
| market_calibration_bound159_compact_depth1 | 2026-09-17 | la_liga | True | 1 | 80 | 0.39710591658 | 0 | 0.0555555555556 | 0.582019153487 | 0.582019153487 |
| market_calibration_bound159_compact_depth2 | 2026-09-17 | la_liga | True | 0 | 80 | 0.380801157161 | 0.254010200824 | 0.047619047619 | 0.506725170622 | 0.509797607866 |
| market_calibration_bound159_compact_depth2 | 2026-09-17 | la_liga | True | 1 | 40 | 0.380284411924 | 0 | 0.0555555555556 | 0.582019153487 | 0.582019153487 |
| market_calibration_bound159_expanded_depth1 | 2026-09-17 | la_liga | True | 0 | 80 | 0.235233620686 | 0.235233620686 | 0.047619047619 | 0.489068285927 | 0.491703279085 |
| market_calibration_bound159_expanded_depth1 | 2026-09-17 | la_liga | True | 1 | 40 | 0.418069807794 | 0.418069807794 | 0.0555555555556 | 0.552893848085 | 0.562603979429 |
| market_calibration_bound159_expanded_depth2 | 2026-09-17 | la_liga | True | 0 | 80 | 0.1265651112 | 0.1265651112 | 0.047619047619 | 0.497671334006 | 0.498434130548 |
| market_calibration_bound159_expanded_depth2 | 2026-09-17 | la_liga | True | 1 | 20 | 0.30354597402 | 0.30354597402 | 0.0555555555556 | 0.559896776402 | 0.565015674088 |
| market_calibration_bound159_compact_depth1 | 2026-09-18 | la_liga | True | 0 | 80 | 0.281595902391 | 0.281595902391 | 0.047619047619 | 0.470702476286 | 0.474478488297 |
| market_calibration_bound159_compact_depth1 | 2026-09-18 | la_liga | True | 1 | 40 | 0.530311435321 | 0 | 0.0555555555556 | 0.475478170985 | 0.475478170985 |
| market_calibration_bound159_compact_depth2 | 2026-09-18 | la_liga | True | 0 | 80 | 0.253380374329 | 0.253380374329 | 0.047619047619 | 0.475642614268 | 0.478699833987 |
| market_calibration_bound159_compact_depth2 | 2026-09-18 | la_liga | True | 1 | 40 | 0.375838658375 | 0.073053962398 | 0.0555555555556 | 0.474811905693 | 0.475108399105 |
| market_calibration_bound159_expanded_depth1 | 2026-09-18 | la_liga | True | 0 | 80 | 0.228093345077 | 0.228093345077 | 0.047619047619 | 0.463234499613 | 0.465711955521 |
| market_calibration_bound159_expanded_depth1 | 2026-09-18 | la_liga | True | 1 | 40 | 0.537175002191 | 0.502224587976 | 0.0555555555556 | 0.444825250101 | 0.458838002144 |
| market_calibration_bound159_expanded_depth2 | 2026-09-18 | la_liga | True | 0 | 80 | 0.148730153807 | 0.148730153807 | 0.047619047619 | 0.468746135984 | 0.469799500681 |
| market_calibration_bound159_expanded_depth2 | 2026-09-18 | la_liga | True | 1 | 20 | 0.433162835252 | 0.433162835252 | 0.0555555555556 | 0.449537101723 | 0.459960992936 |
| market_calibration_bound159_compact_depth1 | 2026-09-19 | bundesliga | True | 0 | 80 | 0.196113447208 | 0 | 0.125 | 0.537186706488 | 0.537186706488 |
| market_calibration_bound159_compact_depth1 | 2026-09-19 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.567824748616 | 0.567824748616 |
| market_calibration_bound159_compact_depth2 | 2026-09-19 | bundesliga | True | 0 | 80 | 0.265969693184 | 0 | 0.125 | 0.537186706488 | 0.537186706488 |
| market_calibration_bound159_compact_depth2 | 2026-09-19 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.567824748616 | 0.567824748616 |
| market_calibration_bound159_expanded_depth1 | 2026-09-19 | bundesliga | True | 0 | 80 | 0.131682655581 | 0.0069374579487 | 0.125 | 0.537172973652 | 0.537178989692 |
| market_calibration_bound159_expanded_depth1 | 2026-09-19 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.567824748616 | 0.567824748616 |
| market_calibration_bound159_expanded_depth2 | 2026-09-19 | bundesliga | True | 0 | 80 | 0.171409908958 | 0 | 0.125 | 0.537186706488 | 0.537186706488 |
| market_calibration_bound159_expanded_depth2 | 2026-09-19 | bundesliga | True | 1 | 80 | 0.00912696935146 | 0 | 0.125 | 0.567824748616 | 0.567824748616 |
| market_calibration_bound159_compact_depth1 | 2026-09-19 | la_liga | True | 0 | 80 | 0.54633652341 | 0 | 0.0526315789474 | 0.333856081073 | 0.333856081073 |
| market_calibration_bound159_compact_depth1 | 2026-09-19 | la_liga | True | 1 | 40 | 0.443344739866 | 0 | 0.0555555555556 | 0.527609978892 | 0.527609978892 |
| market_calibration_bound159_compact_depth2 | 2026-09-19 | la_liga | True | 0 | 80 | 0.497252914222 | 0 | 0.0526315789474 | 0.333856081073 | 0.333856081073 |
| market_calibration_bound159_compact_depth2 | 2026-09-19 | la_liga | True | 1 | 40 | 0.310261768625 | 0 | 0.0555555555556 | 0.527609978892 | 0.527609978892 |
| market_calibration_bound159_expanded_depth1 | 2026-09-19 | la_liga | True | 0 | 80 | 0.499141714089 | 0.372129283604 | 0.0526315789474 | 0.3153272136 | 0.322615645374 |
| market_calibration_bound159_expanded_depth1 | 2026-09-19 | la_liga | True | 1 | 40 | 0.448233016052 | 0.436852587354 | 0.0555555555556 | 0.503927589476 | 0.514529821869 |
| market_calibration_bound159_expanded_depth2 | 2026-09-19 | la_liga | True | 0 | 80 | 0.368008132558 | 0.329877692624 | 0.0526315789474 | 0.317917653974 | 0.323644985137 |
| market_calibration_bound159_expanded_depth2 | 2026-09-19 | la_liga | True | 1 | 20 | 0.345648628032 | 0.345648628032 | 0.0555555555556 | 0.506443627646 | 0.513081015094 |
| market_calibration_bound159_compact_depth1 | 2026-09-19 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0588235294118 | 0.798995044277 | 0.798995044277 |
| market_calibration_bound159_compact_depth1 | 2026-09-19 | ligue_1 | True | 1 | 10 | 0.00491926120359 | 0 | 0.0833333333333 | 0.541051486294 | 0.541051486294 |
| market_calibration_bound159_compact_depth2 | 2026-09-19 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0588235294118 | 0.798995044277 | 0.798995044277 |
| market_calibration_bound159_compact_depth2 | 2026-09-19 | ligue_1 | True | 1 | 20 | 0.0801106019108 | 0.0801106019108 | 0.0833333333333 | 0.538883261001 | 0.539418070045 |
| market_calibration_bound159_expanded_depth1 | 2026-09-19 | ligue_1 | True | 0 | 5 | 0.012806613274 | 0 | 0.0588235294118 | 0.798995044277 | 0.798995044277 |
| market_calibration_bound159_expanded_depth1 | 2026-09-19 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.0833333333333 | 0.541051486294 | 0.541051486294 |
| market_calibration_bound159_expanded_depth2 | 2026-09-19 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0588235294118 | 0.798995044277 | 0.798995044277 |
| market_calibration_bound159_expanded_depth2 | 2026-09-19 | ligue_1 | True | 1 | 5 | 0.00554651001031 | 0.00554651001031 | 0.0833333333333 | 0.540980867642 | 0.540983431289 |
| market_calibration_bound159_compact_depth1 | 2026-09-19 | premier_league | True | 0 | 80 | 0.119464748657 | 0 | 0.0555555555556 | 0.789604783276 | 0.789604783276 |
| market_calibration_bound159_compact_depth1 | 2026-09-19 | premier_league | True | 1 | 0 | 0 | 0 | 0.0714285714286 | 0.675259504588 | 0.675259504588 |
| market_calibration_bound159_compact_depth2 | 2026-09-19 | premier_league | True | 0 | 0 | 0 | 0 | 0.0555555555556 | 0.789604783276 | 0.789604783276 |
| market_calibration_bound159_compact_depth2 | 2026-09-19 | premier_league | True | 1 | 0 | 0 | 0 | 0.0714285714286 | 0.675259504588 | 0.675259504588 |
| market_calibration_bound159_expanded_depth1 | 2026-09-19 | premier_league | True | 0 | 5 | 0.0145489772187 | 0.0145489772187 | 0.0555555555556 | 0.789532770083 | 0.78954452968 |
| market_calibration_bound159_expanded_depth1 | 2026-09-19 | premier_league | True | 1 | 80 | 0.00515797080966 | 0.00515797080966 | 0.0714285714286 | 0.674879954974 | 0.674881855307 |
| market_calibration_bound159_expanded_depth2 | 2026-09-19 | premier_league | True | 0 | 80 | 0.0861349081953 | 0.0824774830807 | 0.0555555555556 | 0.788050268233 | 0.788428186856 |
| market_calibration_bound159_expanded_depth2 | 2026-09-19 | premier_league | True | 1 | 40 | 0.0604324877856 | 0.0604324877856 | 0.0714285714286 | 0.667276022249 | 0.667536885505 |
| market_calibration_bound159_compact_depth1 | 2026-09-19 | serie_a | True | 0 | 0 | 0 | 0 | 0.0555555555556 | 0.437636617996 | 0.437636617996 |
| market_calibration_bound159_compact_depth1 | 2026-09-19 | serie_a | True | 1 | 0 | 0 | 0 | 0.0625 | 0.620928196799 | 0.620928196799 |
| market_calibration_bound159_compact_depth2 | 2026-09-19 | serie_a | True | 0 | 10 | 0.0293247999183 | 0.0293247999183 | 0.0555555555556 | 0.437034316127 | 0.437082090788 |
| market_calibration_bound159_compact_depth2 | 2026-09-19 | serie_a | True | 1 | 0 | 0 | 0 | 0.0625 | 0.620928196799 | 0.620928196799 |
| market_calibration_bound159_expanded_depth1 | 2026-09-19 | serie_a | True | 0 | 0 | 0 | 0 | 0.0555555555556 | 0.437636617996 | 0.437636617996 |
| market_calibration_bound159_expanded_depth1 | 2026-09-19 | serie_a | True | 1 | 0 | 0 | 0 | 0.0625 | 0.620928196799 | 0.620928196799 |
| market_calibration_bound159_expanded_depth2 | 2026-09-19 | serie_a | True | 0 | 5 | 0.00900259792004 | 0.00900259792004 | 0.0555555555556 | 0.437480145588 | 0.437484648186 |
| market_calibration_bound159_expanded_depth2 | 2026-09-19 | serie_a | True | 1 | 0 | 0 | 0 | 0.0625 | 0.620928196799 | 0.620928196799 |
| market_calibration_bound159_compact_depth1 | 2026-09-20 | bundesliga | True | 0 | 80 | 0.118590080762 | 0 | 0.0769230769231 | 0.467332658827 | 0.467332658827 |
| market_calibration_bound159_compact_depth1 | 2026-09-20 | bundesliga | True | 1 | 80 | 0.00797628567759 | 0 | 0.0833333333333 | 0.515168906767 | 0.515168906767 |
| market_calibration_bound159_compact_depth2 | 2026-09-20 | bundesliga | True | 0 | 80 | 0.135479788329 | 0 | 0.0769230769231 | 0.467332658827 | 0.467332658827 |
| market_calibration_bound159_compact_depth2 | 2026-09-20 | bundesliga | True | 1 | 0 | 0 | 0 | 0.0833333333333 | 0.515168906767 | 0.515168906767 |
| market_calibration_bound159_expanded_depth1 | 2026-09-20 | bundesliga | True | 0 | 80 | 0.171661536178 | 0 | 0.0769230769231 | 0.467332658827 | 0.467332658827 |
| market_calibration_bound159_expanded_depth1 | 2026-09-20 | bundesliga | True | 1 | 80 | 0.00420639954369 | 0.00420639954369 | 0.0833333333333 | 0.514887231256 | 0.514888705739 |
| market_calibration_bound159_expanded_depth2 | 2026-09-20 | bundesliga | True | 0 | 80 | 0.143253540035 | 0 | 0.0769230769231 | 0.467332658827 | 0.467332658827 |
| market_calibration_bound159_expanded_depth2 | 2026-09-20 | bundesliga | True | 1 | 80 | 0.0427012999796 | 0.0427012999796 | 0.0833333333333 | 0.51058885441 | 0.510740804495 |
| market_calibration_bound159_compact_depth1 | 2026-09-20 | la_liga | True | 0 | 80 | 0.499495147053 | 0.0645287891887 | 0.05 | 0.435424595329 | 0.435632793561 |
| market_calibration_bound159_compact_depth1 | 2026-09-20 | la_liga | True | 1 | 40 | 0.429508868995 | 0 | 0.0555555555556 | 0.602626129769 | 0.602626129769 |
| market_calibration_bound159_compact_depth2 | 2026-09-20 | la_liga | True | 0 | 80 | 0.35331015734 | 0.0706445786969 | 0.05 | 0.435322048131 | 0.435571580956 |
| market_calibration_bound159_compact_depth2 | 2026-09-20 | la_liga | True | 1 | 40 | 0.342517501693 | 0 | 0.0555555555556 | 0.602626129769 | 0.602626129769 |
| market_calibration_bound159_expanded_depth1 | 2026-09-20 | la_liga | True | 0 | 80 | 0.65656022691 | 0 | 0.05 | 0.435865167942 | 0.435865167942 |
| market_calibration_bound159_expanded_depth1 | 2026-09-20 | la_liga | True | 1 | 40 | 0.457688809135 | 0.211365340074 | 0.0555555555556 | 0.596934824446 | 0.599416785946 |
| market_calibration_bound159_expanded_depth2 | 2026-09-20 | la_liga | True | 0 | 80 | 0.488686175676 | 0 | 0.05 | 0.435865167942 | 0.435865167942 |
| market_calibration_bound159_expanded_depth2 | 2026-09-20 | la_liga | True | 1 | 20 | 0.383106926753 | 0.288587154279 | 0.0555555555556 | 0.592405298561 | 0.597032106651 |
| market_calibration_bound159_compact_depth1 | 2026-09-20 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0526315789474 | 0.735441736624 | 0.735441736624 |
| market_calibration_bound159_compact_depth1 | 2026-09-20 | ligue_1 | True | 1 | 80 | 0.0213478581252 | 0.0213478581252 | 0.0714285714286 | 0.500568451317 | 0.500601003535 |
| market_calibration_bound159_compact_depth2 | 2026-09-20 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0526315789474 | 0.735441736624 | 0.735441736624 |
| market_calibration_bound159_compact_depth2 | 2026-09-20 | ligue_1 | True | 1 | 20 | 0.104976449177 | 0.104976449177 | 0.0714285714286 | 0.495286964864 | 0.496074111641 |
| market_calibration_bound159_expanded_depth1 | 2026-09-20 | ligue_1 | True | 0 | 5 | 0.0163635519196 | 0 | 0.0526315789474 | 0.735441736624 | 0.735441736624 |
| market_calibration_bound159_expanded_depth1 | 2026-09-20 | ligue_1 | True | 1 | 5 | 0.00225338686464 | 0.00225338686464 | 0.0714285714286 | 0.501442805241 | 0.501443167938 |
| market_calibration_bound159_expanded_depth2 | 2026-09-20 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0526315789474 | 0.735441736624 | 0.735441736624 |
| market_calibration_bound159_expanded_depth2 | 2026-09-20 | ligue_1 | True | 1 | 20 | 0.0197437087084 | 0.0197437087084 | 0.0714285714286 | 0.501159626959 | 0.501187470818 |
| market_calibration_bound159_compact_depth1 | 2026-09-20 | premier_league | True | 0 | 80 | 0.0575304045267 | 0 | 0.0434782608696 | 0.63212618721 | 0.63212618721 |
| market_calibration_bound159_compact_depth1 | 2026-09-20 | premier_league | True | 1 | 0 | 0 | 0 | 0.0526315789474 | 0.706806359268 | 0.706806359268 |
| market_calibration_bound159_compact_depth2 | 2026-09-20 | premier_league | True | 0 | 0 | 0 | 0 | 0.0434782608696 | 0.63212618721 | 0.63212618721 |
| market_calibration_bound159_compact_depth2 | 2026-09-20 | premier_league | True | 1 | 0 | 0 | 0 | 0.0526315789474 | 0.706806359268 | 0.706806359268 |
| market_calibration_bound159_expanded_depth1 | 2026-09-20 | premier_league | True | 0 | 5 | 0.0160976309403 | 0 | 0.0434782608696 | 0.63212618721 | 0.63212618721 |
| market_calibration_bound159_expanded_depth1 | 2026-09-20 | premier_league | True | 1 | 80 | 0.00515797080966 | 0 | 0.0526315789474 | 0.706806359268 | 0.706806359268 |
| market_calibration_bound159_expanded_depth2 | 2026-09-20 | premier_league | True | 0 | 80 | 0.124178945361 | 0 | 0.0434782608696 | 0.63212618721 | 0.63212618721 |
| market_calibration_bound159_expanded_depth2 | 2026-09-20 | premier_league | True | 1 | 40 | 0.0604324877856 | 0.0604324877856 | 0.0526315789474 | 0.705846318342 | 0.706038533373 |
| market_calibration_bound159_compact_depth1 | 2026-09-20 | serie_a | True | 0 | 0 | 0 | 0 | 0.047619047619 | 0.50320918473 | 0.50320918473 |
| market_calibration_bound159_compact_depth1 | 2026-09-20 | serie_a | True | 1 | 0 | 0 | 0 | 0.0555555555556 | 0.65943491067 | 0.65943491067 |
| market_calibration_bound159_compact_depth2 | 2026-09-20 | serie_a | True | 0 | 0 | 0 | 0 | 0.047619047619 | 0.50320918473 | 0.50320918473 |
| market_calibration_bound159_compact_depth2 | 2026-09-20 | serie_a | True | 1 | 0 | 0 | 0 | 0.0555555555556 | 0.65943491067 | 0.65943491067 |
| market_calibration_bound159_expanded_depth1 | 2026-09-20 | serie_a | True | 0 | 0 | 0 | 0 | 0.047619047619 | 0.50320918473 | 0.50320918473 |
| market_calibration_bound159_expanded_depth1 | 2026-09-20 | serie_a | True | 1 | 10 | 0.0249100003731 | 0.0249100003731 | 0.0555555555556 | 0.6589386314 | 0.658973104074 |
| market_calibration_bound159_expanded_depth2 | 2026-09-20 | serie_a | True | 0 | 0 | 0 | 0 | 0.047619047619 | 0.50320918473 | 0.50320918473 |
| market_calibration_bound159_expanded_depth2 | 2026-09-20 | serie_a | True | 1 | 0 | 0 | 0 | 0.0555555555556 | 0.65943491067 | 0.65943491067 |
| market_calibration_bound159_compact_depth1 | 2026-09-21 | bundesliga | True | 0 | 80 | 0.0963069330207 | 0 | 0.0625 | 0.533059126969 | 0.533059126969 |
| market_calibration_bound159_compact_depth1 | 2026-09-21 | bundesliga | True | 1 | 0 | 0 | 0 | 0.0714285714286 | 0.541636265707 | 0.541636265707 |
| market_calibration_bound159_compact_depth2 | 2026-09-21 | bundesliga | True | 0 | 80 | 0.127033351567 | 0 | 0.0625 | 0.533059126969 | 0.533059126969 |
| market_calibration_bound159_compact_depth2 | 2026-09-21 | bundesliga | True | 1 | 0 | 0 | 0 | 0.0714285714286 | 0.541636265707 | 0.541636265707 |
| market_calibration_bound159_expanded_depth1 | 2026-09-21 | bundesliga | True | 0 | 80 | 0.11607596207 | 0 | 0.0625 | 0.533059126969 | 0.533059126969 |
| market_calibration_bound159_expanded_depth1 | 2026-09-21 | bundesliga | True | 1 | 0 | 0 | 0 | 0.0714285714286 | 0.541636265707 | 0.541636265707 |
| market_calibration_bound159_expanded_depth2 | 2026-09-21 | bundesliga | True | 0 | 80 | 0.080759582003 | 0 | 0.0625 | 0.533059126969 | 0.533059126969 |
| market_calibration_bound159_expanded_depth2 | 2026-09-21 | bundesliga | True | 1 | 0 | 0 | 0 | 0.0714285714286 | 0.541636265707 | 0.541636265707 |
| market_calibration_bound159_compact_depth1 | 2026-09-21 | la_liga | True | 0 | 80 | 0.562065658734 | 0.00980259761245 | 0.0434782608696 | 0.403510420927 | 0.403514598793 |
| market_calibration_bound159_compact_depth1 | 2026-09-21 | la_liga | True | 1 | 40 | 0.47322888927 | 0 | 0.047619047619 | 0.529121863664 | 0.529121863664 |
| market_calibration_bound159_compact_depth2 | 2026-09-21 | la_liga | True | 0 | 80 | 0.38298972995 | 0 | 0.0434782608696 | 0.403519304193 | 0.403519304193 |
| market_calibration_bound159_compact_depth2 | 2026-09-21 | la_liga | True | 1 | 40 | 0.33457802627 | 0.15087308519 | 0.047619047619 | 0.526581076373 | 0.527665013889 |
| market_calibration_bound159_expanded_depth1 | 2026-09-21 | la_liga | True | 0 | 80 | 0.703683577376 | 0 | 0.0434782608696 | 0.403519304193 | 0.403519304193 |
| market_calibration_bound159_expanded_depth1 | 2026-09-21 | la_liga | True | 1 | 40 | 0.552128291346 | 0 | 0.047619047619 | 0.529121863664 | 0.529121863664 |
| market_calibration_bound159_expanded_depth2 | 2026-09-21 | la_liga | True | 0 | 80 | 0.522408631353 | 0 | 0.0434782608696 | 0.403519304193 | 0.403519304193 |
| market_calibration_bound159_expanded_depth2 | 2026-09-21 | la_liga | True | 1 | 20 | 0.48911981715 | 0 | 0.047619047619 | 0.529121863664 | 0.529121863664 |
| market_calibration_bound159_compact_depth1 | 2026-09-21 | ligue_1 | True | 0 | 80 | 0.0102228904467 | 0 | 0.04 | 0.59580245577 | 0.59580245577 |
| market_calibration_bound159_compact_depth1 | 2026-09-21 | ligue_1 | True | 1 | 20 | 0.013435749531 | 0.013435749531 | 0.05 | 0.510357471611 | 0.510366497579 |
| market_calibration_bound159_compact_depth2 | 2026-09-21 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.04 | 0.59580245577 | 0.59580245577 |
| market_calibration_bound159_compact_depth2 | 2026-09-21 | ligue_1 | True | 1 | 20 | 0.109203550173 | 0.109203550173 | 0.05 | 0.50214980754 | 0.502746078309 |
| market_calibration_bound159_expanded_depth1 | 2026-09-21 | ligue_1 | True | 0 | 5 | 0.0452722776921 | 0 | 0.04 | 0.59580245577 | 0.59580245577 |
| market_calibration_bound159_expanded_depth1 | 2026-09-21 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.05 | 0.511326006597 | 0.511326006597 |
| market_calibration_bound159_expanded_depth2 | 2026-09-21 | ligue_1 | True | 0 | 10 | 0.0157194914107 | 0 | 0.04 | 0.59580245577 | 0.59580245577 |
| market_calibration_bound159_expanded_depth2 | 2026-09-21 | ligue_1 | True | 1 | 20 | 0.0438737071636 | 0.0438737071636 | 0.05 | 0.50922819145 | 0.509324436559 |
| market_calibration_bound159_compact_depth1 | 2026-09-21 | serie_a | True | 0 | 20 | 0.0505855870576 | 0 | 0.0416666666667 | 0.528129170832 | 0.528129170832 |
| market_calibration_bound159_compact_depth1 | 2026-09-21 | serie_a | True | 1 | 20 | 0.0522890402264 | 0.0522890402264 | 0.05 | 0.723990005066 | 0.724126712252 |
| market_calibration_bound159_compact_depth2 | 2026-09-21 | serie_a | True | 0 | 10 | 0.0185538133436 | 0.0138748834953 | 0.0416666666667 | 0.528112322297 | 0.528120343647 |
| market_calibration_bound159_compact_depth2 | 2026-09-21 | serie_a | True | 1 | 20 | 0.0588857667178 | 0.0588857667178 | 0.05 | 0.719984438549 | 0.720157815225 |
| market_calibration_bound159_expanded_depth1 | 2026-09-21 | serie_a | True | 0 | 0 | 0 | 0 | 0.0416666666667 | 0.528129170832 | 0.528129170832 |
| market_calibration_bound159_expanded_depth1 | 2026-09-21 | serie_a | True | 1 | 0 | 0 | 0 | 0.05 | 0.726868375364 | 0.726868375364 |
| market_calibration_bound159_expanded_depth2 | 2026-09-21 | serie_a | True | 0 | 5 | 0.0520599301993 | 0.0209572402213 | 0.0416666666667 | 0.528092401741 | 0.528110701988 |
| market_calibration_bound159_expanded_depth2 | 2026-09-21 | serie_a | True | 1 | 0 | 0 | 0 | 0.05 | 0.726868375364 | 0.726868375364 |
| market_calibration_bound159_compact_depth1 | 2026-10-10 | bundesliga | True | 0 | 40 | 0.0640704712821 | 0 | 0.0588235294118 | 0.519153399141 | 0.519153399141 |
| market_calibration_bound159_compact_depth1 | 2026-10-10 | bundesliga | True | 1 | 80 | 0.0822664580722 | 0 | 0.0666666666667 | 0.619766494093 | 0.619766494093 |
| market_calibration_bound159_compact_depth2 | 2026-10-10 | bundesliga | True | 0 | 40 | 0.0832858694486 | 0 | 0.0588235294118 | 0.519153399141 | 0.519153399141 |
| market_calibration_bound159_compact_depth2 | 2026-10-10 | bundesliga | True | 1 | 40 | 0.0510068520087 | 0 | 0.0666666666667 | 0.619766494093 | 0.619766494093 |
| market_calibration_bound159_expanded_depth1 | 2026-10-10 | bundesliga | True | 0 | 80 | 0.0932879019643 | 0 | 0.0588235294118 | 0.519153399141 | 0.519153399141 |
| market_calibration_bound159_expanded_depth1 | 2026-10-10 | bundesliga | True | 1 | 5 | 0.00305367365926 | 0.00305367365926 | 0.0666666666667 | 0.619700666933 | 0.619701288594 |
| market_calibration_bound159_expanded_depth2 | 2026-10-10 | bundesliga | True | 0 | 40 | 0.0788009447704 | 0 | 0.0588235294118 | 0.519153399141 | 0.519153399141 |
| market_calibration_bound159_expanded_depth2 | 2026-10-10 | bundesliga | True | 1 | 80 | 0.0540939538042 | 0.0540939538042 | 0.0666666666667 | 0.609972237825 | 0.610167314881 |
| market_calibration_bound159_compact_depth1 | 2026-10-10 | la_liga | True | 0 | 80 | 0.548243863922 | 0.273228541441 | 0.0434782608696 | 0.473386743743 | 0.476632562693 |
| market_calibration_bound159_compact_depth1 | 2026-10-10 | la_liga | True | 1 | 40 | 0.426541681181 | 0 | 0.05 | 0.468615984644 | 0.468615984644 |
| market_calibration_bound159_compact_depth2 | 2026-10-10 | la_liga | True | 0 | 80 | 0.378653904557 | 0.36957147312 | 0.0434782608696 | 0.465856344616 | 0.471794739127 |
| market_calibration_bound159_compact_depth2 | 2026-10-10 | la_liga | True | 1 | 20 | 0.335139509948 | 0 | 0.05 | 0.468615984644 | 0.468615984644 |
| market_calibration_bound159_expanded_depth1 | 2026-10-10 | la_liga | True | 0 | 80 | 0.627256947138 | 0 | 0.0434782608696 | 0.480688758663 | 0.480688758663 |
| market_calibration_bound159_expanded_depth1 | 2026-10-10 | la_liga | True | 1 | 40 | 0.65719268524 | 0 | 0.05 | 0.468615984644 | 0.468615984644 |
| market_calibration_bound159_expanded_depth2 | 2026-10-10 | la_liga | True | 0 | 80 | 0.459184611232 | 0 | 0.0434782608696 | 0.480688758663 | 0.480688758663 |
| market_calibration_bound159_expanded_depth2 | 2026-10-10 | la_liga | True | 1 | 20 | 0.640772556935 | 0 | 0.05 | 0.468615984644 | 0.468615984644 |
| market_calibration_bound159_compact_depth1 | 2026-10-10 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0416666666667 | 0.542072272375 | 0.542072272375 |
| market_calibration_bound159_compact_depth1 | 2026-10-10 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.05 | 0.485487669867 | 0.485487669867 |
| market_calibration_bound159_compact_depth2 | 2026-10-10 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0416666666667 | 0.542072272375 | 0.542072272375 |
| market_calibration_bound159_compact_depth2 | 2026-10-10 | ligue_1 | True | 1 | 20 | 0.122634572393 | 0.122634572393 | 0.05 | 0.477754479023 | 0.47850644094 |
| market_calibration_bound159_expanded_depth1 | 2026-10-10 | ligue_1 | True | 0 | 5 | 0.0167307139474 | 0 | 0.0416666666667 | 0.542072272375 | 0.542072272375 |
| market_calibration_bound159_expanded_depth1 | 2026-10-10 | ligue_1 | True | 1 | 80 | 0.113561096428 | 0.113561096428 | 0.05 | 0.480291279564 | 0.480936085695 |
| market_calibration_bound159_expanded_depth2 | 2026-10-10 | ligue_1 | True | 0 | 5 | 0.00955860910057 | 0 | 0.0416666666667 | 0.542072272375 | 0.542072272375 |
| market_calibration_bound159_expanded_depth2 | 2026-10-10 | ligue_1 | True | 1 | 40 | 0.204569734844 | 0.0558898228349 | 0.05 | 0.485121583556 | 0.485277767171 |
| market_calibration_bound159_compact_depth1 | 2026-10-10 | premier_league | True | 0 | 80 | 0.0617992953244 | 0 | 0.0357142857143 | 0.651151244222 | 0.651151244222 |
| market_calibration_bound159_compact_depth1 | 2026-10-10 | premier_league | True | 1 | 0 | 0 | 0 | 0.0454545454545 | 0.691821365204 | 0.691821365204 |
| market_calibration_bound159_compact_depth2 | 2026-10-10 | premier_league | True | 0 | 0 | 0 | 0 | 0.0357142857143 | 0.651151244222 | 0.651151244222 |
| market_calibration_bound159_compact_depth2 | 2026-10-10 | premier_league | True | 1 | 0 | 0 | 0 | 0.0454545454545 | 0.691821365204 | 0.691821365204 |
| market_calibration_bound159_expanded_depth1 | 2026-10-10 | premier_league | True | 0 | 80 | 0.146970880507 | 0 | 0.0357142857143 | 0.651151244222 | 0.651151244222 |
| market_calibration_bound159_expanded_depth1 | 2026-10-10 | premier_league | True | 1 | 0 | 0 | 0 | 0.0454545454545 | 0.691821365204 | 0.691821365204 |
| market_calibration_bound159_expanded_depth2 | 2026-10-10 | premier_league | True | 0 | 80 | 0.257490143482 | 0 | 0.0357142857143 | 0.651151244222 | 0.651151244222 |
| market_calibration_bound159_expanded_depth2 | 2026-10-10 | premier_league | True | 1 | 5 | 0.0161468091887 | 0.0161468091887 | 0.0454545454545 | 0.69130465108 | 0.691316501964 |
| market_calibration_bound159_compact_depth1 | 2026-10-10 | serie_a | True | 0 | 20 | 0.0647417277495 | 0.00103046487451 | 0.0434782608696 | 0.468643229224 | 0.468643275391 |
| market_calibration_bound159_compact_depth1 | 2026-10-10 | serie_a | True | 1 | 40 | 0.105875627038 | 0.105875627038 | 0.05 | 0.578393484744 | 0.578953967164 |
| market_calibration_bound159_compact_depth2 | 2026-10-10 | serie_a | True | 0 | 5 | 0.040644388719 | 0.0377622242726 | 0.0434782608696 | 0.46851774102 | 0.468579740393 |
| market_calibration_bound159_compact_depth2 | 2026-10-10 | serie_a | True | 1 | 20 | 0.207458909634 | 0.207458909634 | 0.05 | 0.568448264981 | 0.57060022494 |
| market_calibration_bound159_expanded_depth1 | 2026-10-10 | serie_a | True | 0 | 0 | 0 | 0 | 0.0434782608696 | 0.468643326776 | 0.468643326776 |
| market_calibration_bound159_expanded_depth1 | 2026-10-10 | serie_a | True | 1 | 80 | 0.143320880647 | 0.143320880647 | 0.05 | 0.582269914845 | 0.583296958587 |
| market_calibration_bound159_expanded_depth2 | 2026-10-10 | serie_a | True | 0 | 5 | 0.0395633379079 | 0.0193225433159 | 0.0434782608696 | 0.468610737891 | 0.468626970964 |
| market_calibration_bound159_expanded_depth2 | 2026-10-10 | serie_a | True | 1 | 40 | 0.183596328659 | 0.183596328659 | 0.05 | 0.579320572206 | 0.581005952801 |
| market_calibration_bound159_compact_depth1 | 2026-10-11 | bundesliga | True | 0 | 40 | 0.0597729864274 | 0 | 0.0434782608696 | 0.633908863571 | 0.633908863571 |
| market_calibration_bound159_compact_depth1 | 2026-10-11 | bundesliga | True | 1 | 80 | 0.136877599359 | 0 | 0.0526315789474 | 0.667407448346 | 0.667407448346 |
| market_calibration_bound159_compact_depth2 | 2026-10-11 | bundesliga | True | 0 | 40 | 0.0860974945457 | 0 | 0.0434782608696 | 0.633908863571 | 0.633908863571 |
| market_calibration_bound159_compact_depth2 | 2026-10-11 | bundesliga | True | 1 | 80 | 0.113971944869 | 0 | 0.0526315789474 | 0.667407448346 | 0.667407448346 |
| market_calibration_bound159_expanded_depth1 | 2026-10-11 | bundesliga | True | 0 | 80 | 0.094202029816 | 0 | 0.0434782608696 | 0.633908863571 | 0.633908863571 |
| market_calibration_bound159_expanded_depth1 | 2026-10-11 | bundesliga | True | 1 | 80 | 0.0406992765818 | 0.0406992765818 | 0.0526315789474 | 0.663501233071 | 0.663588413656 |
| market_calibration_bound159_expanded_depth2 | 2026-10-11 | bundesliga | True | 0 | 40 | 0.0799739011455 | 0 | 0.0434782608696 | 0.633908863571 | 0.633908863571 |
| market_calibration_bound159_expanded_depth2 | 2026-10-11 | bundesliga | True | 1 | 80 | 0.101628001247 | 0.101628001247 | 0.0526315789474 | 0.655450406155 | 0.655993998294 |
| market_calibration_bound159_compact_depth1 | 2026-10-11 | la_liga | True | 0 | 80 | 0.473448008909 | 0.114737159181 | 0.0454545454545 | 0.57611693687 | 0.576715328493 |
| market_calibration_bound159_compact_depth1 | 2026-10-11 | la_liga | True | 1 | 40 | 0.447655472148 | 0 | 0.0555555555556 | 0.504854738201 | 0.504854738201 |
| market_calibration_bound159_compact_depth2 | 2026-10-11 | la_liga | True | 0 | 80 | 0.317665595806 | 0.1775479211 | 0.0454545454545 | 0.573450892103 | 0.574883767753 |
| market_calibration_bound159_compact_depth2 | 2026-10-11 | la_liga | True | 1 | 80 | 0.452128357377 | 0 | 0.0555555555556 | 0.504854738201 | 0.504854738201 |
| market_calibration_bound159_expanded_depth1 | 2026-10-11 | la_liga | True | 0 | 80 | 0.593766319808 | 0 | 0.0454545454545 | 0.577631760455 | 0.577631760455 |
| market_calibration_bound159_expanded_depth1 | 2026-10-11 | la_liga | True | 1 | 40 | 0.816423917793 | 0 | 0.0555555555556 | 0.504854738201 | 0.504854738201 |
| market_calibration_bound159_expanded_depth2 | 2026-10-11 | la_liga | True | 0 | 80 | 0.42697630346 | 0 | 0.0454545454545 | 0.577631760455 | 0.577631760455 |
| market_calibration_bound159_expanded_depth2 | 2026-10-11 | la_liga | True | 1 | 20 | 0.764186544142 | 0 | 0.0555555555556 | 0.504854738201 | 0.504854738201 |
| market_calibration_bound159_compact_depth1 | 2026-10-11 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.05 | 0.27285682749 | 0.27285682749 |
| market_calibration_bound159_compact_depth1 | 2026-10-11 | ligue_1 | True | 1 | 80 | 0.0173365850484 | 0.0173365850484 | 0.05 | 0.47755959238 | 0.477574620239 |
| market_calibration_bound159_compact_depth2 | 2026-10-11 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.05 | 0.27285682749 | 0.27285682749 |
| market_calibration_bound159_compact_depth2 | 2026-10-11 | ligue_1 | True | 1 | 20 | 0.204034739019 | 0.204034739019 | 0.05 | 0.467631730147 | 0.469713238883 |
| market_calibration_bound159_expanded_depth1 | 2026-10-11 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.05 | 0.27285682749 | 0.27285682749 |
| market_calibration_bound159_expanded_depth1 | 2026-10-11 | ligue_1 | True | 1 | 80 | 0.0832810636926 | 0.0832810636926 | 0.05 | 0.471114183497 | 0.471460970275 |
| market_calibration_bound159_expanded_depth2 | 2026-10-11 | ligue_1 | True | 0 | 5 | 0.0517715740367 | 0 | 0.05 | 0.27285682749 | 0.27285682749 |
| market_calibration_bound159_expanded_depth2 | 2026-10-11 | ligue_1 | True | 1 | 80 | 0.248083176183 | 0.246265154603 | 0.05 | 0.471316637092 | 0.474348963411 |
| market_calibration_bound159_compact_depth1 | 2026-10-11 | premier_league | True | 0 | 40 | 0.217598365359 | 0 | 0.0357142857143 | 0.498203452744 | 0.498203452744 |
| market_calibration_bound159_compact_depth1 | 2026-10-11 | premier_league | True | 1 | 20 | 0.0615880964197 | 0.0582555187332 | 0.0416666666667 | 0.593796915706 | 0.5939383201 |
| market_calibration_bound159_compact_depth2 | 2026-10-11 | premier_league | True | 0 | 20 | 0.135594659946 | 0 | 0.0357142857143 | 0.498203452744 | 0.498203452744 |
| market_calibration_bound159_compact_depth2 | 2026-10-11 | premier_league | True | 1 | 20 | 0.0260101681429 | 0 | 0.0416666666667 | 0.594100400106 | 0.594100400106 |
| market_calibration_bound159_expanded_depth1 | 2026-10-11 | premier_league | True | 0 | 80 | 0.226111921343 | 0 | 0.0357142857143 | 0.498203452744 | 0.498203452744 |
| market_calibration_bound159_expanded_depth1 | 2026-10-11 | premier_league | True | 1 | 80 | 0.253275175715 | 0.0554157303861 | 0.0416666666667 | 0.593759260329 | 0.593887214628 |
| market_calibration_bound159_expanded_depth2 | 2026-10-11 | premier_league | True | 0 | 80 | 0.41825661781 | 0 | 0.0357142857143 | 0.498203452744 | 0.498203452744 |
| market_calibration_bound159_expanded_depth2 | 2026-10-11 | premier_league | True | 1 | 80 | 0.513392487559 | 0.32127203051 | 0.0416666666667 | 0.579606626695 | 0.583907281595 |
| market_calibration_bound159_compact_depth1 | 2026-10-11 | serie_a | True | 0 | 20 | 0.105417495045 | 0 | 0.0454545454545 | 0.485017071821 | 0.485017071821 |
| market_calibration_bound159_compact_depth1 | 2026-10-11 | serie_a | True | 1 | 40 | 0.128375386655 | 0.128375386655 | 0.0526315789474 | 0.544368342679 | 0.545235723726 |
| market_calibration_bound159_compact_depth2 | 2026-10-11 | serie_a | True | 0 | 5 | 0.0741444279794 | 0 | 0.0454545454545 | 0.485017071821 | 0.485017071821 |
| market_calibration_bound159_compact_depth2 | 2026-10-11 | serie_a | True | 1 | 40 | 0.26637385711 | 0.26637385711 | 0.0526315789474 | 0.525701344994 | 0.529435820349 |
| market_calibration_bound159_expanded_depth1 | 2026-10-11 | serie_a | True | 0 | 20 | 0.0134439295901 | 0 | 0.0454545454545 | 0.485017071821 | 0.485017071821 |
| market_calibration_bound159_expanded_depth1 | 2026-10-11 | serie_a | True | 1 | 80 | 0.169707839778 | 0.169707839778 | 0.0526315789474 | 0.551350941293 | 0.552866770287 |
| market_calibration_bound159_expanded_depth2 | 2026-10-11 | serie_a | True | 0 | 5 | 0.0421214471541 | 0.0227219075232 | 0.0454545454545 | 0.484969999322 | 0.484993466826 |
| market_calibration_bound159_expanded_depth2 | 2026-10-11 | serie_a | True | 1 | 80 | 0.184804372907 | 0.184804372907 | 0.0526315789474 | 0.546041362142 | 0.547838870365 |
| market_calibration_bound159_compact_depth1 | 2026-10-12 | la_liga | True | 0 | 80 | 0.450593164395 | 0.0712510885638 | 0.0416666666667 | 0.581397073733 | 0.581608603634 |
| market_calibration_bound159_compact_depth1 | 2026-10-12 | la_liga | True | 1 | 40 | 0.317997087628 | 0.118663774298 | 0.0526315789474 | 0.442247641181 | 0.442988751251 |
| market_calibration_bound159_compact_depth2 | 2026-10-12 | la_liga | True | 0 | 80 | 0.285538112527 | 0.0910443795336 | 0.0416666666667 | 0.580911649816 | 0.58125702811 |
| market_calibration_bound159_compact_depth2 | 2026-10-12 | la_liga | True | 1 | 80 | 0.413884482374 | 0.163757102307 | 0.0526315789474 | 0.440230210581 | 0.441641599452 |
| market_calibration_bound159_expanded_depth1 | 2026-10-12 | la_liga | True | 0 | 80 | 0.598081888685 | 0 | 0.0416666666667 | 0.581938879776 | 0.581938879776 |
| market_calibration_bound159_expanded_depth1 | 2026-10-12 | la_liga | True | 1 | 40 | 0.692255004699 | 0 | 0.0526315789474 | 0.443867413314 | 0.443867413314 |
| market_calibration_bound159_expanded_depth2 | 2026-10-12 | la_liga | True | 0 | 80 | 0.427299788224 | 0 | 0.0416666666667 | 0.581938879776 | 0.581938879776 |
| market_calibration_bound159_expanded_depth2 | 2026-10-12 | la_liga | True | 1 | 20 | 0.676642283582 | 0 | 0.0526315789474 | 0.443867413314 | 0.443867413314 |
| market_calibration_bound159_compact_depth1 | 2026-10-12 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.04 | 0.344967815438 | 0.344967815438 |
| market_calibration_bound159_compact_depth1 | 2026-10-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.0416666666667 | 0.48985005905 | 0.48985005905 |
| market_calibration_bound159_compact_depth2 | 2026-10-12 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.04 | 0.344967815438 | 0.344967815438 |
| market_calibration_bound159_compact_depth2 | 2026-10-12 | ligue_1 | True | 1 | 20 | 0.164350255378 | 0.164350255378 | 0.0416666666667 | 0.478786126832 | 0.479911585434 |
| market_calibration_bound159_expanded_depth1 | 2026-10-12 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.04 | 0.344967815438 | 0.344967815438 |
| market_calibration_bound159_expanded_depth1 | 2026-10-12 | ligue_1 | True | 1 | 80 | 0.128866412738 | 0.128866412738 | 0.0416666666667 | 0.476590215747 | 0.477282155428 |
| market_calibration_bound159_expanded_depth2 | 2026-10-12 | ligue_1 | True | 0 | 5 | 0.034483381511 | 0 | 0.04 | 0.344967815438 | 0.344967815438 |
| market_calibration_bound159_expanded_depth2 | 2026-10-12 | ligue_1 | True | 1 | 80 | 0.318205760657 | 0.318205760657 | 0.0416666666667 | 0.47325247384 | 0.477471428262 |
| market_calibration_bound159_compact_depth1 | 2026-10-12 | serie_a | True | 0 | 20 | 0.176868058272 | 0 | 0.0416666666667 | 0.534349297738 | 0.534349297738 |
| market_calibration_bound159_compact_depth1 | 2026-10-12 | serie_a | True | 1 | 20 | 0.0673362930505 | 0.0673362930505 | 0.05 | 0.558082030265 | 0.558308739083 |
| market_calibration_bound159_compact_depth2 | 2026-10-12 | serie_a | True | 0 | 5 | 0.0907062214103 | 0 | 0.0416666666667 | 0.534349297738 | 0.534349297738 |
| market_calibration_bound159_compact_depth2 | 2026-10-12 | serie_a | True | 1 | 40 | 0.295519058806 | 0.295519058806 | 0.05 | 0.529100880493 | 0.533467456199 |
| market_calibration_bound159_expanded_depth1 | 2026-10-12 | serie_a | True | 0 | 10 | 0.0694293280876 | 0 | 0.0416666666667 | 0.534349297738 | 0.534349297738 |
| market_calibration_bound159_expanded_depth1 | 2026-10-12 | serie_a | True | 1 | 80 | 0.129847243842 | 0.129847243842 | 0.05 | 0.557917835782 | 0.558760851119 |
| market_calibration_bound159_expanded_depth2 | 2026-10-12 | serie_a | True | 0 | 5 | 0.0520029926902 | 0.0520029926902 | 0.0416666666667 | 0.533757758693 | 0.533870438329 |
| market_calibration_bound159_expanded_depth2 | 2026-10-12 | serie_a | True | 1 | 80 | 0.24605364847 | 0.24605364847 | 0.05 | 0.546754380745 | 0.549781500641 |
| market_calibration_bound159_compact_depth1 | 2026-10-13 | la_liga | True | 0 | 80 | 0.465870409103 | 0 | 0.0434782608696 | 0.526372901625 | 0.526372901625 |
| market_calibration_bound159_compact_depth1 | 2026-10-13 | la_liga | True | 1 | 80 | 0.234000325998 | 0.234000325998 | 0.0526315789474 | 0.342024691975 | 0.344906594742 |
| market_calibration_bound159_compact_depth2 | 2026-10-13 | la_liga | True | 0 | 80 | 0.267530186532 | 0.00366270580793 | 0.0434782608696 | 0.526371150209 | 0.526371733488 |
| market_calibration_bound159_compact_depth2 | 2026-10-13 | la_liga | True | 1 | 80 | 0.421821382719 | 0.00473499783343 | 0.0526315789474 | 0.34980698131 | 0.34980816132 |
| market_calibration_bound159_expanded_depth1 | 2026-10-13 | la_liga | True | 0 | 80 | 0.316680656921 | 0.258585306634 | 0.0434782608696 | 0.519580481399 | 0.522487714478 |
| market_calibration_bound159_expanded_depth1 | 2026-10-13 | la_liga | True | 1 | 40 | 0.553618993383 | 0 | 0.0526315789474 | 0.349809978557 | 0.349809978557 |
| market_calibration_bound159_expanded_depth2 | 2026-10-13 | la_liga | True | 0 | 80 | 0.180123555132 | 0.180123555132 | 0.0434782608696 | 0.520306848924 | 0.521717479146 |
| market_calibration_bound159_expanded_depth2 | 2026-10-13 | la_liga | True | 1 | 20 | 0.555360593144 | 0 | 0.0526315789474 | 0.349809978557 | 0.349809978557 |
| market_calibration_bound159_compact_depth1 | 2026-10-13 | premier_league | True | 0 | 10 | 0.129430488816 | 0 | 0.0357142857143 | 0.556154574338 | 0.556154574338 |
| market_calibration_bound159_compact_depth1 | 2026-10-13 | premier_league | True | 1 | 20 | 0.113477249995 | 0 | 0.0434782608696 | 0.637589489125 | 0.637589489125 |
| market_calibration_bound159_compact_depth2 | 2026-10-13 | premier_league | True | 0 | 5 | 0.0233264669155 | 0.0233264669155 | 0.0357142857143 | 0.555875374847 | 0.555894807849 |
| market_calibration_bound159_compact_depth2 | 2026-10-13 | premier_league | True | 1 | 20 | 0.0505753397059 | 0 | 0.0434782608696 | 0.637589489125 | 0.637589489125 |
| market_calibration_bound159_expanded_depth1 | 2026-10-13 | premier_league | True | 0 | 20 | 0.0826001427984 | 0.00715366160376 | 0.0357142857143 | 0.556150155272 | 0.556151982946 |
| market_calibration_bound159_expanded_depth1 | 2026-10-13 | premier_league | True | 1 | 80 | 0.431726387551 | 0 | 0.0434782608696 | 0.637589489125 | 0.637589489125 |
| market_calibration_bound159_expanded_depth2 | 2026-10-13 | premier_league | True | 0 | 80 | 0.0949826947002 | 0 | 0.0357142857143 | 0.556154574338 | 0.556154574338 |
| market_calibration_bound159_expanded_depth2 | 2026-10-13 | premier_league | True | 1 | 80 | 0.617351001511 | 0.0851129078012 | 0.0434782608696 | 0.636417888587 | 0.636732854112 |
| market_calibration_bound159_compact_depth1 | 2026-10-13 | serie_a | True | 0 | 20 | 0.182649691001 | 0 | 0.0434782608696 | 0.625626448701 | 0.625626448701 |
| market_calibration_bound159_compact_depth1 | 2026-10-13 | serie_a | True | 1 | 40 | 0.186852773488 | 0.186852773488 | 0.0555555555556 | 0.494168467413 | 0.4961081318 |
| market_calibration_bound159_compact_depth2 | 2026-10-13 | serie_a | True | 0 | 5 | 0.0846468820567 | 0 | 0.0434782608696 | 0.625626448701 | 0.625626448701 |
| market_calibration_bound159_compact_depth2 | 2026-10-13 | serie_a | True | 1 | 40 | 0.430795363866 | 0.430795363866 | 0.0555555555556 | 0.468086965275 | 0.478397223359 |
| market_calibration_bound159_expanded_depth1 | 2026-10-13 | serie_a | True | 0 | 10 | 0.0720465678892 | 0 | 0.0434782608696 | 0.625626448701 | 0.625626448701 |
| market_calibration_bound159_expanded_depth1 | 2026-10-13 | serie_a | True | 1 | 80 | 0.607888122031 | 0 | 0.0555555555556 | 0.511766439728 | 0.511766439728 |
| market_calibration_bound159_expanded_depth2 | 2026-10-13 | serie_a | True | 0 | 5 | 0.0738033672925 | 0 | 0.0434782608696 | 0.625626448701 | 0.625626448701 |
| market_calibration_bound159_expanded_depth2 | 2026-10-13 | serie_a | True | 1 | 80 | 0.670093537044 | 0 | 0.0555555555556 | 0.511766439728 | 0.511766439728 |
| market_calibration_bound159_compact_depth1 | 2026-10-17 | bundesliga | True | 0 | 40 | 0.0837325477841 | 0 | 0.0384615384615 | 0.56822685622 | 0.56822685622 |
| market_calibration_bound159_compact_depth1 | 2026-10-17 | bundesliga | True | 1 | 80 | 0.111536907878 | 0 | 0.0454545454545 | 0.610068102494 | 0.610068102494 |
| market_calibration_bound159_compact_depth2 | 2026-10-17 | bundesliga | True | 0 | 40 | 0.077984064781 | 0 | 0.0384615384615 | 0.56822685622 | 0.56822685622 |
| market_calibration_bound159_compact_depth2 | 2026-10-17 | bundesliga | True | 1 | 80 | 0.0966266643906 | 0 | 0.0454545454545 | 0.610068102494 | 0.610068102494 |
| market_calibration_bound159_expanded_depth1 | 2026-10-17 | bundesliga | True | 0 | 80 | 0.0789056095317 | 0 | 0.0384615384615 | 0.56822685622 | 0.56822685622 |
| market_calibration_bound159_expanded_depth1 | 2026-10-17 | bundesliga | True | 1 | 80 | 0.0408133142229 | 0.0408133142229 | 0.0454545454545 | 0.607732803524 | 0.607808518371 |
| market_calibration_bound159_expanded_depth2 | 2026-10-17 | bundesliga | True | 0 | 40 | 0.0489547504923 | 0 | 0.0384615384615 | 0.56822685622 | 0.56822685622 |
| market_calibration_bound159_expanded_depth2 | 2026-10-17 | bundesliga | True | 1 | 80 | 0.0743120647776 | 0.0743120647776 | 0.0454545454545 | 0.604521332687 | 0.60477234555 |
| market_calibration_bound159_compact_depth1 | 2026-10-17 | la_liga | True | 0 | 80 | 0.454308858235 | 0.0284318539962 | 0.05 | 0.66750681861 | 0.667547237126 |
| market_calibration_bound159_compact_depth1 | 2026-10-17 | la_liga | True | 1 | 80 | 0.40815243597 | 0 | 0.0666666666667 | 0.283010642137 | 0.283010642137 |
| market_calibration_bound159_compact_depth2 | 2026-10-17 | la_liga | True | 0 | 80 | 0.1853342364 | 0.1853342364 | 0.05 | 0.656032690577 | 0.657750129536 |
| market_calibration_bound159_compact_depth2 | 2026-10-17 | la_liga | True | 1 | 80 | 0.57767058394 | 0 | 0.0666666666667 | 0.283010642137 | 0.283010642137 |
| market_calibration_bound159_expanded_depth1 | 2026-10-17 | la_liga | True | 0 | 80 | 0.380493020654 | 0.218467309669 | 0.05 | 0.661819014634 | 0.664205412904 |
| market_calibration_bound159_expanded_depth1 | 2026-10-17 | la_liga | True | 1 | 80 | 0.502011818552 | 0 | 0.0666666666667 | 0.283010642137 | 0.283010642137 |
| market_calibration_bound159_expanded_depth2 | 2026-10-17 | la_liga | True | 0 | 80 | 0.180612865501 | 0.180612865501 | 0.05 | 0.65689259013 | 0.658523640489 |
| market_calibration_bound159_expanded_depth2 | 2026-10-17 | la_liga | True | 1 | 80 | 0.355173723254 | 0 | 0.0666666666667 | 0.283010642137 | 0.283010642137 |
| market_calibration_bound159_compact_depth1 | 2026-10-17 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0416666666667 | 0.349716117069 | 0.349716117069 |
| market_calibration_bound159_compact_depth1 | 2026-10-17 | ligue_1 | True | 1 | 80 | 0.132330643954 | 0.132330643954 | 0.0434782608696 | 0.488046084897 | 0.488807450086 |
| market_calibration_bound159_compact_depth2 | 2026-10-17 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0416666666667 | 0.349716117069 | 0.349716117069 |
| market_calibration_bound159_compact_depth2 | 2026-10-17 | ligue_1 | True | 1 | 40 | 0.297131778831 | 0.146813399264 | 0.0434782608696 | 0.49682858365 | 0.497765721659 |
| market_calibration_bound159_expanded_depth1 | 2026-10-17 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0416666666667 | 0.349716117069 | 0.349716117069 |
| market_calibration_bound159_expanded_depth1 | 2026-10-17 | ligue_1 | True | 1 | 80 | 0.150062020335 | 0.150062020335 | 0.0434782608696 | 0.487791780213 | 0.48877085021 |
| market_calibration_bound159_expanded_depth2 | 2026-10-17 | ligue_1 | True | 0 | 5 | 0.0329178357619 | 0 | 0.0416666666667 | 0.349716117069 | 0.349716117069 |
| market_calibration_bound159_expanded_depth2 | 2026-10-17 | ligue_1 | True | 1 | 80 | 0.236401000222 | 0.217707272586 | 0.0434782608696 | 0.493119153937 | 0.495179869439 |
| market_calibration_bound159_compact_depth1 | 2026-10-17 | premier_league | True | 0 | 10 | 0.110822455676 | 0 | 0.0357142857143 | 0.555182836474 | 0.555182836474 |
| market_calibration_bound159_compact_depth1 | 2026-10-17 | premier_league | True | 1 | 20 | 0.0740784616693 | 0 | 0.0434782608696 | 0.663358158503 | 0.663358158503 |
| market_calibration_bound159_compact_depth2 | 2026-10-17 | premier_league | True | 0 | 5 | 0.0294024466666 | 0.0294024466666 | 0.0357142857143 | 0.554960607685 | 0.554991482824 |
| market_calibration_bound159_compact_depth2 | 2026-10-17 | premier_league | True | 1 | 5 | 0.0467820238185 | 0 | 0.0434782608696 | 0.663358158503 | 0.663358158503 |
| market_calibration_bound159_expanded_depth1 | 2026-10-17 | premier_league | True | 0 | 10 | 0.052316562329 | 0 | 0.0357142857143 | 0.555182836474 | 0.555182836474 |
| market_calibration_bound159_expanded_depth1 | 2026-10-17 | premier_league | True | 1 | 80 | 0.328132123374 | 0 | 0.0434782608696 | 0.663358158503 | 0.663358158503 |
| market_calibration_bound159_expanded_depth2 | 2026-10-17 | premier_league | True | 0 | 80 | 0.107452635674 | 0 | 0.0357142857143 | 0.555182836474 | 0.555182836474 |
| market_calibration_bound159_expanded_depth2 | 2026-10-17 | premier_league | True | 1 | 80 | 0.529168445115 | 0.117866867389 | 0.0434782608696 | 0.661124356765 | 0.661728382784 |
| market_calibration_bound159_compact_depth1 | 2026-10-17 | serie_a | True | 0 | 20 | 0.126315518054 | 0 | 0.05 | 0.541178373085 | 0.541178373085 |
| market_calibration_bound159_compact_depth1 | 2026-10-17 | serie_a | True | 1 | 40 | 0.500182650695 | 0.159928738599 | 0.0588235294118 | 0.346365657125 | 0.347870198386 |
| market_calibration_bound159_compact_depth2 | 2026-10-17 | serie_a | True | 0 | 5 | 0.085396311058 | 0 | 0.05 | 0.541178373085 | 0.541178373085 |
| market_calibration_bound159_compact_depth2 | 2026-10-17 | serie_a | True | 1 | 40 | 0.723348419256 | 0 | 0.0588235294118 | 0.349424047566 | 0.349424047566 |
| market_calibration_bound159_expanded_depth1 | 2026-10-17 | serie_a | True | 0 | 5 | 0.0208957104394 | 0 | 0.05 | 0.541178373085 | 0.541178373085 |
| market_calibration_bound159_expanded_depth1 | 2026-10-17 | serie_a | True | 1 | 80 | 0.283414905503 | 0 | 0.0588235294118 | 0.349424047566 | 0.349424047566 |
| market_calibration_bound159_expanded_depth2 | 2026-10-17 | serie_a | True | 0 | 5 | 0.0625669509443 | 0.0621575837885 | 0.05 | 0.540786664341 | 0.540979842602 |
| market_calibration_bound159_expanded_depth2 | 2026-10-17 | serie_a | True | 1 | 80 | 0.536624752862 | 0 | 0.0588235294118 | 0.349424047566 | 0.349424047566 |
| market_calibration_bound159_compact_depth1 | 2026-10-18 | bundesliga | True | 0 | 10 | 0.0522226608695 | 0 | 0.037037037037 | 0.633769702807 | 0.633769702807 |
| market_calibration_bound159_compact_depth1 | 2026-10-18 | bundesliga | True | 1 | 80 | 0.129211377197 | 0 | 0.0454545454545 | 0.673642466304 | 0.673642466304 |
| market_calibration_bound159_compact_depth2 | 2026-10-18 | bundesliga | True | 0 | 0 | 0 | 0 | 0.037037037037 | 0.633769702807 | 0.633769702807 |
| market_calibration_bound159_compact_depth2 | 2026-10-18 | bundesliga | True | 1 | 80 | 0.177354497623 | 0 | 0.0454545454545 | 0.673642466304 | 0.673642466304 |
| market_calibration_bound159_expanded_depth1 | 2026-10-18 | bundesliga | True | 0 | 20 | 0.0930803017628 | 0 | 0.037037037037 | 0.633769702807 | 0.633769702807 |
| market_calibration_bound159_expanded_depth1 | 2026-10-18 | bundesliga | True | 1 | 80 | 0.309746928442 | 0.309746928442 | 0.0454545454545 | 0.659262790929 | 0.663623843642 |
| market_calibration_bound159_expanded_depth2 | 2026-10-18 | bundesliga | True | 0 | 10 | 0.0279957673 | 0 | 0.037037037037 | 0.633769702807 | 0.633769702807 |
| market_calibration_bound159_expanded_depth2 | 2026-10-18 | bundesliga | True | 1 | 80 | 0.41212584811 | 0.20351535495 | 0.0454545454545 | 0.667780852682 | 0.66966351176 |
| market_calibration_bound159_compact_depth1 | 2026-10-18 | la_liga | True | 0 | 80 | 0.550207671037 | 0.2745812036 | 0.05 | 0.764851284592 | 0.76862102646 |
| market_calibration_bound159_compact_depth1 | 2026-10-18 | la_liga | True | 1 | 80 | 0.247760886443 | 0.160966000537 | 0.0714285714286 | 0.224960864041 | 0.226811582136 |
| market_calibration_bound159_compact_depth2 | 2026-10-18 | la_liga | True | 0 | 80 | 0.347571833492 | 0.347571833492 | 0.05 | 0.747049838579 | 0.753090147551 |
| market_calibration_bound159_compact_depth2 | 2026-10-18 | la_liga | True | 1 | 80 | 0.312516146443 | 0 | 0.0714285714286 | 0.228761464252 | 0.228761464252 |
| market_calibration_bound159_expanded_depth1 | 2026-10-18 | la_liga | True | 0 | 80 | 0.36306015793 | 0.36306015793 | 0.05 | 0.752771276647 | 0.759361910561 |
| market_calibration_bound159_expanded_depth1 | 2026-10-18 | la_liga | True | 1 | 80 | 0.317998719734 | 0.2945404751 | 0.0714285714286 | 0.216045439089 | 0.222242159909 |
| market_calibration_bound159_expanded_depth2 | 2026-10-18 | la_liga | True | 0 | 80 | 0.197451603173 | 0.197451603173 | 0.05 | 0.75113634414 | 0.75308570092 |
| market_calibration_bound159_expanded_depth2 | 2026-10-18 | la_liga | True | 1 | 80 | 0.179179516593 | 0.179179516593 | 0.0714285714286 | 0.213381951397 | 0.215675187052 |
| market_calibration_bound159_compact_depth1 | 2026-10-18 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.05 | 0.355636782182 | 0.355636782182 |
| market_calibration_bound159_compact_depth1 | 2026-10-18 | ligue_1 | True | 1 | 80 | 0.620663572944 | 0 | 0.0526315789474 | 0.40563296928 | 0.40563296928 |
| market_calibration_bound159_compact_depth2 | 2026-10-18 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.05 | 0.355636782182 | 0.355636782182 |
| market_calibration_bound159_compact_depth2 | 2026-10-18 | ligue_1 | True | 1 | 20 | 0.612042095992 | 0 | 0.0526315789474 | 0.40563296928 | 0.40563296928 |
| market_calibration_bound159_expanded_depth1 | 2026-10-18 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.05 | 0.355636782182 | 0.355636782182 |
| market_calibration_bound159_expanded_depth1 | 2026-10-18 | ligue_1 | True | 1 | 80 | 0.555929689762 | 0 | 0.0526315789474 | 0.40563296928 | 0.40563296928 |
| market_calibration_bound159_expanded_depth2 | 2026-10-18 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.05 | 0.355636782182 | 0.355636782182 |
| market_calibration_bound159_expanded_depth2 | 2026-10-18 | ligue_1 | True | 1 | 40 | 0.370882099205 | 0.0534944643955 | 0.0526315789474 | 0.405256089964 | 0.405406703528 |
| market_calibration_bound159_compact_depth1 | 2026-10-18 | premier_league | True | 0 | 10 | 0.0376437791777 | 0 | 0.037037037037 | 0.564202613062 | 0.564202613062 |
| market_calibration_bound159_compact_depth1 | 2026-10-18 | premier_league | True | 1 | 5 | 0.00561024418093 | 0 | 0.0454545454545 | 0.566847916259 | 0.566847916259 |
| market_calibration_bound159_compact_depth2 | 2026-10-18 | premier_league | True | 0 | 0 | 0 | 0 | 0.037037037037 | 0.564202613062 | 0.564202613062 |
| market_calibration_bound159_compact_depth2 | 2026-10-18 | premier_league | True | 1 | 0 | 0 | 0 | 0.0454545454545 | 0.566847916259 | 0.566847916259 |
| market_calibration_bound159_expanded_depth1 | 2026-10-18 | premier_league | True | 0 | 0 | 0 | 0 | 0.037037037037 | 0.564202613062 | 0.564202613062 |
| market_calibration_bound159_expanded_depth1 | 2026-10-18 | premier_league | True | 1 | 5 | 0.0254672339002 | 0.00261834778889 | 0.0454545454545 | 0.566847275851 | 0.566847587476 |
| market_calibration_bound159_expanded_depth2 | 2026-10-18 | premier_league | True | 0 | 40 | 0.0715140803592 | 0 | 0.037037037037 | 0.564202613062 | 0.564202613062 |
| market_calibration_bound159_expanded_depth2 | 2026-10-18 | premier_league | True | 1 | 80 | 0.128059065875 | 0.128059065875 | 0.0454545454545 | 0.563883056125 | 0.564628470868 |
| market_calibration_bound159_compact_depth1 | 2026-10-18 | serie_a | True | 0 | 20 | 0.125951516462 | 0 | 0.05 | 0.55009530165 | 0.55009530165 |
| market_calibration_bound159_compact_depth1 | 2026-10-18 | serie_a | True | 1 | 40 | 0.498584283467 | 0 | 0.0588235294118 | 0.514507168733 | 0.514507168733 |
| market_calibration_bound159_compact_depth2 | 2026-10-18 | serie_a | True | 0 | 5 | 0.0784854454873 | 0 | 0.05 | 0.55009530165 | 0.55009530165 |
| market_calibration_bound159_compact_depth2 | 2026-10-18 | serie_a | True | 1 | 40 | 0.665784467083 | 0 | 0.0588235294118 | 0.514507168733 | 0.514507168733 |
| market_calibration_bound159_expanded_depth1 | 2026-10-18 | serie_a | True | 0 | 5 | 0.0336799352653 | 0 | 0.05 | 0.55009530165 | 0.55009530165 |
| market_calibration_bound159_expanded_depth1 | 2026-10-18 | serie_a | True | 1 | 80 | 0.263058377231 | 0.263058377231 | 0.0588235294118 | 0.497474406793 | 0.50154497796 |
| market_calibration_bound159_expanded_depth2 | 2026-10-18 | serie_a | True | 0 | 5 | 0.0664718576011 | 0.0664718576011 | 0.05 | 0.549414035681 | 0.549634961074 |
| market_calibration_bound159_expanded_depth2 | 2026-10-18 | serie_a | True | 1 | 80 | 0.471273608089 | 0.471273608089 | 0.0588235294118 | 0.455614201989 | 0.468678838088 |
| market_calibration_bound159_compact_depth1 | 2026-10-19 | la_liga | True | 0 | 80 | 0.461624358261 | 0.461624358261 | 0.0454545454545 | 0.666456403112 | 0.676142632573 |
| market_calibration_bound159_compact_depth1 | 2026-10-19 | la_liga | True | 1 | 80 | 0.219514112579 | 0.219514112579 | 0.0625 | 0.260461273909 | 0.263472926761 |
| market_calibration_bound159_compact_depth2 | 2026-10-19 | la_liga | True | 0 | 80 | 0.253796538253 | 0.253796538253 | 0.0454545454545 | 0.68285046126 | 0.68577831048 |
| market_calibration_bound159_compact_depth2 | 2026-10-19 | la_liga | True | 1 | 80 | 0.225891867524 | 0.225891867524 | 0.0625 | 0.262729673017 | 0.265918869005 |
| market_calibration_bound159_expanded_depth1 | 2026-10-19 | la_liga | True | 0 | 80 | 0.307990884886 | 0.307990884886 | 0.0454545454545 | 0.677592064138 | 0.681903808919 |
| market_calibration_bound159_expanded_depth1 | 2026-10-19 | la_liga | True | 1 | 80 | 0.30735280215 | 0.30735280215 | 0.0625 | 0.254873162587 | 0.260777271649 |
| market_calibration_bound159_expanded_depth2 | 2026-10-19 | la_liga | True | 0 | 20 | 0.25307326135 | 0.25307326135 | 0.0454545454545 | 0.684956377852 | 0.687867563107 |
| market_calibration_bound159_expanded_depth2 | 2026-10-19 | la_liga | True | 1 | 80 | 0.181744039858 | 0.181744039858 | 0.0625 | 0.261314980741 | 0.263379411742 |
| market_calibration_bound159_compact_depth1 | 2026-10-19 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.04 | 0.40776792229 | 0.40776792229 |
| market_calibration_bound159_compact_depth1 | 2026-10-19 | ligue_1 | True | 1 | 80 | 0.424264750496 | 0 | 0.0434782608696 | 0.494696932617 | 0.494696932617 |
| market_calibration_bound159_compact_depth2 | 2026-10-19 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.04 | 0.40776792229 | 0.40776792229 |
| market_calibration_bound159_compact_depth2 | 2026-10-19 | ligue_1 | True | 1 | 20 | 0.486689558458 | 0 | 0.0434782608696 | 0.494696932617 | 0.494696932617 |
| market_calibration_bound159_expanded_depth1 | 2026-10-19 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.04 | 0.40776792229 | 0.40776792229 |
| market_calibration_bound159_expanded_depth1 | 2026-10-19 | ligue_1 | True | 1 | 80 | 0.386317695727 | 0.261990294559 | 0.0434782608696 | 0.486762158743 | 0.489746459371 |
| market_calibration_bound159_expanded_depth2 | 2026-10-19 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.04 | 0.40776792229 | 0.40776792229 |
| market_calibration_bound159_expanded_depth2 | 2026-10-19 | ligue_1 | True | 1 | 20 | 0.307293199822 | 0.251602301367 | 0.0434782608696 | 0.488435485361 | 0.491187820928 |
| market_calibration_bound159_compact_depth1 | 2026-10-19 | serie_a | True | 0 | 20 | 0.19543136242 | 0 | 0.0434782608696 | 0.493263497909 | 0.493263497909 |
| market_calibration_bound159_compact_depth1 | 2026-10-19 | serie_a | True | 1 | 40 | 0.55275722201 | 0.0719351973722 | 0.05 | 0.495360652401 | 0.495619386032 |
| market_calibration_bound159_compact_depth2 | 2026-10-19 | serie_a | True | 0 | 20 | 0.119723179499 | 0 | 0.0434782608696 | 0.493263497909 | 0.493263497909 |
| market_calibration_bound159_compact_depth2 | 2026-10-19 | serie_a | True | 1 | 40 | 0.71725173773 | 0 | 0.05 | 0.495908409176 | 0.495908409176 |
| market_calibration_bound159_expanded_depth1 | 2026-10-19 | serie_a | True | 0 | 5 | 0.0679422463149 | 0.00123402989027 | 0.0434782608696 | 0.493263364679 | 0.493263430889 |
| market_calibration_bound159_expanded_depth1 | 2026-10-19 | serie_a | True | 1 | 80 | 0.269583886701 | 0.269583886701 | 0.05 | 0.485022926702 | 0.4886567003 |
| market_calibration_bound159_expanded_depth2 | 2026-10-19 | serie_a | True | 0 | 5 | 0.0754222676546 | 0.0754222676546 | 0.0434782608696 | 0.492563474379 | 0.492810801268 |
| market_calibration_bound159_expanded_depth2 | 2026-10-19 | serie_a | True | 1 | 80 | 0.39616912933 | 0.39616912933 | 0.05 | 0.458467541864 | 0.466315040816 |
| market_calibration_bound159_compact_depth1 | 2026-10-20 | la_liga | True | 0 | 80 | 0.345871891099 | 0.345871891099 | 0.05 | 0.673765442349 | 0.679746810602 |
| market_calibration_bound159_compact_depth1 | 2026-10-20 | la_liga | True | 1 | 80 | 0.123880409357 | 0.123880409357 | 0.0666666666667 | 0.326451799068 | 0.327474889456 |
| market_calibration_bound159_compact_depth2 | 2026-10-20 | la_liga | True | 0 | 5 | 0.288148501762 | 0.247537852224 | 0.05 | 0.705684249514 | 0.708747998928 |
| market_calibration_bound159_compact_depth2 | 2026-10-20 | la_liga | True | 1 | 80 | 0.213948796106 | 0.213948796106 | 0.0666666666667 | 0.323539790094 | 0.326591395918 |
| market_calibration_bound159_expanded_depth1 | 2026-10-20 | la_liga | True | 0 | 80 | 0.289343430455 | 0.289343430455 | 0.05 | 0.688317676236 | 0.692503657273 |
| market_calibration_bound159_expanded_depth1 | 2026-10-20 | la_liga | True | 1 | 80 | 0.204902951908 | 0.204902951908 | 0.0666666666667 | 0.317573041677 | 0.320372056324 |
| market_calibration_bound159_expanded_depth2 | 2026-10-20 | la_liga | True | 0 | 80 | 0.177919861553 | 0.177919861553 | 0.05 | 0.686983461969 | 0.688566235826 |
| market_calibration_bound159_expanded_depth2 | 2026-10-20 | la_liga | True | 1 | 80 | 0.128815740875 | 0.128815740875 | 0.0666666666667 | 0.321869075989 | 0.322975308995 |
| market_calibration_bound159_compact_depth1 | 2026-10-20 | premier_league | True | 0 | 10 | 0.135726379553 | 0 | 0.037037037037 | 0.504479792184 | 0.504479792184 |
| market_calibration_bound159_compact_depth1 | 2026-10-20 | premier_league | True | 1 | 20 | 0.146605486074 | 0 | 0.0434782608696 | 0.50026040543 | 0.50026040543 |
| market_calibration_bound159_compact_depth2 | 2026-10-20 | premier_league | True | 0 | 5 | 0.110556785559 | 0.110556785559 | 0.037037037037 | 0.50320559396 | 0.503658290361 |
| market_calibration_bound159_compact_depth2 | 2026-10-20 | premier_league | True | 1 | 20 | 0.00890167659945 | 0 | 0.0434782608696 | 0.50026040543 | 0.50026040543 |
| market_calibration_bound159_expanded_depth1 | 2026-10-20 | premier_league | True | 0 | 10 | 0.0288417207188 | 0.00720223779839 | 0.037037037037 | 0.504475698006 | 0.5044776192 |
| market_calibration_bound159_expanded_depth1 | 2026-10-20 | premier_league | True | 1 | 80 | 0.239772856903 | 0 | 0.0434782608696 | 0.50026040543 | 0.50026040543 |
| market_calibration_bound159_expanded_depth2 | 2026-10-20 | premier_league | True | 0 | 80 | 0.114039374351 | 0.0615271099143 | 0.037037037037 | 0.503921480589 | 0.50406168745 |
| market_calibration_bound159_expanded_depth2 | 2026-10-20 | premier_league | True | 1 | 80 | 0.432615846197 | 0 | 0.0434782608696 | 0.50026040543 | 0.50026040543 |
| market_calibration_bound159_compact_depth1 | 2026-10-20 | serie_a | True | 0 | 20 | 0.2047202111 | 0 | 0.05 | 0.46819653269 | 0.46819653269 |
| market_calibration_bound159_compact_depth1 | 2026-10-20 | serie_a | True | 1 | 40 | 0.585294839407 | 0 | 0.0555555555556 | 0.676547271094 | 0.676547271094 |
| market_calibration_bound159_compact_depth2 | 2026-10-20 | serie_a | True | 0 | 20 | 0.168884142225 | 0 | 0.05 | 0.46819653269 | 0.46819653269 |
| market_calibration_bound159_compact_depth2 | 2026-10-20 | serie_a | True | 1 | 40 | 0.761083778173 | 0 | 0.0555555555556 | 0.676547271094 | 0.676547271094 |
| market_calibration_bound159_expanded_depth1 | 2026-10-20 | serie_a | True | 0 | 5 | 0.0885707526774 | 0 | 0.05 | 0.46819653269 | 0.46819653269 |
| market_calibration_bound159_expanded_depth1 | 2026-10-20 | serie_a | True | 1 | 80 | 0.277097167627 | 0 | 0.0555555555556 | 0.676547271094 | 0.676547271094 |
| market_calibration_bound159_expanded_depth2 | 2026-10-20 | serie_a | True | 0 | 10 | 0.227448515205 | 0.113722462037 | 0.05 | 0.466875393948 | 0.467522033866 |
| market_calibration_bound159_expanded_depth2 | 2026-10-20 | serie_a | True | 1 | 80 | 0.458358452736 | 0.118215567984 | 0.0555555555556 | 0.673647605582 | 0.674423990055 |
| market_calibration_bound159_compact_depth1 | 2026-10-22 | la_liga | True | 0 | 80 | 0.14375319636 | 0.14375319636 | 0.0526315789474 | 0.714551484596 | 0.715639115199 |
| market_calibration_bound159_compact_depth1 | 2026-10-22 | la_liga | True | 1 | 0 | 0 | 0 | 0.0714285714286 | 0.349943009563 | 0.349943009563 |
| market_calibration_bound159_compact_depth2 | 2026-10-22 | la_liga | True | 0 | 5 | 0.214820800593 | 0.214820800593 | 0.0526315789474 | 0.730012583854 | 0.732441424715 |
| market_calibration_bound159_compact_depth2 | 2026-10-22 | la_liga | True | 1 | 80 | 0.0286745982452 | 0.0286745982452 | 0.0714285714286 | 0.348303115327 | 0.348361846226 |
| market_calibration_bound159_expanded_depth1 | 2026-10-22 | la_liga | True | 0 | 80 | 0.21322442506 | 0.21322442506 | 0.0526315789474 | 0.717209586668 | 0.71960246327 |
| market_calibration_bound159_expanded_depth1 | 2026-10-22 | la_liga | True | 1 | 80 | 0.0288335173216 | 0.0288335173216 | 0.0714285714286 | 0.347531416293 | 0.347590799987 |
| market_calibration_bound159_expanded_depth2 | 2026-10-22 | la_liga | True | 0 | 80 | 0.139932490566 | 0.139932490566 | 0.0526315789474 | 0.717991579846 | 0.719022164158 |
| market_calibration_bound159_expanded_depth2 | 2026-10-22 | la_liga | True | 1 | 80 | 0.0829288215778 | 0.0829288215778 | 0.0714285714286 | 0.343371084466 | 0.343862312284 |
| market_calibration_bound159_compact_depth1 | 2026-10-24 | bundesliga | True | 0 | 10 | 0.0316948344718 | 0 | 0.037037037037 | 0.565408597229 | 0.565408597229 |
| market_calibration_bound159_compact_depth1 | 2026-10-24 | bundesliga | True | 1 | 80 | 0.183628823532 | 0 | 0.0434782608696 | 0.615341614831 | 0.615341614831 |
| market_calibration_bound159_compact_depth2 | 2026-10-24 | bundesliga | True | 0 | 0 | 0 | 0 | 0.037037037037 | 0.565408597229 | 0.565408597229 |
| market_calibration_bound159_compact_depth2 | 2026-10-24 | bundesliga | True | 1 | 80 | 0.130414287398 | 0 | 0.0434782608696 | 0.615341614831 | 0.615341614831 |
| market_calibration_bound159_expanded_depth1 | 2026-10-24 | bundesliga | True | 0 | 20 | 0.234582713318 | 0 | 0.037037037037 | 0.565408597229 | 0.565408597229 |
| market_calibration_bound159_expanded_depth1 | 2026-10-24 | bundesliga | True | 1 | 80 | 0.410894979311 | 0.150658607744 | 0.0434782608696 | 0.61245720038 | 0.613444070645 |
| market_calibration_bound159_expanded_depth2 | 2026-10-24 | bundesliga | True | 0 | 10 | 0.164907930695 | 0 | 0.037037037037 | 0.565408597229 | 0.565408597229 |
| market_calibration_bound159_expanded_depth2 | 2026-10-24 | bundesliga | True | 1 | 80 | 0.423481867373 | 0.117211867241 | 0.0434782608696 | 0.613426143591 | 0.614023474974 |
| market_calibration_bound159_compact_depth1 | 2026-10-24 | la_liga | True | 0 | 80 | 0.0918708868865 | 0.0918708868865 | 0.0526315789474 | 0.647699736036 | 0.648143960239 |
| market_calibration_bound159_compact_depth1 | 2026-10-24 | la_liga | True | 1 | 0 | 0 | 0 | 0.0666666666667 | 0.433922944376 | 0.433922944376 |
| market_calibration_bound159_compact_depth2 | 2026-10-24 | la_liga | True | 0 | 80 | 0.106176239968 | 0.106176239968 | 0.0526315789474 | 0.651407386996 | 0.652000723519 |
| market_calibration_bound159_compact_depth2 | 2026-10-24 | la_liga | True | 1 | 0 | 0 | 0 | 0.0666666666667 | 0.433922944376 | 0.433922944376 |
| market_calibration_bound159_expanded_depth1 | 2026-10-24 | la_liga | True | 0 | 80 | 0.251453706547 | 0.251453706547 | 0.0526315789474 | 0.641771557173 | 0.645099397517 |
| market_calibration_bound159_expanded_depth1 | 2026-10-24 | la_liga | True | 1 | 0 | 0 | 0 | 0.0666666666667 | 0.433922944376 | 0.433922944376 |
| market_calibration_bound159_expanded_depth2 | 2026-10-24 | la_liga | True | 0 | 80 | 0.236016764226 | 0.236016764226 | 0.0526315789474 | 0.638206436425 | 0.64113822132 |
| market_calibration_bound159_expanded_depth2 | 2026-10-24 | la_liga | True | 1 | 0 | 0 | 0 | 0.0666666666667 | 0.433922944376 | 0.433922944376 |
| market_calibration_bound159_compact_depth1 | 2026-10-24 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0416666666667 | 0.417853529008 | 0.417853529008 |
| market_calibration_bound159_compact_depth1 | 2026-10-24 | ligue_1 | True | 1 | 80 | 0.635495937717 | 0 | 0.0454545454545 | 0.491792799478 | 0.491792799478 |
| market_calibration_bound159_compact_depth2 | 2026-10-24 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0416666666667 | 0.417853529008 | 0.417853529008 |
| market_calibration_bound159_compact_depth2 | 2026-10-24 | ligue_1 | True | 1 | 40 | 0.4983513456 | 0 | 0.0454545454545 | 0.491792799478 | 0.491792799478 |
| market_calibration_bound159_expanded_depth1 | 2026-10-24 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0416666666667 | 0.417853529008 | 0.417853529008 |
| market_calibration_bound159_expanded_depth1 | 2026-10-24 | ligue_1 | True | 1 | 80 | 0.614889155477 | 0.0660663966641 | 0.0454545454545 | 0.491293965655 | 0.491492364236 |
| market_calibration_bound159_expanded_depth2 | 2026-10-24 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0416666666667 | 0.417853529008 | 0.417853529008 |
| market_calibration_bound159_expanded_depth2 | 2026-10-24 | ligue_1 | True | 1 | 40 | 0.46632117608 | 0 | 0.0454545454545 | 0.491792799478 | 0.491792799478 |
| market_calibration_bound159_compact_depth1 | 2026-10-24 | premier_league | True | 0 | 10 | 0.116561963379 | 0 | 0.0434782608696 | 0.490931921536 | 0.490931921536 |
| market_calibration_bound159_compact_depth1 | 2026-10-24 | premier_league | True | 1 | 20 | 0.105487871839 | 0 | 0.05 | 0.492662087602 | 0.492662087602 |
| market_calibration_bound159_compact_depth2 | 2026-10-24 | premier_league | True | 0 | 5 | 0.206036375565 | 0 | 0.0434782608696 | 0.490931921536 | 0.490931921536 |
| market_calibration_bound159_compact_depth2 | 2026-10-24 | premier_league | True | 1 | 0 | 0 | 0 | 0.05 | 0.492662087602 | 0.492662087602 |
| market_calibration_bound159_expanded_depth1 | 2026-10-24 | premier_league | True | 0 | 20 | 0.00682167798938 | 0.00682167798938 | 0.0434782608696 | 0.490872268834 | 0.490874292108 |
| market_calibration_bound159_expanded_depth1 | 2026-10-24 | premier_league | True | 1 | 80 | 0.210144898411 | 0 | 0.05 | 0.492662087602 | 0.492662087602 |
| market_calibration_bound159_expanded_depth2 | 2026-10-24 | premier_league | True | 0 | 40 | 0.0498519549687 | 0.0498519549687 | 0.0434782608696 | 0.489705629148 | 0.489813682079 |
| market_calibration_bound159_expanded_depth2 | 2026-10-24 | premier_league | True | 1 | 80 | 0.50316531936 | 0 | 0.05 | 0.492662087602 | 0.492662087602 |
| market_calibration_bound159_compact_depth1 | 2026-10-24 | serie_a | True | 0 | 10 | 0.0455846943962 | 0.0306218007943 | 0.05 | 0.298089091035 | 0.298135975769 |
| market_calibration_bound159_compact_depth1 | 2026-10-24 | serie_a | True | 1 | 40 | 0.60507199556 | 0 | 0.05 | 0.658805543817 | 0.658805543817 |
| market_calibration_bound159_compact_depth2 | 2026-10-24 | serie_a | True | 0 | 5 | 0.0554845850234 | 0 | 0.05 | 0.298183683178 | 0.298183683178 |
| market_calibration_bound159_compact_depth2 | 2026-10-24 | serie_a | True | 1 | 40 | 0.794166568678 | 0 | 0.05 | 0.658805543817 | 0.658805543817 |
| market_calibration_bound159_expanded_depth1 | 2026-10-24 | serie_a | True | 0 | 5 | 0.0219830269195 | 0.0219830269195 | 0.05 | 0.298033388685 | 0.298057551359 |
| market_calibration_bound159_expanded_depth1 | 2026-10-24 | serie_a | True | 1 | 80 | 0.265983043554 | 0 | 0.05 | 0.658805543817 | 0.658805543817 |
| market_calibration_bound159_expanded_depth2 | 2026-10-24 | serie_a | True | 0 | 10 | 0.106547104416 | 0.106547104416 | 0.05 | 0.296048412974 | 0.296616027247 |
| market_calibration_bound159_expanded_depth2 | 2026-10-24 | serie_a | True | 1 | 80 | 0.45434122174 | 0.154087251489 | 0.05 | 0.654135497928 | 0.655322641981 |
| market_calibration_bound159_compact_depth1 | 2026-10-25 | bundesliga | True | 0 | 10 | 0.023680834667 | 0 | 0.03125 | 0.594289008637 | 0.594289008637 |
| market_calibration_bound159_compact_depth1 | 2026-10-25 | bundesliga | True | 1 | 80 | 0.114190935832 | 0 | 0.0384615384615 | 0.665129147018 | 0.665129147018 |
| market_calibration_bound159_compact_depth2 | 2026-10-25 | bundesliga | True | 0 | 0 | 0 | 0 | 0.03125 | 0.594289008637 | 0.594289008637 |
| market_calibration_bound159_compact_depth2 | 2026-10-25 | bundesliga | True | 1 | 80 | 0.0498150015231 | 0 | 0.0384615384615 | 0.665129147018 | 0.665129147018 |
| market_calibration_bound159_expanded_depth1 | 2026-10-25 | bundesliga | True | 0 | 20 | 0.141024820989 | 0 | 0.03125 | 0.594289008637 | 0.594289008637 |
| market_calibration_bound159_expanded_depth1 | 2026-10-25 | bundesliga | True | 1 | 80 | 0.56036731406 | 0 | 0.0384615384615 | 0.665129147018 | 0.665129147018 |
| market_calibration_bound159_expanded_depth2 | 2026-10-25 | bundesliga | True | 0 | 10 | 0.0930900129298 | 0 | 0.03125 | 0.594289008637 | 0.594289008637 |
| market_calibration_bound159_expanded_depth2 | 2026-10-25 | bundesliga | True | 1 | 80 | 0.573499923615 | 0 | 0.0384615384615 | 0.665129147018 | 0.665129147018 |
| market_calibration_bound159_compact_depth1 | 2026-10-25 | la_liga | True | 0 | 80 | 0.565139851762 | 0 | 0.0526315789474 | 0.543954493399 | 0.543954493399 |
| market_calibration_bound159_compact_depth1 | 2026-10-25 | la_liga | True | 1 | 80 | 0.0121655089926 | 0.0121655089926 | 0.0625 | 0.575500265837 | 0.575509515812 |
| market_calibration_bound159_compact_depth2 | 2026-10-25 | la_liga | True | 0 | 80 | 0.506500592703 | 0 | 0.0526315789474 | 0.543954493399 | 0.543954493399 |
| market_calibration_bound159_compact_depth2 | 2026-10-25 | la_liga | True | 1 | 80 | 0.118205499461 | 0.118205499461 | 0.0625 | 0.561039342197 | 0.561912625954 |
| market_calibration_bound159_expanded_depth1 | 2026-10-25 | la_liga | True | 0 | 80 | 0.542932041486 | 0 | 0.0526315789474 | 0.543954493399 | 0.543954493399 |
| market_calibration_bound159_expanded_depth1 | 2026-10-25 | la_liga | True | 1 | 80 | 0.222803036727 | 0.222803036727 | 0.0625 | 0.54667575793 | 0.549778332503 |
| market_calibration_bound159_expanded_depth2 | 2026-10-25 | la_liga | True | 0 | 80 | 0.528925414853 | 0 | 0.0526315789474 | 0.543954493399 | 0.543954493399 |
| market_calibration_bound159_expanded_depth2 | 2026-10-25 | la_liga | True | 1 | 80 | 0.267699818043 | 0.267699818043 | 0.0625 | 0.531321100283 | 0.535800049819 |
| market_calibration_bound159_compact_depth1 | 2026-10-25 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0526315789474 | 0.387668039969 | 0.387668039969 |
| market_calibration_bound159_compact_depth1 | 2026-10-25 | ligue_1 | True | 1 | 80 | 0.805137345685 | 0 | 0.0555555555556 | 0.553116460198 | 0.553116460198 |
| market_calibration_bound159_compact_depth2 | 2026-10-25 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0526315789474 | 0.387668039969 | 0.387668039969 |
| market_calibration_bound159_compact_depth2 | 2026-10-25 | ligue_1 | True | 1 | 20 | 0.642762560277 | 0 | 0.0555555555556 | 0.553116460198 | 0.553116460198 |
| market_calibration_bound159_expanded_depth1 | 2026-10-25 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0526315789474 | 0.387668039969 | 0.387668039969 |
| market_calibration_bound159_expanded_depth1 | 2026-10-25 | ligue_1 | True | 1 | 80 | 0.729038500373 | 0 | 0.0555555555556 | 0.553116460198 | 0.553116460198 |
| market_calibration_bound159_expanded_depth2 | 2026-10-25 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.0526315789474 | 0.387668039969 | 0.387668039969 |
| market_calibration_bound159_expanded_depth2 | 2026-10-25 | ligue_1 | True | 1 | 40 | 0.629209593483 | 0 | 0.0555555555556 | 0.553116460198 | 0.553116460198 |
| market_calibration_bound159_compact_depth1 | 2026-10-25 | premier_league | True | 0 | 10 | 0.0323044721299 | 0 | 0.0434782608696 | 0.404625573752 | 0.404625573752 |
| market_calibration_bound159_compact_depth1 | 2026-10-25 | premier_league | True | 1 | 0 | 0 | 0 | 0.047619047619 | 0.519065631083 | 0.519065631083 |
| market_calibration_bound159_compact_depth2 | 2026-10-25 | premier_league | True | 0 | 5 | 0.14787865967 | 0.0814436390057 | 0.0434782608696 | 0.404032168037 | 0.404320562225 |
| market_calibration_bound159_compact_depth2 | 2026-10-25 | premier_league | True | 1 | 0 | 0 | 0 | 0.047619047619 | 0.519065631083 | 0.519065631083 |
| market_calibration_bound159_expanded_depth1 | 2026-10-25 | premier_league | True | 0 | 20 | 0.0911097855466 | 0 | 0.0434782608696 | 0.404625573752 | 0.404625573752 |
| market_calibration_bound159_expanded_depth1 | 2026-10-25 | premier_league | True | 1 | 80 | 0.0782576730093 | 0 | 0.047619047619 | 0.519065631083 | 0.519065631083 |
| market_calibration_bound159_expanded_depth2 | 2026-10-25 | premier_league | True | 0 | 40 | 0.0705583855035 | 0.0705583855035 | 0.0434782608696 | 0.403029986241 | 0.403246442144 |
| market_calibration_bound159_expanded_depth2 | 2026-10-25 | premier_league | True | 1 | 80 | 0.363367481201 | 0 | 0.047619047619 | 0.519065631083 | 0.519065631083 |
| market_calibration_bound159_compact_depth1 | 2026-10-25 | serie_a | True | 0 | 10 | 0.0860152575059 | 0.00734786059734 | 0.047619047619 | 0.299065473957 | 0.29906804496 |
| market_calibration_bound159_compact_depth1 | 2026-10-25 | serie_a | True | 1 | 40 | 0.57314893531 | 0 | 0.047619047619 | 0.650237542305 | 0.650237542305 |
| market_calibration_bound159_compact_depth2 | 2026-10-25 | serie_a | True | 0 | 5 | 0.0811918568989 | 0 | 0.047619047619 | 0.29907066601 | 0.29907066601 |
| market_calibration_bound159_compact_depth2 | 2026-10-25 | serie_a | True | 1 | 40 | 0.612302966717 | 0 | 0.047619047619 | 0.650237542305 | 0.650237542305 |
| market_calibration_bound159_expanded_depth1 | 2026-10-25 | serie_a | True | 0 | 10 | 0.0676187178111 | 0.0580530292277 | 0.047619047619 | 0.298747369482 | 0.298907853016 |
| market_calibration_bound159_expanded_depth1 | 2026-10-25 | serie_a | True | 1 | 80 | 0.249310198674 | 0.0105297829422 | 0.047619047619 | 0.650223673823 | 0.650228953648 |
| market_calibration_bound159_expanded_depth2 | 2026-10-25 | serie_a | True | 0 | 10 | 0.186681568265 | 0.0177246058026 | 0.047619047619 | 0.299039958196 | 0.299054918274 |
| market_calibration_bound159_expanded_depth2 | 2026-10-25 | serie_a | True | 1 | 80 | 0.395963875611 | 0.284879612229 | 0.047619047619 | 0.635506754842 | 0.639371345007 |
| market_calibration_bound159_compact_depth1 | 2026-10-26 | bundesliga | True | 0 | 10 | 0.0139435141618 | 0 | 0.0357142857143 | 0.488147344746 | 0.488147344746 |
| market_calibration_bound159_compact_depth1 | 2026-10-26 | bundesliga | True | 1 | 0 | 0 | 0 | 0.0416666666667 | 0.618507496684 | 0.618507496684 |
| market_calibration_bound159_compact_depth2 | 2026-10-26 | bundesliga | True | 0 | 0 | 0 | 0 | 0.0357142857143 | 0.488147344746 | 0.488147344746 |
| market_calibration_bound159_compact_depth2 | 2026-10-26 | bundesliga | True | 1 | 80 | 0.0635744779351 | 0 | 0.0416666666667 | 0.618507496684 | 0.618507496684 |
| market_calibration_bound159_expanded_depth1 | 2026-10-26 | bundesliga | True | 0 | 0 | 0 | 0 | 0.0357142857143 | 0.488147344746 | 0.488147344746 |
| market_calibration_bound159_expanded_depth1 | 2026-10-26 | bundesliga | True | 1 | 80 | 0.387878371701 | 0 | 0.0416666666667 | 0.618507496684 | 0.618507496684 |
| market_calibration_bound159_expanded_depth2 | 2026-10-26 | bundesliga | True | 0 | 0 | 0 | 0 | 0.0357142857143 | 0.488147344746 | 0.488147344746 |
| market_calibration_bound159_expanded_depth2 | 2026-10-26 | bundesliga | True | 1 | 80 | 0.524516402013 | 0 | 0.0416666666667 | 0.618507496684 | 0.618507496684 |
| market_calibration_bound159_compact_depth1 | 2026-10-26 | la_liga | True | 0 | 80 | 0.644912847587 | 0 | 0.0526315789474 | 0.536063572085 | 0.536063572085 |
| market_calibration_bound159_compact_depth1 | 2026-10-26 | la_liga | True | 1 | 80 | 0.144568603844 | 0.1203189258 | 0.0625 | 0.532799608723 | 0.533704398967 |
| market_calibration_bound159_compact_depth2 | 2026-10-26 | la_liga | True | 0 | 20 | 0.697291704661 | 0 | 0.0526315789474 | 0.536063572085 | 0.536063572085 |
| market_calibration_bound159_compact_depth2 | 2026-10-26 | la_liga | True | 1 | 80 | 0.236211024428 | 0.23107147948 | 0.0625 | 0.526361481106 | 0.529698607896 |
| market_calibration_bound159_expanded_depth1 | 2026-10-26 | la_liga | True | 0 | 80 | 0.559605443709 | 0 | 0.0526315789474 | 0.536063572085 | 0.536063572085 |
| market_calibration_bound159_expanded_depth1 | 2026-10-26 | la_liga | True | 1 | 80 | 0.146376086276 | 0.146376086276 | 0.0625 | 0.520785099983 | 0.522124222398 |
| market_calibration_bound159_expanded_depth2 | 2026-10-26 | la_liga | True | 0 | 80 | 0.527113746876 | 0 | 0.0526315789474 | 0.536063572085 | 0.536063572085 |
| market_calibration_bound159_expanded_depth2 | 2026-10-26 | la_liga | True | 1 | 80 | 0.202695710774 | 0.202695710774 | 0.0625 | 0.500243577119 | 0.502811424067 |
| market_calibration_bound159_compact_depth1 | 2026-10-26 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.05 | 0.467433474572 | 0.467433474572 |
| market_calibration_bound159_compact_depth1 | 2026-10-26 | ligue_1 | True | 1 | 80 | 0.654569048826 | 0 | 0.0555555555556 | 0.575477858606 | 0.575477858606 |
| market_calibration_bound159_compact_depth2 | 2026-10-26 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.05 | 0.467433474572 | 0.467433474572 |
| market_calibration_bound159_compact_depth2 | 2026-10-26 | ligue_1 | True | 1 | 20 | 0.476012730398 | 0 | 0.0555555555556 | 0.575477858606 | 0.575477858606 |
| market_calibration_bound159_expanded_depth1 | 2026-10-26 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.05 | 0.467433474572 | 0.467433474572 |
| market_calibration_bound159_expanded_depth1 | 2026-10-26 | ligue_1 | True | 1 | 40 | 0.601170613067 | 0.0198822948253 | 0.0555555555556 | 0.575421621492 | 0.575443582917 |
| market_calibration_bound159_expanded_depth2 | 2026-10-26 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.05 | 0.467433474572 | 0.467433474572 |
| market_calibration_bound159_expanded_depth2 | 2026-10-26 | ligue_1 | True | 1 | 20 | 0.579361735884 | 0 | 0.0555555555556 | 0.575477858606 | 0.575477858606 |
| market_calibration_bound159_compact_depth1 | 2026-10-26 | premier_league | True | 0 | 10 | 0.0108703371968 | 0 | 0.037037037037 | 0.4436764152 | 0.4436764152 |
| market_calibration_bound159_compact_depth1 | 2026-10-26 | premier_league | True | 1 | 0 | 0 | 0 | 0.0416666666667 | 0.55164836526 | 0.55164836526 |
| market_calibration_bound159_compact_depth2 | 2026-10-26 | premier_league | True | 0 | 5 | 0.118487738352 | 0.0470652572204 | 0.037037037037 | 0.443507562776 | 0.443589604941 |
| market_calibration_bound159_compact_depth2 | 2026-10-26 | premier_league | True | 1 | 0 | 0 | 0 | 0.0416666666667 | 0.55164836526 | 0.55164836526 |
| market_calibration_bound159_expanded_depth1 | 2026-10-26 | premier_league | True | 0 | 20 | 0.0451566425103 | 0.0451566425103 | 0.037037037037 | 0.443345344272 | 0.443420867323 |
| market_calibration_bound159_expanded_depth1 | 2026-10-26 | premier_league | True | 1 | 5 | 0.0584804954642 | 0 | 0.0416666666667 | 0.55164836526 | 0.55164836526 |
| market_calibration_bound159_expanded_depth2 | 2026-10-26 | premier_league | True | 0 | 0 | 0 | 0 | 0.037037037037 | 0.4436764152 | 0.4436764152 |
| market_calibration_bound159_expanded_depth2 | 2026-10-26 | premier_league | True | 1 | 80 | 0.361668224859 | 0 | 0.0416666666667 | 0.55164836526 | 0.55164836526 |
| market_calibration_bound159_compact_depth1 | 2026-10-26 | serie_a | True | 0 | 10 | 0.116919479147 | 0 | 0.0416666666667 | 0.426151975345 | 0.426151975345 |
| market_calibration_bound159_compact_depth1 | 2026-10-26 | serie_a | True | 1 | 40 | 0.457261966637 | 0.0785851509051 | 0.0454545454545 | 0.530618412113 | 0.530899122383 |
| market_calibration_bound159_compact_depth2 | 2026-10-26 | serie_a | True | 0 | 5 | 0.090278580563 | 0 | 0.0416666666667 | 0.426151975345 | 0.426151975345 |
| market_calibration_bound159_compact_depth2 | 2026-10-26 | serie_a | True | 1 | 40 | 0.518553227932 | 0.0583650812389 | 0.0454545454545 | 0.53086189464 | 0.531016734763 |
| market_calibration_bound159_expanded_depth1 | 2026-10-26 | serie_a | True | 0 | 10 | 0.107038987539 | 0.107038987539 | 0.0416666666667 | 0.424959040679 | 0.425436430048 |
| market_calibration_bound159_expanded_depth1 | 2026-10-26 | serie_a | True | 1 | 80 | 0.431841158325 | 0 | 0.0454545454545 | 0.531227584509 | 0.531227584509 |
| market_calibration_bound159_expanded_depth2 | 2026-10-26 | serie_a | True | 0 | 10 | 0.236521129074 | 0.236521129074 | 0.0416666666667 | 0.418897932475 | 0.421228859329 |
| market_calibration_bound159_expanded_depth2 | 2026-10-26 | serie_a | True | 1 | 80 | 0.683329737708 | 0 | 0.0454545454545 | 0.531227584509 | 0.531227584509 |
| market_calibration_bound159_compact_depth1 | 2026-10-27 | la_liga | True | 0 | 80 | 0.455495314492 | 0 | 0.0526315789474 | 0.531720441749 | 0.531720441749 |
| market_calibration_bound159_compact_depth1 | 2026-10-27 | la_liga | True | 1 | 80 | 0.212040372784 | 0.165037280884 | 0.0625 | 0.64338727507 | 0.645089606575 |
| market_calibration_bound159_compact_depth2 | 2026-10-27 | la_liga | True | 0 | 20 | 0.498213904727 | 0.0458932353147 | 0.0526315789474 | 0.531487304081 | 0.531598156136 |
| market_calibration_bound159_compact_depth2 | 2026-10-27 | la_liga | True | 1 | 80 | 0.317371476366 | 0 | 0.0625 | 0.647229939881 | 0.647229939881 |
| market_calibration_bound159_expanded_depth1 | 2026-10-27 | la_liga | True | 0 | 80 | 0.365535177424 | 0 | 0.0526315789474 | 0.531720441749 | 0.531720441749 |
| market_calibration_bound159_expanded_depth1 | 2026-10-27 | la_liga | True | 1 | 80 | 0.324441062852 | 0.324441062852 | 0.0625 | 0.620077985093 | 0.626656860297 |
| market_calibration_bound159_expanded_depth2 | 2026-10-27 | la_liga | True | 0 | 80 | 0.40367475407 | 0 | 0.0526315789474 | 0.531720441749 | 0.531720441749 |
| market_calibration_bound159_expanded_depth2 | 2026-10-27 | la_liga | True | 1 | 80 | 0.345595467186 | 0.345595467186 | 0.0625 | 0.606567530488 | 0.614032294672 |
| market_calibration_bound159_compact_depth1 | 2026-10-28 | serie_a | True | 0 | 10 | 0.0925711404415 | 0 | 0.0454545454545 | 0.445689835171 | 0.445689835171 |
| market_calibration_bound159_compact_depth1 | 2026-10-28 | serie_a | True | 1 | 40 | 0.581608926834 | 0 | 0.05 | 0.482871233288 | 0.482871233288 |
| market_calibration_bound159_compact_depth2 | 2026-10-28 | serie_a | True | 0 | 5 | 0.0678966292943 | 0 | 0.0454545454545 | 0.445689835171 | 0.445689835171 |
| market_calibration_bound159_compact_depth2 | 2026-10-28 | serie_a | True | 1 | 40 | 0.582460145973 | 0 | 0.05 | 0.482871233288 | 0.482871233288 |
| market_calibration_bound159_expanded_depth1 | 2026-10-28 | serie_a | True | 0 | 10 | 0.132906066105 | 0.0329265135814 | 0.0454545454545 | 0.445590271715 | 0.445639551501 |
| market_calibration_bound159_expanded_depth1 | 2026-10-28 | serie_a | True | 1 | 80 | 0.404409431955 | 0 | 0.05 | 0.482871233288 | 0.482871233288 |
| market_calibration_bound159_expanded_depth2 | 2026-10-28 | serie_a | True | 0 | 10 | 0.272590721576 | 0.136257735158 | 0.0454545454545 | 0.443866018609 | 0.444709935445 |
| market_calibration_bound159_expanded_depth2 | 2026-10-28 | serie_a | True | 1 | 80 | 0.614556896168 | 0 | 0.05 | 0.482871233288 | 0.482871233288 |
| market_calibration_bound159_compact_depth1 | 2026-10-29 | serie_a | True | 0 | 10 | 0.112460865522 | 0 | 0.0434782608696 | 0.432725044687 | 0.432725044687 |
| market_calibration_bound159_compact_depth1 | 2026-10-29 | serie_a | True | 1 | 40 | 0.44746069157 | 0 | 0.047619047619 | 0.372383103787 | 0.372383103787 |
| market_calibration_bound159_compact_depth2 | 2026-10-29 | serie_a | True | 0 | 5 | 0.0820989344146 | 0 | 0.0434782608696 | 0.432725044687 | 0.432725044687 |
| market_calibration_bound159_compact_depth2 | 2026-10-29 | serie_a | True | 1 | 80 | 0.46320769536 | 0.195796811395 | 0.047619047619 | 0.367590242713 | 0.369415785158 |
| market_calibration_bound159_expanded_depth1 | 2026-10-29 | serie_a | True | 0 | 10 | 0.120788914549 | 0.0703333789881 | 0.0434782608696 | 0.432290403084 | 0.432505480658 |
| market_calibration_bound159_expanded_depth1 | 2026-10-29 | serie_a | True | 1 | 80 | 0.208779999275 | 0 | 0.047619047619 | 0.372383103787 | 0.372383103787 |
| market_calibration_bound159_expanded_depth2 | 2026-10-29 | serie_a | True | 0 | 10 | 0.323267845384 | 0.147246280783 | 0.0434782608696 | 0.430689704109 | 0.431632376596 |
| market_calibration_bound159_expanded_depth2 | 2026-10-29 | serie_a | True | 1 | 80 | 0.425490989294 | 0 | 0.047619047619 | 0.372383103787 | 0.372383103787 |
| market_calibration_bound159_compact_depth1 | 2026-10-30 | serie_a | True | 0 | 5 | 0.0564495726403 | 0 | 0.0384615384615 | 0.447293961742 | 0.447293961742 |
| market_calibration_bound159_compact_depth1 | 2026-10-30 | serie_a | True | 1 | 40 | 0.488397560428 | 0 | 0.0434782608696 | 0.460069153168 | 0.460069153168 |
| market_calibration_bound159_compact_depth2 | 2026-10-30 | serie_a | True | 0 | 5 | 0.0376247586554 | 0 | 0.0384615384615 | 0.447293961742 | 0.447293961742 |
| market_calibration_bound159_compact_depth2 | 2026-10-30 | serie_a | True | 1 | 80 | 0.429798164723 | 0.20185826944 | 0.0434782608696 | 0.455553020608 | 0.45732461891 |
| market_calibration_bound159_expanded_depth1 | 2026-10-30 | serie_a | True | 0 | 10 | 0.111390499384 | 0 | 0.0384615384615 | 0.447293961742 | 0.447293961742 |
| market_calibration_bound159_expanded_depth1 | 2026-10-30 | serie_a | True | 1 | 80 | 0.192644328159 | 0 | 0.0434782608696 | 0.460069153168 | 0.460069153168 |
| market_calibration_bound159_expanded_depth2 | 2026-10-30 | serie_a | True | 0 | 10 | 0.263851183112 | 0.0619219687512 | 0.0384615384615 | 0.446972847471 | 0.44712032171 |
| market_calibration_bound159_expanded_depth2 | 2026-10-30 | serie_a | True | 1 | 80 | 0.434889985242 | 0 | 0.0434782608696 | 0.460069153168 | 0.460069153168 |

新增最高market_calibration_bound159_compact_depth1_round94_25混淆矩阵：[[95, 0, 23], [36, 8, 19], [31, 1, 45]]。
整日风险：{'method': 'resample_whole_Beijing_days_across_leagues_with_replacement', 'repetitions': 10000, 'seed': 731, 'blocks': 31, 'denominator': 'variable_bootstrap_size_original_evaluation_remains_258', 'accuracy_percentile95_percent': [50.56169332943487, 64.18951782521822], 'accuracy_delta_vs_round94_percentile95_points': [-4.075395048301452, 1.0638297872340425], 'positive_delta_fraction_descriptive_only': 0.0663, 'selection_bias_corrected': False, 'not_future_success_probability': True}。
