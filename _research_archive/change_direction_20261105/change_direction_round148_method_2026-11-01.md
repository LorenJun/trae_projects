# 第148轮：平局与条件主客两级趋势树

真实三盘训练池1433场，完整目标258场、88折。新增最高149/258，继承历史最高153/258；目标至少168/258。
风险：同一队列已反复研究，选择偏差未校正，没有未触碰留出集；平局分支改变可能同时损伤主客排序。整日bootstrap仅为描述，不证明泛化。
同联赛严格目标北京日前75%日期分段；旧季权重0.25。两个二元树分别拟合平局与非平局中的主胜，每轮两个树。平局在条件主客分支权重为0，完整身份清单保留。两级sigmoid组合主/平/客三类概率。以加权三类NLL联合选择0/5/10/20/40/80轮与连续收缩，完整历史重拟合。0轮/0权重/资格不足精确market。
四个纯模型及八项固定融合，全目标输出；270候选项与258目标场次是不同分母。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_hierarchy148_compact_depth1 | 140 | 54.2636 | 0.964695 | 0.571810 | 0.044712 | 5/28 |
| market_hierarchy148_compact_depth1_market25 | 138 | 53.4884 | 0.960595 | 0.569444 | 0.083711 | 5/28 |
| market_hierarchy148_compact_depth1_round94_25 | 145 | 56.2016 | 0.959914 | 0.568997 | 0.074887 | 3/28 |
| market_hierarchy148_compact_depth2 | 139 | 53.8760 | 0.968187 | 0.575006 | 0.056894 | 6/30 |
| market_hierarchy148_compact_depth2_market25 | 138 | 53.4884 | 0.961399 | 0.570179 | 0.078694 | 5/27 |
| market_hierarchy148_compact_depth2_round94_25 | 146 | 56.5891 | 0.960837 | 0.569782 | 0.073975 | 6/30 |
| market_hierarchy148_expanded_depth1 | 139 | 53.8760 | 0.965063 | 0.572166 | 0.037815 | 5/32 |
| market_hierarchy148_expanded_depth1_market25 | 139 | 53.8760 | 0.960500 | 0.569383 | 0.065854 | 4/27 |
| market_hierarchy148_expanded_depth1_round94_25 | 149 | 57.7519 | 0.959736 | 0.569040 | 0.061003 | 3/28 |
| market_hierarchy148_expanded_depth2 | 141 | 54.6512 | 0.963781 | 0.572354 | 0.045251 | 6/32 |
| market_hierarchy148_expanded_depth2_market25 | 141 | 54.6512 | 0.960042 | 0.569295 | 0.063138 | 4/26 |
| market_hierarchy148_expanded_depth2_round94_25 | 147 | 56.9767 | 0.959489 | 0.568964 | 0.057261 | 6/31 |

