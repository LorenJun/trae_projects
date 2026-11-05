# 平局模型消融与统一候选仲裁验证

本轮执行相同393场输入的完整预测链对照；每组392场三盘合格、1场阻断。盘口为赛后重抓，只能用于机制研究，不能用于生产训练或宣称赛前实战提升。

**统一仲裁的平局召回：3.16% → 1.05%。**仲裁能力已实现，但本批结果不支持晋升；以下同时列出误报、总体命中及概率误差，消融结果用于识别联赛内值得进一步检验的分量。

## 概率与风险

| 实验 | 总命中 | 平局命中 | 选平 | 平局误报 | 平局召回 |
|---|---:|---:|---:|---:|---:|
| baseline | 204/392 | 3/95 | 11 | 8 | 3.16% |
| unified_candidates | 204/392 | 1/95 | 4 | 3 | 1.05% |

## 完整链模型消融

每个组件在每次融合前真实停用，剩余权重归一化；全部下游规则重算。意甲的逻辑回归此前已停用，该格是无效干预校验。

| 实验 | 总命中 | 平局命中 | 选平 | 平局误报 | 平局召回 |
|---|---:|---:|---:|---:|---:|
| without_model_poisson | 207/392 | 3/95 | 11 | 8 | 3.16% |
| without_model_dixon_coles | 207/392 | 3/95 | 11 | 8 | 3.16% |
| without_model_elo | 201/392 | 5/95 | 18 | 13 | 5.26% |
| without_model_glicko | 200/392 | 4/95 | 15 | 11 | 4.21% |
| without_model_logistic_regression | 203/392 | 3/95 | 13 | 10 | 3.16% |
| without_model_random_forest | 203/392 | 4/95 | 11 | 7 | 4.21% |
| without_model_xg | 203/392 | 3/95 | 12 | 9 | 3.16% |
| without_model_bayesian | 203/392 | 3/95 | 13 | 10 | 3.16% |
| without_model_expert | 204/392 | 3/95 | 10 | 7 | 3.16% |

## 后验来源消融

同一来源跨阶段整体停用。共享盘口派生信号没有被计作独立投票。Top1置信校准在本批71次调用中实际应用0次，不作为活跃调权来源。

| 实验 | 总命中 | 平局命中 | 选平 | 平局误报 | 平局召回 |
|---|---:|---:|---:|---:|---:|
| without_source_historical_market_similarity | 208/392 | 3/95 | 8 | 5 | 3.16% |
| without_source_review_learning | 203/392 | 0/95 | 4 | 4 | 0.00% |
| without_source_match_intelligence | 202/392 | 3/95 | 12 | 9 | 3.16% |
| without_source_totals_market | 204/392 | 3/95 | 11 | 8 | 3.16% |
| without_source_market_movement | 204/392 | 3/95 | 11 | 8 | 3.16% |
| without_source_outcome_temperature_calibration | 204/392 | 3/95 | 11 | 8 | 3.16% |
| without_source_league_direction_guard | 204/392 | 3/95 | 11 | 8 | 3.16% |
| without_source_final_direction_arbitration | 204/392 | 3/95 | 11 | 8 | 3.16% |
| without_source_draw_market_confirmation | 204/392 | 3/95 | 11 | 8 | 3.16% |

## 联赛独立结果

| 联赛/方案 | 总命中 | 平局命中 | 选平 | 平局误报 | 平局召回 |
|---|---:|---:|---:|---:|---:|
| premier_league/baseline | 38/80 | 2/23 | 4 | 2 | 8.70% |
| premier_league/unified_candidates | 38/80 | 1/23 | 1 | 0 | 4.35% |
| la_liga/baseline | 49/98 | 0/27 | 1 | 1 | 0.00% |
| la_liga/unified_candidates | 48/98 | 0/27 | 1 | 1 | 0.00% |
| serie_a/baseline | 46/80 | 0/14 | 5 | 5 | 0.00% |
| serie_a/unified_candidates | 48/80 | 0/14 | 2 | 2 | 0.00% |
| bundesliga/baseline | 33/63 | 1/13 | 1 | 0 | 7.69% |
| bundesliga/unified_candidates | 32/63 | 0/13 | 0 | 0 | 0.00% |
| ligue_1/baseline | 38/71 | 0/18 | 0 | 0 | 0.00% |
| ligue_1/unified_candidates | 38/71 | 0/18 | 0 | 0 | 0.00% |

