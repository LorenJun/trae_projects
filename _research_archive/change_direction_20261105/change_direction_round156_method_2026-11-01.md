# 第156轮：按本季监督量惩罚分支偏离盘口

完整258场、88个联赛/北京日窗口、1433场三盘历史；新增最高148/258，历史最高153/258，目标至少168/258。
概率质量及风险见下表。反复研究同一258场的选择偏差未校正，没有未触碰留出集；整日bootstrap仅描述，不激活生产。
模型保持155轮四项几何规格、逐日OOF、最近20可用历史日75%分选轮/校准、训练及校准季权重与13档平局偏移。唯一变化是两个分支最小化J=加权二元NLL+rho×alpha²，其中rho=1/(本季有效分支监督行数+8)。条件主客头只计非平局；常数8未搜索。J不是NLL。按J、轮数、alpha打破并列。所有训练、选轮、校准及rho计算排除目标北京日与未来；不筛场、不拼接联赛赢家。
48组求根算术、36组合成完整模型、16组校准污染、8组缓存变异及rho趋零验收先于真实训练。外层352次独立重拟合另核对分支监督量、rho、J、NLL与概率拼装。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_support156_compact_depth1 | 135 | 52.3256 | 0.970251 | 0.577291 | 0.061146 | 5/27 |
| market_support156_compact_depth1_market25 | 141 | 54.6512 | 0.961179 | 0.570126 | 0.091039 | 4/25 |
| market_support156_compact_depth1_round94_25 | 148 | 57.3643 | 0.960712 | 0.569919 | 0.061287 | 3/25 |
| market_support156_compact_depth2 | 138 | 53.4884 | 0.972751 | 0.578687 | 0.018322 | 6/29 |
| market_support156_compact_depth2_market25 | 142 | 55.0388 | 0.961550 | 0.570276 | 0.081802 | 4/26 |
| market_support156_compact_depth2_round94_25 | 145 | 56.2016 | 0.961105 | 0.570138 | 0.067100 | 4/26 |
| market_support156_expanded_depth1 | 141 | 54.6512 | 0.970362 | 0.576964 | 0.041862 | 4/25 |
| market_support156_expanded_depth1_market25 | 140 | 54.2636 | 0.960905 | 0.569833 | 0.084746 | 4/26 |
| market_support156_expanded_depth1_round94_25 | 147 | 56.9767 | 0.959982 | 0.569439 | 0.053040 | 3/25 |
| market_support156_expanded_depth2 | 135 | 52.3256 | 0.971568 | 0.577808 | 0.052912 | 4/27 |
| market_support156_expanded_depth2_market25 | 139 | 53.8760 | 0.960561 | 0.569721 | 0.067910 | 4/26 |
| market_support156_expanded_depth2_round94_25 | 145 | 56.2016 | 0.959795 | 0.569617 | 0.070112 | 2/24 |

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_support156_compact_depth1 | market_recent155_compact_depth1 | 6/3 | 3 | -0.013020 | -0.009246 |
| market_support156_compact_depth1_market25 | market_recent155_compact_depth1_market25 | 3/1 | 2 | -0.000560 | -0.000707 |
| market_support156_compact_depth1_round94_25 | market_recent155_compact_depth1_round94_25 | 5/0 | 5 | -0.001072 | -0.001204 |
| market_support156_compact_depth2 | market_recent155_compact_depth2 | 8/4 | 4 | -0.013692 | -0.009085 |
| market_support156_compact_depth2_market25 | market_recent155_compact_depth2_market25 | 4/0 | 4 | -0.001480 | -0.000992 |
| market_support156_compact_depth2_round94_25 | market_recent155_compact_depth2_round94_25 | 3/0 | 3 | -0.001998 | -0.001389 |
| market_support156_expanded_depth1 | market_recent155_expanded_depth1 | 19/2 | 17 | -0.013612 | -0.007862 |
| market_support156_expanded_depth1_market25 | market_recent155_expanded_depth1_market25 | 3/2 | 1 | -0.000431 | -0.000365 |
| market_support156_expanded_depth1_round94_25 | market_recent155_expanded_depth1_round94_25 | 3/0 | 3 | -0.000834 | -0.000827 |
| market_support156_expanded_depth2 | market_recent155_expanded_depth2 | 13/10 | 3 | -0.025390 | -0.014111 |
| market_support156_expanded_depth2_market25 | market_recent155_expanded_depth2_market25 | 2/1 | 1 | -0.001709 | -0.001178 |
| market_support156_expanded_depth2_round94_25 | market_recent155_expanded_depth2_round94_25 | 2/0 | 2 | -0.002060 | -0.001615 |

| 范围 | 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---|---:|---:|---:|---:|---:|
| by_league | bundesliga | market_support156_compact_depth1 | 36 | 20 | 1.042952 | 0.629337 | 0.203153 |
| by_league | bundesliga | market_support156_compact_depth1_market25 | 36 | 20 | 1.033076 | 0.622859 | 0.151333 |
| by_league | bundesliga | market_support156_compact_depth1_round94_25 | 36 | 21 | 1.023703 | 0.617170 | 0.187739 |
| by_league | bundesliga | market_support156_compact_depth2 | 36 | 20 | 1.047705 | 0.632126 | 0.175566 |
| by_league | bundesliga | market_support156_compact_depth2_market25 | 36 | 20 | 1.034175 | 0.623455 | 0.151268 |
| by_league | bundesliga | market_support156_compact_depth2_round94_25 | 36 | 21 | 1.024830 | 0.617828 | 0.187404 |
| by_league | bundesliga | market_support156_expanded_depth1 | 36 | 20 | 1.044688 | 0.628789 | 0.174535 |
| by_league | bundesliga | market_support156_expanded_depth1_market25 | 36 | 20 | 1.033200 | 0.622609 | 0.151903 |
| by_league | bundesliga | market_support156_expanded_depth1_round94_25 | 36 | 21 | 1.023881 | 0.616993 | 0.186906 |
| by_league | bundesliga | market_support156_expanded_depth2 | 36 | 19 | 1.053308 | 0.634440 | 0.170741 |
| by_league | bundesliga | market_support156_expanded_depth2_market25 | 36 | 20 | 1.034677 | 0.623679 | 0.152994 |
| by_league | bundesliga | market_support156_expanded_depth2_round94_25 | 36 | 21 | 1.025507 | 0.618388 | 0.214805 |
| by_league | la_liga | market_support156_compact_depth1 | 69 | 36 | 0.939179 | 0.559201 | 0.070172 |
| by_league | la_liga | market_support156_compact_depth1_market25 | 69 | 38 | 0.933925 | 0.553992 | 0.127084 |
| by_league | la_liga | market_support156_compact_depth1_round94_25 | 69 | 43 | 0.943313 | 0.558917 | 0.139900 |
| by_league | la_liga | market_support156_compact_depth2 | 69 | 38 | 0.939878 | 0.561185 | 0.049403 |
| by_league | la_liga | market_support156_compact_depth2_market25 | 69 | 40 | 0.933737 | 0.554011 | 0.125272 |
| by_league | la_liga | market_support156_compact_depth2_round94_25 | 69 | 42 | 0.942897 | 0.558813 | 0.102036 |
| by_league | la_liga | market_support156_expanded_depth1 | 69 | 40 | 0.934219 | 0.553792 | 0.088926 |
| by_league | la_liga | market_support156_expanded_depth1_market25 | 69 | 38 | 0.931842 | 0.552011 | 0.123065 |
| by_league | la_liga | market_support156_expanded_depth1_round94_25 | 69 | 42 | 0.940289 | 0.556541 | 0.123415 |
| by_league | la_liga | market_support156_expanded_depth2 | 69 | 37 | 0.925011 | 0.549831 | 0.135242 |
| by_league | la_liga | market_support156_expanded_depth2_market25 | 69 | 38 | 0.930041 | 0.551165 | 0.104815 |
| by_league | la_liga | market_support156_expanded_depth2_round94_25 | 69 | 42 | 0.938977 | 0.556058 | 0.132475 |
| by_league | ligue_1 | market_support156_compact_depth1 | 43 | 26 | 0.918719 | 0.542165 | 0.123032 |
| by_league | ligue_1 | market_support156_compact_depth1_market25 | 43 | 25 | 0.902026 | 0.528244 | 0.176597 |
| by_league | ligue_1 | market_support156_compact_depth1_round94_25 | 43 | 25 | 0.914415 | 0.532997 | 0.154751 |
| by_league | ligue_1 | market_support156_compact_depth2 | 43 | 26 | 0.924153 | 0.545972 | 0.112212 |
| by_league | ligue_1 | market_support156_compact_depth2_market25 | 43 | 25 | 0.903849 | 0.529487 | 0.149768 |
| by_league | ligue_1 | market_support156_compact_depth2_round94_25 | 43 | 25 | 0.915990 | 0.534034 | 0.156106 |
| by_league | ligue_1 | market_support156_expanded_depth1 | 43 | 26 | 0.915153 | 0.540341 | 0.107996 |
| by_league | ligue_1 | market_support156_expanded_depth1_market25 | 43 | 25 | 0.901371 | 0.527923 | 0.177154 |
| by_league | ligue_1 | market_support156_expanded_depth1_round94_25 | 43 | 26 | 0.913865 | 0.532708 | 0.131732 |
| by_league | ligue_1 | market_support156_expanded_depth2 | 43 | 26 | 0.919307 | 0.544171 | 0.105043 |
| by_league | ligue_1 | market_support156_expanded_depth2_market25 | 43 | 25 | 0.902425 | 0.528805 | 0.176718 |
| by_league | ligue_1 | market_support156_expanded_depth2_round94_25 | 43 | 25 | 0.914832 | 0.533715 | 0.153872 |
| by_league | premier_league | market_support156_compact_depth1 | 50 | 21 | 1.037291 | 0.626610 | 0.106473 |
| by_league | premier_league | market_support156_compact_depth1_market25 | 50 | 23 | 1.028774 | 0.619574 | 0.078202 |
| by_league | premier_league | market_support156_compact_depth1_round94_25 | 50 | 25 | 1.029227 | 0.621259 | 0.039789 |
| by_league | premier_league | market_support156_compact_depth2 | 50 | 22 | 1.033673 | 0.623942 | 0.086918 |
| by_league | premier_league | market_support156_compact_depth2_market25 | 50 | 23 | 1.027914 | 0.618989 | 0.078457 |
| by_league | premier_league | market_support156_compact_depth2_round94_25 | 50 | 25 | 1.028319 | 0.620666 | 0.039561 |
| by_league | premier_league | market_support156_expanded_depth1 | 50 | 22 | 1.045893 | 0.632963 | 0.068135 |
| by_league | premier_league | market_support156_expanded_depth1_market25 | 50 | 23 | 1.030545 | 0.620947 | 0.070531 |
| by_league | premier_league | market_support156_expanded_depth1_round94_25 | 50 | 24 | 1.030500 | 0.622529 | 0.023515 |
| by_league | premier_league | market_support156_expanded_depth2 | 50 | 21 | 1.049886 | 0.633934 | 0.090423 |
| by_league | premier_league | market_support156_expanded_depth2_market25 | 50 | 22 | 1.028685 | 0.620121 | 0.064393 |
| by_league | premier_league | market_support156_expanded_depth2_round94_25 | 50 | 24 | 1.028284 | 0.621751 | 0.017221 |
| by_league | serie_a | market_support156_compact_depth1 | 60 | 32 | 0.943426 | 0.550941 | 0.085434 |
| by_league | serie_a | market_support156_compact_depth1_market25 | 60 | 35 | 0.935449 | 0.545851 | 0.102610 |
| by_league | serie_a | market_support156_compact_depth1_round94_25 | 60 | 34 | 0.919011 | 0.537896 | 0.120388 |
| by_league | serie_a | market_support156_compact_depth2 | 60 | 32 | 0.949642 | 0.552483 | 0.134481 |
| by_league | serie_a | market_support156_compact_depth2_market25 | 60 | 34 | 0.936010 | 0.545709 | 0.117531 |
| by_league | serie_a | market_support156_compact_depth2_round94_25 | 60 | 32 | 0.920130 | 0.538317 | 0.132015 |
| by_league | serie_a | market_support156_expanded_depth1 | 60 | 33 | 0.943955 | 0.552097 | 0.083772 |
| by_league | serie_a | market_support156_expanded_depth1_market25 | 60 | 34 | 0.935582 | 0.546102 | 0.085990 |
| by_league | serie_a | market_support156_expanded_depth1_round94_25 | 60 | 34 | 0.918576 | 0.537819 | 0.119956 |
| by_league | serie_a | market_support156_expanded_depth2 | 60 | 32 | 0.948253 | 0.553335 | 0.103350 |
| by_league | serie_a | market_support156_expanded_depth2_market25 | 60 | 34 | 0.936085 | 0.546009 | 0.065008 |
| by_league | serie_a | market_support156_expanded_depth2_round94_25 | 60 | 33 | 0.919455 | 0.538233 | 0.157129 |
| by_month | 2026-09 | market_support156_compact_depth1 | 106 | 45 | 1.025883 | 0.618167 | 0.112581 |
| by_month | 2026-09 | market_support156_compact_depth1_market25 | 106 | 49 | 1.006667 | 0.603391 | 0.132075 |
| by_month | 2026-09 | market_support156_compact_depth1_round94_25 | 106 | 53 | 1.006614 | 0.602756 | 0.064785 |
| by_month | 2026-09 | market_support156_compact_depth2 | 106 | 48 | 1.027461 | 0.619101 | 0.077609 |
| by_month | 2026-09 | market_support156_compact_depth2_market25 | 106 | 51 | 1.006708 | 0.603355 | 0.123877 |
| by_month | 2026-09 | market_support156_compact_depth2_round94_25 | 106 | 53 | 1.006662 | 0.602636 | 0.066003 |
| by_month | 2026-09 | market_support156_expanded_depth1 | 106 | 47 | 1.023115 | 0.615052 | 0.109472 |
| by_month | 2026-09 | market_support156_expanded_depth1_market25 | 106 | 49 | 1.005766 | 0.602423 | 0.124111 |
| by_month | 2026-09 | market_support156_expanded_depth1_round94_25 | 106 | 53 | 1.005317 | 0.601591 | 0.056693 |
| by_month | 2026-09 | market_support156_expanded_depth2 | 106 | 47 | 1.005900 | 0.604378 | 0.098242 |
| by_month | 2026-09 | market_support156_expanded_depth2_market25 | 106 | 49 | 1.000809 | 0.599716 | 0.122345 |
| by_month | 2026-09 | market_support156_expanded_depth2_round94_25 | 106 | 53 | 1.000135 | 0.598934 | 0.080499 |
| by_month | 2026-10 | market_support156_compact_depth1 | 152 | 90 | 0.931454 | 0.548785 | 0.113352 |
| by_month | 2026-10 | market_support156_compact_depth1_market25 | 152 | 92 | 0.929458 | 0.546929 | 0.096960 |
| by_month | 2026-10 | market_support156_compact_depth1_round94_25 | 152 | 95 | 0.928702 | 0.547019 | 0.095582 |
| by_month | 2026-10 | market_support156_compact_depth2 | 152 | 90 | 0.934598 | 0.550503 | 0.069097 |
| by_month | 2026-10 | market_support156_compact_depth2_market25 | 152 | 91 | 0.930059 | 0.547207 | 0.081065 |
| by_month | 2026-10 | market_support156_compact_depth2_round94_25 | 152 | 92 | 0.929335 | 0.547475 | 0.092271 |
| by_month | 2026-10 | market_support156_expanded_depth1 | 152 | 94 | 0.933574 | 0.550402 | 0.105967 |
| by_month | 2026-10 | market_support156_expanded_depth1_market25 | 152 | 91 | 0.929620 | 0.547105 | 0.084111 |
| by_month | 2026-10 | market_support156_expanded_depth1_round94_25 | 152 | 94 | 0.928367 | 0.547016 | 0.089453 |
| by_month | 2026-10 | market_support156_expanded_depth2 | 152 | 88 | 0.947626 | 0.559278 | 0.083377 |
| by_month | 2026-10 | market_support156_expanded_depth2_market25 | 152 | 90 | 0.932494 | 0.548804 | 0.083934 |
| by_month | 2026-10 | market_support156_expanded_depth2_round94_25 | 152 | 92 | 0.931663 | 0.549173 | 0.084487 |

| 排序方案 | 主胜AUC | 平局AUC | 客胜AUC |
|---|---:|---:|---:|
| market | 0.719189 | 0.654701 | 0.730143 |
| round94_best | 0.717676 | 0.608628 | 0.732439 |
| market_support156_compact_depth1 | 0.707143 | 0.606512 | 0.725335 |
| market_support156_compact_depth1_market25 | 0.717312 | 0.635165 | 0.729354 |
| market_support156_compact_depth1_round94_25 | 0.720521 | 0.602686 | 0.735596 |
| market_support156_compact_depth2 | 0.703148 | 0.609768 | 0.721174 |
| market_support156_compact_depth2_market25 | 0.717797 | 0.635165 | 0.729569 |
| market_support156_compact_depth2_round94_25 | 0.720218 | 0.605128 | 0.734089 |
| market_support156_expanded_depth1 | 0.703148 | 0.598616 | 0.728134 |
| market_support156_expanded_depth1_market25 | 0.716889 | 0.634107 | 0.731291 |
| market_support156_expanded_depth1_round94_25 | 0.721005 | 0.603582 | 0.735955 |
| market_support156_expanded_depth2 | 0.699637 | 0.614001 | 0.719811 |
| market_support156_expanded_depth2_market25 | 0.716465 | 0.637444 | 0.729784 |
| market_support156_expanded_depth2_round94_25 | 0.720581 | 0.609687 | 0.733156 |

