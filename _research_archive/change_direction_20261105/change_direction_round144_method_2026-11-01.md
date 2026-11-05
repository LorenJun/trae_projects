# 第144轮：历史日期块分离的树结构与近期叶估计

真实三盘训练池1433场、完整目标258场；新增最高148/258，继承历史最高153/258；目标至少168命中。
风险：没有未触碰留出集，多轮搜索选择偏差未校正，历史事后重抓市场仅作研究。
本轮在143流水线运行、尚未查看其真实成绩时预登记。每折完整历史唯一日期的中位位置划分早晚完整日期块，不按目标赛果或历史标签选择界点。
58/122维×深度1/2×结构/估计分离或晚段独立训练。早段结构链完全不读晚段监督；晚段沿早段固定树估计自己的叶更新。晚段对照复用143核心只在同一晚段拟合。
共用80步、学习率0.05、结构叶25、种子143、旧季权重0.25、叶L2分母0.3；晚段估计叶原始行少于10则更新0，保留目标。三类更新去均值，截断[-2,2]。
分离要求早晚各60且各三类齐全，晚段对照沿用至少30且三类齐全；资格不足返回market。减少数据和旧结构失效都可能降低成绩。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_chronotree144_separated_compact_depth1 | 136 | 52.7132 | 0.987942 | 0.589594 | 0.032183 | 7/31 |
| market_chronotree144_separated_compact_depth1_market25 | 140 | 54.2636 | 0.963580 | 0.571799 | 0.091224 | 5/27 |
| market_chronotree144_separated_compact_depth1_round94_25 | 148 | 57.3643 | 0.964775 | 0.572661 | 0.062980 | 4/27 |
| market_chronotree144_separated_compact_depth2 | 134 | 51.9380 | 0.988465 | 0.590553 | 0.047534 | 7/32 |
| market_chronotree144_separated_compact_depth2_market25 | 139 | 53.8760 | 0.962554 | 0.571139 | 0.074722 | 5/28 |
| market_chronotree144_separated_compact_depth2_round94_25 | 148 | 57.3643 | 0.964166 | 0.572384 | 0.074368 | 3/26 |
| market_chronotree144_separated_expanded_depth1 | 136 | 52.7132 | 0.986571 | 0.586911 | 0.040832 | 6/28 |
| market_chronotree144_separated_expanded_depth1_market25 | 141 | 54.6512 | 0.963029 | 0.571189 | 0.056787 | 5/26 |
| market_chronotree144_separated_expanded_depth1_round94_25 | 147 | 56.9767 | 0.963616 | 0.571869 | 0.066114 | 3/26 |
| market_chronotree144_separated_expanded_depth2 | 134 | 51.9380 | 0.989930 | 0.589963 | 0.028149 | 7/32 |
| market_chronotree144_separated_expanded_depth2_market25 | 140 | 54.2636 | 0.962790 | 0.571174 | 0.061756 | 5/28 |
| market_chronotree144_separated_expanded_depth2_round94_25 | 146 | 56.5891 | 0.963652 | 0.571968 | 0.053156 | 5/29 |
| market_chronotree144_late_only_compact_depth1 | 126 | 48.8372 | 1.046027 | 0.619049 | 0.078404 | 11/43 |
| market_chronotree144_late_only_compact_depth1_market25 | 140 | 54.2636 | 0.966864 | 0.573146 | 0.030740 | 5/29 |
| market_chronotree144_late_only_compact_depth1_round94_25 | 142 | 55.0388 | 0.968470 | 0.574941 | 0.028415 | 6/29 |
| market_chronotree144_late_only_compact_depth2 | 118 | 45.7364 | 1.088521 | 0.647111 | 0.140928 | 23/68 |
| market_chronotree144_late_only_compact_depth2_market25 | 139 | 53.8760 | 0.967636 | 0.574719 | 0.037696 | 5/27 |
| market_chronotree144_late_only_compact_depth2_round94_25 | 142 | 55.0388 | 0.969808 | 0.576868 | 0.026333 | 6/29 |
| market_chronotree144_late_only_expanded_depth1 | 132 | 51.1628 | 1.032952 | 0.610245 | 0.079660 | 16/51 |
| market_chronotree144_late_only_expanded_depth1_market25 | 148 | 57.3643 | 0.962956 | 0.570608 | 0.050701 | 5/30 |
| market_chronotree144_late_only_expanded_depth1_round94_25 | 144 | 55.8140 | 0.964600 | 0.572444 | 0.058124 | 6/32 |
| market_chronotree144_late_only_expanded_depth2 | 130 | 50.3876 | 1.065328 | 0.627595 | 0.124186 | 24/67 |
| market_chronotree144_late_only_expanded_depth2_market25 | 147 | 56.9767 | 0.963065 | 0.570576 | 0.047402 | 5/29 |
| market_chronotree144_late_only_expanded_depth2_round94_25 | 143 | 55.4264 | 0.965657 | 0.573121 | 0.040324 | 8/35 |

