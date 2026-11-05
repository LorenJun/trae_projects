# 第155轮：最近20个可用历史比赛日的跨季加权OOF

完整258场、88个联赛/北京日窗口；三盘历史1433场。新增最高144/258；历史最高153/258；达标要求至少168/258。
风险：最早消费历史日距目标的最少/中位/最多为[43, 163.5, 203]天；最近20个可用比赛日不是最近20个自然日。旧季可能迁移失效，覆盖增加不证明命中率提升。重复研究258场的选择偏差未校正，没有未触碰留出集，整日bootstrap仅为描述。
继承154几何平局54/118维、条件方向58/122维，平局头仍移除28维调整状态。同联赛严格更早北京日逐日拟合并冻结OOF；最近20个可用历史日按75%唯一日期分选轮/校准。消费日赛季按该日身份核对，不强制同目标赛季。保持至少3历史日、两段各至少5行，历史日拟合至少30行且三类齐全，条件方向需非平局监督；资格不足精确market仍计入完整分母。
两个分支分别按加权二元NLL选择0/5/10/20/40/80轮及连续概率收缩；训练、选轮、偏移校准均旧季2025权重.25、本季2026权重1。条件分支仅监督非平局，完整过去训练至所选轮数最大值，各取对应检查点。13档平局偏移及三类NLL增加≤0.01，最大化命中率−.05×改判率。学习率.05、叶L2=.3、有效叶25、截断2、种子143不变。
校准到选轮标签污染为16组合成模型；真实窗口另核对身份、有效权重和逐日缓存。352次外层独立重拟合不冒称352次校准污染实验。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_recent155_compact_depth1 | 132 | 51.1628 | 0.983271 | 0.586537 | 0.035796 | 6/32 |
| market_recent155_compact_depth1_market25 | 139 | 53.8760 | 0.961739 | 0.570833 | 0.067753 | 4/28 |
| market_recent155_compact_depth1_round94_25 | 143 | 55.4264 | 0.961784 | 0.571123 | 0.071575 | 2/24 |
| market_recent155_compact_depth2 | 134 | 51.9380 | 0.986443 | 0.587772 | 0.033794 | 7/32 |
| market_recent155_compact_depth2_market25 | 138 | 53.4884 | 0.963030 | 0.571268 | 0.070163 | 5/27 |
| market_recent155_compact_depth2_round94_25 | 142 | 55.0388 | 0.963103 | 0.571527 | 0.088152 | 5/28 |
| market_recent155_expanded_depth1 | 124 | 48.0620 | 0.983974 | 0.584826 | 0.079059 | 5/35 |
| market_recent155_expanded_depth1_market25 | 139 | 53.8760 | 0.961336 | 0.570198 | 0.078986 | 5/28 |
| market_recent155_expanded_depth1_round94_25 | 144 | 55.8140 | 0.960816 | 0.570266 | 0.055189 | 3/26 |
| market_recent155_expanded_depth2 | 132 | 51.1628 | 0.996958 | 0.591919 | 0.036581 | 7/36 |
| market_recent155_expanded_depth2_market25 | 138 | 53.4884 | 0.962270 | 0.570899 | 0.082109 | 5/27 |
| market_recent155_expanded_depth2_round94_25 | 143 | 55.4264 | 0.961855 | 0.571232 | 0.050456 | 4/28 |

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_recent155_compact_depth1 | market_separate154_compact_depth1 | 6/11 | -5 | 0.012980 | 0.009976 |
| market_recent155_compact_depth1_market25 | market_separate154_compact_depth1_market25 | 2/1 | 1 | 0.001312 | 0.001412 |
| market_recent155_compact_depth1_round94_25 | market_separate154_compact_depth1_round94_25 | 2/4 | -2 | 0.001344 | 0.001440 |
| market_recent155_compact_depth2 | market_separate154_compact_depth2 | 10/10 | 0 | 0.008702 | 0.005958 |
| market_recent155_compact_depth2_market25 | market_separate154_compact_depth2_market25 | 1/3 | -2 | 0.000986 | 0.000791 |
| market_recent155_compact_depth2_round94_25 | market_separate154_compact_depth2_round94_25 | 1/4 | -3 | 0.000935 | 0.000633 |
| market_recent155_expanded_depth1 | market_separate154_expanded_depth1 | 6/12 | -6 | 0.007888 | 0.005042 |
| market_recent155_expanded_depth1_market25 | market_separate154_expanded_depth1_market25 | 1/2 | -1 | 0.000094 | 0.000297 |
| market_recent155_expanded_depth1_round94_25 | market_separate154_expanded_depth1_round94_25 | 1/3 | -2 | -0.000018 | 0.000251 |
| market_recent155_expanded_depth2 | market_separate154_expanded_depth2 | 15/13 | 2 | 0.005098 | 0.002567 |
| market_recent155_expanded_depth2_market25 | market_separate154_expanded_depth2_market25 | 2/2 | 0 | -0.000415 | -0.000016 |
| market_recent155_expanded_depth2_round94_25 | market_separate154_expanded_depth2_round94_25 | 1/3 | -2 | -0.000528 | -0.000080 |

| 范围 | 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---|---:|---:|---:|---:|---:|
| by_league | bundesliga | market_recent155_compact_depth1 | 36 | 17 | 1.098249 | 0.666133 | 0.192105 |
| by_league | bundesliga | market_recent155_compact_depth1_market25 | 36 | 20 | 1.045672 | 0.630983 | 0.147133 |
| by_league | bundesliga | market_recent155_compact_depth1_round94_25 | 36 | 21 | 1.036420 | 0.625687 | 0.211746 |
| by_league | bundesliga | market_recent155_compact_depth2 | 36 | 18 | 1.097374 | 0.663571 | 0.171962 |
| by_league | bundesliga | market_recent155_compact_depth2_market25 | 36 | 20 | 1.044479 | 0.630016 | 0.207850 |
| by_league | bundesliga | market_recent155_compact_depth2_round94_25 | 36 | 21 | 1.035202 | 0.624755 | 0.216272 |
| by_league | bundesliga | market_recent155_expanded_depth1 | 36 | 18 | 1.097903 | 0.653520 | 0.188090 |
| by_league | bundesliga | market_recent155_expanded_depth1_market25 | 36 | 20 | 1.043290 | 0.627547 | 0.173752 |
| by_league | bundesliga | market_recent155_expanded_depth1_round94_25 | 36 | 21 | 1.034293 | 0.622452 | 0.209513 |
| by_league | bundesliga | market_recent155_expanded_depth2 | 36 | 17 | 1.104561 | 0.658623 | 0.200305 |
| by_league | bundesliga | market_recent155_expanded_depth2_market25 | 36 | 20 | 1.042249 | 0.627889 | 0.170716 |
| by_league | bundesliga | market_recent155_expanded_depth2_round94_25 | 36 | 21 | 1.033587 | 0.623231 | 0.183068 |
| by_league | la_liga | market_recent155_compact_depth1 | 69 | 35 | 0.939307 | 0.564291 | 0.065508 |
| by_league | la_liga | market_recent155_compact_depth1_market25 | 69 | 38 | 0.930288 | 0.552887 | 0.098861 |
| by_league | la_liga | market_recent155_compact_depth1_round94_25 | 69 | 41 | 0.940895 | 0.558086 | 0.109473 |
| by_league | la_liga | market_recent155_compact_depth2 | 69 | 36 | 0.953306 | 0.573164 | 0.104034 |
| by_league | la_liga | market_recent155_compact_depth2_market25 | 69 | 36 | 0.933219 | 0.554516 | 0.123141 |
| by_league | la_liga | market_recent155_compact_depth2_round94_25 | 69 | 41 | 0.943131 | 0.559155 | 0.087886 |
| by_league | la_liga | market_recent155_expanded_depth1 | 69 | 33 | 0.940801 | 0.562471 | 0.149702 |
| by_league | la_liga | market_recent155_expanded_depth1_market25 | 69 | 38 | 0.930544 | 0.551954 | 0.091168 |
| by_league | la_liga | market_recent155_expanded_depth1_round94_25 | 69 | 41 | 0.938545 | 0.556136 | 0.103008 |
| by_league | la_liga | market_recent155_expanded_depth2 | 69 | 38 | 0.935068 | 0.558266 | 0.050824 |
| by_league | la_liga | market_recent155_expanded_depth2_market25 | 69 | 38 | 0.926733 | 0.549905 | 0.106566 |
| by_league | la_liga | market_recent155_expanded_depth2_round94_25 | 69 | 41 | 0.935224 | 0.554324 | 0.096118 |
| by_league | ligue_1 | market_recent155_compact_depth1 | 43 | 27 | 0.921724 | 0.543970 | 0.117443 |
| by_league | ligue_1 | market_recent155_compact_depth1_market25 | 43 | 25 | 0.901086 | 0.527832 | 0.145328 |
| by_league | ligue_1 | market_recent155_compact_depth1_round94_25 | 43 | 25 | 0.915761 | 0.533723 | 0.152061 |
| by_league | ligue_1 | market_recent155_compact_depth2 | 43 | 26 | 0.924282 | 0.547772 | 0.091473 |
| by_league | ligue_1 | market_recent155_compact_depth2_market25 | 43 | 25 | 0.902225 | 0.528788 | 0.117897 |
| by_league | ligue_1 | market_recent155_compact_depth2_round94_25 | 43 | 24 | 0.916396 | 0.534877 | 0.173908 |
| by_league | ligue_1 | market_recent155_expanded_depth1 | 43 | 23 | 0.917283 | 0.543572 | 0.105219 |
| by_league | ligue_1 | market_recent155_expanded_depth1_market25 | 43 | 25 | 0.899145 | 0.527037 | 0.173386 |
| by_league | ligue_1 | market_recent155_expanded_depth1_round94_25 | 43 | 25 | 0.914497 | 0.533647 | 0.157339 |
| by_league | ligue_1 | market_recent155_expanded_depth2 | 43 | 25 | 0.940038 | 0.561057 | 0.053487 |
| by_league | ligue_1 | market_recent155_expanded_depth2_market25 | 43 | 25 | 0.904368 | 0.530968 | 0.143002 |
| by_league | ligue_1 | market_recent155_expanded_depth2_round94_25 | 43 | 24 | 0.918749 | 0.537550 | 0.180615 |
| by_league | premier_league | market_recent155_compact_depth1 | 50 | 21 | 1.055187 | 0.635825 | 0.093211 |
| by_league | premier_league | market_recent155_compact_depth1_market25 | 50 | 23 | 1.028778 | 0.619921 | 0.075583 |
| by_league | premier_league | market_recent155_compact_depth1_round94_25 | 50 | 24 | 1.028123 | 0.621600 | 0.049625 |
| by_league | premier_league | market_recent155_compact_depth2 | 50 | 22 | 1.049591 | 0.633158 | 0.087468 |
| by_league | premier_league | market_recent155_compact_depth2_market25 | 50 | 23 | 1.031402 | 0.621143 | 0.071415 |
| by_league | premier_league | market_recent155_compact_depth2_round94_25 | 50 | 24 | 1.031108 | 0.622607 | 0.065061 |
| by_league | premier_league | market_recent155_expanded_depth1 | 50 | 19 | 1.053080 | 0.634075 | 0.135400 |
| by_league | premier_league | market_recent155_expanded_depth1_market25 | 50 | 22 | 1.026770 | 0.618990 | 0.089255 |
| by_league | premier_league | market_recent155_expanded_depth1_round94_25 | 50 | 24 | 1.025888 | 0.620554 | 0.030263 |
| by_league | premier_league | market_recent155_expanded_depth2 | 50 | 20 | 1.105707 | 0.663267 | 0.127752 |
| by_league | premier_league | market_recent155_expanded_depth2_market25 | 50 | 22 | 1.036575 | 0.624848 | 0.117692 |
| by_league | premier_league | market_recent155_expanded_depth2_round94_25 | 50 | 24 | 1.035444 | 0.626362 | 0.072907 |
| by_league | serie_a | market_recent155_compact_depth1 | 60 | 32 | 0.949024 | 0.553793 | 0.185459 |
| by_league | serie_a | market_recent155_compact_depth1_market25 | 60 | 33 | 0.935149 | 0.545290 | 0.118153 |
| by_league | serie_a | market_recent155_compact_depth1_round94_25 | 60 | 32 | 0.918727 | 0.538119 | 0.111132 |
| by_league | serie_a | market_recent155_compact_depth2 | 60 | 32 | 0.949916 | 0.549937 | 0.113312 |
| by_league | serie_a | market_recent155_compact_depth2_market25 | 60 | 34 | 0.935045 | 0.544167 | 0.098135 |
| by_league | serie_a | market_recent155_compact_depth2_round94_25 | 60 | 32 | 0.919615 | 0.537519 | 0.142899 |
| by_league | serie_a | market_recent155_expanded_depth1 | 60 | 31 | 0.955474 | 0.557844 | 0.080401 |
| by_league | serie_a | market_recent155_expanded_depth1_market25 | 60 | 34 | 0.937617 | 0.547043 | 0.076167 |
| by_league | serie_a | market_recent155_expanded_depth1_round94_25 | 60 | 33 | 0.921311 | 0.539539 | 0.078769 |
| by_league | serie_a | market_recent155_expanded_depth2 | 60 | 32 | 0.953735 | 0.553258 | 0.109417 |
| by_league | serie_a | market_recent155_expanded_depth2_market25 | 60 | 33 | 0.934728 | 0.544510 | 0.102015 |
| by_league | serie_a | market_recent155_expanded_depth2_round94_25 | 60 | 33 | 0.919011 | 0.537675 | 0.093220 |
| by_month | 2026-09 | market_recent155_compact_depth1 | 106 | 45 | 1.024874 | 0.621458 | 0.109206 |
| by_month | 2026-09 | market_recent155_compact_depth1_market25 | 106 | 48 | 1.002935 | 0.602143 | 0.113761 |
| by_month | 2026-09 | market_recent155_compact_depth1_round94_25 | 106 | 52 | 1.003593 | 0.601783 | 0.060222 |
| by_month | 2026-09 | market_recent155_compact_depth2 | 106 | 48 | 1.043018 | 0.629539 | 0.100511 |
| by_month | 2026-09 | market_recent155_compact_depth2_market25 | 106 | 48 | 1.007719 | 0.604231 | 0.118907 |
| by_month | 2026-09 | market_recent155_compact_depth2_round94_25 | 106 | 52 | 1.008512 | 0.603640 | 0.078528 |
| by_month | 2026-09 | market_recent155_expanded_depth1 | 106 | 41 | 1.019145 | 0.614732 | 0.160031 |
| by_month | 2026-09 | market_recent155_expanded_depth1_market25 | 106 | 48 | 1.001572 | 0.600563 | 0.111381 |
| by_month | 2026-09 | market_recent155_expanded_depth1_round94_25 | 106 | 52 | 1.001327 | 0.599655 | 0.056192 |
| by_month | 2026-09 | market_recent155_expanded_depth2 | 106 | 51 | 1.020293 | 0.612622 | 0.099043 |
| by_month | 2026-09 | market_recent155_expanded_depth2_market25 | 106 | 50 | 0.999938 | 0.599301 | 0.134188 |
| by_month | 2026-09 | market_recent155_expanded_depth2_round94_25 | 106 | 52 | 0.999654 | 0.598492 | 0.077010 |
| by_month | 2026-10 | market_recent155_compact_depth1 | 152 | 87 | 0.954259 | 0.562184 | 0.048951 |
| by_month | 2026-10 | market_recent155_compact_depth1_market25 | 152 | 91 | 0.933010 | 0.548998 | 0.079408 |
| by_month | 2026-10 | market_recent155_compact_depth1_round94_25 | 152 | 91 | 0.932629 | 0.549742 | 0.097602 |
| by_month | 2026-10 | market_recent155_compact_depth2 | 152 | 86 | 0.946989 | 0.558645 | 0.046488 |
| by_month | 2026-10 | market_recent155_compact_depth2_market25 | 152 | 90 | 0.931866 | 0.548281 | 0.072375 |
| by_month | 2026-10 | market_recent155_compact_depth2_round94_25 | 152 | 90 | 0.931437 | 0.549133 | 0.103856 |
| by_month | 2026-10 | market_recent155_expanded_depth1 | 152 | 83 | 0.959448 | 0.563971 | 0.062091 |
| by_month | 2026-10 | market_recent155_expanded_depth1_market25 | 152 | 91 | 0.933277 | 0.549023 | 0.077127 |
| by_month | 2026-10 | market_recent155_expanded_depth1_round94_25 | 152 | 92 | 0.932565 | 0.549770 | 0.079219 |
| by_month | 2026-10 | market_recent155_expanded_depth2 | 152 | 81 | 0.980684 | 0.577481 | 0.028963 |
| by_month | 2026-10 | market_recent155_expanded_depth2_market25 | 152 | 88 | 0.936002 | 0.551093 | 0.089025 |
| by_month | 2026-10 | market_recent155_expanded_depth2_round94_25 | 152 | 91 | 0.935496 | 0.552222 | 0.065763 |

