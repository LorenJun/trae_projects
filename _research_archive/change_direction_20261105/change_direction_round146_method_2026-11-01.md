# 第146轮：历史验证联合选择轮数与市场收缩

真实三盘训练池1433场，完整目标258场、88折。新增最高147/258，继承历史最高153/258；目标至少168/258。
同联赛严格目标北京日前分段，训练80轮、六检查点。每点以加权NLL选择[0,1]凸混合权重，端点判定或固定60次二分；联合选轮数与权重后完整历史重拟合。0轮使用精确market，0权重及资格不足保留全部目标。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_shrink146_compact_depth1 | 140 | 54.2636 | 0.963940 | 0.571467 | 0.068844 | 6/33 |
| market_shrink146_compact_depth1_market25 | 139 | 53.8760 | 0.960230 | 0.569296 | 0.067269 | 5/28 |
| market_shrink146_compact_depth1_round94_25 | 144 | 55.8140 | 0.959780 | 0.568980 | 0.078701 | 5/30 |
| market_shrink146_compact_depth2 | 143 | 55.4264 | 0.962647 | 0.570831 | 0.060199 | 6/34 |
| market_shrink146_compact_depth2_market25 | 139 | 53.8760 | 0.959472 | 0.568870 | 0.074038 | 6/28 |
| market_shrink146_compact_depth2_round94_25 | 147 | 56.9767 | 0.959435 | 0.568725 | 0.068628 | 6/30 |
| market_shrink146_expanded_depth1 | 140 | 54.2636 | 0.962157 | 0.570752 | 0.070446 | 5/30 |
| market_shrink146_expanded_depth1_market25 | 141 | 54.6512 | 0.960152 | 0.569169 | 0.072354 | 4/27 |
| market_shrink146_expanded_depth1_round94_25 | 147 | 56.9767 | 0.959633 | 0.568912 | 0.051120 | 3/28 |
| market_shrink146_expanded_depth2 | 142 | 55.0388 | 0.962614 | 0.571364 | 0.071251 | 7/33 |
| market_shrink146_expanded_depth2_market25 | 141 | 54.6512 | 0.959897 | 0.569103 | 0.075488 | 4/26 |
| market_shrink146_expanded_depth2_round94_25 | 146 | 56.5891 | 0.959762 | 0.568948 | 0.058191 | 5/30 |

| 模型 | 学习折/88 | 0/5/10/20/40/80折数 | 0权重目标 | 资格不足目标 |
|---|---:|---|---:|---:|
| market_shrink146_compact_depth1 | 88 | 37/23/5/5/12/6 | 110 | 0 |
| market_shrink146_compact_depth2 | 88 | 24/21/9/23/7/4 | 76 | 0 |
| market_shrink146_expanded_depth1 | 88 | 25/19/11/20/8/5 | 79 | 0 |
| market_shrink146_expanded_depth2 | 88 | 29/12/7/23/10/7 | 97 | 0 |

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_shrink146_compact_depth1 | market_earlystop145_compact_depth1 | 1/0 | 1 | 0.001930 | 0.001252 |
| market_shrink146_compact_depth1 | market_tree143_compact_depth1 | 23/11 | 12 | -0.043749 | -0.028321 |
| market_shrink146_compact_depth1_market25 | market_earlystop145_compact_depth1_market25 | 0/0 | 0 | 0.000546 | 0.000350 |
| market_shrink146_compact_depth1_market25 | market_tree143_compact_depth1_market25 | 4/3 | 1 | -0.003564 | -0.002694 |
| market_shrink146_compact_depth1_round94_25 | market_earlystop145_compact_depth1_round94_25 | 0/2 | -2 | 0.000529 | 0.000356 |
| market_shrink146_compact_depth1_round94_25 | market_tree143_compact_depth1_round94_25 | 6/3 | 3 | -0.006098 | -0.004521 |
| market_shrink146_compact_depth2 | market_earlystop145_compact_depth2 | 0/1 | -1 | -0.003094 | -0.001605 |
| market_shrink146_compact_depth2 | market_tree143_compact_depth2 | 34/12 | 22 | -0.081984 | -0.051956 |
| market_shrink146_compact_depth2_market25 | market_earlystop145_compact_depth2_market25 | 0/0 | 0 | -0.000540 | -0.000306 |
| market_shrink146_compact_depth2_market25 | market_tree143_compact_depth2_market25 | 5/6 | -1 | -0.006632 | -0.004863 |
| market_shrink146_compact_depth2_round94_25 | market_earlystop145_compact_depth2_round94_25 | 0/1 | -1 | -0.000533 | -0.000316 |
| market_shrink146_compact_depth2_round94_25 | market_tree143_compact_depth2_round94_25 | 8/5 | 3 | -0.009549 | -0.007172 |
| market_shrink146_expanded_depth1 | market_earlystop145_expanded_depth1 | 2/0 | 2 | -0.001423 | -0.001108 |
| market_shrink146_expanded_depth1 | market_tree143_expanded_depth1 | 27/12 | 15 | -0.029799 | -0.020986 |
| market_shrink146_expanded_depth1_market25 | market_earlystop145_expanded_depth1_market25 | 2/0 | 2 | -0.000323 | -0.000228 |
| market_shrink146_expanded_depth1_market25 | market_tree143_expanded_depth1_market25 | 3/4 | -1 | -0.000396 | -0.000366 |
| market_shrink146_expanded_depth1_round94_25 | market_earlystop145_expanded_depth1_round94_25 | 0/0 | 0 | -0.000352 | -0.000252 |
| market_shrink146_expanded_depth1_round94_25 | market_tree143_expanded_depth1_round94_25 | 7/4 | 3 | -0.001853 | -0.001934 |
| market_shrink146_expanded_depth2 | market_earlystop145_expanded_depth2 | 5/1 | 4 | -0.000895 | -0.001698 |
| market_shrink146_expanded_depth2 | market_tree143_expanded_depth2 | 27/12 | 15 | -0.052567 | -0.037685 |
| market_shrink146_expanded_depth2_market25 | market_earlystop145_expanded_depth2_market25 | 2/0 | 2 | -0.000003 | -0.000323 |
| market_shrink146_expanded_depth2_market25 | market_tree143_expanded_depth2_market25 | 3/4 | -1 | -0.000620 | -0.000853 |
| market_shrink146_expanded_depth2_round94_25 | market_earlystop145_expanded_depth2_round94_25 | 0/0 | 0 | -0.000172 | -0.000336 |
| market_shrink146_expanded_depth2_round94_25 | market_tree143_expanded_depth2_round94_25 | 7/3 | 4 | -0.001805 | -0.002636 |

