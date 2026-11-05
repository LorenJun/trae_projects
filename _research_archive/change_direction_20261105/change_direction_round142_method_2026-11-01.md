# 第142轮：平局与非平局主客方向分解NLL

真实三盘训练池1433场；完整目标258场。新增最高147/258，继承历史最高153/258；目标至少168命中。
同联赛严格早于目标北京日，完整历史用于平局监督，非平局历史用于条件主客监督；条件定义不删除任何目标。58/122维，ridge0.3/3，截距L2为0.1，旧季权重0.25。
两阶段共享完整历史权重标准化。真实市场draw/non-draw与home/away对数赔率为偏置；二项NLL输出按概率恒等式合成，不设置平局阈值。
早期compact研究已尝试无市场偏置的层级分类；本轮检验真实市场偏置与58/122维匹配设计的条件残差，不把分解恒等式描述为首次出现。
完整历史与非平局历史各至少30且对应类别齐全；不足时目标原样保留market。目标赛果不参与拟合，NLL概率未经额外独立校准。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_factor142_compact_ridge0.3 | 133 | 51.5504 | 0.987937 | 0.588993 | 0.056596 | 6/27 |
| market_factor142_compact_ridge0.3_market25 | 138 | 53.4884 | 0.961337 | 0.570239 | 0.082157 | 5/28 |
| market_factor142_compact_ridge0.3_round94_25 | 147 | 56.9767 | 0.963560 | 0.571964 | 0.053980 | 3/25 |
| market_factor142_compact_ridge3.0 | 136 | 52.7132 | 0.966921 | 0.574223 | 0.075457 | 5/28 |
| market_factor142_compact_ridge3.0_market25 | 139 | 53.8760 | 0.961030 | 0.569851 | 0.076357 | 5/28 |
| market_factor142_compact_ridge3.0_round94_25 | 144 | 55.8140 | 0.960954 | 0.569984 | 0.060016 | 3/25 |
| market_factor142_expanded_ridge0.3 | 134 | 51.9380 | 0.985053 | 0.588774 | 0.071774 | 10/48 |
| market_factor142_expanded_ridge0.3_market25 | 146 | 56.5891 | 0.954267 | 0.566541 | 0.061747 | 5/30 |
| market_factor142_expanded_ridge0.3_round94_25 | 144 | 55.8140 | 0.956916 | 0.568873 | 0.031349 | 4/30 |
| market_factor142_expanded_ridge3.0 | 139 | 53.8760 | 0.962137 | 0.571843 | 0.042043 | 4/29 |
| market_factor142_expanded_ridge3.0_market25 | 140 | 54.2636 | 0.959270 | 0.568912 | 0.077076 | 5/28 |
| market_factor142_expanded_ridge3.0_round94_25 | 146 | 56.5891 | 0.959511 | 0.569312 | 0.050493 | 4/29 |

## 同设计对139三类NLL

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_factor142_compact_ridge0.3 | market_exposure139_compact_ridge0.3 | 9/5 | 4 | -0.013548 | -0.006936 |
| market_factor142_expanded_ridge0.3 | market_exposure139_expanded_ridge0.3 | 7/2 | 5 | -0.020763 | -0.009741 |
| market_factor142_compact_ridge0.3_market25 | market_exposure139_compact_ridge0.3_market25 | 3/0 | 3 | -0.000694 | 0.000008 |
| market_factor142_expanded_ridge0.3_market25 | market_exposure139_expanded_ridge0.3_market25 | 0/0 | 0 | 0.001025 | 0.000852 |
| market_factor142_compact_ridge0.3_round94_25 | market_exposure139_compact_ridge0.3_round94_25 | 1/2 | -1 | -0.001573 | -0.000632 |
| market_factor142_expanded_ridge0.3_round94_25 | market_exposure139_expanded_ridge0.3_round94_25 | 2/1 | 1 | -0.000213 | 0.000136 |
| market_factor142_compact_ridge3.0 | market_exposure139_compact_ridge3.0 | 1/0 | 1 | -0.003166 | -0.001782 |
| market_factor142_expanded_ridge3.0 | market_exposure139_expanded_ridge3.0 | 4/4 | 0 | -0.003078 | -0.001836 |
| market_factor142_compact_ridge3.0_market25 | market_exposure139_compact_ridge3.0_market25 | 1/0 | 1 | -0.000313 | -0.000120 |
| market_factor142_expanded_ridge3.0_market25 | market_exposure139_expanded_ridge3.0_market25 | 0/0 | 0 | 0.000181 | 0.000169 |
| market_factor142_compact_ridge3.0_round94_25 | market_exposure139_compact_ridge3.0_round94_25 | 0/2 | -2 | -0.000745 | -0.000423 |
| market_factor142_expanded_ridge3.0_round94_25 | market_exposure139_expanded_ridge3.0_round94_25 | 0/0 | 0 | -0.000411 | -0.000258 |

