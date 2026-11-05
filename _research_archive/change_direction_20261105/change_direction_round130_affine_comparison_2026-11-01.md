# 第130轮局部仿射偏移独立比较

264折39维Cholesky投影、774标量核根、774独立全系数BFGS、1936差分坐标通过。投影最大误差1.295e-14，系数差2.308e-10，独立终点梯度9.793e-12，概率差7.201e-11；75项指标和报告复读通过。

| 固定方案 | 新命中/258 | 父命中 | 新增/丢失 | NLL差 | 整日95%差值区间 |
|---|---:|---:|---:|---:|---:|
| latent_affine_priced_outcome_offset | 136 | 138 | 0/2 | +0.001464 | -1.7442至+0.0000 |
| latent_affine_priced_outcome_offset_market25 | 139 | 139 | 0/0 | +0.000121 | +0.0000至+0.0000 |
| latent_affine_priced_outcome_offset_round94_25 | 145 | 145 | 0/0 | +0.000120 | +0.0000至+0.0000 |
| latent_affine_residual_outcome_offset | 136 | 136 | 1/1 | +0.001507 | -1.0909至+1.0753 |
| latent_affine_residual_outcome_offset_market25 | 142 | 142 | 0/0 | +0.000057 | +0.0000至+0.0000 |
| latent_affine_residual_outcome_offset_round94_25 | 146 | 146 | 1/1 | +0.000086 | -1.0417至+1.1070 |
| latent_affine_residual_joint_offset | 141 | 143 | 0/2 | +0.000480 | -2.1008至+0.0000 |
| latent_affine_residual_joint_offset_market25 | 140 | 140 | 0/0 | -0.000012 | +0.0000至+0.0000 |
| latent_affine_residual_joint_offset_round94_25 | 147 | 147 | 0/0 | -0.000031 | +0.0000至+0.0000 |

| 规格 | 局部有效样本最小/中位 | 斜率范数最大/中位 | 训练偏移最大 | 截断改变Top1 |
|---|---:|---:|---:|---:|
| latent_affine_priced_outcome_offset | 16.3035/40.3404 | 0.344667/0.198949 | 0.837812 | 7 |
| latent_affine_residual_outcome_offset | 17.3153/43.6084 | 0.432553/0.237368 | 0.795372 | 7 |
| latent_affine_residual_joint_offset | 27.8581/66.8709 | 0.439339/0.264693 | 0.698776 | 3 |

仿射斜率与截距在同一历史凸目标中拟合；输出只取目标截距，截断在拟合后应用。固定九项配对仅改变局部估计器，258目标全部保留。31北京日10000次配对bootstrap为描述区间，未校正多轮搜索，历史队列不是独立留出。不自动激活生产。
