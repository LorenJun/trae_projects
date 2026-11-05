# 第129轮盘口条件化趋势空间独立比较

264折39维Cholesky投影、774标量核根、774独立BFGS及528差分坐标通过。盘口变换212274、监督209952、辅助139968、距离544760标量重建。投影误差1.295e-14，独立BFGS参数差2.184e-10、终点梯度9.834e-12，概率误差6.909e-11，全部66行指标及报告复读通过。

| 方案 | 固定父项 | 命中/258 | 父命中 | 新增/丢失 | 净变化 | NLL差 | 整日95%差值区间 |
|---|---|---:|---:|---:|---:|---:|---:|
| latent_context_priced_outcome_offset | round128_latent_tilt_priced_outcome_offset | 138 | 136 | 5/3 | +2 | +0.002265 | -1.3216至+2.9851 |
| latent_context_priced_outcome_offset_market25 | round128_latent_tilt_priced_outcome_offset_market25 | 139 | 140 | 0/1 | -1 | +0.000658 | -1.2048至+0.0000 |
| latent_context_priced_outcome_offset_round94_25 | round128_latent_tilt_priced_outcome_offset_round94_25 | 145 | 146 | 0/1 | -1 | +0.000512 | -1.1905至+0.0000 |
| latent_context_residual_outcome_offset | round128_latent_tilt_residual_outcome_offset | 136 | 136 | 2/2 | +0 | -0.000861 | -1.5038至+1.5790 |
| latent_context_residual_outcome_offset_market25 | round128_latent_tilt_residual_outcome_offset_market25 | 142 | 142 | 0/0 | +0 | -0.000363 | +0.0000至+0.0000 |
| latent_context_residual_outcome_offset_round94_25 | round128_latent_tilt_residual_outcome_offset_round94_25 | 146 | 145 | 1/0 | +1 | -0.000282 | +0.0000至+1.1905 |
| latent_context_residual_joint_offset | round128_latent_tilt_residual_joint_offset | 143 | 144 | 0/1 | -1 | +0.000750 | -1.2739至+0.0000 |
| latent_context_residual_joint_offset_market25 | round128_latent_tilt_residual_joint_offset_market25 | 140 | 140 | 0/0 | +0 | +0.000157 | +0.0000至+0.0000 |
| latent_context_residual_joint_offset_round94_25 | round128_latent_tilt_residual_joint_offset_round94_25 | 147 | 146 | 2/1 | +1 | +0.000182 | -1.0453至+2.2222 |

| 规格 | 有效样本最小/中位 | h>Scott | 未截断theta最大 | 超界目标/坐标 | 截断改变Top1 |
|---|---:|---:|---:|---:|---:|
| latent_context_priced_outcome_offset | 16.3035/40.3404 | 170 | 0.697057 | 2/2 | 3 |
| latent_context_residual_outcome_offset | 17.3153/43.6084 | 168 | 0.677501 | 6/6 | 5 |
| latent_context_residual_joint_offset | 27.8581/66.8709 | 258 | 0.579809 | 0/0 | 3 |

固定比较仅增加39维投影中的三项盘口位置输入；局部凸似然及其他规格未改变。先验缩放、同日隔离及三盘门保持。未截断拟合与输出截断分别记录；BFGS状态码与终点核验分别保存。31北京整日10000次配对区间为描述性统计，未校正多轮搜索；完整258目标保留，不冒称独立留出。超过65%需168命中，不事后拼接联赛赢家、不自动激活生产。