| 模型 | 北京日 | 联赛 | 学习 | 分支 | 轮数 | alpha | 本季监督 | rho | NLL | J |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| market_support156_compact_depth1 | 2026-09-04 | la_liga | True | 0 | 80 | 0.271013269133 | 0 | 0.125 | 0.479841958107 | 0.489022982113 |
| market_support156_compact_depth1 | 2026-09-04 | la_liga | True | 1 | 40 | 0.0775526203857 | 0 | 0.125 | 0.604244137914 | 0.60499593903 |
| market_support156_compact_depth1 | 2026-09-05 | la_liga | True | 0 | 80 | 0.31335486344 | 0 | 0.125 | 0.443058682352 | 0.455332591157 |
| market_support156_compact_depth1 | 2026-09-05 | la_liga | True | 1 | 0 | 0 | 0 | 0.125 | 0.666823814245 | 0.666823814245 |
| market_support156_compact_depth1 | 2026-09-06 | la_liga | True | 0 | 80 | 0.333359794749 | 0 | 0.125 | 0.466133231615 | 0.48002432571 |
| market_support156_compact_depth1 | 2026-09-06 | la_liga | True | 1 | 5 | 0.00841184504877 | 0 | 0.125 | 0.593319643396 | 0.593328488288 |
| market_support156_compact_depth1 | 2026-09-07 | la_liga | True | 0 | 80 | 0.28598011485 | 0 | 0.125 | 0.467267954911 | 0.477491033172 |
| market_support156_compact_depth1 | 2026-09-07 | la_liga | True | 1 | 80 | 0.134656519574 | 0 | 0.125 | 0.547049796163 | 0.549316343446 |
| market_support156_compact_depth1 | 2026-09-08 | la_liga | True | 0 | 80 | 0.313946809609 | 0 | 0.125 | 0.456636889228 | 0.468957214136 |
| market_support156_compact_depth1 | 2026-09-08 | la_liga | True | 1 | 80 | 0.164810495984 | 0 | 0.125 | 0.556773767543 | 0.560169079991 |
| market_support156_compact_depth1 | 2026-09-12 | la_liga | True | 0 | 80 | 0.312834518208 | 0 | 0.125 | 0.45432237739 | 0.466555556862 |
| market_support156_compact_depth1 | 2026-09-12 | la_liga | True | 1 | 80 | 0.175456222023 | 0 | 0.125 | 0.547294195461 | 0.551142306192 |
| market_support156_compact_depth1 | 2026-09-12 | ligue_1 | True | 0 | 80 | 0.00219445606971 | 0 | 0.125 | 0.686587759751 | 0.686588361705 |
| market_support156_compact_depth1 | 2026-09-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.521337667389 | 0.521337667389 |
| market_support156_compact_depth1 | 2026-09-12 | premier_league | True | 0 | 80 | 0.0340774626663 | 0 | 0.125 | 0.606213593896 | 0.606358753078 |
| market_support156_compact_depth1 | 2026-09-12 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.447243940429 | 0.447243940429 |
| market_support156_compact_depth1 | 2026-09-12 | serie_a | True | 0 | 20 | 0.00258662630232 | 0 | 0.125 | 0.730214377977 | 0.730215214306 |
| market_support156_compact_depth1 | 2026-09-12 | serie_a | True | 1 | 5 | 0.00971436482388 | 0 | 0.125 | 0.720764843429 | 0.720776639539 |
| market_support156_compact_depth1 | 2026-09-13 | la_liga | True | 0 | 40 | 0.19240923245 | 1 | 0.111111111111 | 0.538447071557 | 0.54256055075 |
| market_support156_compact_depth1 | 2026-09-13 | la_liga | True | 1 | 80 | 0.175456222023 | 0 | 0.125 | 0.547294195461 | 0.551142306192 |
| market_support156_compact_depth1 | 2026-09-13 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.685199714231 | 0.685199714231 |
| market_support156_compact_depth1 | 2026-09-13 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.480632149409 | 0.480632149409 |
| market_support156_compact_depth1 | 2026-09-13 | premier_league | True | 0 | 80 | 0.0710853319363 | 0 | 0.125 | 0.631381574766 | 0.632013215318 |
| market_support156_compact_depth1 | 2026-09-13 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.452831397614 | 0.452831397614 |
| market_support156_compact_depth1 | 2026-09-13 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.739502017028 | 0.739502017028 |
| market_support156_compact_depth1 | 2026-09-13 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.620011566469 | 0.620011566469 |
| market_support156_compact_depth1 | 2026-09-14 | la_liga | True | 0 | 80 | 0.303671148409 | 3 | 0.0909090909091 | 0.49175224259 | 0.500135530442 |
| market_support156_compact_depth1 | 2026-09-14 | la_liga | True | 1 | 40 | 0.386827861017 | 2 | 0.1 | 0.673593883917 | 0.688557463323 |
| market_support156_compact_depth1 | 2026-09-14 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.676637884525 | 0.676637884525 |
| market_support156_compact_depth1 | 2026-09-14 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.455451946413 | 0.455451946413 |
| market_support156_compact_depth1 | 2026-09-14 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.750874953037 | 0.750874953037 |
| market_support156_compact_depth1 | 2026-09-14 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.61502486193 | 0.61502486193 |
| market_support156_compact_depth1 | 2026-09-15 | la_liga | True | 0 | 80 | 0.455136036746 | 6 | 0.0714285714286 | 0.40982531742 | 0.42462166113 |
| market_support156_compact_depth1 | 2026-09-15 | la_liga | True | 1 | 80 | 0.498758538384 | 5 | 0.0769230769231 | 0.676533366346 | 0.695668757086 |
| market_support156_compact_depth1 | 2026-09-15 | premier_league | True | 0 | 80 | 0.0729569814533 | 0 | 0.125 | 0.611356836445 | 0.612022176588 |
| market_support156_compact_depth1 | 2026-09-15 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.464290173309 | 0.464290173309 |
| market_support156_compact_depth1 | 2026-09-15 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.74375871928 | 0.74375871928 |
| market_support156_compact_depth1 | 2026-09-15 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.660568619224 | 0.660568619224 |
| market_support156_compact_depth1 | 2026-09-16 | la_liga | True | 0 | 80 | 0.545633622211 | 9 | 0.0588235294118 | 0.49990367343 | 0.517416382235 |
| market_support156_compact_depth1 | 2026-09-16 | la_liga | True | 1 | 80 | 0.597898585108 | 6 | 0.0714285714286 | 0.655925439232 | 0.681459919095 |
| market_support156_compact_depth1 | 2026-09-17 | la_liga | True | 0 | 80 | 0.188588693674 | 11 | 0.0526315789474 | 0.554386313616 | 0.556258192321 |
| market_support156_compact_depth1 | 2026-09-17 | la_liga | True | 1 | 40 | 0.44077453891 | 7 | 0.0666666666667 | 0.657990983756 | 0.670943130033 |
| market_support156_compact_depth1 | 2026-09-18 | la_liga | True | 0 | 80 | 0.131558958614 | 14 | 0.0454545454545 | 0.535998972129 | 0.536785688474 |
| market_support156_compact_depth1 | 2026-09-18 | la_liga | True | 1 | 40 | 0.528675369857 | 10 | 0.0555555555556 | 0.652789728471 | 0.668317375509 |
| market_support156_compact_depth1 | 2026-09-19 | bundesliga | True | 0 | 80 | 0.223030098638 | 0 | 0.125 | 0.569053927088 | 0.575271730201 |
| market_support156_compact_depth1 | 2026-09-19 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.63488202501 | 0.63488202501 |
| market_support156_compact_depth1 | 2026-09-19 | la_liga | True | 0 | 80 | 0.337090520027 | 18 | 0.0384615384615 | 0.57516379341 | 0.579534178744 |
| market_support156_compact_depth1 | 2026-09-19 | la_liga | True | 1 | 40 | 0.436233102554 | 12 | 0.05 | 0.601108392785 | 0.610623358774 |
| market_support156_compact_depth1 | 2026-09-19 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.675061312197 | 0.675061312197 |
| market_support156_compact_depth1 | 2026-09-19 | ligue_1 | True | 1 | 10 | 0.00631916756837 | 0 | 0.125 | 0.465429168289 | 0.465434159774 |
| market_support156_compact_depth1 | 2026-09-19 | premier_league | True | 0 | 80 | 0.122673010115 | 0 | 0.125 | 0.608371762753 | 0.61025284618 |
| market_support156_compact_depth1 | 2026-09-19 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.466112052176 | 0.466112052176 |
| market_support156_compact_depth1 | 2026-09-19 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.753143486127 | 0.753143486127 |
| market_support156_compact_depth1 | 2026-09-19 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.618065071758 | 0.618065071758 |
| market_support156_compact_depth1 | 2026-09-20 | bundesliga | True | 0 | 80 | 0.152188946193 | 0 | 0.125 | 0.553501251773 | 0.556396436191 |
| market_support156_compact_depth1 | 2026-09-20 | bundesliga | True | 1 | 80 | 0.0109286231046 | 0 | 0.125 | 0.661246112727 | 0.661261042078 |
| market_support156_compact_depth1 | 2026-09-20 | la_liga | True | 0 | 80 | 0.260822105592 | 20 | 0.0357142857143 | 0.591517448653 | 0.59394702618 |
| market_support156_compact_depth1 | 2026-09-20 | la_liga | True | 1 | 40 | 0.412157611734 | 13 | 0.047619047619 | 0.598135624504 | 0.606224857691 |
| market_support156_compact_depth1 | 2026-09-20 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.684601016264 | 0.684601016264 |
| market_support156_compact_depth1 | 2026-09-20 | ligue_1 | True | 1 | 10 | 0.0155670322172 | 0 | 0.125 | 0.476026893076 | 0.476057184638 |
| market_support156_compact_depth1 | 2026-09-20 | premier_league | True | 0 | 80 | 0.0665811800034 | 0 | 0.125 | 0.619108250531 | 0.619662382222 |
| market_support156_compact_depth1 | 2026-09-20 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.466112052176 | 0.466112052176 |
| market_support156_compact_depth1 | 2026-09-20 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.691412388682 | 0.691412388682 |
| market_support156_compact_depth1 | 2026-09-20 | serie_a | True | 1 | 10 | 0.0124235989926 | 0 | 0.125 | 0.58677099256 | 0.586790285787 |
| market_support156_compact_depth1 | 2026-09-21 | bundesliga | True | 0 | 80 | 0.12552539184 | 0 | 0.125 | 0.536093806538 | 0.538063384538 |
| market_support156_compact_depth1 | 2026-09-21 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.623006901668 | 0.623006901668 |
| market_support156_compact_depth1 | 2026-09-21 | la_liga | True | 0 | 80 | 0.32692282798 | 21 | 0.0344827586207 | 0.572112917905 | 0.575798384645 |
| market_support156_compact_depth1 | 2026-09-21 | la_liga | True | 1 | 40 | 0.478830295184 | 14 | 0.0454545454545 | 0.617055985239 | 0.627477733039 |
| market_support156_compact_depth1 | 2026-09-21 | ligue_1 | True | 0 | 80 | 0.00966173686088 | 0 | 0.125 | 0.670888903043 | 0.670900571688 |
| market_support156_compact_depth1 | 2026-09-21 | ligue_1 | True | 1 | 10 | 0.0171521262646 | 0 | 0.125 | 0.551779579551 | 0.55181635398 |
| market_support156_compact_depth1 | 2026-09-21 | serie_a | True | 0 | 20 | 0.0674430289107 | 2 | 0.1 | 0.723811167776 | 0.724266023991 |
| market_support156_compact_depth1 | 2026-09-21 | serie_a | True | 1 | 40 | 0.0603947382217 | 1 | 0.111111111111 | 0.619055026212 | 0.619460306702 |
| market_support156_compact_depth1 | 2026-10-10 | bundesliga | True | 0 | 40 | 0.0819202011472 | 0 | 0.125 | 0.536585552438 | 0.537424417358 |
| market_support156_compact_depth1 | 2026-10-10 | bundesliga | True | 1 | 80 | 0.0798399072182 | 0 | 0.125 | 0.595483356162 | 0.59628015751 |
| market_support156_compact_depth1 | 2026-10-10 | la_liga | True | 0 | 80 | 0.323932693392 | 24 | 0.03125 | 0.533334853007 | 0.53661399019 |
| market_support156_compact_depth1 | 2026-10-10 | la_liga | True | 1 | 40 | 0.406894801624 | 17 | 0.04 | 0.636534906327 | 0.643157441511 |
| market_support156_compact_depth1 | 2026-10-10 | ligue_1 | True | 0 | 0 | 0 | 2 | 0.1 | 0.715230259709 | 0.715230259709 |
| market_support156_compact_depth1 | 2026-10-10 | ligue_1 | True | 1 | 0 | 0 | 1 | 0.111111111111 | 0.565265005605 | 0.565265005605 |
| market_support156_compact_depth1 | 2026-10-10 | premier_league | True | 0 | 80 | 0.0683785711855 | 0 | 0.125 | 0.630918648804 | 0.631503102429 |
| market_support156_compact_depth1 | 2026-10-10 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.54990317852 | 0.54990317852 |
| market_support156_compact_depth1 | 2026-10-10 | serie_a | True | 0 | 20 | 0.0779278938088 | 5 | 0.0769230769231 | 0.689771148913 | 0.690238284038 |
| market_support156_compact_depth1 | 2026-10-10 | serie_a | True | 1 | 40 | 0.174571937311 | 3 | 0.0909090909091 | 0.722661277245 | 0.725431764636 |
| market_support156_compact_depth1 | 2026-10-11 | bundesliga | True | 0 | 40 | 0.0791930342301 | 0 | 0.125 | 0.536227173034 | 0.537011115118 |
| market_support156_compact_depth1 | 2026-10-11 | bundesliga | True | 1 | 80 | 0.129566916029 | 0 | 0.125 | 0.625056717478 | 0.627155165694 |
| market_support156_compact_depth1 | 2026-10-11 | la_liga | True | 0 | 80 | 0.246759435338 | 27 | 0.0285714285714 | 0.511119669254 | 0.512859389795 |
| market_support156_compact_depth1 | 2026-10-11 | la_liga | True | 1 | 40 | 0.459422559781 | 20 | 0.0357142857143 | 0.582939397653 | 0.590477579383 |
| market_support156_compact_depth1 | 2026-10-11 | ligue_1 | True | 0 | 0 | 0 | 8 | 0.0625 | 0.797321170198 | 0.797321170198 |
| market_support156_compact_depth1 | 2026-10-11 | ligue_1 | True | 1 | 80 | 0.0107267557666 | 3 | 0.0909090909091 | 0.547285072422 | 0.547295532721 |
| market_support156_compact_depth1 | 2026-10-11 | premier_league | True | 0 | 40 | 0.23572042058 | 5 | 0.0769230769231 | 0.824728770519 | 0.829002933341 |
| market_support156_compact_depth1 | 2026-10-11 | premier_league | True | 1 | 20 | 0.0500460445677 | 2 | 0.1 | 0.678305578629 | 0.678556039286 |
| market_support156_compact_depth1 | 2026-10-11 | serie_a | True | 0 | 20 | 0.118287852671 | 7 | 0.0666666666667 | 0.641029832688 | 0.641962633761 |
| market_support156_compact_depth1 | 2026-10-11 | serie_a | True | 1 | 40 | 0.140519638416 | 5 | 0.0769230769231 | 0.777270087013 | 0.778788992303 |
| market_support156_compact_depth1 | 2026-10-12 | la_liga | True | 0 | 80 | 0.237805294264 | 29 | 0.027027027027 | 0.495370728429 | 0.49689914351 |
| market_support156_compact_depth1 | 2026-10-12 | la_liga | True | 1 | 40 | 0.341705857522 | 22 | 0.0333333333333 | 0.57586036363 | 0.579752460066 |
| market_support156_compact_depth1 | 2026-10-12 | ligue_1 | True | 0 | 0 | 0 | 9 | 0.0588235294118 | 0.776839211642 | 0.776839211642 |
| market_support156_compact_depth1 | 2026-10-12 | ligue_1 | True | 1 | 0 | 0 | 4 | 0.0833333333333 | 0.497571409612 | 0.497571409612 |
| market_support156_compact_depth1 | 2026-10-12 | serie_a | True | 0 | 20 | 0.163566240995 | 10 | 0.0555555555556 | 0.544515080484 | 0.546001409106 |
| market_support156_compact_depth1 | 2026-10-12 | serie_a | True | 1 | 40 | 0.113506705581 | 8 | 0.0625 | 0.62589569369 | 0.626700929453 |
| market_support156_compact_depth1 | 2026-10-13 | la_liga | True | 0 | 80 | 0.171975108576 | 32 | 0.025 | 0.542683280717 | 0.543422666666 |
| market_support156_compact_depth1 | 2026-10-13 | la_liga | True | 1 | 40 | 0.275901553862 | 23 | 0.0322580645161 | 0.615584371707 | 0.618039909366 |
| market_support156_compact_depth1 | 2026-10-13 | premier_league | True | 0 | 10 | 0.0676106967533 | 9 | 0.0588235294118 | 0.778023938156 | 0.778292832645 |
| market_support156_compact_depth1 | 2026-10-13 | premier_league | True | 1 | 20 | 0.100973362743 | 5 | 0.0769230769231 | 0.605928353335 | 0.606712631796 |
| market_support156_compact_depth1 | 2026-10-13 | serie_a | True | 0 | 20 | 0.131952284694 | 13 | 0.047619047619 | 0.538379196642 | 0.539208311186 |
| market_support156_compact_depth1 | 2026-10-13 | serie_a | True | 1 | 40 | 0.262042465515 | 10 | 0.0555555555556 | 0.646285906755 | 0.650100698629 |
| market_support156_compact_depth1 | 2026-10-17 | bundesliga | True | 0 | 40 | 0.0945460734794 | 0 | 0.125 | 0.567690243964 | 0.568807613966 |
| market_support156_compact_depth1 | 2026-10-17 | bundesliga | True | 1 | 80 | 0.101644912775 | 0 | 0.125 | 0.612680637156 | 0.613972098192 |
| market_support156_compact_depth1 | 2026-10-17 | la_liga | True | 0 | 80 | 0.125711593952 | 36 | 0.0227272727273 | 0.519764163768 | 0.52012333206 |
| market_support156_compact_depth1 | 2026-10-17 | la_liga | True | 1 | 40 | 0.393575566587 | 27 | 0.0285714285714 | 0.590470884965 | 0.594896648583 |
| market_support156_compact_depth1 | 2026-10-17 | ligue_1 | True | 0 | 0 | 0 | 11 | 0.0526315789474 | 0.719382717374 | 0.719382717374 |
| market_support156_compact_depth1 | 2026-10-17 | ligue_1 | True | 1 | 80 | 0.140494080092 | 6 | 0.0714285714286 | 0.484058704881 | 0.485468603919 |
| market_support156_compact_depth1 | 2026-10-17 | premier_league | True | 0 | 5 | 0.0511084223091 | 10 | 0.0555555555556 | 0.759689638147 | 0.759834753193 |
| market_support156_compact_depth1 | 2026-10-17 | premier_league | True | 1 | 20 | 0.0568595380731 | 6 | 0.0714285714286 | 0.607806269286 | 0.608037198362 |
| market_support156_compact_depth1 | 2026-10-17 | serie_a | True | 0 | 20 | 0.141140777184 | 18 | 0.0384615384615 | 0.568399708298 | 0.569165889798 |
| market_support156_compact_depth1 | 2026-10-17 | serie_a | True | 1 | 80 | 0.444804309501 | 13 | 0.047619047619 | 0.669561261038 | 0.678982731216 |
| market_support156_compact_depth1 | 2026-10-18 | bundesliga | True | 0 | 10 | 0.049916770021 | 5 | 0.0769230769231 | 0.530739096883 | 0.530930764878 |
| market_support156_compact_depth1 | 2026-10-18 | bundesliga | True | 1 | 80 | 0.132146901524 | 4 | 0.0833333333333 | 0.55510219573 | 0.556557429362 |
| market_support156_compact_depth1 | 2026-10-18 | la_liga | True | 0 | 80 | 0.215746526623 | 39 | 0.0212765957447 | 0.528821937598 | 0.529812290018 |
| market_support156_compact_depth1 | 2026-10-18 | la_liga | True | 1 | 40 | 0.211180979987 | 29 | 0.027027027027 | 0.587393234826 | 0.588598570131 |
| market_support156_compact_depth1 | 2026-10-18 | ligue_1 | True | 0 | 0 | 0 | 17 | 0.04 | 0.623742112042 | 0.623742112042 |
| market_support156_compact_depth1 | 2026-10-18 | ligue_1 | True | 1 | 80 | 0.579624280386 | 12 | 0.05 | 0.50275409243 | 0.519552307751 |
| market_support156_compact_depth1 | 2026-10-18 | premier_league | True | 0 | 5 | 0.0291848950881 | 15 | 0.0434782608696 | 0.662974532213 | 0.663011565174 |
| market_support156_compact_depth1 | 2026-10-18 | premier_league | True | 1 | 20 | 0.00906827908487 | 11 | 0.0526315789474 | 0.664826757679 | 0.664831085767 |
| market_support156_compact_depth1 | 2026-10-18 | serie_a | True | 0 | 20 | 0.150830385711 | 20 | 0.0357142857143 | 0.543515622681 | 0.544328115725 |
| market_support156_compact_depth1 | 2026-10-18 | serie_a | True | 1 | 40 | 0.455720903186 | 15 | 0.0434782608696 | 0.624117883171 | 0.633147515414 |
| market_support156_compact_depth1 | 2026-10-19 | la_liga | True | 0 | 80 | 0.188584628758 | 40 | 0.0208333333333 | 0.520288121845 | 0.521029041891 |
| market_support156_compact_depth1 | 2026-10-19 | la_liga | True | 1 | 40 | 0.194933870583 | 30 | 0.0263157894737 | 0.579961293398 | 0.580961272711 |
| market_support156_compact_depth1 | 2026-10-19 | ligue_1 | True | 0 | 0 | 0 | 18 | 0.0384615384615 | 0.614475310987 | 0.614475310987 |
| market_support156_compact_depth1 | 2026-10-19 | ligue_1 | True | 1 | 80 | 0.386803066776 | 13 | 0.047619047619 | 0.497437769245 | 0.504562369839 |
| market_support156_compact_depth1 | 2026-10-19 | serie_a | True | 0 | 80 | 0.22521311637 | 21 | 0.0344827586207 | 0.510793602165 | 0.512542600364 |
| market_support156_compact_depth1 | 2026-10-19 | serie_a | True | 1 | 40 | 0.500400539553 | 16 | 0.0416666666667 | 0.632755604068 | 0.643188966567 |
| market_support156_compact_depth1 | 2026-10-20 | la_liga | True | 0 | 80 | 0.0209383130103 | 42 | 0.02 | 0.527443347552 | 0.527452115811 |
| market_support156_compact_depth1 | 2026-10-20 | la_liga | True | 1 | 80 | 0.0270831652235 | 31 | 0.025641025641 | 0.502677945409 | 0.502696753046 |
| market_support156_compact_depth1 | 2026-10-20 | premier_league | True | 0 | 10 | 0.109373808946 | 20 | 0.0357142857143 | 0.679054948671 | 0.67948218546 |
| market_support156_compact_depth1 | 2026-10-20 | premier_league | True | 1 | 20 | 0.130241503804 | 14 | 0.0454545454545 | 0.684107042036 | 0.684878080641 |
| market_support156_compact_depth1 | 2026-10-20 | serie_a | True | 0 | 80 | 0.238040648051 | 26 | 0.0294117647059 | 0.490124565211 | 0.491791134332 |
| market_support156_compact_depth1 | 2026-10-20 | serie_a | True | 1 | 40 | 0.553879518044 | 20 | 0.0357142857143 | 0.564601444878 | 0.575557963468 |
| market_support156_compact_depth1 | 2026-10-22 | la_liga | True | 0 | 0 | 0 | 41 | 0.0204081632653 | 0.561523534296 | 0.561523534296 |
| market_support156_compact_depth1 | 2026-10-22 | la_liga | True | 1 | 0 | 0 | 29 | 0.027027027027 | 0.466117401752 | 0.466117401752 |
| market_support156_compact_depth1 | 2026-10-24 | bundesliga | True | 0 | 10 | 0.0302614690869 | 8 | 0.0625 | 0.540928384657 | 0.540985619439 |
| market_support156_compact_depth1 | 2026-10-24 | bundesliga | True | 1 | 80 | 0.156147596995 | 6 | 0.0714285714286 | 0.557137452559 | 0.558879029134 |
| market_support156_compact_depth1 | 2026-10-24 | la_liga | True | 0 | 0 | 0 | 39 | 0.0212765957447 | 0.548138349893 | 0.548138349893 |
| market_support156_compact_depth1 | 2026-10-24 | la_liga | True | 1 | 0 | 0 | 28 | 0.0277777777778 | 0.464467752673 | 0.464467752673 |
| market_support156_compact_depth1 | 2026-10-24 | ligue_1 | True | 0 | 0 | 0 | 20 | 0.0357142857143 | 0.564648667019 | 0.564648667019 |
| market_support156_compact_depth1 | 2026-10-24 | ligue_1 | True | 1 | 80 | 0.624980025761 | 15 | 0.0434782608696 | 0.467256780838 | 0.484239390951 |
| market_support156_compact_depth1 | 2026-10-24 | premier_league | True | 0 | 10 | 0.11016344974 | 25 | 0.030303030303 | 0.65239803844 | 0.652765795582 |
| market_support156_compact_depth1 | 2026-10-24 | premier_league | True | 1 | 20 | 0.101470850547 | 18 | 0.0384615384615 | 0.640725568867 | 0.641121581695 |
| market_support156_compact_depth1 | 2026-10-24 | serie_a | True | 0 | 20 | 0.0505192933086 | 28 | 0.0277777777778 | 0.550360622811 | 0.550431517228 |
| market_support156_compact_depth1 | 2026-10-24 | serie_a | True | 1 | 40 | 0.5795512339 | 20 | 0.0357142857143 | 0.560238035246 | 0.572233736414 |
| market_support156_compact_depth1 | 2026-10-25 | bundesliga | True | 0 | 10 | 0.0192114665256 | 9 | 0.0588235294118 | 0.518500407456 | 0.51852211807 |
| market_support156_compact_depth1 | 2026-10-25 | bundesliga | True | 1 | 80 | 0.0593440239443 | 7 | 0.0666666666667 | 0.600205893867 | 0.600440674745 |
| market_support156_compact_depth1 | 2026-10-25 | la_liga | True | 0 | 80 | 0.333836892179 | 40 | 0.0208333333333 | 0.573362499092 | 0.575684313062 |
| market_support156_compact_depth1 | 2026-10-25 | la_liga | True | 1 | 0 | 0 | 28 | 0.0277777777778 | 0.457719719147 | 0.457719719147 |
| market_support156_compact_depth1 | 2026-10-25 | ligue_1 | True | 0 | 0 | 0 | 26 | 0.0294117647059 | 0.536590515656 | 0.536590515656 |
| market_support156_compact_depth1 | 2026-10-25 | ligue_1 | True | 1 | 80 | 0.801936333471 | 20 | 0.0357142857143 | 0.437315011848 | 0.460282936239 |
| market_support156_compact_depth1 | 2026-10-25 | premier_league | True | 0 | 0 | 0 | 29 | 0.027027027027 | 0.667949620626 | 0.667949620626 |
| market_support156_compact_depth1 | 2026-10-25 | premier_league | True | 1 | 0 | 0 | 20 | 0.0357142857143 | 0.639644626423 | 0.639644626423 |
| market_support156_compact_depth1 | 2026-10-25 | serie_a | True | 0 | 20 | 0.0939217010098 | 30 | 0.0263157894737 | 0.534196521014 | 0.534428660117 |
| market_support156_compact_depth1 | 2026-10-25 | serie_a | True | 1 | 40 | 0.538345375182 | 22 | 0.0333333333333 | 0.558310633487 | 0.567971158253 |
| market_support156_compact_depth1 | 2026-10-26 | bundesliga | True | 0 | 0 | 0 | 15 | 0.0434782608696 | 0.607757371873 | 0.607757371873 |
| market_support156_compact_depth1 | 2026-10-26 | bundesliga | True | 1 | 0 | 0 | 11 | 0.0526315789474 | 0.663815017246 | 0.663815017246 |
| market_support156_compact_depth1 | 2026-10-26 | la_liga | True | 0 | 80 | 0.411475551871 | 41 | 0.0204081632653 | 0.581824621595 | 0.585279971182 |
| market_support156_compact_depth1 | 2026-10-26 | la_liga | True | 1 | 80 | 0.122145148838 | 28 | 0.0277777777778 | 0.427561561247 | 0.427975990063 |
| market_support156_compact_depth1 | 2026-10-26 | ligue_1 | True | 0 | 0 | 0 | 27 | 0.0285714285714 | 0.520428598618 | 0.520428598618 |
| market_support156_compact_depth1 | 2026-10-26 | ligue_1 | True | 1 | 80 | 0.657816670691 | 21 | 0.0344827586207 | 0.453429892415 | 0.46835136732 |
| market_support156_compact_depth1 | 2026-10-26 | premier_league | True | 0 | 0 | 0 | 30 | 0.0263157894737 | 0.658663375013 | 0.658663375013 |
| market_support156_compact_depth1 | 2026-10-26 | premier_league | True | 1 | 0 | 0 | 21 | 0.0344827586207 | 0.658418476438 | 0.658418476438 |
| market_support156_compact_depth1 | 2026-10-26 | serie_a | True | 0 | 20 | 0.138841584136 | 32 | 0.025 | 0.521326651993 | 0.52180857663 |
| market_support156_compact_depth1 | 2026-10-26 | serie_a | True | 1 | 40 | 0.448451166882 | 24 | 0.03125 | 0.596598107571 | 0.602882746605 |
| market_support156_compact_depth1 | 2026-10-27 | la_liga | True | 0 | 80 | 0.243956347165 | 39 | 0.0212765957447 | 0.548026814684 | 0.549293084882 |
| market_support156_compact_depth1 | 2026-10-27 | la_liga | True | 1 | 80 | 0.202579488655 | 28 | 0.0277777777778 | 0.442471975064 | 0.443611931987 |
| market_support156_compact_depth1 | 2026-10-28 | serie_a | True | 0 | 10 | 0.115884791969 | 36 | 0.0227272727273 | 0.49469434141 | 0.494999552433 |
| market_support156_compact_depth1 | 2026-10-28 | serie_a | True | 1 | 40 | 0.55682150323 | 28 | 0.0277777777778 | 0.57689780165 | 0.58551030683 |
| market_support156_compact_depth1 | 2026-10-29 | serie_a | True | 0 | 10 | 0.134569780238 | 38 | 0.0217391304348 | 0.485589165913 | 0.485982840386 |
| market_support156_compact_depth1 | 2026-10-29 | serie_a | True | 1 | 80 | 0.383730409779 | 30 | 0.0263157894737 | 0.605437207215 | 0.60931218162 |
| market_support156_compact_depth1 | 2026-10-30 | serie_a | True | 0 | 10 | 0.0785630648329 | 40 | 0.0208333333333 | 0.487340472384 | 0.48746905895 |
| market_support156_compact_depth1 | 2026-10-30 | serie_a | True | 1 | 40 | 0.453556798822 | 32 | 0.025 | 0.600290156578 | 0.605433000822 |
| market_support156_compact_depth2 | 2026-09-04 | la_liga | True | 0 | 80 | 0.322297562362 | 0 | 0.125 | 0.470125173526 | 0.483109638364 |
| market_support156_compact_depth2 | 2026-09-04 | la_liga | True | 1 | 20 | 0.10455416373 | 0 | 0.125 | 0.602999407292 | 0.604365853936 |
| market_support156_compact_depth2 | 2026-09-05 | la_liga | True | 0 | 80 | 0.379248289263 | 0 | 0.125 | 0.428880930141 | 0.446859588255 |
| market_support156_compact_depth2 | 2026-09-05 | la_liga | True | 1 | 20 | 0.012361897086 | 0 | 0.125 | 0.666783321363 | 0.666802423425 |
| market_support156_compact_depth2 | 2026-09-06 | la_liga | True | 0 | 80 | 0.375494878402 | 0 | 0.125 | 0.456191469704 | 0.473816020167 |
| market_support156_compact_depth2 | 2026-09-06 | la_liga | True | 1 | 20 | 0.0634394868515 | 0 | 0.125 | 0.592272201421 | 0.592775272483 |
| market_support156_compact_depth2 | 2026-09-07 | la_liga | True | 0 | 80 | 0.359476440817 | 0 | 0.125 | 0.453102162181 | 0.469255076119 |
| market_support156_compact_depth2 | 2026-09-07 | la_liga | True | 1 | 40 | 0.165107527654 | 0 | 0.125 | 0.544545437594 | 0.547952999555 |
| market_support156_compact_depth2 | 2026-09-08 | la_liga | True | 0 | 80 | 0.419439533287 | 0 | 0.125 | 0.434848419644 | 0.456839609905 |
| market_support156_compact_depth2 | 2026-09-08 | la_liga | True | 1 | 80 | 0.195663109336 | 0 | 0.125 | 0.552881757959 | 0.557667264503 |
| market_support156_compact_depth2 | 2026-09-12 | la_liga | True | 0 | 80 | 0.417861270464 | 0 | 0.125 | 0.432720035902 | 0.454546041072 |
| market_support156_compact_depth2 | 2026-09-12 | la_liga | True | 1 | 80 | 0.212330771268 | 0 | 0.125 | 0.542330858718 | 0.547966403271 |
| market_support156_compact_depth2 | 2026-09-12 | ligue_1 | True | 0 | 5 | 0.00374829516279 | 0 | 0.125 | 0.686585597915 | 0.686587354129 |
| market_support156_compact_depth2 | 2026-09-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.521337667389 | 0.521337667389 |
| market_support156_compact_depth2 | 2026-09-12 | premier_league | True | 0 | 40 | 0.00973706989665 | 0 | 0.125 | 0.606500549221 | 0.606512400537 |
| market_support156_compact_depth2 | 2026-09-12 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.447243940429 | 0.447243940429 |
| market_support156_compact_depth2 | 2026-09-12 | serie_a | True | 0 | 10 | 0.0722840473644 | 0 | 0.125 | 0.72886409389 | 0.729517216828 |
| market_support156_compact_depth2 | 2026-09-12 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.720788475066 | 0.720788475066 |
| market_support156_compact_depth2 | 2026-09-13 | la_liga | True | 0 | 80 | 0.306849831701 | 1 | 0.111111111111 | 0.523635250056 | 0.534097118858 |
| market_support156_compact_depth2 | 2026-09-13 | la_liga | True | 1 | 80 | 0.212330771268 | 0 | 0.125 | 0.542330858718 | 0.547966403271 |
| market_support156_compact_depth2 | 2026-09-13 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.685199714231 | 0.685199714231 |
| market_support156_compact_depth2 | 2026-09-13 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.480632149409 | 0.480632149409 |
| market_support156_compact_depth2 | 2026-09-13 | premier_league | True | 0 | 0 | 0 | 0 | 0.125 | 0.632733484226 | 0.632733484226 |
| market_support156_compact_depth2 | 2026-09-13 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.452831397614 | 0.452831397614 |
| market_support156_compact_depth2 | 2026-09-13 | serie_a | True | 0 | 20 | 0.0618476465885 | 0 | 0.125 | 0.738456943697 | 0.73893508512 |
| market_support156_compact_depth2 | 2026-09-13 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.620011566469 | 0.620011566469 |
| market_support156_compact_depth2 | 2026-09-14 | la_liga | True | 0 | 80 | 0.436525721568 | 3 | 0.0909090909091 | 0.470754473283 | 0.488077628336 |
| market_support156_compact_depth2 | 2026-09-14 | la_liga | True | 1 | 80 | 0.371258248014 | 2 | 0.1 | 0.671997269103 | 0.685780537775 |
| market_support156_compact_depth2 | 2026-09-14 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.676637884525 | 0.676637884525 |
| market_support156_compact_depth2 | 2026-09-14 | ligue_1 | True | 1 | 20 | 0.00466175833501 | 0 | 0.125 | 0.45544642318 | 0.455449139679 |
| market_support156_compact_depth2 | 2026-09-14 | serie_a | True | 0 | 20 | 0.0597653154442 | 0 | 0.125 | 0.749896095681 | 0.750342582297 |
| market_support156_compact_depth2 | 2026-09-14 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.61502486193 | 0.61502486193 |
| market_support156_compact_depth2 | 2026-09-15 | la_liga | True | 0 | 80 | 0.542824340833 | 6 | 0.0714285714286 | 0.395253215745 | 0.416300234673 |
| market_support156_compact_depth2 | 2026-09-15 | la_liga | True | 1 | 80 | 0.490537219484 | 5 | 0.0769230769231 | 0.675693281492 | 0.694203032545 |
| market_support156_compact_depth2 | 2026-09-15 | premier_league | True | 0 | 0 | 0 | 0 | 0.125 | 0.612780906576 | 0.612780906576 |
| market_support156_compact_depth2 | 2026-09-15 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.464290173309 | 0.464290173309 |
| market_support156_compact_depth2 | 2026-09-15 | serie_a | True | 0 | 10 | 0.035455495309 | 0 | 0.125 | 0.743433739725 | 0.743590876243 |
| market_support156_compact_depth2 | 2026-09-15 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.660568619224 | 0.660568619224 |
| market_support156_compact_depth2 | 2026-09-16 | la_liga | True | 0 | 80 | 0.426148775418 | 9 | 0.0588235294118 | 0.513922814561 | 0.52460533096 |
| market_support156_compact_depth2 | 2026-09-16 | la_liga | True | 1 | 80 | 0.573245987226 | 6 | 0.0714285714286 | 0.65718039379 | 0.680652605352 |
| market_support156_compact_depth2 | 2026-09-17 | la_liga | True | 0 | 10 | 0.106222628261 | 11 | 0.0526315789474 | 0.557629257069 | 0.558223112161 |
| market_support156_compact_depth2 | 2026-09-17 | la_liga | True | 1 | 40 | 0.439273504263 | 7 | 0.0666666666667 | 0.656743207013 | 0.669607287783 |
| market_support156_compact_depth2 | 2026-09-18 | la_liga | True | 0 | 10 | 0.0483563347114 | 14 | 0.0454545454545 | 0.537672855593 | 0.537779143553 |
| market_support156_compact_depth2 | 2026-09-18 | la_liga | True | 1 | 40 | 0.439033351588 | 10 | 0.0555555555556 | 0.663443761195 | 0.674152110295 |
| market_support156_compact_depth2 | 2026-09-19 | bundesliga | True | 0 | 80 | 0.276575868744 | 0 | 0.125 | 0.559560609453 | 0.569122385849 |
| market_support156_compact_depth2 | 2026-09-19 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.63488202501 | 0.63488202501 |
| market_support156_compact_depth2 | 2026-09-19 | la_liga | True | 0 | 80 | 0.181795705495 | 18 | 0.0384615384615 | 0.58252687933 | 0.583798020812 |
| market_support156_compact_depth2 | 2026-09-19 | la_liga | True | 1 | 20 | 0.387849329769 | 12 | 0.05 | 0.606877102437 | 0.614398457567 |
| market_support156_compact_depth2 | 2026-09-19 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.675061312197 | 0.675061312197 |
| market_support156_compact_depth2 | 2026-09-19 | ligue_1 | True | 1 | 20 | 0.0456817564769 | 0 | 0.125 | 0.46490832272 | 0.46516917558 |
| market_support156_compact_depth2 | 2026-09-19 | premier_league | True | 0 | 0 | 0 | 0 | 0.125 | 0.612399648172 | 0.612399648172 |
| market_support156_compact_depth2 | 2026-09-19 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.466112052176 | 0.466112052176 |
| market_support156_compact_depth2 | 2026-09-19 | serie_a | True | 0 | 20 | 0.0414672439593 | 0 | 0.125 | 0.752675555852 | 0.752890497392 |
| market_support156_compact_depth2 | 2026-09-19 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.618065071758 | 0.618065071758 |
| market_support156_compact_depth2 | 2026-09-20 | bundesliga | True | 0 | 80 | 0.141314093654 | 0 | 0.125 | 0.553917942527 | 0.55641415166 |
| market_support156_compact_depth2 | 2026-09-20 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.661280245933 | 0.661280245933 |
| market_support156_compact_depth2 | 2026-09-20 | la_liga | True | 0 | 10 | 0.259693874972 | 20 | 0.0357142857143 | 0.592320412748 | 0.59472901663 |
| market_support156_compact_depth2 | 2026-09-20 | la_liga | True | 1 | 20 | 0.439542552932 | 13 | 0.047619047619 | 0.596485777337 | 0.605685665711 |
| market_support156_compact_depth2 | 2026-09-20 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.684601016264 | 0.684601016264 |
| market_support156_compact_depth2 | 2026-09-20 | ligue_1 | True | 1 | 20 | 0.0852493220607 | 0 | 0.125 | 0.474232664649 | 0.475141095513 |
| market_support156_compact_depth2 | 2026-09-20 | premier_league | True | 0 | 0 | 0 | 0 | 0.125 | 0.620267971132 | 0.620267971132 |
| market_support156_compact_depth2 | 2026-09-20 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.466112052176 | 0.466112052176 |
| market_support156_compact_depth2 | 2026-09-20 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.691412388682 | 0.691412388682 |
| market_support156_compact_depth2 | 2026-09-20 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.586809642028 | 0.586809642028 |
| market_support156_compact_depth2 | 2026-09-21 | bundesliga | True | 0 | 80 | 0.119006857699 | 0 | 0.125 | 0.536215585234 | 0.537985914257 |
| market_support156_compact_depth2 | 2026-09-21 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.623006901668 | 0.623006901668 |
| market_support156_compact_depth2 | 2026-09-21 | la_liga | True | 0 | 10 | 0.307114325599 | 21 | 0.0344827586207 | 0.574320353803 | 0.57757274032 |
| market_support156_compact_depth2 | 2026-09-21 | la_liga | True | 1 | 20 | 0.477224565681 | 14 | 0.0454545454545 | 0.618565868417 | 0.628917835967 |
| market_support156_compact_depth2 | 2026-09-21 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.670915942284 | 0.670915942284 |
| market_support156_compact_depth2 | 2026-09-21 | ligue_1 | True | 1 | 20 | 0.0874540495135 | 0 | 0.125 | 0.549892582439 | 0.550848608786 |
| market_support156_compact_depth2 | 2026-09-21 | serie_a | True | 0 | 20 | 0.11455912178 | 2 | 0.1 | 0.721923630562 | 0.723236009801 |
| market_support156_compact_depth2 | 2026-09-21 | serie_a | True | 1 | 10 | 0.0856837571253 | 1 | 0.111111111111 | 0.618232220213 | 0.61904796535 |
| market_support156_compact_depth2 | 2026-10-10 | bundesliga | True | 0 | 40 | 0.0615590139331 | 0 | 0.125 | 0.537301544505 | 0.537775233529 |
| market_support156_compact_depth2 | 2026-10-10 | bundesliga | True | 1 | 40 | 0.0295324492006 | 0 | 0.125 | 0.597059562206 | 0.597168582901 |
| market_support156_compact_depth2 | 2026-10-10 | la_liga | True | 0 | 5 | 0.247712491783 | 24 | 0.03125 | 0.537791758402 | 0.539709304608 |
| market_support156_compact_depth2 | 2026-10-10 | la_liga | True | 1 | 20 | 0.441495541868 | 17 | 0.04 | 0.63466219897 | 0.642458931509 |
| market_support156_compact_depth2 | 2026-10-10 | ligue_1 | True | 0 | 0 | 0 | 2 | 0.1 | 0.715230259709 | 0.715230259709 |
| market_support156_compact_depth2 | 2026-10-10 | ligue_1 | True | 1 | 20 | 0.0852353972113 | 1 | 0.111111111111 | 0.563608327644 | 0.56441555797 |
| market_support156_compact_depth2 | 2026-10-10 | premier_league | True | 0 | 5 | 0.00221006373947 | 0 | 0.125 | 0.632152373647 | 0.632152984195 |
| market_support156_compact_depth2 | 2026-10-10 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.54990317852 | 0.54990317852 |
| market_support156_compact_depth2 | 2026-10-10 | serie_a | True | 0 | 20 | 0.0306027959729 | 5 | 0.0769230769231 | 0.690594707437 | 0.690666748293 |
| market_support156_compact_depth2 | 2026-10-10 | serie_a | True | 1 | 40 | 0.295185502252 | 3 | 0.0909090909091 | 0.710213873269 | 0.7181351897 |
| market_support156_compact_depth2 | 2026-10-11 | bundesliga | True | 0 | 80 | 0.0651402542216 | 0 | 0.125 | 0.536621660305 | 0.537152066895 |
| market_support156_compact_depth2 | 2026-10-11 | bundesliga | True | 1 | 80 | 0.0899966208414 | 0 | 0.125 | 0.627354080057 | 0.628366504028 |
| market_support156_compact_depth2 | 2026-10-11 | la_liga | True | 0 | 5 | 0.20186631515 | 27 | 0.0285714285714 | 0.513205350281 | 0.514369636258 |
| market_support156_compact_depth2 | 2026-10-11 | la_liga | True | 1 | 40 | 0.56957760647 | 20 | 0.0357142857143 | 0.571980529073 | 0.583566909423 |
| market_support156_compact_depth2 | 2026-10-11 | ligue_1 | True | 0 | 0 | 0 | 8 | 0.0625 | 0.797321170198 | 0.797321170198 |
| market_support156_compact_depth2 | 2026-10-11 | ligue_1 | True | 1 | 40 | 0.196192189956 | 3 | 0.0909090909091 | 0.539850185736 | 0.543349401681 |
| market_support156_compact_depth2 | 2026-10-11 | premier_league | True | 0 | 20 | 0.130875914807 | 5 | 0.0769230769231 | 0.831214274246 | 0.832531851559 |
| market_support156_compact_depth2 | 2026-10-11 | premier_league | True | 1 | 20 | 0.0491710350203 | 2 | 0.1 | 0.678312456526 | 0.678554235595 |
| market_support156_compact_depth2 | 2026-10-11 | serie_a | True | 0 | 20 | 0.0567578130776 | 7 | 0.0666666666667 | 0.642521893787 | 0.642736657077 |
| market_support156_compact_depth2 | 2026-10-11 | serie_a | True | 1 | 40 | 0.394690190547 | 5 | 0.0769230769231 | 0.752409021227 | 0.764392124805 |
| market_support156_compact_depth2 | 2026-10-12 | la_liga | True | 0 | 10 | 0.161756152183 | 29 | 0.027027027027 | 0.497789046336 | 0.498496209924 |
| market_support156_compact_depth2 | 2026-10-12 | la_liga | True | 1 | 40 | 0.468279663297 | 22 | 0.0333333333333 | 0.566730163241 | 0.574039691342 |
| market_support156_compact_depth2 | 2026-10-12 | ligue_1 | True | 0 | 0 | 0 | 9 | 0.0588235294118 | 0.776839211642 | 0.776839211642 |
| market_support156_compact_depth2 | 2026-10-12 | ligue_1 | True | 1 | 20 | 0.140773467385 | 4 | 0.0833333333333 | 0.49419003161 | 0.49584146237 |
| market_support156_compact_depth2 | 2026-10-12 | serie_a | True | 0 | 20 | 0.0602062373962 | 10 | 0.0555555555556 | 0.547186040208 | 0.547387417487 |
| market_support156_compact_depth2 | 2026-10-12 | serie_a | True | 1 | 40 | 0.410922024215 | 8 | 0.0625 | 0.602994428436 | 0.61354798531 |
| market_support156_compact_depth2 | 2026-10-13 | la_liga | True | 0 | 80 | 0.11774797463 | 32 | 0.025 | 0.543557206037 | 0.543903820675 |
| market_support156_compact_depth2 | 2026-10-13 | la_liga | True | 1 | 40 | 0.371731443476 | 23 | 0.0322580645161 | 0.610171728504 | 0.614629285474 |
| market_support156_compact_depth2 | 2026-10-13 | premier_league | True | 0 | 0 | 0 | 9 | 0.0588235294118 | 0.778576458725 | 0.778576458725 |
| market_support156_compact_depth2 | 2026-10-13 | premier_league | True | 1 | 20 | 0.0507100607563 | 5 | 0.0769230769231 | 0.607112643488 | 0.60731045197 |
| market_support156_compact_depth2 | 2026-10-13 | serie_a | True | 0 | 20 | 0.0552966890777 | 13 | 0.047619047619 | 0.539810716595 | 0.539956322491 |
| market_support156_compact_depth2 | 2026-10-13 | serie_a | True | 1 | 40 | 0.523262017594 | 10 | 0.0555555555556 | 0.618814614969 | 0.634025900472 |
| market_support156_compact_depth2 | 2026-10-17 | bundesliga | True | 0 | 40 | 0.0656262414638 | 0 | 0.125 | 0.56885611632 | 0.569394466766 |
| market_support156_compact_depth2 | 2026-10-17 | bundesliga | True | 1 | 80 | 0.0724201409106 | 0 | 0.125 | 0.614080682444 | 0.614736267046 |
| market_support156_compact_depth2 | 2026-10-17 | la_liga | True | 0 | 80 | 0.0559408385341 | 36 | 0.0227272727273 | 0.520503519075 | 0.520574641289 |
| market_support156_compact_depth2 | 2026-10-17 | la_liga | True | 1 | 40 | 0.484814606071 | 27 | 0.0285714285714 | 0.58424215897 | 0.590957736178 |
| market_support156_compact_depth2 | 2026-10-17 | ligue_1 | True | 0 | 0 | 0 | 11 | 0.0526315789474 | 0.719382717374 | 0.719382717374 |
| market_support156_compact_depth2 | 2026-10-17 | ligue_1 | True | 1 | 40 | 0.287980749115 | 6 | 0.0714285714286 | 0.47411434273 | 0.480038122149 |
| market_support156_compact_depth2 | 2026-10-17 | premier_league | True | 0 | 0 | 0 | 10 | 0.0555555555556 | 0.759983287854 | 0.759983287854 |
| market_support156_compact_depth2 | 2026-10-17 | premier_league | True | 1 | 20 | 0.0223429080874 | 6 | 0.0714285714286 | 0.608202534704 | 0.608238192243 |
| market_support156_compact_depth2 | 2026-10-17 | serie_a | True | 0 | 20 | 0.0674466247347 | 18 | 0.0384615384615 | 0.569641733767 | 0.569816697121 |
| market_support156_compact_depth2 | 2026-10-17 | serie_a | True | 1 | 40 | 0.828594530112 | 13 | 0.047619047619 | 0.610735456404 | 0.643429213325 |
| market_support156_compact_depth2 | 2026-10-18 | bundesliga | True | 0 | 5 | 0.0136776577969 | 5 | 0.0769230769231 | 0.531099795305 | 0.531114185946 |
| market_support156_compact_depth2 | 2026-10-18 | bundesliga | True | 1 | 80 | 0.187387842927 | 4 | 0.0833333333333 | 0.551232610869 | 0.554158794509 |
| market_support156_compact_depth2 | 2026-10-18 | la_liga | True | 0 | 80 | 0.243525883082 | 39 | 0.0212765957447 | 0.526945337891 | 0.528207143332 |
| market_support156_compact_depth2 | 2026-10-18 | la_liga | True | 1 | 20 | 0.217659784139 | 29 | 0.027027027027 | 0.587378588012 | 0.588659014542 |
| market_support156_compact_depth2 | 2026-10-18 | ligue_1 | True | 0 | 0 | 0 | 17 | 0.04 | 0.623742112042 | 0.623742112042 |
| market_support156_compact_depth2 | 2026-10-18 | ligue_1 | True | 1 | 40 | 0.428636229396 | 12 | 0.05 | 0.519424047029 | 0.528610497886 |
| market_support156_compact_depth2 | 2026-10-18 | premier_league | True | 0 | 0 | 0 | 15 | 0.0434782608696 | 0.66304953404 | 0.66304953404 |
| market_support156_compact_depth2 | 2026-10-18 | premier_league | True | 1 | 0 | 0 | 11 | 0.0526315789474 | 0.664835622753 | 0.664835622753 |
| market_support156_compact_depth2 | 2026-10-18 | serie_a | True | 0 | 5 | 0.0482689095992 | 20 | 0.0357142857143 | 0.545070083203 | 0.545153293475 |
| market_support156_compact_depth2 | 2026-10-18 | serie_a | True | 1 | 40 | 0.718679548842 | 15 | 0.0434782608696 | 0.586368918855 | 0.608825453374 |
| market_support156_compact_depth2 | 2026-10-19 | la_liga | True | 0 | 80 | 0.264036045267 | 40 | 0.0208333333333 | 0.51699234535 | 0.518444741875 |
| market_support156_compact_depth2 | 2026-10-19 | la_liga | True | 1 | 20 | 0.170568873437 | 30 | 0.0263157894737 | 0.580673462684 | 0.581439087436 |
| market_support156_compact_depth2 | 2026-10-19 | ligue_1 | True | 0 | 0 | 0 | 18 | 0.0384615384615 | 0.614475310987 | 0.614475310987 |
| market_support156_compact_depth2 | 2026-10-19 | ligue_1 | True | 1 | 10 | 0.312071639278 | 13 | 0.047619047619 | 0.504458924644 | 0.50909648217 |
| market_support156_compact_depth2 | 2026-10-19 | serie_a | True | 0 | 20 | 0.151064662449 | 21 | 0.0344827586207 | 0.51315120118 | 0.513938116084 |
| market_support156_compact_depth2 | 2026-10-19 | serie_a | True | 1 | 40 | 0.791866764382 | 16 | 0.0416666666667 | 0.588556407063 | 0.614683614252 |
| market_support156_compact_depth2 | 2026-10-20 | la_liga | True | 0 | 80 | 0.136384116875 | 42 | 0.02 | 0.526025019335 | 0.526397031881 |
| market_support156_compact_depth2 | 2026-10-20 | la_liga | True | 1 | 20 | 0.00754379982951 | 31 | 0.025641025641 | 0.502729343625 | 0.502730802828 |
| market_support156_compact_depth2 | 2026-10-20 | premier_league | True | 0 | 0 | 0 | 20 | 0.0357142857143 | 0.679943143521 | 0.679943143521 |
| market_support156_compact_depth2 | 2026-10-20 | premier_league | True | 1 | 0 | 0 | 14 | 0.0454545454545 | 0.685697418538 | 0.685697418538 |
| market_support156_compact_depth2 | 2026-10-20 | serie_a | True | 0 | 40 | 0.204232651785 | 26 | 0.0294117647059 | 0.491182086211 | 0.492408879624 |
| market_support156_compact_depth2 | 2026-10-20 | serie_a | True | 1 | 40 | 0.816748664525 | 20 | 0.0357142857143 | 0.526737808238 | 0.550562036131 |
| market_support156_compact_depth2 | 2026-10-22 | la_liga | True | 0 | 5 | 0.112444932242 | 41 | 0.0204081632653 | 0.560951823555 | 0.561209861571 |
| market_support156_compact_depth2 | 2026-10-22 | la_liga | True | 1 | 0 | 0 | 29 | 0.027027027027 | 0.466117401752 | 0.466117401752 |
| market_support156_compact_depth2 | 2026-10-24 | bundesliga | True | 0 | 0 | 0 | 8 | 0.0625 | 0.541044531342 | 0.541044531342 |
| market_support156_compact_depth2 | 2026-10-24 | bundesliga | True | 1 | 80 | 0.105653666444 | 6 | 0.0714285714286 | 0.55931201826 | 0.560109353776 |
| market_support156_compact_depth2 | 2026-10-24 | la_liga | True | 0 | 80 | 0.209328251405 | 39 | 0.0212765957447 | 0.544346537436 | 0.54527884205 |
| market_support156_compact_depth2 | 2026-10-24 | la_liga | True | 1 | 0 | 0 | 28 | 0.0277777777778 | 0.464467752673 | 0.464467752673 |
| market_support156_compact_depth2 | 2026-10-24 | ligue_1 | True | 0 | 0 | 0 | 20 | 0.0357142857143 | 0.564648667019 | 0.564648667019 |
| market_support156_compact_depth2 | 2026-10-24 | ligue_1 | True | 1 | 40 | 0.374641425861 | 15 | 0.0434782608696 | 0.49320134323 | 0.49930378662 |
| market_support156_compact_depth2 | 2026-10-24 | premier_league | True | 0 | 20 | 0.0208709162137 | 25 | 0.030303030303 | 0.653137985328 | 0.65315118518 |
| market_support156_compact_depth2 | 2026-10-24 | premier_league | True | 1 | 0 | 0 | 18 | 0.0384615384615 | 0.641550967673 | 0.641550967673 |
| market_support156_compact_depth2 | 2026-10-24 | serie_a | True | 0 | 10 | 0.0420740693546 | 28 | 0.0277777777778 | 0.550410755987 | 0.550459928968 |
| market_support156_compact_depth2 | 2026-10-24 | serie_a | True | 1 | 40 | 0.845546799423 | 20 | 0.0357142857143 | 0.520359163789 | 0.545893070575 |
| market_support156_compact_depth2 | 2026-10-25 | bundesliga | True | 0 | 0 | 0 | 9 | 0.0588235294118 | 0.518544477792 | 0.518544477792 |
| market_support156_compact_depth2 | 2026-10-25 | bundesliga | True | 1 | 0 | 0 | 7 | 0.0666666666667 | 0.600791841239 | 0.600791841239 |
| market_support156_compact_depth2 | 2026-10-25 | la_liga | True | 0 | 80 | 0.71240354606 | 40 | 0.0208333333333 | 0.539655300481 | 0.550228609074 |
| market_support156_compact_depth2 | 2026-10-25 | la_liga | True | 1 | 0 | 0 | 28 | 0.0277777777778 | 0.457719719147 | 0.457719719147 |
| market_support156_compact_depth2 | 2026-10-25 | ligue_1 | True | 0 | 0 | 0 | 26 | 0.0294117647059 | 0.536590515656 | 0.536590515656 |
| market_support156_compact_depth2 | 2026-10-25 | ligue_1 | True | 1 | 20 | 0.469360855941 | 20 | 0.0357142857143 | 0.475563822385 | 0.48343166571 |
| market_support156_compact_depth2 | 2026-10-25 | premier_league | True | 0 | 0 | 0 | 29 | 0.027027027027 | 0.667949620626 | 0.667949620626 |
| market_support156_compact_depth2 | 2026-10-25 | premier_league | True | 1 | 0 | 0 | 20 | 0.0357142857143 | 0.639644626423 | 0.639644626423 |
| market_support156_compact_depth2 | 2026-10-25 | serie_a | True | 0 | 10 | 0.0659780620262 | 30 | 0.0263157894737 | 0.534458494062 | 0.534573049448 |
| market_support156_compact_depth2 | 2026-10-25 | serie_a | True | 1 | 40 | 0.654271305834 | 22 | 0.0333333333333 | 0.540153528597 | 0.554422559985 |
| market_support156_compact_depth2 | 2026-10-26 | bundesliga | True | 0 | 0 | 0 | 15 | 0.0434782608696 | 0.607757371873 | 0.607757371873 |
| market_support156_compact_depth2 | 2026-10-26 | bundesliga | True | 1 | 0 | 0 | 11 | 0.0526315789474 | 0.663815017246 | 0.663815017246 |
| market_support156_compact_depth2 | 2026-10-26 | la_liga | True | 0 | 80 | 0.651930796842 | 41 | 0.0204081632653 | 0.557460622084 | 0.566134372367 |
| market_support156_compact_depth2 | 2026-10-26 | la_liga | True | 1 | 80 | 0.12368132706 | 28 | 0.0277777777778 | 0.42740250334 | 0.427827421969 |
| market_support156_compact_depth2 | 2026-10-26 | ligue_1 | True | 0 | 0 | 0 | 27 | 0.0285714285714 | 0.520428598618 | 0.520428598618 |
| market_support156_compact_depth2 | 2026-10-26 | ligue_1 | True | 1 | 20 | 0.328518849224 | 21 | 0.0344827586207 | 0.482747125498 | 0.486468664612 |
| market_support156_compact_depth2 | 2026-10-26 | premier_league | True | 0 | 0 | 0 | 30 | 0.0263157894737 | 0.658663375013 | 0.658663375013 |
| market_support156_compact_depth2 | 2026-10-26 | premier_league | True | 1 | 0 | 0 | 21 | 0.0344827586207 | 0.658418476438 | 0.658418476438 |
| market_support156_compact_depth2 | 2026-10-26 | serie_a | True | 0 | 10 | 0.0962349738885 | 32 | 0.025 | 0.521885043523 | 0.522116572778 |
| market_support156_compact_depth2 | 2026-10-26 | serie_a | True | 1 | 40 | 0.567845649748 | 24 | 0.03125 | 0.580783311992 | 0.590859833303 |
| market_support156_compact_depth2 | 2026-10-27 | la_liga | True | 0 | 80 | 0.542086849714 | 39 | 0.0212765957447 | 0.527691660029 | 0.533943961149 |
| market_support156_compact_depth2 | 2026-10-27 | la_liga | True | 1 | 80 | 0.233921785585 | 28 | 0.0277777777778 | 0.44100714669 | 0.442527130073 |
| market_support156_compact_depth2 | 2026-10-28 | serie_a | True | 0 | 10 | 0.0713187605917 | 36 | 0.0227272727273 | 0.495082655157 | 0.495198254375 |
| market_support156_compact_depth2 | 2026-10-28 | serie_a | True | 1 | 40 | 0.606380411123 | 28 | 0.0277777777778 | 0.565856061887 | 0.576069873082 |
| market_support156_compact_depth2 | 2026-10-29 | serie_a | True | 0 | 10 | 0.0741733878007 | 38 | 0.0217391304348 | 0.486152432513 | 0.486272034501 |
| market_support156_compact_depth2 | 2026-10-29 | serie_a | True | 1 | 80 | 0.487707747436 | 30 | 0.0263157894737 | 0.594568690923 | 0.600828134263 |
| market_support156_compact_depth2 | 2026-10-30 | serie_a | True | 0 | 10 | 0.023409939893 | 40 | 0.0208333333333 | 0.487583894649 | 0.487595311842 |
| market_support156_compact_depth2 | 2026-10-30 | serie_a | True | 1 | 40 | 0.511121933719 | 32 | 0.025 | 0.591673194361 | 0.598204335139 |
| market_support156_expanded_depth1 | 2026-09-04 | la_liga | True | 0 | 80 | 0.217166959697 | 0 | 0.125 | 0.486695225293 | 0.492590411341 |
| market_support156_expanded_depth1 | 2026-09-04 | la_liga | True | 1 | 40 | 0.0327197475981 | 0 | 0.125 | 0.60554922914 | 0.605683051876 |
| market_support156_expanded_depth1 | 2026-09-05 | la_liga | True | 0 | 80 | 0.243500072712 | 0 | 0.125 | 0.453237808741 | 0.460649344418 |
| market_support156_expanded_depth1 | 2026-09-05 | la_liga | True | 1 | 0 | 0 | 0 | 0.125 | 0.666823814245 | 0.666823814245 |
| market_support156_expanded_depth1 | 2026-09-06 | la_liga | True | 0 | 80 | 0.293259102788 | 0 | 0.125 | 0.472696766419 | 0.48344687909 |
| market_support156_expanded_depth1 | 2026-09-06 | la_liga | True | 1 | 5 | 0.00841184504877 | 0 | 0.125 | 0.593319643396 | 0.593328488288 |
| market_support156_expanded_depth1 | 2026-09-07 | la_liga | True | 0 | 80 | 0.235079651601 | 0 | 0.125 | 0.474095223506 | 0.481003028831 |
| market_support156_expanded_depth1 | 2026-09-07 | la_liga | True | 1 | 40 | 0.0825781684371 | 0 | 0.125 | 0.550291455472 | 0.55114384971 |
| market_support156_expanded_depth1 | 2026-09-08 | la_liga | True | 0 | 80 | 0.282695796464 | 0 | 0.125 | 0.4613155055 | 0.471305119667 |
| market_support156_expanded_depth1 | 2026-09-08 | la_liga | True | 1 | 40 | 0.102605915365 | 0 | 0.125 | 0.561632559092 | 0.562948555825 |
| market_support156_expanded_depth1 | 2026-09-12 | la_liga | True | 0 | 80 | 0.288904222197 | 0 | 0.125 | 0.457846325152 | 0.468279531352 |
| market_support156_expanded_depth1 | 2026-09-12 | la_liga | True | 1 | 40 | 0.123225283303 | 0 | 0.125 | 0.551954880677 | 0.553852939483 |
| market_support156_expanded_depth1 | 2026-09-12 | ligue_1 | True | 0 | 80 | 0.0205012455394 | 0 | 0.125 | 0.686468365476 | 0.68652090311 |
| market_support156_expanded_depth1 | 2026-09-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.521337667389 | 0.521337667389 |
| market_support156_expanded_depth1 | 2026-09-12 | premier_league | True | 0 | 5 | 0.0090105468837 | 0 | 0.125 | 0.606505507512 | 0.606515656256 |
| market_support156_expanded_depth1 | 2026-09-12 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.447243940429 | 0.447243940429 |
| market_support156_expanded_depth1 | 2026-09-12 | serie_a | True | 0 | 80 | 0.0701845008442 | 0 | 0.125 | 0.72881625114 | 0.72943198416 |
| market_support156_expanded_depth1 | 2026-09-12 | serie_a | True | 1 | 10 | 0.0254900009432 | 0 | 0.125 | 0.720624477183 | 0.720705694702 |
| market_support156_expanded_depth1 | 2026-09-13 | la_liga | True | 0 | 80 | 0.234494437263 | 1 | 0.111111111111 | 0.533923373329 | 0.54003311123 |
| market_support156_expanded_depth1 | 2026-09-13 | la_liga | True | 1 | 40 | 0.123225283303 | 0 | 0.125 | 0.551954880677 | 0.553852939483 |
| market_support156_expanded_depth1 | 2026-09-13 | ligue_1 | True | 0 | 5 | 0.00164425892659 | 0 | 0.125 | 0.685199033686 | 0.685199371634 |
| market_support156_expanded_depth1 | 2026-09-13 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.480632149409 | 0.480632149409 |
| market_support156_expanded_depth1 | 2026-09-13 | premier_league | True | 0 | 80 | 0.0325239809968 | 0 | 0.125 | 0.632447940522 | 0.632580166689 |
| market_support156_expanded_depth1 | 2026-09-13 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.452831397614 | 0.452831397614 |
| market_support156_expanded_depth1 | 2026-09-13 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.739502017028 | 0.739502017028 |
| market_support156_expanded_depth1 | 2026-09-13 | serie_a | True | 1 | 10 | 0.0309395300908 | 0 | 0.125 | 0.619769991279 | 0.619889648094 |
| market_support156_expanded_depth1 | 2026-09-14 | la_liga | True | 0 | 80 | 0.359314967371 | 3 | 0.0909090909091 | 0.484500960481 | 0.496237982824 |
| market_support156_expanded_depth1 | 2026-09-14 | la_liga | True | 1 | 40 | 0.354089407821 | 2 | 0.1 | 0.6794548481 | 0.691992778973 |
| market_support156_expanded_depth1 | 2026-09-14 | ligue_1 | True | 0 | 5 | 0.00647142344344 | 0 | 0.125 | 0.676627346011 | 0.676632580927 |
| market_support156_expanded_depth1 | 2026-09-14 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.455451946413 | 0.455451946413 |
| market_support156_expanded_depth1 | 2026-09-14 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.750874953037 | 0.750874953037 |
| market_support156_expanded_depth1 | 2026-09-14 | serie_a | True | 1 | 10 | 0.0240338287252 | 0 | 0.125 | 0.614879209377 | 0.614951412493 |
| market_support156_expanded_depth1 | 2026-09-15 | la_liga | True | 0 | 80 | 0.462418169002 | 6 | 0.0714285714286 | 0.408920488589 | 0.424194100234 |
| market_support156_expanded_depth1 | 2026-09-15 | la_liga | True | 1 | 40 | 0.512069166662 | 5 | 0.0769230769231 | 0.677023276916 | 0.697193648566 |
| market_support156_expanded_depth1 | 2026-09-15 | premier_league | True | 0 | 0 | 0 | 0 | 0.125 | 0.612780906576 | 0.612780906576 |
| market_support156_expanded_depth1 | 2026-09-15 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.464290173309 | 0.464290173309 |
| market_support156_expanded_depth1 | 2026-09-15 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.74375871928 | 0.74375871928 |
| market_support156_expanded_depth1 | 2026-09-15 | serie_a | True | 1 | 10 | 0.0356619395276 | 0 | 0.125 | 0.660248131435 | 0.660407103177 |
| market_support156_expanded_depth1 | 2026-09-16 | la_liga | True | 0 | 80 | 0.480285517219 | 9 | 0.0588235294118 | 0.507288380514 | 0.520857449812 |
| market_support156_expanded_depth1 | 2026-09-16 | la_liga | True | 1 | 40 | 0.605145869506 | 6 | 0.0714285714286 | 0.659059586912 | 0.685216838582 |
| market_support156_expanded_depth1 | 2026-09-17 | la_liga | True | 0 | 80 | 0.220596396868 | 11 | 0.0526315789474 | 0.552636529209 | 0.555197727647 |
| market_support156_expanded_depth1 | 2026-09-17 | la_liga | True | 1 | 40 | 0.423193062005 | 7 | 0.0666666666667 | 0.660388083804 | 0.672327574986 |
| market_support156_expanded_depth1 | 2026-09-18 | la_liga | True | 0 | 80 | 0.2007588534 | 14 | 0.0454545454545 | 0.533401879251 | 0.535233884579 |
| market_support156_expanded_depth1 | 2026-09-18 | la_liga | True | 1 | 40 | 0.581134448716 | 10 | 0.0555555555556 | 0.644664252533 | 0.663426321838 |
| market_support156_expanded_depth1 | 2026-09-19 | bundesliga | True | 0 | 80 | 0.148457543143 | 0 | 0.125 | 0.576660673445 | 0.57941562871 |
| market_support156_expanded_depth1 | 2026-09-19 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.63488202501 | 0.63488202501 |
| market_support156_expanded_depth1 | 2026-09-19 | la_liga | True | 0 | 80 | 0.366822930981 | 18 | 0.0384615384615 | 0.572804082464 | 0.577979431029 |
| market_support156_expanded_depth1 | 2026-09-19 | la_liga | True | 1 | 40 | 0.488302678507 | 12 | 0.05 | 0.595100424448 | 0.60702239974 |
| market_support156_expanded_depth1 | 2026-09-19 | ligue_1 | True | 0 | 5 | 0.00921004988375 | 0 | 0.125 | 0.675039962582 | 0.675050565709 |
| market_support156_expanded_depth1 | 2026-09-19 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.465439193877 | 0.465439193877 |
| market_support156_expanded_depth1 | 2026-09-19 | premier_league | True | 0 | 5 | 0.00726136881364 | 0 | 0.125 | 0.612386425414 | 0.612393016349 |
| market_support156_expanded_depth1 | 2026-09-19 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.466112052176 | 0.466112052176 |
| market_support156_expanded_depth1 | 2026-09-19 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.753143486127 | 0.753143486127 |
| market_support156_expanded_depth1 | 2026-09-19 | serie_a | True | 1 | 10 | 0.000790328997595 | 0 | 0.125 | 0.61806491466 | 0.618064992738 |
| market_support156_expanded_depth1 | 2026-09-20 | bundesliga | True | 0 | 80 | 0.205136142655 | 0 | 0.125 | 0.547605910919 | 0.552866015546 |
| market_support156_expanded_depth1 | 2026-09-20 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.661280245933 | 0.661280245933 |
| market_support156_expanded_depth1 | 2026-09-20 | la_liga | True | 0 | 80 | 0.517286908205 | 20 | 0.0357142857143 | 0.571054816675 | 0.580611450439 |
| market_support156_expanded_depth1 | 2026-09-20 | la_liga | True | 1 | 40 | 0.496290623456 | 13 | 0.047619047619 | 0.589110442935 | 0.600839223075 |
| market_support156_expanded_depth1 | 2026-09-20 | ligue_1 | True | 0 | 5 | 0.011510285934 | 0 | 0.125 | 0.684567663486 | 0.684584224322 |
| market_support156_expanded_depth1 | 2026-09-20 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.476087758161 | 0.476087758161 |
| market_support156_expanded_depth1 | 2026-09-20 | premier_league | True | 0 | 5 | 0.00858206358843 | 0 | 0.125 | 0.620249500441 | 0.620258706918 |
| market_support156_expanded_depth1 | 2026-09-20 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.466112052176 | 0.466112052176 |
| market_support156_expanded_depth1 | 2026-09-20 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.691412388682 | 0.691412388682 |
| market_support156_expanded_depth1 | 2026-09-20 | serie_a | True | 1 | 10 | 0.0357120726017 | 0 | 0.125 | 0.586488810902 | 0.586648229918 |
| market_support156_expanded_depth1 | 2026-09-21 | bundesliga | True | 0 | 80 | 0.14270986453 | 0 | 0.125 | 0.534455223962 | 0.537000987141 |
| market_support156_expanded_depth1 | 2026-09-21 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.623006901668 | 0.623006901668 |
| market_support156_expanded_depth1 | 2026-09-21 | la_liga | True | 0 | 80 | 0.570848031429 | 21 | 0.0344827586207 | 0.550106123277 | 0.561342932759 |
| market_support156_expanded_depth1 | 2026-09-21 | la_liga | True | 1 | 40 | 0.607463196285 | 14 | 0.0454545454545 | 0.600627262361 | 0.617400513945 |
| market_support156_expanded_depth1 | 2026-09-21 | ligue_1 | True | 0 | 5 | 0.0405121289382 | 0 | 0.125 | 0.670502911842 | 0.670708065916 |
| market_support156_expanded_depth1 | 2026-09-21 | ligue_1 | True | 1 | 80 | 0.00232466305573 | 0 | 0.125 | 0.551851994311 | 0.551852669818 |
| market_support156_expanded_depth1 | 2026-09-21 | serie_a | True | 0 | 20 | 0.00869574655415 | 2 | 0.1 | 0.724743295199 | 0.7247508568 |
| market_support156_expanded_depth1 | 2026-09-21 | serie_a | True | 1 | 0 | 0 | 1 | 0.111111111111 | 0.619885089776 | 0.619885089776 |
| market_support156_expanded_depth1 | 2026-10-10 | bundesliga | True | 0 | 80 | 0.121380475539 | 0 | 0.125 | 0.534052832847 | 0.535894485327 |
| market_support156_expanded_depth1 | 2026-10-10 | bundesliga | True | 1 | 5 | 0.0121411544557 | 0 | 0.125 | 0.597268979922 | 0.597287405876 |
| market_support156_expanded_depth1 | 2026-10-10 | la_liga | True | 0 | 80 | 0.524942722662 | 24 | 0.03125 | 0.517468319514 | 0.526079721453 |
| market_support156_expanded_depth1 | 2026-10-10 | la_liga | True | 1 | 40 | 0.689572661484 | 17 | 0.04 | 0.605217967299 | 0.624238385518 |
| market_support156_expanded_depth1 | 2026-10-10 | ligue_1 | True | 0 | 5 | 0.0121443237271 | 2 | 0.1 | 0.715200470319 | 0.715215218779 |
| market_support156_expanded_depth1 | 2026-10-10 | ligue_1 | True | 1 | 80 | 0.126723336837 | 1 | 0.111111111111 | 0.56150014586 | 0.563284457426 |
| market_support156_expanded_depth1 | 2026-10-10 | premier_league | True | 0 | 80 | 0.155135952183 | 0 | 0.125 | 0.625407494899 | 0.628415890357 |
| market_support156_expanded_depth1 | 2026-10-10 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.54990317852 | 0.54990317852 |
| market_support156_expanded_depth1 | 2026-10-10 | serie_a | True | 0 | 0 | 0 | 5 | 0.0769230769231 | 0.690750868178 | 0.690750868178 |
| market_support156_expanded_depth1 | 2026-10-10 | serie_a | True | 1 | 80 | 0.211421177769 | 3 | 0.0909090909091 | 0.719173901981 | 0.723237439654 |
| market_support156_expanded_depth1 | 2026-10-11 | bundesliga | True | 0 | 80 | 0.124753570823 | 0 | 0.125 | 0.533333894141 | 0.53527932582 |
| market_support156_expanded_depth1 | 2026-10-11 | bundesliga | True | 1 | 80 | 0.0328843721408 | 0 | 0.125 | 0.629512476594 | 0.629647649336 |
| market_support156_expanded_depth1 | 2026-10-11 | la_liga | True | 0 | 80 | 0.459205299258 | 27 | 0.0285714285714 | 0.498179572511 | 0.504204415564 |
| market_support156_expanded_depth1 | 2026-10-11 | la_liga | True | 1 | 40 | 0.882976027407 | 20 | 0.0357142857143 | 0.532203219396 | 0.560047743145 |
| market_support156_expanded_depth1 | 2026-10-11 | ligue_1 | True | 0 | 10 | 0.0145121080205 | 8 | 0.0625 | 0.79729407047 | 0.79730723305 |
| market_support156_expanded_depth1 | 2026-10-11 | ligue_1 | True | 1 | 80 | 0.0964059479809 | 3 | 0.0909090909091 | 0.545512404983 | 0.546357323784 |
| market_support156_expanded_depth1 | 2026-10-11 | premier_league | True | 0 | 80 | 0.211198223223 | 5 | 0.0769230769231 | 0.825828716224 | 0.829259846185 |
| market_support156_expanded_depth1 | 2026-10-11 | premier_league | True | 1 | 80 | 0.264613289539 | 2 | 0.1 | 0.663634799723 | 0.670636819023 |
| market_support156_expanded_depth1 | 2026-10-11 | serie_a | True | 0 | 10 | 0.0149220517969 | 7 | 0.0666666666667 | 0.642957755771 | 0.642972600279 |
| market_support156_expanded_depth1 | 2026-10-11 | serie_a | True | 1 | 80 | 0.232004618377 | 5 | 0.0769230769231 | 0.77101876033 | 0.775159232864 |
| market_support156_expanded_depth1 | 2026-10-12 | la_liga | True | 0 | 80 | 0.49164668772 | 29 | 0.027027027027 | 0.480341742404 | 0.486874619851 |
| market_support156_expanded_depth1 | 2026-10-12 | la_liga | True | 1 | 40 | 0.762708848967 | 22 | 0.0333333333333 | 0.536357514956 | 0.555748341233 |
| market_support156_expanded_depth1 | 2026-10-12 | ligue_1 | True | 0 | 10 | 0.0132652637191 | 9 | 0.0588235294118 | 0.776817884309 | 0.776828235322 |
| market_support156_expanded_depth1 | 2026-10-12 | ligue_1 | True | 1 | 80 | 0.149945287725 | 4 | 0.0833333333333 | 0.493615057297 | 0.495488689739 |
| market_support156_expanded_depth1 | 2026-10-12 | serie_a | True | 0 | 10 | 0.0594641182014 | 10 | 0.0555555555556 | 0.547218900174 | 0.547415343583 |
| market_support156_expanded_depth1 | 2026-10-12 | serie_a | True | 1 | 80 | 0.207431064793 | 8 | 0.0625 | 0.6214789841 | 0.624168212015 |
| market_support156_expanded_depth1 | 2026-10-13 | la_liga | True | 0 | 80 | 0.219802596299 | 32 | 0.025 | 0.540847192027 | 0.54205502156 |
| market_support156_expanded_depth1 | 2026-10-13 | la_liga | True | 1 | 40 | 0.596620145056 | 23 | 0.0322580645161 | 0.591751685376 | 0.603234124005 |
| market_support156_expanded_depth1 | 2026-10-13 | premier_league | True | 0 | 20 | 0.0379539092563 | 9 | 0.0588235294118 | 0.77839524878 | 0.778479984028 |
| market_support156_expanded_depth1 | 2026-10-13 | premier_league | True | 1 | 80 | 0.420102252807 | 5 | 0.0769230769231 | 0.577467904876 | 0.591043743553 |
| market_support156_expanded_depth1 | 2026-10-13 | serie_a | True | 0 | 10 | 0.0640909743621 | 13 | 0.047619047619 | 0.539726512883 | 0.539922115406 |
| market_support156_expanded_depth1 | 2026-10-13 | serie_a | True | 1 | 80 | 0.661027908121 | 10 | 0.0555555555556 | 0.592525951312 | 0.61680138994 |
| market_support156_expanded_depth1 | 2026-10-17 | bundesliga | True | 0 | 80 | 0.101947282012 | 0 | 0.125 | 0.567051342441 | 0.568350498479 |
| market_support156_expanded_depth1 | 2026-10-17 | bundesliga | True | 1 | 80 | 0.0359192269275 | 0 | 0.125 | 0.615333521027 | 0.615494794885 |
| market_support156_expanded_depth1 | 2026-10-17 | la_liga | True | 0 | 80 | 0.27948434598 | 36 | 0.0227272727273 | 0.51504295274 | 0.516818214096 |
| market_support156_expanded_depth1 | 2026-10-17 | la_liga | True | 1 | 80 | 0.598306002835 | 27 | 0.0285714285714 | 0.571406802366 | 0.581634518738 |
| market_support156_expanded_depth1 | 2026-10-17 | ligue_1 | True | 0 | 0 | 0 | 11 | 0.0526315789474 | 0.719382717374 | 0.719382717374 |
| market_support156_expanded_depth1 | 2026-10-17 | ligue_1 | True | 1 | 80 | 0.19041298532 | 6 | 0.0714285714286 | 0.481561695322 | 0.484151488535 |
| market_support156_expanded_depth1 | 2026-10-17 | premier_league | True | 0 | 5 | 0.00707507951233 | 10 | 0.0555555555556 | 0.759977670868 | 0.759980451798 |
| market_support156_expanded_depth1 | 2026-10-17 | premier_league | True | 1 | 80 | 0.360069672451 | 6 | 0.0714285714286 | 0.587652721212 | 0.596913447571 |
| market_support156_expanded_depth1 | 2026-10-17 | serie_a | True | 0 | 5 | 0.00650774558254 | 18 | 0.0384615384615 | 0.570021900967 | 0.570023529842 |
| market_support156_expanded_depth1 | 2026-10-17 | serie_a | True | 1 | 80 | 0.280444918854 | 13 | 0.047619047619 | 0.683317806631 | 0.687063013893 |
| market_support156_expanded_depth1 | 2026-10-18 | bundesliga | True | 0 | 20 | 0.0831299525937 | 5 | 0.0769230769231 | 0.530033133516 | 0.530564717287 |
| market_support156_expanded_depth1 | 2026-10-18 | bundesliga | True | 1 | 80 | 0.314900028348 | 4 | 0.0833333333333 | 0.53891469029 | 0.547178192611 |
| market_support156_expanded_depth1 | 2026-10-18 | la_liga | True | 0 | 80 | 0.254934842155 | 39 | 0.0212765957447 | 0.527183679936 | 0.528566483633 |
| market_support156_expanded_depth1 | 2026-10-18 | la_liga | True | 1 | 80 | 0.409365124533 | 29 | 0.027027027027 | 0.576506412487 | 0.581035596411 |
| market_support156_expanded_depth1 | 2026-10-18 | ligue_1 | True | 0 | 0 | 0 | 17 | 0.04 | 0.623742112042 | 0.623742112042 |
| market_support156_expanded_depth1 | 2026-10-18 | ligue_1 | True | 1 | 80 | 0.495879482473 | 12 | 0.05 | 0.513013310798 | 0.525308133855 |
| market_support156_expanded_depth1 | 2026-10-18 | premier_league | True | 0 | 0 | 0 | 15 | 0.0434782608696 | 0.66304953404 | 0.66304953404 |
| market_support156_expanded_depth1 | 2026-10-18 | premier_league | True | 1 | 5 | 0.0768185780042 | 11 | 0.0526315789474 | 0.664208576274 | 0.664519160165 |
| market_support156_expanded_depth1 | 2026-10-18 | serie_a | True | 0 | 5 | 0.0191722623006 | 20 | 0.0357142857143 | 0.545212538808 | 0.54522566651 |
| market_support156_expanded_depth1 | 2026-10-18 | serie_a | True | 1 | 80 | 0.235357464641 | 15 | 0.0434782608696 | 0.637918882025 | 0.640327279249 |
| market_support156_expanded_depth1 | 2026-10-19 | la_liga | True | 0 | 80 | 0.219488412718 | 40 | 0.0208333333333 | 0.519144207851 | 0.520147857087 |
| market_support156_expanded_depth1 | 2026-10-19 | la_liga | True | 1 | 80 | 0.391369439806 | 30 | 0.0263157894737 | 0.570110925927 | 0.574141716412 |
| market_support156_expanded_depth1 | 2026-10-19 | ligue_1 | True | 0 | 0 | 0 | 18 | 0.0384615384615 | 0.614475310987 | 0.614475310987 |
| market_support156_expanded_depth1 | 2026-10-19 | ligue_1 | True | 1 | 80 | 0.34450228747 | 13 | 0.047619047619 | 0.501156251744 | 0.506807767272 |
| market_support156_expanded_depth1 | 2026-10-19 | serie_a | True | 0 | 10 | 0.0594966907189 | 21 | 0.0344827586207 | 0.514603440038 | 0.514725504045 |
| market_support156_expanded_depth1 | 2026-10-19 | serie_a | True | 1 | 80 | 0.209686036501 | 16 | 0.0416666666667 | 0.651459109613 | 0.653291119359 |
| market_support156_expanded_depth1 | 2026-10-20 | la_liga | True | 0 | 80 | 0.19426277782 | 42 | 0.02 | 0.524979061572 | 0.525733822109 |
| market_support156_expanded_depth1 | 2026-10-20 | la_liga | True | 1 | 80 | 0.314986050101 | 31 | 0.025641025641 | 0.495039412302 | 0.497583417732 |
| market_support156_expanded_depth1 | 2026-10-20 | premier_league | True | 0 | 80 | 0.0743701895993 | 20 | 0.0357142857143 | 0.679385618381 | 0.67958315142 |
| market_support156_expanded_depth1 | 2026-10-20 | premier_league | True | 1 | 80 | 0.26232644787 | 14 | 0.0454545454545 | 0.677952247016 | 0.681080209073 |
| market_support156_expanded_depth1 | 2026-10-20 | serie_a | True | 0 | 10 | 0.0934401540324 | 26 | 0.0294117647059 | 0.493483423664 | 0.493740219617 |
| market_support156_expanded_depth1 | 2026-10-20 | serie_a | True | 1 | 80 | 0.252169215685 | 20 | 0.0357142857143 | 0.583183856632 | 0.585454903537 |
| market_support156_expanded_depth1 | 2026-10-22 | la_liga | True | 0 | 80 | 0.0750735193456 | 41 | 0.0204081632653 | 0.561143902288 | 0.561258923376 |
| market_support156_expanded_depth1 | 2026-10-22 | la_liga | True | 1 | 80 | 0.186475941305 | 29 | 0.027027027027 | 0.463338286107 | 0.464278104396 |
| market_support156_expanded_depth1 | 2026-10-24 | bundesliga | True | 0 | 20 | 0.220446817614 | 8 | 0.0625 | 0.534584154727 | 0.53762145469 |
| market_support156_expanded_depth1 | 2026-10-24 | bundesliga | True | 1 | 80 | 0.38583054805 | 6 | 0.0714285714286 | 0.535900426079 | 0.546533655494 |
| market_support156_expanded_depth1 | 2026-10-24 | la_liga | True | 0 | 80 | 0.10052721571 | 39 | 0.0212765957447 | 0.547451279728 | 0.547666295071 |
| market_support156_expanded_depth1 | 2026-10-24 | la_liga | True | 1 | 80 | 0.103068366608 | 28 | 0.0277777777778 | 0.463605842896 | 0.463900928679 |
| market_support156_expanded_depth1 | 2026-10-24 | ligue_1 | True | 0 | 0 | 0 | 20 | 0.0357142857143 | 0.564648667019 | 0.564648667019 |
| market_support156_expanded_depth1 | 2026-10-24 | ligue_1 | True | 1 | 80 | 0.57790065692 | 15 | 0.0434782608696 | 0.473064816884 | 0.487585215548 |
| market_support156_expanded_depth1 | 2026-10-24 | premier_league | True | 0 | 5 | 0.0675252075373 | 25 | 0.030303030303 | 0.652887505982 | 0.653025677304 |
| market_support156_expanded_depth1 | 2026-10-24 | premier_league | True | 1 | 80 | 0.255201480389 | 18 | 0.0384615384615 | 0.635230040486 | 0.637734955701 |
| market_support156_expanded_depth1 | 2026-10-24 | serie_a | True | 0 | 0 | 0 | 28 | 0.0277777777778 | 0.550513888794 | 0.550513888794 |
| market_support156_expanded_depth1 | 2026-10-24 | serie_a | True | 1 | 80 | 0.24577217278 | 20 | 0.0357142857143 | 0.581465140782 | 0.5836224251 |
| market_support156_expanded_depth1 | 2026-10-25 | bundesliga | True | 0 | 20 | 0.133009390408 | 9 | 0.0588235294118 | 0.516330232334 | 0.517370908684 |
| market_support156_expanded_depth1 | 2026-10-25 | bundesliga | True | 1 | 80 | 0.505082274296 | 7 | 0.0666666666667 | 0.55820805573 | 0.57521526265 |
| market_support156_expanded_depth1 | 2026-10-25 | la_liga | True | 0 | 80 | 0.401628110434 | 40 | 0.0208333333333 | 0.570208021887 | 0.573568545618 |
| market_support156_expanded_depth1 | 2026-10-25 | la_liga | True | 1 | 80 | 0.348963016059 | 28 | 0.0277777777778 | 0.448442443147 | 0.451825087219 |
| market_support156_expanded_depth1 | 2026-10-25 | ligue_1 | True | 0 | 0 | 0 | 26 | 0.0294117647059 | 0.536590515656 | 0.536590515656 |
| market_support156_expanded_depth1 | 2026-10-25 | ligue_1 | True | 1 | 80 | 0.674881119134 | 20 | 0.0357142857143 | 0.452744106301 | 0.469010696478 |
| market_support156_expanded_depth1 | 2026-10-25 | premier_league | True | 0 | 20 | 0.0802789718206 | 29 | 0.027027027027 | 0.667542284411 | 0.667716465852 |
| market_support156_expanded_depth1 | 2026-10-25 | premier_league | True | 1 | 80 | 0.092248794997 | 20 | 0.0357142857143 | 0.638813429549 | 0.639117352412 |
| market_support156_expanded_depth1 | 2026-10-25 | serie_a | True | 0 | 10 | 0.0362916594168 | 30 | 0.0263157894737 | 0.534627375925 | 0.534662036044 |
| market_support156_expanded_depth1 | 2026-10-25 | serie_a | True | 1 | 80 | 0.238670675802 | 22 | 0.0333333333333 | 0.57502742779 | 0.576926217507 |
| market_support156_expanded_depth1 | 2026-10-26 | bundesliga | True | 0 | 0 | 0 | 15 | 0.0434782608696 | 0.607757371873 | 0.607757371873 |
| market_support156_expanded_depth1 | 2026-10-26 | bundesliga | True | 1 | 80 | 0.367861737015 | 11 | 0.0526315789474 | 0.644909473631 | 0.652031697714 |
| market_support156_expanded_depth1 | 2026-10-26 | la_liga | True | 0 | 80 | 0.401590825679 | 41 | 0.0204081632653 | 0.582446499911 | 0.585737830345 |
| market_support156_expanded_depth1 | 2026-10-26 | la_liga | True | 1 | 80 | 0.267046382589 | 28 | 0.0277777777778 | 0.423363695159 | 0.425344633228 |
| market_support156_expanded_depth1 | 2026-10-26 | ligue_1 | True | 0 | 0 | 0 | 27 | 0.0285714285714 | 0.520428598618 | 0.520428598618 |
| market_support156_expanded_depth1 | 2026-10-26 | ligue_1 | True | 1 | 80 | 0.508017731698 | 21 | 0.0344827586207 | 0.468051717737 | 0.476951097589 |
| market_support156_expanded_depth1 | 2026-10-26 | premier_league | True | 0 | 5 | 0.0376202040841 | 30 | 0.0263157894737 | 0.658586958178 | 0.658624202382 |
| market_support156_expanded_depth1 | 2026-10-26 | premier_league | True | 1 | 80 | 0.0874176102128 | 21 | 0.0344827586207 | 0.657695349186 | 0.657958860861 |
| market_support156_expanded_depth1 | 2026-10-26 | serie_a | True | 0 | 10 | 0.0736355933375 | 32 | 0.025 | 0.522090723808 | 0.522226278823 |
| market_support156_expanded_depth1 | 2026-10-26 | serie_a | True | 1 | 80 | 0.430425993532 | 24 | 0.03125 | 0.594076550476 | 0.599866129723 |
| market_support156_expanded_depth1 | 2026-10-27 | la_liga | True | 0 | 80 | 0.272187266879 | 39 | 0.0212765957447 | 0.547165572769 | 0.548741868689 |
| market_support156_expanded_depth1 | 2026-10-27 | la_liga | True | 1 | 80 | 0.4282116517 | 28 | 0.0277777777778 | 0.431962870221 | 0.437056348517 |
| market_support156_expanded_depth1 | 2026-10-28 | serie_a | True | 0 | 10 | 0.109168448214 | 36 | 0.0227272727273 | 0.494763229754 | 0.495034087711 |
| market_support156_expanded_depth1 | 2026-10-28 | serie_a | True | 1 | 80 | 0.400162625955 | 28 | 0.0277777777778 | 0.583711022256 | 0.588159081345 |
| market_support156_expanded_depth1 | 2026-10-29 | serie_a | True | 0 | 10 | 0.103234035036 | 38 | 0.0217391304348 | 0.485922628958 | 0.486154308654 |
| market_support156_expanded_depth1 | 2026-10-29 | serie_a | True | 1 | 80 | 0.226528659563 | 30 | 0.0263157894737 | 0.612005111983 | 0.613355512867 |
| market_support156_expanded_depth1 | 2026-10-30 | serie_a | True | 0 | 10 | 0.0891511143712 | 40 | 0.0208333333333 | 0.487262895827 | 0.487428477519 |
| market_support156_expanded_depth1 | 2026-10-30 | serie_a | True | 1 | 80 | 0.212200711265 | 32 | 0.025 | 0.609280874476 | 0.610406603023 |
| market_support156_expanded_depth2 | 2026-09-04 | la_liga | True | 0 | 80 | 0.331321988424 | 0 | 0.125 | 0.467549098485 | 0.481270880987 |
| market_support156_expanded_depth2 | 2026-09-04 | la_liga | True | 1 | 20 | 0.0442453428412 | 0 | 0.125 | 0.605317877811 | 0.605562584106 |
| market_support156_expanded_depth2 | 2026-09-05 | la_liga | True | 0 | 80 | 0.290667782876 | 0 | 0.125 | 0.445131106199 | 0.4556920762 |
| market_support156_expanded_depth2 | 2026-09-05 | la_liga | True | 1 | 0 | 0 | 0 | 0.125 | 0.666823814245 | 0.666823814245 |
| market_support156_expanded_depth2 | 2026-09-06 | la_liga | True | 0 | 80 | 0.339287363619 | 0 | 0.125 | 0.4625873756 | 0.476976864989 |
| market_support156_expanded_depth2 | 2026-09-06 | la_liga | True | 1 | 10 | 0.0159831005457 | 0 | 0.125 | 0.593271804711 | 0.593303737149 |
| market_support156_expanded_depth2 | 2026-09-07 | la_liga | True | 0 | 80 | 0.335162596247 | 0 | 0.125 | 0.457289203091 | 0.471330948832 |
| market_support156_expanded_depth2 | 2026-09-07 | la_liga | True | 1 | 20 | 0.0960251193857 | 0 | 0.125 | 0.549655255966 | 0.55080785891 |
| market_support156_expanded_depth2 | 2026-09-08 | la_liga | True | 0 | 80 | 0.398223802235 | 0 | 0.125 | 0.438395865787 | 0.45821864037 |
| market_support156_expanded_depth2 | 2026-09-08 | la_liga | True | 1 | 20 | 0.0932038009656 | 0 | 0.125 | 0.56211966937 | 0.563205537935 |
| market_support156_expanded_depth2 | 2026-09-12 | la_liga | True | 0 | 80 | 0.406238106385 | 0 | 0.125 | 0.434027227028 | 0.454655901913 |
| market_support156_expanded_depth2 | 2026-09-12 | la_liga | True | 1 | 20 | 0.112173904463 | 0 | 0.125 | 0.552642365473 | 0.554215238578 |
| market_support156_expanded_depth2 | 2026-09-12 | ligue_1 | True | 0 | 10 | 0.0149671365138 | 0 | 0.125 | 0.68653106722 | 0.686559069117 |
| market_support156_expanded_depth2 | 2026-09-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.521337667389 | 0.521337667389 |
| market_support156_expanded_depth2 | 2026-09-12 | premier_league | True | 0 | 80 | 0.0524033444358 | 0 | 0.125 | 0.605733068885 | 0.606076332699 |
| market_support156_expanded_depth2 | 2026-09-12 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.447243940429 | 0.447243940429 |
| market_support156_expanded_depth2 | 2026-09-12 | serie_a | True | 0 | 40 | 0.104302038242 | 0 | 0.125 | 0.727005155209 | 0.728365019607 |
| market_support156_expanded_depth2 | 2026-09-12 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.720788475066 | 0.720788475066 |
| market_support156_expanded_depth2 | 2026-09-13 | la_liga | True | 0 | 80 | 0.31844967294 | 1 | 0.111111111111 | 0.521288819213 | 0.532556618568 |
| market_support156_expanded_depth2 | 2026-09-13 | la_liga | True | 1 | 20 | 0.112173904463 | 0 | 0.125 | 0.552642365473 | 0.554215238578 |
| market_support156_expanded_depth2 | 2026-09-13 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.685199714231 | 0.685199714231 |
| market_support156_expanded_depth2 | 2026-09-13 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.480632149409 | 0.480632149409 |
| market_support156_expanded_depth2 | 2026-09-13 | premier_league | True | 0 | 80 | 0.101297656148 | 0 | 0.125 | 0.629809965686 | 0.631092617579 |
| market_support156_expanded_depth2 | 2026-09-13 | premier_league | True | 1 | 80 | 0.0500394271536 | 0 | 0.125 | 0.452161112209 | 0.452474105243 |
| market_support156_expanded_depth2 | 2026-09-13 | serie_a | True | 0 | 40 | 0.0614937114032 | 0 | 0.125 | 0.738378860999 | 0.738851545567 |
| market_support156_expanded_depth2 | 2026-09-13 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.620011566469 | 0.620011566469 |
| market_support156_expanded_depth2 | 2026-09-14 | la_liga | True | 0 | 80 | 0.443142268878 | 3 | 0.0909090909091 | 0.468222093614 | 0.486074372747 |
| market_support156_expanded_depth2 | 2026-09-14 | la_liga | True | 1 | 20 | 0.254180911177 | 2 | 0.1 | 0.693068442031 | 0.699529235591 |
| market_support156_expanded_depth2 | 2026-09-14 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.676637884525 | 0.676637884525 |
| market_support156_expanded_depth2 | 2026-09-14 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.455451946413 | 0.455451946413 |
| market_support156_expanded_depth2 | 2026-09-14 | serie_a | True | 0 | 40 | 0.0531632096643 | 0 | 0.125 | 0.750031180839 | 0.750384471697 |
| market_support156_expanded_depth2 | 2026-09-14 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.61502486193 | 0.61502486193 |
| market_support156_expanded_depth2 | 2026-09-15 | la_liga | True | 0 | 80 | 0.500094585874 | 6 | 0.0714285714286 | 0.400535139242 | 0.418399038872 |
| market_support156_expanded_depth2 | 2026-09-15 | la_liga | True | 1 | 40 | 0.390647954226 | 5 | 0.0769230769231 | 0.694206739611 | 0.70594564916 |
| market_support156_expanded_depth2 | 2026-09-15 | premier_league | True | 0 | 80 | 0.0448470778702 | 0 | 0.125 | 0.612228667625 | 0.612480075175 |
| market_support156_expanded_depth2 | 2026-09-15 | premier_league | True | 1 | 80 | 0.0330792882154 | 0 | 0.125 | 0.463997436553 | 0.464134216467 |
| market_support156_expanded_depth2 | 2026-09-15 | serie_a | True | 0 | 20 | 0.0223696914588 | 0 | 0.125 | 0.743621770808 | 0.743684321195 |
| market_support156_expanded_depth2 | 2026-09-15 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.660568619224 | 0.660568619224 |
| market_support156_expanded_depth2 | 2026-09-16 | la_liga | True | 0 | 80 | 0.357873137014 | 9 | 0.0588235294118 | 0.517929381298 | 0.525463097898 |
| market_support156_expanded_depth2 | 2026-09-16 | la_liga | True | 1 | 40 | 0.479988232872 | 6 | 0.0714285714286 | 0.678140192212 | 0.69459652819 |
| market_support156_expanded_depth2 | 2026-09-17 | la_liga | True | 0 | 80 | 0.0877897457249 | 11 | 0.0526315789474 | 0.557701478772 | 0.558107112428 |
| market_support156_expanded_depth2 | 2026-09-17 | la_liga | True | 1 | 20 | 0.339530344846 | 7 | 0.0666666666667 | 0.671129709641 | 0.678815099979 |
| market_support156_expanded_depth2 | 2026-09-18 | la_liga | True | 0 | 80 | 0.110739921832 | 14 | 0.0454545454545 | 0.536238257585 | 0.536795681689 |
| market_support156_expanded_depth2 | 2026-09-18 | la_liga | True | 1 | 40 | 0.461231634542 | 10 | 0.0555555555556 | 0.659632697988 | 0.671451288027 |
| market_support156_expanded_depth2 | 2026-09-19 | bundesliga | True | 0 | 80 | 0.231845835049 | 0 | 0.125 | 0.566653658519 | 0.573372719923 |
| market_support156_expanded_depth2 | 2026-09-19 | bundesliga | True | 1 | 80 | 0.0268917725088 | 0 | 0.125 | 0.63466207375 | 0.634752469678 |
| market_support156_expanded_depth2 | 2026-09-19 | la_liga | True | 0 | 80 | 0.251054020293 | 18 | 0.0384615384615 | 0.576651846257 | 0.579076004761 |
| market_support156_expanded_depth2 | 2026-09-19 | la_liga | True | 1 | 40 | 0.35561798042 | 12 | 0.05 | 0.607720688168 | 0.614043895568 |
| market_support156_expanded_depth2 | 2026-09-19 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.675061312197 | 0.675061312197 |
| market_support156_expanded_depth2 | 2026-09-19 | ligue_1 | True | 1 | 20 | 0.010068487568 | 0 | 0.125 | 0.465413091598 | 0.465425763403 |
| market_support156_expanded_depth2 | 2026-09-19 | premier_league | True | 0 | 80 | 0.0791959650707 | 0 | 0.125 | 0.610665523487 | 0.611449523597 |
| market_support156_expanded_depth2 | 2026-09-19 | premier_league | True | 1 | 40 | 0.0688331861796 | 0 | 0.125 | 0.464884155751 | 0.465476406691 |
| market_support156_expanded_depth2 | 2026-09-19 | serie_a | True | 0 | 10 | 0.0138654587279 | 0 | 0.125 | 0.753093925845 | 0.753117957213 |
| market_support156_expanded_depth2 | 2026-09-19 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.618065071758 | 0.618065071758 |
| market_support156_expanded_depth2 | 2026-09-20 | bundesliga | True | 0 | 80 | 0.218675090857 | 0 | 0.125 | 0.545116417284 | 0.551093766704 |
| market_support156_expanded_depth2 | 2026-09-20 | bundesliga | True | 1 | 80 | 0.0744567945415 | 0 | 0.125 | 0.659582603852 | 0.660275580633 |
| market_support156_expanded_depth2 | 2026-09-20 | la_liga | True | 0 | 80 | 0.354561060493 | 20 | 0.0357142857143 | 0.57843164338 | 0.582921412866 |
| market_support156_expanded_depth2 | 2026-09-20 | la_liga | True | 1 | 80 | 0.365853846308 | 13 | 0.047619047619 | 0.599160948083 | 0.605534711743 |
| market_support156_expanded_depth2 | 2026-09-20 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.684601016264 | 0.684601016264 |
| market_support156_expanded_depth2 | 2026-09-20 | ligue_1 | True | 1 | 20 | 0.0283893881779 | 0 | 0.125 | 0.47587924426 | 0.47597998893 |
| market_support156_expanded_depth2 | 2026-09-20 | premier_league | True | 0 | 80 | 0.111302836883 | 0 | 0.125 | 0.616811382678 | 0.618359922865 |
| market_support156_expanded_depth2 | 2026-09-20 | premier_league | True | 1 | 40 | 0.0688331861796 | 0 | 0.125 | 0.464884155751 | 0.465476406691 |
| market_support156_expanded_depth2 | 2026-09-20 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.691412388682 | 0.691412388682 |
| market_support156_expanded_depth2 | 2026-09-20 | serie_a | True | 1 | 20 | 0.000983222952047 | 0 | 0.125 | 0.586809390847 | 0.586809511688 |
| market_support156_expanded_depth2 | 2026-09-21 | bundesliga | True | 0 | 80 | 0.135064858062 | 0 | 0.125 | 0.534706346167 | 0.536986660653 |
| market_support156_expanded_depth2 | 2026-09-21 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.623006901668 | 0.623006901668 |
| market_support156_expanded_depth2 | 2026-09-21 | la_liga | True | 0 | 80 | 0.375139463542 | 21 | 0.0344827586207 | 0.560553134755 | 0.565405880172 |
| market_support156_expanded_depth2 | 2026-09-21 | la_liga | True | 1 | 40 | 0.49205932728 | 14 | 0.0454545454545 | 0.612858893631 | 0.623864456429 |
| market_support156_expanded_depth2 | 2026-09-21 | ligue_1 | True | 0 | 5 | 0.0109609221036 | 0 | 0.125 | 0.670885633129 | 0.670900650856 |
| market_support156_expanded_depth2 | 2026-09-21 | ligue_1 | True | 1 | 40 | 0.0492365268043 | 0 | 0.125 | 0.551214798652 | 0.551517828099 |
| market_support156_expanded_depth2 | 2026-09-21 | serie_a | True | 0 | 20 | 0.0760207063887 | 2 | 0.1 | 0.723503444829 | 0.724081359609 |
| market_support156_expanded_depth2 | 2026-09-21 | serie_a | True | 1 | 0 | 0 | 1 | 0.111111111111 | 0.619885089776 | 0.619885089776 |
| market_support156_expanded_depth2 | 2026-10-10 | bundesliga | True | 0 | 80 | 0.114491236264 | 0 | 0.125 | 0.534260629895 | 0.535899160293 |
| market_support156_expanded_depth2 | 2026-10-10 | bundesliga | True | 1 | 80 | 0.0770613647828 | 0 | 0.125 | 0.595514572681 | 0.596256879424 |
| market_support156_expanded_depth2 | 2026-10-10 | la_liga | True | 0 | 80 | 0.355787931893 | 24 | 0.03125 | 0.524605982694 | 0.528561765584 |
| market_support156_expanded_depth2 | 2026-10-10 | la_liga | True | 1 | 40 | 0.599828353864 | 17 | 0.04 | 0.613745936763 | 0.628137698927 |
| market_support156_expanded_depth2 | 2026-10-10 | ligue_1 | True | 0 | 0 | 0 | 2 | 0.1 | 0.715230259709 | 0.715230259709 |
| market_support156_expanded_depth2 | 2026-10-10 | ligue_1 | True | 1 | 40 | 0.212709383497 | 1 | 0.111111111111 | 0.55436756603 | 0.559394819566 |
| market_support156_expanded_depth2 | 2026-10-10 | premier_league | True | 0 | 80 | 0.251734073091 | 0 | 0.125 | 0.613818132257 | 0.621739387701 |
| market_support156_expanded_depth2 | 2026-10-10 | premier_league | True | 1 | 10 | 0.000784502915304 | 0 | 0.125 | 0.549903023037 | 0.549903099968 |
| market_support156_expanded_depth2 | 2026-10-10 | serie_a | True | 0 | 10 | 0.0404261943267 | 5 | 0.0769230769231 | 0.690492275607 | 0.690617989237 |
| market_support156_expanded_depth2 | 2026-10-10 | serie_a | True | 1 | 20 | 0.134656055943 | 3 | 0.0909090909091 | 0.724827205179 | 0.726475591852 |
| market_support156_expanded_depth2 | 2026-10-11 | bundesliga | True | 0 | 80 | 0.117659375563 | 0 | 0.125 | 0.533553830557 | 0.535284296639 |
| market_support156_expanded_depth2 | 2026-10-11 | bundesliga | True | 1 | 80 | 0.11354570192 | 0 | 0.125 | 0.625974896707 | 0.62758647501 |
| market_support156_expanded_depth2 | 2026-10-11 | la_liga | True | 0 | 80 | 0.328680116111 | 27 | 0.0285714285714 | 0.501978575432 | 0.505065164539 |
| market_support156_expanded_depth2 | 2026-10-11 | la_liga | True | 1 | 80 | 0.799120928531 | 20 | 0.0357142857143 | 0.530584390522 | 0.553391328323 |
| market_support156_expanded_depth2 | 2026-10-11 | ligue_1 | True | 0 | 5 | 0.054314076768 | 8 | 0.0625 | 0.796942702652 | 0.797127078835 |
| market_support156_expanded_depth2 | 2026-10-11 | ligue_1 | True | 1 | 80 | 0.235552882302 | 3 | 0.0909090909091 | 0.535739702404 | 0.540783807892 |
| market_support156_expanded_depth2 | 2026-10-11 | premier_league | True | 0 | 80 | 0.342740457036 | 5 | 0.0769230769231 | 0.808735994495 | 0.817772226871 |
| market_support156_expanded_depth2 | 2026-10-11 | premier_league | True | 1 | 80 | 0.574709430393 | 2 | 0.1 | 0.595510394186 | 0.628539487124 |
| market_support156_expanded_depth2 | 2026-10-11 | serie_a | True | 0 | 10 | 0.0139990934831 | 7 | 0.0666666666667 | 0.642961130741 | 0.642974195715 |
| market_support156_expanded_depth2 | 2026-10-11 | serie_a | True | 1 | 80 | 0.20920876605 | 5 | 0.0769230769231 | 0.771823868513 | 0.77519066142 |
| market_support156_expanded_depth2 | 2026-10-12 | la_liga | True | 0 | 80 | 0.340317722138 | 29 | 0.027027027027 | 0.485473506114 | 0.488603672385 |
| market_support156_expanded_depth2 | 2026-10-12 | la_liga | True | 1 | 80 | 0.675437526675 | 22 | 0.0333333333333 | 0.537085421475 | 0.552292616556 |
| market_support156_expanded_depth2 | 2026-10-12 | ligue_1 | True | 0 | 5 | 0.0363856434155 | 9 | 0.0588235294118 | 0.776679201705 | 0.77675707906 |
| market_support156_expanded_depth2 | 2026-10-12 | ligue_1 | True | 1 | 80 | 0.29896119395 | 4 | 0.0833333333333 | 0.480592186238 | 0.488040335862 |
| market_support156_expanded_depth2 | 2026-10-12 | serie_a | True | 0 | 10 | 0.0123732503379 | 10 | 0.0555555555556 | 0.547601494333 | 0.54760999974 |
| market_support156_expanded_depth2 | 2026-10-12 | serie_a | True | 1 | 80 | 0.251124969136 | 8 | 0.0625 | 0.617722740173 | 0.621664224556 |
| market_support156_expanded_depth2 | 2026-10-13 | la_liga | True | 0 | 80 | 0.122772756282 | 32 | 0.025 | 0.542783408359 | 0.543160237101 |
| market_support156_expanded_depth2 | 2026-10-13 | la_liga | True | 1 | 80 | 0.621491003393 | 23 | 0.0322580645161 | 0.58169711156 | 0.594156823409 |
| market_support156_expanded_depth2 | 2026-10-13 | premier_league | True | 0 | 80 | 0.101525495492 | 9 | 0.0588235294118 | 0.776682651302 | 0.777288970492 |
| market_support156_expanded_depth2 | 2026-10-13 | premier_league | True | 1 | 80 | 0.671625547196 | 5 | 0.0769230769231 | 0.51710866013 | 0.551807189026 |
| market_support156_expanded_depth2 | 2026-10-13 | serie_a | True | 0 | 5 | 0.0127438314189 | 13 | 0.047619047619 | 0.540111012028 | 0.540118745611 |
| market_support156_expanded_depth2 | 2026-10-13 | serie_a | True | 1 | 80 | 0.637533135516 | 10 | 0.0555555555556 | 0.59083144775 | 0.61341191991 |
| market_support156_expanded_depth2 | 2026-10-17 | bundesliga | True | 0 | 40 | 0.0646633437149 | 0 | 0.125 | 0.56886262192 | 0.569385290422 |
| market_support156_expanded_depth2 | 2026-10-17 | bundesliga | True | 1 | 80 | 0.0940895421834 | 0 | 0.125 | 0.613060939858 | 0.614167545102 |
| market_support156_expanded_depth2 | 2026-10-17 | la_liga | True | 0 | 80 | 0.138244989005 | 36 | 0.0227272727273 | 0.518529311308 | 0.518963667604 |
| market_support156_expanded_depth2 | 2026-10-17 | la_liga | True | 1 | 80 | 0.649378130251 | 27 | 0.0285714285714 | 0.562566070384 | 0.574614411985 |
| market_support156_expanded_depth2 | 2026-10-17 | ligue_1 | True | 0 | 5 | 0.0501881079784 | 11 | 0.0526315789474 | 0.7191099684 | 0.719242539252 |
| market_support156_expanded_depth2 | 2026-10-17 | ligue_1 | True | 1 | 80 | 0.29819757286 | 6 | 0.0714285714286 | 0.472474844897 | 0.478826401501 |
| market_support156_expanded_depth2 | 2026-10-17 | premier_league | True | 0 | 80 | 0.122977255116 | 10 | 0.0555555555556 | 0.757365702286 | 0.758205891468 |
| market_support156_expanded_depth2 | 2026-10-17 | premier_league | True | 1 | 80 | 0.635327040549 | 6 | 0.0714285714286 | 0.532698585035 | 0.561530045639 |
| market_support156_expanded_depth2 | 2026-10-17 | serie_a | True | 0 | 5 | 0.0151157832009 | 18 | 0.0384615384615 | 0.570007317885 | 0.570016105843 |
| market_support156_expanded_depth2 | 2026-10-17 | serie_a | True | 1 | 80 | 0.417942852773 | 13 | 0.047619047619 | 0.668297696668 | 0.676615612296 |
| market_support156_expanded_depth2 | 2026-10-18 | bundesliga | True | 0 | 10 | 0.0162611864919 | 5 | 0.0769230769231 | 0.531087227811 | 0.531107568287 |
| market_support156_expanded_depth2 | 2026-10-18 | bundesliga | True | 1 | 80 | 0.485567837939 | 4 | 0.0833333333333 | 0.507301916129 | 0.526949926566 |
| market_support156_expanded_depth2 | 2026-10-18 | la_liga | True | 0 | 80 | 0.187957117423 | 39 | 0.0212765957447 | 0.527762262964 | 0.528513919943 |
| market_support156_expanded_depth2 | 2026-10-18 | la_liga | True | 1 | 80 | 0.463083452848 | 29 | 0.027027027027 | 0.571289472269 | 0.577085317791 |
| market_support156_expanded_depth2 | 2026-10-18 | ligue_1 | True | 0 | 0 | 0 | 17 | 0.04 | 0.623742112042 | 0.623742112042 |
| market_support156_expanded_depth2 | 2026-10-18 | ligue_1 | True | 1 | 80 | 0.354150759589 | 12 | 0.05 | 0.525096191658 | 0.531367329684 |
| market_support156_expanded_depth2 | 2026-10-18 | premier_league | True | 0 | 80 | 0.115032049395 | 15 | 0.0434782608696 | 0.661207596552 | 0.661782917091 |
| market_support156_expanded_depth2 | 2026-10-18 | premier_league | True | 1 | 80 | 0.211607507533 | 11 | 0.0526315789474 | 0.657318004494 | 0.659674727507 |
| market_support156_expanded_depth2 | 2026-10-18 | serie_a | True | 0 | 5 | 0.0359223537446 | 20 | 0.0357142857143 | 0.545145299643 | 0.54519138591 |
| market_support156_expanded_depth2 | 2026-10-18 | serie_a | True | 1 | 80 | 0.371334200822 | 15 | 0.0434782608696 | 0.626233388877 | 0.632228566646 |
| market_support156_expanded_depth2 | 2026-10-19 | la_liga | True | 0 | 80 | 0.18168722527 | 40 | 0.0208333333333 | 0.518860134383 | 0.519547847879 |
| market_support156_expanded_depth2 | 2026-10-19 | la_liga | True | 1 | 80 | 0.444999807606 | 30 | 0.0263157894737 | 0.565314239167 | 0.570525418872 |
| market_support156_expanded_depth2 | 2026-10-19 | ligue_1 | True | 0 | 0 | 0 | 18 | 0.0384615384615 | 0.614475310987 | 0.614475310987 |
| market_support156_expanded_depth2 | 2026-10-19 | ligue_1 | True | 1 | 80 | 0.253059726147 | 13 | 0.047619047619 | 0.506438174381 | 0.509487661285 |
| market_support156_expanded_depth2 | 2026-10-19 | serie_a | True | 0 | 5 | 0.0499403746955 | 21 | 0.0344827586207 | 0.514679995637 | 0.514765997052 |
| market_support156_expanded_depth2 | 2026-10-19 | serie_a | True | 1 | 80 | 0.324376990972 | 16 | 0.0416666666667 | 0.643078995555 | 0.647463180233 |
| market_support156_expanded_depth2 | 2026-10-20 | la_liga | True | 0 | 80 | 0.134443820694 | 42 | 0.02 | 0.525554397998 | 0.525915900817 |
| market_support156_expanded_depth2 | 2026-10-20 | la_liga | True | 1 | 80 | 0.347008390867 | 31 | 0.025641025641 | 0.492838791281 | 0.495926350854 |
| market_support156_expanded_depth2 | 2026-10-20 | premier_league | True | 0 | 80 | 0.251112793721 | 20 | 0.0357142857143 | 0.672002987161 | 0.67425504556 |
| market_support156_expanded_depth2 | 2026-10-20 | premier_league | True | 1 | 80 | 0.477213794833 | 14 | 0.0454545454545 | 0.650734617992 | 0.661086118264 |
| market_support156_expanded_depth2 | 2026-10-20 | serie_a | True | 0 | 10 | 0.143191478834 | 26 | 0.0294117647059 | 0.492761524443 | 0.493364577373 |
| market_support156_expanded_depth2 | 2026-10-20 | serie_a | True | 1 | 80 | 0.405235482868 | 20 | 0.0357142857143 | 0.571176294418 | 0.577041144296 |
| market_support156_expanded_depth2 | 2026-10-22 | la_liga | True | 0 | 80 | 0.0811324419775 | 41 | 0.0204081632653 | 0.560796386542 | 0.560930722729 |
| market_support156_expanded_depth2 | 2026-10-22 | la_liga | True | 1 | 80 | 0.258819542013 | 29 | 0.027027027027 | 0.460374989668 | 0.462185464136 |
| market_support156_expanded_depth2 | 2026-10-24 | bundesliga | True | 0 | 10 | 0.136027448005 | 8 | 0.0625 | 0.538618267624 | 0.539774734287 |
| market_support156_expanded_depth2 | 2026-10-24 | bundesliga | True | 1 | 80 | 0.503100810812 | 6 | 0.0714285714286 | 0.514220868372 | 0.532300184504 |
| market_support156_expanded_depth2 | 2026-10-24 | la_liga | True | 0 | 80 | 0.185018100115 | 39 | 0.0212765957447 | 0.544450942876 | 0.545179276862 |
| market_support156_expanded_depth2 | 2026-10-24 | la_liga | True | 1 | 80 | 0.160768993173 | 28 | 0.0277777777778 | 0.462238993886 | 0.462956956918 |
| market_support156_expanded_depth2 | 2026-10-24 | ligue_1 | True | 0 | 0 | 0 | 20 | 0.0357142857143 | 0.564648667019 | 0.564648667019 |
| market_support156_expanded_depth2 | 2026-10-24 | ligue_1 | True | 1 | 80 | 0.496952920112 | 15 | 0.0434782608696 | 0.479846253373 | 0.490583740538 |
| market_support156_expanded_depth2 | 2026-10-24 | premier_league | True | 0 | 80 | 0.0781577462623 | 25 | 0.030303030303 | 0.652446778317 | 0.652631888418 |
| market_support156_expanded_depth2 | 2026-10-24 | premier_league | True | 1 | 80 | 0.564362033253 | 18 | 0.0384615384615 | 0.599121349478 | 0.611371522731 |
| market_support156_expanded_depth2 | 2026-10-24 | serie_a | True | 0 | 5 | 0.0585380900983 | 28 | 0.0277777777778 | 0.55031933335 | 0.550414519683 |
| market_support156_expanded_depth2 | 2026-10-24 | serie_a | True | 1 | 80 | 0.399021675979 | 20 | 0.0357142857143 | 0.569652622192 | 0.575338989974 |
| market_support156_expanded_depth2 | 2026-10-25 | bundesliga | True | 0 | 10 | 0.0726048552079 | 9 | 0.0588235294118 | 0.517893530591 | 0.518203616768 |
| market_support156_expanded_depth2 | 2026-10-25 | bundesliga | True | 1 | 80 | 0.645200876094 | 7 | 0.0666666666667 | 0.523287603618 | 0.551039881652 |
| market_support156_expanded_depth2 | 2026-10-25 | la_liga | True | 0 | 80 | 0.43963205294 | 40 | 0.0208333333333 | 0.561698315982 | 0.565724906439 |
| market_support156_expanded_depth2 | 2026-10-25 | la_liga | True | 1 | 80 | 0.453954851611 | 28 | 0.0277777777778 | 0.441412507394 | 0.447136813152 |
| market_support156_expanded_depth2 | 2026-10-25 | ligue_1 | True | 0 | 0 | 0 | 26 | 0.0294117647059 | 0.536590515656 | 0.536590515656 |
| market_support156_expanded_depth2 | 2026-10-25 | ligue_1 | True | 1 | 80 | 0.484413398146 | 20 | 0.0357142857143 | 0.469549884006 | 0.477930467588 |
| market_support156_expanded_depth2 | 2026-10-25 | premier_league | True | 0 | 80 | 0.0947990809918 | 29 | 0.027027027027 | 0.666991522864 | 0.667234411127 |
| market_support156_expanded_depth2 | 2026-10-25 | premier_league | True | 1 | 80 | 0.433126367212 | 20 | 0.0357142857143 | 0.614395890482 | 0.621095835124 |
| market_support156_expanded_depth2 | 2026-10-25 | serie_a | True | 0 | 5 | 0.104996294869 | 30 | 0.0263157894737 | 0.534105908531 | 0.534396019635 |
| market_support156_expanded_depth2 | 2026-10-25 | serie_a | True | 1 | 80 | 0.369017108136 | 22 | 0.0333333333333 | 0.565823426834 | 0.570362547704 |
| market_support156_expanded_depth2 | 2026-10-26 | bundesliga | True | 0 | 0 | 0 | 15 | 0.0434782608696 | 0.607757371873 | 0.607757371873 |
| market_support156_expanded_depth2 | 2026-10-26 | bundesliga | True | 1 | 80 | 0.658073582128 | 11 | 0.0526315789474 | 0.599417542696 | 0.622210218458 |
| market_support156_expanded_depth2 | 2026-10-26 | la_liga | True | 0 | 80 | 0.386654212725 | 41 | 0.0204081632653 | 0.578242531032 | 0.581293581649 |
| market_support156_expanded_depth2 | 2026-10-26 | la_liga | True | 1 | 80 | 0.320845539076 | 28 | 0.0277777777778 | 0.420291964567 | 0.423151460676 |
| market_support156_expanded_depth2 | 2026-10-26 | ligue_1 | True | 0 | 0 | 0 | 27 | 0.0285714285714 | 0.520428598618 | 0.520428598618 |
| market_support156_expanded_depth2 | 2026-10-26 | ligue_1 | True | 1 | 40 | 0.375996713027 | 21 | 0.0344827586207 | 0.478630713856 | 0.483505663104 |
| market_support156_expanded_depth2 | 2026-10-26 | premier_league | True | 0 | 80 | 0.00963321545122 | 30 | 0.0263157894737 | 0.65865308827 | 0.658655530345 |
| market_support156_expanded_depth2 | 2026-10-26 | premier_league | True | 1 | 80 | 0.416262359301 | 21 | 0.0344827586207 | 0.635730605872 | 0.641705583519 |
| market_support156_expanded_depth2 | 2026-10-26 | serie_a | True | 0 | 10 | 0.138904714802 | 32 | 0.025 | 0.521357508016 | 0.52183987101 |
| market_support156_expanded_depth2 | 2026-10-26 | serie_a | True | 1 | 80 | 0.631775355815 | 24 | 0.03125 | 0.565840672831 | 0.578313800963 |
| market_support156_expanded_depth2 | 2026-10-27 | la_liga | True | 0 | 20 | 0.398642428215 | 39 | 0.0212765957447 | 0.542606607558 | 0.545987794485 |
| market_support156_expanded_depth2 | 2026-10-27 | la_liga | True | 1 | 80 | 0.499924874196 | 28 | 0.0277777777778 | 0.425389525663 | 0.432331883436 |
| market_support156_expanded_depth2 | 2026-10-28 | serie_a | True | 0 | 10 | 0.151090201379 | 36 | 0.0227272727273 | 0.494233235127 | 0.494752058967 |
| market_support156_expanded_depth2 | 2026-10-28 | serie_a | True | 1 | 80 | 0.559460563827 | 28 | 0.0277777777778 | 0.563456652633 | 0.572150989369 |
| market_support156_expanded_depth2 | 2026-10-29 | serie_a | True | 0 | 10 | 0.177335150522 | 38 | 0.0217391304348 | 0.484962632133 | 0.485646278994 |
| market_support156_expanded_depth2 | 2026-10-29 | serie_a | True | 1 | 80 | 0.373804135966 | 30 | 0.0263157894737 | 0.600808081274 | 0.604485174223 |
| market_support156_expanded_depth2 | 2026-10-30 | serie_a | True | 0 | 5 | 0.142735800449 | 40 | 0.0208333333333 | 0.486734531053 | 0.487158979151 |
| market_support156_expanded_depth2 | 2026-10-30 | serie_a | True | 1 | 80 | 0.345347444499 | 32 | 0.025 | 0.599686071421 | 0.602667692857 |

新增最高market_support156_compact_depth1_round94_25：混淆矩阵[[95, 0, 23], [36, 9, 18], [32, 1, 44]]，平局命中9、误报1。
整日bootstrap：{'method': 'resample_whole_Beijing_days_across_leagues_with_replacement', 'repetitions': 10000, 'seed': 731, 'blocks': 31, 'denominator': 'variable_bootstrap_size_original_evaluation_remains_258', 'accuracy_percentile95_percent': [50.43468890554722, 64.23357664233576], 'accuracy_delta_vs_round94_percentile95_points': [-3.9568345323741005, 0.8849557522123894], 'positive_delta_fraction_descriptive_only': 0.0514, 'selection_bias_corrected': False, 'not_future_success_probability': True}。
352次外层独立重拟合，OOF唯一拟合732次；惩罚复算4224组，最大标量误差2.66e-15；366方案全量/五联赛/两月2928组指标全部复算。
