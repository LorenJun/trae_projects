# 第157轮：曲率加权树分裂

完整258场、88个联赛/北京日窗口、1433场三盘历史；新增最高147/258，历史最高153/258，目标至少168/258。
风险：反复研究同一258场的选择偏差未校正，没有未触碰留出集；整日bootstrap仅描述，不激活生产。极低概率会放大伪响应，叶更新仍限幅。
唯一变化是分裂目标curvature_weighted_squared_error_on_newton_pseudoresponse：伪响应(y-p)/(p(1-p))，权重为季权重×p(1-p)，条件主客头平局权重为0；沿用Newton叶G/(H+0.3)及[-2,2]限幅。这不是精确正则化XGBoost增益搜索。保持156四规格、逐日OOF、最近20可用历史日75%分选轮/校准、rho=1/(本季有效分支监督行数+8)、J=加权二元NLL+rho×alpha²及13档平局偏移。训练、选轮、校准及rho排除目标北京日与未来；不筛场、不拼接联赛赢家。
20组树合成、16组穷举根分裂、36组完整合成模型及缓存/时间污染控制先于真实拟合；独立重拟合逐叶、逐节点复算曲率权重、伪响应均值/方差和分裂误差非增。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_curvature157_compact_depth1 | 137 | 53.1008 | 0.967201 | 0.575648 | 0.032868 | 4/27 |
| market_curvature157_compact_depth1_market25 | 141 | 54.6512 | 0.960179 | 0.569586 | 0.089247 | 4/26 |
| market_curvature157_compact_depth1_round94_25 | 147 | 56.9767 | 0.959566 | 0.569391 | 0.078014 | 4/27 |
| market_curvature157_compact_depth2 | 137 | 53.1008 | 0.975099 | 0.581169 | 0.036562 | 6/27 |
| market_curvature157_compact_depth2_market25 | 142 | 55.0388 | 0.961883 | 0.570649 | 0.070817 | 4/26 |
| market_curvature157_compact_depth2_round94_25 | 145 | 56.2016 | 0.961327 | 0.570470 | 0.073273 | 4/26 |
| market_curvature157_expanded_depth1 | 138 | 53.4884 | 0.969872 | 0.576832 | 0.038797 | 4/27 |
| market_curvature157_expanded_depth1_market25 | 140 | 54.2636 | 0.960435 | 0.569636 | 0.086168 | 4/26 |
| market_curvature157_expanded_depth1_round94_25 | 147 | 56.9767 | 0.959612 | 0.569304 | 0.066637 | 3/25 |
| market_curvature157_expanded_depth2 | 138 | 53.4884 | 0.965721 | 0.573352 | 0.035054 | 4/29 |
| market_curvature157_expanded_depth2_market25 | 142 | 55.0388 | 0.958923 | 0.568608 | 0.066843 | 4/26 |
| market_curvature157_expanded_depth2_round94_25 | 145 | 56.2016 | 0.957981 | 0.568444 | 0.065956 | 3/26 |

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_curvature157_compact_depth1 | market_support156_compact_depth1 | 2/0 | 2 | -0.003050 | -0.001643 |
| market_curvature157_compact_depth1_market25 | market_support156_compact_depth1_market25 | 1/1 | 0 | -0.001000 | -0.000540 |
| market_curvature157_compact_depth1_round94_25 | market_support156_compact_depth1_round94_25 | 0/1 | -1 | -0.001146 | -0.000528 |
| market_curvature157_compact_depth2 | market_support156_compact_depth2 | 1/2 | -1 | 0.002348 | 0.002482 |
| market_curvature157_compact_depth2_market25 | market_support156_compact_depth2_market25 | 1/1 | 0 | 0.000333 | 0.000373 |
| market_curvature157_compact_depth2_round94_25 | market_support156_compact_depth2_round94_25 | 0/0 | 0 | 0.000222 | 0.000332 |
| market_curvature157_expanded_depth1 | market_support156_expanded_depth1 | 1/4 | -3 | -0.000490 | -0.000132 |
| market_curvature157_expanded_depth1_market25 | market_support156_expanded_depth1_market25 | 1/1 | 0 | -0.000470 | -0.000197 |
| market_curvature157_expanded_depth1_round94_25 | market_support156_expanded_depth1_round94_25 | 0/0 | 0 | -0.000370 | -0.000135 |
| market_curvature157_expanded_depth2 | market_support156_expanded_depth2 | 4/1 | 3 | -0.005847 | -0.004456 |
| market_curvature157_expanded_depth2_market25 | market_support156_expanded_depth2_market25 | 3/0 | 3 | -0.001638 | -0.001113 |
| market_curvature157_expanded_depth2_round94_25 | market_support156_expanded_depth2_round94_25 | 0/0 | 0 | -0.001814 | -0.001173 |

| 范围 | 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---|---:|---:|---:|---:|---:|
| by_league | bundesliga | market_curvature157_compact_depth1 | 36 | 20 | 1.041631 | 0.628580 | 0.203177 |
| by_league | bundesliga | market_curvature157_compact_depth1_market25 | 36 | 20 | 1.032747 | 0.622673 | 0.151319 |
| by_league | bundesliga | market_curvature157_compact_depth1_round94_25 | 36 | 21 | 1.023412 | 0.617011 | 0.187533 |
| by_league | bundesliga | market_curvature157_compact_depth2 | 36 | 20 | 1.050355 | 0.633934 | 0.147737 |
| by_league | bundesliga | market_curvature157_compact_depth2_market25 | 36 | 20 | 1.034810 | 0.623863 | 0.151392 |
| by_league | bundesliga | market_curvature157_compact_depth2_round94_25 | 36 | 21 | 1.025418 | 0.618243 | 0.187512 |
| by_league | bundesliga | market_curvature157_expanded_depth1 | 36 | 20 | 1.042844 | 0.628086 | 0.180028 |
| by_league | bundesliga | market_curvature157_expanded_depth1_market25 | 36 | 20 | 1.032752 | 0.622435 | 0.151963 |
| by_league | bundesliga | market_curvature157_expanded_depth1_round94_25 | 36 | 21 | 1.023463 | 0.616836 | 0.186672 |
| by_league | bundesliga | market_curvature157_expanded_depth2 | 36 | 19 | 1.048229 | 0.630535 | 0.189522 |
| by_league | bundesliga | market_curvature157_expanded_depth2_market25 | 36 | 20 | 1.033751 | 0.622860 | 0.152540 |
| by_league | bundesliga | market_curvature157_expanded_depth2_round94_25 | 36 | 21 | 1.024688 | 0.617490 | 0.186007 |
| by_league | la_liga | market_curvature157_compact_depth1 | 69 | 37 | 0.930773 | 0.554720 | 0.089237 |
| by_league | la_liga | market_curvature157_compact_depth1_market25 | 69 | 38 | 0.930806 | 0.552316 | 0.146519 |
| by_league | la_liga | market_curvature157_compact_depth1_round94_25 | 69 | 42 | 0.939804 | 0.557371 | 0.105638 |
| by_league | la_liga | market_curvature157_compact_depth2 | 69 | 36 | 0.953287 | 0.572553 | 0.119430 |
| by_league | la_liga | market_curvature157_compact_depth2_market25 | 69 | 40 | 0.935898 | 0.555835 | 0.124808 |
| by_league | la_liga | market_curvature157_compact_depth2_round94_25 | 69 | 42 | 0.944802 | 0.560619 | 0.101633 |
| by_league | la_liga | market_curvature157_expanded_depth1 | 69 | 37 | 0.934310 | 0.554444 | 0.089710 |
| by_league | la_liga | market_curvature157_expanded_depth1_market25 | 69 | 38 | 0.930527 | 0.551546 | 0.133860 |
| by_league | la_liga | market_curvature157_expanded_depth1_round94_25 | 69 | 42 | 0.939376 | 0.556307 | 0.133854 |
| by_league | la_liga | market_curvature157_expanded_depth2 | 69 | 41 | 0.919854 | 0.544793 | 0.091135 |
| by_league | la_liga | market_curvature157_expanded_depth2_market25 | 69 | 39 | 0.928374 | 0.549978 | 0.119318 |
| by_league | la_liga | market_curvature157_expanded_depth2_round94_25 | 69 | 42 | 0.936655 | 0.554683 | 0.111166 |
| by_league | ligue_1 | market_curvature157_compact_depth1 | 43 | 26 | 0.917839 | 0.541540 | 0.107135 |
| by_league | ligue_1 | market_curvature157_compact_depth1_market25 | 43 | 25 | 0.901928 | 0.528156 | 0.176920 |
| by_league | ligue_1 | market_curvature157_compact_depth1_round94_25 | 43 | 25 | 0.914252 | 0.532870 | 0.155055 |
| by_league | ligue_1 | market_curvature157_compact_depth2 | 43 | 26 | 0.915694 | 0.540181 | 0.111198 |
| by_league | ligue_1 | market_curvature157_compact_depth2_market25 | 43 | 25 | 0.901821 | 0.528067 | 0.149628 |
| by_league | ligue_1 | market_curvature157_compact_depth2_round94_25 | 43 | 25 | 0.913891 | 0.532605 | 0.155709 |
| by_league | ligue_1 | market_curvature157_expanded_depth1 | 43 | 26 | 0.913978 | 0.539451 | 0.109106 |
| by_league | ligue_1 | market_curvature157_expanded_depth1_market25 | 43 | 25 | 0.901127 | 0.527729 | 0.177402 |
| by_league | ligue_1 | market_curvature157_expanded_depth1_round94_25 | 43 | 26 | 0.913514 | 0.532451 | 0.132026 |
| by_league | ligue_1 | market_curvature157_expanded_depth2 | 43 | 26 | 0.919459 | 0.543883 | 0.106103 |
| by_league | ligue_1 | market_curvature157_expanded_depth2_market25 | 43 | 25 | 0.902474 | 0.528775 | 0.177209 |
| by_league | ligue_1 | market_curvature157_expanded_depth2_round94_25 | 43 | 25 | 0.914823 | 0.533593 | 0.154351 |
| by_league | premier_league | market_curvature157_compact_depth1 | 50 | 21 | 1.038149 | 0.627185 | 0.106601 |
| by_league | premier_league | market_curvature157_compact_depth1_market25 | 50 | 23 | 1.028989 | 0.619715 | 0.078185 |
| by_league | premier_league | market_curvature157_compact_depth1_round94_25 | 50 | 25 | 1.029412 | 0.621394 | 0.039777 |
| by_league | premier_league | market_curvature157_compact_depth2 | 50 | 22 | 1.033304 | 0.623716 | 0.086893 |
| by_league | premier_league | market_curvature157_compact_depth2_market25 | 50 | 23 | 1.027823 | 0.618934 | 0.078446 |
| by_league | premier_league | market_curvature157_compact_depth2_round94_25 | 50 | 25 | 1.028248 | 0.620618 | 0.039527 |
| by_league | premier_league | market_curvature157_expanded_depth1 | 50 | 22 | 1.045216 | 0.632505 | 0.068075 |
| by_league | premier_league | market_curvature157_expanded_depth1_market25 | 50 | 23 | 1.030392 | 0.620843 | 0.070510 |
| by_league | premier_league | market_curvature157_expanded_depth1_round94_25 | 50 | 24 | 1.030346 | 0.622420 | 0.023499 |
| by_league | premier_league | market_curvature157_expanded_depth2 | 50 | 20 | 1.045454 | 0.630971 | 0.118591 |
| by_league | premier_league | market_curvature157_expanded_depth2_market25 | 50 | 23 | 1.027556 | 0.619291 | 0.043699 |
| by_league | premier_league | market_curvature157_expanded_depth2_round94_25 | 50 | 24 | 1.027243 | 0.620912 | 0.017639 |
| by_league | serie_a | market_curvature157_compact_depth1 | 60 | 33 | 0.940689 | 0.549452 | 0.085406 |
| by_league | serie_a | market_curvature157_compact_depth1_market25 | 60 | 35 | 0.934824 | 0.545510 | 0.102907 |
| by_league | serie_a | market_curvature157_compact_depth1_round94_25 | 60 | 34 | 0.918256 | 0.537479 | 0.140352 |
| by_league | serie_a | market_curvature157_compact_depth2 | 60 | 33 | 0.949099 | 0.553338 | 0.085708 |
| by_league | serie_a | market_curvature157_compact_depth2_market25 | 60 | 34 | 0.936104 | 0.546039 | 0.104626 |
| by_league | serie_a | market_curvature157_compact_depth2_round94_25 | 60 | 32 | 0.920105 | 0.538481 | 0.117887 |
| by_league | serie_a | market_curvature157_expanded_depth1 | 60 | 33 | 0.944257 | 0.552223 | 0.083895 |
| by_league | serie_a | market_curvature157_expanded_depth1_market25 | 60 | 34 | 0.935643 | 0.546122 | 0.086025 |
| by_league | serie_a | market_curvature157_expanded_depth1_round94_25 | 60 | 34 | 0.918666 | 0.537879 | 0.119932 |
| by_league | serie_a | market_curvature157_expanded_depth2 | 60 | 32 | 0.935676 | 0.544988 | 0.153536 |
| by_league | serie_a | market_curvature157_expanded_depth2_market25 | 60 | 35 | 0.932418 | 0.543791 | 0.060973 |
| by_league | serie_a | market_curvature157_expanded_depth2_round94_25 | 60 | 33 | 0.915694 | 0.536096 | 0.136300 |
| by_month | 2026-09 | market_curvature157_compact_depth1 | 106 | 45 | 1.024027 | 0.617027 | 0.124983 |
| by_month | 2026-09 | market_curvature157_compact_depth1_market25 | 106 | 49 | 1.006217 | 0.603109 | 0.131514 |
| by_month | 2026-09 | market_curvature157_compact_depth1_round94_25 | 106 | 53 | 1.006127 | 0.602473 | 0.055077 |
| by_month | 2026-09 | market_curvature157_compact_depth2 | 106 | 46 | 1.033262 | 0.624136 | 0.101713 |
| by_month | 2026-09 | market_curvature157_compact_depth2_market25 | 106 | 50 | 1.007996 | 0.604306 | 0.121296 |
| by_month | 2026-09 | market_curvature157_compact_depth2_round94_25 | 106 | 53 | 1.007824 | 0.603488 | 0.057971 |
| by_month | 2026-09 | market_curvature157_expanded_depth1 | 106 | 47 | 1.020873 | 0.613489 | 0.108434 |
| by_month | 2026-09 | market_curvature157_expanded_depth1_market25 | 106 | 49 | 1.005135 | 0.602098 | 0.123728 |
| by_month | 2026-09 | market_curvature157_expanded_depth1_round94_25 | 106 | 53 | 1.004730 | 0.601283 | 0.056284 |
| by_month | 2026-09 | market_curvature157_expanded_depth2 | 106 | 48 | 1.005700 | 0.603999 | 0.089658 |
| by_month | 2026-09 | market_curvature157_expanded_depth2_market25 | 106 | 50 | 1.000752 | 0.599576 | 0.112396 |
| by_month | 2026-09 | market_curvature157_expanded_depth2_round94_25 | 106 | 53 | 0.999995 | 0.598758 | 0.080440 |
| by_month | 2026-10 | market_curvature157_compact_depth1 | 152 | 92 | 0.927573 | 0.546791 | 0.086757 |
| by_month | 2026-10 | market_curvature157_compact_depth1_market25 | 152 | 92 | 0.928074 | 0.546208 | 0.088099 |
| by_month | 2026-10 | market_curvature157_compact_depth1_round94_25 | 152 | 94 | 0.927096 | 0.546321 | 0.106161 |
| by_month | 2026-10 | market_curvature157_compact_depth2 | 152 | 91 | 0.934538 | 0.551205 | 0.075946 |
| by_month | 2026-10 | market_curvature157_compact_depth2_market25 | 152 | 92 | 0.929725 | 0.547179 | 0.087620 |
| by_month | 2026-10 | market_curvature157_compact_depth2_round94_25 | 152 | 92 | 0.928901 | 0.547444 | 0.108477 |
| by_month | 2026-10 | market_curvature157_expanded_depth1 | 152 | 91 | 0.934306 | 0.551269 | 0.077010 |
| by_month | 2026-10 | market_curvature157_expanded_depth1_market25 | 152 | 91 | 0.929262 | 0.546999 | 0.083906 |
| by_month | 2026-10 | market_curvature157_expanded_depth1_round94_25 | 152 | 94 | 0.928149 | 0.547002 | 0.107031 |
| by_month | 2026-10 | market_curvature157_expanded_depth2 | 152 | 90 | 0.937842 | 0.551980 | 0.076750 |
| by_month | 2026-10 | market_curvature157_expanded_depth2_market25 | 152 | 92 | 0.929753 | 0.547011 | 0.087915 |
| by_month | 2026-10 | market_curvature157_expanded_depth2_round94_25 | 152 | 92 | 0.928682 | 0.547304 | 0.092216 |

| 排序方案 | 主胜AUC | 平局AUC | 客胜AUC |
|---|---:|---:|---:|
| market | 0.719189 | 0.654701 | 0.730143 |
| round94_best | 0.717676 | 0.608628 | 0.732439 |
| market_curvature157_compact_depth1 | 0.706356 | 0.612291 | 0.730143 |
| market_curvature157_compact_depth1_market25 | 0.717010 | 0.639398 | 0.729999 |
| market_curvature157_compact_depth1_round94_25 | 0.720823 | 0.607326 | 0.736385 |
| market_curvature157_compact_depth2 | 0.696550 | 0.595686 | 0.725048 |
| market_curvature157_compact_depth2_market25 | 0.715496 | 0.630688 | 0.730789 |
| market_curvature157_compact_depth2_round94_25 | 0.719492 | 0.602198 | 0.734161 |
| market_curvature157_expanded_depth1 | 0.701029 | 0.600977 | 0.729497 |
| market_curvature157_expanded_depth1_market25 | 0.716162 | 0.635165 | 0.731937 |
| market_curvature157_expanded_depth1_round94_25 | 0.720339 | 0.604558 | 0.736170 |
| market_curvature157_expanded_depth2 | 0.707627 | 0.631746 | 0.718232 |
| market_curvature157_expanded_depth2_market25 | 0.719189 | 0.644607 | 0.728923 |
| market_curvature157_expanded_depth2_round94_25 | 0.722034 | 0.616931 | 0.733443 |