## 概率误差与误改

| 方案 | NLL | Brier | 新增正确 | 损失正确 | 净变化 |
|---|---:|---:|---:|---:|---:|
| baseline | 0.980023 | 0.583200 | 0 | 0 | +0 |
| unified_candidates | 0.981185 | 0.584076 | 7 | 7 | +0 |
| without_model_poisson | 0.978172 | 0.581886 | 4 | 1 | +3 |
| without_model_dixon_coles | 0.978767 | 0.582247 | 3 | 0 | +3 |
| without_model_elo | 0.985373 | 0.587241 | 6 | 9 | -3 |
| without_model_glicko | 0.982801 | 0.585233 | 2 | 6 | -4 |
| without_model_logistic_regression | 0.980267 | 0.583532 | 1 | 2 | -1 |
| without_model_random_forest | 0.978926 | 0.582437 | 4 | 5 | -1 |
| without_model_xg | 0.979706 | 0.583061 | 0 | 1 | -1 |
| without_model_bayesian | 0.979076 | 0.582613 | 0 | 1 | -1 |
| without_model_expert | 0.979857 | 0.583095 | 1 | 1 | +0 |
| without_source_historical_market_similarity | 0.968891 | 0.575245 | 4 | 0 | +4 |
| without_source_review_learning | 0.981235 | 0.583504 | 7 | 8 | -1 |
| without_source_match_intelligence | 0.979709 | 0.582685 | 0 | 2 | -2 |
| without_source_totals_market | 0.980131 | 0.583204 | 0 | 0 | +0 |
| without_source_market_movement | 0.977057 | 0.581355 | 0 | 0 | +0 |
| without_source_outcome_temperature_calibration | 0.990934 | 0.590926 | 0 | 0 | +0 |
| without_source_league_direction_guard | 0.981184 | 0.584059 | 0 | 0 | +0 |
| without_source_final_direction_arbitration | 0.980011 | 0.583190 | 0 | 0 | +0 |
| without_source_draw_market_confirmation | 0.980004 | 0.583188 | 0 | 0 | +0 |

## 仲裁实现及适用边界

先收集所有被授权的翻边候选，同方向概率调整仍遵守现有账本；候选按来源去重。最终对预算投影后的候选比较，已满足现有联赛门槛的最终平局规则优先，其余候选只有方向优势强于当前保留方向才参与提交。最后通过原始账本提交一次。这改变的是提交时点与候选优先级，没有清空flip_target，也没有关闭预算、锁或去重。

优先级和候选优势是预先固定的研究政策，没有用本批赛果拟合阈值。但原有规则和本轮方案都曾接触同一批历史样本，多重消融结果不可充当独立认证。所有新增能力仅在replay-latest-accuracy研究命令显式开启；正式predict-match沿用原账本。

## 日期切片与统计不确定性

完整联赛×实验、月份切片、配对日期块bootstrap区间见[metrics.json](metrics.json)。同日比赛整体重采样；区间为探索性描述，未校正多重选择。没有从20组最优结果中自动选择生产配置。

## 平局候选的拒绝机制

按来源去重后的候选计数；同场可能有多个来源，不能把候选数当作比赛数。

| 联赛 | 平局候选 | 优势比较拒绝 | 其中真实平局 | 来源重复拒绝 | 获准候选 |
|---|---:|---:|---:|---:|---:|
| premier_league | 16 | 15 | 3 | 0 | 1 |
| la_liga | 3 | 1 | 0 | 1 | 1 |
| serie_a | 9 | 5 | 0 | 1 | 3 |
| bundesliga | 1 | 1 | 1 | 0 | 0 |
| ligue_1 | 1 | 1 | 1 | 0 | 0 |

