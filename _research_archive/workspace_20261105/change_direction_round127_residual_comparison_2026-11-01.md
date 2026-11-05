# 第127轮盘口误差监督独立比较

264折独立Cholesky重建、774个独立标量求根通过。监督原值从原比赛标签和同ID盘口重算209952个标量，辅助139968个，距离坐标544760个。投影最大差异5.496e-14，潜在缩放1.310e-14，带宽1.155e-14，概率2.331e-15；48项指标及报告复读通过。

| 方案 | 固定对照 | 命中/258 | 对照命中 | 新增/丢失 | 净变化 | NLL差 | 配对整日95%差值区间 |
|---|---|---:|---:|---:|---:|---:|---:|
| latent_residual_outcome_offset | latent_priced_outcome_offset | 134 | 133 | 7/6 | +1 | +0.007891 | -3.0030至+3.2028 |
| latent_residual_outcome_offset_market25 | latent_priced_outcome_offset_market25 | 142 | 142 | 3/3 | +0 | +0.001685 | -1.9109至+2.3256 |
| latent_residual_outcome_offset_round94_25 | latent_priced_outcome_offset_round94_25 | 146 | 145 | 3/2 | +1 | +0.001917 | -1.4019至+1.9531 |
| latent_residual_joint_offset | round126_latent_mass_joint_offset | 138 | 138 | 6/6 | +0 | +0.004220 | -2.7273至+2.6220 |
| latent_residual_joint_offset_market25 | round126_latent_mass_joint_offset_market25 | 140 | 139 | 1/0 | +1 | +0.001020 | +0.0000至+1.1952 |
| latent_residual_joint_offset_round94_25 | round126_latent_mass_joint_offset_round94_25 | 147 | 145 | 2/0 | +2 | +0.001196 | +0.0000至+1.9920 |
| latent_priced_outcome_offset | round126_latent_mass_joint_offset | 133 | 138 | 4/9 | -5 | +0.007244 | -4.4249至+0.6897 |
| latent_priced_outcome_offset_market25 | round126_latent_mass_joint_offset_market25 | 142 | 139 | 4/1 | +3 | -0.000157 | -0.4367至+2.6472 |
| latent_priced_outcome_offset_round94_25 | round126_latent_mass_joint_offset_round94_25 | 145 | 145 | 2/2 | +0 | -0.000144 | -1.4981至+1.7484 |

| 规格 | 核质量最小 | 求根最大残差 | 有效样本最小/中位 | 有效样本<10 | h>Scott | 最大h |
|---|---:|---:|---:|---:|---:|---:|
| latent_priced_outcome_offset | 0.1 | 5.551e-17 | 15.7566/40.9874 | 0 | 172 | 1.51103 |
| latent_residual_outcome_offset | 0.1 | 5.551e-17 | 16.2625/44.0889 | 0 | 168 | 1.46735 |
| latent_residual_joint_offset | 0.1 | 8.327e-17 | 27.9463/66.7063 | 0 | 258 | 1.99669 |

前两组比较仅改变监督，第三组涉及rank与辅助变化。扩大带宽可能过度平滑，风险不用于筛样。全部258目标和48项方案保留。主流程另核258三盘、264目标污染与88同日未来扰动。多轮历史研究不等同独立留出；超过65%需168命中，不自动激活或事后拼接。