| 模型 | 北京日 | 联赛 | 学习 | 分支 | 轮数 | alpha | 本季监督 | rho | NLL | J |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| market_curvature157_compact_depth1 | 2026-09-04 | la_liga | True | 0 | 80 | 0.276670175208 | 0 | 0.125 | 0.478933918999 | 0.488502217231 |
| market_curvature157_compact_depth1 | 2026-09-04 | la_liga | True | 1 | 40 | 0.0732887236286 | 0 | 0.125 | 0.604411168599 | 0.605082573225 |
| market_curvature157_compact_depth1 | 2026-09-05 | la_liga | True | 0 | 80 | 0.312139964305 | 0 | 0.125 | 0.443206914583 | 0.455385834247 |
| market_curvature157_compact_depth1 | 2026-09-05 | la_liga | True | 1 | 0 | 0 | 0 | 0.125 | 0.666823814245 | 0.666823814245 |
| market_curvature157_compact_depth1 | 2026-09-06 | la_liga | True | 0 | 80 | 0.337973118815 | 0 | 0.125 | 0.465235147832 | 0.479513376463 |
| market_curvature157_compact_depth1 | 2026-09-06 | la_liga | True | 1 | 5 | 0.00754295338722 | 0 | 0.125 | 0.593323128284 | 0.593330240302 |
| market_curvature157_compact_depth1 | 2026-09-07 | la_liga | True | 0 | 80 | 0.288966678995 | 0 | 0.125 | 0.466748980817 | 0.477186698514 |
| market_curvature157_compact_depth1 | 2026-09-07 | la_liga | True | 1 | 80 | 0.126417569039 | 0 | 0.125 | 0.547655342187 | 0.549653017408 |
| market_curvature157_compact_depth1 | 2026-09-08 | la_liga | True | 0 | 80 | 0.325883991156 | 0 | 0.125 | 0.45461027528 | 0.467885322242 |
| market_curvature157_compact_depth1 | 2026-09-08 | la_liga | True | 1 | 80 | 0.16577696242 | 0 | 0.125 | 0.556660477874 | 0.560095728032 |
| market_curvature157_compact_depth1 | 2026-09-12 | la_liga | True | 0 | 80 | 0.329230506465 | 0 | 0.125 | 0.451515336029 | 0.465064426827 |
| market_curvature157_compact_depth1 | 2026-09-12 | la_liga | True | 1 | 80 | 0.162233385888 | 0 | 0.125 | 0.548551412817 | 0.551841371755 |
| market_curvature157_compact_depth1 | 2026-09-12 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.686589150168 | 0.686589150168 |
| market_curvature157_compact_depth1 | 2026-09-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.521337667389 | 0.521337667389 |
| market_curvature157_compact_depth1 | 2026-09-12 | premier_league | True | 0 | 80 | 0.0414067738042 | 0 | 0.125 | 0.606061754844 | 0.606276069958 |
| market_curvature157_compact_depth1 | 2026-09-12 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.447243940429 | 0.447243940429 |
| market_curvature157_compact_depth1 | 2026-09-12 | serie_a | True | 0 | 20 | 0.00397555511185 | 0 | 0.125 | 0.730212007731 | 0.730213983361 |
| market_curvature157_compact_depth1 | 2026-09-12 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.720788475066 | 0.720788475066 |
| market_curvature157_compact_depth1 | 2026-09-13 | la_liga | True | 0 | 80 | 0.228208335712 | 1 | 0.111111111111 | 0.534615228041 | 0.54040178854 |
| market_curvature157_compact_depth1 | 2026-09-13 | la_liga | True | 1 | 80 | 0.162233385888 | 0 | 0.125 | 0.548551412817 | 0.551841371755 |
| market_curvature157_compact_depth1 | 2026-09-13 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.685199714231 | 0.685199714231 |
| market_curvature157_compact_depth1 | 2026-09-13 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.480632149409 | 0.480632149409 |
| market_curvature157_compact_depth1 | 2026-09-13 | premier_league | True | 0 | 80 | 0.0768239771483 | 0 | 0.125 | 0.631144056216 | 0.631881796649 |
| market_curvature157_compact_depth1 | 2026-09-13 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.452831397614 | 0.452831397614 |
| market_curvature157_compact_depth1 | 2026-09-13 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.739502017028 | 0.739502017028 |
| market_curvature157_compact_depth1 | 2026-09-13 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.620011566469 | 0.620011566469 |
| market_curvature157_compact_depth1 | 2026-09-14 | la_liga | True | 0 | 80 | 0.354350325027 | 3 | 0.0909090909091 | 0.485324152419 | 0.496739075405 |
| market_curvature157_compact_depth1 | 2026-09-14 | la_liga | True | 1 | 40 | 0.382268923941 | 2 | 0.1 | 0.674279256919 | 0.68889220994 |
| market_curvature157_compact_depth1 | 2026-09-14 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.676637884525 | 0.676637884525 |
| market_curvature157_compact_depth1 | 2026-09-14 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.455451946413 | 0.455451946413 |
| market_curvature157_compact_depth1 | 2026-09-14 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.750874953037 | 0.750874953037 |
| market_curvature157_compact_depth1 | 2026-09-14 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.61502486193 | 0.61502486193 |
| market_curvature157_compact_depth1 | 2026-09-15 | la_liga | True | 0 | 80 | 0.498410156716 | 6 | 0.0714285714286 | 0.403808749281 | 0.421552512446 |
| market_curvature157_compact_depth1 | 2026-09-15 | la_liga | True | 1 | 80 | 0.505050150273 | 5 | 0.0769230769231 | 0.675203489162 | 0.694824693338 |
| market_curvature157_compact_depth1 | 2026-09-15 | premier_league | True | 0 | 80 | 0.0740292878754 | 0 | 0.125 | 0.611304995544 | 0.611990037477 |
| market_curvature157_compact_depth1 | 2026-09-15 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.464290173309 | 0.464290173309 |
| market_curvature157_compact_depth1 | 2026-09-15 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.74375871928 | 0.74375871928 |
| market_curvature157_compact_depth1 | 2026-09-15 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.660568619224 | 0.660568619224 |
| market_curvature157_compact_depth1 | 2026-09-16 | la_liga | True | 0 | 80 | 0.618884788782 | 9 | 0.0588235294118 | 0.489372114333 | 0.511902607379 |
| market_curvature157_compact_depth1 | 2026-09-16 | la_liga | True | 1 | 80 | 0.603408966478 | 6 | 0.0714285714286 | 0.654631811251 | 0.680639124167 |
| market_curvature157_compact_depth1 | 2026-09-17 | la_liga | True | 0 | 80 | 0.26457258646 | 11 | 0.0526315789474 | 0.55016434945 | 0.553848489108 |
| market_curvature157_compact_depth1 | 2026-09-17 | la_liga | True | 1 | 40 | 0.440636136697 | 7 | 0.0666666666667 | 0.657794808147 | 0.670738821812 |
| market_curvature157_compact_depth1 | 2026-09-18 | la_liga | True | 0 | 80 | 0.165319857397 | 14 | 0.0454545454545 | 0.534936360693 | 0.536178663205 |
| market_curvature157_compact_depth1 | 2026-09-18 | la_liga | True | 1 | 40 | 0.534322042368 | 10 | 0.0555555555556 | 0.651853655865 | 0.667714769473 |
| market_curvature157_compact_depth1 | 2026-09-19 | bundesliga | True | 0 | 80 | 0.196113447208 | 0 | 0.125 | 0.572022477944 | 0.576830038466 |
| market_curvature157_compact_depth1 | 2026-09-19 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.63488202501 | 0.63488202501 |
| market_curvature157_compact_depth1 | 2026-09-19 | la_liga | True | 0 | 80 | 0.430014005643 | 18 | 0.0384615384615 | 0.567999635986 | 0.575111637718 |
| market_curvature157_compact_depth1 | 2026-09-19 | la_liga | True | 1 | 40 | 0.442535111191 | 12 | 0.05 | 0.600361505699 | 0.61015337193 |
| market_curvature157_compact_depth1 | 2026-09-19 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.675061312197 | 0.675061312197 |
| market_curvature157_compact_depth1 | 2026-09-19 | ligue_1 | True | 1 | 10 | 0.00491926120359 | 0 | 0.125 | 0.465433119395 | 0.465436144286 |
| market_curvature157_compact_depth1 | 2026-09-19 | premier_league | True | 0 | 80 | 0.119464748657 | 0 | 0.125 | 0.608552577499 | 0.61033655577 |
| market_curvature157_compact_depth1 | 2026-09-19 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.466112052176 | 0.466112052176 |
| market_curvature157_compact_depth1 | 2026-09-19 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.753143486127 | 0.753143486127 |
| market_curvature157_compact_depth1 | 2026-09-19 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.618065071758 | 0.618065071758 |
| market_curvature157_compact_depth1 | 2026-09-20 | bundesliga | True | 0 | 80 | 0.118590080762 | 0 | 0.125 | 0.555962145259 | 0.557720096166 |
| market_curvature157_compact_depth1 | 2026-09-20 | bundesliga | True | 1 | 80 | 0.00797628567759 | 0 | 0.125 | 0.661261897706 | 0.661269850348 |
| market_curvature157_compact_depth1 | 2026-09-20 | la_liga | True | 0 | 80 | 0.382347206523 | 20 | 0.0357142857143 | 0.58423835042 | 0.589459399932 |
| market_curvature157_compact_depth1 | 2026-09-20 | la_liga | True | 1 | 40 | 0.425685862351 | 13 | 0.047619047619 | 0.596764712586 | 0.605393686558 |
| market_curvature157_compact_depth1 | 2026-09-20 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.684601016264 | 0.684601016264 |
| market_curvature157_compact_depth1 | 2026-09-20 | ligue_1 | True | 1 | 80 | 0.0213478581252 | 0 | 0.125 | 0.475970336102 | 0.476027302483 |
| market_curvature157_compact_depth1 | 2026-09-20 | premier_league | True | 0 | 80 | 0.0575304045267 | 0 | 0.125 | 0.619397333018 | 0.619811051449 |
| market_curvature157_compact_depth1 | 2026-09-20 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.466112052176 | 0.466112052176 |
| market_curvature157_compact_depth1 | 2026-09-20 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.691412388682 | 0.691412388682 |
| market_curvature157_compact_depth1 | 2026-09-20 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.586809642028 | 0.586809642028 |
| market_curvature157_compact_depth1 | 2026-09-21 | bundesliga | True | 0 | 80 | 0.0963069330207 | 0 | 0.125 | 0.537849809162 | 0.539009187331 |
| market_curvature157_compact_depth1 | 2026-09-21 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.623006901668 | 0.623006901668 |
| market_curvature157_compact_depth1 | 2026-09-21 | la_liga | True | 0 | 80 | 0.444943537448 | 21 | 0.0344827586207 | 0.563809028158 | 0.570635743727 |
| market_curvature157_compact_depth1 | 2026-09-21 | la_liga | True | 1 | 40 | 0.491805223762 | 14 | 0.0454545454545 | 0.615572939499 | 0.626567138504 |
| market_curvature157_compact_depth1 | 2026-09-21 | ligue_1 | True | 0 | 80 | 0.0102228904467 | 0 | 0.125 | 0.670885342901 | 0.670898406337 |
| market_curvature157_compact_depth1 | 2026-09-21 | ligue_1 | True | 1 | 20 | 0.013435749531 | 0 | 0.125 | 0.551807848609 | 0.551830413529 |
| market_curvature157_compact_depth1 | 2026-09-21 | serie_a | True | 0 | 20 | 0.0505855870576 | 2 | 0.1 | 0.724227277961 | 0.724483168123 |
| market_curvature157_compact_depth1 | 2026-09-21 | serie_a | True | 1 | 20 | 0.0522890402264 | 1 | 0.111111111111 | 0.619272631613 | 0.619576425361 |
| market_curvature157_compact_depth1 | 2026-10-10 | bundesliga | True | 0 | 40 | 0.0640704712821 | 0 | 0.125 | 0.537274222056 | 0.537787350218 |
| market_curvature157_compact_depth1 | 2026-10-10 | bundesliga | True | 1 | 80 | 0.0822664580722 | 0 | 0.125 | 0.595357910802 | 0.596203882067 |
| market_curvature157_compact_depth1 | 2026-10-10 | la_liga | True | 0 | 80 | 0.432646467529 | 24 | 0.03125 | 0.526475396238 | 0.532324863921 |
| market_curvature157_compact_depth1 | 2026-10-10 | la_liga | True | 1 | 40 | 0.431147341189 | 17 | 0.04 | 0.634412108603 | 0.641847629796 |
| market_curvature157_compact_depth1 | 2026-10-10 | ligue_1 | True | 0 | 0 | 0 | 2 | 0.1 | 0.715230259709 | 0.715230259709 |
| market_curvature157_compact_depth1 | 2026-10-10 | ligue_1 | True | 1 | 0 | 0 | 1 | 0.111111111111 | 0.565265005605 | 0.565265005605 |
| market_curvature157_compact_depth1 | 2026-10-10 | premier_league | True | 0 | 80 | 0.0617992953244 | 0 | 0.125 | 0.631139466462 | 0.631616860575 |
| market_curvature157_compact_depth1 | 2026-10-10 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.54990317852 | 0.54990317852 |
| market_curvature157_compact_depth1 | 2026-10-10 | serie_a | True | 0 | 10 | 0.0514939991077 | 5 | 0.0769230769231 | 0.690334345436 | 0.690538317124 |
| market_curvature157_compact_depth1 | 2026-10-10 | serie_a | True | 1 | 40 | 0.131313275062 | 3 | 0.0909090909091 | 0.725153206372 | 0.726720767846 |
| market_curvature157_compact_depth1 | 2026-10-11 | bundesliga | True | 0 | 40 | 0.0597729864274 | 0 | 0.125 | 0.536940954439 | 0.537387555677 |
| market_curvature157_compact_depth1 | 2026-10-11 | bundesliga | True | 1 | 80 | 0.136877599359 | 0 | 0.125 | 0.624466200934 | 0.626808135584 |
| market_curvature157_compact_depth1 | 2026-10-11 | la_liga | True | 0 | 80 | 0.373402833062 | 27 | 0.0285714285714 | 0.505126477597 | 0.509110182618 |
| market_curvature157_compact_depth1 | 2026-10-11 | la_liga | True | 1 | 40 | 0.485471043046 | 20 | 0.0357142857143 | 0.580702500678 | 0.589119719737 |
| market_curvature157_compact_depth1 | 2026-10-11 | ligue_1 | True | 0 | 40 | 0.00936853092109 | 8 | 0.0625 | 0.797308538771 | 0.797314024356 |
| market_curvature157_compact_depth1 | 2026-10-11 | ligue_1 | True | 1 | 80 | 0.0228219104701 | 3 | 0.0909090909091 | 0.547209060434 | 0.547256409489 |
| market_curvature157_compact_depth1 | 2026-10-11 | premier_league | True | 0 | 40 | 0.217598365359 | 5 | 0.0769230769231 | 0.826050273725 | 0.829692508233 |
| market_curvature157_compact_depth1 | 2026-10-11 | premier_league | True | 1 | 20 | 0.0615880964197 | 2 | 0.1 | 0.67804452801 | 0.678423837372 |
| market_curvature157_compact_depth1 | 2026-10-11 | serie_a | True | 0 | 10 | 0.0800528428084 | 7 | 0.0666666666667 | 0.642115237415 | 0.642542467924 |
| market_curvature157_compact_depth1 | 2026-10-11 | serie_a | True | 1 | 40 | 0.117021331693 | 5 | 0.0769230769231 | 0.778238875147 | 0.779292259153 |
| market_curvature157_compact_depth1 | 2026-10-12 | la_liga | True | 0 | 80 | 0.361781527847 | 29 | 0.027027027027 | 0.490017593016 | 0.493555049067 |
| market_curvature157_compact_depth1 | 2026-10-12 | la_liga | True | 1 | 40 | 0.363244798927 | 22 | 0.0333333333333 | 0.574571320599 | 0.578969546731 |
| market_curvature157_compact_depth1 | 2026-10-12 | ligue_1 | True | 0 | 40 | 0.0159740494768 | 9 | 0.0588235294118 | 0.776804516891 | 0.776819526906 |
| market_curvature157_compact_depth1 | 2026-10-12 | ligue_1 | True | 1 | 0 | 0 | 4 | 0.0833333333333 | 0.497571409612 | 0.497571409612 |
| market_curvature157_compact_depth1 | 2026-10-12 | serie_a | True | 0 | 10 | 0.125134798043 | 10 | 0.0555555555556 | 0.545846225754 | 0.546716154515 |
| market_curvature157_compact_depth1 | 2026-10-12 | serie_a | True | 1 | 40 | 0.0875362062816 | 8 | 0.0625 | 0.626573911674 | 0.627052823387 |
| market_curvature157_compact_depth1 | 2026-10-13 | la_liga | True | 0 | 80 | 0.390142436739 | 32 | 0.025 | 0.534579454556 | 0.538384732579 |
| market_curvature157_compact_depth1 | 2026-10-13 | la_liga | True | 1 | 40 | 0.293219841826 | 23 | 0.0322580645161 | 0.614767065842 | 0.617540545701 |
| market_curvature157_compact_depth1 | 2026-10-13 | premier_league | True | 0 | 10 | 0.085096466843 | 9 | 0.0588235294118 | 0.777697803047 | 0.778123768263 |
| market_curvature157_compact_depth1 | 2026-10-13 | premier_league | True | 1 | 40 | 0.119419113533 | 5 | 0.0769230769231 | 0.605249842201 | 0.606346836407 |
| market_curvature157_compact_depth1 | 2026-10-13 | serie_a | True | 0 | 10 | 0.116348784832 | 13 | 0.047619047619 | 0.538812270317 | 0.539456891256 |
| market_curvature157_compact_depth1 | 2026-10-13 | serie_a | True | 1 | 40 | 0.238098137017 | 10 | 0.0555555555556 | 0.647679956782 | 0.650829441385 |
| market_curvature157_compact_depth1 | 2026-10-17 | bundesliga | True | 0 | 40 | 0.0837325477841 | 0 | 0.125 | 0.568195359868 | 0.569071752313 |
| market_curvature157_compact_depth1 | 2026-10-17 | bundesliga | True | 1 | 80 | 0.111536907878 | 0 | 0.125 | 0.612034827223 | 0.61358988745 |
| market_curvature157_compact_depth1 | 2026-10-17 | la_liga | True | 0 | 80 | 0.37760871841 | 36 | 0.0227272727273 | 0.512002638753 | 0.51524328294 |
| market_curvature157_compact_depth1 | 2026-10-17 | la_liga | True | 1 | 40 | 0.419025248238 | 27 | 0.0285714285714 | 0.588979778977 | 0.593996412081 |
| market_curvature157_compact_depth1 | 2026-10-17 | ligue_1 | True | 0 | 40 | 0.017355842569 | 11 | 0.0526315789474 | 0.719346416639 | 0.719362270601 |
| market_curvature157_compact_depth1 | 2026-10-17 | ligue_1 | True | 1 | 80 | 0.152580086246 | 6 | 0.0714285714286 | 0.483535089051 | 0.485197994959 |
| market_curvature157_compact_depth1 | 2026-10-17 | premier_league | True | 0 | 10 | 0.0586630116448 | 10 | 0.0555555555556 | 0.759588389083 | 0.759779575135 |
| market_curvature157_compact_depth1 | 2026-10-17 | premier_league | True | 1 | 20 | 0.0576761735194 | 6 | 0.0714285714286 | 0.607791685679 | 0.60802929575 |
| market_curvature157_compact_depth1 | 2026-10-17 | serie_a | True | 0 | 10 | 0.124128562763 | 18 | 0.0384615384615 | 0.568812912443 | 0.569405523985 |
| market_curvature157_compact_depth1 | 2026-10-17 | serie_a | True | 1 | 40 | 0.494080325366 | 13 | 0.047619047619 | 0.666866077925 | 0.678490619254 |
| market_curvature157_compact_depth1 | 2026-10-18 | bundesliga | True | 0 | 10 | 0.0522226608695 | 5 | 0.0769230769231 | 0.530702271236 | 0.530912056337 |
| market_curvature157_compact_depth1 | 2026-10-18 | bundesliga | True | 1 | 80 | 0.129211377197 | 4 | 0.0833333333333 | 0.555217036644 | 0.556608334977 |
| market_curvature157_compact_depth1 | 2026-10-18 | la_liga | True | 0 | 80 | 0.481362920095 | 39 | 0.0212765957447 | 0.517860973725 | 0.522790979275 |
| market_curvature157_compact_depth1 | 2026-10-18 | la_liga | True | 1 | 40 | 0.242111678874 | 29 | 0.027027027027 | 0.586409575218 | 0.587993847246 |
| market_curvature157_compact_depth1 | 2026-10-18 | ligue_1 | True | 0 | 0 | 0 | 17 | 0.04 | 0.623742112042 | 0.623742112042 |
| market_curvature157_compact_depth1 | 2026-10-18 | ligue_1 | True | 1 | 80 | 0.557892001269 | 12 | 0.05 | 0.505633211775 | 0.521195386029 |
| market_curvature157_compact_depth1 | 2026-10-18 | premier_league | True | 0 | 10 | 0.0288973961022 | 15 | 0.0434782608696 | 0.662974389288 | 0.663010696223 |
| market_curvature157_compact_depth1 | 2026-10-18 | premier_league | True | 1 | 20 | 0.0139502324103 | 11 | 0.0526315789474 | 0.664814595379 | 0.664824837957 |
| market_curvature157_compact_depth1 | 2026-10-18 | serie_a | True | 0 | 10 | 0.130707032654 | 20 | 0.0357142857143 | 0.54399102539 | 0.544601179975 |
| market_curvature157_compact_depth1 | 2026-10-18 | serie_a | True | 1 | 40 | 0.454517048381 | 15 | 0.0434782608696 | 0.623740177529 | 0.632722166541 |
| market_curvature157_compact_depth1 | 2026-10-19 | la_liga | True | 0 | 80 | 0.400326644112 | 40 | 0.0208333333333 | 0.512343788638 | 0.515682568262 |
| market_curvature157_compact_depth1 | 2026-10-19 | la_liga | True | 1 | 40 | 0.221035228562 | 30 | 0.0263157894737 | 0.579219667987 | 0.580505367257 |
| market_curvature157_compact_depth1 | 2026-10-19 | ligue_1 | True | 0 | 0 | 0 | 18 | 0.0384615384615 | 0.614475310987 | 0.614475310987 |
| market_curvature157_compact_depth1 | 2026-10-19 | ligue_1 | True | 1 | 80 | 0.355867302604 | 13 | 0.047619047619 | 0.500002017127 | 0.50603256651 |
| market_curvature157_compact_depth1 | 2026-10-19 | serie_a | True | 0 | 10 | 0.183241012383 | 21 | 0.0344827586207 | 0.512488535022 | 0.513646371871 |
| market_curvature157_compact_depth1 | 2026-10-19 | serie_a | True | 1 | 40 | 0.503475447541 | 16 | 0.0416666666667 | 0.631908185552 | 0.642470165814 |
| market_curvature157_compact_depth1 | 2026-10-20 | la_liga | True | 0 | 80 | 0.269421008331 | 42 | 0.02 | 0.523063889332 | 0.524515642927 |
| market_curvature157_compact_depth1 | 2026-10-20 | la_liga | True | 1 | 80 | 0.0859535574668 | 31 | 0.025641025641 | 0.502190919738 | 0.502380355995 |
| market_curvature157_compact_depth1 | 2026-10-20 | premier_league | True | 0 | 10 | 0.150494444572 | 20 | 0.0357142857143 | 0.678252165604 | 0.679061043385 |
| market_curvature157_compact_depth1 | 2026-10-20 | premier_league | True | 1 | 20 | 0.130796218654 | 14 | 0.0454545454545 | 0.684091455577 | 0.684869076068 |
| market_curvature157_compact_depth1 | 2026-10-20 | serie_a | True | 0 | 80 | 0.195584689312 | 26 | 0.0294117647059 | 0.491442814118 | 0.492567913256 |
| market_curvature157_compact_depth1 | 2026-10-20 | serie_a | True | 1 | 40 | 0.55546482613 | 20 | 0.0357142857143 | 0.56393430761 | 0.574953635219 |
| market_curvature157_compact_depth1 | 2026-10-22 | la_liga | True | 0 | 80 | 0.0454928919404 | 41 | 0.0204081632653 | 0.561394238239 | 0.561436475039 |
| market_curvature157_compact_depth1 | 2026-10-22 | la_liga | True | 1 | 0 | 0 | 29 | 0.027027027027 | 0.466117401752 | 0.466117401752 |
| market_curvature157_compact_depth1 | 2026-10-24 | bundesliga | True | 0 | 10 | 0.0385702667794 | 8 | 0.0625 | 0.540855683252 | 0.540948662344 |
| market_curvature157_compact_depth1 | 2026-10-24 | bundesliga | True | 1 | 80 | 0.187423986026 | 6 | 0.0714285714286 | 0.555153150703 | 0.557662275741 |
| market_curvature157_compact_depth1 | 2026-10-24 | la_liga | True | 0 | 80 | 0.0704827823387 | 39 | 0.0212765957447 | 0.547807974986 | 0.547913673339 |
| market_curvature157_compact_depth1 | 2026-10-24 | la_liga | True | 1 | 0 | 0 | 28 | 0.0277777777778 | 0.464467752673 | 0.464467752673 |
| market_curvature157_compact_depth1 | 2026-10-24 | ligue_1 | True | 0 | 0 | 0 | 20 | 0.0357142857143 | 0.564648667019 | 0.564648667019 |
| market_curvature157_compact_depth1 | 2026-10-24 | ligue_1 | True | 1 | 80 | 0.575991046387 | 15 | 0.0434782608696 | 0.473399086161 | 0.487823681183 |
| market_curvature157_compact_depth1 | 2026-10-24 | premier_league | True | 0 | 10 | 0.147907620393 | 25 | 0.030303030303 | 0.651771543398 | 0.652434472616 |
| market_curvature157_compact_depth1 | 2026-10-24 | premier_league | True | 1 | 20 | 0.0918610521563 | 18 | 0.0384615384615 | 0.640871595394 | 0.641196151275 |
| market_curvature157_compact_depth1 | 2026-10-24 | serie_a | True | 0 | 10 | 0.0755536440015 | 28 | 0.0277777777778 | 0.550186826425 | 0.550345391789 |
| market_curvature157_compact_depth1 | 2026-10-24 | serie_a | True | 1 | 40 | 0.575213786425 | 20 | 0.0357142857143 | 0.560061364444 | 0.571878182305 |
| market_curvature157_compact_depth1 | 2026-10-25 | bundesliga | True | 0 | 10 | 0.0247764889604 | 9 | 0.0588235294118 | 0.518471129482 | 0.518507239741 |
| market_curvature157_compact_depth1 | 2026-10-25 | bundesliga | True | 1 | 80 | 0.0907786887331 | 7 | 0.0666666666667 | 0.599397707737 | 0.599947092425 |
| market_curvature157_compact_depth1 | 2026-10-25 | la_liga | True | 0 | 80 | 0.546032517097 | 40 | 0.0208333333333 | 0.560991910593 | 0.567203400379 |
| market_curvature157_compact_depth1 | 2026-10-25 | la_liga | True | 1 | 80 | 0.0265822319155 | 28 | 0.0277777777778 | 0.457668789526 | 0.457688417722 |
| market_curvature157_compact_depth1 | 2026-10-25 | ligue_1 | True | 0 | 0 | 0 | 26 | 0.0294117647059 | 0.536590515656 | 0.536590515656 |
| market_curvature157_compact_depth1 | 2026-10-25 | ligue_1 | True | 1 | 80 | 0.744694046415 | 20 | 0.0357142857143 | 0.444953092229 | 0.464759135899 |
| market_curvature157_compact_depth1 | 2026-10-25 | premier_league | True | 0 | 0 | 0 | 29 | 0.027027027027 | 0.667949620626 | 0.667949620626 |
| market_curvature157_compact_depth1 | 2026-10-25 | premier_league | True | 1 | 0 | 0 | 20 | 0.0357142857143 | 0.639644626423 | 0.639644626423 |
| market_curvature157_compact_depth1 | 2026-10-25 | serie_a | True | 0 | 10 | 0.116535466626 | 30 | 0.0263157894737 | 0.533962299449 | 0.534319681422 |
| market_curvature157_compact_depth1 | 2026-10-25 | serie_a | True | 1 | 40 | 0.536088043717 | 22 | 0.0333333333333 | 0.557999358322 | 0.567579038009 |
| market_curvature157_compact_depth1 | 2026-10-26 | bundesliga | True | 0 | 5 | 0.0243096904346 | 15 | 0.0434782608696 | 0.607705641368 | 0.607731335326 |
| market_curvature157_compact_depth1 | 2026-10-26 | bundesliga | True | 1 | 0 | 0 | 11 | 0.0526315789474 | 0.663815017246 | 0.663815017246 |
| market_curvature157_compact_depth1 | 2026-10-26 | la_liga | True | 0 | 80 | 0.669603355463 | 41 | 0.0204081632653 | 0.562817849707 | 0.571968230394 |
| market_curvature157_compact_depth1 | 2026-10-26 | la_liga | True | 1 | 80 | 0.161309422829 | 28 | 0.0277777777778 | 0.426794753261 | 0.427517551314 |
| market_curvature157_compact_depth1 | 2026-10-26 | ligue_1 | True | 0 | 0 | 0 | 27 | 0.0285714285714 | 0.520428598618 | 0.520428598618 |
| market_curvature157_compact_depth1 | 2026-10-26 | ligue_1 | True | 1 | 80 | 0.595918553369 | 21 | 0.0344827586207 | 0.460144425878 | 0.472389905956 |
| market_curvature157_compact_depth1 | 2026-10-26 | premier_league | True | 0 | 0 | 0 | 30 | 0.0263157894737 | 0.658663375013 | 0.658663375013 |
| market_curvature157_compact_depth1 | 2026-10-26 | premier_league | True | 1 | 0 | 0 | 21 | 0.0344827586207 | 0.658418476438 | 0.658418476438 |
| market_curvature157_compact_depth1 | 2026-10-26 | serie_a | True | 0 | 10 | 0.147140694452 | 32 | 0.025 | 0.5212552288 | 0.521796488399 |
| market_curvature157_compact_depth1 | 2026-10-26 | serie_a | True | 1 | 40 | 0.448415138848 | 24 | 0.03125 | 0.596250967877 | 0.60253459715 |
| market_curvature157_compact_depth1 | 2026-10-27 | la_liga | True | 0 | 80 | 0.492611894181 | 39 | 0.0212765957447 | 0.535864933375 | 0.541028049935 |
| market_curvature157_compact_depth1 | 2026-10-27 | la_liga | True | 1 | 80 | 0.239828844364 | 28 | 0.0277777777778 | 0.441371464978 | 0.442969183717 |
| market_curvature157_compact_depth1 | 2026-10-28 | serie_a | True | 0 | 10 | 0.138815645259 | 36 | 0.0227272727273 | 0.494422499759 | 0.494860449381 |
| market_curvature157_compact_depth1 | 2026-10-28 | serie_a | True | 1 | 40 | 0.577857720486 | 28 | 0.0277777777778 | 0.574918624338 | 0.584194167258 |
| market_curvature157_compact_depth1 | 2026-10-29 | serie_a | True | 0 | 10 | 0.159480821194 | 38 | 0.0217391304348 | 0.485263042231 | 0.485815958151 |
| market_curvature157_compact_depth1 | 2026-10-29 | serie_a | True | 1 | 40 | 0.452585779456 | 30 | 0.0263157894737 | 0.60304082862 | 0.608431194088 |
| market_curvature157_compact_depth1 | 2026-10-30 | serie_a | True | 0 | 10 | 0.099327768878 | 40 | 0.0208333333333 | 0.487181923406 | 0.487387465191 |
| market_curvature157_compact_depth1 | 2026-10-30 | serie_a | True | 1 | 40 | 0.494903564449 | 32 | 0.025 | 0.597720790574 | 0.603844029026 |
| market_curvature157_compact_depth2 | 2026-09-04 | la_liga | True | 0 | 80 | 0.359481005379 | 0 | 0.125 | 0.462750302904 | 0.478903627057 |
| market_curvature157_compact_depth2 | 2026-09-04 | la_liga | True | 1 | 20 | 0.102755063059 | 0 | 0.125 | 0.603098866676 | 0.604418692049 |
| market_curvature157_compact_depth2 | 2026-09-05 | la_liga | True | 0 | 80 | 0.426115296816 | 0 | 0.125 | 0.417937414233 | 0.440634195005 |
| market_curvature157_compact_depth2 | 2026-09-05 | la_liga | True | 1 | 20 | 0.00736096930971 | 0 | 0.125 | 0.666809467965 | 0.666816240949 |
| market_curvature157_compact_depth2 | 2026-09-06 | la_liga | True | 0 | 80 | 0.458795289709 | 0 | 0.125 | 0.436154057355 | 0.462465697088 |
| market_curvature157_compact_depth2 | 2026-09-06 | la_liga | True | 1 | 20 | 0.0588336782859 | 0 | 0.125 | 0.592421977059 | 0.592854652272 |
| market_curvature157_compact_depth2 | 2026-09-07 | la_liga | True | 0 | 80 | 0.427992607889 | 0 | 0.125 | 0.437614122824 | 0.460511331875 |
| market_curvature157_compact_depth2 | 2026-09-07 | la_liga | True | 1 | 20 | 0.159022240747 | 0 | 0.125 | 0.545438579539 | 0.548599588671 |
| market_curvature157_compact_depth2 | 2026-09-08 | la_liga | True | 0 | 80 | 0.482744388766 | 0 | 0.125 | 0.418325422524 | 0.447455690635 |
| market_curvature157_compact_depth2 | 2026-09-08 | la_liga | True | 1 | 20 | 0.150921895157 | 0 | 0.125 | 0.558394557622 | 0.561241734927 |
| market_curvature157_compact_depth2 | 2026-09-12 | la_liga | True | 0 | 80 | 0.481761853756 | 0 | 0.125 | 0.41609809271 | 0.445109903176 |
| market_curvature157_compact_depth2 | 2026-09-12 | la_liga | True | 1 | 40 | 0.149003175151 | 0 | 0.125 | 0.5497147756 | 0.552490018876 |
| market_curvature157_compact_depth2 | 2026-09-12 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.686589150168 | 0.686589150168 |
| market_curvature157_compact_depth2 | 2026-09-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.521337667389 | 0.521337667389 |
| market_curvature157_compact_depth2 | 2026-09-12 | premier_league | True | 0 | 80 | 0.010280908311 | 0 | 0.125 | 0.606495334775 | 0.606508546909 |
| market_curvature157_compact_depth2 | 2026-09-12 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.447243940429 | 0.447243940429 |
| market_curvature157_compact_depth2 | 2026-09-12 | serie_a | True | 0 | 10 | 0.0558933971253 | 0 | 0.125 | 0.729409429501 | 0.729799938481 |
| market_curvature157_compact_depth2 | 2026-09-12 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.720788475066 | 0.720788475066 |
| market_curvature157_compact_depth2 | 2026-09-13 | la_liga | True | 0 | 80 | 0.467328390999 | 1 | 0.111111111111 | 0.49318858544 | 0.517454788221 |
| market_curvature157_compact_depth2 | 2026-09-13 | la_liga | True | 1 | 40 | 0.149003175151 | 0 | 0.125 | 0.5497147756 | 0.552490018876 |
| market_curvature157_compact_depth2 | 2026-09-13 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.685199714231 | 0.685199714231 |
| market_curvature157_compact_depth2 | 2026-09-13 | ligue_1 | True | 1 | 10 | 0.000103488887232 | 0 | 0.125 | 0.48063214672 | 0.480632148059 |
| market_curvature157_compact_depth2 | 2026-09-13 | premier_league | True | 0 | 0 | 0 | 0 | 0.125 | 0.632733484226 | 0.632733484226 |
| market_curvature157_compact_depth2 | 2026-09-13 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.452831397614 | 0.452831397614 |
| market_curvature157_compact_depth2 | 2026-09-13 | serie_a | True | 0 | 10 | 0.050092366784 | 0 | 0.125 | 0.738854024492 | 0.739167680144 |
| market_curvature157_compact_depth2 | 2026-09-13 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.620011566469 | 0.620011566469 |
| market_curvature157_compact_depth2 | 2026-09-14 | la_liga | True | 0 | 80 | 0.614801892955 | 3 | 0.0909090909091 | 0.432883501471 | 0.467245443978 |
| market_curvature157_compact_depth2 | 2026-09-14 | la_liga | True | 1 | 40 | 0.345779053598 | 2 | 0.1 | 0.678877571579 | 0.69083388697 |
| market_curvature157_compact_depth2 | 2026-09-14 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.676637884525 | 0.676637884525 |
| market_curvature157_compact_depth2 | 2026-09-14 | ligue_1 | True | 1 | 20 | 0.037147619657 | 0 | 0.125 | 0.455102317551 | 0.455274810756 |
| market_curvature157_compact_depth2 | 2026-09-14 | serie_a | True | 0 | 10 | 0.0566349620031 | 0 | 0.125 | 0.750045779009 | 0.750446718874 |
| market_curvature157_compact_depth2 | 2026-09-14 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.61502486193 | 0.61502486193 |
| market_curvature157_compact_depth2 | 2026-09-15 | la_liga | True | 0 | 80 | 0.74611902498 | 6 | 0.0714285714286 | 0.354703798553 | 0.394467627085 |
| market_curvature157_compact_depth2 | 2026-09-15 | la_liga | True | 1 | 20 | 0.461874207521 | 5 | 0.0769230769231 | 0.686387757302 | 0.702797586808 |
| market_curvature157_compact_depth2 | 2026-09-15 | premier_league | True | 0 | 0 | 0 | 0 | 0.125 | 0.612780906576 | 0.612780906576 |
| market_curvature157_compact_depth2 | 2026-09-15 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.464290173309 | 0.464290173309 |
| market_curvature157_compact_depth2 | 2026-09-15 | serie_a | True | 0 | 10 | 0.0304245671764 | 0 | 0.125 | 0.743519932779 | 0.743635639565 |
| market_curvature157_compact_depth2 | 2026-09-15 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.660568619224 | 0.660568619224 |
| market_curvature157_compact_depth2 | 2026-09-16 | la_liga | True | 0 | 80 | 0.679287939892 | 9 | 0.0588235294118 | 0.477077923802 | 0.504220988818 |
| market_curvature157_compact_depth2 | 2026-09-16 | la_liga | True | 1 | 40 | 0.533862222169 | 6 | 0.0714285714286 | 0.66925660692 | 0.68961438351 |
| market_curvature157_compact_depth2 | 2026-09-17 | la_liga | True | 0 | 80 | 0.278370300513 | 11 | 0.0526315789474 | 0.548579959766 | 0.552658382093 |
| market_curvature157_compact_depth2 | 2026-09-17 | la_liga | True | 1 | 20 | 0.436750388148 | 7 | 0.0666666666667 | 0.659954388752 | 0.672671115522 |
| market_curvature157_compact_depth2 | 2026-09-18 | la_liga | True | 0 | 80 | 0.150678470204 | 14 | 0.0454545454545 | 0.53524598641 | 0.536277986472 |
| market_curvature157_compact_depth2 | 2026-09-18 | la_liga | True | 1 | 40 | 0.408593799246 | 10 | 0.0555555555556 | 0.666748989074 | 0.676023927562 |
| market_curvature157_compact_depth2 | 2026-09-19 | bundesliga | True | 0 | 80 | 0.265969693184 | 0 | 0.125 | 0.560580011209 | 0.56942249592 |
| market_curvature157_compact_depth2 | 2026-09-19 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.63488202501 | 0.63488202501 |
| market_curvature157_compact_depth2 | 2026-09-19 | la_liga | True | 0 | 80 | 0.430100375987 | 18 | 0.0384615384615 | 0.565708636872 | 0.57282349585 |
| market_curvature157_compact_depth2 | 2026-09-19 | la_liga | True | 1 | 40 | 0.331851729275 | 12 | 0.05 | 0.610202509997 | 0.615708788508 |
| market_curvature157_compact_depth2 | 2026-09-19 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.675061312197 | 0.675061312197 |
| market_curvature157_compact_depth2 | 2026-09-19 | ligue_1 | True | 1 | 20 | 0.0801106019108 | 0 | 0.125 | 0.463810640833 | 0.4646128544 |
| market_curvature157_compact_depth2 | 2026-09-19 | premier_league | True | 0 | 0 | 0 | 0 | 0.125 | 0.612399648172 | 0.612399648172 |
| market_curvature157_compact_depth2 | 2026-09-19 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.466112052176 | 0.466112052176 |
| market_curvature157_compact_depth2 | 2026-09-19 | serie_a | True | 0 | 10 | 0.0293247999183 | 0 | 0.125 | 0.752921722019 | 0.753029215005 |
| market_curvature157_compact_depth2 | 2026-09-19 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.618065071758 | 0.618065071758 |
| market_curvature157_compact_depth2 | 2026-09-20 | bundesliga | True | 0 | 80 | 0.135479788329 | 0 | 0.125 | 0.554306100403 | 0.556600447034 |
| market_curvature157_compact_depth2 | 2026-09-20 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.661280245933 | 0.661280245933 |
| market_curvature157_compact_depth2 | 2026-09-20 | la_liga | True | 0 | 80 | 0.265792474594 | 20 | 0.0357142857143 | 0.590157877467 | 0.592680936022 |
| market_curvature157_compact_depth2 | 2026-09-20 | la_liga | True | 1 | 40 | 0.382591721516 | 13 | 0.047619047619 | 0.599915732228 | 0.606886038198 |
| market_curvature157_compact_depth2 | 2026-09-20 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.684601016264 | 0.684601016264 |
| market_curvature157_compact_depth2 | 2026-09-20 | ligue_1 | True | 1 | 20 | 0.104976449177 | 0 | 0.125 | 0.473280236398 | 0.474657743258 |
| market_curvature157_compact_depth2 | 2026-09-20 | premier_league | True | 0 | 0 | 0 | 0 | 0.125 | 0.620267971132 | 0.620267971132 |
| market_curvature157_compact_depth2 | 2026-09-20 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.466112052176 | 0.466112052176 |
| market_curvature157_compact_depth2 | 2026-09-20 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.691412388682 | 0.691412388682 |
| market_curvature157_compact_depth2 | 2026-09-20 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.586809642028 | 0.586809642028 |
| market_curvature157_compact_depth2 | 2026-09-21 | bundesliga | True | 0 | 80 | 0.127033351567 | 0 | 0.125 | 0.535575402603 | 0.537592586654 |
| market_curvature157_compact_depth2 | 2026-09-21 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.623006901668 | 0.623006901668 |
| market_curvature157_compact_depth2 | 2026-09-21 | la_liga | True | 0 | 80 | 0.30210620453 | 21 | 0.0344827586207 | 0.572098576757 | 0.575245754647 |
| market_curvature157_compact_depth2 | 2026-09-21 | la_liga | True | 1 | 20 | 0.446237474214 | 14 | 0.0454545454545 | 0.621580930682 | 0.630632198109 |
| market_curvature157_compact_depth2 | 2026-09-21 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.670915942284 | 0.670915942284 |
| market_curvature157_compact_depth2 | 2026-09-21 | ligue_1 | True | 1 | 20 | 0.109203550173 | 0 | 0.125 | 0.54879537464 | 0.550286051561 |
| market_curvature157_compact_depth2 | 2026-09-21 | serie_a | True | 0 | 10 | 0.0185538133436 | 2 | 0.1 | 0.724688629636 | 0.724723054035 |
| market_curvature157_compact_depth2 | 2026-09-21 | serie_a | True | 1 | 20 | 0.0588857667178 | 1 | 0.111111111111 | 0.619077313975 | 0.619462595477 |
| market_curvature157_compact_depth2 | 2026-10-10 | bundesliga | True | 0 | 40 | 0.0832858694486 | 0 | 0.125 | 0.536416856426 | 0.537283923433 |
| market_curvature157_compact_depth2 | 2026-10-10 | bundesliga | True | 1 | 40 | 0.0510068520087 | 0 | 0.125 | 0.596567191613 | 0.596892403982 |
| market_curvature157_compact_depth2 | 2026-10-10 | la_liga | True | 0 | 80 | 0.301053015997 | 24 | 0.03125 | 0.533181671944 | 0.536013950645 |
| market_curvature157_compact_depth2 | 2026-10-10 | la_liga | True | 1 | 20 | 0.413989482317 | 17 | 0.04 | 0.636888598903 | 0.643744090562 |
| market_curvature157_compact_depth2 | 2026-10-10 | ligue_1 | True | 0 | 0 | 0 | 2 | 0.1 | 0.715230259709 | 0.715230259709 |
| market_curvature157_compact_depth2 | 2026-10-10 | ligue_1 | True | 1 | 20 | 0.122634572393 | 1 | 0.111111111111 | 0.561832834125 | 0.563503860608 |
| market_curvature157_compact_depth2 | 2026-10-10 | premier_league | True | 0 | 0 | 0 | 0 | 0.125 | 0.632153602197 | 0.632153602197 |
| market_curvature157_compact_depth2 | 2026-10-10 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.54990317852 | 0.54990317852 |
| market_curvature157_compact_depth2 | 2026-10-10 | serie_a | True | 0 | 0 | 0 | 5 | 0.0769230769231 | 0.690750868178 | 0.690750868178 |
| market_curvature157_compact_depth2 | 2026-10-10 | serie_a | True | 1 | 20 | 0.254317087194 | 3 | 0.0909090909091 | 0.71586709754 | 0.721746841252 |
| market_curvature157_compact_depth2 | 2026-10-11 | bundesliga | True | 0 | 40 | 0.0860974945457 | 0 | 0.125 | 0.535807873252 | 0.536734470573 |
| market_curvature157_compact_depth2 | 2026-10-11 | bundesliga | True | 1 | 80 | 0.113971944869 | 0 | 0.125 | 0.6258054854 | 0.627429185927 |
| market_curvature157_compact_depth2 | 2026-10-11 | la_liga | True | 0 | 80 | 0.254649254331 | 27 | 0.0285714285714 | 0.509963171995 | 0.511815921787 |
| market_curvature157_compact_depth2 | 2026-10-11 | la_liga | True | 1 | 40 | 0.539011211705 | 20 | 0.0357142857143 | 0.57511041144 | 0.585486593095 |
| market_curvature157_compact_depth2 | 2026-10-11 | ligue_1 | True | 0 | 0 | 0 | 8 | 0.0625 | 0.797321170198 | 0.797321170198 |
| market_curvature157_compact_depth2 | 2026-10-11 | ligue_1 | True | 1 | 20 | 0.196052879044 | 3 | 0.0909090909091 | 0.540148662828 | 0.543642911135 |
| market_curvature157_compact_depth2 | 2026-10-11 | premier_league | True | 0 | 20 | 0.135594659946 | 5 | 0.0769230769231 | 0.83098003229 | 0.832394333199 |
| market_curvature157_compact_depth2 | 2026-10-11 | premier_league | True | 1 | 20 | 0.0260101681429 | 2 | 0.1 | 0.678671005557 | 0.678738658442 |
| market_curvature157_compact_depth2 | 2026-10-11 | serie_a | True | 0 | 5 | 0.0221697292713 | 7 | 0.0666666666667 | 0.642921873772 | 0.642954640232 |
| market_curvature157_compact_depth2 | 2026-10-11 | serie_a | True | 1 | 20 | 0.365919215424 | 5 | 0.0769230769231 | 0.758226385648 | 0.768526145049 |
| market_curvature157_compact_depth2 | 2026-10-12 | la_liga | True | 0 | 80 | 0.24712277677 | 29 | 0.027027027027 | 0.494300717526 | 0.495951249061 |
| market_curvature157_compact_depth2 | 2026-10-12 | la_liga | True | 1 | 80 | 0.427295690233 | 22 | 0.0333333333333 | 0.568910123922 | 0.574996177485 |
| market_curvature157_compact_depth2 | 2026-10-12 | ligue_1 | True | 0 | 0 | 0 | 9 | 0.0588235294118 | 0.776839211642 | 0.776839211642 |
| market_curvature157_compact_depth2 | 2026-10-12 | ligue_1 | True | 1 | 20 | 0.161792960556 | 4 | 0.0833333333333 | 0.493098675921 | 0.495280089428 |
| market_curvature157_compact_depth2 | 2026-10-12 | serie_a | True | 0 | 5 | 0.0294085687413 | 10 | 0.0555555555556 | 0.547522151739 | 0.547570199734 |
| market_curvature157_compact_depth2 | 2026-10-12 | serie_a | True | 1 | 20 | 0.374041291139 | 8 | 0.0625 | 0.608751313354 | 0.617495493822 |
| market_curvature157_compact_depth2 | 2026-10-13 | la_liga | True | 0 | 80 | 0.252877200417 | 32 | 0.025 | 0.539650927267 | 0.541249599229 |
| market_curvature157_compact_depth2 | 2026-10-13 | la_liga | True | 1 | 80 | 0.419326835278 | 23 | 0.0322580645161 | 0.606105072354 | 0.61177716896 |
| market_curvature157_compact_depth2 | 2026-10-13 | premier_league | True | 0 | 0 | 0 | 9 | 0.0588235294118 | 0.778576458725 | 0.778576458725 |
| market_curvature157_compact_depth2 | 2026-10-13 | premier_league | True | 1 | 20 | 0.0381009481604 | 5 | 0.0769230769231 | 0.607289930436 | 0.607401598301 |
| market_curvature157_compact_depth2 | 2026-10-13 | serie_a | True | 0 | 5 | 0.0270610051111 | 13 | 0.047619047619 | 0.540056352909 | 0.540091224242 |
| market_curvature157_compact_depth2 | 2026-10-13 | serie_a | True | 1 | 20 | 0.537745255851 | 10 | 0.0555555555556 | 0.61924601764 | 0.635311015428 |
| market_curvature157_compact_depth2 | 2026-10-17 | bundesliga | True | 0 | 40 | 0.077984064781 | 0 | 0.125 | 0.568360945273 | 0.569121134568 |
| market_curvature157_compact_depth2 | 2026-10-17 | bundesliga | True | 1 | 80 | 0.0966266643906 | 0 | 0.125 | 0.612756256413 | 0.613923345447 |
| market_curvature157_compact_depth2 | 2026-10-17 | la_liga | True | 0 | 80 | 0.166108646609 | 36 | 0.0227272727273 | 0.518728825633 | 0.519355918416 |
| market_curvature157_compact_depth2 | 2026-10-17 | la_liga | True | 1 | 80 | 0.617604167669 | 27 | 0.0285714285714 | 0.571637004576 | 0.582535144802 |
| market_curvature157_compact_depth2 | 2026-10-17 | ligue_1 | True | 0 | 0 | 0 | 11 | 0.0526315789474 | 0.719382717374 | 0.719382717374 |
| market_curvature157_compact_depth2 | 2026-10-17 | ligue_1 | True | 1 | 20 | 0.293912935618 | 6 | 0.0714285714286 | 0.474253107726 | 0.480423451564 |
| market_curvature157_compact_depth2 | 2026-10-17 | premier_league | True | 0 | 0 | 0 | 10 | 0.0555555555556 | 0.759983287854 | 0.759983287854 |
| market_curvature157_compact_depth2 | 2026-10-17 | premier_league | True | 1 | 20 | 0.0108352513543 | 6 | 0.0714285714286 | 0.608258966849 | 0.608267352754 |
| market_curvature157_compact_depth2 | 2026-10-17 | serie_a | True | 0 | 5 | 0.039230218579 | 18 | 0.0384615384615 | 0.5699050349 | 0.569964227594 |
| market_curvature157_compact_depth2 | 2026-10-17 | serie_a | True | 1 | 40 | 0.749486259084 | 13 | 0.047619047619 | 0.624616426419 | 0.651365457493 |
| market_curvature157_compact_depth2 | 2026-10-18 | bundesliga | True | 0 | 0 | 0 | 5 | 0.0769230769231 | 0.531128906164 | 0.531128906164 |
| market_curvature157_compact_depth2 | 2026-10-18 | bundesliga | True | 1 | 80 | 0.177354497623 | 4 | 0.0833333333333 | 0.551849918463 | 0.554471136615 |
| market_curvature157_compact_depth2 | 2026-10-18 | la_liga | True | 0 | 80 | 0.334733704889 | 39 | 0.0212765957447 | 0.52343607562 | 0.525820046965 |
| market_curvature157_compact_depth2 | 2026-10-18 | la_liga | True | 1 | 80 | 0.338629166227 | 29 | 0.027027027027 | 0.581330055785 | 0.584429237196 |
| market_curvature157_compact_depth2 | 2026-10-18 | ligue_1 | True | 0 | 0 | 0 | 17 | 0.04 | 0.623742112042 | 0.623742112042 |
| market_curvature157_compact_depth2 | 2026-10-18 | ligue_1 | True | 1 | 20 | 0.44709945367 | 12 | 0.05 | 0.519156118941 | 0.529151015015 |
| market_curvature157_compact_depth2 | 2026-10-18 | premier_league | True | 0 | 0 | 0 | 15 | 0.0434782608696 | 0.66304953404 | 0.66304953404 |
| market_curvature157_compact_depth2 | 2026-10-18 | premier_league | True | 1 | 0 | 0 | 11 | 0.0526315789474 | 0.664835622753 | 0.664835622753 |
| market_curvature157_compact_depth2 | 2026-10-18 | serie_a | True | 0 | 5 | 0.0362212910144 | 20 | 0.0357142857143 | 0.545143935931 | 0.545190792428 |
| market_curvature157_compact_depth2 | 2026-10-18 | serie_a | True | 1 | 40 | 0.645610684876 | 15 | 0.0434782608696 | 0.596786219786 | 0.614908530935 |
| market_curvature157_compact_depth2 | 2026-10-19 | la_liga | True | 0 | 80 | 0.240835469112 | 40 | 0.0208333333333 | 0.517929161185 | 0.519137530418 |
| market_curvature157_compact_depth2 | 2026-10-19 | la_liga | True | 1 | 80 | 0.249678952666 | 30 | 0.0263157894737 | 0.577640660521 | 0.579281175769 |
| market_curvature157_compact_depth2 | 2026-10-19 | ligue_1 | True | 0 | 0 | 0 | 18 | 0.0384615384615 | 0.614475310987 | 0.614475310987 |
| market_curvature157_compact_depth2 | 2026-10-19 | ligue_1 | True | 1 | 20 | 0.312943852715 | 13 | 0.047619047619 | 0.504013623015 | 0.508677139918 |
| market_curvature157_compact_depth2 | 2026-10-19 | serie_a | True | 0 | 5 | 0.0715443741845 | 21 | 0.0344827586207 | 0.51449685139 | 0.514673354751 |
| market_curvature157_compact_depth2 | 2026-10-19 | serie_a | True | 1 | 40 | 0.700414028218 | 16 | 0.0416666666667 | 0.602523883844 | 0.622964709299 |
| market_curvature157_compact_depth2 | 2026-10-20 | la_liga | True | 0 | 5 | 0.205553067322 | 42 | 0.02 | 0.525622185278 | 0.526467226548 |
| market_curvature157_compact_depth2 | 2026-10-20 | la_liga | True | 1 | 80 | 0.228095711018 | 31 | 0.025641025641 | 0.498763202346 | 0.500097244741 |
| market_curvature157_compact_depth2 | 2026-10-20 | premier_league | True | 0 | 0 | 0 | 20 | 0.0357142857143 | 0.679943143521 | 0.679943143521 |
| market_curvature157_compact_depth2 | 2026-10-20 | premier_league | True | 1 | 0 | 0 | 14 | 0.0454545454545 | 0.685697418538 | 0.685697418538 |
| market_curvature157_compact_depth2 | 2026-10-20 | serie_a | True | 0 | 10 | 0.102149617116 | 26 | 0.0294117647059 | 0.493377278221 | 0.493684176582 |
| market_curvature157_compact_depth2 | 2026-10-20 | serie_a | True | 1 | 40 | 0.745841124043 | 20 | 0.0357142857143 | 0.536494697763 | 0.556361804274 |
| market_curvature157_compact_depth2 | 2026-10-22 | la_liga | True | 0 | 5 | 0.137114404866 | 41 | 0.0204081632653 | 0.560684351002 | 0.561068031819 |
| market_curvature157_compact_depth2 | 2026-10-22 | la_liga | True | 1 | 80 | 0.145306644468 | 29 | 0.027027027027 | 0.464432704473 | 0.465003353687 |
| market_curvature157_compact_depth2 | 2026-10-24 | bundesliga | True | 0 | 0 | 0 | 8 | 0.0625 | 0.541044531342 | 0.541044531342 |
| market_curvature157_compact_depth2 | 2026-10-24 | bundesliga | True | 1 | 80 | 0.144287411273 | 6 | 0.0714285714286 | 0.557483529427 | 0.558970590645 |
| market_curvature157_compact_depth2 | 2026-10-24 | la_liga | True | 0 | 80 | 0.15518866599 | 39 | 0.0212765957447 | 0.546023896913 | 0.546536312276 |
| market_curvature157_compact_depth2 | 2026-10-24 | la_liga | True | 1 | 80 | 0.0308793431199 | 28 | 0.0277777777778 | 0.464391526478 | 0.464418013529 |
| market_curvature157_compact_depth2 | 2026-10-24 | ligue_1 | True | 0 | 0 | 0 | 20 | 0.0357142857143 | 0.564648667019 | 0.564648667019 |
| market_curvature157_compact_depth2 | 2026-10-24 | ligue_1 | True | 1 | 40 | 0.357623520517 | 15 | 0.0434782608696 | 0.494723221542 | 0.500283855561 |
| market_curvature157_compact_depth2 | 2026-10-24 | premier_league | True | 0 | 10 | 0.0499024299 | 25 | 0.030303030303 | 0.653001848007 | 0.653077310205 |
| market_curvature157_compact_depth2 | 2026-10-24 | premier_league | True | 1 | 0 | 0 | 18 | 0.0384615384615 | 0.641550967673 | 0.641550967673 |
| market_curvature157_compact_depth2 | 2026-10-24 | serie_a | True | 0 | 5 | 0.0104521709426 | 28 | 0.0277777777778 | 0.550507703395 | 0.550510738059 |
| market_curvature157_compact_depth2 | 2026-10-24 | serie_a | True | 1 | 40 | 0.778084425769 | 20 | 0.0357142857143 | 0.529969754585 | 0.551591732215 |
| market_curvature157_compact_depth2 | 2026-10-25 | bundesliga | True | 0 | 0 | 0 | 9 | 0.0588235294118 | 0.518544477792 | 0.518544477792 |
| market_curvature157_compact_depth2 | 2026-10-25 | bundesliga | True | 1 | 80 | 0.0366425243314 | 7 | 0.0666666666667 | 0.600546978431 | 0.60063649007 |
| market_curvature157_compact_depth2 | 2026-10-25 | la_liga | True | 0 | 80 | 0.560838352881 | 40 | 0.0208333333333 | 0.554387015503 | 0.560939925046 |
| market_curvature157_compact_depth2 | 2026-10-25 | la_liga | True | 1 | 80 | 0.224558731389 | 28 | 0.0277777777778 | 0.453868744162 | 0.455269483713 |
| market_curvature157_compact_depth2 | 2026-10-25 | ligue_1 | True | 0 | 0 | 0 | 26 | 0.0294117647059 | 0.536590515656 | 0.536590515656 |
| market_curvature157_compact_depth2 | 2026-10-25 | ligue_1 | True | 1 | 20 | 0.486604244736 | 20 | 0.0357142857143 | 0.474377224137 | 0.48283378453 |
| market_curvature157_compact_depth2 | 2026-10-25 | premier_league | True | 0 | 0 | 0 | 29 | 0.027027027027 | 0.667949620626 | 0.667949620626 |
| market_curvature157_compact_depth2 | 2026-10-25 | premier_league | True | 1 | 0 | 0 | 20 | 0.0357142857143 | 0.639644626423 | 0.639644626423 |
| market_curvature157_compact_depth2 | 2026-10-25 | serie_a | True | 0 | 5 | 0.0351276826522 | 30 | 0.0263157894737 | 0.534632958692 | 0.534665431168 |
| market_curvature157_compact_depth2 | 2026-10-25 | serie_a | True | 1 | 40 | 0.597707192587 | 22 | 0.0333333333333 | 0.546546758547 | 0.558455221483 |
| market_curvature157_compact_depth2 | 2026-10-26 | bundesliga | True | 0 | 0 | 0 | 15 | 0.0434782608696 | 0.607757371873 | 0.607757371873 |
| market_curvature157_compact_depth2 | 2026-10-26 | bundesliga | True | 1 | 80 | 0.0841962995293 | 11 | 0.0526315789474 | 0.662774791355 | 0.663147897506 |
| market_curvature157_compact_depth2 | 2026-10-26 | la_liga | True | 0 | 80 | 0.531566829473 | 41 | 0.0204081632653 | 0.568702248418 | 0.574468846258 |
| market_curvature157_compact_depth2 | 2026-10-26 | la_liga | True | 1 | 80 | 0.307555380254 | 28 | 0.0277777777778 | 0.421347066437 | 0.423974575102 |
| market_curvature157_compact_depth2 | 2026-10-26 | ligue_1 | True | 0 | 0 | 0 | 27 | 0.0285714285714 | 0.520428598618 | 0.520428598618 |
| market_curvature157_compact_depth2 | 2026-10-26 | ligue_1 | True | 1 | 20 | 0.323028737255 | 21 | 0.0344827586207 | 0.483028494693 | 0.486626686592 |
| market_curvature157_compact_depth2 | 2026-10-26 | premier_league | True | 0 | 0 | 0 | 30 | 0.0263157894737 | 0.658663375013 | 0.658663375013 |
| market_curvature157_compact_depth2 | 2026-10-26 | premier_league | True | 1 | 0 | 0 | 21 | 0.0344827586207 | 0.658418476438 | 0.658418476438 |
| market_curvature157_compact_depth2 | 2026-10-26 | serie_a | True | 0 | 5 | 0.046806596473 | 32 | 0.025 | 0.522260109253 | 0.52231488069 |
| market_curvature157_compact_depth2 | 2026-10-26 | serie_a | True | 1 | 40 | 0.485710109808 | 24 | 0.03125 | 0.588924622884 | 0.596296945095 |
| market_curvature157_compact_depth2 | 2026-10-27 | la_liga | True | 0 | 20 | 0.481840341758 | 39 | 0.0212765957447 | 0.53949392752 | 0.5444337172 |
| market_curvature157_compact_depth2 | 2026-10-27 | la_liga | True | 1 | 80 | 0.400901297667 | 28 | 0.0277777777778 | 0.433069297817 | 0.437533793663 |
| market_curvature157_compact_depth2 | 2026-10-28 | serie_a | True | 0 | 5 | 0.0262514059718 | 36 | 0.0227272727273 | 0.495293825301 | 0.49530948749 |
| market_curvature157_compact_depth2 | 2026-10-28 | serie_a | True | 1 | 40 | 0.5521635548 | 28 | 0.0277777777778 | 0.571332368441 | 0.579801384864 |
| market_curvature157_compact_depth2 | 2026-10-29 | serie_a | True | 0 | 5 | 0.0399177293792 | 38 | 0.0217391304348 | 0.486333320479 | 0.486367960156 |
| market_curvature157_compact_depth2 | 2026-10-29 | serie_a | True | 1 | 80 | 0.464515168494 | 30 | 0.0263157894737 | 0.596479354347 | 0.602157626498 |
| market_curvature157_compact_depth2 | 2026-10-30 | serie_a | True | 0 | 0 | 0 | 40 | 0.0208333333333 | 0.487608008253 | 0.487608008253 |
| market_curvature157_compact_depth2 | 2026-10-30 | serie_a | True | 1 | 80 | 0.432629296685 | 32 | 0.025 | 0.596000426402 | 0.600679629111 |
| market_curvature157_expanded_depth1 | 2026-09-04 | la_liga | True | 0 | 80 | 0.249626740611 | 0 | 0.125 | 0.482785585867 | 0.490574774571 |
| market_curvature157_expanded_depth1 | 2026-09-04 | la_liga | True | 1 | 10 | 0.0268820840509 | 0 | 0.125 | 0.605643440766 | 0.605733771571 |
| market_curvature157_expanded_depth1 | 2026-09-05 | la_liga | True | 0 | 80 | 0.266812448668 | 0 | 0.125 | 0.450156056806 | 0.459054667152 |
| market_curvature157_expanded_depth1 | 2026-09-05 | la_liga | True | 1 | 0 | 0 | 0 | 0.125 | 0.666823814245 | 0.666823814245 |
| market_curvature157_expanded_depth1 | 2026-09-06 | la_liga | True | 0 | 80 | 0.322281611256 | 0 | 0.125 | 0.467975704754 | 0.480958884373 |
| market_curvature157_expanded_depth1 | 2026-09-06 | la_liga | True | 1 | 10 | 0.00783970423284 | 0 | 0.125 | 0.593321873951 | 0.593329556571 |
| market_curvature157_expanded_depth1 | 2026-09-07 | la_liga | True | 0 | 80 | 0.261379301539 | 0 | 0.125 | 0.470596948187 | 0.479136840596 |
| market_curvature157_expanded_depth1 | 2026-09-07 | la_liga | True | 1 | 20 | 0.0766978613066 | 0 | 0.125 | 0.550580833976 | 0.551316154217 |
| market_curvature157_expanded_depth1 | 2026-09-08 | la_liga | True | 0 | 80 | 0.313127376821 | 0 | 0.125 | 0.456467597096 | 0.46872369136 |
| market_curvature157_expanded_depth1 | 2026-09-08 | la_liga | True | 1 | 20 | 0.0970282185901 | 0 | 0.125 | 0.56198893516 | 0.56316574456 |
| market_curvature157_expanded_depth1 | 2026-09-12 | la_liga | True | 0 | 80 | 0.323791416536 | 0 | 0.125 | 0.45210874122 | 0.465213851397 |
| market_curvature157_expanded_depth1 | 2026-09-12 | la_liga | True | 1 | 20 | 0.10155267213 | 0 | 0.125 | 0.553313594701 | 0.554602712853 |
| market_curvature157_expanded_depth1 | 2026-09-12 | ligue_1 | True | 0 | 80 | 0.0142507370537 | 0 | 0.125 | 0.686529761152 | 0.68655514659 |
| market_curvature157_expanded_depth1 | 2026-09-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.521337667389 | 0.521337667389 |
| market_curvature157_expanded_depth1 | 2026-09-12 | premier_league | True | 0 | 5 | 0.0136602943528 | 0 | 0.125 | 0.606479046276 | 0.606502371731 |
| market_curvature157_expanded_depth1 | 2026-09-12 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.447243940429 | 0.447243940429 |
| market_curvature157_expanded_depth1 | 2026-09-12 | serie_a | True | 0 | 80 | 0.101240345613 | 0 | 0.125 | 0.727299152398 | 0.728580353345 |
| market_curvature157_expanded_depth1 | 2026-09-12 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.720788475066 | 0.720788475066 |
| market_curvature157_expanded_depth1 | 2026-09-13 | la_liga | True | 0 | 80 | 0.267758287617 | 1 | 0.111111111111 | 0.529926420773 | 0.537892476394 |
| market_curvature157_expanded_depth1 | 2026-09-13 | la_liga | True | 1 | 20 | 0.10155267213 | 0 | 0.125 | 0.553313594701 | 0.554602712853 |
| market_curvature157_expanded_depth1 | 2026-09-13 | ligue_1 | True | 0 | 5 | 0.00547367099086 | 0 | 0.125 | 0.68519217511 | 0.685195920245 |
| market_curvature157_expanded_depth1 | 2026-09-13 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.480632149409 | 0.480632149409 |
| market_curvature157_expanded_depth1 | 2026-09-13 | premier_league | True | 0 | 80 | 0.0224161333447 | 0 | 0.125 | 0.632597943159 | 0.632660753538 |
| market_curvature157_expanded_depth1 | 2026-09-13 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.452831397614 | 0.452831397614 |
| market_curvature157_expanded_depth1 | 2026-09-13 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.739502017028 | 0.739502017028 |
| market_curvature157_expanded_depth1 | 2026-09-13 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.620011566469 | 0.620011566469 |
| market_curvature157_expanded_depth1 | 2026-09-14 | la_liga | True | 0 | 80 | 0.388633355036 | 3 | 0.0909090909091 | 0.480170321226 | 0.493900856194 |
| market_curvature157_expanded_depth1 | 2026-09-14 | la_liga | True | 1 | 40 | 0.346756917424 | 2 | 0.1 | 0.68036364603 | 0.692387682008 |
| market_curvature157_expanded_depth1 | 2026-09-14 | ligue_1 | True | 0 | 5 | 0.0104938994675 | 0 | 0.125 | 0.67661018388 | 0.676623949121 |
| market_curvature157_expanded_depth1 | 2026-09-14 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.455451946413 | 0.455451946413 |
| market_curvature157_expanded_depth1 | 2026-09-14 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.750874953037 | 0.750874953037 |
| market_curvature157_expanded_depth1 | 2026-09-14 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.61502486193 | 0.61502486193 |
| market_curvature157_expanded_depth1 | 2026-09-15 | la_liga | True | 0 | 80 | 0.464485073566 | 6 | 0.0714285714286 | 0.4087415733 | 0.424152029269 |
| market_curvature157_expanded_depth1 | 2026-09-15 | la_liga | True | 1 | 40 | 0.494569131906 | 5 | 0.0769230769231 | 0.679846199354 | 0.698661478295 |
| market_curvature157_expanded_depth1 | 2026-09-15 | premier_league | True | 0 | 5 | 0.00258455136685 | 0 | 0.125 | 0.612779231835 | 0.612780066823 |
| market_curvature157_expanded_depth1 | 2026-09-15 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.464290173309 | 0.464290173309 |
| market_curvature157_expanded_depth1 | 2026-09-15 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.74375871928 | 0.74375871928 |
| market_curvature157_expanded_depth1 | 2026-09-15 | serie_a | True | 1 | 10 | 0.00346793902102 | 0 | 0.125 | 0.660565590483 | 0.660567093808 |
| market_curvature157_expanded_depth1 | 2026-09-16 | la_liga | True | 0 | 80 | 0.589690434135 | 9 | 0.0588235294118 | 0.491802638704 | 0.512257627416 |
| market_curvature157_expanded_depth1 | 2026-09-16 | la_liga | True | 1 | 40 | 0.590595133044 | 6 | 0.0714285714286 | 0.661540774996 | 0.686455247223 |
| market_curvature157_expanded_depth1 | 2026-09-17 | la_liga | True | 0 | 80 | 0.364536666736 | 11 | 0.0526315789474 | 0.54217023387 | 0.549164285522 |
| market_curvature157_expanded_depth1 | 2026-09-17 | la_liga | True | 1 | 40 | 0.41323504927 | 7 | 0.0666666666667 | 0.661538652807 | 0.672922866537 |
| market_curvature157_expanded_depth1 | 2026-09-18 | la_liga | True | 0 | 80 | 0.353751659556 | 14 | 0.0454545454545 | 0.524236915451 | 0.529925108025 |
| market_curvature157_expanded_depth1 | 2026-09-18 | la_liga | True | 1 | 40 | 0.562602521135 | 10 | 0.0555555555556 | 0.647287832872 | 0.664872366027 |
| market_curvature157_expanded_depth1 | 2026-09-19 | bundesliga | True | 0 | 80 | 0.131682655581 | 0 | 0.125 | 0.577964903018 | 0.580132443241 |
| market_curvature157_expanded_depth1 | 2026-09-19 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.63488202501 | 0.63488202501 |
| market_curvature157_expanded_depth1 | 2026-09-19 | la_liga | True | 0 | 80 | 0.61557191842 | 18 | 0.0384615384615 | 0.548222703649 | 0.562796887755 |
| market_curvature157_expanded_depth1 | 2026-09-19 | la_liga | True | 1 | 40 | 0.471759184474 | 12 | 0.05 | 0.596881625479 | 0.608009461886 |
| market_curvature157_expanded_depth1 | 2026-09-19 | ligue_1 | True | 0 | 5 | 0.012806613274 | 0 | 0.125 | 0.675020048606 | 0.675040549774 |
| market_curvature157_expanded_depth1 | 2026-09-19 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.465439193877 | 0.465439193877 |
| market_curvature157_expanded_depth1 | 2026-09-19 | premier_league | True | 0 | 5 | 0.0145489772187 | 0 | 0.125 | 0.612346576833 | 0.612373035925 |
| market_curvature157_expanded_depth1 | 2026-09-19 | premier_league | True | 1 | 80 | 0.00515797080966 | 0 | 0.125 | 0.46610518709 | 0.466108512673 |
| market_curvature157_expanded_depth1 | 2026-09-19 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.753143486127 | 0.753143486127 |
| market_curvature157_expanded_depth1 | 2026-09-19 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.618065071758 | 0.618065071758 |
| market_curvature157_expanded_depth1 | 2026-09-20 | bundesliga | True | 0 | 80 | 0.171661536178 | 0 | 0.125 | 0.551283714348 | 0.554967174724 |
| market_curvature157_expanded_depth1 | 2026-09-20 | bundesliga | True | 1 | 80 | 0.00420639954369 | 0 | 0.125 | 0.661275261443 | 0.661277473168 |
| market_curvature157_expanded_depth1 | 2026-09-20 | la_liga | True | 0 | 80 | 0.77423669954 | 20 | 0.0357142857143 | 0.539035357031 | 0.560444016563 |
| market_curvature157_expanded_depth1 | 2026-09-20 | la_liga | True | 1 | 40 | 0.47819042712 | 13 | 0.047619047619 | 0.591013670729 | 0.601902531899 |
| market_curvature157_expanded_depth1 | 2026-09-20 | ligue_1 | True | 0 | 5 | 0.0163635519196 | 0 | 0.125 | 0.684533637026 | 0.684567107755 |
| market_curvature157_expanded_depth1 | 2026-09-20 | ligue_1 | True | 1 | 5 | 0.00225338686464 | 0 | 0.125 | 0.476086485785 | 0.476087120504 |
| market_curvature157_expanded_depth1 | 2026-09-20 | premier_league | True | 0 | 5 | 0.0160976309403 | 0 | 0.125 | 0.620202996114 | 0.62023538783 |
| market_curvature157_expanded_depth1 | 2026-09-20 | premier_league | True | 1 | 80 | 0.00515797080966 | 0 | 0.125 | 0.46610518709 | 0.466108512673 |
| market_curvature157_expanded_depth1 | 2026-09-20 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.691412388682 | 0.691412388682 |
| market_curvature157_expanded_depth1 | 2026-09-20 | serie_a | True | 1 | 10 | 0.0249100003731 | 0 | 0.125 | 0.586653351064 | 0.586730914579 |
| market_curvature157_expanded_depth1 | 2026-09-21 | bundesliga | True | 0 | 80 | 0.11607596207 | 0 | 0.125 | 0.536480677428 | 0.53816488105 |
| market_curvature157_expanded_depth1 | 2026-09-21 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.623006901668 | 0.623006901668 |
| market_curvature157_expanded_depth1 | 2026-09-21 | la_liga | True | 0 | 80 | 0.822371721133 | 21 | 0.0344827586207 | 0.517345133074 | 0.540665658857 |
| market_curvature157_expanded_depth1 | 2026-09-21 | la_liga | True | 1 | 40 | 0.577153870458 | 14 | 0.0454545454545 | 0.604707548431 | 0.619848757076 |
| market_curvature157_expanded_depth1 | 2026-09-21 | ligue_1 | True | 0 | 5 | 0.0452722776921 | 0 | 0.125 | 0.670400369167 | 0.670656566558 |
| market_curvature157_expanded_depth1 | 2026-09-21 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.551853397132 | 0.551853397132 |
| market_curvature157_expanded_depth1 | 2026-09-21 | serie_a | True | 0 | 0 | 0 | 2 | 0.1 | 0.72475906333 | 0.72475906333 |
| market_curvature157_expanded_depth1 | 2026-09-21 | serie_a | True | 1 | 0 | 0 | 1 | 0.111111111111 | 0.619885089776 | 0.619885089776 |
| market_curvature157_expanded_depth1 | 2026-10-10 | bundesliga | True | 0 | 80 | 0.0932879019643 | 0 | 0.125 | 0.535824787719 | 0.536912616801 |
| market_curvature157_expanded_depth1 | 2026-10-10 | bundesliga | True | 1 | 5 | 0.00305367365926 | 0 | 0.125 | 0.597303703846 | 0.597304869461 |
| market_curvature157_expanded_depth1 | 2026-10-10 | la_liga | True | 0 | 80 | 0.755215217301 | 24 | 0.03125 | 0.491978552918 | 0.509801991182 |
| market_curvature157_expanded_depth1 | 2026-10-10 | la_liga | True | 1 | 40 | 0.656133257323 | 17 | 0.04 | 0.609824858294 | 0.627045292348 |
| market_curvature157_expanded_depth1 | 2026-10-10 | ligue_1 | True | 0 | 5 | 0.0167307139474 | 2 | 0.1 | 0.715173748403 | 0.715201740082 |
| market_curvature157_expanded_depth1 | 2026-10-10 | ligue_1 | True | 1 | 80 | 0.113561096428 | 1 | 0.111111111111 | 0.562234680801 | 0.563667583315 |
| market_curvature157_expanded_depth1 | 2026-10-10 | premier_league | True | 0 | 80 | 0.146970880507 | 0 | 0.125 | 0.626150189984 | 0.628850244949 |
| market_curvature157_expanded_depth1 | 2026-10-10 | premier_league | True | 1 | 0 | 0 | 0 | 0.125 | 0.54990317852 | 0.54990317852 |
| market_curvature157_expanded_depth1 | 2026-10-10 | serie_a | True | 0 | 0 | 0 | 5 | 0.0769230769231 | 0.690750868178 | 0.690750868178 |
| market_curvature157_expanded_depth1 | 2026-10-10 | serie_a | True | 1 | 80 | 0.196498487045 | 3 | 0.0909090909091 | 0.720302968688 | 0.72381311918 |
| market_curvature157_expanded_depth1 | 2026-10-11 | bundesliga | True | 0 | 80 | 0.094202029816 | 0 | 0.125 | 0.535299487726 | 0.536408740529 |
| market_curvature157_expanded_depth1 | 2026-10-11 | bundesliga | True | 1 | 80 | 0.0406992765818 | 0 | 0.125 | 0.629350894677 | 0.629557948567 |
| market_curvature157_expanded_depth1 | 2026-10-11 | la_liga | True | 0 | 80 | 0.71696350451 | 27 | 0.0285714285714 | 0.47400172939 | 0.488688491299 |
| market_curvature157_expanded_depth1 | 2026-10-11 | la_liga | True | 1 | 40 | 0.852399531939 | 20 | 0.0357142857143 | 0.537015811588 | 0.562965274518 |
| market_curvature157_expanded_depth1 | 2026-10-11 | ligue_1 | True | 0 | 5 | 0.0198852264538 | 8 | 0.0625 | 0.797271136612 | 0.797295850501 |
| market_curvature157_expanded_depth1 | 2026-10-11 | ligue_1 | True | 1 | 80 | 0.085007659707 | 3 | 0.0909090909091 | 0.545907966681 | 0.546564903245 |
| market_curvature157_expanded_depth1 | 2026-10-11 | premier_league | True | 0 | 80 | 0.226111921343 | 5 | 0.0769230769231 | 0.824578183258 | 0.828510998717 |
| market_curvature157_expanded_depth1 | 2026-10-11 | premier_league | True | 1 | 80 | 0.253275175715 | 2 | 0.1 | 0.664841572391 | 0.671256403854 |
| market_curvature157_expanded_depth1 | 2026-10-11 | serie_a | True | 0 | 0 | 0 | 7 | 0.0666666666667 | 0.642988044657 | 0.642988044657 |
| market_curvature157_expanded_depth1 | 2026-10-11 | serie_a | True | 1 | 80 | 0.24118145347 | 5 | 0.0769230769231 | 0.770098554098 | 0.774573053598 |
| market_curvature157_expanded_depth1 | 2026-10-12 | la_liga | True | 0 | 80 | 0.716027148982 | 29 | 0.027027027027 | 0.460046965883 | 0.47390358421 |
| market_curvature157_expanded_depth1 | 2026-10-12 | la_liga | True | 1 | 40 | 0.718858640944 | 22 | 0.0333333333333 | 0.541923245099 | 0.559148503288 |
| market_curvature157_expanded_depth1 | 2026-10-12 | ligue_1 | True | 0 | 5 | 0.0208128507412 | 9 | 0.0588235294118 | 0.776787605217 | 0.776813086085 |
| market_curvature157_expanded_depth1 | 2026-10-12 | ligue_1 | True | 1 | 80 | 0.135292100601 | 4 | 0.0833333333333 | 0.494350523214 | 0.495875852588 |
| market_curvature157_expanded_depth1 | 2026-10-12 | serie_a | True | 0 | 10 | 0.0246642238012 | 10 | 0.0555555555556 | 0.547550175107 | 0.547583970881 |
| market_curvature157_expanded_depth1 | 2026-10-12 | serie_a | True | 1 | 80 | 0.218868121239 | 8 | 0.0625 | 0.620686148793 | 0.623680102199 |
| market_curvature157_expanded_depth1 | 2026-10-13 | la_liga | True | 0 | 80 | 0.422926184794 | 32 | 0.025 | 0.530691043207 | 0.535162707152 |
| market_curvature157_expanded_depth1 | 2026-10-13 | la_liga | True | 1 | 40 | 0.568049392374 | 23 | 0.0322580645161 | 0.594744468232 | 0.605153504109 |
| market_curvature157_expanded_depth1 | 2026-10-13 | premier_league | True | 0 | 20 | 0.046000112881 | 9 | 0.0588235294118 | 0.778310509237 | 0.778434980436 |
| market_curvature157_expanded_depth1 | 2026-10-13 | premier_league | True | 1 | 80 | 0.401673972103 | 5 | 0.0769230769231 | 0.579888864625 | 0.592299786153 |
| market_curvature157_expanded_depth1 | 2026-10-13 | serie_a | True | 0 | 10 | 0.0276592499635 | 13 | 0.047619047619 | 0.540052178012 | 0.540088608208 |
| market_curvature157_expanded_depth1 | 2026-10-13 | serie_a | True | 1 | 80 | 0.658857821121 | 10 | 0.0555555555556 | 0.592471597378 | 0.61658791007 |
| market_curvature157_expanded_depth1 | 2026-10-17 | bundesliga | True | 0 | 80 | 0.0789056095317 | 0 | 0.125 | 0.568260951079 | 0.569039212981 |
| market_curvature157_expanded_depth1 | 2026-10-17 | bundesliga | True | 1 | 80 | 0.0408133142229 | 0 | 0.125 | 0.615225724817 | 0.615433940644 |
| market_curvature157_expanded_depth1 | 2026-10-17 | la_liga | True | 0 | 80 | 0.488419611423 | 36 | 0.0227272727273 | 0.503528849328 | 0.508950524711 |
| market_curvature157_expanded_depth1 | 2026-10-17 | la_liga | True | 1 | 80 | 0.467300768194 | 27 | 0.0285714285714 | 0.583569065237 | 0.589808208321 |
| market_curvature157_expanded_depth1 | 2026-10-17 | ligue_1 | True | 0 | 10 | 0.0156273883522 | 11 | 0.0526315789474 | 0.719356198079 | 0.719369051514 |
| market_curvature157_expanded_depth1 | 2026-10-17 | ligue_1 | True | 1 | 80 | 0.184494812473 | 6 | 0.0714285714286 | 0.481896197794 | 0.484327507496 |
| market_curvature157_expanded_depth1 | 2026-10-17 | premier_league | True | 0 | 5 | 0.0132636688325 | 10 | 0.0555555555556 | 0.759963541614 | 0.75997331522 |
| market_curvature157_expanded_depth1 | 2026-10-17 | premier_league | True | 1 | 80 | 0.339832762064 | 6 | 0.0714285714286 | 0.589784911831 | 0.598033933701 |
| market_curvature157_expanded_depth1 | 2026-10-17 | serie_a | True | 0 | 0 | 0 | 18 | 0.0384615384615 | 0.570025188981 | 0.570025188981 |
| market_curvature157_expanded_depth1 | 2026-10-17 | serie_a | True | 1 | 80 | 0.293810472068 | 13 | 0.047619047619 | 0.682137662726 | 0.686248357655 |
| market_curvature157_expanded_depth1 | 2026-10-18 | bundesliga | True | 0 | 20 | 0.0930803017628 | 5 | 0.0769230769231 | 0.529754007825 | 0.530420464946 |
| market_curvature157_expanded_depth1 | 2026-10-18 | bundesliga | True | 1 | 80 | 0.309746928442 | 4 | 0.0833333333333 | 0.539494582375 | 0.547489845682 |
| market_curvature157_expanded_depth1 | 2026-10-18 | la_liga | True | 0 | 80 | 0.469637740158 | 39 | 0.0212765957447 | 0.516752615389 | 0.521445372985 |
| market_curvature157_expanded_depth1 | 2026-10-18 | la_liga | True | 1 | 80 | 0.276122554328 | 29 | 0.027027027027 | 0.584262753539 | 0.586323393133 |
| market_curvature157_expanded_depth1 | 2026-10-18 | ligue_1 | True | 0 | 0 | 0 | 17 | 0.04 | 0.623742112042 | 0.623742112042 |
| market_curvature157_expanded_depth1 | 2026-10-18 | ligue_1 | True | 1 | 80 | 0.492303967949 | 12 | 0.05 | 0.513235234539 | 0.525353394382 |
| market_curvature157_expanded_depth1 | 2026-10-18 | premier_league | True | 0 | 0 | 0 | 15 | 0.0434782608696 | 0.66304953404 | 0.66304953404 |
| market_curvature157_expanded_depth1 | 2026-10-18 | premier_league | True | 1 | 5 | 0.0358393100535 | 11 | 0.0526315789474 | 0.664699273462 | 0.664766876417 |
| market_curvature157_expanded_depth1 | 2026-10-18 | serie_a | True | 0 | 5 | 0.00664788241413 | 20 | 0.0357142857143 | 0.545235852565 | 0.545237430934 |
| market_curvature157_expanded_depth1 | 2026-10-18 | serie_a | True | 1 | 80 | 0.250488560372 | 15 | 0.0434782608696 | 0.636914619149 | 0.639642641709 |
| market_curvature157_expanded_depth1 | 2026-10-19 | la_liga | True | 0 | 80 | 0.401148584234 | 40 | 0.0208333333333 | 0.511182047287 | 0.514534551175 |
| market_curvature157_expanded_depth1 | 2026-10-19 | la_liga | True | 1 | 80 | 0.265120957762 | 30 | 0.0263157894737 | 0.576949789184 | 0.578799502927 |
| market_curvature157_expanded_depth1 | 2026-10-19 | ligue_1 | True | 0 | 0 | 0 | 18 | 0.0384615384615 | 0.614475310987 | 0.614475310987 |
| market_curvature157_expanded_depth1 | 2026-10-19 | ligue_1 | True | 1 | 80 | 0.337984912314 | 13 | 0.047619047619 | 0.501509663643 | 0.50694936845 |
| market_curvature157_expanded_depth1 | 2026-10-19 | serie_a | True | 0 | 10 | 0.0413024545778 | 21 | 0.0344827586207 | 0.514733982299 | 0.514792806187 |
| market_curvature157_expanded_depth1 | 2026-10-19 | serie_a | True | 1 | 80 | 0.236291230756 | 16 | 0.0416666666667 | 0.649965812091 | 0.652292209829 |
| market_curvature157_expanded_depth1 | 2026-10-20 | la_liga | True | 0 | 80 | 0.376624942168 | 42 | 0.02 | 0.517981610243 | 0.520818537184 |
| market_curvature157_expanded_depth1 | 2026-10-20 | la_liga | True | 1 | 80 | 0.184295491591 | 31 | 0.025641025641 | 0.500155168949 | 0.50102606198 |
| market_curvature157_expanded_depth1 | 2026-10-20 | premier_league | True | 0 | 80 | 0.0843258770003 | 20 | 0.0357142857143 | 0.679219120047 | 0.679473079102 |
| market_curvature157_expanded_depth1 | 2026-10-20 | premier_league | True | 1 | 80 | 0.244241172081 | 14 | 0.0454545454545 | 0.678979577391 | 0.681691111489 |
| market_curvature157_expanded_depth1 | 2026-10-20 | serie_a | True | 0 | 10 | 0.0763055338586 | 26 | 0.0294117647059 | 0.493660787321 | 0.493832038336 |
| market_curvature157_expanded_depth1 | 2026-10-20 | serie_a | True | 1 | 80 | 0.265215364705 | 20 | 0.0357142857143 | 0.582425982433 | 0.58493809635 |
| market_curvature157_expanded_depth1 | 2026-10-22 | la_liga | True | 0 | 80 | 0.304812111991 | 41 | 0.0204081632653 | 0.555199413813 | 0.557095544908 |
| market_curvature157_expanded_depth1 | 2026-10-22 | la_liga | True | 1 | 80 | 0.0494101026528 | 29 | 0.027027027027 | 0.465926424323 | 0.465992406978 |
| market_curvature157_expanded_depth1 | 2026-10-24 | bundesliga | True | 0 | 20 | 0.208375100781 | 8 | 0.0625 | 0.53530471673 | 0.538018478144 |
| market_curvature157_expanded_depth1 | 2026-10-24 | bundesliga | True | 1 | 80 | 0.392515069639 | 6 | 0.0714285714286 | 0.534878127386 | 0.545882990235 |
| market_curvature157_expanded_depth1 | 2026-10-24 | la_liga | True | 0 | 80 | 0.302435534794 | 39 | 0.0212765957447 | 0.54174005289 | 0.54368616465 |
| market_curvature157_expanded_depth1 | 2026-10-24 | la_liga | True | 1 | 0 | 0 | 28 | 0.0277777777778 | 0.464467752673 | 0.464467752673 |
| market_curvature157_expanded_depth1 | 2026-10-24 | ligue_1 | True | 0 | 0 | 0 | 20 | 0.0357142857143 | 0.564648667019 | 0.564648667019 |
| market_curvature157_expanded_depth1 | 2026-10-24 | ligue_1 | True | 1 | 80 | 0.561475999751 | 15 | 0.0434782608696 | 0.474760595069 | 0.488467347169 |
| market_curvature157_expanded_depth1 | 2026-10-24 | premier_league | True | 0 | 10 | 0.0878211715914 | 25 | 0.030303030303 | 0.652675364887 | 0.652909078771 |
| market_curvature157_expanded_depth1 | 2026-10-24 | premier_league | True | 1 | 80 | 0.238439097022 | 18 | 0.0384615384615 | 0.636038477994 | 0.638225139648 |
| market_curvature157_expanded_depth1 | 2026-10-24 | serie_a | True | 0 | 0 | 0 | 28 | 0.0277777777778 | 0.550513888794 | 0.550513888794 |
| market_curvature157_expanded_depth1 | 2026-10-24 | serie_a | True | 1 | 80 | 0.254846994297 | 20 | 0.0357142857143 | 0.580941468784 | 0.583261004159 |
| market_curvature157_expanded_depth1 | 2026-10-25 | bundesliga | True | 0 | 20 | 0.125084812816 | 9 | 0.0588235294118 | 0.516599837268 | 0.517520202586 |
| market_curvature157_expanded_depth1 | 2026-10-25 | bundesliga | True | 1 | 80 | 0.517179844344 | 7 | 0.0666666666667 | 0.555696801993 | 0.573528468086 |
| market_curvature157_expanded_depth1 | 2026-10-25 | la_liga | True | 0 | 80 | 0.557384530333 | 40 | 0.0208333333333 | 0.559309060001 | 0.565781508223 |
| market_curvature157_expanded_depth1 | 2026-10-25 | la_liga | True | 1 | 80 | 0.219920464895 | 28 | 0.0277777777778 | 0.454124417192 | 0.455467889717 |
| market_curvature157_expanded_depth1 | 2026-10-25 | ligue_1 | True | 0 | 0 | 0 | 26 | 0.0294117647059 | 0.536590515656 | 0.536590515656 |
| market_curvature157_expanded_depth1 | 2026-10-25 | ligue_1 | True | 1 | 80 | 0.674523857147 | 20 | 0.0357142857143 | 0.45289368801 | 0.469143060648 |
| market_curvature157_expanded_depth1 | 2026-10-25 | premier_league | True | 0 | 10 | 0.072519713866 | 29 | 0.027027027027 | 0.667646624487 | 0.667788762565 |
| market_curvature157_expanded_depth1 | 2026-10-25 | premier_league | True | 1 | 80 | 0.0845606146696 | 20 | 0.0357142857143 | 0.638951118243 | 0.639206493156 |
| market_curvature157_expanded_depth1 | 2026-10-25 | serie_a | True | 0 | 10 | 0.0347475360643 | 30 | 0.0263157894737 | 0.534633652718 | 0.534665426172 |
| market_curvature157_expanded_depth1 | 2026-10-25 | serie_a | True | 1 | 80 | 0.244290725114 | 22 | 0.0333333333333 | 0.574709221467 | 0.576698486747 |
| market_curvature157_expanded_depth1 | 2026-10-26 | bundesliga | True | 0 | 0 | 0 | 15 | 0.0434782608696 | 0.607757371873 | 0.607757371873 |
| market_curvature157_expanded_depth1 | 2026-10-26 | bundesliga | True | 1 | 80 | 0.387121217662 | 11 | 0.0526315789474 | 0.642776835474 | 0.65066435322 |
| market_curvature157_expanded_depth1 | 2026-10-26 | la_liga | True | 0 | 80 | 0.578648461169 | 41 | 0.0204081632653 | 0.569589659523 | 0.576423007311 |
| market_curvature157_expanded_depth1 | 2026-10-26 | la_liga | True | 1 | 80 | 0.167508938823 | 28 | 0.0277777777778 | 0.426625983473 | 0.427405406933 |
| market_curvature157_expanded_depth1 | 2026-10-26 | ligue_1 | True | 0 | 0 | 0 | 27 | 0.0285714285714 | 0.520428598618 | 0.520428598618 |
| market_curvature157_expanded_depth1 | 2026-10-26 | ligue_1 | True | 1 | 80 | 0.487143196536 | 21 | 0.0344827586207 | 0.469806421348 | 0.477989472863 |
| market_curvature157_expanded_depth1 | 2026-10-26 | premier_league | True | 0 | 10 | 0.0406697881342 | 30 | 0.0263157894737 | 0.658570283887 | 0.658613811036 |
| market_curvature157_expanded_depth1 | 2026-10-26 | premier_league | True | 1 | 80 | 0.0773380395318 | 21 | 0.0344827586207 | 0.657856346639 | 0.658062593962 |
| market_curvature157_expanded_depth1 | 2026-10-26 | serie_a | True | 0 | 10 | 0.0730739252966 | 32 | 0.025 | 0.522096236865 | 0.522229731829 |
| market_curvature157_expanded_depth1 | 2026-10-26 | serie_a | True | 1 | 80 | 0.418316212319 | 24 | 0.03125 | 0.594973367719 | 0.600441756891 |
| market_curvature157_expanded_depth1 | 2026-10-27 | la_liga | True | 0 | 80 | 0.37892001475 | 39 | 0.0212765957447 | 0.542265072662 | 0.545319974312 |
| market_curvature157_expanded_depth1 | 2026-10-27 | la_liga | True | 1 | 80 | 0.338234351085 | 28 | 0.0277777777778 | 0.437246230452 | 0.440424077015 |
| market_curvature157_expanded_depth1 | 2026-10-28 | serie_a | True | 0 | 10 | 0.113479562277 | 36 | 0.0227272727273 | 0.494720794444 | 0.495013467422 |
| market_curvature157_expanded_depth1 | 2026-10-28 | serie_a | True | 1 | 80 | 0.414672670769 | 28 | 0.0277777777778 | 0.582662433305 | 0.587438917302 |
| market_curvature157_expanded_depth1 | 2026-10-29 | serie_a | True | 0 | 10 | 0.101162964055 | 38 | 0.0217391304348 | 0.485943867822 | 0.486166344894 |
| market_curvature157_expanded_depth1 | 2026-10-29 | serie_a | True | 1 | 80 | 0.236360880877 | 30 | 0.0263157894737 | 0.611591367734 | 0.613061537892 |
| market_curvature157_expanded_depth1 | 2026-10-30 | serie_a | True | 0 | 10 | 0.091313268535 | 40 | 0.0208333333333 | 0.48724771718 | 0.487421427868 |
| market_curvature157_expanded_depth1 | 2026-10-30 | serie_a | True | 1 | 80 | 0.220791072133 | 32 | 0.025 | 0.608954248871 | 0.61017296631 |
| market_curvature157_expanded_depth2 | 2026-09-04 | la_liga | True | 0 | 80 | 0.337170054046 | 0 | 0.125 | 0.466425565568 | 0.480636021236 |
| market_curvature157_expanded_depth2 | 2026-09-04 | la_liga | True | 1 | 10 | 0.0413490074708 | 0 | 0.125 | 0.605388986305 | 0.605602703857 |
| market_curvature157_expanded_depth2 | 2026-09-05 | la_liga | True | 0 | 80 | 0.273347404346 | 0 | 0.125 | 0.448065644484 | 0.457405494917 |
| market_curvature157_expanded_depth2 | 2026-09-05 | la_liga | True | 1 | 0 | 0 | 0 | 0.125 | 0.666823814245 | 0.666823814245 |
| market_curvature157_expanded_depth2 | 2026-09-06 | la_liga | True | 0 | 80 | 0.338758110487 | 0 | 0.125 | 0.463120500013 | 0.47746513219 |
| market_curvature157_expanded_depth2 | 2026-09-06 | la_liga | True | 1 | 5 | 0.0211292963061 | 0 | 0.125 | 0.593224604518 | 0.593280410413 |
| market_curvature157_expanded_depth2 | 2026-09-07 | la_liga | True | 0 | 80 | 0.319467717916 | 0 | 0.125 | 0.460304063429 | 0.473061516278 |
| market_curvature157_expanded_depth2 | 2026-09-07 | la_liga | True | 1 | 10 | 0.0739860099799 | 0 | 0.125 | 0.550683435992 | 0.551367677201 |
| market_curvature157_expanded_depth2 | 2026-09-08 | la_liga | True | 0 | 80 | 0.390629362322 | 0 | 0.125 | 0.440075485683 | 0.459149398021 |
| market_curvature157_expanded_depth2 | 2026-09-08 | la_liga | True | 1 | 20 | 0.068689601545 | 0 | 0.125 | 0.563157351364 | 0.563747134034 |
| market_curvature157_expanded_depth2 | 2026-09-12 | la_liga | True | 0 | 80 | 0.40887801757 | 0 | 0.125 | 0.433380402741 | 0.454278056897 |
| market_curvature157_expanded_depth2 | 2026-09-12 | la_liga | True | 1 | 20 | 0.0901940243791 | 0 | 0.125 | 0.553805567062 | 0.554822437316 |
| market_curvature157_expanded_depth2 | 2026-09-12 | ligue_1 | True | 0 | 10 | 0.017583313807 | 0 | 0.125 | 0.686509498628 | 0.686548145243 |
| market_curvature157_expanded_depth2 | 2026-09-12 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.521337667389 | 0.521337667389 |
| market_curvature157_expanded_depth2 | 2026-09-12 | premier_league | True | 0 | 80 | 0.0797628976807 | 0 | 0.125 | 0.604642658368 | 0.605437923349 |
| market_curvature157_expanded_depth2 | 2026-09-12 | premier_league | True | 1 | 5 | 0.0257521867428 | 0 | 0.125 | 0.447077570269 | 0.44716046716 |
| market_curvature157_expanded_depth2 | 2026-09-12 | serie_a | True | 0 | 20 | 0.118177938075 | 0 | 0.125 | 0.726383624911 | 0.728129378042 |
| market_curvature157_expanded_depth2 | 2026-09-12 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.720788475066 | 0.720788475066 |
| market_curvature157_expanded_depth2 | 2026-09-13 | la_liga | True | 0 | 80 | 0.320829775607 | 1 | 0.111111111111 | 0.520926458581 | 0.532363319127 |
| market_curvature157_expanded_depth2 | 2026-09-13 | la_liga | True | 1 | 20 | 0.0901940243791 | 0 | 0.125 | 0.553805567062 | 0.554822437316 |
| market_curvature157_expanded_depth2 | 2026-09-13 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.685199714231 | 0.685199714231 |
| market_curvature157_expanded_depth2 | 2026-09-13 | ligue_1 | True | 1 | 5 | 0.00192325122396 | 0 | 0.125 | 0.480631217899 | 0.480631680261 |
| market_curvature157_expanded_depth2 | 2026-09-13 | premier_league | True | 0 | 80 | 0.13895671585 | 0 | 0.125 | 0.627071420759 | 0.629485041869 |
| market_curvature157_expanded_depth2 | 2026-09-13 | premier_league | True | 1 | 80 | 0.0423037691086 | 0 | 0.125 | 0.452355829468 | 0.452579530578 |
| market_curvature157_expanded_depth2 | 2026-09-13 | serie_a | True | 0 | 20 | 0.0499978986222 | 0 | 0.125 | 0.738813109545 | 0.739125583278 |
| market_curvature157_expanded_depth2 | 2026-09-13 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.620011566469 | 0.620011566469 |
| market_curvature157_expanded_depth2 | 2026-09-14 | la_liga | True | 0 | 80 | 0.454730527896 | 3 | 0.0909090909091 | 0.465998080821 | 0.484796249276 |
| market_curvature157_expanded_depth2 | 2026-09-14 | la_liga | True | 1 | 40 | 0.194844064852 | 2 | 0.1 | 0.698230854036 | 0.702027274997 |
| market_curvature157_expanded_depth2 | 2026-09-14 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.676637884525 | 0.676637884525 |
| market_curvature157_expanded_depth2 | 2026-09-14 | ligue_1 | True | 1 | 0 | 0 | 0 | 0.125 | 0.455451946413 | 0.455451946413 |
| market_curvature157_expanded_depth2 | 2026-09-14 | serie_a | True | 0 | 20 | 0.0427916977941 | 0 | 0.125 | 0.750369022189 | 0.750597913364 |
| market_curvature157_expanded_depth2 | 2026-09-14 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.61502486193 | 0.61502486193 |
| market_curvature157_expanded_depth2 | 2026-09-15 | la_liga | True | 0 | 80 | 0.45281496568 | 6 | 0.0714285714286 | 0.408236266949 | 0.422882080744 |
| market_curvature157_expanded_depth2 | 2026-09-15 | la_liga | True | 1 | 40 | 0.400333846334 | 5 | 0.0769230769231 | 0.692845180722 | 0.705173425992 |
| market_curvature157_expanded_depth2 | 2026-09-15 | premier_league | True | 0 | 80 | 0.0617540459992 | 0 | 0.125 | 0.611717459076 | 0.612194154351 |
| market_curvature157_expanded_depth2 | 2026-09-15 | premier_league | True | 1 | 5 | 0.0326229942112 | 0 | 0.125 | 0.464023017259 | 0.464156049728 |
| market_curvature157_expanded_depth2 | 2026-09-15 | serie_a | True | 0 | 5 | 0.0139629658077 | 0 | 0.125 | 0.743709286806 | 0.743733657358 |
| market_curvature157_expanded_depth2 | 2026-09-15 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.660568619224 | 0.660568619224 |
| market_curvature157_expanded_depth2 | 2026-09-16 | la_liga | True | 0 | 80 | 0.270761678232 | 9 | 0.0588235294118 | 0.527238829924 | 0.53155129383 |
| market_curvature157_expanded_depth2 | 2026-09-16 | la_liga | True | 1 | 40 | 0.48870590131 | 6 | 0.0714285714286 | 0.676789402325 | 0.693848935038 |
| market_curvature157_expanded_depth2 | 2026-09-17 | la_liga | True | 0 | 40 | 0.0736050547417 | 11 | 0.0526315789474 | 0.558182390704 | 0.558467533024 |
| market_curvature157_expanded_depth2 | 2026-09-17 | la_liga | True | 1 | 40 | 0.302180306485 | 7 | 0.0666666666667 | 0.673026498504 | 0.67911402768 |
| market_curvature157_expanded_depth2 | 2026-09-18 | la_liga | True | 0 | 40 | 0.0724508492264 | 14 | 0.0454545454545 | 0.537305754546 | 0.537544351162 |
| market_curvature157_expanded_depth2 | 2026-09-18 | la_liga | True | 1 | 40 | 0.38319721783 | 10 | 0.0555555555556 | 0.669117098119 | 0.677274881883 |
| market_curvature157_expanded_depth2 | 2026-09-19 | bundesliga | True | 0 | 80 | 0.171409908958 | 0 | 0.125 | 0.57414487142 | 0.577817541031 |
| market_curvature157_expanded_depth2 | 2026-09-19 | bundesliga | True | 1 | 80 | 0.00912696935146 | 0 | 0.125 | 0.634856527344 | 0.63486694004 |
| market_curvature157_expanded_depth2 | 2026-09-19 | la_liga | True | 0 | 80 | 0.275426215428 | 18 | 0.0384615384615 | 0.575280852797 | 0.578198529726 |
| market_curvature157_expanded_depth2 | 2026-09-19 | la_liga | True | 1 | 20 | 0.324112889186 | 12 | 0.05 | 0.611877958474 | 0.617130416721 |
| market_curvature157_expanded_depth2 | 2026-09-19 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.675061312197 | 0.675061312197 |
| market_curvature157_expanded_depth2 | 2026-09-19 | ligue_1 | True | 1 | 5 | 0.00554651001031 | 0 | 0.125 | 0.465431440734 | 0.465435286206 |
| market_curvature157_expanded_depth2 | 2026-09-19 | premier_league | True | 0 | 80 | 0.0861349081953 | 0 | 0.125 | 0.610312586018 | 0.611239988819 |
| market_curvature157_expanded_depth2 | 2026-09-19 | premier_league | True | 1 | 40 | 0.0604324877856 | 0 | 0.125 | 0.465161603496 | 0.465618114193 |
| market_curvature157_expanded_depth2 | 2026-09-19 | serie_a | True | 0 | 5 | 0.00900259792004 | 0 | 0.125 | 0.75312294084 | 0.753133071686 |
| market_curvature157_expanded_depth2 | 2026-09-19 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.618065071758 | 0.618065071758 |
| market_curvature157_expanded_depth2 | 2026-09-20 | bundesliga | True | 0 | 80 | 0.143253540035 | 0 | 0.125 | 0.553680132679 | 0.556245329771 |
| market_curvature157_expanded_depth2 | 2026-09-20 | bundesliga | True | 1 | 80 | 0.0427012999796 | 0 | 0.125 | 0.660716446946 | 0.660944372074 |
| market_curvature157_expanded_depth2 | 2026-09-20 | la_liga | True | 0 | 80 | 0.403488856656 | 20 | 0.0357142857143 | 0.574419455054 | 0.580233857105 |
| market_curvature157_expanded_depth2 | 2026-09-20 | la_liga | True | 1 | 40 | 0.344754602662 | 13 | 0.047619047619 | 0.602865060174 | 0.608524857129 |
| market_curvature157_expanded_depth2 | 2026-09-20 | ligue_1 | True | 0 | 0 | 0 | 0 | 0.125 | 0.684601016264 | 0.684601016264 |
| market_curvature157_expanded_depth2 | 2026-09-20 | ligue_1 | True | 1 | 20 | 0.0197437087084 | 0 | 0.125 | 0.475986732901 | 0.476035459655 |
| market_curvature157_expanded_depth2 | 2026-09-20 | premier_league | True | 0 | 80 | 0.124178945361 | 0 | 0.125 | 0.615876123251 | 0.61780367456 |
| market_curvature157_expanded_depth2 | 2026-09-20 | premier_league | True | 1 | 40 | 0.0604324877856 | 0 | 0.125 | 0.465161603496 | 0.465618114193 |
| market_curvature157_expanded_depth2 | 2026-09-20 | serie_a | True | 0 | 0 | 0 | 0 | 0.125 | 0.691412388682 | 0.691412388682 |
| market_curvature157_expanded_depth2 | 2026-09-20 | serie_a | True | 1 | 0 | 0 | 0 | 0.125 | 0.586809642028 | 0.586809642028 |
| market_curvature157_expanded_depth2 | 2026-09-21 | bundesliga | True | 0 | 80 | 0.080759582003 | 0 | 0.125 | 0.538435145726 | 0.539250409487 |
| market_curvature157_expanded_depth2 | 2026-09-21 | bundesliga | True | 1 | 0 | 0 | 0 | 0.125 | 0.623006901668 | 0.623006901668 |
| market_curvature157_expanded_depth2 | 2026-09-21 | la_liga | True | 0 | 80 | 0.434481870202 | 21 | 0.0344827586207 | 0.555291530509 | 0.561800995872 |
| market_curvature157_expanded_depth2 | 2026-09-21 | la_liga | True | 1 | 40 | 0.439547080954 | 14 | 0.0454545454545 | 0.618973033404 | 0.627754925966 |
| market_curvature157_expanded_depth2 | 2026-09-21 | ligue_1 | True | 0 | 10 | 0.0157194914107 | 0 | 0.125 | 0.670852776112 | 0.670883663913 |
| market_curvature157_expanded_depth2 | 2026-09-21 | ligue_1 | True | 1 | 20 | 0.0438737071636 | 0 | 0.125 | 0.551358652929 | 0.551599265702 |
| market_curvature157_expanded_depth2 | 2026-09-21 | serie_a | True | 0 | 5 | 0.0520599301993 | 2 | 0.1 | 0.724208846112 | 0.724479869745 |
| market_curvature157_expanded_depth2 | 2026-09-21 | serie_a | True | 1 | 0 | 0 | 1 | 0.111111111111 | 0.619885089776 | 0.619885089776 |
| market_curvature157_expanded_depth2 | 2026-10-10 | bundesliga | True | 0 | 40 | 0.0788009447704 | 0 | 0.125 | 0.536603142776 | 0.537379341388 |
| market_curvature157_expanded_depth2 | 2026-10-10 | bundesliga | True | 1 | 80 | 0.0540939538042 | 0 | 0.125 | 0.596415501942 | 0.596781271421 |
| market_curvature157_expanded_depth2 | 2026-10-10 | la_liga | True | 0 | 80 | 0.379272809789 | 24 | 0.03125 | 0.523379376773 | 0.527874622531 |
| market_curvature157_expanded_depth2 | 2026-10-10 | la_liga | True | 1 | 40 | 0.523956290338 | 17 | 0.04 | 0.623310845266 | 0.634292053034 |
| market_curvature157_expanded_depth2 | 2026-10-10 | ligue_1 | True | 0 | 5 | 0.00955860910057 | 2 | 0.1 | 0.715211800824 | 0.715220937525 |
| market_curvature157_expanded_depth2 | 2026-10-10 | ligue_1 | True | 1 | 40 | 0.204569734844 | 1 | 0.111111111111 | 0.555080235915 | 0.559730099961 |
| market_curvature157_expanded_depth2 | 2026-10-10 | premier_league | True | 0 | 80 | 0.257490143482 | 0 | 0.125 | 0.612802455431 | 0.62109010218 |
| market_curvature157_expanded_depth2 | 2026-10-10 | premier_league | True | 1 | 5 | 0.0161468091887 | 0 | 0.125 | 0.549837636395 | 0.549870226326 |
| market_curvature157_expanded_depth2 | 2026-10-10 | serie_a | True | 0 | 5 | 0.00091842448694 | 5 | 0.0769230769231 | 0.690750736491 | 0.690750801376 |
| market_curvature157_expanded_depth2 | 2026-10-10 | serie_a | True | 1 | 20 | 0.141245589059 | 3 | 0.0909090909091 | 0.72446103926 | 0.72627470439 |
| market_curvature157_expanded_depth2 | 2026-10-11 | bundesliga | True | 0 | 40 | 0.0799739011455 | 0 | 0.125 | 0.536075051006 | 0.536874529114 |
| market_curvature157_expanded_depth2 | 2026-10-11 | bundesliga | True | 1 | 80 | 0.101628001247 | 0 | 0.125 | 0.626715605892 | 0.628006637222 |
| market_curvature157_expanded_depth2 | 2026-10-11 | la_liga | True | 0 | 80 | 0.345616175714 | 27 | 0.0285714285714 | 0.501321340108 | 0.504734212706 |
| market_curvature157_expanded_depth2 | 2026-10-11 | la_liga | True | 1 | 40 | 0.781365262099 | 20 | 0.0357142857143 | 0.543954496522 | 0.565759199123 |
| market_curvature157_expanded_depth2 | 2026-10-11 | ligue_1 | True | 0 | 5 | 0.0327340799931 | 8 | 0.0625 | 0.797184587809 | 0.797251557808 |
| market_curvature157_expanded_depth2 | 2026-10-11 | ligue_1 | True | 1 | 40 | 0.219544804627 | 3 | 0.0909090909091 | 0.537690966389 | 0.54207277741 |
| market_curvature157_expanded_depth2 | 2026-10-11 | premier_league | True | 0 | 80 | 0.41825661781 | 5 | 0.0769230769231 | 0.79427139486 | 0.807728210117 |
| market_curvature157_expanded_depth2 | 2026-10-11 | premier_league | True | 1 | 80 | 0.513392487559 | 2 | 0.1 | 0.612377178146 | 0.638734362774 |
| market_curvature157_expanded_depth2 | 2026-10-11 | serie_a | True | 0 | 0 | 0 | 7 | 0.0666666666667 | 0.642988044657 | 0.642988044657 |
| market_curvature157_expanded_depth2 | 2026-10-11 | serie_a | True | 1 | 80 | 0.296566093341 | 5 | 0.0769230769231 | 0.76137459574 | 0.768140091719 |
| market_curvature157_expanded_depth2 | 2026-10-12 | la_liga | True | 0 | 80 | 0.337854292348 | 29 | 0.027027027027 | 0.486388787891 | 0.489473802022 |
| market_curvature157_expanded_depth2 | 2026-10-12 | la_liga | True | 1 | 40 | 0.662091014494 | 22 | 0.0333333333333 | 0.546139239018 | 0.5607513894 |
| market_curvature157_expanded_depth2 | 2026-10-12 | ligue_1 | True | 0 | 5 | 0.018225007555 | 9 | 0.0588235294118 | 0.776799338412 | 0.7768188767 |
| market_curvature157_expanded_depth2 | 2026-10-12 | ligue_1 | True | 1 | 80 | 0.27548431723 | 4 | 0.0833333333333 | 0.483257732148 | 0.489582032902 |
| market_curvature157_expanded_depth2 | 2026-10-12 | serie_a | True | 0 | 0 | 0 | 10 | 0.0555555555556 | 0.547618917154 | 0.547618917154 |
| market_curvature157_expanded_depth2 | 2026-10-12 | serie_a | True | 1 | 80 | 0.331914512578 | 8 | 0.0625 | 0.608697741469 | 0.615583194198 |
| market_curvature157_expanded_depth2 | 2026-10-13 | la_liga | True | 0 | 80 | 0.134724568573 | 32 | 0.025 | 0.542513461849 | 0.542967229583 |
| market_curvature157_expanded_depth2 | 2026-10-13 | la_liga | True | 1 | 40 | 0.620930815707 | 23 | 0.0322580645161 | 0.588074817656 | 0.600512078233 |
| market_curvature157_expanded_depth2 | 2026-10-13 | premier_league | True | 0 | 80 | 0.168836078582 | 9 | 0.0588235294118 | 0.772855407267 | 0.774532208527 |
| market_curvature157_expanded_depth2 | 2026-10-13 | premier_league | True | 1 | 80 | 0.600129285906 | 5 | 0.0769230769231 | 0.536104983755 | 0.563809226816 |
| market_curvature157_expanded_depth2 | 2026-10-13 | serie_a | True | 0 | 5 | 0.00640270803289 | 13 | 0.047619047619 | 0.540122776332 | 0.540124728459 |
| market_curvature157_expanded_depth2 | 2026-10-13 | serie_a | True | 1 | 80 | 0.65434615156 | 10 | 0.0555555555556 | 0.583980554013 | 0.60776771435 |
| market_curvature157_expanded_depth2 | 2026-10-17 | bundesliga | True | 0 | 40 | 0.0489547504923 | 0 | 0.125 | 0.569379357178 | 0.569678928128 |
| market_curvature157_expanded_depth2 | 2026-10-17 | bundesliga | True | 1 | 80 | 0.0743120647776 | 0 | 0.125 | 0.61404077233 | 0.614731057701 |
| market_curvature157_expanded_depth2 | 2026-10-17 | la_liga | True | 0 | 80 | 0.133839618261 | 36 | 0.0227272727273 | 0.518772575339 | 0.519179689962 |
| market_curvature157_expanded_depth2 | 2026-10-17 | la_liga | True | 1 | 80 | 0.444817501461 | 27 | 0.0285714285714 | 0.584257931181 | 0.589911148599 |
| market_curvature157_expanded_depth2 | 2026-10-17 | ligue_1 | True | 0 | 5 | 0.0199322124584 | 11 | 0.0526315789474 | 0.719339979897 | 0.71936089006 |
| market_curvature157_expanded_depth2 | 2026-10-17 | ligue_1 | True | 1 | 80 | 0.235065953931 | 6 | 0.0714285714286 | 0.477955619826 | 0.481902477162 |
| market_curvature157_expanded_depth2 | 2026-10-17 | premier_league | True | 0 | 80 | 0.192669460087 | 10 | 0.0555555555556 | 0.752964264764 | 0.755026571478 |
| market_curvature157_expanded_depth2 | 2026-10-17 | premier_league | True | 1 | 80 | 0.591160869063 | 6 | 0.0714285714286 | 0.5438047397 | 0.568766966351 |
| market_curvature157_expanded_depth2 | 2026-10-17 | serie_a | True | 0 | 0 | 0 | 18 | 0.0384615384615 | 0.570025188981 | 0.570025188981 |
| market_curvature157_expanded_depth2 | 2026-10-17 | serie_a | True | 1 | 80 | 0.49605068498 | 13 | 0.047619047619 | 0.655206917881 | 0.666924359884 |
| market_curvature157_expanded_depth2 | 2026-10-18 | bundesliga | True | 0 | 10 | 0.0279957673 | 5 | 0.0769230769231 | 0.53100458735 | 0.53106487681 |
| market_curvature157_expanded_depth2 | 2026-10-18 | bundesliga | True | 1 | 80 | 0.41212584811 | 4 | 0.0833333333333 | 0.521999157087 | 0.53615313331 |
| market_curvature157_expanded_depth2 | 2026-10-18 | la_liga | True | 0 | 80 | 0.15026701225 | 39 | 0.0212765957447 | 0.529305763156 | 0.529786192411 |
| market_curvature157_expanded_depth2 | 2026-10-18 | la_liga | True | 1 | 80 | 0.256483956585 | 29 | 0.027027027027 | 0.584935546797 | 0.586713493283 |
| market_curvature157_expanded_depth2 | 2026-10-18 | ligue_1 | True | 0 | 0 | 0 | 17 | 0.04 | 0.623742112042 | 0.623742112042 |
| market_curvature157_expanded_depth2 | 2026-10-18 | ligue_1 | True | 1 | 80 | 0.310662102444 | 12 | 0.05 | 0.528086862706 | 0.5329124098 |
| market_curvature157_expanded_depth2 | 2026-10-18 | premier_league | True | 0 | 80 | 0.163362432886 | 15 | 0.0434782608696 | 0.658950214878 | 0.660110531594 |
| market_curvature157_expanded_depth2 | 2026-10-18 | premier_league | True | 1 | 80 | 0.218435419153 | 11 | 0.0526315789474 | 0.657066180385 | 0.659577445245 |
| market_curvature157_expanded_depth2 | 2026-10-18 | serie_a | True | 0 | 5 | 0.015399027647 | 20 | 0.0357142857143 | 0.545221863962 | 0.545230332893 |
| market_curvature157_expanded_depth2 | 2026-10-18 | serie_a | True | 1 | 80 | 0.451624878808 | 15 | 0.0434782608696 | 0.615363474912 | 0.624231519745 |
| market_curvature157_expanded_depth2 | 2026-10-19 | la_liga | True | 0 | 20 | 0.212441828856 | 40 | 0.0208333333333 | 0.519657683359 | 0.520597923581 |
| market_curvature157_expanded_depth2 | 2026-10-19 | la_liga | True | 1 | 80 | 0.25889806183 | 30 | 0.0263157894737 | 0.577023434099 | 0.578787334268 |
| market_curvature157_expanded_depth2 | 2026-10-19 | ligue_1 | True | 0 | 0 | 0 | 18 | 0.0384615384615 | 0.614475310987 | 0.614475310987 |
| market_curvature157_expanded_depth2 | 2026-10-19 | ligue_1 | True | 1 | 80 | 0.266956030215 | 13 | 0.047619047619 | 0.505357137961 | 0.50875073425 |
| market_curvature157_expanded_depth2 | 2026-10-19 | serie_a | True | 0 | 5 | 0.0110862811868 | 21 | 0.0344827586207 | 0.514846209492 | 0.514850447617 |
| market_curvature157_expanded_depth2 | 2026-10-19 | serie_a | True | 1 | 80 | 0.379167614101 | 16 | 0.0416666666667 | 0.636608189342 | 0.642598525991 |
| market_curvature157_expanded_depth2 | 2026-10-20 | la_liga | True | 0 | 80 | 0.122449909644 | 42 | 0.02 | 0.525962288399 | 0.526262168006 |
| market_curvature157_expanded_depth2 | 2026-10-20 | la_liga | True | 1 | 40 | 0.205552536107 | 31 | 0.025641025641 | 0.499669720039 | 0.500753100682 |
| market_curvature157_expanded_depth2 | 2026-10-20 | premier_league | True | 0 | 80 | 0.295187659836 | 20 | 0.0357142857143 | 0.668135783574 | 0.671247774807 |
| market_curvature157_expanded_depth2 | 2026-10-20 | premier_league | True | 1 | 80 | 0.4850181183 | 14 | 0.0454545454545 | 0.651085972612 | 0.661778816934 |
| market_curvature157_expanded_depth2 | 2026-10-20 | serie_a | True | 0 | 5 | 0.113160996224 | 26 | 0.0294117647059 | 0.49324956452 | 0.493626194257 |
| market_curvature157_expanded_depth2 | 2026-10-20 | serie_a | True | 1 | 80 | 0.447377014693 | 20 | 0.0357142857143 | 0.565476301774 | 0.572624380105 |
| market_curvature157_expanded_depth2 | 2026-10-22 | la_liga | True | 0 | 80 | 0.104416116075 | 41 | 0.0204081632653 | 0.560394441309 | 0.560616945907 |
| market_curvature157_expanded_depth2 | 2026-10-22 | la_liga | True | 1 | 80 | 0.158519678998 | 29 | 0.027027027027 | 0.464046396008 | 0.464725544349 |
| market_curvature157_expanded_depth2 | 2026-10-24 | bundesliga | True | 0 | 40 | 0.127050294276 | 8 | 0.0625 | 0.538534959775 | 0.539543820854 |
| market_curvature157_expanded_depth2 | 2026-10-24 | bundesliga | True | 1 | 80 | 0.414482969793 | 6 | 0.0714285714286 | 0.529691112391 | 0.541962264695 |
| market_curvature157_expanded_depth2 | 2026-10-24 | la_liga | True | 0 | 20 | 0.353489167398 | 39 | 0.0212765957447 | 0.540171256571 | 0.5428298649 |
| market_curvature157_expanded_depth2 | 2026-10-24 | la_liga | True | 1 | 80 | 0.067223137144 | 28 | 0.0277777777778 | 0.464092861362 | 0.464218387755 |
| market_curvature157_expanded_depth2 | 2026-10-24 | ligue_1 | True | 0 | 0 | 0 | 20 | 0.0357142857143 | 0.564648667019 | 0.564648667019 |
| market_curvature157_expanded_depth2 | 2026-10-24 | ligue_1 | True | 1 | 80 | 0.490736049911 | 15 | 0.0434782608696 | 0.479580234513 | 0.49005075063 |
| market_curvature157_expanded_depth2 | 2026-10-24 | premier_league | True | 0 | 40 | 0.194667648267 | 25 | 0.030303030303 | 0.649522483431 | 0.650670831712 |
| market_curvature157_expanded_depth2 | 2026-10-24 | premier_league | True | 1 | 80 | 0.574866161632 | 18 | 0.0384615384615 | 0.599042283264 | 0.611752710332 |
| market_curvature157_expanded_depth2 | 2026-10-24 | serie_a | True | 0 | 5 | 0.03918799754 | 28 | 0.0277777777778 | 0.550427115871 | 0.550469774181 |
| market_curvature157_expanded_depth2 | 2026-10-24 | serie_a | True | 1 | 80 | 0.444069301951 | 20 | 0.0357142857143 | 0.563707384402 | 0.570750153864 |
| market_curvature157_expanded_depth2 | 2026-10-25 | bundesliga | True | 0 | 10 | 0.0790805018013 | 9 | 0.0588235294118 | 0.517772935056 | 0.518140801278 |
| market_curvature157_expanded_depth2 | 2026-10-25 | bundesliga | True | 1 | 80 | 0.508191090602 | 7 | 0.0666666666667 | 0.554744893215 | 0.57196210552 |
| market_curvature157_expanded_depth2 | 2026-10-25 | la_liga | True | 0 | 80 | 0.540474070682 | 40 | 0.0208333333333 | 0.553480104498 | 0.559565775771 |
| market_curvature157_expanded_depth2 | 2026-10-25 | la_liga | True | 1 | 80 | 0.382883853005 | 28 | 0.0277777777778 | 0.446586145319 | 0.450658368789 |
| market_curvature157_expanded_depth2 | 2026-10-25 | ligue_1 | True | 0 | 0 | 0 | 26 | 0.0294117647059 | 0.536590515656 | 0.536590515656 |
| market_curvature157_expanded_depth2 | 2026-10-25 | ligue_1 | True | 1 | 80 | 0.557445215335 | 20 | 0.0357142857143 | 0.461572363324 | 0.472670405042 |
| market_curvature157_expanded_depth2 | 2026-10-25 | premier_league | True | 0 | 80 | 0.165021848652 | 29 | 0.027027027027 | 0.664904455705 | 0.665640461395 |
| market_curvature157_expanded_depth2 | 2026-10-25 | premier_league | True | 1 | 80 | 0.436260264361 | 20 | 0.0357142857143 | 0.614727265689 | 0.621524516342 |
| market_curvature157_expanded_depth2 | 2026-10-25 | serie_a | True | 0 | 5 | 0.0893020886667 | 30 | 0.0263157894737 | 0.534272359731 | 0.534482224547 |
| market_curvature157_expanded_depth2 | 2026-10-25 | serie_a | True | 1 | 80 | 0.412603291349 | 22 | 0.0333333333333 | 0.560783322171 | 0.566458038038 |
| market_curvature157_expanded_depth2 | 2026-10-26 | bundesliga | True | 0 | 0 | 0 | 15 | 0.0434782608696 | 0.607757371873 | 0.607757371873 |
| market_curvature157_expanded_depth2 | 2026-10-26 | bundesliga | True | 1 | 80 | 0.543323153717 | 11 | 0.0526315789474 | 0.621503851798 | 0.637040696502 |
| market_curvature157_expanded_depth2 | 2026-10-26 | la_liga | True | 0 | 80 | 0.559659580715 | 41 | 0.0204081632653 | 0.563913959471 | 0.570306180824 |
| market_curvature157_expanded_depth2 | 2026-10-26 | la_liga | True | 1 | 80 | 0.311117358919 | 28 | 0.0277777777778 | 0.421010878686 | 0.423699601214 |
| market_curvature157_expanded_depth2 | 2026-10-26 | ligue_1 | True | 0 | 0 | 0 | 27 | 0.0285714285714 | 0.520428598618 | 0.520428598618 |
| market_curvature157_expanded_depth2 | 2026-10-26 | ligue_1 | True | 1 | 20 | 0.50507311662 | 21 | 0.0344827586207 | 0.47135863984 | 0.480155152017 |
| market_curvature157_expanded_depth2 | 2026-10-26 | premier_league | True | 0 | 80 | 0.0924452308329 | 30 | 0.0263157894737 | 0.657673523048 | 0.657898420961 |
| market_curvature157_expanded_depth2 | 2026-10-26 | premier_league | True | 1 | 80 | 0.455194053785 | 21 | 0.0344827586207 | 0.632108593551 | 0.639253477227 |
| market_curvature157_expanded_depth2 | 2026-10-26 | serie_a | True | 0 | 5 | 0.124300546332 | 32 | 0.025 | 0.521585766553 | 0.521972032199 |
| market_curvature157_expanded_depth2 | 2026-10-26 | serie_a | True | 1 | 80 | 0.645793064212 | 24 | 0.03125 | 0.560809194513 | 0.573841965819 |
| market_curvature157_expanded_depth2 | 2026-10-27 | la_liga | True | 0 | 80 | 0.439264685247 | 39 | 0.0212765957447 | 0.536250448405 | 0.54035584125 |
| market_curvature157_expanded_depth2 | 2026-10-27 | la_liga | True | 1 | 80 | 0.475988789227 | 28 | 0.0277777777778 | 0.427696551414 | 0.433990032732 |
| market_curvature157_expanded_depth2 | 2026-10-28 | serie_a | True | 0 | 5 | 0.145533368658 | 36 | 0.0227272727273 | 0.494345127239 | 0.494826489998 |
| market_curvature157_expanded_depth2 | 2026-10-28 | serie_a | True | 1 | 80 | 0.582250717107 | 28 | 0.0277777777778 | 0.558594525693 | 0.568011633959 |
| market_curvature157_expanded_depth2 | 2026-10-29 | serie_a | True | 0 | 5 | 0.182669964803 | 38 | 0.0217391304348 | 0.484924867042 | 0.485650265217 |
| market_curvature157_expanded_depth2 | 2026-10-29 | serie_a | True | 1 | 80 | 0.409728828734 | 30 | 0.0263157894737 | 0.596632109764 | 0.601049944319 |
| market_curvature157_expanded_depth2 | 2026-10-30 | serie_a | True | 0 | 5 | 0.166512781733 | 40 | 0.0208333333333 | 0.486426531147 | 0.487004166698 |
| market_curvature157_expanded_depth2 | 2026-10-30 | serie_a | True | 1 | 80 | 0.418512869619 | 32 | 0.025 | 0.592279258401 | 0.596658083952 |

新增最高market_curvature157_compact_depth1_round94_25：混淆矩阵[[95, 0, 23], [36, 8, 19], [32, 1, 44]]，平局命中8、误报1。
整日bootstrap：{'method': 'resample_whole_Beijing_days_across_leagues_with_replacement', 'repetitions': 10000, 'seed': 731, 'blocks': 31, 'denominator': 'variable_bootstrap_size_original_evaluation_remains_258', 'accuracy_percentile95_percent': [50.27019800549212, 63.684571016582545], 'accuracy_delta_vs_round94_percentile95_points': [-4.296875, 0.47624743677375175], 'positive_delta_fraction_descriptive_only': 0.0341, 'selection_bias_corrected': False, 'not_future_success_probability': True}。
352次外层独立重拟合，OOF唯一拟合732次；OOF曲率节点核验519442，外层曲率节点核验185320；378方案全量/五联赛/两月3024组指标全部复算。