## 每个分量的联赛独立影响

以下均为干预减去同联赛基准。净命中为正表示停用后少错，不能解释为独立赛前收益；NLL差为负表示概率误差降低。意甲已停用逻辑回归的零变化是执行校验。

| 联赛 | 实验 | 净命中 | 平局命中差 | 平局误报差 | NLL差 | Brier差 |
|---|---|---:|---:|---:|---:|---:|
| premier_league | unified_candidates | +0 | -1 | -2 | +0.000104 | +0.000244 |
| premier_league | without_model_poisson | +1 | +0 | +0 | -0.000416 | +0.000035 |
| premier_league | without_model_dixon_coles | +1 | +0 | +0 | +0.000088 | +0.000200 |
| premier_league | without_model_elo | -3 | +0 | +2 | +0.002768 | +0.001868 |
| premier_league | without_model_glicko | -2 | +0 | +2 | +0.001226 | +0.000759 |
| premier_league | without_model_logistic_regression | -1 | +0 | +2 | -0.001720 | -0.000973 |
| premier_league | without_model_random_forest | +1 | +0 | -1 | -0.000728 | -0.000432 |
| premier_league | without_model_xg | +0 | +0 | +1 | +0.002303 | +0.001717 |
| premier_league | without_model_bayesian | +0 | +0 | +1 | +0.001008 | +0.000838 |
| premier_league | without_model_expert | +0 | +0 | +0 | -0.000012 | +0.000076 |
| premier_league | without_source_historical_market_similarity | +1 | +0 | -1 | +0.000551 | -0.000060 |
| premier_league | without_source_review_learning | -1 | -2 | -1 | +0.000354 | +0.000009 |
| premier_league | without_source_match_intelligence | +0 | +0 | +1 | -0.002710 | -0.001743 |
| premier_league | without_source_totals_market | +0 | +0 | +0 | -0.002242 | -0.001604 |
| premier_league | without_source_market_movement | +0 | +0 | +0 | -0.004084 | -0.003188 |
| premier_league | without_source_outcome_temperature_calibration | +0 | +0 | +0 | +0.000000 | +0.000000 |
| premier_league | without_source_league_direction_guard | +0 | +0 | +0 | +0.000000 | -0.000003 |
| premier_league | without_source_final_direction_arbitration | +0 | +0 | +0 | +0.000000 | +0.000000 |
| premier_league | without_source_draw_market_confirmation | +0 | +0 | +0 | +0.000000 | +0.000000 |
| la_liga | unified_candidates | -1 | +0 | +0 | +0.002678 | +0.002131 |
| la_liga | without_model_poisson | +0 | +0 | +0 | -0.004072 | -0.003025 |
| la_liga | without_model_dixon_coles | +0 | +0 | +0 | -0.001422 | -0.001279 |
| la_liga | without_model_elo | -3 | +1 | +2 | +0.012528 | +0.009254 |
| la_liga | without_model_glicko | -2 | +0 | +1 | +0.006853 | +0.004760 |
| la_liga | without_model_logistic_regression | +0 | +0 | +0 | -0.001837 | -0.001029 |
| la_liga | without_model_random_forest | -2 | +0 | +0 | +0.005150 | +0.003569 |
| la_liga | without_model_xg | +0 | +0 | +0 | -0.004428 | -0.002703 |
| la_liga | without_model_bayesian | -1 | +0 | +1 | -0.001196 | -0.000665 |
| la_liga | without_model_expert | -1 | +0 | +0 | +0.002327 | +0.001591 |
| la_liga | without_source_historical_market_similarity | +0 | +0 | +0 | -0.009509 | -0.006628 |
| la_liga | without_source_review_learning | +1 | +0 | +0 | +0.002891 | +0.002794 |
| la_liga | without_source_match_intelligence | +0 | +0 | +0 | +0.002603 | +0.001079 |
| la_liga | without_source_totals_market | +0 | +0 | +0 | -0.000633 | -0.000470 |
| la_liga | without_source_market_movement | +0 | +0 | +0 | +0.000606 | +0.000997 |
| la_liga | without_source_outcome_temperature_calibration | +0 | +0 | +0 | +0.014208 | +0.009677 |
| la_liga | without_source_league_direction_guard | +0 | +0 | +0 | +0.000000 | +0.000000 |
| la_liga | without_source_final_direction_arbitration | +0 | +0 | +0 | +0.000000 | +0.000000 |
| la_liga | without_source_draw_market_confirmation | +0 | +0 | +0 | +0.000000 | +0.000000 |
| serie_a | unified_candidates | +2 | +0 | -3 | -0.005215 | -0.003196 |
| serie_a | without_model_poisson | +0 | +0 | +0 | +0.003030 | +0.002122 |
| serie_a | without_model_dixon_coles | +0 | +0 | +0 | +0.000865 | +0.000591 |
| serie_a | without_model_elo | +1 | +0 | +1 | +0.001126 | +0.001295 |
| serie_a | without_model_glicko | +0 | +0 | +0 | +0.001537 | +0.001453 |
| serie_a | without_model_logistic_regression | +0 | +0 | +0 | +0.000000 | +0.000000 |
| serie_a | without_model_random_forest | +1 | +0 | +0 | -0.004457 | -0.003142 |
| serie_a | without_model_xg | -1 | +0 | +0 | +0.001831 | +0.001100 |
| serie_a | without_model_bayesian | +0 | +0 | +0 | -0.004657 | -0.003330 |
| serie_a | without_model_expert | +1 | +0 | -1 | -0.001378 | -0.000901 |
| serie_a | without_source_historical_market_similarity | +2 | +0 | -2 | -0.036160 | -0.024671 |
| serie_a | without_source_review_learning | +0 | +0 | -3 | +0.001184 | -0.000532 |
| serie_a | without_source_match_intelligence | +0 | +0 | +0 | -0.003476 | -0.002508 |
| serie_a | without_source_totals_market | +0 | +0 | +0 | +0.000957 | +0.000264 |
| serie_a | without_source_market_movement | +0 | +0 | +0 | +0.000590 | -0.000129 |
| serie_a | without_source_outcome_temperature_calibration | +0 | +0 | +0 | +0.021486 | +0.015813 |
| serie_a | without_source_league_direction_guard | +0 | +0 | +0 | +0.000000 | +0.000000 |
| serie_a | without_source_final_direction_arbitration | +0 | +0 | +0 | -0.000061 | -0.000051 |
| serie_a | without_source_draw_market_confirmation | +0 | +0 | +0 | +0.000000 | +0.000000 |
| bundesliga | unified_candidates | -1 | -1 | +0 | +0.006880 | +0.004232 |
| bundesliga | without_model_poisson | +1 | +0 | +0 | -0.004222 | -0.003266 |
| bundesliga | without_model_dixon_coles | +1 | +0 | +0 | -0.003752 | -0.002858 |
| bundesliga | without_model_elo | +1 | +0 | +0 | +0.002964 | +0.002626 |
| bundesliga | without_model_glicko | +0 | +0 | +0 | +0.002528 | +0.001969 |
| bundesliga | without_model_logistic_regression | +0 | +0 | +0 | +0.006499 | +0.004951 |
| bundesliga | without_model_random_forest | +0 | +0 | +0 | -0.003011 | -0.002176 |
| bundesliga | without_model_xg | +0 | +0 | +0 | +0.002259 | +0.001322 |
| bundesliga | without_model_bayesian | +0 | +0 | +0 | +0.002893 | +0.002101 |
| bundesliga | without_model_expert | +0 | +0 | +0 | -0.000579 | -0.000452 |
| bundesliga | without_source_historical_market_similarity | +0 | +0 | +0 | -0.014038 | -0.009577 |
| bundesliga | without_source_review_learning | -1 | -1 | +0 | +0.010210 | +0.006089 |
| bundesliga | without_source_match_intelligence | +0 | +0 | +0 | -0.001796 | -0.001508 |
| bundesliga | without_source_totals_market | +0 | +0 | +0 | +0.003213 | +0.002404 |
| bundesliga | without_source_market_movement | +0 | +0 | +0 | -0.005015 | -0.001998 |
| bundesliga | without_source_outcome_temperature_calibration | +0 | +0 | +0 | +0.001034 | +0.000703 |
| bundesliga | without_source_league_direction_guard | +0 | +0 | +0 | +0.000000 | +0.000000 |
| bundesliga | without_source_final_direction_arbitration | +0 | +0 | +0 | +0.000000 | +0.000000 |
| bundesliga | without_source_draw_market_confirmation | +0 | +0 | +0 | -0.000115 | -0.000076 |
| ligue_1 | unified_candidates | +0 | +0 | +0 | +0.002376 | +0.001466 |
| ligue_1 | without_model_poisson | +1 | +0 | +0 | -0.003798 | -0.002612 |
| ligue_1 | without_model_dixon_coles | +1 | +0 | +0 | -0.002715 | -0.001854 |
| ligue_1 | without_model_elo | +1 | +1 | +0 | +0.005226 | +0.003640 |
| ligue_1 | without_model_glicko | +0 | +1 | +0 | +0.000523 | +0.000413 |
| ligue_1 | without_model_logistic_regression | +0 | +0 | +0 | +0.000052 | -0.000044 |
| ligue_1 | without_model_random_forest | -1 | +1 | +0 | -0.004650 | -0.003185 |
| ligue_1 | without_model_xg | +0 | +0 | +0 | -0.002299 | -0.001385 |
| ligue_1 | without_model_bayesian | +0 | +0 | +0 | -0.002030 | -0.001383 |
| ligue_1 | without_model_expert | +0 | +0 | +0 | -0.002047 | -0.001446 |
| ligue_1 | without_source_historical_market_similarity | +1 | +0 | +0 | +0.004243 | +0.001586 |
| ligue_1 | without_source_review_learning | +0 | +0 | +0 | -0.008089 | -0.006992 |
| ligue_1 | without_source_match_intelligence | -2 | +0 | +0 | +0.003238 | +0.001795 |
| ligue_1 | without_source_totals_market | +0 | +0 | +0 | +0.000070 | +0.000048 |
| ligue_1 | without_source_market_movement | +0 | +0 | +0 | -0.008825 | -0.006054 |
| ligue_1 | without_source_outcome_temperature_calibration | +0 | +0 | +0 | +0.015503 | +0.010856 |
| ligue_1 | without_source_league_direction_guard | +0 | +0 | +0 | +0.006412 | +0.004743 |
| ligue_1 | without_source_final_direction_arbitration | +0 | +0 | +0 | +0.000000 | +0.000000 |
| ligue_1 | without_source_draw_market_confirmation | +0 | +0 | +0 | +0.000000 | +0.000000 |