## by_league

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| bundesliga | market_shrink146_compact_depth1 | 36 | 20 | 1.042330 | 0.626916 | 0.181623 |
| bundesliga | market_shrink146_compact_depth1_market25 | 36 | 20 | 1.032790 | 0.622260 | 0.151184 |
| bundesliga | market_shrink146_compact_depth1_round94_25 | 36 | 21 | 1.023334 | 0.616417 | 0.187422 |
| bundesliga | market_shrink146_compact_depth2 | 36 | 20 | 1.047403 | 0.628574 | 0.182386 |
| bundesliga | market_shrink146_compact_depth2_market25 | 36 | 20 | 1.033658 | 0.622614 | 0.151405 |
| bundesliga | market_shrink146_compact_depth2_round94_25 | 36 | 21 | 1.024323 | 0.616839 | 0.187675 |
| bundesliga | market_shrink146_expanded_depth1 | 36 | 21 | 1.039767 | 0.623526 | 0.205892 |
| bundesliga | market_shrink146_expanded_depth1_market25 | 36 | 21 | 1.031969 | 0.621163 | 0.205908 |
| bundesliga | market_shrink146_expanded_depth1_round94_25 | 36 | 21 | 1.023035 | 0.615589 | 0.213882 |
| bundesliga | market_shrink146_expanded_depth2 | 36 | 21 | 1.030682 | 0.619722 | 0.204008 |
| bundesliga | market_shrink146_expanded_depth2_market25 | 36 | 21 | 1.029791 | 0.620287 | 0.233262 |
| bundesliga | market_shrink146_expanded_depth2_round94_25 | 36 | 21 | 1.020794 | 0.614747 | 0.213578 |
| la_liga | market_shrink146_compact_depth1 | 69 | 38 | 0.942057 | 0.558428 | 0.063507 |
| la_liga | market_shrink146_compact_depth1_market25 | 69 | 36 | 0.934988 | 0.554578 | 0.152989 |
| la_liga | market_shrink146_compact_depth1_round94_25 | 69 | 39 | 0.944787 | 0.559418 | 0.094862 |
| la_liga | market_shrink146_compact_depth2 | 69 | 38 | 0.946021 | 0.562804 | 0.067483 |
| la_liga | market_shrink146_compact_depth2_market25 | 69 | 36 | 0.934996 | 0.554928 | 0.130949 |
| la_liga | market_shrink146_compact_depth2_round94_25 | 69 | 40 | 0.945590 | 0.560216 | 0.095031 |
| la_liga | market_shrink146_expanded_depth1 | 69 | 38 | 0.928201 | 0.551015 | 0.071026 |
| la_liga | market_shrink146_expanded_depth1_market25 | 69 | 37 | 0.933339 | 0.553400 | 0.158780 |
| la_liga | market_shrink146_expanded_depth1_round94_25 | 69 | 41 | 0.941979 | 0.558040 | 0.114369 |
| la_liga | market_shrink146_expanded_depth2 | 69 | 38 | 0.935177 | 0.556410 | 0.074757 |
| la_liga | market_shrink146_expanded_depth2_market25 | 69 | 37 | 0.934456 | 0.554260 | 0.129459 |
| la_liga | market_shrink146_expanded_depth2_round94_25 | 69 | 41 | 0.943276 | 0.559095 | 0.095084 |
| ligue_1 | market_shrink146_compact_depth1 | 43 | 24 | 0.904613 | 0.530459 | 0.191133 |
| ligue_1 | market_shrink146_compact_depth1_market25 | 43 | 25 | 0.901202 | 0.527162 | 0.128346 |
| ligue_1 | market_shrink146_compact_depth1_round94_25 | 43 | 25 | 0.914390 | 0.531985 | 0.150916 |
| ligue_1 | market_shrink146_compact_depth2 | 43 | 26 | 0.895822 | 0.524014 | 0.121753 |
| ligue_1 | market_shrink146_compact_depth2_market25 | 43 | 25 | 0.898460 | 0.525285 | 0.128288 |
| ligue_1 | market_shrink146_compact_depth2_round94_25 | 43 | 26 | 0.912409 | 0.530360 | 0.126654 |
| ligue_1 | market_shrink146_expanded_depth1 | 43 | 24 | 0.908842 | 0.533683 | 0.137197 |
| ligue_1 | market_shrink146_expanded_depth1_market25 | 43 | 25 | 0.901592 | 0.527338 | 0.173974 |
| ligue_1 | market_shrink146_expanded_depth1_round94_25 | 43 | 25 | 0.915735 | 0.532885 | 0.149761 |
| ligue_1 | market_shrink146_expanded_depth2 | 43 | 26 | 0.911370 | 0.535234 | 0.201115 |
| ligue_1 | market_shrink146_expanded_depth2_market25 | 43 | 25 | 0.901041 | 0.527211 | 0.154467 |
| ligue_1 | market_shrink146_expanded_depth2_round94_25 | 43 | 25 | 0.917124 | 0.533051 | 0.176723 |
| premier_league | market_shrink146_compact_depth1 | 50 | 23 | 1.034625 | 0.622528 | 0.085980 |
| premier_league | market_shrink146_compact_depth1_market25 | 50 | 23 | 1.028488 | 0.618923 | 0.077931 |
| premier_league | market_shrink146_compact_depth1_round94_25 | 50 | 24 | 1.028878 | 0.620586 | 0.058692 |
| premier_league | market_shrink146_compact_depth2 | 50 | 24 | 1.028286 | 0.618968 | 0.094487 |
| premier_league | market_shrink146_compact_depth2_market25 | 50 | 23 | 1.026727 | 0.617903 | 0.117415 |
| premier_league | market_shrink146_compact_depth2_round94_25 | 50 | 25 | 1.027360 | 0.619634 | 0.079935 |
| premier_league | market_shrink146_expanded_depth1 | 50 | 22 | 1.028683 | 0.619132 | 0.110956 |
| premier_league | market_shrink146_expanded_depth1_market25 | 50 | 23 | 1.026954 | 0.618031 | 0.071780 |
| premier_league | market_shrink146_expanded_depth1_round94_25 | 50 | 25 | 1.027310 | 0.619702 | 0.063428 |
| premier_league | market_shrink146_expanded_depth2 | 50 | 22 | 1.036460 | 0.623580 | 0.119591 |
| premier_league | market_shrink146_expanded_depth2_market25 | 50 | 23 | 1.028833 | 0.619060 | 0.094193 |
| premier_league | market_shrink146_expanded_depth2_round94_25 | 50 | 24 | 1.028997 | 0.620681 | 0.059172 |
| serie_a | market_shrink146_compact_depth1 | 60 | 35 | 0.925685 | 0.540031 | 0.101421 |
| serie_a | market_shrink146_compact_depth1_market25 | 60 | 35 | 0.931145 | 0.543282 | 0.101890 |
| serie_a | market_shrink146_compact_depth1_round94_25 | 60 | 35 | 0.913838 | 0.535022 | 0.103897 |
| serie_a | market_shrink146_compact_depth2 | 60 | 35 | 0.924107 | 0.538852 | 0.101810 |
| serie_a | market_shrink146_compact_depth2_market25 | 60 | 35 | 0.930789 | 0.543033 | 0.102141 |
| serie_a | market_shrink146_compact_depth2_round94_25 | 60 | 35 | 0.913523 | 0.534713 | 0.103225 |
| serie_a | market_shrink146_expanded_depth1 | 60 | 35 | 0.937411 | 0.548033 | 0.133890 |
| serie_a | market_shrink146_expanded_depth1_market25 | 60 | 35 | 0.934197 | 0.545365 | 0.101808 |
| serie_a | market_shrink146_expanded_depth1_round94_25 | 60 | 35 | 0.916955 | 0.536903 | 0.097562 |
| serie_a | market_shrink146_expanded_depth2 | 60 | 35 | 0.928513 | 0.541926 | 0.100511 |
| serie_a | market_shrink146_expanded_depth2_market25 | 60 | 35 | 0.931952 | 0.543852 | 0.101773 |
| serie_a | market_shrink146_expanded_depth2_round94_25 | 60 | 35 | 0.914962 | 0.535415 | 0.103634 |

