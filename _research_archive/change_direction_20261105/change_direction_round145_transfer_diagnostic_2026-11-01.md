# 第145轮：历史选轮收益能否迁移

完整258场、88个联赛/北京日折。以下为验收后的描述性诊断，不选阈值、不拼接联赛赢家、不改动任何预测，也不消除反复研究队列的选择偏差。
AUC衡量各结果的排序；验证NLL收益为选定检查点相对0轮盘口，目标NLL收益为完整历史重拟合后相对盘口，正值表示改善。两段并非独立实验样本。

| 方案 | 主胜AUC | 平局AUC | 客胜AUC | 主/平/客预测次数 |
|---|---:|---:|---:|---|
| market | 0.719189 | 0.654701 | 0.730143 | 154/0/104 |
| round94_best | 0.717676 | 0.608628 | 0.732439 | 170/11/77 |
| market_earlystop145_compact_depth1 | 0.717131 | 0.617989 | 0.735237 | 157/4/97 |
| market_earlystop145_compact_depth1_market25 | 0.719976 | 0.643549 | 0.731793 | 156/0/102 |
| market_earlystop145_compact_depth1_round94_25 | 0.723245 | 0.611803 | 0.738681 | 162/9/87 |
| market_tree143_compact_depth1 | 0.683172 | 0.550427 | 0.717084 | 152/26/80 |
| market_earlystop145_compact_depth2 | 0.720823 | 0.576801 | 0.736816 | 157/8/93 |
| market_earlystop145_compact_depth2_market25 | 0.720702 | 0.632886 | 0.733659 | 157/0/101 |
| market_earlystop145_compact_depth2_round94_25 | 0.724274 | 0.608710 | 0.736744 | 165/8/85 |
| market_tree143_compact_depth2 | 0.669431 | 0.500285 | 0.703308 | 142/42/74 |
| market_earlystop145_expanded_depth1 | 0.719552 | 0.588360 | 0.729425 | 156/2/100 |
| market_earlystop145_expanded_depth1_market25 | 0.720097 | 0.636549 | 0.731004 | 154/0/104 |
| market_earlystop145_expanded_depth1_round94_25 | 0.722700 | 0.606024 | 0.734807 | 165/8/85 |
| market_tree143_expanded_depth1 | 0.698366 | 0.526007 | 0.731219 | 145/34/79 |
| market_earlystop145_expanded_depth2 | 0.718584 | 0.589825 | 0.733802 | 155/5/98 |
| market_earlystop145_expanded_depth2_market25 | 0.719431 | 0.633944 | 0.733085 | 154/0/104 |
| market_earlystop145_expanded_depth2_round94_25 | 0.722760 | 0.606431 | 0.737390 | 166/8/84 |
| market_tree143_expanded_depth2 | 0.687591 | 0.513146 | 0.737031 | 139/37/82 |

| 模型 | 分组 | 折 | 目标分母 | 验证NLL收益/折 | 目标NLL收益/场 |
|---|---|---:|---:|---:|---:|
| market_earlystop145_compact_depth1 | all | 88 | 258 | 0.004455 | -0.001902 |
| market_earlystop145_compact_depth1 | validation_old_only | 5 | 15 | 0.007667 | -0.001684 |
| market_earlystop145_compact_depth1 | validation_contains_current | 83 | 243 | 0.004261 | -0.001916 |
| market_earlystop145_compact_depth1 | selected_zero | 42 | 128 | 0.000000 | -0.000000 |
| market_earlystop145_compact_depth1 | selected_positive | 46 | 130 | 0.008522 | -0.003775 |
| market_earlystop145_compact_depth2 | all | 88 | 258 | 0.008171 | -0.005634 |
| market_earlystop145_compact_depth2 | validation_old_only | 5 | 15 | 0.008348 | 0.002205 |
| market_earlystop145_compact_depth2 | validation_contains_current | 83 | 243 | 0.008160 | -0.006117 |
| market_earlystop145_compact_depth2 | selected_zero | 39 | 118 | 0.000000 | -0.000000 |
| market_earlystop145_compact_depth2 | selected_positive | 49 | 140 | 0.014674 | -0.010382 |
| market_earlystop145_expanded_depth1 | all | 88 | 258 | 0.004039 | -0.003472 |
| market_earlystop145_expanded_depth1 | validation_old_only | 5 | 15 | 0.008123 | 0.019363 |
| market_earlystop145_expanded_depth1 | validation_contains_current | 83 | 243 | 0.003793 | -0.004882 |
| market_earlystop145_expanded_depth1 | selected_zero | 41 | 130 | 0.000000 | -0.000000 |
| market_earlystop145_expanded_depth1 | selected_positive | 47 | 128 | 0.007563 | -0.006999 |
| market_earlystop145_expanded_depth2 | all | 88 | 258 | 0.004563 | -0.003402 |
| market_earlystop145_expanded_depth2 | validation_old_only | 5 | 15 | 0.006286 | 0.014225 |
| market_earlystop145_expanded_depth2 | validation_contains_current | 83 | 243 | 0.004459 | -0.004490 |
| market_earlystop145_expanded_depth2 | selected_zero | 48 | 154 | 0.000000 | -0.000000 |
| market_earlystop145_expanded_depth2 | selected_positive | 40 | 104 | 0.010038 | -0.008439 |

独立检查：769356个正负样本对与ROC梯形积分一致；2112组验证检查点加权NLL标量复算一致。