## 消融定位：值得保留与优先复查的分量

每个单元格列出该类干预中净命中最大或最小的全部并列项。停用后净增表示当前链内可能有拖累；停用后净减表示该分量在当前链内有贡献。它们不是独立贡献相加，不代表同时停用可叠加收益。零变化不列作有贡献或拖累。

| 联赛 | 类别 | 停用后净增最多（优先复查） | 停用后净减最多（保留价值） |
|---|---|---|---|
| premier_league | model | poisson +1场，平局+0，误报+0，NLL-0.0004；dixon_coles +1场，平局+0，误报+0，NLL+0.0001；random_forest +1场，平局+0，误报-1，NLL-0.0007 | elo -3场，平局+0，误报+2，NLL+0.0028 |
| premier_league | source | historical_market_similarity +1场，平局+0，误报-1，NLL+0.0006 | review_learning -1场，平局-2，误报-1，NLL+0.0004 |
| la_liga | model | 无净变化证据 | elo -3场，平局+1，误报+2，NLL+0.0125 |
| la_liga | source | review_learning +1场，平局+0，误报+0，NLL+0.0029 | 无净变化证据 |
| serie_a | model | elo +1场，平局+0，误报+1，NLL+0.0011；random_forest +1场，平局+0，误报+0，NLL-0.0045；expert +1场，平局+0，误报-1，NLL-0.0014 | xg -1场，平局+0，误报+0，NLL+0.0018 |
| serie_a | source | historical_market_similarity +2场，平局+0，误报-2，NLL-0.0362 | 无净变化证据 |
| bundesliga | model | poisson +1场，平局+0，误报+0，NLL-0.0042；dixon_coles +1场，平局+0，误报+0，NLL-0.0038；elo +1场，平局+0，误报+0，NLL+0.0030 | 无净变化证据 |
| bundesliga | source | 无净变化证据 | review_learning -1场，平局-1，误报+0，NLL+0.0102 |
| ligue_1 | model | poisson +1场，平局+0，误报+0，NLL-0.0038；dixon_coles +1场，平局+0，误报+0，NLL-0.0027；elo +1场，平局+1，误报+0，NLL+0.0052 | random_forest -1场，平局+1，误报+0，NLL-0.0046 |
| ligue_1 | source | historical_market_similarity +1场，平局+0，误报+0，NLL+0.0042 | match_intelligence -2场，平局+0，误报+0，NLL+0.0032 |