| 模型 | 学习折/88 | 0/5/10/20/40/80折数 | 0权重目标 | 资格不足目标 |
|---|---:|---|---:|---:|
| market_hierarchy148_compact_depth1 | 88 | 35/21/2/1/3/26 | 108 | 0 |
| market_hierarchy148_compact_depth2 | 88 | 33/15/3/21/7/9 | 101 | 0 |
| market_hierarchy148_expanded_depth1 | 88 | 16/10/14/15/20/13 | 57 | 0 |
| market_hierarchy148_expanded_depth2 | 88 | 22/11/13/17/10/15 | 73 | 0 |

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_hierarchy148_compact_depth1 | market_draw147_compact_depth1 | 5/3 | 2 | 0.005826 | 0.001874 |
| market_hierarchy148_compact_depth1 | market_shrink146_compact_depth1 | 4/4 | 0 | 0.000755 | 0.000343 |
| market_hierarchy148_compact_depth1_market25 | market_draw147_compact_depth1_market25 | 0/0 | 0 | 0.001660 | 0.000780 |
| market_hierarchy148_compact_depth1_market25 | market_shrink146_compact_depth1_market25 | 0/1 | -1 | 0.000365 | 0.000148 |
| market_hierarchy148_compact_depth1_round94_25 | market_draw147_compact_depth1_round94_25 | 3/3 | 0 | 0.001109 | 0.000284 |
| market_hierarchy148_compact_depth1_round94_25 | market_shrink146_compact_depth1_round94_25 | 1/0 | 1 | 0.000134 | 0.000017 |
| market_hierarchy148_compact_depth2 | market_draw147_compact_depth2 | 4/3 | 1 | 0.014840 | 0.008259 |
| market_hierarchy148_compact_depth2 | market_shrink146_compact_depth2 | 1/5 | -4 | 0.005540 | 0.004175 |
| market_hierarchy148_compact_depth2_market25 | market_draw147_compact_depth2_market25 | 1/1 | 0 | 0.003803 | 0.002316 |
| market_hierarchy148_compact_depth2_market25 | market_shrink146_compact_depth2_market25 | 0/1 | -1 | 0.001927 | 0.001309 |
| market_hierarchy148_compact_depth2_round94_25 | market_draw147_compact_depth2_round94_25 | 1/4 | -3 | 0.003602 | 0.002023 |
| market_hierarchy148_compact_depth2_round94_25 | market_shrink146_compact_depth2_round94_25 | 1/2 | -1 | 0.001402 | 0.001057 |
| market_hierarchy148_expanded_depth1 | market_draw147_expanded_depth1 | 4/6 | -2 | 0.009288 | 0.005141 |
| market_hierarchy148_expanded_depth1 | market_shrink146_expanded_depth1 | 5/6 | -1 | 0.002906 | 0.001414 |
| market_hierarchy148_expanded_depth1_market25 | market_draw147_expanded_depth1_market25 | 1/2 | -1 | 0.002356 | 0.001370 |
| market_hierarchy148_expanded_depth1_market25 | market_shrink146_expanded_depth1_market25 | 1/3 | -2 | 0.000348 | 0.000214 |
| market_hierarchy148_expanded_depth1_round94_25 | market_draw147_expanded_depth1_round94_25 | 4/1 | 3 | 0.001881 | 0.001024 |
| market_hierarchy148_expanded_depth1_round94_25 | market_shrink146_expanded_depth1_round94_25 | 2/0 | 2 | 0.000103 | 0.000128 |
| market_hierarchy148_expanded_depth2 | market_draw147_expanded_depth2 | 4/3 | 1 | 0.010379 | 0.006019 |
| market_hierarchy148_expanded_depth2 | market_shrink146_expanded_depth2 | 4/5 | -1 | 0.001167 | 0.000990 |
| market_hierarchy148_expanded_depth2_market25 | market_draw147_expanded_depth2_market25 | 1/1 | 0 | 0.002339 | 0.001474 |
| market_hierarchy148_expanded_depth2_market25 | market_shrink146_expanded_depth2_market25 | 1/1 | 0 | 0.000145 | 0.000192 |
| market_hierarchy148_expanded_depth2_round94_25 | market_draw147_expanded_depth2_round94_25 | 4/3 | 1 | 0.002446 | 0.001311 |
| market_hierarchy148_expanded_depth2_round94_25 | market_shrink146_expanded_depth2_round94_25 | 3/2 | 1 | -0.000273 | 0.000016 |

