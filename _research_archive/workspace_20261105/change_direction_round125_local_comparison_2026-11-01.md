# 第125轮共享局部分布的独立比较

264折独立Cholesky投影重建通过，投影最大差异5.101e-14，潜在缩放最大差异6.883e-15，标量概率最大差异3.053e-15。独立复算1393402个距离坐标与524856个历史辅助标量。没有拟合分类器，梯度计数为0。

| 方案 | 固定对照 | 命中/258 | 对照命中 | 新增/丢失 | 净变化 | NLL差 | 配对整日95%差值区间 |
|---|---|---:|---:|---:|---:|---:|---:|
| latent_local_outcome_native | round123_latent_outcome_native | 140 | 142 | 17/19 | -2 | +0.023750 | -5.2209至+3.6812 |
| latent_local_outcome_native | round124_latent_quadratic_outcome_native | 140 | 140 | 19/19 | +0 | +0.019043 | -4.7394至+5.0179 |
| latent_local_outcome_native_market25 | round123_latent_outcome_native_market25 | 143 | 146 | 2/5 | -3 | +0.009286 | -3.1373至+0.8230 |
| latent_local_outcome_native_market25 | round124_latent_quadratic_outcome_native_market25 | 143 | 146 | 2/5 | -3 | +0.009251 | -3.1373至+0.8230 |
| latent_local_outcome_native_round94_25 | round123_latent_outcome_native_round94_25 | 149 | 146 | 8/5 | +3 | +0.009778 | -1.8315至+4.6026 |
| latent_local_outcome_native_round94_25 | round124_latent_quadratic_outcome_native_round94_25 | 149 | 148 | 7/6 | +1 | +0.009724 | -2.5907至+3.9371 |
| latent_local_joint_native | round123_latent_joint_native | 119 | 136 | 35/52 | -17 | +0.053121 | -14.6617至+1.5931 |
| latent_local_joint_native | round124_latent_quadratic_joint_native | 119 | 136 | 34/51 | -17 | +0.036722 | -14.0971至+0.9555 |
| latent_local_joint_native_market25 | round123_latent_joint_native_market25 | 142 | 144 | 3/5 | -2 | +0.014633 | -2.8455至+1.4286 |
| latent_local_joint_native_market25 | round124_latent_quadratic_joint_native_market25 | 142 | 145 | 4/7 | -3 | +0.013370 | -3.4783至+1.4870 |
| latent_local_joint_native_round94_25 | round123_latent_joint_native_round94_25 | 149 | 146 | 12/9 | +3 | +0.014816 | -2.5775至+5.3140 |
| latent_local_joint_native_round94_25 | round124_latent_quadratic_joint_native_round94_25 | 149 | 145 | 12/8 | +4 | +0.013002 | -2.3125至+5.7146 |
| latent_local_joint_offset | round123_latent_joint_offset | 141 | 137 | 11/7 | +4 | -0.007294 | -1.6556至+5.5000 |
| latent_local_joint_offset | round124_latent_quadratic_joint_offset | 141 | 134 | 12/5 | +7 | -0.011486 | +0.0000至+5.8038 |
| latent_local_joint_offset_market25 | round123_latent_joint_offset_market25 | 140 | 139 | 2/1 | +1 | +0.000373 | -0.8850至+1.7621 |
| latent_local_joint_offset_market25 | round124_latent_quadratic_joint_offset_market25 | 140 | 140 | 2/2 | +0 | -0.000338 | -1.5566至+1.5625 |
| latent_local_joint_offset_round94_25 | round123_latent_joint_offset_round94_25 | 143 | 145 | 3/5 | -2 | +0.000390 | -2.7344至+1.0870 |
| latent_local_joint_offset_round94_25 | round124_latent_quadratic_joint_offset_round94_25 | 143 | 141 | 5/3 | +2 | -0.000337 | -1.0639至+2.7029 |

| 局部规格 | 最小核质量 | 最小局部有效样本 | 有效样本<10 | 先验占比>50% |
|---|---:|---:|---:|---:|
| latent_local_outcome_native | 0.000768046 | 1.0255 | 14 | 107 |
| latent_local_joint_native | 5.4652e-06 | 1.0273 | 74 | 258 |
| latent_local_joint_offset | 8.05267e-07 | 1.4758 | 120 | 258 |

全部258目标保留，核质量弱时回到历史先验；风险计数不用于筛样。主流水线另证258三盘、264目标删除/扰动不变及88同日未来扰动不变。已多轮查看的队列仍为历史探索，超过65%需168命中；不自动激活或拼接联赛赢家。