| 排序方案 | 主胜AUC | 平局AUC | 客胜AUC |
|---|---:|---:|---:|
| market | 0.719189 | 0.654701 | 0.730143 |
| round94_best | 0.717676 | 0.608628 | 0.732439 |
| market_recent155_compact_depth1 | 0.699274 | 0.590883 | 0.699792 |
| market_recent155_compact_depth1_market25 | 0.719068 | 0.629385 | 0.725909 |
| market_recent155_compact_depth1_round94_25 | 0.717676 | 0.601221 | 0.730143 |
| market_recent155_compact_depth2 | 0.699092 | 0.589092 | 0.699505 |
| market_recent155_compact_depth2_market25 | 0.716646 | 0.629874 | 0.726483 |
| market_recent155_compact_depth2_round94_25 | 0.719007 | 0.600000 | 0.728349 |
| market_recent155_expanded_depth1 | 0.697458 | 0.596744 | 0.705676 |
| market_recent155_expanded_depth1_market25 | 0.717131 | 0.633211 | 0.728493 |
| market_recent155_expanded_depth1_round94_25 | 0.718765 | 0.605617 | 0.729712 |
| market_recent155_expanded_depth2 | 0.692312 | 0.590476 | 0.692473 |
| market_recent155_expanded_depth2_market25 | 0.714831 | 0.628734 | 0.726412 |
| market_recent155_expanded_depth2_round94_25 | 0.715860 | 0.605372 | 0.727560 |