## by_league

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| bundesliga | market_hierarchy148_compact_depth1 | 36 | 20 | 1.034380 | 0.623164 | 0.151890 |
| bundesliga | market_hierarchy148_compact_depth1_market25 | 36 | 20 | 1.030959 | 0.621380 | 0.151091 |
| bundesliga | market_hierarchy148_compact_depth1_round94_25 | 36 | 21 | 1.021636 | 0.615552 | 0.187013 |
| bundesliga | market_hierarchy148_compact_depth2 | 36 | 20 | 1.029947 | 0.621020 | 0.178020 |
| bundesliga | market_hierarchy148_compact_depth2_market25 | 36 | 20 | 1.029837 | 0.620829 | 0.150593 |
| bundesliga | market_hierarchy148_compact_depth2_round94_25 | 36 | 21 | 1.020423 | 0.614987 | 0.187093 |
| bundesliga | market_hierarchy148_expanded_depth1 | 36 | 20 | 1.036323 | 0.621395 | 0.182275 |
| bundesliga | market_hierarchy148_expanded_depth1_market25 | 36 | 20 | 1.030961 | 0.620720 | 0.150331 |
| bundesliga | market_hierarchy148_expanded_depth1_round94_25 | 36 | 21 | 1.021780 | 0.615164 | 0.186291 |
| bundesliga | market_hierarchy148_expanded_depth2 | 36 | 20 | 1.028940 | 0.619816 | 0.148910 |
| bundesliga | market_hierarchy148_expanded_depth2_market25 | 36 | 20 | 1.029476 | 0.620497 | 0.150556 |
| bundesliga | market_hierarchy148_expanded_depth2_round94_25 | 36 | 21 | 1.020196 | 0.614737 | 0.186805 |
| la_liga | market_hierarchy148_compact_depth1 | 69 | 36 | 0.951067 | 0.563808 | 0.080364 |
| la_liga | market_hierarchy148_compact_depth1_market25 | 69 | 35 | 0.937646 | 0.555987 | 0.171265 |
| la_liga | market_hierarchy148_compact_depth1_round94_25 | 69 | 39 | 0.947516 | 0.560936 | 0.118773 |
| la_liga | market_hierarchy148_compact_depth2 | 69 | 34 | 0.967805 | 0.578394 | 0.112277 |
| la_liga | market_hierarchy148_compact_depth2_market25 | 69 | 35 | 0.942082 | 0.559548 | 0.170542 |
| la_liga | market_hierarchy148_compact_depth2_round94_25 | 69 | 39 | 0.951620 | 0.564422 | 0.095996 |
| la_liga | market_hierarchy148_expanded_depth1 | 69 | 37 | 0.938462 | 0.557817 | 0.078442 |
| la_liga | market_hierarchy148_expanded_depth1_market25 | 69 | 37 | 0.934385 | 0.554228 | 0.119208 |
| la_liga | market_hierarchy148_expanded_depth1_round94_25 | 69 | 42 | 0.942891 | 0.559059 | 0.127833 |
| la_liga | market_hierarchy148_expanded_depth2 | 69 | 37 | 0.938182 | 0.559653 | 0.074522 |
| la_liga | market_hierarchy148_expanded_depth2_market25 | 69 | 38 | 0.933634 | 0.554165 | 0.140529 |
| la_liga | market_hierarchy148_expanded_depth2_round94_25 | 69 | 42 | 0.942618 | 0.559260 | 0.103755 |
| ligue_1 | market_hierarchy148_compact_depth1 | 43 | 25 | 0.901499 | 0.527646 | 0.151335 |
| ligue_1 | market_hierarchy148_compact_depth1_market25 | 43 | 25 | 0.900723 | 0.526688 | 0.128479 |
| ligue_1 | market_hierarchy148_compact_depth1_round94_25 | 43 | 25 | 0.912587 | 0.530747 | 0.153187 |
| ligue_1 | market_hierarchy148_compact_depth2 | 43 | 25 | 0.904789 | 0.529225 | 0.144644 |
| ligue_1 | market_hierarchy148_compact_depth2_market25 | 43 | 25 | 0.901164 | 0.526950 | 0.126905 |
| ligue_1 | market_hierarchy148_compact_depth2_round94_25 | 43 | 25 | 0.913834 | 0.531339 | 0.151225 |
| ligue_1 | market_hierarchy148_expanded_depth1 | 43 | 25 | 0.902121 | 0.527735 | 0.165632 |
| ligue_1 | market_hierarchy148_expanded_depth1_market25 | 43 | 25 | 0.900543 | 0.526506 | 0.127648 |
| ligue_1 | market_hierarchy148_expanded_depth1_round94_25 | 43 | 26 | 0.913375 | 0.531078 | 0.128026 |
| ligue_1 | market_hierarchy148_expanded_depth2 | 43 | 25 | 0.899087 | 0.526751 | 0.152046 |
| ligue_1 | market_hierarchy148_expanded_depth2_market25 | 43 | 25 | 0.899815 | 0.526293 | 0.126680 |
| ligue_1 | market_hierarchy148_expanded_depth2_round94_25 | 43 | 25 | 0.912960 | 0.530815 | 0.150897 |
| premier_league | market_hierarchy148_compact_depth1 | 50 | 24 | 1.033711 | 0.621884 | 0.109006 |
| premier_league | market_hierarchy148_compact_depth1_market25 | 50 | 23 | 1.028125 | 0.618676 | 0.117030 |
| premier_league | market_hierarchy148_compact_depth1_round94_25 | 50 | 25 | 1.028254 | 0.620216 | 0.038935 |
| premier_league | market_hierarchy148_compact_depth2 | 50 | 24 | 1.033185 | 0.621527 | 0.114118 |
| premier_league | market_hierarchy148_compact_depth2_market25 | 50 | 23 | 1.028063 | 0.618637 | 0.093277 |
| premier_league | market_hierarchy148_compact_depth2_round94_25 | 50 | 26 | 1.028453 | 0.620295 | 0.059436 |
| premier_league | market_hierarchy148_expanded_depth1 | 50 | 23 | 1.030897 | 0.620806 | 0.070809 |
| premier_league | market_hierarchy148_expanded_depth1_market25 | 50 | 23 | 1.027594 | 0.618490 | 0.102024 |
| premier_league | market_hierarchy148_expanded_depth1_round94_25 | 50 | 25 | 1.027889 | 0.620125 | 0.029001 |
| premier_league | market_hierarchy148_expanded_depth2 | 50 | 23 | 1.033652 | 0.622450 | 0.092448 |
| premier_league | market_hierarchy148_expanded_depth2_market25 | 50 | 23 | 1.028254 | 0.618883 | 0.072819 |
| premier_league | market_hierarchy148_expanded_depth2_round94_25 | 50 | 24 | 1.028496 | 0.620485 | 0.043766 |
| serie_a | market_hierarchy148_compact_depth1 | 60 | 35 | 0.926333 | 0.540122 | 0.100569 |
| serie_a | market_hierarchy148_compact_depth1_market25 | 60 | 35 | 0.931401 | 0.543375 | 0.101800 |
| serie_a | market_hierarchy148_compact_depth1_round94_25 | 60 | 35 | 0.914105 | 0.535064 | 0.103560 |
| serie_a | market_hierarchy148_compact_depth2 | 60 | 36 | 0.922838 | 0.537544 | 0.130510 |
| serie_a | market_hierarchy148_compact_depth2_market25 | 60 | 35 | 0.930166 | 0.542614 | 0.102396 |
| serie_a | market_hierarchy148_compact_depth2_round94_25 | 60 | 35 | 0.913025 | 0.534279 | 0.103598 |
| serie_a | market_hierarchy148_expanded_depth1 | 60 | 34 | 0.943145 | 0.550438 | 0.090501 |
| serie_a | market_hierarchy148_expanded_depth1_market25 | 60 | 34 | 0.935314 | 0.545817 | 0.085255 |
| serie_a | market_hierarchy148_expanded_depth1_round94_25 | 60 | 35 | 0.918311 | 0.537480 | 0.060032 |
| serie_a | market_hierarchy148_expanded_depth2 | 60 | 36 | 0.942265 | 0.549419 | 0.137255 |
| serie_a | market_hierarchy148_expanded_depth2_market25 | 60 | 35 | 0.935071 | 0.545469 | 0.101985 |
| serie_a | market_hierarchy148_expanded_depth2_round94_25 | 60 | 35 | 0.918306 | 0.537064 | 0.074926 |