## 同设计同深度分离对晚段训练

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_chronotree144_separated_compact_depth1 | market_chronotree144_late_only_compact_depth1 | 29/19 | 10 | -0.058085 | -0.029455 |
| market_chronotree144_separated_compact_depth1_market25 | market_chronotree144_late_only_compact_depth1_market25 | 4/4 | 0 | -0.003284 | -0.001347 |
| market_chronotree144_separated_compact_depth1_round94_25 | market_chronotree144_late_only_compact_depth1_round94_25 | 11/5 | 6 | -0.003695 | -0.002280 |
| market_chronotree144_separated_compact_depth2 | market_chronotree144_late_only_compact_depth2 | 36/20 | 16 | -0.100056 | -0.056558 |
| market_chronotree144_separated_compact_depth2_market25 | market_chronotree144_late_only_compact_depth2_market25 | 5/5 | 0 | -0.005082 | -0.003580 |
| market_chronotree144_separated_compact_depth2_round94_25 | market_chronotree144_late_only_compact_depth2_round94_25 | 12/6 | 6 | -0.005642 | -0.004484 |
| market_chronotree144_separated_expanded_depth1 | market_chronotree144_late_only_expanded_depth1 | 24/20 | 4 | -0.046381 | -0.023334 |
| market_chronotree144_separated_expanded_depth1_market25 | market_chronotree144_late_only_expanded_depth1_market25 | 2/9 | -7 | 0.000073 | 0.000581 |
| market_chronotree144_separated_expanded_depth1_round94_25 | market_chronotree144_late_only_expanded_depth1_round94_25 | 10/7 | 3 | -0.000984 | -0.000575 |
| market_chronotree144_separated_expanded_depth2 | market_chronotree144_late_only_expanded_depth2 | 26/22 | 4 | -0.075398 | -0.037632 |
| market_chronotree144_separated_expanded_depth2_market25 | market_chronotree144_late_only_expanded_depth2_market25 | 5/12 | -7 | -0.000275 | 0.000598 |
| market_chronotree144_separated_expanded_depth2_round94_25 | market_chronotree144_late_only_expanded_depth2_round94_25 | 10/7 | 3 | -0.002005 | -0.001153 |

## 同设计同深度对143全历史

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_chronotree144_separated_compact_depth1 | market_tree143_compact_depth1 | 24/16 | 8 | -0.019747 | -0.010194 |
| market_chronotree144_late_only_compact_depth1 | market_tree143_compact_depth1 | 16/18 | -2 | 0.038338 | 0.019261 |
| market_chronotree144_separated_compact_depth1_market25 | market_tree143_compact_depth1_market25 | 5/3 | 2 | -0.000214 | -0.000191 |
| market_chronotree144_late_only_compact_depth1_market25 | market_tree143_compact_depth1_market25 | 4/2 | 2 | 0.003070 | 0.001156 |
| market_chronotree144_separated_compact_depth1_round94_25 | market_tree143_compact_depth1_round94_25 | 9/2 | 7 | -0.001103 | -0.000840 |
| market_chronotree144_late_only_compact_depth1_round94_25 | market_tree143_compact_depth1_round94_25 | 7/6 | 1 | 0.002592 | 0.001440 |
| market_chronotree144_separated_compact_depth2 | market_tree143_compact_depth2 | 31/18 | 13 | -0.056166 | -0.032234 |
| market_chronotree144_late_only_compact_depth2 | market_tree143_compact_depth2 | 20/23 | -3 | 0.043890 | 0.024324 |
| market_chronotree144_separated_compact_depth2_market25 | market_tree143_compact_depth2_market25 | 5/6 | -1 | -0.003550 | -0.002594 |
| market_chronotree144_late_only_compact_depth2_market25 | market_tree143_compact_depth2_market25 | 4/5 | -1 | 0.001532 | 0.000986 |
| market_chronotree144_separated_compact_depth2_round94_25 | market_tree143_compact_depth2_round94_25 | 10/6 | 4 | -0.004818 | -0.003513 |
| market_chronotree144_late_only_compact_depth2_round94_25 | market_tree143_compact_depth2_round94_25 | 6/8 | -2 | 0.000824 | 0.000971 |
| market_chronotree144_separated_expanded_depth1 | market_tree143_expanded_depth1 | 27/16 | 11 | -0.005385 | -0.004827 |
| market_chronotree144_late_only_expanded_depth1 | market_tree143_expanded_depth1 | 28/21 | 7 | 0.040996 | 0.018507 |
| market_chronotree144_separated_expanded_depth1_market25 | market_tree143_expanded_depth1_market25 | 4/5 | -1 | 0.002481 | 0.001654 |
| market_chronotree144_late_only_expanded_depth1_market25 | market_tree143_expanded_depth1_market25 | 6/0 | 6 | 0.002408 | 0.001073 |
| market_chronotree144_separated_expanded_depth1_round94_25 | market_tree143_expanded_depth1_round94_25 | 7/4 | 3 | 0.002130 | 0.001023 |
| market_chronotree144_late_only_expanded_depth1_round94_25 | market_tree143_expanded_depth1_round94_25 | 7/7 | 0 | 0.003114 | 0.001598 |
| market_chronotree144_separated_expanded_depth2 | market_tree143_expanded_depth2 | 21/14 | 7 | -0.025251 | -0.019086 |
| market_chronotree144_late_only_expanded_depth2 | market_tree143_expanded_depth2 | 26/23 | 3 | 0.050147 | 0.018546 |
| market_chronotree144_separated_expanded_depth2_market25 | market_tree143_expanded_depth2_market25 | 4/6 | -2 | 0.002273 | 0.001218 |
| market_chronotree144_late_only_expanded_depth2_market25 | market_tree143_expanded_depth2_market25 | 8/3 | 5 | 0.002548 | 0.000620 |
| market_chronotree144_separated_expanded_depth2_round94_25 | market_tree143_expanded_depth2_round94_25 | 7/3 | 4 | 0.002085 | 0.000384 |
| market_chronotree144_late_only_expanded_depth2_round94_25 | market_tree143_expanded_depth2_round94_25 | 7/6 | 1 | 0.004090 | 0.001537 |

