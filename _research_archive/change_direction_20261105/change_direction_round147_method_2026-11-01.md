# 第147轮：保留市场平局概率的条件主客趋势残差

真实三盘训练池1433场，完整目标258场、88折。新增最高149/258，继承历史最高153/258；目标至少168/258。
同联赛严格目标北京日前75%日期边界分段，旧季权重0.25。训练80轮、0/5/10/20/40/80检查点；每点保留盘口平局概率，按树条件主客比例分配其余概率。以加权NLL联合选择轮数与[0,1]连续市场收缩权重，完整历史重拟合后重复转换及混合。
四个纯模型及其market25融合精确保留盘口平局概率；round94融合不具备该恒等式。0轮/0权重/资格不足保留全部目标及精确market。候选258项与目标258场是不同分母。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_draw147_compact_depth1 | 138 | 53.4884 | 0.958869 | 0.569936 | 0.034311 | 6/33 |
| market_draw147_compact_depth1_market25 | 138 | 53.4884 | 0.958935 | 0.568664 | 0.074881 | 4/27 |
| market_draw147_compact_depth1_round94_25 | 145 | 56.2016 | 0.958805 | 0.568713 | 0.062735 | 4/28 |
| market_draw147_compact_depth2 | 138 | 53.4884 | 0.953347 | 0.566747 | 0.045196 | 6/31 |
| market_draw147_compact_depth2_market25 | 138 | 53.4884 | 0.957596 | 0.567863 | 0.071889 | 4/26 |
| market_draw147_compact_depth2_round94_25 | 149 | 57.7519 | 0.957235 | 0.567759 | 0.058578 | 4/28 |
| market_draw147_expanded_depth1 | 141 | 54.6512 | 0.955775 | 0.567025 | 0.051203 | 4/31 |
| market_draw147_expanded_depth1_market25 | 140 | 54.2636 | 0.958144 | 0.568013 | 0.093722 | 4/26 |
| market_draw147_expanded_depth1_round94_25 | 146 | 56.5891 | 0.957855 | 0.568016 | 0.074272 | 3/28 |
| market_draw147_expanded_depth2 | 140 | 54.2636 | 0.953402 | 0.566335 | 0.062464 | 7/33 |
| market_draw147_expanded_depth2_market25 | 141 | 54.6512 | 0.957703 | 0.567821 | 0.078633 | 4/26 |
| market_draw147_expanded_depth2_round94_25 | 146 | 56.5891 | 0.957043 | 0.567653 | 0.055216 | 4/30 |

| 模型 | 学习折/88 | 0/5/10/20/40/80折数 | 0权重目标 | 资格不足目标 |
|---|---:|---|---:|---:|
| market_draw147_compact_depth1 | 88 | 27/13/1/9/26/12 | 89 | 0 |
| market_draw147_compact_depth2 | 88 | 25/11/13/14/20/5 | 80 | 0 |
| market_draw147_expanded_depth1 | 88 | 28/5/4/10/11/30 | 91 | 0 |
| market_draw147_expanded_depth2 | 88 | 31/11/12/17/6/11 | 113 | 0 |

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_draw147_compact_depth1 | market_shrink146_compact_depth1 | 3/5 | -2 | -0.005071 | -0.001531 |
| market_draw147_compact_depth1 | market_earlystop145_compact_depth1 | 3/4 | -1 | -0.003141 | -0.000279 |
| market_draw147_compact_depth1_market25 | market_shrink146_compact_depth1_market25 | 0/1 | -1 | -0.001295 | -0.000632 |
| market_draw147_compact_depth1_market25 | market_earlystop145_compact_depth1_market25 | 0/1 | -1 | -0.000749 | -0.000282 |
| market_draw147_compact_depth1_round94_25 | market_shrink146_compact_depth1_round94_25 | 3/2 | 1 | -0.000975 | -0.000267 |
| market_draw147_compact_depth1_round94_25 | market_earlystop145_compact_depth1_round94_25 | 2/3 | -1 | -0.000446 | 0.000089 |
| market_draw147_compact_depth2 | market_shrink146_compact_depth2 | 2/7 | -5 | -0.009300 | -0.004084 |
| market_draw147_compact_depth2 | market_earlystop145_compact_depth2 | 2/8 | -6 | -0.012394 | -0.005689 |
| market_draw147_compact_depth2_market25 | market_shrink146_compact_depth2_market25 | 0/1 | -1 | -0.001876 | -0.001007 |
| market_draw147_compact_depth2_market25 | market_earlystop145_compact_depth2_market25 | 0/1 | -1 | -0.002416 | -0.001313 |
| market_draw147_compact_depth2_round94_25 | market_shrink146_compact_depth2_round94_25 | 4/2 | 2 | -0.002200 | -0.000966 |
| market_draw147_compact_depth2_round94_25 | market_earlystop145_compact_depth2_round94_25 | 3/2 | 1 | -0.002733 | -0.001282 |
| market_draw147_expanded_depth1 | market_shrink146_expanded_depth1 | 5/4 | 1 | -0.006382 | -0.003727 |
| market_draw147_expanded_depth1 | market_earlystop145_expanded_depth1 | 7/4 | 3 | -0.007805 | -0.004835 |
| market_draw147_expanded_depth1_market25 | market_shrink146_expanded_depth1_market25 | 0/1 | -1 | -0.002008 | -0.001156 |
| market_draw147_expanded_depth1_market25 | market_earlystop145_expanded_depth1_market25 | 1/0 | 1 | -0.002331 | -0.001384 |
| market_draw147_expanded_depth1_round94_25 | market_shrink146_expanded_depth1_round94_25 | 1/2 | -1 | -0.001778 | -0.000896 |
| market_draw147_expanded_depth1_round94_25 | market_earlystop145_expanded_depth1_round94_25 | 1/2 | -1 | -0.002130 | -0.001148 |
| market_draw147_expanded_depth2 | market_shrink146_expanded_depth2 | 3/5 | -2 | -0.009212 | -0.005029 |
| market_draw147_expanded_depth2 | market_earlystop145_expanded_depth2 | 7/5 | 2 | -0.010107 | -0.006727 |
| market_draw147_expanded_depth2_market25 | market_shrink146_expanded_depth2_market25 | 0/0 | 0 | -0.002194 | -0.001282 |
| market_draw147_expanded_depth2_market25 | market_earlystop145_expanded_depth2_market25 | 2/0 | 2 | -0.002197 | -0.001605 |
| market_draw147_expanded_depth2_round94_25 | market_shrink146_expanded_depth2_round94_25 | 1/1 | 0 | -0.002719 | -0.001295 |
| market_draw147_expanded_depth2_round94_25 | market_earlystop145_expanded_depth2_round94_25 | 1/1 | 0 | -0.002891 | -0.001631 |

