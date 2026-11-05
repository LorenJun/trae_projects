# 第145轮：三类排序整日风险区间

完整258场、31个北京比赛日，以同一组整日重采样对所有18项方案和三类结果配对。10000次，固定种子14501；不删目标、不选阈值、不改变预测。
区间为描述性bootstrap，未校正反复研究同一队列的选择偏差；AUC排序改善不等于Top1或线上有效性。

| 模型 | 结果 | AUC | 对盘口差值 | 差值95%区间 |
|---|---|---:|---:|---|
| market | 主胜 | 0.719189 | 0.000000 | 0.000000至0.000000 |
| market | 平局 | 0.654701 | 0.000000 | 0.000000至0.000000 |
| market | 客胜 | 0.730143 | 0.000000 | 0.000000至0.000000 |
| round94_best | 主胜 | 0.717676 | -0.001513 | -0.030918至0.023487 |
| round94_best | 平局 | 0.608628 | -0.046072 | -0.133301至0.021824 |
| round94_best | 客胜 | 0.732439 | 0.002296 | -0.036707至0.037698 |
| market_earlystop145_compact_depth1 | 主胜 | 0.717131 | -0.002058 | -0.011877至0.009104 |
| market_earlystop145_compact_depth1 | 平局 | 0.617989 | -0.036711 | -0.066738至-0.010054 |
| market_earlystop145_compact_depth1 | 客胜 | 0.735237 | 0.005094 | -0.005996至0.019466 |
| market_earlystop145_compact_depth2 | 主胜 | 0.720823 | 0.001634 | -0.010170至0.016185 |
| market_earlystop145_compact_depth2 | 平局 | 0.576801 | -0.077900 | -0.132019至-0.033296 |
| market_earlystop145_compact_depth2 | 客胜 | 0.736816 | 0.006673 | -0.014493至0.028703 |
| market_earlystop145_expanded_depth1 | 主胜 | 0.719552 | 0.000363 | -0.011490至0.011352 |
| market_earlystop145_expanded_depth1 | 平局 | 0.588360 | -0.066341 | -0.116531至-0.024045 |
| market_earlystop145_expanded_depth1 | 客胜 | 0.729425 | -0.000718 | -0.015062至0.011365 |
| market_earlystop145_expanded_depth2 | 主胜 | 0.718584 | -0.000605 | -0.012526至0.011277 |
| market_earlystop145_expanded_depth2 | 平局 | 0.589825 | -0.064876 | -0.113195至-0.021783 |
| market_earlystop145_expanded_depth2 | 客胜 | 0.733802 | 0.003659 | -0.012867至0.021928 |

| 新模型 | 结果 | 对同设计固定80轮差值 | 差值95%区间 |
|---|---|---:|---|
| market_earlystop145_compact_depth1 | 主胜 | 0.033959 | 0.002631至0.061430 |
| market_earlystop145_compact_depth1 | 平局 | 0.067562 | 0.007620至0.118665 |
| market_earlystop145_compact_depth1 | 客胜 | 0.018153 | -0.020987至0.057365 |
| market_earlystop145_compact_depth2 | 主胜 | 0.051392 | 0.015732至0.080435 |
| market_earlystop145_compact_depth2 | 平局 | 0.076516 | 0.012735至0.134932 |
| market_earlystop145_compact_depth2 | 客胜 | 0.033508 | -0.022626至0.090400 |
| market_earlystop145_expanded_depth1 | 主胜 | 0.021186 | -0.005594至0.044225 |
| market_earlystop145_expanded_depth1 | 平局 | 0.062352 | 0.011927至0.113012 |
| market_earlystop145_expanded_depth1 | 客胜 | -0.001794 | -0.042741至0.031911 |
| market_earlystop145_expanded_depth2 | 主胜 | 0.030993 | -0.005957至0.060588 |
| market_earlystop145_expanded_depth2 | 平局 | 0.076679 | -0.003259至0.159734 |
| market_earlystop145_expanded_depth2 | 客胜 | -0.003229 | -0.049474至0.038575 |

1080组独立带整日重数的正负样本对复算，与ROC积分最大误差0。全部18项×3结果的区间与无效重采样数见JSON。