| 纯模型 | 北京日 | 联赛 | 学习 | 平局/方向轮数 | 平局/方向权重 | 偏移 | 平局/方向监督数 | 校准数 | 选轮旧/新 | 校准旧/新 | 最早日年龄/跨度 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| market_recent155_compact_depth1 | 2026-09-04 | la_liga | True | 80/40 | 1/0.746915149565 | -0.1 | 26/21 | 20 | 26/0 | 20/0 | 145/43 |
| market_recent155_compact_depth1 | 2026-09-05 | la_liga | True | 80/0 | 1/0 | 0.1 | 26/22 | 18 | 26/0 | 17/1 | 145/144 |
| market_recent155_compact_depth1 | 2026-09-06 | la_liga | True | 80/5 | 1/0.745592023083 | -0.1 | 26/21 | 18 | 26/0 | 15/3 | 145/144 |
| market_recent155_compact_depth1 | 2026-09-07 | la_liga | True | 80/40 | 1/0.92631347742 | 0.0 | 31/25 | 15 | 31/0 | 9/6 | 138/137 |
| market_recent155_compact_depth1 | 2026-09-08 | la_liga | True | 80/40 | 1/1 | 0.5 | 38/31 | 10 | 38/0 | 1/9 | 138/137 |
| market_recent155_compact_depth1 | 2026-09-12 | la_liga | True | 80/40 | 1/1 | 0.5 | 38/31 | 11 | 38/0 | 0/11 | 141/137 |
| market_recent155_compact_depth1 | 2026-09-12 | ligue_1 | True | 80/0 | 0.00927650906646/0 | 0.0 | 41/26 | 16 | 41/0 | 16/0 | 181/64 |
| market_recent155_compact_depth1 | 2026-09-12 | premier_league | True | 80/0 | 0.27304914394/0 | 0.8 | 33/23 | 17 | 33/0 | 17/0 | 151/40 |
| market_recent155_compact_depth1 | 2026-09-12 | serie_a | True | 20/5 | 0.0342985481848/1 | 0.0 | 29/17 | 16 | 29/0 | 16/0 | 153/43 |
| market_recent155_compact_depth1 | 2026-09-13 | la_liga | True | 40/40 | 1/1 | 0.0 | 38/31 | 13 | 37/1 | 0/13 | 141/140 |
| market_recent155_compact_depth1 | 2026-09-13 | ligue_1 | True | 0/0 | 0/0 | 0.6 | 41/26 | 14 | 41/0 | 12/2 | 181/180 |
| market_recent155_compact_depth1 | 2026-09-13 | premier_league | True | 80/0 | 0.6466604476/0 | 0.6 | 37/25 | 17 | 37/0 | 12/5 | 148/147 |
| market_recent155_compact_depth1 | 2026-09-13 | serie_a | True | 0/0 | 0/0 | 0.0 | 28/16 | 15 | 28/0 | 13/2 | 153/152 |
| market_recent155_compact_depth1 | 2026-09-14 | la_liga | True | 40/40 | 1/1 | 0.4 | 38/31 | 15 | 35/3 | 0/15 | 141/140 |
| market_recent155_compact_depth1 | 2026-09-14 | ligue_1 | True | 0/0 | 0/0 | 0.6 | 39/25 | 19 | 39/0 | 11/8 | 177/176 |
| market_recent155_compact_depth1 | 2026-09-14 | serie_a | True | 0/0 | 0/0 | 0.0 | 27/15 | 17 | 27/0 | 12/5 | 153/152 |
| market_recent155_compact_depth1 | 2026-09-15 | la_liga | True | 80/40 | 1/1 | 0.5 | 38/32 | 14 | 32/6 | 0/14 | 141/140 |
| market_recent155_compact_depth1 | 2026-09-15 | premier_league | True | 80/0 | 0.670324391639/0 | 0.0 | 36/25 | 20 | 36/0 | 11/9 | 149/147 |
| market_recent155_compact_depth1 | 2026-09-15 | serie_a | True | 0/0 | 0/0 | 0.0 | 30/17 | 15 | 30/0 | 8/7 | 150/149 |
| market_recent155_compact_depth1 | 2026-09-16 | la_liga | True | 80/80 | 1/1 | 0.3 | 39/31 | 12 | 30/9 | 0/12 | 137/136 |
| market_recent155_compact_depth1 | 2026-09-17 | la_liga | True | 20/40 | 1/1 | 0.0 | 40/31 | 13 | 29/11 | 0/13 | 137/136 |
| market_recent155_compact_depth1 | 2026-09-18 | la_liga | True | 80/40 | 0.428634648707/1 | 0.1 | 39/30 | 13 | 25/14 | 0/13 | 137/136 |
| market_recent155_compact_depth1 | 2026-09-19 | bundesliga | True | 80/0 | 1/0 | -0.1 | 36/26 | 14 | 36/0 | 14/0 | 189/63 |
| market_recent155_compact_depth1 | 2026-09-19 | la_liga | True | 80/40 | 0.880440016303/1 | -0.1 | 42/31 | 11 | 24/18 | 0/11 | 137/136 |
| market_recent155_compact_depth1 | 2026-09-19 | ligue_1 | True | 0/10 | 0/0.745424067342 | 0.5 | 42/27 | 16 | 42/0 | 7/9 | 181/176 |
| market_recent155_compact_depth1 | 2026-09-19 | premier_league | True | 80/0 | 1/0 | -0.1 | 32/22 | 20 | 32/0 | 10/10 | 151/147 |
| market_recent155_compact_depth1 | 2026-09-19 | serie_a | True | 0/0 | 0/0 | 0.0 | 30/17 | 15 | 30/0 | 5/10 | 153/149 |
| market_recent155_compact_depth1 | 2026-09-20 | bundesliga | True | 40/80 | 1/0.0490054994404 | -0.3 | 33/24 | 18 | 33/0 | 13/5 | 189/188 |
| market_recent155_compact_depth1 | 2026-09-20 | la_liga | True | 10/20 | 1/1 | 0.0 | 43/31 | 12 | 23/20 | 0/12 | 134/133 |
| market_recent155_compact_depth1 | 2026-09-20 | ligue_1 | True | 0/10 | 0/1 | 0.5 | 41/26 | 16 | 41/0 | 5/11 | 181/180 |
| market_recent155_compact_depth1 | 2026-09-20 | premier_league | True | 80/0 | 0.843240691894/0 | -0.3 | 32/22 | 24 | 32/0 | 9/15 | 151/150 |
| market_recent155_compact_depth1 | 2026-09-20 | serie_a | True | 0/10 | 0/1 | 0.0 | 32/20 | 13 | 32/0 | 0/13 | 153/152 |
| market_recent155_compact_depth1 | 2026-09-21 | bundesliga | True | 40/0 | 1/0 | -0.3 | 35/26 | 18 | 35/0 | 10/8 | 189/188 |
| market_recent155_compact_depth1 | 2026-09-21 | la_liga | True | 80/40 | 0.826720744507/1 | 0.0 | 42/31 | 15 | 21/21 | 0/15 | 134/133 |
| market_recent155_compact_depth1 | 2026-09-21 | ligue_1 | True | 5/10 | 0.308926031714/1 | 0.5 | 42/27 | 17 | 42/0 | 0/17 | 170/169 |
| market_recent155_compact_depth1 | 2026-09-21 | serie_a | True | 20/20 | 0.791396883409/1 | 0.2 | 33/20 | 16 | 31/2 | 0/16 | 153/152 |
| market_recent155_compact_depth1 | 2026-10-10 | bundesliga | True | 20/80 | 1/0.341527054232 | 0.0 | 35/26 | 17 | 35/0 | 8/9 | 203/184 |
| market_recent155_compact_depth1 | 2026-10-10 | la_liga | True | 80/20 | 0.809997243554/1 | 0.0 | 44/34 | 15 | 20/24 | 0/15 | 149/130 |
| market_recent155_compact_depth1 | 2026-10-10 | ligue_1 | True | 0/0 | 0/0 | 0.3 | 42/26 | 16 | 40/2 | 0/16 | 188/169 |
| market_recent155_compact_depth1 | 2026-10-10 | premier_league | True | 10/0 | 1/0 | 0.0 | 40/27 | 20 | 40/0 | 0/20 | 168/148 |
| market_recent155_compact_depth1 | 2026-10-10 | serie_a | True | 20/40 | 0.808450932968/1 | 0.0 | 35/22 | 15 | 30/5 | 0/15 | 168/149 |
| market_recent155_compact_depth1 | 2026-10-11 | bundesliga | True | 20/80 | 1/0.55740052397 | 0.0 | 35/26 | 22 | 35/0 | 7/15 | 202/201 |
| market_recent155_compact_depth1 | 2026-10-11 | la_liga | True | 10/40 | 1/1 | 0.4 | 44/34 | 14 | 17/27 | 0/14 | 149/148 |
| market_recent155_compact_depth1 | 2026-10-11 | ligue_1 | True | 0/80 | 0/0.178398979537 | 0.0 | 45/27 | 12 | 37/8 | 0/12 | 183/182 |
| market_recent155_compact_depth1 | 2026-10-11 | premier_league | True | 40/20 | 1/1 | -0.3 | 40/24 | 20 | 35/5 | 0/20 | 168/167 |
| market_recent155_compact_depth1 | 2026-10-11 | serie_a | True | 20/40 | 1/1 | 0.0 | 36/23 | 14 | 29/7 | 0/14 | 168/167 |
| market_recent155_compact_depth1 | 2026-10-12 | la_liga | True | 10/20 | 1/1 | 0.5 | 44/35 | 16 | 15/29 | 0/16 | 147/146 |
| market_recent155_compact_depth1 | 2026-10-12 | ligue_1 | True | 0/0 | 0/0 | 0.0 | 44/26 | 17 | 35/9 | 0/17 | 183/182 |
| market_recent155_compact_depth1 | 2026-10-12 | serie_a | True | 20/40 | 1/1 | 0.0 | 36/25 | 16 | 26/10 | 0/16 | 168/167 |
| market_recent155_compact_depth1 | 2026-10-13 | la_liga | True | 80/40 | 0.423267535978/0.820984670361 | 0.6 | 41/31 | 15 | 9/32 | 0/15 | 142/141 |
| market_recent155_compact_depth1 | 2026-10-13 | premier_league | True | 5/20 | 1/1 | 0.0 | 43/26 | 20 | 34/9 | 0/20 | 168/166 |
| market_recent155_compact_depth1 | 2026-10-13 | serie_a | True | 10/40 | 1/1 | 0.8 | 37/27 | 15 | 24/13 | 0/15 | 168/167 |
| market_recent155_compact_depth1 | 2026-10-17 | bundesliga | True | 20/80 | 1/0.383450312694 | -0.1 | 40/29 | 18 | 40/0 | 0/18 | 196/190 |
| market_recent155_compact_depth1 | 2026-10-17 | la_liga | True | 80/40 | 0.303606646885/1 | 0.5 | 37/28 | 12 | 1/36 | 0/12 | 145/141 |
| market_recent155_compact_depth1 | 2026-10-17 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 43/27 | 16 | 32/11 | 0/16 | 187/182 |
| market_recent155_compact_depth1 | 2026-10-17 | premier_league | True | 5/10 | 1/1 | 0.0 | 43/26 | 20 | 33/10 | 0/20 | 168/164 |
| market_recent155_compact_depth1 | 2026-10-17 | serie_a | True | 20/40 | 1/1 | 0.0 | 40/29 | 12 | 22/18 | 0/12 | 168/164 |
| market_recent155_compact_depth1 | 2026-10-18 | bundesliga | True | 10/80 | 1/0.433713342383 | 0.0 | 42/31 | 19 | 37/5 | 0/19 | 196/195 |
| market_recent155_compact_depth1 | 2026-10-18 | la_liga | True | 80/40 | 0.479959081474/0.559721152526 | 0.8 | 39/29 | 12 | 0/39 | 0/12 | 44/43 |
| market_recent155_compact_depth1 | 2026-10-18 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 48/32 | 12 | 31/17 | 0/12 | 183/182 |
| market_recent155_compact_depth1 | 2026-10-18 | premier_league | True | 5/20 | 1/0.196907213495 | 0.0 | 44/28 | 19 | 29/15 | 0/19 | 168/167 |
| market_recent155_compact_depth1 | 2026-10-18 | serie_a | True | 20/40 | 1/1 | 0.0 | 41/30 | 12 | 21/20 | 0/12 | 168/167 |
| market_recent155_compact_depth1 | 2026-10-19 | la_liga | True | 80/40 | 0.374887572737/0.519100314749 | 0.3 | 40/30 | 14 | 0/40 | 0/14 | 44/43 |
| market_recent155_compact_depth1 | 2026-10-19 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 47/31 | 17 | 29/18 | 0/17 | 183/182 |
| market_recent155_compact_depth1 | 2026-10-19 | serie_a | True | 20/40 | 1/1 | 0.0 | 39/31 | 15 | 18/21 | 0/15 | 168/167 |
| market_recent155_compact_depth1 | 2026-10-20 | la_liga | True | 10/80 | 0.186626883504/0.0565787670418 | 0.5 | 42/31 | 12 | 0/42 | 0/12 | 44/43 |
| market_recent155_compact_depth1 | 2026-10-20 | premier_league | True | 5/20 | 1/1 | 0.0 | 47/29 | 19 | 27/20 | 0/19 | 169/167 |
| market_recent155_compact_depth1 | 2026-10-20 | serie_a | True | 20/40 | 1/1 | 0.0 | 43/35 | 12 | 17/26 | 0/12 | 164/163 |
| market_recent155_compact_depth1 | 2026-10-22 | la_liga | True | 0/0 | 0/0 | 0.2 | 41/29 | 11 | 0/41 | 0/11 | 45/43 |
| market_recent155_compact_depth1 | 2026-10-24 | bundesliga | True | 10/80 | 1/0.484060579383 | 0.0 | 44/33 | 19 | 36/8 | 0/19 | 196/190 |
| market_recent155_compact_depth1 | 2026-10-24 | la_liga | True | 0/0 | 0/0 | 0.1 | 39/28 | 11 | 0/39 | 0/11 | 46/44 |
| market_recent155_compact_depth1 | 2026-10-24 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 43/31 | 16 | 23/20 | 0/16 | 182/177 |
| market_recent155_compact_depth1 | 2026-10-24 | premier_league | True | 5/20 | 1/1 | 0.0 | 51/32 | 15 | 26/25 | 0/15 | 172/168 |
| market_recent155_compact_depth1 | 2026-10-24 | serie_a | True | 10/40 | 0.729643231908/1 | -0.2 | 44/34 | 12 | 16/28 | 0/12 | 167/163 |
| market_recent155_compact_depth1 | 2026-10-25 | bundesliga | True | 5/80 | 1/0.178058561892 | 0.0 | 42/32 | 24 | 33/9 | 0/24 | 196/195 |
| market_recent155_compact_depth1 | 2026-10-25 | la_liga | True | 40/0 | 1/0 | -0.2 | 40/28 | 11 | 0/40 | 0/11 | 43/42 |
| market_recent155_compact_depth1 | 2026-10-25 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 48/36 | 11 | 22/26 | 0/11 | 182/181 |
| market_recent155_compact_depth1 | 2026-10-25 | premier_league | True | 0/0 | 0/0 | 0.0 | 54/34 | 15 | 25/29 | 0/15 | 169/168 |
| market_recent155_compact_depth1 | 2026-10-25 | serie_a | True | 10/40 | 1/1 | -0.3 | 43/34 | 13 | 13/30 | 0/13 | 167/166 |
| market_recent155_compact_depth1 | 2026-10-26 | bundesliga | True | 0/0 | 0/0 | 0.0 | 46/34 | 20 | 31/15 | 0/20 | 191/190 |
| market_recent155_compact_depth1 | 2026-10-26 | la_liga | True | 40/80 | 1/0.316169234326 | -0.1 | 41/28 | 11 | 0/41 | 0/11 | 43/42 |
| market_recent155_compact_depth1 | 2026-10-26 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 44/34 | 12 | 17/27 | 0/12 | 182/181 |
| market_recent155_compact_depth1 | 2026-10-26 | premier_league | True | 0/0 | 0/0 | 0.0 | 52/33 | 19 | 22/30 | 0/19 | 169/168 |
| market_recent155_compact_depth1 | 2026-10-26 | serie_a | True | 10/40 | 1/1 | -0.3 | 44/35 | 16 | 12/32 | 0/16 | 162/161 |
| market_recent155_compact_depth1 | 2026-10-27 | la_liga | True | 40/80 | 0.722978080876/0.532456453841 | 0.3 | 39/28 | 11 | 0/39 | 0/11 | 43/42 |
| market_recent155_compact_depth1 | 2026-10-28 | serie_a | True | 10/40 | 1/1 | -0.3 | 44/36 | 14 | 8/36 | 0/14 | 163/161 |
| market_recent155_compact_depth1 | 2026-10-29 | serie_a | True | 10/40 | 1/1 | -0.3 | 43/35 | 15 | 5/38 | 0/15 | 157/156 |
| market_recent155_compact_depth1 | 2026-10-30 | serie_a | True | 10/40 | 0.995867686834/1 | 0.0 | 40/32 | 18 | 0/40 | 0/18 | 48/47 |
| market_recent155_compact_depth2 | 2026-09-04 | la_liga | True | 80/20 | 1/1 | -0.3 | 26/21 | 20 | 26/0 | 20/0 | 145/43 |
| market_recent155_compact_depth2 | 2026-09-05 | la_liga | True | 80/20 | 1/0.113980688606 | 0.6 | 26/22 | 18 | 26/0 | 17/1 | 145/144 |
| market_recent155_compact_depth2 | 2026-09-06 | la_liga | True | 80/10 | 1/0.872017200467 | 0.0 | 26/21 | 18 | 26/0 | 15/3 | 145/144 |
| market_recent155_compact_depth2 | 2026-09-07 | la_liga | True | 80/20 | 1/1 | 0.0 | 31/25 | 15 | 31/0 | 9/6 | 138/137 |
| market_recent155_compact_depth2 | 2026-09-08 | la_liga | True | 80/20 | 1/1 | 0.5 | 38/31 | 10 | 38/0 | 1/9 | 138/137 |
| market_recent155_compact_depth2 | 2026-09-12 | la_liga | True | 80/20 | 1/1 | 0.5 | 38/31 | 11 | 38/0 | 0/11 | 141/137 |
| market_recent155_compact_depth2 | 2026-09-12 | ligue_1 | True | 5/0 | 0.170461668934/0 | 0.0 | 41/26 | 16 | 41/0 | 16/0 | 181/64 |
| market_recent155_compact_depth2 | 2026-09-12 | premier_league | True | 40/0 | 0.0805864854848/0 | 0.0 | 33/23 | 17 | 33/0 | 17/0 | 151/40 |
| market_recent155_compact_depth2 | 2026-09-12 | serie_a | True | 10/0 | 1/0 | 0.0 | 29/17 | 16 | 29/0 | 16/0 | 153/43 |
| market_recent155_compact_depth2 | 2026-09-13 | la_liga | True | 80/20 | 1/1 | -0.1 | 38/31 | 13 | 37/1 | 0/13 | 141/140 |
| market_recent155_compact_depth2 | 2026-09-13 | ligue_1 | True | 0/0 | 0/0 | 0.6 | 41/26 | 14 | 41/0 | 12/2 | 181/180 |
| market_recent155_compact_depth2 | 2026-09-13 | premier_league | True | 0/0 | 0/0 | 0.5 | 37/25 | 17 | 37/0 | 12/5 | 148/147 |
| market_recent155_compact_depth2 | 2026-09-13 | serie_a | True | 5/0 | 1/0 | 0.0 | 28/16 | 15 | 28/0 | 13/2 | 153/152 |
| market_recent155_compact_depth2 | 2026-09-14 | la_liga | True | 80/20 | 1/1 | 0.5 | 38/31 | 15 | 35/3 | 0/15 | 141/140 |
| market_recent155_compact_depth2 | 2026-09-14 | ligue_1 | True | 0/20 | 0/0.144302747111 | 0.6 | 39/25 | 19 | 39/0 | 11/8 | 177/176 |
| market_recent155_compact_depth2 | 2026-09-14 | serie_a | True | 5/0 | 1/0 | 0.3 | 27/15 | 17 | 27/0 | 12/5 | 153/152 |
| market_recent155_compact_depth2 | 2026-09-15 | la_liga | True | 80/20 | 1/1 | 0.5 | 38/32 | 14 | 32/6 | 0/14 | 141/140 |
| market_recent155_compact_depth2 | 2026-09-15 | premier_league | True | 0/0 | 0/0 | 0.5 | 36/25 | 20 | 36/0 | 11/9 | 149/147 |
| market_recent155_compact_depth2 | 2026-09-15 | serie_a | True | 5/0 | 1/0 | 0.0 | 30/17 | 15 | 30/0 | 8/7 | 150/149 |
| market_recent155_compact_depth2 | 2026-09-16 | la_liga | True | 80/40 | 1/1 | 0.0 | 39/31 | 12 | 30/9 | 0/12 | 137/136 |
| market_recent155_compact_depth2 | 2026-09-17 | la_liga | True | 5/20 | 1/1 | 0.0 | 40/31 | 13 | 29/11 | 0/13 | 137/136 |
| market_recent155_compact_depth2 | 2026-09-18 | la_liga | True | 5/20 | 0.854568829011/1 | -0.1 | 39/30 | 13 | 25/14 | 0/13 | 137/136 |
| market_recent155_compact_depth2 | 2026-09-19 | bundesliga | True | 80/0 | 1/0 | -0.3 | 36/26 | 14 | 36/0 | 14/0 | 189/63 |
| market_recent155_compact_depth2 | 2026-09-19 | la_liga | True | 5/20 | 1/1 | -0.2 | 42/31 | 11 | 24/18 | 0/11 | 137/136 |
| market_recent155_compact_depth2 | 2026-09-19 | ligue_1 | True | 0/20 | 0/1 | 0.5 | 42/27 | 16 | 42/0 | 7/9 | 181/176 |
| market_recent155_compact_depth2 | 2026-09-19 | premier_league | True | 0/0 | 0/0 | 0.0 | 32/22 | 20 | 32/0 | 10/10 | 151/147 |
| market_recent155_compact_depth2 | 2026-09-19 | serie_a | True | 5/0 | 1/0 | 0.0 | 30/17 | 15 | 30/0 | 5/10 | 153/149 |
| market_recent155_compact_depth2 | 2026-09-20 | bundesliga | True | 80/0 | 0.596768048884/0 | -0.3 | 33/24 | 18 | 33/0 | 13/5 | 189/188 |
| market_recent155_compact_depth2 | 2026-09-20 | la_liga | True | 5/20 | 1/1 | -0.2 | 43/31 | 12 | 23/20 | 0/12 | 134/133 |
| market_recent155_compact_depth2 | 2026-09-20 | ligue_1 | True | 0/20 | 0/1 | 0.5 | 41/26 | 16 | 41/0 | 5/11 | 181/180 |
| market_recent155_compact_depth2 | 2026-09-20 | premier_league | True | 0/0 | 0/0 | 0.0 | 32/22 | 24 | 32/0 | 9/15 | 151/150 |
| market_recent155_compact_depth2 | 2026-09-20 | serie_a | True | 0/0 | 0/0 | 0.0 | 32/20 | 13 | 32/0 | 0/13 | 153/152 |
| market_recent155_compact_depth2 | 2026-09-21 | bundesliga | True | 40/0 | 0.633719880203/0 | -0.2 | 35/26 | 18 | 35/0 | 10/8 | 189/188 |
| market_recent155_compact_depth2 | 2026-09-21 | la_liga | True | 5/20 | 1/1 | -0.2 | 42/31 | 15 | 21/21 | 0/15 | 134/133 |
| market_recent155_compact_depth2 | 2026-09-21 | ligue_1 | True | 0/20 | 0/1 | 0.5 | 42/27 | 17 | 42/0 | 0/17 | 170/169 |
| market_recent155_compact_depth2 | 2026-09-21 | serie_a | True | 20/10 | 0.757142528117/1 | -0.2 | 33/20 | 16 | 31/2 | 0/16 | 153/152 |
| market_recent155_compact_depth2 | 2026-10-10 | bundesliga | True | 40/40 | 0.332511335561/0.140778669165 | 0.0 | 35/26 | 17 | 35/0 | 8/9 | 203/184 |
| market_recent155_compact_depth2 | 2026-10-10 | la_liga | True | 5/20 | 1/1 | -0.2 | 44/34 | 15 | 20/24 | 0/15 | 149/130 |
| market_recent155_compact_depth2 | 2026-10-10 | ligue_1 | True | 0/20 | 0/1 | 0.3 | 42/26 | 16 | 40/2 | 0/16 | 188/169 |
| market_recent155_compact_depth2 | 2026-10-10 | premier_league | True | 5/0 | 0.184068280124/0 | 0.0 | 40/27 | 20 | 40/0 | 0/20 | 168/148 |
| market_recent155_compact_depth2 | 2026-10-10 | serie_a | True | 5/20 | 1/1 | 0.0 | 35/22 | 15 | 30/5 | 0/15 | 168/149 |
| market_recent155_compact_depth2 | 2026-10-11 | bundesliga | True | 40/80 | 0.347101042139/0.285900686723 | 0.0 | 35/26 | 22 | 35/0 | 7/15 | 202/201 |
| market_recent155_compact_depth2 | 2026-10-11 | la_liga | True | 5/40 | 1/1 | 0.4 | 44/34 | 14 | 17/27 | 0/14 | 149/148 |
| market_recent155_compact_depth2 | 2026-10-11 | ligue_1 | True | 0/40 | 0/1 | 0.0 | 45/27 | 12 | 37/8 | 0/12 | 183/182 |
| market_recent155_compact_depth2 | 2026-10-11 | premier_league | True | 10/20 | 1/0.775881987357 | 0.0 | 40/24 | 20 | 35/5 | 0/20 | 168/167 |
| market_recent155_compact_depth2 | 2026-10-11 | serie_a | True | 5/40 | 1/1 | 0.0 | 36/23 | 14 | 29/7 | 0/14 | 168/167 |
| market_recent155_compact_depth2 | 2026-10-12 | la_liga | True | 5/40 | 1/1 | 0.5 | 44/35 | 16 | 15/29 | 0/16 | 147/146 |
| market_recent155_compact_depth2 | 2026-10-12 | ligue_1 | True | 0/20 | 0/1 | 0.0 | 44/26 | 17 | 35/9 | 0/17 | 183/182 |
| market_recent155_compact_depth2 | 2026-10-12 | serie_a | True | 5/40 | 1/1 | 0.0 | 36/25 | 16 | 26/10 | 0/16 | 168/167 |
| market_recent155_compact_depth2 | 2026-10-13 | la_liga | True | 5/20 | 0.767546125247/1 | 0.5 | 41/31 | 15 | 9/32 | 0/15 | 142/141 |
| market_recent155_compact_depth2 | 2026-10-13 | premier_league | True | 0/20 | 0/0.736031628357 | 0.0 | 43/26 | 20 | 34/9 | 0/20 | 168/166 |
| market_recent155_compact_depth2 | 2026-10-13 | serie_a | True | 5/40 | 1/1 | 0.0 | 37/27 | 15 | 24/13 | 0/15 | 168/167 |
| market_recent155_compact_depth2 | 2026-10-17 | bundesliga | True | 40/80 | 0.386479168851/0.221008416072 | 0.0 | 40/29 | 18 | 40/0 | 0/18 | 196/190 |
| market_recent155_compact_depth2 | 2026-10-17 | la_liga | True | 5/40 | 0.414885827964/1 | 0.7 | 37/28 | 12 | 1/36 | 0/12 | 145/141 |
| market_recent155_compact_depth2 | 2026-10-17 | ligue_1 | True | 0/20 | 0/1 | 0.0 | 43/27 | 16 | 32/11 | 0/16 | 187/182 |
| market_recent155_compact_depth2 | 2026-10-17 | premier_league | True | 0/5 | 0/1 | 0.0 | 43/26 | 20 | 33/10 | 0/20 | 168/164 |
| market_recent155_compact_depth2 | 2026-10-17 | serie_a | True | 5/40 | 1/1 | 0.0 | 40/29 | 12 | 22/18 | 0/12 | 168/164 |
| market_recent155_compact_depth2 | 2026-10-18 | bundesliga | True | 5/80 | 0.635527995079/0.501591877841 | 0.0 | 42/31 | 19 | 37/5 | 0/19 | 196/195 |
| market_recent155_compact_depth2 | 2026-10-18 | la_liga | True | 80/20 | 0.400397106021/0.681729879636 | 0.5 | 39/29 | 12 | 0/39 | 0/12 | 44/43 |
| market_recent155_compact_depth2 | 2026-10-18 | ligue_1 | True | 0/20 | 0/1 | 0.0 | 48/32 | 12 | 31/17 | 0/12 | 183/182 |
| market_recent155_compact_depth2 | 2026-10-18 | premier_league | True | 0/0 | 0/0 | 0.0 | 44/28 | 19 | 29/15 | 0/19 | 168/167 |
| market_recent155_compact_depth2 | 2026-10-18 | serie_a | True | 5/40 | 1/1 | 0.0 | 41/30 | 12 | 21/20 | 0/12 | 168/167 |
| market_recent155_compact_depth2 | 2026-10-19 | la_liga | True | 5/20 | 1/0.53419633332 | 0.5 | 40/30 | 14 | 0/40 | 0/14 | 44/43 |
| market_recent155_compact_depth2 | 2026-10-19 | ligue_1 | True | 0/10 | 0/1 | 0.0 | 47/31 | 17 | 29/18 | 0/17 | 183/182 |
| market_recent155_compact_depth2 | 2026-10-19 | serie_a | True | 20/40 | 1/1 | 0.0 | 39/31 | 15 | 18/21 | 0/15 | 168/167 |
| market_recent155_compact_depth2 | 2026-10-20 | la_liga | True | 5/20 | 1/0.0272761057154 | 0.0 | 42/31 | 12 | 0/42 | 0/12 | 44/43 |
| market_recent155_compact_depth2 | 2026-10-20 | premier_league | True | 0/0 | 0/0 | 0.0 | 47/29 | 19 | 27/20 | 0/19 | 169/167 |
| market_recent155_compact_depth2 | 2026-10-20 | serie_a | True | 20/40 | 1/1 | 0.0 | 43/35 | 12 | 17/26 | 0/12 | 164/163 |
| market_recent155_compact_depth2 | 2026-10-22 | la_liga | True | 5/0 | 0.679938648222/0 | 0.1 | 41/29 | 11 | 0/41 | 0/11 | 45/43 |
| market_recent155_compact_depth2 | 2026-10-24 | bundesliga | True | 0/80 | 0/0.267468657383 | 0.0 | 44/33 | 19 | 36/8 | 0/19 | 196/190 |
| market_recent155_compact_depth2 | 2026-10-24 | la_liga | True | 5/0 | 1/0 | 0.1 | 39/28 | 11 | 0/39 | 0/11 | 46/44 |
| market_recent155_compact_depth2 | 2026-10-24 | ligue_1 | True | 0/20 | 0/1 | 0.0 | 43/31 | 16 | 23/20 | 0/16 | 182/177 |
| market_recent155_compact_depth2 | 2026-10-24 | premier_league | True | 20/0 | 0.0693413803571/0 | 0.0 | 51/32 | 15 | 26/25 | 0/15 | 172/168 |
| market_recent155_compact_depth2 | 2026-10-24 | serie_a | True | 10/40 | 0.463097880051/1 | 0.0 | 44/34 | 12 | 16/28 | 0/12 | 167/163 |
| market_recent155_compact_depth2 | 2026-10-25 | bundesliga | True | 0/0 | 0/0 | 0.0 | 42/32 | 24 | 33/9 | 0/24 | 196/195 |
| market_recent155_compact_depth2 | 2026-10-25 | la_liga | True | 80/0 | 1/0 | -0.4 | 40/28 | 11 | 0/40 | 0/11 | 43/42 |
| market_recent155_compact_depth2 | 2026-10-25 | ligue_1 | True | 0/20 | 0/1 | 0.0 | 48/36 | 11 | 22/26 | 0/11 | 182/181 |
| market_recent155_compact_depth2 | 2026-10-25 | premier_league | True | 0/0 | 0/0 | 0.0 | 54/34 | 15 | 25/29 | 0/15 | 169/168 |
| market_recent155_compact_depth2 | 2026-10-25 | serie_a | True | 10/40 | 0.691889409933/1 | 0.0 | 43/34 | 13 | 13/30 | 0/13 | 167/166 |
| market_recent155_compact_depth2 | 2026-10-26 | bundesliga | True | 0/0 | 0/0 | 0.0 | 46/34 | 20 | 31/15 | 0/20 | 191/190 |
| market_recent155_compact_depth2 | 2026-10-26 | la_liga | True | 80/80 | 0.99774153043/0.25392683847 | -0.3 | 41/28 | 11 | 0/41 | 0/11 | 43/42 |
| market_recent155_compact_depth2 | 2026-10-26 | ligue_1 | True | 0/10 | 0/1 | 0.0 | 44/34 | 12 | 17/27 | 0/12 | 182/181 |
| market_recent155_compact_depth2 | 2026-10-26 | premier_league | True | 0/0 | 0/0 | 0.0 | 52/33 | 19 | 22/30 | 0/19 | 169/168 |
| market_recent155_compact_depth2 | 2026-10-26 | serie_a | True | 10/40 | 0.978714333201/1 | 0.0 | 44/35 | 16 | 12/32 | 0/16 | 162/161 |
| market_recent155_compact_depth2 | 2026-10-27 | la_liga | True | 80/80 | 0.864341288489/0.478366193814 | 0.2 | 39/28 | 11 | 0/39 | 0/11 | 43/42 |
| market_recent155_compact_depth2 | 2026-10-28 | serie_a | True | 10/40 | 0.73370076496/1 | 0.0 | 44/36 | 14 | 8/36 | 0/14 | 163/161 |
| market_recent155_compact_depth2 | 2026-10-29 | serie_a | True | 5/40 | 1/0.977917911091 | 0.0 | 43/35 | 15 | 5/38 | 0/15 | 157/156 |
| market_recent155_compact_depth2 | 2026-10-30 | serie_a | True | 10/40 | 0.229880539715/0.912506142325 | 0.0 | 40/32 | 18 | 0/40 | 0/18 | 48/47 |
| market_recent155_expanded_depth1 | 2026-09-04 | la_liga | True | 80/10 | 1/0.984351871098 | 0.0 | 26/21 | 20 | 26/0 | 20/0 | 145/43 |
| market_recent155_expanded_depth1 | 2026-09-05 | la_liga | True | 80/0 | 1/0 | 0.1 | 26/22 | 18 | 26/0 | 17/1 | 145/144 |
| market_recent155_expanded_depth1 | 2026-09-06 | la_liga | True | 80/5 | 1/0.745592023083 | 0.0 | 26/21 | 18 | 26/0 | 15/3 | 145/144 |
| market_recent155_expanded_depth1 | 2026-09-07 | la_liga | True | 40/20 | 1/1 | 0.0 | 31/25 | 15 | 31/0 | 9/6 | 138/137 |
| market_recent155_expanded_depth1 | 2026-09-08 | la_liga | True | 80/20 | 1/1 | 0.1 | 38/31 | 10 | 38/0 | 1/9 | 138/137 |
| market_recent155_expanded_depth1 | 2026-09-12 | la_liga | True | 80/20 | 1/1 | 0.6 | 38/31 | 11 | 38/0 | 0/11 | 141/137 |
| market_recent155_expanded_depth1 | 2026-09-12 | ligue_1 | True | 5/0 | 0.42904226514/0 | 0.0 | 41/26 | 16 | 41/0 | 16/0 | 181/64 |
| market_recent155_expanded_depth1 | 2026-09-12 | premier_league | True | 5/0 | 1/0 | 0.8 | 33/23 | 17 | 33/0 | 17/0 | 151/40 |
| market_recent155_expanded_depth1 | 2026-09-12 | serie_a | True | 80/10 | 0.31315145709/1 | 0.0 | 29/17 | 16 | 29/0 | 16/0 | 153/43 |
| market_recent155_expanded_depth1 | 2026-09-13 | la_liga | True | 80/20 | 1/1 | 0.0 | 38/31 | 13 | 37/1 | 0/13 | 141/140 |
| market_recent155_expanded_depth1 | 2026-09-13 | ligue_1 | True | 5/0 | 0.120564735356/0 | 0.6 | 41/26 | 14 | 41/0 | 12/2 | 181/180 |
| market_recent155_expanded_depth1 | 2026-09-13 | premier_league | True | 5/0 | 1/0 | 0.5 | 37/25 | 17 | 37/0 | 12/5 | 148/147 |
| market_recent155_expanded_depth1 | 2026-09-13 | serie_a | True | 0/10 | 0/1 | 0.0 | 28/16 | 15 | 28/0 | 13/2 | 153/152 |
| market_recent155_expanded_depth1 | 2026-09-14 | la_liga | True | 80/40 | 1/1 | 0.6 | 38/31 | 15 | 35/3 | 0/15 | 141/140 |
| market_recent155_expanded_depth1 | 2026-09-14 | ligue_1 | True | 5/0 | 0.489338404779/0 | 0.5 | 39/25 | 19 | 39/0 | 11/8 | 177/176 |
| market_recent155_expanded_depth1 | 2026-09-14 | serie_a | True | 0/10 | 0/1 | 0.0 | 27/15 | 17 | 27/0 | 12/5 | 153/152 |
| market_recent155_expanded_depth1 | 2026-09-15 | la_liga | True | 80/40 | 1/1 | 0.2 | 38/32 | 14 | 32/6 | 0/14 | 141/140 |
| market_recent155_expanded_depth1 | 2026-09-15 | premier_league | True | 0/0 | 0/0 | 0.5 | 36/25 | 20 | 36/0 | 11/9 | 149/147 |
| market_recent155_expanded_depth1 | 2026-09-15 | serie_a | True | 0/10 | 0/1 | 0.0 | 30/17 | 15 | 30/0 | 8/7 | 150/149 |
| market_recent155_expanded_depth1 | 2026-09-16 | la_liga | True | 80/40 | 1/1 | 0.2 | 39/31 | 12 | 30/9 | 0/12 | 137/136 |
| market_recent155_expanded_depth1 | 2026-09-17 | la_liga | True | 80/20 | 0.677254208101/1 | -0.1 | 40/31 | 13 | 29/11 | 0/13 | 137/136 |
| market_recent155_expanded_depth1 | 2026-09-18 | la_liga | True | 80/40 | 0.608405319724/1 | -0.2 | 39/30 | 13 | 25/14 | 0/13 | 137/136 |
| market_recent155_expanded_depth1 | 2026-09-19 | bundesliga | True | 80/0 | 0.781794878837/0 | -0.2 | 36/26 | 14 | 36/0 | 14/0 | 189/63 |
| market_recent155_expanded_depth1 | 2026-09-19 | la_liga | True | 80/20 | 0.917419356705/1 | -0.2 | 42/31 | 11 | 24/18 | 0/11 | 137/136 |
| market_recent155_expanded_depth1 | 2026-09-19 | ligue_1 | True | 5/0 | 0.674804611455/0 | 0.7 | 42/27 | 16 | 42/0 | 7/9 | 181/176 |
| market_recent155_expanded_depth1 | 2026-09-19 | premier_league | True | 5/0 | 1/0 | 0.0 | 32/22 | 20 | 32/0 | 10/10 | 151/147 |
| market_recent155_expanded_depth1 | 2026-09-19 | serie_a | True | 0/10 | 0/0.0661323836939 | 0.0 | 30/17 | 15 | 30/0 | 5/10 | 153/149 |
| market_recent155_expanded_depth1 | 2026-09-20 | bundesliga | True | 80/0 | 0.877594706455/0 | -0.3 | 33/24 | 18 | 33/0 | 13/5 | 189/188 |
| market_recent155_expanded_depth1 | 2026-09-20 | la_liga | True | 80/20 | 1/1 | -0.3 | 43/31 | 12 | 23/20 | 0/12 | 134/133 |
| market_recent155_expanded_depth1 | 2026-09-20 | ligue_1 | True | 5/0 | 0.812959546572/0 | 0.5 | 41/26 | 16 | 41/0 | 5/11 | 181/180 |
| market_recent155_expanded_depth1 | 2026-09-20 | premier_league | True | 5/0 | 1/0 | 0.0 | 32/22 | 24 | 32/0 | 9/15 | 151/150 |
| market_recent155_expanded_depth1 | 2026-09-20 | serie_a | True | 0/10 | 0/1 | 0.0 | 32/20 | 13 | 32/0 | 0/13 | 153/152 |
| market_recent155_expanded_depth1 | 2026-09-21 | bundesliga | True | 80/0 | 0.604705946607/0 | -0.2 | 35/26 | 18 | 35/0 | 10/8 | 189/188 |
| market_recent155_expanded_depth1 | 2026-09-21 | la_liga | True | 80/40 | 1/1 | -0.2 | 42/31 | 15 | 21/21 | 0/15 | 134/133 |
| market_recent155_expanded_depth1 | 2026-09-21 | ligue_1 | True | 5/80 | 1/0.0325491359101 | 0.2 | 42/27 | 17 | 42/0 | 0/17 | 170/169 |
| market_recent155_expanded_depth1 | 2026-09-21 | serie_a | True | 10/0 | 0.169291478538/0 | 0.0 | 33/20 | 16 | 31/2 | 0/16 | 153/152 |
| market_recent155_expanded_depth1 | 2026-10-10 | bundesliga | True | 20/5 | 1/1 | 0.0 | 35/26 | 17 | 35/0 | 8/9 | 203/184 |
| market_recent155_expanded_depth1 | 2026-10-10 | la_liga | True | 80/40 | 1/1 | 0.0 | 44/34 | 15 | 20/24 | 0/15 | 149/130 |
| market_recent155_expanded_depth1 | 2026-10-10 | ligue_1 | True | 5/80 | 0.614656954844/1 | 0.0 | 42/26 | 16 | 40/2 | 0/16 | 188/169 |
| market_recent155_expanded_depth1 | 2026-10-10 | premier_league | True | 80/0 | 1/0 | 0.0 | 40/27 | 20 | 40/0 | 0/20 | 168/148 |
| market_recent155_expanded_depth1 | 2026-10-10 | serie_a | True | 0/80 | 0/1 | 0.0 | 35/22 | 15 | 30/5 | 0/15 | 168/149 |
| market_recent155_expanded_depth1 | 2026-10-11 | bundesliga | True | 80/5 | 0.526622243739/1 | -0.1 | 35/26 | 22 | 35/0 | 7/15 | 202/201 |
| market_recent155_expanded_depth1 | 2026-10-11 | la_liga | True | 80/40 | 0.955442858472/1 | 0.0 | 44/34 | 14 | 17/27 | 0/14 | 149/148 |
| market_recent155_expanded_depth1 | 2026-10-11 | ligue_1 | True | 5/80 | 0.513989597951/0.82090226308 | 0.0 | 45/27 | 12 | 37/8 | 0/12 | 183/182 |
| market_recent155_expanded_depth1 | 2026-10-11 | premier_league | True | 40/80 | 1/1 | -0.1 | 40/24 | 20 | 35/5 | 0/20 | 168/167 |
| market_recent155_expanded_depth1 | 2026-10-11 | serie_a | True | 10/80 | 0.374005292832/1 | 0.0 | 36/23 | 14 | 29/7 | 0/14 | 168/167 |
| market_recent155_expanded_depth1 | 2026-10-12 | la_liga | True | 80/40 | 1/1 | 0.1 | 44/35 | 16 | 15/29 | 0/16 | 147/146 |
| market_recent155_expanded_depth1 | 2026-10-12 | ligue_1 | True | 5/80 | 0.395407207304/1 | 0.0 | 44/26 | 17 | 35/9 | 0/17 | 183/182 |
| market_recent155_expanded_depth1 | 2026-10-12 | serie_a | True | 10/40 | 1/1 | 0.0 | 36/25 | 16 | 26/10 | 0/16 | 168/167 |
| market_recent155_expanded_depth1 | 2026-10-13 | la_liga | True | 80/40 | 0.41025947393/1 | 0.5 | 41/31 | 15 | 9/32 | 0/15 | 142/141 |
| market_recent155_expanded_depth1 | 2026-10-13 | premier_league | True | 5/80 | 1/1 | 0.0 | 43/26 | 20 | 34/9 | 0/20 | 168/166 |
| market_recent155_expanded_depth1 | 2026-10-13 | serie_a | True | 10/80 | 1/1 | 0.6 | 37/27 | 15 | 24/13 | 0/15 | 168/167 |
| market_recent155_expanded_depth1 | 2026-10-17 | bundesliga | True | 20/80 | 1/0.168350962938 | -0.1 | 40/29 | 18 | 40/0 | 0/18 | 196/190 |
| market_recent155_expanded_depth1 | 2026-10-17 | la_liga | True | 80/80 | 0.508678846785/1 | 0.7 | 37/28 | 12 | 1/36 | 0/12 | 145/141 |
| market_recent155_expanded_depth1 | 2026-10-17 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 43/27 | 16 | 32/11 | 0/16 | 187/182 |
| market_recent155_expanded_depth1 | 2026-10-17 | premier_league | True | 5/80 | 0.374480302118/1 | 0.0 | 43/26 | 20 | 33/10 | 0/20 | 168/164 |
| market_recent155_expanded_depth1 | 2026-10-17 | serie_a | True | 5/80 | 0.351455068231/0.598828596598 | 0.0 | 40/29 | 12 | 22/18 | 0/12 | 168/164 |
| market_recent155_expanded_depth1 | 2026-10-18 | bundesliga | True | 20/80 | 1/0.885850948745 | 0.0 | 42/31 | 19 | 37/5 | 0/19 | 196/195 |
| market_recent155_expanded_depth1 | 2026-10-18 | la_liga | True | 80/80 | 0.46686101108/0.752839632163 | 0.6 | 39/29 | 12 | 0/39 | 0/12 | 44/43 |
| market_recent155_expanded_depth1 | 2026-10-18 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 48/32 | 12 | 31/17 | 0/12 | 183/182 |
| market_recent155_expanded_depth1 | 2026-10-18 | premier_league | True | 0/5 | 0/1 | 0.0 | 44/28 | 19 | 29/15 | 0/19 | 168/167 |
| market_recent155_expanded_depth1 | 2026-10-18 | serie_a | True | 5/80 | 0.99301032806/0.501520588691 | 0.0 | 41/30 | 12 | 21/20 | 0/12 | 168/167 |
| market_recent155_expanded_depth1 | 2026-10-19 | la_liga | True | 80/80 | 0.381977543067/0.725010864276 | 0.5 | 40/30 | 14 | 0/40 | 0/14 | 44/43 |
| market_recent155_expanded_depth1 | 2026-10-19 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 47/31 | 17 | 29/18 | 0/17 | 183/182 |
| market_recent155_expanded_depth1 | 2026-10-19 | serie_a | True | 10/80 | 0.984369840459/0.447329099606 | 0.0 | 39/31 | 15 | 18/21 | 0/15 | 168/167 |
| market_recent155_expanded_depth1 | 2026-10-20 | la_liga | True | 80/80 | 0.342714550126/0.60721179594 | 0.4 | 42/31 | 12 | 0/42 | 0/12 | 44/43 |
| market_recent155_expanded_depth1 | 2026-10-20 | premier_league | True | 5/80 | 1/0.819027475465 | 0.0 | 47/29 | 19 | 27/20 | 0/19 | 169/167 |
| market_recent155_expanded_depth1 | 2026-10-20 | serie_a | True | 10/80 | 1/0.544709443843 | 0.0 | 43/35 | 12 | 17/26 | 0/12 | 164/163 |
| market_recent155_expanded_depth1 | 2026-10-22 | la_liga | True | 80/80 | 0.133083459053/0.378071352056 | 0.4 | 41/29 | 11 | 0/41 | 0/11 | 45/43 |
| market_recent155_expanded_depth1 | 2026-10-24 | bundesliga | True | 20/80 | 1/0.980603046605 | 0.0 | 44/33 | 19 | 36/8 | 0/19 | 196/190 |
| market_recent155_expanded_depth1 | 2026-10-24 | la_liga | True | 80/80 | 0.185173431065/0.214610973913 | 0.1 | 39/28 | 11 | 0/39 | 0/11 | 46/44 |
| market_recent155_expanded_depth1 | 2026-10-24 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 43/31 | 16 | 23/20 | 0/16 | 182/177 |
| market_recent155_expanded_depth1 | 2026-10-24 | premier_league | True | 5/80 | 1/0.751080624675 | 0.0 | 51/32 | 15 | 26/25 | 0/15 | 172/168 |
| market_recent155_expanded_depth1 | 2026-10-24 | serie_a | True | 0/80 | 0/0.52840323574 | 0.0 | 44/34 | 12 | 16/28 | 0/12 | 167/163 |
| market_recent155_expanded_depth1 | 2026-10-25 | bundesliga | True | 20/80 | 1/1 | 0.0 | 42/32 | 24 | 33/9 | 0/24 | 196/195 |
| market_recent155_expanded_depth1 | 2026-10-25 | la_liga | True | 80/80 | 0.731895394889/0.810707147335 | 0.0 | 40/28 | 11 | 0/40 | 0/11 | 43/42 |
| market_recent155_expanded_depth1 | 2026-10-25 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 48/36 | 11 | 22/26 | 0/11 | 182/181 |
| market_recent155_expanded_depth1 | 2026-10-25 | premier_league | True | 5/5 | 1/1 | 0.0 | 54/34 | 15 | 25/29 | 0/15 | 169/168 |
| market_recent155_expanded_depth1 | 2026-10-25 | serie_a | True | 5/80 | 1/0.50881127597 | -0.1 | 43/34 | 13 | 13/30 | 0/13 | 167/166 |
| market_recent155_expanded_depth1 | 2026-10-26 | bundesliga | True | 0/80 | 0/0.821156445688 | 0.0 | 46/34 | 20 | 31/15 | 0/20 | 191/190 |
| market_recent155_expanded_depth1 | 2026-10-26 | la_liga | True | 80/80 | 0.713207465665/0.660927461917 | 0.0 | 41/28 | 11 | 0/41 | 0/11 | 43/42 |
| market_recent155_expanded_depth1 | 2026-10-26 | ligue_1 | True | 0/40 | 0/1 | 0.0 | 44/34 | 12 | 17/27 | 0/12 | 182/181 |
| market_recent155_expanded_depth1 | 2026-10-26 | premier_league | True | 5/80 | 0.808389191702/0.203037407541 | 0.0 | 52/33 | 19 | 22/30 | 0/19 | 169/168 |
| market_recent155_expanded_depth1 | 2026-10-26 | serie_a | True | 5/80 | 1/0.845242524789 | 0.0 | 44/35 | 16 | 12/32 | 0/16 | 162/161 |
| market_recent155_expanded_depth1 | 2026-10-27 | la_liga | True | 80/80 | 0.521767850126/1 | 0.3 | 39/28 | 11 | 0/39 | 0/11 | 43/42 |
| market_recent155_expanded_depth1 | 2026-10-28 | serie_a | True | 10/80 | 1/0.775485100598 | 0.0 | 44/36 | 14 | 8/36 | 0/14 | 163/161 |
| market_recent155_expanded_depth1 | 2026-10-29 | serie_a | True | 10/80 | 1/0.413124446301 | -0.1 | 43/35 | 15 | 5/38 | 0/15 | 157/156 |
| market_recent155_expanded_depth1 | 2026-10-30 | serie_a | True | 10/80 | 1/0.374325294997 | 0.0 | 40/32 | 18 | 0/40 | 0/18 | 48/47 |
| market_recent155_expanded_depth2 | 2026-09-04 | la_liga | True | 80/20 | 1/0.596319385343 | 0.2 | 26/21 | 20 | 26/0 | 20/0 | 145/43 |
| market_recent155_expanded_depth2 | 2026-09-05 | la_liga | True | 80/0 | 1/0 | 0.1 | 26/22 | 18 | 26/0 | 17/1 | 145/144 |
| market_recent155_expanded_depth2 | 2026-09-06 | la_liga | True | 80/5 | 1/0.680961112675 | 0.2 | 26/21 | 18 | 26/0 | 15/3 | 145/144 |
| market_recent155_expanded_depth2 | 2026-09-07 | la_liga | True | 80/10 | 1/1 | 0.2 | 31/25 | 15 | 31/0 | 9/6 | 138/137 |
| market_recent155_expanded_depth2 | 2026-09-08 | la_liga | True | 80/10 | 1/1 | 0.1 | 38/31 | 10 | 38/0 | 1/9 | 138/137 |
| market_recent155_expanded_depth2 | 2026-09-12 | la_liga | True | 80/20 | 1/0.998793612803 | 0.8 | 38/31 | 11 | 38/0 | 0/11 | 141/137 |
| market_recent155_expanded_depth2 | 2026-09-12 | ligue_1 | True | 10/0 | 0.216735697387/0 | 0.0 | 41/26 | 16 | 41/0 | 16/0 | 181/64 |
| market_recent155_expanded_depth2 | 2026-09-12 | premier_league | True | 80/0 | 0.240426981508/0 | 0.6 | 33/23 | 17 | 33/0 | 17/0 | 151/40 |
| market_recent155_expanded_depth2 | 2026-09-12 | serie_a | True | 10/0 | 1/0 | 0.0 | 29/17 | 16 | 29/0 | 16/0 | 153/43 |
| market_recent155_expanded_depth2 | 2026-09-13 | la_liga | True | 80/20 | 1/0.998793612803 | 0.1 | 38/31 | 13 | 37/1 | 0/13 | 141/140 |
| market_recent155_expanded_depth2 | 2026-09-13 | ligue_1 | True | 0/0 | 0/0 | 0.6 | 41/26 | 14 | 41/0 | 12/2 | 181/180 |
| market_recent155_expanded_depth2 | 2026-09-13 | premier_league | True | 80/20 | 0.547445835527/1 | 0.1 | 37/25 | 17 | 37/0 | 12/5 | 148/147 |
| market_recent155_expanded_depth2 | 2026-09-13 | serie_a | True | 10/0 | 0.64157046304/0 | 0.0 | 28/16 | 15 | 28/0 | 13/2 | 153/152 |
| market_recent155_expanded_depth2 | 2026-09-14 | la_liga | True | 80/20 | 1/1 | 0.1 | 38/31 | 15 | 35/3 | 0/15 | 141/140 |
| market_recent155_expanded_depth2 | 2026-09-14 | ligue_1 | True | 0/0 | 0/0 | 0.6 | 39/25 | 19 | 39/0 | 11/8 | 177/176 |
| market_recent155_expanded_depth2 | 2026-09-14 | serie_a | True | 10/0 | 0.526964309867/0 | 0.3 | 27/15 | 17 | 27/0 | 12/5 | 153/152 |
| market_recent155_expanded_depth2 | 2026-09-15 | la_liga | True | 80/20 | 1/1 | 0.1 | 38/32 | 14 | 32/6 | 0/14 | 141/140 |
| market_recent155_expanded_depth2 | 2026-09-15 | premier_league | True | 80/20 | 0.295348659253/1 | 0.0 | 36/25 | 20 | 36/0 | 11/9 | 149/147 |
| market_recent155_expanded_depth2 | 2026-09-15 | serie_a | True | 10/0 | 0.382265566231/0 | 0.0 | 30/17 | 15 | 30/0 | 8/7 | 150/149 |
| market_recent155_expanded_depth2 | 2026-09-16 | la_liga | True | 80/20 | 0.68204999851/1 | 0.0 | 39/31 | 12 | 30/9 | 0/12 | 137/136 |
| market_recent155_expanded_depth2 | 2026-09-17 | la_liga | True | 80/20 | 0.178735184666/1 | 0.0 | 40/31 | 13 | 29/11 | 0/13 | 137/136 |
| market_recent155_expanded_depth2 | 2026-09-18 | la_liga | True | 80/20 | 0.217206408026/1 | 0.0 | 39/30 | 13 | 25/14 | 0/13 | 137/136 |
| market_recent155_expanded_depth2 | 2026-09-19 | bundesliga | True | 80/80 | 0.78742339213/0.0885790708852 | -0.2 | 36/26 | 14 | 36/0 | 14/0 | 189/63 |
| market_recent155_expanded_depth2 | 2026-09-19 | la_liga | True | 80/20 | 0.376569580706/1 | -0.1 | 42/31 | 11 | 24/18 | 0/11 | 137/136 |
| market_recent155_expanded_depth2 | 2026-09-19 | ligue_1 | True | 0/20 | 0/0.17537518719 | 0.6 | 42/27 | 16 | 42/0 | 7/9 | 181/176 |
| market_recent155_expanded_depth2 | 2026-09-19 | premier_league | True | 80/40 | 0.511285655322/1 | 0.0 | 32/22 | 20 | 32/0 | 10/10 | 151/147 |
| market_recent155_expanded_depth2 | 2026-09-19 | serie_a | True | 10/0 | 0.236025474387/0 | 0.0 | 30/17 | 15 | 30/0 | 5/10 | 153/149 |
| market_recent155_expanded_depth2 | 2026-09-20 | bundesliga | True | 80/80 | 0.704303787061/0.235884362195 | -0.3 | 33/24 | 18 | 33/0 | 13/5 | 189/188 |
| market_recent155_expanded_depth2 | 2026-09-20 | la_liga | True | 80/20 | 0.505723700756/1 | -0.2 | 43/31 | 12 | 23/20 | 0/12 | 134/133 |
| market_recent155_expanded_depth2 | 2026-09-20 | ligue_1 | True | 0/20 | 0/0.423359283695 | 0.6 | 41/26 | 16 | 41/0 | 5/11 | 181/180 |
| market_recent155_expanded_depth2 | 2026-09-20 | premier_league | True | 80/40 | 0.686413791199/1 | -0.3 | 32/22 | 24 | 32/0 | 9/15 | 151/150 |
| market_recent155_expanded_depth2 | 2026-09-20 | serie_a | True | 0/20 | 0/0.0135205088936 | 0.0 | 32/20 | 13 | 32/0 | 0/13 | 153/152 |
| market_recent155_expanded_depth2 | 2026-09-21 | bundesliga | True | 80/0 | 0.42091039552/0 | 0.0 | 35/26 | 18 | 35/0 | 10/8 | 189/188 |
| market_recent155_expanded_depth2 | 2026-09-21 | la_liga | True | 80/20 | 0.530059980402/1 | -0.2 | 42/31 | 15 | 21/21 | 0/15 | 134/133 |
| market_recent155_expanded_depth2 | 2026-09-21 | ligue_1 | True | 5/20 | 0.617491499802/0.859095990879 | 0.3 | 42/27 | 17 | 42/0 | 0/17 | 170/169 |
| market_recent155_expanded_depth2 | 2026-09-21 | serie_a | True | 5/0 | 1/0 | 0.0 | 33/20 | 16 | 31/2 | 0/16 | 153/152 |
| market_recent155_expanded_depth2 | 2026-10-10 | bundesliga | True | 80/80 | 0.356006645764/0.255243590775 | 0.0 | 35/26 | 17 | 35/0 | 8/9 | 203/184 |
| market_recent155_expanded_depth2 | 2026-10-10 | la_liga | True | 80/40 | 0.504195320205/1 | 0.0 | 44/34 | 15 | 20/24 | 0/15 | 149/130 |
| market_recent155_expanded_depth2 | 2026-10-10 | ligue_1 | True | 0/20 | 0/1 | 0.3 | 42/26 | 16 | 40/2 | 0/16 | 188/169 |
| market_recent155_expanded_depth2 | 2026-10-10 | premier_league | True | 80/10 | 1/0.0379341680045 | -0.2 | 40/27 | 20 | 40/0 | 0/20 | 168/148 |
| market_recent155_expanded_depth2 | 2026-10-10 | serie_a | True | 10/20 | 0.7059897747/1 | 0.0 | 35/22 | 15 | 30/5 | 0/15 | 168/149 |
| market_recent155_expanded_depth2 | 2026-10-11 | bundesliga | True | 80/80 | 0.365441869756/0.387538070314 | -0.1 | 35/26 | 22 | 35/0 | 7/15 | 202/201 |
| market_recent155_expanded_depth2 | 2026-10-11 | la_liga | True | 80/40 | 0.463396515237/1 | 0.0 | 44/34 | 14 | 17/27 | 0/14 | 149/148 |
| market_recent155_expanded_depth2 | 2026-10-11 | ligue_1 | True | 5/80 | 1/1 | 0.0 | 45/27 | 12 | 37/8 | 0/12 | 183/182 |
| market_recent155_expanded_depth2 | 2026-10-11 | premier_league | True | 40/80 | 1/1 | -0.3 | 40/24 | 20 | 35/5 | 0/20 | 168/167 |
| market_recent155_expanded_depth2 | 2026-10-11 | serie_a | True | 10/20 | 0.243360351016/1 | 0.0 | 36/23 | 14 | 29/7 | 0/14 | 168/167 |
| market_recent155_expanded_depth2 | 2026-10-12 | la_liga | True | 80/40 | 0.478686030526/1 | 0.3 | 44/35 | 16 | 15/29 | 0/16 | 147/146 |
| market_recent155_expanded_depth2 | 2026-10-12 | ligue_1 | True | 5/40 | 0.704464363234/1 | 0.0 | 44/26 | 17 | 35/9 | 0/17 | 183/182 |
| market_recent155_expanded_depth2 | 2026-10-12 | serie_a | True | 10/20 | 0.266037411375/1 | 0.0 | 36/25 | 16 | 26/10 | 0/16 | 168/167 |
| market_recent155_expanded_depth2 | 2026-10-13 | la_liga | True | 80/40 | 0.165349337891/1 | 0.5 | 41/31 | 15 | 9/32 | 0/15 | 142/141 |
| market_recent155_expanded_depth2 | 2026-10-13 | premier_league | True | 80/80 | 0.200703969359/1 | 0.0 | 43/26 | 20 | 34/9 | 0/20 | 168/166 |
| market_recent155_expanded_depth2 | 2026-10-13 | serie_a | True | 5/80 | 0.416233486559/1 | 0.6 | 37/27 | 15 | 24/13 | 0/15 | 168/167 |
| market_recent155_expanded_depth2 | 2026-10-17 | bundesliga | True | 20/80 | 0.442504325833/0.326864620541 | 0.0 | 40/29 | 18 | 40/0 | 0/18 | 196/190 |
| market_recent155_expanded_depth2 | 2026-10-17 | la_liga | True | 80/80 | 0.184710956025/1 | 0.8 | 37/28 | 12 | 1/36 | 0/12 | 145/141 |
| market_recent155_expanded_depth2 | 2026-10-17 | ligue_1 | True | 5/80 | 0.927976079419/1 | 0.0 | 43/27 | 16 | 32/11 | 0/16 | 187/182 |
| market_recent155_expanded_depth2 | 2026-10-17 | premier_league | True | 80/80 | 0.246029468585/1 | 0.0 | 43/26 | 20 | 33/10 | 0/20 | 168/164 |
| market_recent155_expanded_depth2 | 2026-10-17 | serie_a | True | 5/80 | 0.473438157262/0.766322199435 | 0.0 | 40/29 | 12 | 22/18 | 0/12 | 168/164 |
| market_recent155_expanded_depth2 | 2026-10-18 | bundesliga | True | 10/80 | 0.369060414768/1 | 0.0 | 42/31 | 19 | 37/5 | 0/19 | 196/195 |
| market_recent155_expanded_depth2 | 2026-10-18 | la_liga | True | 80/80 | 0.25026896313/0.774893591625 | 0.6 | 39/29 | 12 | 0/39 | 0/12 | 44/43 |
| market_recent155_expanded_depth2 | 2026-10-18 | ligue_1 | True | 0/40 | 0/1 | 0.0 | 48/32 | 12 | 31/17 | 0/12 | 183/182 |
| market_recent155_expanded_depth2 | 2026-10-18 | premier_league | True | 80/20 | 0.220603191745/0.881103662388 | 0.0 | 44/28 | 19 | 29/15 | 0/19 | 168/167 |
| market_recent155_expanded_depth2 | 2026-10-18 | serie_a | True | 5/80 | 1/0.690755813452 | 0.0 | 41/30 | 12 | 21/20 | 0/12 | 168/167 |
| market_recent155_expanded_depth2 | 2026-10-19 | la_liga | True | 80/80 | 0.238333859924/0.750465845439 | 0.5 | 40/30 | 14 | 0/40 | 0/14 | 44/43 |
| market_recent155_expanded_depth2 | 2026-10-19 | ligue_1 | True | 0/80 | 0/0.774115031965 | 0.0 | 47/31 | 17 | 29/18 | 0/17 | 183/182 |
| market_recent155_expanded_depth2 | 2026-10-19 | serie_a | True | 5/20 | 1/1 | 0.0 | 39/31 | 15 | 18/21 | 0/15 | 168/167 |
| market_recent155_expanded_depth2 | 2026-10-20 | la_liga | True | 80/80 | 0.176306229234/0.615845242086 | 0.5 | 42/31 | 12 | 0/42 | 0/12 | 44/43 |
| market_recent155_expanded_depth2 | 2026-10-20 | premier_league | True | 80/80 | 0.445045765353/0.803311372056 | 0.0 | 47/29 | 19 | 27/20 | 0/19 | 169/167 |
| market_recent155_expanded_depth2 | 2026-10-20 | serie_a | True | 5/80 | 1/0.735621086375 | 0.0 | 43/35 | 12 | 17/26 | 0/12 | 164/163 |
| market_recent155_expanded_depth2 | 2026-10-22 | la_liga | True | 80/80 | 0.105447685552/0.472538535806 | 0.5 | 41/29 | 11 | 0/41 | 0/11 | 45/43 |
| market_recent155_expanded_depth2 | 2026-10-24 | bundesliga | True | 10/80 | 1/1 | 0.0 | 44/33 | 19 | 36/8 | 0/19 | 196/190 |
| market_recent155_expanded_depth2 | 2026-10-24 | la_liga | True | 20/80 | 0.483252888736/0.304870840023 | 0.2 | 39/28 | 11 | 0/39 | 0/11 | 46/44 |
| market_recent155_expanded_depth2 | 2026-10-24 | ligue_1 | True | 0/80 | 0/1 | 0.0 | 43/31 | 16 | 23/20 | 0/16 | 182/177 |
| market_recent155_expanded_depth2 | 2026-10-24 | premier_league | True | 80/80 | 0.121270236045/0.907026268596 | 0.0 | 51/32 | 15 | 26/25 | 0/15 | 172/168 |
| market_recent155_expanded_depth2 | 2026-10-24 | serie_a | True | 5/80 | 1/0.723108269865 | 0.0 | 44/34 | 12 | 16/28 | 0/12 | 167/163 |
| market_recent155_expanded_depth2 | 2026-10-25 | bundesliga | True | 10/80 | 0.946831296055/1 | 0.0 | 42/32 | 24 | 33/9 | 0/24 | 196/195 |
| market_recent155_expanded_depth2 | 2026-10-25 | la_liga | True | 20/80 | 1/0.983503473718 | 0.0 | 40/28 | 11 | 0/40 | 0/11 | 43/42 |
| market_recent155_expanded_depth2 | 2026-10-25 | ligue_1 | True | 0/40 | 0/1 | 0.0 | 48/36 | 11 | 22/26 | 0/11 | 182/181 |
| market_recent155_expanded_depth2 | 2026-10-25 | premier_league | True | 80/80 | 0.146267788407/0.663501306238 | 0.0 | 54/34 | 15 | 25/29 | 0/15 | 169/168 |
| market_recent155_expanded_depth2 | 2026-10-25 | serie_a | True | 5/80 | 1/0.65757247358 | 0.0 | 43/34 | 13 | 13/30 | 0/13 | 167/166 |
| market_recent155_expanded_depth2 | 2026-10-26 | bundesliga | True | 0/80 | 0/1 | 0.0 | 46/34 | 20 | 31/15 | 0/20 | 191/190 |
| market_recent155_expanded_depth2 | 2026-10-26 | la_liga | True | 20/80 | 1/0.678946964223 | -0.1 | 41/28 | 11 | 0/41 | 0/11 | 43/42 |
| market_recent155_expanded_depth2 | 2026-10-26 | ligue_1 | True | 0/20 | 0/1 | 0.0 | 44/34 | 12 | 17/27 | 0/12 | 182/181 |
| market_recent155_expanded_depth2 | 2026-10-26 | premier_league | True | 80/80 | 0.0140122272553/0.636852113233 | 0.0 | 52/33 | 19 | 22/30 | 0/19 | 169/168 |
| market_recent155_expanded_depth2 | 2026-10-26 | serie_a | True | 5/80 | 1/0.971605041897 | 0.0 | 44/35 | 16 | 12/32 | 0/16 | 162/161 |
| market_recent155_expanded_depth2 | 2026-10-27 | la_liga | True | 20/80 | 0.926213332501/1 | 0.0 | 39/28 | 11 | 0/39 | 0/11 | 43/42 |
| market_recent155_expanded_depth2 | 2026-10-28 | serie_a | True | 5/80 | 1/0.836354289845 | 0.0 | 44/36 | 14 | 8/36 | 0/14 | 163/161 |
| market_recent155_expanded_depth2 | 2026-10-29 | serie_a | True | 5/80 | 1/0.54048039633 | 0.0 | 43/35 | 15 | 5/38 | 0/15 | 157/156 |
| market_recent155_expanded_depth2 | 2026-10-30 | serie_a | True | 5/80 | 1/0.484718967968 | 0.1 | 40/32 | 18 | 0/40 | 0/18 | 48/47 |

新增最高market_recent155_expanded_depth1_round94_25混淆矩阵[[95, 0, 23], [38, 7, 18], [34, 1, 42]]；平局命中7，误报1。
整日bootstrap：{'method': 'resample_whole_Beijing_days_across_leagues_with_replacement', 'repetitions': 10000, 'seed': 731, 'blocks': 31, 'denominator': 'variable_bootstrap_size_original_evaluation_remains_258', 'accuracy_percentile95_percent': [48.561151079136685, 62.85744424352019], 'accuracy_delta_vs_round94_percentile95_points': [-5.622489959839357, -1.0], 'positive_delta_fraction_descriptive_only': 0.0028, 'selection_bias_corrected': False, 'not_future_success_probability': True}。
外层独立352次；额外OOF唯一拟合732次；二元收缩4224组，偏移4576组，NLL分解352组，最大标量误差5.22e-15。
354方案全量/五联赛/两月2832组指标全部复算；不筛目标、不拼接联赛赢家、不激活生产。