## 同正则扩展对紧凑设计

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_factor142_expanded_ridge0.3 | market_factor142_compact_ridge0.3 | 17/16 | 1 | -0.002884 | -0.000219 |
| market_factor142_expanded_ridge0.3_market25 | market_factor142_compact_ridge0.3_market25 | 9/1 | 8 | -0.007070 | -0.003698 |
| market_factor142_expanded_ridge0.3_round94_25 | market_factor142_compact_ridge0.3_round94_25 | 7/10 | -3 | -0.006644 | -0.003091 |
| market_factor142_expanded_ridge3.0 | market_factor142_compact_ridge3.0 | 5/2 | 3 | -0.004784 | -0.002380 |
| market_factor142_expanded_ridge3.0_market25 | market_factor142_compact_ridge3.0_market25 | 1/0 | 1 | -0.001760 | -0.000939 |
| market_factor142_expanded_ridge3.0_round94_25 | market_factor142_compact_ridge3.0_round94_25 | 2/0 | 2 | -0.001443 | -0.000672 |

## 各联赛完整分母

| 联赛 | 新方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| bundesliga | market_factor142_compact_ridge0.3 | 36 | 18 | 1.086638 | 0.653681 | 0.160649 |
| bundesliga | market_factor142_compact_ridge0.3_market25 | 36 | 19 | 1.038065 | 0.624388 | 0.203358 |
| bundesliga | market_factor142_compact_ridge0.3_round94_25 | 36 | 20 | 1.031524 | 0.620428 | 0.111869 |
| bundesliga | market_factor142_compact_ridge3.0 | 36 | 20 | 1.049837 | 0.632651 | 0.166159 |
| bundesliga | market_factor142_compact_ridge3.0_market25 | 36 | 21 | 1.034289 | 0.623359 | 0.207036 |
| bundesliga | market_factor142_compact_ridge3.0_round94_25 | 36 | 21 | 1.025447 | 0.617964 | 0.188055 |
| bundesliga | market_factor142_expanded_ridge0.3 | 36 | 20 | 1.022930 | 0.609863 | 0.180556 |
| bundesliga | market_factor142_expanded_ridge0.3_market25 | 36 | 21 | 1.016623 | 0.610993 | 0.236147 |
| bundesliga | market_factor142_expanded_ridge0.3_round94_25 | 36 | 21 | 1.008751 | 0.606774 | 0.137555 |
| bundesliga | market_factor142_expanded_ridge3.0 | 36 | 20 | 1.036184 | 0.624472 | 0.139493 |
| bundesliga | market_factor142_expanded_ridge3.0_market25 | 36 | 21 | 1.030402 | 0.620961 | 0.195220 |
| bundesliga | market_factor142_expanded_ridge3.0_round94_25 | 36 | 21 | 1.021725 | 0.615763 | 0.158556 |
| la_liga | market_factor142_compact_ridge0.3 | 69 | 41 | 0.929108 | 0.554231 | 0.108896 |
| la_liga | market_factor142_compact_ridge0.3_market25 | 69 | 36 | 0.927970 | 0.551273 | 0.116664 |
| la_liga | market_factor142_compact_ridge0.3_round94_25 | 69 | 41 | 0.939958 | 0.557477 | 0.081887 |
| la_liga | market_factor142_compact_ridge3.0 | 69 | 36 | 0.936686 | 0.557039 | 0.144140 |
| la_liga | market_factor142_compact_ridge3.0_market25 | 69 | 36 | 0.935447 | 0.554982 | 0.155058 |
| la_liga | market_factor142_compact_ridge3.0_round94_25 | 69 | 40 | 0.944604 | 0.559715 | 0.088533 |
| la_liga | market_factor142_expanded_ridge0.3 | 69 | 39 | 0.900688 | 0.551615 | 0.110278 |
| la_liga | market_factor142_expanded_ridge0.3_market25 | 69 | 39 | 0.917327 | 0.546633 | 0.080919 |
| la_liga | market_factor142_expanded_ridge0.3_round94_25 | 69 | 39 | 0.929952 | 0.553423 | 0.069692 |
| la_liga | market_factor142_expanded_ridge3.0 | 69 | 38 | 0.924682 | 0.552113 | 0.103937 |
| la_liga | market_factor142_expanded_ridge3.0_market25 | 69 | 37 | 0.931983 | 0.553378 | 0.140317 |
| la_liga | market_factor142_expanded_ridge3.0_round94_25 | 69 | 41 | 0.941629 | 0.558461 | 0.111328 |
| ligue_1 | market_factor142_compact_ridge0.3 | 43 | 24 | 0.956242 | 0.563321 | 0.126711 |
| ligue_1 | market_factor142_compact_ridge0.3_market25 | 43 | 25 | 0.908874 | 0.531680 | 0.135415 |
| ligue_1 | market_factor142_compact_ridge0.3_round94_25 | 43 | 25 | 0.925411 | 0.538959 | 0.175809 |
| ligue_1 | market_factor142_compact_ridge3.0 | 43 | 24 | 0.903108 | 0.530037 | 0.141886 |
| ligue_1 | market_factor142_compact_ridge3.0_market25 | 43 | 25 | 0.900191 | 0.526447 | 0.147871 |
| ligue_1 | market_factor142_compact_ridge3.0_round94_25 | 43 | 25 | 0.914559 | 0.532342 | 0.178624 |
| ligue_1 | market_factor142_expanded_ridge0.3 | 43 | 21 | 0.990189 | 0.577263 | 0.199247 |
| ligue_1 | market_factor142_expanded_ridge0.3_market25 | 43 | 26 | 0.907371 | 0.530562 | 0.123432 |
| ligue_1 | market_factor142_expanded_ridge0.3_round94_25 | 43 | 27 | 0.925163 | 0.538632 | 0.105886 |
| ligue_1 | market_factor142_expanded_ridge3.0 | 43 | 24 | 0.905461 | 0.530667 | 0.134900 |
| ligue_1 | market_factor142_expanded_ridge3.0_market25 | 43 | 25 | 0.900066 | 0.526205 | 0.146073 |
| ligue_1 | market_factor142_expanded_ridge3.0_round94_25 | 43 | 25 | 0.914800 | 0.532291 | 0.149089 |
| premier_league | market_factor142_compact_ridge0.3 | 50 | 18 | 1.110489 | 0.672222 | 0.137548 |
| premier_league | market_factor142_compact_ridge0.3_market25 | 50 | 23 | 1.042403 | 0.628094 | 0.102085 |
| premier_league | market_factor142_compact_ridge0.3_round94_25 | 50 | 27 | 1.042745 | 0.629864 | 0.147498 |
| premier_league | market_factor142_compact_ridge3.0 | 50 | 22 | 1.048069 | 0.631508 | 0.101067 |
| premier_league | market_factor142_compact_ridge3.0_market25 | 50 | 22 | 1.030958 | 0.620589 | 0.089457 |
| premier_league | market_factor142_compact_ridge3.0_round94_25 | 50 | 24 | 1.031361 | 0.622371 | 0.038032 |
| premier_league | market_factor142_expanded_ridge0.3 | 50 | 21 | 1.113824 | 0.674339 | 0.109640 |
| premier_league | market_factor142_expanded_ridge0.3_market25 | 50 | 23 | 1.037383 | 0.625966 | 0.061310 |
| premier_league | market_factor142_expanded_ridge0.3_round94_25 | 50 | 23 | 1.036686 | 0.628051 | 0.036775 |
| premier_league | market_factor142_expanded_ridge3.0 | 50 | 22 | 1.048802 | 0.632551 | 0.071706 |
| premier_league | market_factor142_expanded_ridge3.0_market25 | 50 | 22 | 1.030648 | 0.620631 | 0.090017 |
| premier_league | market_factor142_expanded_ridge3.0_round94_25 | 50 | 24 | 1.030815 | 0.622470 | 0.059688 |
| serie_a | market_factor142_compact_ridge0.3 | 60 | 32 | 0.916959 | 0.539198 | 0.163235 |
| serie_a | market_factor142_compact_ridge0.3_market25 | 60 | 35 | 0.923713 | 0.538982 | 0.081097 |
| serie_a | market_factor142_compact_ridge0.3_round94_25 | 60 | 34 | 0.911276 | 0.534950 | 0.105411 |
| serie_a | market_factor142_compact_ridge3.0 | 60 | 34 | 0.930053 | 0.542857 | 0.070638 |
| serie_a | market_factor142_compact_ridge3.0_market25 | 60 | 35 | 0.931822 | 0.543671 | 0.069675 |
| serie_a | market_factor142_compact_ridge3.0_round94_25 | 60 | 34 | 0.915637 | 0.536325 | 0.090009 |
| serie_a | market_factor142_expanded_ridge0.3 | 60 | 33 | 0.948356 | 0.555798 | 0.111297 |
| serie_a | market_factor142_expanded_ridge0.3_market25 | 60 | 37 | 0.923682 | 0.539028 | 0.124511 |
| serie_a | market_factor142_expanded_ridge0.3_round94_25 | 60 | 34 | 0.913106 | 0.536256 | 0.090554 |
| serie_a | market_factor142_expanded_ridge3.0 | 60 | 35 | 0.929177 | 0.541874 | 0.049350 |
| serie_a | market_factor142_expanded_ridge3.0_market25 | 60 | 35 | 0.930921 | 0.543053 | 0.088607 |
| serie_a | market_factor142_expanded_ridge3.0_round94_25 | 60 | 35 | 0.915371 | 0.536154 | 0.107304 |

## 核验与限制

88折×4完整重拟合，实际二项重拟合704次；独立全坐标梯度64064项，最大误差3.95e-11，标量梯度最大误差5.55e-17；目标污染352组。
新增最高market_factor142_compact_ridge0.3_round94_25的整日bootstrap95%描述区间50.5155%至63.0631%；混淆矩阵[[97, 0, 21], [38, 6, 19], [33, 0, 44]]。
186项全量/联赛/月共1488组独立指标；置信桶、错判ID、整日bootstrap、完整与条件训练分母见风险JSON与折元数据。
队列反复查看，多轮搜索未校正，没有未触碰留出集；历史事后重抓市场仅作研究。94仅为固定目标融合对照，不冒称线上赛前冻结证据。不筛样、不拼接联赛赢家、不自动激活生产。

## 证据文件

- [独立重拟合与监督核验](file:///Users/bytedance/trae_projects/change_direction_round142_verification_2026-11-01.json)
- [独立概率指标](file:///Users/bytedance/trae_projects/change_direction_round142_metrics_2026-11-01.json)
- [风险与来源散列](file:///Users/bytedance/trae_projects/change_direction_round142_day_risk_audit_2026-11-01.json)