[分量影响明细](league_component_impacts.json)列出每次停用的救回、误改、平局与概率代价，以及8/9/10月分段。应复查跨月份方向是否一致，不能直接把本批最高净增项变成生产配置。

## 平局收益是否伴随总体代价

以下仅列平局命中增加的联赛内干预，完整呈现总命中和概率代价。命中增加但总体变差的干预，不能按召回指标单独推荐。

| 联赛 | 干预 | 平局命中差 | 总命中差 | 平局误报差 | NLL差 | 月份净命中 |
|---|---|---:|---:|---:|---:|---|
| la_liga | without_model_elo | +1 | -3 | +2 | +0.012528 | 2026-08: -3；2026-09: +0；2026-10: +0 |
| ligue_1 | without_model_elo | +1 | +1 | +0 | +0.005226 | 2026-08: +1；2026-09: +0；2026-10: +0 |
| ligue_1 | without_model_glicko | +1 | +0 | +0 | +0.000523 | 2026-08: +1；2026-09: -1；2026-10: +0 |
| ligue_1 | without_model_random_forest | +1 | -1 | +0 | -0.004650 | 2026-08: +1；2026-09: -1；2026-10: -1 |

## 基础融合的平局压缩

全量均值只描述概率压缩，不能单凭均值认定组件无效。是否拖累最终结论仍以完整链消融和误改比较判断。

