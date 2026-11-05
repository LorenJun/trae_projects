# 第131轮三盘位置条件化独立比较

1433原盘口四字段、264折43维Cholesky投影、774标量核根、774独立全系数BFGS、1936差分坐标通过。投影差1.565e-14，系数差2.799e-10，独立终点梯度9.998e-12，概率差7.040e-11；84项指标和报告复读通过。

| 固定方案 | 新命中/258 | 父命中 | 新增/丢失 | NLL差 | 整日95%差值区间 |
|---|---:|---:|---:|---:|---:|
| latent_secondary_priced_outcome_offset | 134 | 136 | 3/5 | +0.006593 | -2.8342至+1.0067 |
| latent_secondary_priced_outcome_offset_market25 | 138 | 139 | 0/1 | +0.001408 | -1.2295至+0.0000 |
| latent_secondary_priced_outcome_offset_round94_25 | 145 | 145 | 0/0 | +0.001132 | +0.0000至+0.0000 |
| latent_secondary_residual_outcome_offset | 134 | 136 | 4/6 | +0.008545 | -3.3475至+1.4653 |
| latent_secondary_residual_outcome_offset_market25 | 141 | 142 | 0/1 | +0.001762 | -1.4337至+0.0000 |
| latent_secondary_residual_outcome_offset_round94_25 | 143 | 146 | 1/4 | +0.001647 | -2.5158至+0.0000 |
| latent_secondary_residual_joint_offset | 134 | 141 | 0/7 | +0.005218 | -4.7023至-0.9494 |
| latent_secondary_residual_joint_offset_market25 | 140 | 140 | 0/0 | +0.001140 | +0.0000至+0.0000 |
| latent_secondary_residual_joint_offset_round94_25 | 146 | 147 | 1/2 | +0.001042 | -2.1053至+1.2001 |

四项新增只改变几何；固定九项配对、258目标全保留。31北京日10000次配对bootstrap为描述区间，未校正多轮搜索；历史队列不是独立留出。水位比为非走盘投注权重，不冒称净胜或大球概率。不自动激活生产。
