# 第145轮：历史验证选择市场残差树训练轮数

真实三盘训练池1433场、完整目标258场；新增最高148/258，历史最高153/258，目标至少168命中。
每个联赛/目标北京日只使用严格此前历史。最后四分之一唯一日期为验证段，同日不跨段；调参训练段至少30且三类齐全、验证段至少30，否则保留market。
58/122维×深度1/2，共用143冻结树实现及参数。历史训练80轮，验证0/5/10/20/40/80轮加权NLL，最低者选定轮数、完全相同选更少轮数；随后完整严格历史按选定轮数重拟合。旧季0.25权重，其余1。验证监督不进入调参树；目标赛果不进入选择或拟合。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_earlystop145_compact_depth1 | 139 | 53.8760 | 0.962010 | 0.570215 | 0.075677 | 6/33 |
| market_earlystop145_compact_depth1_market25 | 139 | 53.8760 | 0.959684 | 0.568946 | 0.066300 | 5/28 |
| market_earlystop145_compact_depth1_round94_25 | 146 | 56.5891 | 0.959251 | 0.568624 | 0.069234 | 6/31 |
| market_earlystop145_compact_depth2 | 144 | 55.8140 | 0.965741 | 0.572436 | 0.077012 | 6/33 |
| market_earlystop145_compact_depth2_market25 | 139 | 53.8760 | 0.960012 | 0.569176 | 0.069263 | 6/28 |
| market_earlystop145_compact_depth2_round94_25 | 148 | 57.3643 | 0.959968 | 0.569041 | 0.069407 | 6/30 |
| market_earlystop145_expanded_depth1 | 138 | 53.4884 | 0.963580 | 0.571860 | 0.051162 | 5/31 |
| market_earlystop145_expanded_depth1_market25 | 139 | 53.8760 | 0.960475 | 0.569397 | 0.084377 | 4/26 |
| market_earlystop145_expanded_depth1_round94_25 | 147 | 56.9767 | 0.959985 | 0.569164 | 0.051072 | 3/28 |
| market_earlystop145_expanded_depth2 | 138 | 53.4884 | 0.963509 | 0.573062 | 0.100185 | 6/32 |
| market_earlystop145_expanded_depth2_market25 | 139 | 53.8760 | 0.959900 | 0.569426 | 0.077701 | 5/27 |
| market_earlystop145_expanded_depth2_round94_25 | 146 | 56.5891 | 0.959934 | 0.569284 | 0.052053 | 6/31 |

## 同设计同深度对固定80轮

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_earlystop145_compact_depth1 | market_tree143_compact_depth1 | 22/11 | 11 | -0.045679 | -0.029573 |
| market_earlystop145_compact_depth1_market25 | market_tree143_compact_depth1_market25 | 4/3 | 1 | -0.004110 | -0.003044 |
| market_earlystop145_compact_depth1_round94_25 | market_tree143_compact_depth1_round94_25 | 8/3 | 5 | -0.006627 | -0.004877 |
| market_earlystop145_compact_depth2 | market_tree143_compact_depth2 | 34/11 | 23 | -0.078890 | -0.050351 |
| market_earlystop145_compact_depth2_market25 | market_tree143_compact_depth2_market25 | 5/6 | -1 | -0.006092 | -0.004557 |
| market_earlystop145_compact_depth2_round94_25 | market_tree143_compact_depth2_round94_25 | 8/4 | 4 | -0.009016 | -0.006856 |
| market_earlystop145_expanded_depth1 | market_tree143_expanded_depth1 | 25/12 | 13 | -0.028376 | -0.019878 |
| market_earlystop145_expanded_depth1_market25 | market_tree143_expanded_depth1_market25 | 2/5 | -3 | -0.000073 | -0.000138 |
| market_earlystop145_expanded_depth1_round94_25 | market_tree143_expanded_depth1_round94_25 | 7/4 | 3 | -0.001501 | -0.001682 |
| market_earlystop145_expanded_depth2 | market_tree143_expanded_depth2 | 27/16 | 11 | -0.051672 | -0.035987 |
| market_earlystop145_expanded_depth2_market25 | market_tree143_expanded_depth2_market25 | 3/6 | -3 | -0.000617 | -0.000530 |
| market_earlystop145_expanded_depth2_round94_25 | market_tree143_expanded_depth2_round94_25 | 7/3 | 4 | -0.001633 | -0.002300 |

## 历史选择诊断

