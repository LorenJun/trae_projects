# 第143轮：真实市场起点的浅层树趋势残差

真实三盘训练池1433场，完整目标258场；新增最高144/258，继承历史最高153/258；目标至少168命中。
风险：队列已反复查看，多轮搜索选择偏差未校正，没有未触碰留出集；历史事后重抓市场只作研究，不冒称线上赛前冻结证据。
紧凑58/扩展122维×树深1/2；同联赛严格早于目标北京日，全部历史ID保留。旧季权重0.25、当前1，float32输入。真实market对数概率起点，80固定步、学习率0.05。
各类加权残差拟合平方误差树，最小叶原始样本25、种子143；叶更新为(2/3)×残差和/(Hessian和+0.3)，截断[-2,2]，三类逐行去均值。
树分裂搜索由已登记scikit-learn实现提供；独立核验重拟合并逐节点标量遍历，不冒称独立实现最优分裂搜索。早期compact已用过无market起点树，本轮不是首次使用树。
完整历史至少30且三类齐全；资格不足返回market。目标标签、比分和xG不参与拟合。

| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|
| market_tree143_compact_depth1 | 128 | 49.6124 | 1.007689 | 0.599788 | 0.084095 | 10/40 |
| market_tree143_compact_depth1_market25 | 138 | 53.4884 | 0.963794 | 0.571990 | 0.071302 | 5/27 |
| market_tree143_compact_depth1_round94_25 | 141 | 54.6512 | 0.965878 | 0.573501 | 0.037843 | 6/27 |
| market_tree143_compact_depth2 | 121 | 46.8992 | 1.044631 | 0.622787 | 0.115801 | 14/53 |
| market_tree143_compact_depth2_market25 | 140 | 54.2636 | 0.966104 | 0.573733 | 0.040738 | 6/29 |
| market_tree143_compact_depth2_round94_25 | 144 | 55.8140 | 0.968984 | 0.575897 | 0.043534 | 6/28 |
| market_tree143_expanded_depth1 | 125 | 48.4496 | 0.991956 | 0.591738 | 0.077673 | 8/42 |
| market_tree143_expanded_depth1_market25 | 142 | 55.0388 | 0.960548 | 0.569535 | 0.038222 | 4/27 |
| market_tree143_expanded_depth1_round94_25 | 144 | 55.8140 | 0.961486 | 0.570846 | 0.037508 | 6/32 |
| market_tree143_expanded_depth2 | 127 | 49.2248 | 1.015181 | 0.609049 | 0.089861 | 16/58 |
| market_tree143_expanded_depth2_market25 | 142 | 55.0388 | 0.960517 | 0.569956 | 0.038587 | 6/32 |
| market_tree143_expanded_depth2_round94_25 | 142 | 55.0388 | 0.961567 | 0.571584 | 0.064473 | 5/33 |

## 同设计同融合对139线性ridge0.3（不同模型族）

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_tree143_compact_depth1 | market_exposure139_compact_ridge0.3 | 16/17 | -1 | 0.006204 | 0.003859 |
| market_tree143_expanded_depth1 | market_exposure139_expanded_ridge0.3 | 22/26 | -4 | -0.013860 | -0.006777 |
| market_tree143_compact_depth1_market25 | market_exposure139_compact_ridge0.3_market25 | 4/1 | 3 | 0.001763 | 0.001759 |
| market_tree143_expanded_depth1_market25 | market_exposure139_expanded_ridge0.3_market25 | 2/6 | -4 | 0.007306 | 0.003846 |
| market_tree143_compact_depth1_round94_25 | market_exposure139_compact_ridge0.3_round94_25 | 2/9 | -7 | 0.000745 | 0.000905 |
| market_tree143_expanded_depth1_round94_25 | market_exposure139_expanded_ridge0.3_round94_25 | 7/6 | 1 | 0.004357 | 0.002109 |
| market_tree143_compact_depth2 | market_exposure139_compact_ridge0.3 | 19/27 | -8 | 0.043146 | 0.026858 |
| market_tree143_expanded_depth2 | market_exposure139_expanded_ridge0.3 | 20/22 | -2 | 0.009365 | 0.010534 |
| market_tree143_compact_depth2_market25 | market_exposure139_compact_ridge0.3_market25 | 7/2 | 5 | 0.004073 | 0.003502 |
| market_tree143_expanded_depth2_market25 | market_exposure139_expanded_ridge0.3_market25 | 5/9 | -4 | 0.007275 | 0.004267 |
| market_tree143_compact_depth2_round94_25 | market_exposure139_compact_ridge0.3_round94_25 | 4/8 | -4 | 0.003851 | 0.003301 |
| market_tree143_expanded_depth2_round94_25 | market_exposure139_expanded_ridge0.3_round94_25 | 7/8 | -1 | 0.004438 | 0.002847 |