## by_league

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| bundesliga | market_draw147_compact_depth1 | 36 | 20 | 1.031886 | 0.623967 | 0.151074 |
| bundesliga | market_draw147_compact_depth1_market25 | 36 | 20 | 1.030326 | 0.621570 | 0.150887 |
| bundesliga | market_draw147_compact_depth1_round94_25 | 36 | 21 | 1.020945 | 0.615787 | 0.186917 |
| bundesliga | market_draw147_compact_depth2 | 36 | 20 | 1.033986 | 0.626577 | 0.150364 |
| bundesliga | market_draw147_compact_depth2_market25 | 36 | 20 | 1.030787 | 0.622153 | 0.150710 |
| bundesliga | market_draw147_compact_depth2_round94_25 | 36 | 21 | 1.021572 | 0.616499 | 0.186580 |
| bundesliga | market_draw147_expanded_depth1 | 36 | 20 | 1.036932 | 0.624931 | 0.171756 |
| bundesliga | market_draw147_expanded_depth1_market25 | 36 | 20 | 1.031274 | 0.621706 | 0.150941 |
| bundesliga | market_draw147_expanded_depth1_round94_25 | 36 | 21 | 1.021865 | 0.616015 | 0.214836 |
| bundesliga | market_draw147_expanded_depth2 | 36 | 21 | 1.023986 | 0.616931 | 0.232550 |
| bundesliga | market_draw147_expanded_depth2_market25 | 36 | 21 | 1.028305 | 0.619790 | 0.178582 |
| bundesliga | market_draw147_expanded_depth2_round94_25 | 36 | 21 | 1.019094 | 0.614059 | 0.214232 |
| la_liga | market_draw147_compact_depth1 | 69 | 37 | 0.925597 | 0.550391 | 0.096379 |
| la_liga | market_draw147_compact_depth1_market25 | 69 | 35 | 0.931900 | 0.552511 | 0.161416 |
| la_liga | market_draw147_compact_depth1_round94_25 | 69 | 40 | 0.941150 | 0.557497 | 0.107038 |
| la_liga | market_draw147_compact_depth2 | 69 | 35 | 0.915214 | 0.545880 | 0.083910 |
| la_liga | market_draw147_compact_depth2_market25 | 69 | 36 | 0.928663 | 0.550805 | 0.151074 |
| la_liga | market_draw147_compact_depth2_round94_25 | 69 | 42 | 0.938077 | 0.555836 | 0.126100 |
| la_liga | market_draw147_expanded_depth1 | 69 | 37 | 0.922445 | 0.546638 | 0.112794 |
| la_liga | market_draw147_expanded_depth1_market25 | 69 | 37 | 0.932248 | 0.552403 | 0.171565 |
| la_liga | market_draw147_expanded_depth1_round94_25 | 69 | 39 | 0.940392 | 0.556860 | 0.132073 |
| la_liga | market_draw147_expanded_depth2 | 69 | 35 | 0.917094 | 0.544501 | 0.123783 |
| la_liga | market_draw147_expanded_depth2_market25 | 69 | 37 | 0.930530 | 0.551661 | 0.171902 |
| la_liga | market_draw147_expanded_depth2_round94_25 | 69 | 40 | 0.938598 | 0.556072 | 0.113233 |
| ligue_1 | market_draw147_compact_depth1 | 43 | 24 | 0.902802 | 0.532546 | 0.128904 |
| ligue_1 | market_draw147_compact_depth1_market25 | 43 | 25 | 0.898779 | 0.526163 | 0.117654 |
| ligue_1 | market_draw147_compact_depth1_round94_25 | 43 | 25 | 0.914129 | 0.532782 | 0.130179 |
| ligue_1 | market_draw147_compact_depth2 | 43 | 25 | 0.894943 | 0.524351 | 0.119837 |
| ligue_1 | market_draw147_compact_depth2_market25 | 43 | 25 | 0.898139 | 0.525148 | 0.148102 |
| ligue_1 | market_draw147_compact_depth2_round94_25 | 43 | 25 | 0.911529 | 0.530569 | 0.149947 |
| ligue_1 | market_draw147_expanded_depth1 | 43 | 24 | 0.897241 | 0.526945 | 0.122136 |
| ligue_1 | market_draw147_expanded_depth1_market25 | 43 | 25 | 0.896910 | 0.524439 | 0.162290 |
| ligue_1 | market_draw147_expanded_depth1_round94_25 | 43 | 25 | 0.912202 | 0.531352 | 0.174008 |
| ligue_1 | market_draw147_expanded_depth2 | 43 | 25 | 0.899492 | 0.531104 | 0.101640 |
| ligue_1 | market_draw147_expanded_depth2_market25 | 43 | 25 | 0.897722 | 0.525195 | 0.143994 |
| ligue_1 | market_draw147_expanded_depth2_round94_25 | 43 | 25 | 0.911681 | 0.531616 | 0.128127 |
| premier_league | market_draw147_compact_depth1 | 50 | 23 | 1.032528 | 0.621264 | 0.089596 |
| premier_league | market_draw147_compact_depth1_market25 | 50 | 23 | 1.027950 | 0.618632 | 0.118257 |
| premier_league | market_draw147_compact_depth1_round94_25 | 50 | 24 | 1.028349 | 0.620315 | 0.058191 |
| premier_league | market_draw147_compact_depth2 | 50 | 24 | 1.022231 | 0.615533 | 0.135692 |
| premier_league | market_draw147_compact_depth2_market25 | 50 | 23 | 1.025348 | 0.617144 | 0.116644 |
| premier_league | market_draw147_compact_depth2_round94_25 | 50 | 26 | 1.025992 | 0.618923 | 0.067407 |
| premier_league | market_draw147_expanded_depth1 | 50 | 23 | 1.026545 | 0.617779 | 0.117817 |
| premier_league | market_draw147_expanded_depth1_market25 | 50 | 23 | 1.026545 | 0.617779 | 0.117817 |
| premier_league | market_draw147_expanded_depth1_round94_25 | 50 | 25 | 1.026897 | 0.619451 | 0.038420 |
| premier_league | market_draw147_expanded_depth2 | 50 | 23 | 1.027162 | 0.618205 | 0.117949 |
| premier_league | market_draw147_expanded_depth2_market25 | 50 | 23 | 1.026697 | 0.617883 | 0.117850 |
| premier_league | market_draw147_expanded_depth2_round94_25 | 50 | 25 | 1.027020 | 0.619558 | 0.038302 |
| serie_a | market_draw147_compact_depth1 | 60 | 34 | 0.932119 | 0.544016 | 0.121962 |
| serie_a | market_draw147_compact_depth1_market25 | 60 | 35 | 0.932791 | 0.544316 | 0.101803 |
| serie_a | market_draw147_compact_depth1_round94_25 | 60 | 35 | 0.915890 | 0.536116 | 0.117267 |
| serie_a | market_draw147_compact_depth2 | 60 | 34 | 0.933270 | 0.544576 | 0.085042 |
| serie_a | market_draw147_compact_depth2_market25 | 60 | 34 | 0.933106 | 0.544453 | 0.085799 |
| serie_a | market_draw147_compact_depth2_round94_25 | 60 | 35 | 0.916123 | 0.536242 | 0.123763 |
| serie_a | market_draw147_expanded_depth1 | 60 | 37 | 0.928384 | 0.542156 | 0.112494 |
| serie_a | market_draw147_expanded_depth1_market25 | 60 | 35 | 0.930932 | 0.543505 | 0.116909 |
| serie_a | market_draw147_expanded_depth1_round94_25 | 60 | 36 | 0.914714 | 0.535462 | 0.113063 |
| serie_a | market_draw147_expanded_depth2 | 60 | 36 | 0.929976 | 0.543112 | 0.135564 |
| serie_a | market_draw147_expanded_depth2_market25 | 60 | 35 | 0.932084 | 0.544053 | 0.101763 |
| serie_a | market_draw147_expanded_depth2_round94_25 | 60 | 35 | 0.915219 | 0.535697 | 0.086982 |