| 联赛 | 模型融合平均平局概率 | Elo | Glicko | 最终平均平局概率 |
|---|---:|---:|---:|---:|
| premier_league | 22.45% | 16.41% | 17.02% | 29.12% |
| la_liga | 21.48% | 13.85% | 14.44% | 26.83% |
| serie_a | 21.28% | 14.20% | 14.75% | 27.44% |
| bundesliga | 20.06% | 13.94% | 14.55% | 26.20% |
| ligue_1 | 21.90% | 14.50% | 15.01% | 27.40% |

[基础概率与账本归因](support/baseline_attribution.json)同时列出全部活跃组件均值、真实平局子集均值、首个改判来源及被拒绝的平局请求。同一比赛多个阶段可能重复请求，次数不能当作独立比赛数。

## 平局排序与首选方向分开核验

AUC衡量真实平局是否比非平局得到更高分数，0.5接近无排序区分。基础融合在全部392场都未把平局排到概率第一；后验链在部分联赛增加选平，但可能同时损坏排序。以下描述当前批次，不能单独替代完整链消融。

| 联赛 | 基础融合平局AUC | 最终平局AUC | 基础融合NLL | 最终NLL |
|---|---:|---:|---:|---:|
| premier_league | 0.5934 | 0.4714 | 1.068936 | 1.043160 |
| la_liga | 0.6515 | 0.6265 | 0.994053 | 0.963376 |
| serie_a | 0.6602 | 0.5498 | 0.903219 | 0.920024 |
| bundesliga | 0.4831 | 0.4431 | 1.027574 | 1.011025 |
| ligue_1 | 0.6090 | 0.6331 | 0.997359 | 0.971956 |