## 同树深扩展对紧凑

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_tree143_expanded_depth1 | market_tree143_compact_depth1 | 16/19 | -3 | -0.015733 | -0.008050 |
| market_tree143_expanded_depth1_market25 | market_tree143_compact_depth1_market25 | 6/2 | 4 | -0.003246 | -0.002455 |
| market_tree143_expanded_depth1_round94_25 | market_tree143_compact_depth1_round94_25 | 6/3 | 3 | -0.004392 | -0.002655 |
| market_tree143_expanded_depth2 | market_tree143_compact_depth2 | 28/22 | 6 | -0.029450 | -0.013738 |
| market_tree143_expanded_depth2_market25 | market_tree143_compact_depth2_market25 | 7/5 | 2 | -0.005587 | -0.003777 |
| market_tree143_expanded_depth2_round94_25 | market_tree143_compact_depth2_round94_25 | 8/10 | -2 | -0.007417 | -0.004313 |

## 各联赛完整分母

| 分组 | 新方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| bundesliga | market_tree143_compact_depth1 | 36 | 15 | 1.124777 | 0.672785 | 0.220461 |
| bundesliga | market_tree143_compact_depth1_market25 | 36 | 21 | 1.043129 | 0.628297 | 0.203209 |
| bundesliga | market_tree143_compact_depth1_round94_25 | 36 | 21 | 1.036252 | 0.624581 | 0.185886 |
| bundesliga | market_tree143_compact_depth2 | 36 | 15 | 1.159747 | 0.694723 | 0.178305 |
| bundesliga | market_tree143_compact_depth2_market25 | 36 | 20 | 1.045025 | 0.629758 | 0.165036 |
| bundesliga | market_tree143_compact_depth2_round94_25 | 36 | 19 | 1.038555 | 0.626795 | 0.162992 |
| bundesliga | market_tree143_expanded_depth1 | 36 | 17 | 1.058224 | 0.627147 | 0.188452 |
| bundesliga | market_tree143_expanded_depth1_market25 | 36 | 21 | 1.025598 | 0.615027 | 0.195414 |
| bundesliga | market_tree143_expanded_depth1_round94_25 | 36 | 21 | 1.016636 | 0.611071 | 0.210183 |
| bundesliga | market_tree143_expanded_depth2 | 36 | 19 | 1.096861 | 0.652305 | 0.198951 |
| bundesliga | market_tree143_expanded_depth2_market25 | 36 | 21 | 1.026120 | 0.616700 | 0.192751 |
| bundesliga | market_tree143_expanded_depth2_round94_25 | 36 | 22 | 1.016141 | 0.613653 | 0.185555 |
| la_liga | market_tree143_compact_depth1 | 69 | 35 | 0.965355 | 0.572588 | 0.113115 |
| la_liga | market_tree143_compact_depth1_market25 | 69 | 36 | 0.935115 | 0.555229 | 0.141817 |
| la_liga | market_tree143_compact_depth1_round94_25 | 69 | 40 | 0.946490 | 0.561048 | 0.081534 |
| la_liga | market_tree143_compact_depth2 | 69 | 34 | 1.013912 | 0.606820 | 0.115708 |
| la_liga | market_tree143_compact_depth2_market25 | 69 | 37 | 0.940942 | 0.559916 | 0.102185 |
| la_liga | market_tree143_compact_depth2_round94_25 | 69 | 41 | 0.953604 | 0.566575 | 0.105009 |
| la_liga | market_tree143_expanded_depth1 | 69 | 34 | 0.938947 | 0.559838 | 0.107819 |
| la_liga | market_tree143_expanded_depth1_market25 | 69 | 38 | 0.931502 | 0.552202 | 0.079102 |
| la_liga | market_tree143_expanded_depth1_round94_25 | 69 | 42 | 0.940589 | 0.557680 | 0.091758 |
| la_liga | market_tree143_expanded_depth2 | 69 | 35 | 0.961807 | 0.580239 | 0.132009 |
| la_liga | market_tree143_expanded_depth2_market25 | 69 | 36 | 0.932192 | 0.553855 | 0.056789 |
| la_liga | market_tree143_expanded_depth2_round94_25 | 69 | 38 | 0.941807 | 0.559684 | 0.039191 |
| ligue_1 | market_tree143_compact_depth1 | 43 | 23 | 0.968182 | 0.578113 | 0.104873 |
| ligue_1 | market_tree143_compact_depth1_market25 | 43 | 24 | 0.909175 | 0.533110 | 0.172559 |
| ligue_1 | market_tree143_compact_depth1_round94_25 | 43 | 25 | 0.929669 | 0.541744 | 0.116664 |
| ligue_1 | market_tree143_compact_depth2 | 43 | 17 | 1.077435 | 0.637207 | 0.231341 |
| ligue_1 | market_tree143_compact_depth2_market25 | 43 | 25 | 0.923600 | 0.541733 | 0.096382 |
| ligue_1 | market_tree143_compact_depth2_round94_25 | 43 | 26 | 0.945919 | 0.550446 | 0.096776 |
| ligue_1 | market_tree143_expanded_depth1 | 43 | 24 | 0.962144 | 0.568199 | 0.053588 |
| ligue_1 | market_tree143_expanded_depth1_market25 | 43 | 26 | 0.905232 | 0.529521 | 0.125924 |
| ligue_1 | market_tree143_expanded_depth1_round94_25 | 43 | 25 | 0.924043 | 0.537945 | 0.149867 |
| ligue_1 | market_tree143_expanded_depth2 | 43 | 22 | 1.001963 | 0.598311 | 0.133204 |
| ligue_1 | market_tree143_expanded_depth2_market25 | 43 | 26 | 0.908196 | 0.531817 | 0.091379 |
| ligue_1 | market_tree143_expanded_depth2_round94_25 | 43 | 25 | 0.927218 | 0.540205 | 0.108266 |
| premier_league | market_tree143_compact_depth1 | 50 | 21 | 1.114223 | 0.669750 | 0.114217 |
| premier_league | market_tree143_compact_depth1_market25 | 50 | 23 | 1.039985 | 0.626168 | 0.103289 |
| premier_league | market_tree143_compact_depth1_round94_25 | 50 | 23 | 1.040094 | 0.627935 | 0.054755 |
| premier_league | market_tree143_compact_depth2 | 50 | 21 | 1.135290 | 0.686932 | 0.178117 |
| premier_league | market_tree143_compact_depth2_market25 | 50 | 23 | 1.041859 | 0.627839 | 0.127260 |
| premier_league | market_tree143_compact_depth2_round94_25 | 50 | 25 | 1.041882 | 0.630520 | 0.116491 |
| premier_league | market_tree143_expanded_depth1 | 50 | 18 | 1.081886 | 0.655121 | 0.157410 |
| premier_league | market_tree143_expanded_depth1_market25 | 50 | 23 | 1.033480 | 0.622584 | 0.045244 |
| premier_league | market_tree143_expanded_depth1_round94_25 | 50 | 23 | 1.033856 | 0.624512 | 0.086673 |
| premier_league | market_tree143_expanded_depth2 | 50 | 19 | 1.114168 | 0.681958 | 0.172218 |
| premier_league | market_tree143_expanded_depth2_market25 | 50 | 22 | 1.036526 | 0.625174 | 0.066815 |
| premier_league | market_tree143_expanded_depth2_round94_25 | 50 | 22 | 1.035832 | 0.627055 | 0.165749 |
| serie_a | market_tree143_compact_depth1 | 60 | 34 | 0.925654 | 0.544502 | 0.073467 |
| serie_a | market_tree143_compact_depth1_market25 | 60 | 34 | 0.924825 | 0.540197 | 0.108512 |
| serie_a | market_tree143_compact_depth1_round94_25 | 60 | 32 | 0.910055 | 0.534570 | 0.127481 |
| serie_a | market_tree143_compact_depth2 | 60 | 34 | 0.911831 | 0.534201 | 0.112830 |
| serie_a | market_tree143_compact_depth2_market25 | 60 | 35 | 0.915019 | 0.533854 | 0.096853 |
| serie_a | market_tree143_compact_depth2_round94_25 | 60 | 33 | 0.900710 | 0.528798 | 0.081472 |
| serie_a | market_tree143_expanded_depth1 | 60 | 32 | 0.959579 | 0.571229 | 0.051333 |
| serie_a | market_tree143_expanded_depth1_market25 | 60 | 34 | 0.933788 | 0.546644 | 0.076373 |
| serie_a | market_tree143_expanded_depth1_round94_25 | 60 | 33 | 0.918953 | 0.540710 | 0.067196 |
| serie_a | market_tree143_expanded_depth2 | 60 | 32 | 0.954536 | 0.563163 | 0.151074 |
| serie_a | market_tree143_expanded_depth2_market25 | 60 | 37 | 0.927885 | 0.541745 | 0.099525 |
| serie_a | market_tree143_expanded_depth2_round94_25 | 60 | 35 | 0.914276 | 0.536290 | 0.073268 |