## by_month

| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| 2026-09 | market_hierarchy148_compact_depth1 | 106 | 48 | 1.011549 | 0.607281 | 0.087584 |
| 2026-09 | market_hierarchy148_compact_depth1_market25 | 106 | 47 | 1.004348 | 0.601800 | 0.136001 |
| 2026-09 | market_hierarchy148_compact_depth1_round94_25 | 106 | 51 | 1.004078 | 0.601182 | 0.091277 |
| 2026-09 | market_hierarchy148_compact_depth2 | 106 | 47 | 1.019758 | 0.611739 | 0.103397 |
| 2026-09 | market_hierarchy148_compact_depth2_market25 | 106 | 47 | 1.006150 | 0.602839 | 0.135566 |
| 2026-09 | market_hierarchy148_compact_depth2_round94_25 | 106 | 51 | 1.006085 | 0.602227 | 0.091232 |
| 2026-09 | market_hierarchy148_expanded_depth1 | 106 | 48 | 1.012890 | 0.607215 | 0.095422 |
| 2026-09 | market_hierarchy148_expanded_depth1_market25 | 106 | 48 | 1.003904 | 0.601429 | 0.123450 |
| 2026-09 | market_hierarchy148_expanded_depth1_round94_25 | 106 | 53 | 1.003609 | 0.600838 | 0.044988 |
| 2026-09 | market_hierarchy148_expanded_depth2 | 106 | 50 | 1.005009 | 0.604042 | 0.076411 |
| 2026-09 | market_hierarchy148_expanded_depth2_market25 | 106 | 50 | 1.002122 | 0.600666 | 0.120044 |
| 2026-09 | market_hierarchy148_expanded_depth2_round94_25 | 106 | 53 | 1.002013 | 0.600125 | 0.040366 |
| 2026-10 | market_hierarchy148_compact_depth1 | 152 | 92 | 0.932020 | 0.547074 | 0.093130 |
| 2026-10 | market_hierarchy148_compact_depth1_market25 | 152 | 91 | 0.930083 | 0.546881 | 0.079130 |
| 2026-10 | market_hierarchy148_compact_depth1_round94_25 | 152 | 94 | 0.929114 | 0.546552 | 0.088597 |
| 2026-10 | market_hierarchy148_compact_depth2 | 152 | 92 | 0.932222 | 0.549390 | 0.094679 |
| 2026-10 | market_hierarchy148_compact_depth2_market25 | 152 | 91 | 0.930192 | 0.547403 | 0.078978 |
| 2026-10 | market_hierarchy148_compact_depth2_round94_25 | 152 | 95 | 0.929283 | 0.547156 | 0.095126 |
| 2026-10 | market_hierarchy148_expanded_depth1 | 152 | 91 | 0.931710 | 0.547723 | 0.069130 |
| 2026-10 | market_hierarchy148_expanded_depth1_market25 | 152 | 91 | 0.930232 | 0.547036 | 0.078799 |
| 2026-10 | market_hierarchy148_expanded_depth1_round94_25 | 152 | 96 | 0.929140 | 0.546866 | 0.101160 |
| 2026-10 | market_hierarchy148_expanded_depth2 | 152 | 91 | 0.935030 | 0.550256 | 0.067470 |
| 2026-10 | market_hierarchy148_expanded_depth2_market25 | 152 | 91 | 0.930697 | 0.547418 | 0.078355 |
| 2026-10 | market_hierarchy148_expanded_depth2_round94_25 | 152 | 94 | 0.929834 | 0.547233 | 0.090108 |