## 各联赛完整分母

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| bundesliga | market_chronotree144_separated_compact_depth1 | 36 | 17 | 1.093535 | 0.661794 | 0.183018 |
| bundesliga | market_chronotree144_separated_compact_depth1_market25 | 36 | 20 | 1.043034 | 0.629264 | 0.197218 |
| bundesliga | market_chronotree144_separated_compact_depth1_round94_25 | 36 | 21 | 1.034286 | 0.624253 | 0.208329 |
| bundesliga | market_chronotree144_separated_compact_depth2 | 36 | 17 | 1.085747 | 0.655910 | 0.173145 |
| bundesliga | market_chronotree144_separated_compact_depth2_market25 | 36 | 20 | 1.039462 | 0.627239 | 0.168328 |
| bundesliga | market_chronotree144_separated_compact_depth2_round94_25 | 36 | 21 | 1.029959 | 0.622469 | 0.213696 |
| bundesliga | market_chronotree144_separated_expanded_depth1 | 36 | 18 | 1.098246 | 0.661475 | 0.171642 |
| bundesliga | market_chronotree144_separated_expanded_depth1_market25 | 36 | 21 | 1.045159 | 0.629801 | 0.215704 |
| bundesliga | market_chronotree144_separated_expanded_depth1_round94_25 | 36 | 21 | 1.035729 | 0.624457 | 0.180399 |
| bundesliga | market_chronotree144_separated_expanded_depth2 | 36 | 18 | 1.130591 | 0.686265 | 0.266876 |
| bundesliga | market_chronotree144_separated_expanded_depth2_market25 | 36 | 20 | 1.051522 | 0.635046 | 0.216340 |
| bundesliga | market_chronotree144_separated_expanded_depth2_round94_25 | 36 | 21 | 1.041536 | 0.629848 | 0.265314 |
| bundesliga | market_chronotree144_late_only_compact_depth1 | 36 | 12 | 1.190901 | 0.731409 | 0.251361 |
| bundesliga | market_chronotree144_late_only_compact_depth1_market25 | 36 | 20 | 1.057926 | 0.639976 | 0.171425 |
| bundesliga | market_chronotree144_late_only_compact_depth1_round94_25 | 36 | 19 | 1.048705 | 0.635776 | 0.155655 |
| bundesliga | market_chronotree144_late_only_compact_depth2 | 36 | 12 | 1.251884 | 0.771549 | 0.283348 |
| bundesliga | market_chronotree144_late_only_compact_depth2_market25 | 36 | 19 | 1.063318 | 0.646727 | 0.177543 |
| bundesliga | market_chronotree144_late_only_compact_depth2_round94_25 | 36 | 19 | 1.054062 | 0.642798 | 0.167208 |
| bundesliga | market_chronotree144_late_only_expanded_depth1 | 36 | 16 | 1.055012 | 0.635386 | 0.204083 |
| bundesliga | market_chronotree144_late_only_expanded_depth1_market25 | 36 | 22 | 1.023686 | 0.614978 | 0.224661 |
| bundesliga | market_chronotree144_late_only_expanded_depth1_round94_25 | 36 | 21 | 1.012800 | 0.610038 | 0.165700 |
| bundesliga | market_chronotree144_late_only_expanded_depth2 | 36 | 17 | 1.097690 | 0.667442 | 0.288659 |
| bundesliga | market_chronotree144_late_only_expanded_depth2_market25 | 36 | 20 | 1.029987 | 0.619664 | 0.219365 |
| bundesliga | market_chronotree144_late_only_expanded_depth2_round94_25 | 36 | 20 | 1.020860 | 0.615615 | 0.112299 |
| la_liga | market_chronotree144_separated_compact_depth1 | 69 | 35 | 0.946735 | 0.564319 | 0.100113 |
| la_liga | market_chronotree144_separated_compact_depth1_market25 | 69 | 37 | 0.936285 | 0.555774 | 0.107978 |
| la_liga | market_chronotree144_separated_compact_depth1_round94_25 | 69 | 40 | 0.945769 | 0.560452 | 0.095409 |
| la_liga | market_chronotree144_separated_compact_depth2 | 69 | 38 | 0.940007 | 0.559422 | 0.070884 |
| la_liga | market_chronotree144_separated_compact_depth2_market25 | 69 | 37 | 0.932896 | 0.553766 | 0.099891 |
| la_liga | market_chronotree144_separated_compact_depth2_round94_25 | 69 | 41 | 0.944021 | 0.559135 | 0.109377 |
| la_liga | market_chronotree144_separated_expanded_depth1 | 69 | 37 | 0.942311 | 0.558786 | 0.040515 |
| la_liga | market_chronotree144_separated_expanded_depth1_market25 | 69 | 38 | 0.934652 | 0.554272 | 0.044414 |
| la_liga | market_chronotree144_separated_expanded_depth1_round94_25 | 69 | 40 | 0.944597 | 0.559495 | 0.106109 |
| la_liga | market_chronotree144_separated_expanded_depth2 | 69 | 38 | 0.932172 | 0.554108 | 0.125733 |
| la_liga | market_chronotree144_separated_expanded_depth2_market25 | 69 | 37 | 0.931382 | 0.552585 | 0.065755 |
| la_liga | market_chronotree144_separated_expanded_depth2_round94_25 | 69 | 41 | 0.942465 | 0.558151 | 0.078892 |
| la_liga | market_chronotree144_late_only_compact_depth1 | 69 | 36 | 1.002599 | 0.590439 | 0.087849 |
| la_liga | market_chronotree144_late_only_compact_depth1_market25 | 69 | 36 | 0.937157 | 0.555753 | 0.061937 |
| la_liga | market_chronotree144_late_only_compact_depth1_round94_25 | 69 | 38 | 0.947276 | 0.561329 | 0.058628 |
| la_liga | market_chronotree144_late_only_compact_depth2 | 69 | 32 | 1.038183 | 0.616920 | 0.196619 |
| la_liga | market_chronotree144_late_only_compact_depth2_market25 | 69 | 37 | 0.936119 | 0.556019 | 0.112219 |
| la_liga | market_chronotree144_late_only_compact_depth2_round94_25 | 69 | 37 | 0.947842 | 0.562058 | 0.052032 |
| la_liga | market_chronotree144_late_only_expanded_depth1 | 69 | 38 | 0.993199 | 0.578540 | 0.060503 |
| la_liga | market_chronotree144_late_only_expanded_depth1_market25 | 69 | 40 | 0.933191 | 0.552451 | 0.097358 |
| la_liga | market_chronotree144_late_only_expanded_depth1_round94_25 | 69 | 38 | 0.943797 | 0.558760 | 0.056536 |
| la_liga | market_chronotree144_late_only_expanded_depth2 | 69 | 38 | 1.015898 | 0.590711 | 0.091826 |
| la_liga | market_chronotree144_late_only_expanded_depth2_market25 | 69 | 39 | 0.928367 | 0.549711 | 0.076796 |
| la_liga | market_chronotree144_late_only_expanded_depth2_round94_25 | 69 | 39 | 0.939712 | 0.556918 | 0.081777 |
| ligue_1 | market_chronotree144_separated_compact_depth1 | 43 | 27 | 0.905874 | 0.543739 | 0.109382 |
| ligue_1 | market_chronotree144_separated_compact_depth1_market25 | 43 | 26 | 0.897505 | 0.525898 | 0.149807 |
| ligue_1 | market_chronotree144_separated_compact_depth1_round94_25 | 43 | 28 | 0.915586 | 0.534284 | 0.153672 |
| ligue_1 | market_chronotree144_separated_compact_depth2 | 43 | 25 | 0.903149 | 0.543970 | 0.118481 |
| ligue_1 | market_chronotree144_separated_compact_depth2_market25 | 43 | 25 | 0.896643 | 0.525000 | 0.141609 |
| ligue_1 | market_chronotree144_separated_compact_depth2_round94_25 | 43 | 28 | 0.914473 | 0.533429 | 0.163337 |
| ligue_1 | market_chronotree144_separated_expanded_depth1 | 43 | 27 | 0.902343 | 0.540316 | 0.129043 |
| ligue_1 | market_chronotree144_separated_expanded_depth1_market25 | 43 | 26 | 0.896493 | 0.525234 | 0.124730 |
| ligue_1 | market_chronotree144_separated_expanded_depth1_round94_25 | 43 | 26 | 0.913509 | 0.533075 | 0.234449 |
| ligue_1 | market_chronotree144_separated_expanded_depth2 | 43 | 26 | 0.899227 | 0.540081 | 0.099666 |
| ligue_1 | market_chronotree144_separated_expanded_depth2_market25 | 43 | 26 | 0.895403 | 0.524410 | 0.122757 |
| ligue_1 | market_chronotree144_separated_expanded_depth2_round94_25 | 43 | 27 | 0.912359 | 0.532133 | 0.167523 |
| ligue_1 | market_chronotree144_late_only_compact_depth1 | 43 | 20 | 1.016950 | 0.606926 | 0.129901 |
| ligue_1 | market_chronotree144_late_only_compact_depth1_market25 | 43 | 25 | 0.913437 | 0.534731 | 0.130040 |
| ligue_1 | market_chronotree144_late_only_compact_depth1_round94_25 | 43 | 25 | 0.934268 | 0.545008 | 0.122095 |
| ligue_1 | market_chronotree144_late_only_compact_depth2 | 43 | 20 | 1.050628 | 0.629060 | 0.167267 |
| ligue_1 | market_chronotree144_late_only_compact_depth2_market25 | 43 | 25 | 0.917004 | 0.537633 | 0.130153 |
| ligue_1 | market_chronotree144_late_only_compact_depth2_round94_25 | 43 | 24 | 0.937096 | 0.547671 | 0.166083 |
| ligue_1 | market_chronotree144_late_only_expanded_depth1 | 43 | 22 | 0.989062 | 0.584779 | 0.164933 |
| ligue_1 | market_chronotree144_late_only_expanded_depth1_market25 | 43 | 27 | 0.902483 | 0.527837 | 0.120156 |
| ligue_1 | market_chronotree144_late_only_expanded_depth1_round94_25 | 43 | 27 | 0.925543 | 0.538829 | 0.185254 |
| ligue_1 | market_chronotree144_late_only_expanded_depth2 | 43 | 20 | 1.035200 | 0.612022 | 0.159244 |
| ligue_1 | market_chronotree144_late_only_expanded_depth2_market25 | 43 | 26 | 0.907692 | 0.531487 | 0.123671 |
| ligue_1 | market_chronotree144_late_only_expanded_depth2_round94_25 | 43 | 27 | 0.930565 | 0.541610 | 0.100875 |
| premier_league | market_chronotree144_separated_compact_depth1 | 50 | 23 | 1.071771 | 0.645699 | 0.086885 |
| premier_league | market_chronotree144_separated_compact_depth1_market25 | 50 | 23 | 1.033735 | 0.622138 | 0.106922 |
| premier_league | market_chronotree144_separated_compact_depth1_round94_25 | 50 | 25 | 1.035000 | 0.624657 | 0.031046 |
| premier_league | market_chronotree144_separated_compact_depth2 | 50 | 19 | 1.089178 | 0.657589 | 0.123143 |
| premier_league | market_chronotree144_separated_compact_depth2_market25 | 50 | 23 | 1.036287 | 0.623714 | 0.077477 |
| premier_league | market_chronotree144_separated_compact_depth2_round94_25 | 50 | 23 | 1.037776 | 0.626460 | 0.027714 |
| premier_league | market_chronotree144_separated_expanded_depth1 | 50 | 22 | 1.045778 | 0.626094 | 0.116393 |
| premier_league | market_chronotree144_separated_expanded_depth1_market25 | 50 | 22 | 1.026298 | 0.617016 | 0.112124 |
| premier_league | market_chronotree144_separated_expanded_depth1_round94_25 | 50 | 25 | 1.027280 | 0.619131 | 0.057577 |
| premier_league | market_chronotree144_separated_expanded_depth2 | 50 | 19 | 1.041238 | 0.621996 | 0.185816 |
| premier_league | market_chronotree144_separated_expanded_depth2_market25 | 50 | 23 | 1.023564 | 0.615168 | 0.080997 |
| premier_league | market_chronotree144_separated_expanded_depth2_round94_25 | 50 | 23 | 1.024303 | 0.617018 | 0.062589 |
| premier_league | market_chronotree144_late_only_compact_depth1 | 50 | 22 | 1.156850 | 0.682414 | 0.107444 |
| premier_league | market_chronotree144_late_only_compact_depth1_market25 | 50 | 23 | 1.041822 | 0.626023 | 0.064077 |
| premier_league | market_chronotree144_late_only_compact_depth1_round94_25 | 50 | 26 | 1.041466 | 0.627199 | 0.068737 |
| premier_league | market_chronotree144_late_only_compact_depth2 | 50 | 20 | 1.172673 | 0.691334 | 0.159335 |
| premier_league | market_chronotree144_late_only_compact_depth2_market25 | 50 | 22 | 1.034120 | 0.621820 | 0.061969 |
| premier_league | market_chronotree144_late_only_compact_depth2_round94_25 | 50 | 26 | 1.033112 | 0.622655 | 0.066578 |
| premier_league | market_chronotree144_late_only_expanded_depth1 | 50 | 21 | 1.149862 | 0.688409 | 0.187912 |
| premier_league | market_chronotree144_late_only_expanded_depth1_market25 | 50 | 23 | 1.042592 | 0.627498 | 0.078368 |
| premier_league | market_chronotree144_late_only_expanded_depth1_round94_25 | 50 | 23 | 1.042796 | 0.629481 | 0.077143 |
| premier_league | market_chronotree144_late_only_expanded_depth2 | 50 | 23 | 1.173252 | 0.700840 | 0.127379 |
| premier_league | market_chronotree144_late_only_expanded_depth2_market25 | 50 | 24 | 1.042159 | 0.627109 | 0.147601 |
| premier_league | market_chronotree144_late_only_expanded_depth2_round94_25 | 50 | 23 | 1.042286 | 0.629505 | 0.091288 |
| serie_a | market_chronotree144_separated_compact_depth1 | 60 | 34 | 0.960932 | 0.561449 | 0.079871 |
| serie_a | market_chronotree144_separated_compact_depth1_market25 | 60 | 34 | 0.936188 | 0.546697 | 0.106434 |
| serie_a | market_chronotree144_separated_compact_depth1_round94_25 | 60 | 34 | 0.921655 | 0.539918 | 0.091211 |
| serie_a | market_chronotree144_separated_compact_depth2 | 60 | 35 | 0.963040 | 0.564660 | 0.122517 |
| serie_a | market_chronotree144_separated_compact_depth2_market25 | 60 | 34 | 0.936310 | 0.546713 | 0.138376 |
| serie_a | market_chronotree144_separated_compact_depth2_round94_25 | 60 | 35 | 0.922129 | 0.540422 | 0.069808 |
| serie_a | market_chronotree144_separated_expanded_depth1 | 60 | 32 | 0.981491 | 0.575257 | 0.093683 |
| serie_a | market_chronotree144_separated_expanded_depth1_market25 | 60 | 34 | 0.941344 | 0.550223 | 0.101209 |
| serie_a | market_chronotree144_separated_expanded_depth1_round94_25 | 60 | 35 | 0.925077 | 0.542962 | 0.081619 |
| serie_a | market_chronotree144_separated_expanded_depth2 | 60 | 33 | 0.994203 | 0.582469 | 0.090027 |
| serie_a | market_chronotree144_separated_expanded_depth2_market25 | 60 | 34 | 0.943319 | 0.551083 | 0.128685 |
| serie_a | market_chronotree144_separated_expanded_depth2_round94_25 | 60 | 34 | 0.927505 | 0.544136 | 0.063862 |
| serie_a | market_chronotree144_late_only_compact_depth1 | 60 | 36 | 0.937532 | 0.540419 | 0.106548 |
| serie_a | market_chronotree144_late_only_compact_depth1_market25 | 60 | 36 | 0.922216 | 0.536516 | 0.068895 |
| serie_a | market_chronotree144_late_only_compact_depth1_round94_25 | 60 | 34 | 0.908382 | 0.531996 | 0.100397 |
| serie_a | market_chronotree144_late_only_compact_depth2 | 60 | 34 | 1.005423 | 0.583250 | 0.144680 |
| serie_a | market_chronotree144_late_only_compact_depth2_market25 | 60 | 36 | 0.927353 | 0.540349 | 0.138685 |
| serie_a | market_chronotree144_late_only_compact_depth2_round94_25 | 60 | 36 | 0.915208 | 0.537110 | 0.061201 |
| serie_a | market_chronotree144_late_only_expanded_depth1 | 60 | 35 | 0.999460 | 0.584734 | 0.083784 |
| serie_a | market_chronotree144_late_only_expanded_depth1_market25 | 60 | 36 | 0.937722 | 0.548110 | 0.131776 |
| serie_a | market_chronotree144_late_only_expanded_depth1_round94_25 | 60 | 35 | 0.922432 | 0.542186 | 0.098967 |
| serie_a | market_chronotree144_late_only_expanded_depth2 | 60 | 32 | 1.034410 | 0.596228 | 0.130727 |
| serie_a | market_chronotree144_late_only_expanded_depth2_market25 | 60 | 38 | 0.936588 | 0.546020 | 0.128501 |
| serie_a | market_chronotree144_late_only_expanded_depth2_round94_25 | 60 | 34 | 0.923662 | 0.541856 | 0.131277 |