## 各月完整分母

| 分组 | 新方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| 2026-09 | market_tree143_compact_depth1 | 106 | 46 | 1.050908 | 0.635578 | 0.113472 |
| 2026-09 | market_tree143_compact_depth1_market25 | 106 | 48 | 1.007039 | 0.604182 | 0.094355 |
| 2026-09 | market_tree143_compact_depth1_round94_25 | 106 | 51 | 1.007982 | 0.604881 | 0.047866 |
| 2026-09 | market_tree143_compact_depth2 | 106 | 38 | 1.096508 | 0.667793 | 0.201453 |
| 2026-09 | market_tree143_compact_depth2_market25 | 106 | 52 | 1.011779 | 0.607923 | 0.050860 |
| 2026-09 | market_tree143_compact_depth2_round94_25 | 106 | 54 | 1.013712 | 0.609283 | 0.048681 |
| 2026-09 | market_tree143_expanded_depth1 | 106 | 46 | 1.039516 | 0.627975 | 0.109049 |
| 2026-09 | market_tree143_expanded_depth1_market25 | 106 | 52 | 1.003250 | 0.601309 | 0.062011 |
| 2026-09 | market_tree143_expanded_depth1_round94_25 | 106 | 53 | 1.004533 | 0.602240 | 0.034882 |
| 2026-09 | market_tree143_expanded_depth2 | 106 | 47 | 1.069464 | 0.648802 | 0.139437 |
| 2026-09 | market_tree143_expanded_depth2_market25 | 106 | 53 | 1.005313 | 0.603114 | 0.050267 |
| 2026-09 | market_tree143_expanded_depth2_round94_25 | 106 | 51 | 1.006868 | 0.604273 | 0.064466 |
| 2026-10 | market_tree143_compact_depth1 | 152 | 82 | 0.977549 | 0.574829 | 0.081306 |
| 2026-10 | market_tree143_compact_depth1_market25 | 152 | 90 | 0.933637 | 0.549541 | 0.085398 |
| 2026-10 | market_tree143_compact_depth1_round94_25 | 152 | 90 | 0.936516 | 0.551617 | 0.067795 |
| 2026-10 | market_tree143_compact_depth2 | 152 | 83 | 1.008454 | 0.591402 | 0.148641 |
| 2026-10 | market_tree143_compact_depth2_market25 | 152 | 88 | 0.934251 | 0.549891 | 0.065229 |
| 2026-10 | market_tree143_compact_depth2_round94_25 | 152 | 90 | 0.937792 | 0.552615 | 0.073076 |
| 2026-10 | market_tree143_expanded_depth1 | 152 | 79 | 0.958789 | 0.566467 | 0.060206 |
| 2026-10 | market_tree143_expanded_depth1_market25 | 152 | 90 | 0.930769 | 0.547378 | 0.069233 |
| 2026-10 | market_tree143_expanded_depth1_round94_25 | 152 | 91 | 0.931466 | 0.548953 | 0.063977 |
| 2026-10 | market_tree143_expanded_depth2 | 152 | 80 | 0.977325 | 0.581326 | 0.075155 |
| 2026-10 | market_tree143_expanded_depth2_market25 | 152 | 89 | 0.929278 | 0.546833 | 0.084005 |
| 2026-10 | market_tree143_expanded_depth2_round94_25 | 152 | 91 | 0.929976 | 0.548788 | 0.074217 |

## 核验与限制

88折×4完整重拟合；84480棵树逐节点核验，22642560项训练/目标叶ID，932756项叶统计；叶统计最大误差7.11e-15，最终标量概率最大误差2.22e-16。
28160项逐步加权NLL，7547520项三类去均值，352组目标污染，1032项零步market。
新增最高market_tree143_compact_depth2_round94_25整日bootstrap95%描述区间48.9582%至62.0253%；混淆矩阵[[95, 1, 22], [39, 6, 18], [34, 0, 43]]。
198项全量/联赛/月共1584组独立概率与风险指标；置信桶、错判ID、完整历史资格及整日bootstrap见风险JSON。概率未额外独立校准。
94只作固定目标融合；不筛样、不拼接联赛赢家、不自动激活生产。

## 证据文件

- [独立重拟合](file:///Users/bytedance/trae_projects/change_direction_round143_verification_2026-11-01.json)
- [概率指标](file:///Users/bytedance/trae_projects/change_direction_round143_metrics_2026-11-01.json)
- [风险与来源](file:///Users/bytedance/trae_projects/change_direction_round143_day_risk_audit_2026-11-01.json)
