# 第133轮固定三尺度独立比较

264折71维Cholesky投影、2322标量核根、2322全系数BFGS、5808差分坐标与102项指标复读通过。投影差3.376e-14，系数差2.266e-10，概率差7.645e-11。

| 固定方案 | 新命中/258 | 父命中 | 新增/丢失 | NLL差 | 整日95%差值区间 |
|---|---:|---:|---:|---:|---:|
| latent_multiscale_priced_outcome_offset | 137 | 135 | 2/0 | -0.001851 | +0.0000至+1.7545 |
| latent_multiscale_priced_outcome_offset_market25 | 141 | 141 | 0/0 | +0.000064 | +0.0000至+0.0000 |
| latent_multiscale_priced_outcome_offset_round94_25 | 144 | 145 | 0/1 | +0.000053 | -1.2295至+0.0000 |
| latent_multiscale_residual_outcome_offset | 133 | 132 | 4/3 | -0.002760 | -2.1741至+2.9046 |
| latent_multiscale_residual_outcome_offset_market25 | 140 | 140 | 0/0 | -0.000166 | +0.0000至+0.0000 |
| latent_multiscale_residual_outcome_offset_round94_25 | 145 | 145 | 0/0 | -0.000196 | +0.0000至+0.0000 |
| latent_multiscale_residual_joint_offset | 134 | 133 | 1/0 | -0.001466 | +0.0000至+1.2766 |
| latent_multiscale_residual_joint_offset_market25 | 139 | 139 | 1/1 | -0.000072 | -1.1236至+1.0831 |
| latent_multiscale_residual_joint_offset_round94_25 | 145 | 145 | 0/0 | -0.000124 | +0.0000至+0.0000 |

固定0.05/0.10/0.20各自拟合并生成概率，然后逐类平均。0.10分量恢复父轮。单尺度仅是审计分量，不能另行择优。完整258目标保持；固定九项配对。31北京日10000次bootstrap只作描述，未校正多轮搜索，历史队列不是独立留出。不激活生产。
