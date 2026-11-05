# 第132轮条件转化独立比较

264折71维Cholesky投影、774标量核根、774全系数BFGS、1936差分坐标与93项指标复读通过。投影差3.376e-14，系数差2.117e-10，概率差5.772e-11。

| 固定方案 | 新命中/258 | 父命中 | 新增/丢失 | NLL差 | 整日95%差值区间 |
|---|---:|---:|---:|---:|---:|
| latent_conversion_priced_outcome_offset | 135 | 134 | 10/9 | -0.005295 | -3.3558至+3.9371 |
| latent_conversion_priced_outcome_offset_market25 | 141 | 138 | 4/1 | -0.003315 | -0.4274至+3.0172 |
| latent_conversion_priced_outcome_offset_round94_25 | 145 | 145 | 3/3 | -0.003188 | -2.2365至+2.0325 |
| latent_conversion_residual_outcome_offset | 132 | 134 | 13/15 | -0.001095 | -4.2945至+3.5533 |
| latent_conversion_residual_outcome_offset_market25 | 140 | 141 | 1/2 | -0.002116 | -1.6951至+0.8876 |
| latent_conversion_residual_outcome_offset_round94_25 | 145 | 143 | 5/3 | -0.001826 | -1.5094至+3.3196 |
| latent_conversion_residual_joint_offset | 133 | 134 | 6/7 | -0.000329 | -4.3166至+3.1250 |
| latent_conversion_residual_joint_offset_market25 | 139 | 140 | 1/2 | -0.001118 | -1.6951至+0.8811 |
| latent_conversion_residual_joint_offset_round94_25 | 145 | 146 | 2/3 | -0.000903 | -2.1148至+1.2988 |

28项来自目标日前历史，关联不作因果解释。完整258目标保持；固定九项配对。31北京日10000次bootstrap只作描述，未校正多轮搜索，历史队列不是独立留出。不激活生产。