[各组件概率明细](support/component_probability_metrics.json)包含全部活跃组件的AUC、NLL、Brier与平局概率分箱。原生expert概率有约1e-6的舍入和误差，此处诊断先归一化并记录最大偏差；正式CLI概率及最终命中统计保持原值。

## 结果判断

来源消融中，停用历史相似盘来源总命中204→208，平局误报8→5，NLL由0.980023降至0.968891；救回4场、误改0场，但平局命中仍为3/95。净增分布为英超+1、西甲0、意甲+2、德甲0、法甲+1，概率误差改善主要来自意甲，英超与法甲NLL反而升高。全样本日期块命中增益区间为+0.22至+2.24个百分点，未经多重选择校正，且样本被反复用于研究，不能据此认证赛前收益或统一停用该来源。

模型消融中，单独停用Poisson或Dixon–Coles各净增3场总命中，平局命中不变；停用Elo虽增加2场平局命中，却增加5次平局误报、降低3场总命中，NLL与Brier变差。法甲停用Elo的单场平局增益仅来自8月，9、10月没有新增平局，不足以证明稳定提升。停用复盘学习来源则丢失基准全部3场正确平局，当前仍有保留价值。各单项消融的收益不能相加。

统一仲裁总命中变化+0场，平局命中变化-2场，平局误报变化-5场；NLL变化+0.001162，Brier变化+0.000876。
候选提交延迟会改变后续规则输入；只保留较强概率优势的政策可能过滤真实平局。因此工程上解决候选提交冲突不等于统计上提升平局召回。
逐场证据已确认丢失的两场正确平局均有review_learning平局候选：利兹联vs布伦特福德1-1、柏林联合vs法兰克福3-3。它们没有被经验锁或second_flip直接拒绝，预算投影也能形成平局首选；候选投影后的方向优势分别为0.02305与0.00120，均被固定仲裁政策标为weaker_than_retained_direction而未提交。这定位了此次退化的具体机制，不能据此按两场已知赛果调整阈值。
本轮保持研究入口，未晋升任何生产模型或仲裁策略。不能按已知少数平局放开限制后再以同批重跑充当样本外提升。消融的正负影响应按联赛形成预先固定的候选，再接受新增认证赛前样本检验。
[候选诊断](candidate_diagnostics.json)包含各联赛拦截原因、候选来源与每场预算投影。

## 逐场变化

