# 第123轮共享结构的独立比较

264折独立逐行矩阵累加、Cholesky白化和对称特征分解重建通过；投影最大差异5.101e-14，重拟合概率最大差异2.054e-15。核验524856个辅助目标标量，其比赛ID、主客顺序、联赛和日期严格早于目标日。
全部258场保持不变，继承第122轮9项固定对照，禁止事后联赛赢家拼接。

| 方案 | 对照 | 命中/258 | 对照命中 | 新增/丢失 | 净变化 | NLL差 |
|---|---|---:|---:|---:|---:|---:|
| latent_outcome_native | round122_conversion_trend_native | 142 | 137 | 8/3 | +5 | -0.010154 |
| latent_joint_native | latent_outcome_native | 136 | 142 | 3/9 | -6 | +0.010214 |
| latent_joint_native | round122_conversion_trend_native | 136 | 137 | 7/8 | -1 | +0.000059 |
| latent_joint_offset | round122_pressure_conversion_offset | 137 | 141 | 8/12 | -4 | -0.007775 |
| latent_outcome_native_market25 | round122_conversion_trend_native_market25 | 146 | 143 | 3/0 | +3 | -0.000235 |
| latent_joint_native_market25 | latent_outcome_native_market25 | 144 | 146 | 0/2 | -2 | +0.001333 |
| latent_joint_native_market25 | round122_conversion_trend_native_market25 | 144 | 143 | 1/0 | +1 | +0.001098 |
| latent_joint_offset_market25 | round122_pressure_conversion_offset_market25 | 139 | 142 | 2/5 | -3 | +0.000474 |
| latent_outcome_native_round94_25 | round122_conversion_trend_native_round94_25 | 146 | 148 | 0/2 | -2 | -0.000543 |
| latent_joint_native_round94_25 | latent_outcome_native_round94_25 | 146 | 146 | 1/1 | +0 | +0.001484 |
| latent_joint_native_round94_25 | round122_conversion_trend_native_round94_25 | 146 | 148 | 1/3 | -2 | +0.000941 |
| latent_joint_offset_round94_25 | round122_pressure_conversion_offset_round94_25 | 145 | 144 | 3/2 | +1 | -0.000010 |

完整流水线另证258真实三盘、264目标结果和辅助目标删除/扰动不变、88同日未来扰动不变、概率指标及整日bootstrap风险。当前队列已多轮查看，不冒称独立留出；超过65%需168命中。
