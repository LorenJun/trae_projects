# 第124轮二次共享趋势的独立比较

264折独立Cholesky投影重建通过，投影最大差异5.101e-14，潜在缩放最大差异6.883e-15，重拟合概率最大差异3.871e-10。逐标量复算1553918个二次坐标及524856个历史辅助目标，并逐字段核实与第123轮冻结投影相同。

| 方案 | 线性对照 | 命中/258 | 对照命中 | 新增/丢失 | 净变化 | NLL差 |
|---|---|---:|---:|---:|---:|---:|
| latent_quadratic_outcome_native | round123_latent_outcome_native | 140 | 142 | 2/4 | -2 | +0.004707 |
| latent_quadratic_outcome_native_market25 | round123_latent_outcome_native_market25 | 146 | 146 | 0/0 | +0 | +0.000035 |
| latent_quadratic_outcome_native_round94_25 | round123_latent_outcome_native_round94_25 | 148 | 146 | 2/0 | +2 | +0.000054 |
| latent_quadratic_joint_native | round123_latent_joint_native | 136 | 136 | 5/5 | +0 | +0.016399 |
| latent_quadratic_joint_native_market25 | round123_latent_joint_native_market25 | 145 | 144 | 2/1 | +1 | +0.001263 |
| latent_quadratic_joint_native_round94_25 | round123_latent_joint_native_round94_25 | 145 | 146 | 1/2 | -1 | +0.001814 |
| latent_quadratic_joint_offset | round123_latent_joint_offset | 134 | 137 | 3/6 | -3 | +0.004192 |
| latent_quadratic_joint_offset_market25 | round123_latent_joint_offset_market25 | 140 | 139 | 1/0 | +1 | +0.000711 |
| latent_quadratic_joint_offset_round94_25 | round123_latent_joint_offset_round94_25 | 141 | 145 | 0/4 | -4 | +0.000726 |

完整258场与九项固定线性对照保持不变。主流水线另证258真实三盘、264目标结果及辅助字段删除/扰动不变、88同日未来全通道扰动不变、概率及整日风险。该队列已多轮查看，不冒称独立留出；超过65%需168命中，不作事后联赛赢家拼接。
