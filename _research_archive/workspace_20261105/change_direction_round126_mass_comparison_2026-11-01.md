# 第126轮固定核质量独立比较

264折独立Cholesky重建、774个独立标量求根通过。投影最大差异5.101e-14，潜在缩放6.883e-15，带宽5.329e-15，概率1.610e-15。独立复算1393402个距离坐标和524856个辅助标量；梯度0。

| 方案 | 固定对照 | 命中/258 | 对照命中 | 新增/丢失 | 净变化 | NLL差 | 配对整日95%差值区间 |
|---|---|---:|---:|---:|---:|---:|---:|
| latent_mass_outcome_native | round123_latent_outcome_native | 145 | 142 | 13/10 | +3 | +0.004080 | -2.2222至+4.2636 |
| latent_mass_outcome_native | round124_latent_quadratic_outcome_native | 145 | 140 | 15/10 | +5 | -0.000628 | -1.7167至+5.5086 |
| latent_mass_outcome_native | round125_latent_local_outcome_native | 145 | 140 | 11/6 | +5 | -0.019670 | -1.4218至+5.3628 |
| latent_mass_outcome_native_market25 | round123_latent_outcome_native_market25 | 142 | 146 | 2/6 | -4 | +0.005572 | -3.9648至+0.7246 |
| latent_mass_outcome_native_market25 | round124_latent_quadratic_outcome_native_market25 | 142 | 146 | 2/6 | -4 | +0.005537 | -3.9648至+0.7246 |
| latent_mass_outcome_native_market25 | round125_latent_local_outcome_native_market25 | 142 | 143 | 0/1 | -1 | -0.003714 | -1.2876至+0.0000 |
| latent_mass_outcome_native_round94_25 | round123_latent_outcome_native_round94_25 | 149 | 146 | 7/4 | +3 | +0.006084 | -1.4493至+4.2042 |
| latent_mass_outcome_native_round94_25 | round124_latent_quadratic_outcome_native_round94_25 | 149 | 148 | 6/5 | +1 | +0.006030 | -2.1836至+3.4616 |
| latent_mass_outcome_native_round94_25 | round125_latent_local_outcome_native_round94_25 | 149 | 149 | 1/1 | +0 | -0.003694 | -1.1953至+1.1719 |
| latent_mass_joint_native | round123_latent_joint_native | 137 | 136 | 24/23 | +1 | +0.015439 | -4.6980至+5.4301 |
| latent_mass_joint_native | round124_latent_quadratic_joint_native | 137 | 136 | 23/22 | +1 | -0.000959 | -4.4218至+5.1797 |
| latent_mass_joint_native | round125_latent_local_joint_native | 137 | 119 | 31/13 | +18 | -0.037681 | +1.7063至+12.9498 |
| latent_mass_joint_native_market25 | round123_latent_joint_native_market25 | 143 | 144 | 2/3 | -1 | +0.008679 | -2.0921至+1.3202 |
| latent_mass_joint_native_market25 | round124_latent_quadratic_joint_native_market25 | 143 | 145 | 3/5 | -2 | +0.007415 | -2.8037至+1.4494 |
| latent_mass_joint_native_market25 | round125_latent_local_joint_native_market25 | 143 | 142 | 2/1 | +1 | -0.005955 | -1.0001至+1.8073 |
| latent_mass_joint_native_round94_25 | round123_latent_joint_native_round94_25 | 150 | 146 | 9/5 | +4 | +0.008997 | -0.9710至+4.3860 |
| latent_mass_joint_native_round94_25 | round124_latent_quadratic_joint_native_round94_25 | 150 | 145 | 9/4 | +5 | +0.007183 | -0.6623至+4.6265 |
| latent_mass_joint_native_round94_25 | round125_latent_local_joint_native_round94_25 | 150 | 149 | 4/3 | +1 | -0.005819 | -1.9049至+2.6718 |
| latent_mass_joint_offset | round123_latent_joint_offset | 138 | 137 | 6/5 | +1 | +0.001324 | -2.1277至+3.0306 |
| latent_mass_joint_offset | round124_latent_quadratic_joint_offset | 138 | 134 | 8/4 | +4 | -0.002868 | -0.7634至+4.0892 |
| latent_mass_joint_offset | round125_latent_local_joint_offset | 138 | 141 | 5/8 | -3 | +0.008618 | -4.0360至+1.5464 |
| latent_mass_joint_offset_market25 | round123_latent_joint_offset_market25 | 139 | 139 | 0/0 | +0 | +0.001018 | +0.0000至+0.0000 |
| latent_mass_joint_offset_market25 | round124_latent_quadratic_joint_offset_market25 | 139 | 140 | 0/1 | -1 | +0.000307 | -1.3333至+0.0000 |
| latent_mass_joint_offset_market25 | round125_latent_local_joint_offset_market25 | 139 | 140 | 1/2 | -1 | +0.000645 | -1.7699至+0.8658 |
| latent_mass_joint_offset_round94_25 | round123_latent_joint_offset_round94_25 | 145 | 145 | 2/2 | +0 | +0.001410 | -1.6855至+1.4390 |
| latent_mass_joint_offset_round94_25 | round124_latent_quadratic_joint_offset_round94_25 | 145 | 141 | 4/0 | +4 | +0.000684 | +0.3802至+2.9740 |
| latent_mass_joint_offset_round94_25 | round125_latent_local_joint_offset_round94_25 | 145 | 143 | 4/2 | +2 | +0.001021 | -0.7813至+2.1407 |

| 规格 | 核质量最小 | 求根最大残差 | 有效样本最小/中位 | 有效样本<10 | h>Scott | 最大h |
|---|---:|---:|---:|---:|---:|---:|
| latent_mass_outcome_native | 0.1 | 5.551e-17 | 63.2277/107.1541 | 0 | 233 | 1.55574 |
| latent_mass_joint_native | 0.1 | 6.939e-17 | 79.5244/163.9928 | 0 | 258 | 1.90351 |
| latent_mass_joint_offset | 0.1 | 8.327e-17 | 28.0292/65.7543 | 0 | 258 | 2.11914 |

扩大带宽可能使远目标过度平滑；风险不用于筛样。全部258目标、39方案保留。主流水线另核258三盘、264目标结果删除/扰动和88同日未来扰动。多轮历史探索不等同独立留出，超过65%需168命中；不自动激活或事后拼接。