| 排序方案 | 主胜AUC | 平局AUC | 客胜AUC |
|---|---:|---:|---:|
| market | 0.719189 | 0.654701 | 0.730143 |
| round94_best | 0.717676 | 0.608628 | 0.732439 |
| market_hierarchy148_compact_depth1 | 0.711138 | 0.627269 | 0.735165 |
| market_hierarchy148_compact_depth1_market25 | 0.717918 | 0.647782 | 0.731721 |
| market_hierarchy148_compact_depth1_round94_25 | 0.721186 | 0.615303 | 0.737677 |
| market_hierarchy148_compact_depth2 | 0.710956 | 0.589825 | 0.728349 |
| market_hierarchy148_compact_depth2_market25 | 0.718039 | 0.638258 | 0.729784 |
| market_hierarchy148_compact_depth2_round94_25 | 0.721610 | 0.607977 | 0.736098 |
| market_hierarchy148_expanded_depth1 | 0.713378 | 0.583557 | 0.736242 |
| market_hierarchy148_expanded_depth1_market25 | 0.719673 | 0.635572 | 0.732654 |
| market_hierarchy148_expanded_depth1_round94_25 | 0.723184 | 0.604151 | 0.737605 |
| market_hierarchy148_expanded_depth2 | 0.713317 | 0.596500 | 0.738251 |
| market_hierarchy148_expanded_depth2_market25 | 0.718826 | 0.638746 | 0.734089 |
| market_hierarchy148_expanded_depth2_round94_25 | 0.721671 | 0.614001 | 0.737820 |

352次独立重拟合，2112组检查点与收缩核验，目标污染352组，验证监督污染352组。权重误差2.66e-15，调参/重拟合概率误差3.33e-16/3.33e-16，NLL误差4.44e-16。
新增最高market_hierarchy148_expanded_depth1_round94_25整日bootstrap95%描述区间50.7194%至64.8402%；混淆矩阵[[96, 0, 22], [36, 8, 19], [31, 1, 45]]。
2160组全量/联赛/月指标独立复算。逐折lambda、检查点、条件有效行数及完整目标ID见风险JSON；不拼接联赛赢家，不自动激活生产。