## by_month

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| 2026-09 | market_shrink146_compact_depth1 | 106 | 50 | 1.008650 | 0.605180 | 0.082412 |
| 2026-09 | market_shrink146_compact_depth1_market25 | 106 | 48 | 1.003802 | 0.601411 | 0.122426 |
| 2026-09 | market_shrink146_compact_depth1_round94_25 | 106 | 50 | 1.003311 | 0.600654 | 0.110364 |
| 2026-09 | market_shrink146_compact_depth2 | 106 | 48 | 1.009673 | 0.605058 | 0.088268 |
| 2026-09 | market_shrink146_compact_depth2_market25 | 106 | 48 | 1.003156 | 0.600981 | 0.116557 |
| 2026-09 | market_shrink146_compact_depth2_round94_25 | 106 | 50 | 1.003328 | 0.600471 | 0.097548 |
| 2026-09 | market_shrink146_expanded_depth1 | 106 | 51 | 1.005532 | 0.602830 | 0.093810 |
| 2026-09 | market_shrink146_expanded_depth1_market25 | 106 | 50 | 1.002917 | 0.600673 | 0.118307 |
| 2026-09 | market_shrink146_expanded_depth1_round94_25 | 106 | 52 | 1.002584 | 0.600109 | 0.080251 |
| 2026-09 | market_shrink146_expanded_depth2 | 106 | 52 | 1.002594 | 0.600886 | 0.062637 |
| 2026-09 | market_shrink146_expanded_depth2_market25 | 106 | 50 | 1.002281 | 0.600237 | 0.129594 |
| 2026-09 | market_shrink146_expanded_depth2_round94_25 | 106 | 52 | 1.001910 | 0.599678 | 0.111681 |
| 2026-10 | market_shrink146_compact_depth1 | 152 | 90 | 0.932761 | 0.547957 | 0.073476 |
| 2026-10 | market_shrink146_compact_depth1_market25 | 152 | 91 | 0.929845 | 0.546900 | 0.078884 |
| 2026-10 | market_shrink146_compact_depth1_round94_25 | 152 | 94 | 0.929423 | 0.546891 | 0.087838 |
| 2026-10 | market_shrink146_compact_depth2 | 152 | 95 | 0.929853 | 0.546962 | 0.106860 |
| 2026-10 | market_shrink146_compact_depth2_market25 | 152 | 91 | 0.929009 | 0.546478 | 0.089210 |
| 2026-10 | market_shrink146_compact_depth2_round94_25 | 152 | 97 | 0.928825 | 0.546587 | 0.108156 |
| 2026-10 | market_shrink146_expanded_depth1 | 152 | 89 | 0.931908 | 0.548381 | 0.067834 |
| 2026-10 | market_shrink146_expanded_depth1_market25 | 152 | 91 | 0.930329 | 0.547199 | 0.079302 |
| 2026-10 | market_shrink146_expanded_depth1_round94_25 | 152 | 95 | 0.929679 | 0.547157 | 0.094813 |
| 2026-10 | market_shrink146_expanded_depth2 | 152 | 90 | 0.934733 | 0.550776 | 0.083813 |
| 2026-10 | market_shrink146_expanded_depth2_market25 | 152 | 91 | 0.930340 | 0.547390 | 0.084628 |
| 2026-10 | market_shrink146_expanded_depth2_round94_25 | 152 | 94 | 0.930369 | 0.547518 | 0.088203 |

352次完整模型重拟合，2112组检查点与收缩最优性检查；目标污染352组，验证监督污染调参树352组。权重最大误差9.1e-15，检查点概率最大误差2.22e-16，NLL最大误差4.44e-16。
新增最高market_shrink146_compact_depth2_round94_25整日bootstrap95%描述区间49.3561%至64.3138%；混淆矩阵[[96, 1, 21], [37, 6, 20], [31, 1, 45]]。
1968组全量/联赛/月指标独立复算。逐折lambda、六项检查点、训练与验证新季数量、置信错误及完整目标ID见风险JSON。连续权重增加验证选择自由度；反复研究同一目标队列的选择偏差未校正，没有未触碰留出集或生产激活。