| 模型 | 学习折/88 | 0/5/10/20/40/80轮折数 | 0轮目标 | 资格不足目标 |
|---|---:|---|---:|---:|
| market_earlystop145_compact_depth1 | 88 | 42/21/5/8/7/5 | 128 | 0 |
| market_earlystop145_compact_depth2 | 88 | 39/19/8/16/5/1 | 118 | 0 |
| market_earlystop145_expanded_depth1 | 88 | 41/19/9/15/3/1 | 130 | 0 |
| market_earlystop145_expanded_depth2 | 88 | 48/15/7/14/4/0 | 154 | 0 |

## 各联赛完整分母

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| bundesliga | market_earlystop145_compact_depth1 | 36 | 20 | 1.042330 | 0.626916 | 0.181623 |
| bundesliga | market_earlystop145_compact_depth1_market25 | 36 | 20 | 1.032790 | 0.622260 | 0.151184 |
| bundesliga | market_earlystop145_compact_depth1_round94_25 | 36 | 21 | 1.023334 | 0.616417 | 0.187422 |
| bundesliga | market_earlystop145_compact_depth2 | 36 | 20 | 1.054054 | 0.631526 | 0.183275 |
| bundesliga | market_earlystop145_compact_depth2_market25 | 36 | 20 | 1.034966 | 0.623313 | 0.151627 |
| bundesliga | market_earlystop145_compact_depth2_round94_25 | 36 | 21 | 1.025613 | 0.617523 | 0.187814 |
| bundesliga | market_earlystop145_expanded_depth1 | 36 | 20 | 1.051126 | 0.631612 | 0.180889 |
| bundesliga | market_earlystop145_expanded_depth1_market25 | 36 | 20 | 1.034720 | 0.623049 | 0.206359 |
| bundesliga | market_earlystop145_expanded_depth1_round94_25 | 36 | 21 | 1.025674 | 0.617423 | 0.214768 |
| bundesliga | market_earlystop145_expanded_depth2 | 36 | 20 | 1.029111 | 0.620027 | 0.179351 |
| bundesliga | market_earlystop145_expanded_depth2_market25 | 36 | 20 | 1.029560 | 0.620492 | 0.177933 |
| bundesliga | market_earlystop145_expanded_depth2_round94_25 | 36 | 21 | 1.020187 | 0.614687 | 0.214971 |
| la_liga | market_earlystop145_compact_depth1 | 69 | 37 | 0.935565 | 0.554453 | 0.076030 |
| la_liga | market_earlystop145_compact_depth1_market25 | 69 | 36 | 0.933123 | 0.553437 | 0.148006 |
| la_liga | market_earlystop145_compact_depth1_round94_25 | 69 | 41 | 0.943003 | 0.558249 | 0.088922 |
| la_liga | market_earlystop145_compact_depth2 | 69 | 38 | 0.954115 | 0.567260 | 0.090634 |
| la_liga | market_earlystop145_compact_depth2_market25 | 69 | 36 | 0.936398 | 0.555722 | 0.130790 |
| la_liga | market_earlystop145_compact_depth2_round94_25 | 69 | 41 | 0.947237 | 0.561166 | 0.099343 |
| la_liga | market_earlystop145_expanded_depth1 | 69 | 37 | 0.930093 | 0.552464 | 0.112340 |
| la_liga | market_earlystop145_expanded_depth1_market25 | 69 | 36 | 0.933728 | 0.553647 | 0.172955 |
| la_liga | market_earlystop145_expanded_depth1_round94_25 | 69 | 41 | 0.942491 | 0.558408 | 0.114352 |
| la_liga | market_earlystop145_expanded_depth2 | 69 | 35 | 0.934764 | 0.559416 | 0.103313 |
| la_liga | market_earlystop145_expanded_depth2_market25 | 69 | 36 | 0.933743 | 0.554766 | 0.106758 |
| la_liga | market_earlystop145_expanded_depth2_round94_25 | 69 | 41 | 0.943199 | 0.559716 | 0.078745 |
| ligue_1 | market_earlystop145_compact_depth1 | 43 | 24 | 0.904613 | 0.530459 | 0.191133 |
| ligue_1 | market_earlystop145_compact_depth1_market25 | 43 | 25 | 0.901202 | 0.527162 | 0.128346 |
| ligue_1 | market_earlystop145_compact_depth1_round94_25 | 43 | 25 | 0.914390 | 0.531985 | 0.150916 |
| ligue_1 | market_earlystop145_compact_depth2 | 43 | 26 | 0.894996 | 0.523441 | 0.121149 |
| ligue_1 | market_earlystop145_compact_depth2_market25 | 43 | 25 | 0.898247 | 0.525135 | 0.128160 |
| ligue_1 | market_earlystop145_compact_depth2_round94_25 | 43 | 26 | 0.912151 | 0.530157 | 0.126503 |
| ligue_1 | market_earlystop145_expanded_depth1 | 43 | 24 | 0.908381 | 0.533333 | 0.136946 |
| ligue_1 | market_earlystop145_expanded_depth1_market25 | 43 | 25 | 0.901475 | 0.527249 | 0.173911 |
| ligue_1 | market_earlystop145_expanded_depth1_round94_25 | 43 | 25 | 0.915627 | 0.532801 | 0.149698 |
| ligue_1 | market_earlystop145_expanded_depth2 | 43 | 26 | 0.919569 | 0.541319 | 0.218511 |
| ligue_1 | market_earlystop145_expanded_depth2_market25 | 43 | 25 | 0.902738 | 0.528421 | 0.172804 |
| ligue_1 | market_earlystop145_expanded_depth2_round94_25 | 43 | 25 | 0.919070 | 0.534394 | 0.176512 |
| premier_league | market_earlystop145_compact_depth1 | 50 | 23 | 1.033071 | 0.621264 | 0.109090 |
| premier_league | market_earlystop145_compact_depth1_market25 | 50 | 23 | 1.028113 | 0.618624 | 0.093880 |
| premier_league | market_earlystop145_compact_depth1_round94_25 | 50 | 24 | 1.028475 | 0.620292 | 0.058145 |
| premier_league | market_earlystop145_compact_depth2 | 50 | 24 | 1.032367 | 0.621435 | 0.096552 |
| premier_league | market_earlystop145_compact_depth2_market25 | 50 | 23 | 1.027712 | 0.618514 | 0.093473 |
| premier_league | market_earlystop145_compact_depth2_round94_25 | 50 | 25 | 1.028356 | 0.620258 | 0.079724 |
| premier_league | market_earlystop145_expanded_depth1 | 50 | 22 | 1.025721 | 0.617574 | 0.095539 |
| premier_league | market_earlystop145_expanded_depth1_market25 | 50 | 23 | 1.026216 | 0.617642 | 0.071785 |
| premier_league | market_earlystop145_expanded_depth1_round94_25 | 50 | 25 | 1.026640 | 0.619332 | 0.063488 |
| premier_league | market_earlystop145_expanded_depth2 | 50 | 22 | 1.036882 | 0.623464 | 0.161093 |
| premier_league | market_earlystop145_expanded_depth2_market25 | 50 | 23 | 1.028943 | 0.619057 | 0.094343 |
| premier_league | market_earlystop145_expanded_depth2_round94_25 | 50 | 24 | 1.029039 | 0.620616 | 0.059135 |
| serie_a | market_earlystop145_compact_depth1 | 60 | 35 | 0.926145 | 0.540270 | 0.101577 |
| serie_a | market_earlystop145_compact_depth1_market25 | 60 | 35 | 0.931255 | 0.543339 | 0.101951 |
| serie_a | market_earlystop145_compact_depth1_round94_25 | 60 | 35 | 0.913948 | 0.535080 | 0.103904 |
| serie_a | market_earlystop145_compact_depth2 | 60 | 36 | 0.921303 | 0.537214 | 0.118203 |
| serie_a | market_earlystop145_compact_depth2_market25 | 60 | 35 | 0.930043 | 0.542613 | 0.102411 |
| serie_a | market_earlystop145_compact_depth2_round94_25 | 60 | 35 | 0.912499 | 0.534194 | 0.123492 |
| serie_a | market_earlystop145_expanded_depth1 | 60 | 35 | 0.937337 | 0.547828 | 0.100548 |
| serie_a | market_earlystop145_expanded_depth1_market25 | 60 | 35 | 0.934187 | 0.545320 | 0.101782 |
| serie_a | market_earlystop145_expanded_depth1_round94_25 | 60 | 35 | 0.916934 | 0.536831 | 0.104093 |
| serie_a | market_earlystop145_expanded_depth2 | 60 | 35 | 0.927552 | 0.541325 | 0.092634 |
| serie_a | market_earlystop145_expanded_depth2_market25 | 60 | 35 | 0.931614 | 0.543674 | 0.101582 |
| serie_a | market_earlystop145_expanded_depth2_round94_25 | 60 | 35 | 0.914723 | 0.535274 | 0.103712 |