## 各月完整分母

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| 2026-09 | market_chronotree144_separated_compact_depth1 | 106 | 49 | 1.036851 | 0.625337 | 0.081036 |
| 2026-09 | market_chronotree144_separated_compact_depth1_market25 | 106 | 50 | 1.007162 | 0.603948 | 0.108470 |
| 2026-09 | market_chronotree144_separated_compact_depth1_round94_25 | 106 | 53 | 1.008056 | 0.603924 | 0.056808 |
| 2026-09 | market_chronotree144_separated_compact_depth2 | 106 | 47 | 1.043977 | 0.629771 | 0.094198 |
| 2026-09 | market_chronotree144_separated_compact_depth2_market25 | 106 | 48 | 1.007493 | 0.604170 | 0.094752 |
| 2026-09 | market_chronotree144_separated_compact_depth2_round94_25 | 106 | 54 | 1.008885 | 0.604434 | 0.079154 |
| 2026-09 | market_chronotree144_separated_expanded_depth1 | 106 | 49 | 1.051610 | 0.631755 | 0.067634 |
| 2026-09 | market_chronotree144_separated_expanded_depth1_market25 | 106 | 51 | 1.010145 | 0.605493 | 0.073866 |
| 2026-09 | market_chronotree144_separated_expanded_depth1_round94_25 | 106 | 51 | 1.010962 | 0.605591 | 0.082409 |
| 2026-09 | market_chronotree144_separated_expanded_depth2 | 106 | 47 | 1.056229 | 0.637232 | 0.082188 |
| 2026-09 | market_chronotree144_separated_expanded_depth2_market25 | 106 | 50 | 1.010659 | 0.606466 | 0.097650 |
| 2026-09 | market_chronotree144_separated_expanded_depth2_round94_25 | 106 | 52 | 1.012044 | 0.606674 | 0.049203 |
| 2026-09 | market_chronotree144_late_only_compact_depth1 | 106 | 46 | 1.112216 | 0.664215 | 0.120786 |
| 2026-09 | market_chronotree144_late_only_compact_depth1_market25 | 106 | 49 | 1.012179 | 0.605487 | 0.072963 |
| 2026-09 | market_chronotree144_late_only_compact_depth1_round94_25 | 106 | 53 | 1.014587 | 0.607496 | 0.057824 |
| 2026-09 | market_chronotree144_late_only_compact_depth2 | 106 | 45 | 1.133573 | 0.680354 | 0.168276 |
| 2026-09 | market_chronotree144_late_only_compact_depth2_market25 | 106 | 51 | 1.006529 | 0.603695 | 0.048207 |
| 2026-09 | market_chronotree144_late_only_compact_depth2_round94_25 | 106 | 52 | 1.009979 | 0.606067 | 0.031757 |
| 2026-09 | market_chronotree144_late_only_expanded_depth1 | 106 | 49 | 1.104065 | 0.651943 | 0.127630 |
| 2026-09 | market_chronotree144_late_only_expanded_depth1_market25 | 106 | 57 | 1.008145 | 0.602997 | 0.092599 |
| 2026-09 | market_chronotree144_late_only_expanded_depth1_round94_25 | 106 | 54 | 1.010300 | 0.604706 | 0.071213 |
| 2026-09 | market_chronotree144_late_only_expanded_depth2 | 106 | 53 | 1.134413 | 0.665544 | 0.114528 |
| 2026-09 | market_chronotree144_late_only_expanded_depth2_market25 | 106 | 55 | 1.006555 | 0.601687 | 0.056614 |
| 2026-09 | market_chronotree144_late_only_expanded_depth2_round94_25 | 106 | 54 | 1.008837 | 0.604012 | 0.037777 |
| 2026-10 | market_chronotree144_separated_compact_depth1 | 152 | 87 | 0.953834 | 0.564668 | 0.058145 |
| 2026-10 | market_chronotree144_separated_compact_depth1_market25 | 152 | 90 | 0.933187 | 0.549380 | 0.107849 |
| 2026-10 | market_chronotree144_separated_compact_depth1_round94_25 | 152 | 95 | 0.934592 | 0.550858 | 0.092075 |
| 2026-10 | market_chronotree144_separated_compact_depth2 | 152 | 87 | 0.949753 | 0.563203 | 0.044445 |
| 2026-10 | market_chronotree144_separated_compact_depth2_market25 | 152 | 91 | 0.931215 | 0.548105 | 0.087204 |
| 2026-10 | market_chronotree144_separated_compact_depth2_round94_25 | 152 | 94 | 0.932981 | 0.550033 | 0.085328 |
| 2026-10 | market_chronotree144_separated_expanded_depth1 | 152 | 87 | 0.941216 | 0.555639 | 0.086040 |
| 2026-10 | market_chronotree144_separated_expanded_depth1_market25 | 152 | 90 | 0.930172 | 0.547267 | 0.074523 |
| 2026-10 | market_chronotree144_separated_expanded_depth1_round94_25 | 152 | 96 | 0.930598 | 0.548352 | 0.112151 |
| 2026-10 | market_chronotree144_separated_expanded_depth2 | 152 | 87 | 0.943695 | 0.556999 | 0.036067 |
| 2026-10 | market_chronotree144_separated_expanded_depth2_market25 | 152 | 90 | 0.929408 | 0.546563 | 0.069803 |
| 2026-10 | market_chronotree144_separated_expanded_depth2_round94_25 | 152 | 94 | 0.929905 | 0.547764 | 0.084526 |
| 2026-10 | market_chronotree144_late_only_compact_depth1 | 152 | 80 | 0.999869 | 0.587551 | 0.050828 |
| 2026-10 | market_chronotree144_late_only_compact_depth1_market25 | 152 | 91 | 0.935263 | 0.550592 | 0.075223 |
| 2026-10 | market_chronotree144_late_only_compact_depth1_round94_25 | 152 | 89 | 0.936309 | 0.552238 | 0.073437 |
| 2026-10 | market_chronotree144_late_only_compact_depth2 | 152 | 73 | 1.057104 | 0.623928 | 0.152030 |
| 2026-10 | market_chronotree144_late_only_compact_depth2_market25 | 152 | 88 | 0.940513 | 0.554513 | 0.068482 |
| 2026-10 | market_chronotree144_late_only_compact_depth2_round94_25 | 152 | 90 | 0.941794 | 0.556505 | 0.061268 |
| 2026-10 | market_chronotree144_late_only_expanded_depth1 | 152 | 83 | 0.983360 | 0.581165 | 0.062156 |
| 2026-10 | market_chronotree144_late_only_expanded_depth1_market25 | 152 | 91 | 0.931442 | 0.548020 | 0.070540 |
| 2026-10 | market_chronotree144_late_only_expanded_depth1_round94_25 | 152 | 90 | 0.932730 | 0.549946 | 0.087624 |
| 2026-10 | market_chronotree144_late_only_expanded_depth2 | 152 | 77 | 1.017150 | 0.601131 | 0.130922 |
| 2026-10 | market_chronotree144_late_only_expanded_depth2_market25 | 152 | 92 | 0.932737 | 0.548880 | 0.075181 |
| 2026-10 | market_chronotree144_late_only_expanded_depth2_round94_25 | 152 | 89 | 0.935544 | 0.551579 | 0.081863 |