| 日期 | 联赛 | 比赛 | 赛果 | 原方向 | 仲裁方向 | 原正确 | 新正确 |
|---|---|---|---|---|---|---|---|
| 2026-08-22 | premier_league | 埃弗顿 vs 水晶宫 | 2-0 | 平局 | 主胜 | False | True |
| 2026-08-22 | premier_league | 诺丁汉森林 vs 利兹联 | 0-1 | 平局 | 主胜 | False | False |
| 2026-08-30 | premier_league | 利兹联 vs 布伦特福德 | 1-1 | 平局 | 客胜 | True | False |
| 2026-08-24 | la_liga | 赫塔费 vs 桑坦德竞技 | 1-0 | 主胜 | 客胜 | True | False |
| 2026-08-29 | la_liga | 阿拉维斯 vs 比利亚雷亚尔 | 1-0 | 主胜 | 客胜 | True | False |
| 2026-09-17 | la_liga | 拉科鲁尼亚 vs 塞维利亚 | 0-1 | 主胜 | 客胜 | False | True |
| 2026-10-18 | la_liga | 瓦伦西亚 vs 毕尔巴鄂竞技 | 0-0 | 主胜 | 客胜 | False | False |
| 2026-08-25 | serie_a | 博洛尼亚 vs 拉齐奥 | 0-1 | 平局 | 主胜 | False | False |
| 2026-08-31 | serie_a | 那不勒斯 vs 科莫 | 1-2 | 平局 | 主胜 | False | False |
| 2026-09-07 | serie_a | 博洛尼亚 vs 萨索洛 | 2-2 | 客胜 | 主胜 | False | False |
| 2026-09-08 | serie_a | 乌迪内斯 vs 拉齐奥 | 1-2 | 主胜 | 客胜 | False | True |
| 2026-09-13 | serie_a | 莱切 vs 蒙扎 | 3-2 | 客胜 | 主胜 | False | True |
| 2026-09-20 | serie_a | 佛罗伦萨 vs 那不勒斯 | 1-1 | 主胜 | 客胜 | False | False |
| 2026-10-20 | serie_a | 蒙扎 vs 卡利亚里 | 4-0 | 主胜 | 客胜 | True | False |
| 2026-10-24 | serie_a | 卡利亚里 vs 博洛尼亚 | 0-2 | 平局 | 客胜 | False | True |
| 2026-08-29 | bundesliga | 柏林联合 vs 法兰克福 | 3-3 | 平局 | 客胜 | True | False |
| 2026-08-23 | ligue_1 | 特鲁瓦 vs 巴黎FC | 0-0 | 主胜 | 客胜 | False | False |
| 2026-08-31 | ligue_1 | 摩纳哥 vs 马赛 | 2-0 | 客胜 | 主胜 | False | True |
| 2026-09-12 | ligue_1 | 斯特拉斯堡 vs 摩纳哥 | 1-1 | 主胜 | 客胜 | False | False |
| 2026-09-13 | ligue_1 | 巴黎FC vs 里昂 | 0-0 | 主胜 | 客胜 | False | False |
| 2026-09-13 | ligue_1 | 欧塞尔 vs 尼斯 | 1-0 | 主胜 | 客胜 | True | False |
| 2026-09-20 | ligue_1 | 欧塞尔 vs 布雷斯特 | 2-1 | 主胜 | 客胜 | True | False |
| 2026-10-11 | ligue_1 | 尼斯 vs 斯特拉斯堡 | 2-1 | 客胜 | 主胜 | False | True |

## 审计与来源

[独立审计](audit.json)验证输入、身份、三盘、日期、实际停用、账本恢复及输出一致性。[逐场变化](decision_changes.json.gz)包含全部实验的改判、概率与赛果。
[执行计划与代码指纹](support/plan.json)、[完整执行指纹](support/completed_manifest.json)、[不可变输入](support/audited_inputs.json.gz)及support各实验的逐场正式CLI输出构成可复核证据。

全部数值来源于同一内部历史数据集与直接CLI实验，并非三个独立数据来源。原始雷恩vs巴黎的大小球/主客映射问题继续阻断；没有补用另一ID盘口。

## 运行中断及恢复

原实验与报告监听在15:18被任务平台记为process_lost；进程存在性检查确认原进程已退出，未取得平台中断的进一步根因。保留已完成且审计通过的94个联赛输出，仅续跑6个尚无完整输出的实验；并行度由5降为3。恢复前后核验原94个文件SHA256，以及原代码、数据和输入指纹，均无漂移。恢复没有改变研究政策或样本。
[恢复清单](support/recovery/recovery.json)与support/recovery内的原中断日志、续跑日志及执行脚本记录本次恢复。

## 测试验证与未通过项

新增仲裁8项临时合同测试及21项既有专项通过。全量unittest运行1346项：1344通过、1跳过、1错误。错误为既有双进程归档测试的10秒barrier超时；单独原样复跑仍超时，因此不能将全量测试标记为全部通过。
测得该测试worker模块仅导入即耗时约8.02秒；保留相同spawn、10秒barrier和归档合并断言、移除无关推理导入的独立合同在4.08秒内通过，两份预测均保留。这支持启动耗时是超时的重要因素，未证明原测试已修复。为保持本轮执行代码指纹一致，没有在计算过程中改写既有测试或模型代码。
[全量测试日志](support/tests/full_unittest.log)、[原测试单独复跑](support/tests/concurrency_rerun.log)、[最小spawn合同证据](support/tests/minimal_spawn_contract.json)及[仲裁测试记录](support/tests/targeted_methods.json)已归档。