## 各月完整分母

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| 2026-09 | market_earlystop145_compact_depth1 | 106 | 49 | 1.005327 | 0.602955 | 0.106836 |
| 2026-09 | market_earlystop145_compact_depth1_market25 | 106 | 48 | 1.002823 | 0.600791 | 0.112572 |
| 2026-09 | market_earlystop145_compact_depth1_round94_25 | 106 | 51 | 1.002350 | 0.600002 | 0.095178 |
| 2026-09 | market_earlystop145_compact_depth2 | 106 | 48 | 1.017203 | 0.609394 | 0.115228 |
| 2026-09 | market_earlystop145_compact_depth2_market25 | 106 | 48 | 1.004616 | 0.601858 | 0.105287 |
| 2026-09 | market_earlystop145_compact_depth2_round94_25 | 106 | 51 | 1.004894 | 0.601395 | 0.088128 |
| 2026-09 | market_earlystop145_expanded_depth1 | 106 | 49 | 1.009710 | 0.605953 | 0.081363 |
| 2026-09 | market_earlystop145_expanded_depth1_market25 | 106 | 48 | 1.003949 | 0.601401 | 0.146653 |
| 2026-09 | market_earlystop145_expanded_depth1_round94_25 | 106 | 52 | 1.003666 | 0.600877 | 0.083976 |
| 2026-09 | market_earlystop145_expanded_depth2 | 106 | 49 | 1.002306 | 0.602665 | 0.114739 |
| 2026-09 | market_earlystop145_expanded_depth2_market25 | 106 | 48 | 1.001975 | 0.600621 | 0.125899 |
| 2026-09 | market_earlystop145_expanded_depth2_round94_25 | 106 | 52 | 1.001755 | 0.600044 | 0.074610 |
| 2026-10 | market_earlystop145_compact_depth1 | 152 | 90 | 0.931801 | 0.547383 | 0.070603 |
| 2026-10 | market_earlystop145_compact_depth1_market25 | 152 | 91 | 0.929601 | 0.546738 | 0.078668 |
| 2026-10 | market_earlystop145_compact_depth1_round94_25 | 152 | 95 | 0.929194 | 0.546741 | 0.094131 |
| 2026-10 | market_earlystop145_compact_depth2 | 152 | 96 | 0.929853 | 0.546662 | 0.113829 |
| 2026-10 | market_earlystop145_compact_depth2_market25 | 152 | 91 | 0.928907 | 0.546384 | 0.089507 |
| 2026-10 | market_earlystop145_compact_depth2_round94_25 | 152 | 97 | 0.928637 | 0.546478 | 0.108180 |
| 2026-10 | market_earlystop145_expanded_depth1 | 152 | 89 | 0.931410 | 0.548084 | 0.067499 |
| 2026-10 | market_earlystop145_expanded_depth1_market25 | 152 | 91 | 0.930158 | 0.547079 | 0.079287 |
| 2026-10 | market_earlystop145_expanded_depth1_round94_25 | 152 | 95 | 0.929523 | 0.547049 | 0.094762 |
| 2026-10 | market_earlystop145_expanded_depth2 | 152 | 89 | 0.936454 | 0.552419 | 0.099574 |
| 2026-10 | market_earlystop145_expanded_depth2_market25 | 152 | 91 | 0.930558 | 0.547672 | 0.079371 |
| 2026-10 | market_earlystop145_expanded_depth2_round94_25 | 152 | 94 | 0.930768 | 0.547833 | 0.087944 |

## 独立核验与限制

352次完整模型重拟合；历史选择352组，历史验证检查点2112组；调参结构树84480棵，完整历史结构树9120棵。目标污染352组，验证监督污染调参结构不变352组。
标量检查点概率最大误差2.22e-16，NLL最大误差4.44e-16。
新增最高market_earlystop145_compact_depth2_round94_25整日bootstrap95%描述区间49.7458%至64.6018%；混淆矩阵[[97, 1, 20], [37, 6, 20], [31, 1, 45]]。
234项全量/联赛/月1872组指标独立复算；折内日期分段、六项验证损失、选轮数、0轮和资格不足目标ID、高置信错误及整日bootstrap见风险JSON。
历史段内选择轮数不消除反复查看目标队列的选择偏差；概率未额外独立校准。94只作固定目标融合，不筛样、不拼接联赛赢家，不激活生产。

## 证据文件

- [独立重拟合](file:///Users/bytedance/trae_projects/change_direction_round145_verification_2026-11-01.json)
- [独立指标](file:///Users/bytedance/trae_projects/change_direction_round145_metrics_2026-11-01.json)
- [风险审计](file:///Users/bytedance/trae_projects/change_direction_round145_day_risk_audit_2026-11-01.json)