## by_month

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| 2026-09 | market_draw147_compact_depth1 | 106 | 50 | 1.003325 | 0.601489 | 0.075968 |
| 2026-09 | market_draw147_compact_depth1_market25 | 106 | 47 | 1.001866 | 0.600008 | 0.147627 |
| 2026-09 | market_draw147_compact_depth1_round94_25 | 106 | 51 | 1.002149 | 0.599873 | 0.082574 |
| 2026-09 | market_draw147_compact_depth2 | 106 | 49 | 0.990466 | 0.594183 | 0.084853 |
| 2026-09 | market_draw147_compact_depth2_market25 | 106 | 48 | 0.998419 | 0.598006 | 0.126968 |
| 2026-09 | market_draw147_compact_depth2_round94_25 | 106 | 53 | 0.998683 | 0.597746 | 0.067742 |
| 2026-09 | market_draw147_expanded_depth1 | 106 | 51 | 0.999836 | 0.599070 | 0.085394 |
| 2026-09 | market_draw147_expanded_depth1_market25 | 106 | 49 | 1.001104 | 0.599612 | 0.130899 |
| 2026-09 | market_draw147_expanded_depth1_round94_25 | 106 | 52 | 1.001128 | 0.599275 | 0.085047 |
| 2026-09 | market_draw147_expanded_depth2 | 106 | 49 | 1.000480 | 0.599835 | 0.092473 |
| 2026-09 | market_draw147_expanded_depth2_market25 | 106 | 50 | 1.001441 | 0.599713 | 0.095092 |
| 2026-09 | market_draw147_expanded_depth2_round94_25 | 106 | 52 | 1.001135 | 0.599304 | 0.053472 |
| 2026-10 | market_draw147_compact_depth1 | 152 | 88 | 0.927866 | 0.547932 | 0.071720 |
| 2026-10 | market_draw147_compact_depth1_market25 | 152 | 91 | 0.928996 | 0.546806 | 0.078736 |
| 2026-10 | market_draw147_compact_depth1_round94_25 | 152 | 94 | 0.928579 | 0.546983 | 0.089788 |
| 2026-10 | market_draw147_compact_depth2 | 152 | 89 | 0.927462 | 0.547614 | 0.065494 |
| 2026-10 | market_draw147_compact_depth2_market25 | 152 | 90 | 0.929128 | 0.546843 | 0.073484 |
| 2026-10 | market_draw147_compact_depth2_round94_25 | 152 | 96 | 0.928330 | 0.546847 | 0.101919 |
| 2026-10 | market_draw147_expanded_depth1 | 152 | 90 | 0.925048 | 0.544678 | 0.086841 |
| 2026-10 | market_draw147_expanded_depth1_market25 | 152 | 91 | 0.928186 | 0.545977 | 0.091816 |
| 2026-10 | market_draw147_expanded_depth1_round94_25 | 152 | 94 | 0.927678 | 0.546218 | 0.094520 |
| 2026-10 | market_draw147_expanded_depth2 | 152 | 91 | 0.920571 | 0.542974 | 0.102716 |
| 2026-10 | market_draw147_expanded_depth2_market25 | 152 | 91 | 0.927202 | 0.545581 | 0.084946 |
| 2026-10 | market_draw147_expanded_depth2_round94_25 | 152 | 94 | 0.926295 | 0.545580 | 0.087066 |

352次完整模型重拟合，2112组检查点与收缩最优性检查；目标污染352组，验证监督污染调参树352组。权重最大误差5.33e-14，检查点概率最大误差3.33e-16，转换最大误差2.22e-16，NLL最大误差4.44e-16。
新增最高market_draw147_compact_depth2_round94_25整日bootstrap95%描述区间50.5413%至64.6160%；混淆矩阵[[98, 0, 20], [37, 7, 19], [32, 1, 44]]。
2064组全量/联赛/月指标独立复算。逐折lambda、检查点、分段新季数量及完整目标ID见风险JSON。平局概率与市场完全相同不构成命中率提升；模型仍可能损伤主客排序。反复研究同一队列的选择偏差未校正，没有未触碰留出集，不拼接联赛赢家，不自动激活生产。