## 独立核验与限制

704次完整重拟合，实际学习704次，168960棵结构树；结构/对照标量叶ID34394880项，晚段估计叶ID11752320项；估计叶统计874404项，稀疏估计叶2885项。
目标污染704组、晚段监督污染结构不变352组；结构/对照NLL逐步56320项，估计链28160项。估计统计最大误差7.11e-15，概率最大误差2.22e-16。
新增最高market_chronotree144_separated_compact_depth1_round94_25整日bootstrap95%描述区间50.3787%至64.2857%；混淆矩阵[[98, 0, 20], [39, 5, 19], [32, 0, 45]]。
222项全量/联赛/月1776组指标独立复算；早晚规模、类别、当前季数量、稀疏叶与受影响目标ID、置信错误及整日bootstrap见风险JSON。
日期分离训练不消除重复查看目标队列的选择偏差；概率未额外独立校准。94只作固定目标融合，不筛样、不拼接联赛赢家，不激活生产。

## 证据文件

- [独立重拟合](file:///Users/bytedance/trae_projects/change_direction_round144_verification_2026-11-01.json)
- [独立指标](file:///Users/bytedance/trae_projects/change_direction_round144_metrics_2026-11-01.json)
- [风险审计](file:///Users/bytedance/trae_projects/change_direction_round144_day_risk_audit_2026-11-01.json)
