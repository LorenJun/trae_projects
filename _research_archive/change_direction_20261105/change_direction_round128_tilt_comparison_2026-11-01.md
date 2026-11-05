# 第128轮逐场赔率凸似然独立比较

264折Cholesky投影、774个标量核根、774次独立零初值BFGS通过；528个差分坐标通过。监督209952、辅助139968、距离544760标量重建。投影最大误差5.496e-14，BFGS参数2.060e-10，候选终点梯度9.972e-11，独立终点梯度9.939e-12，概率5.094e-11。57项指标和报告复读通过。

| 方案 | 固定父项 | 命中/258 | 父命中 | 新增/丢失 | 净变化 | NLL差 | 整日95%差值区间 |
|---|---|---:|---:|---:|---:|---:|---:|
| latent_tilt_priced_outcome_offset | round127_latent_priced_outcome_offset | 136 | 133 | 4/1 | +3 | -0.008596 | +0.0000至+2.3149 |
| latent_tilt_priced_outcome_offset_market25 | round127_latent_priced_outcome_offset_market25 | 140 | 142 | 0/2 | -2 | -0.000578 | -1.8988至+0.0000 |
| latent_tilt_priced_outcome_offset_round94_25 | round127_latent_priced_outcome_offset_round94_25 | 146 | 145 | 2/1 | +1 | -0.000840 | -0.8621至+1.7986 |
| latent_tilt_residual_outcome_offset | round127_latent_residual_outcome_offset | 136 | 134 | 3/1 | +2 | -0.009894 | -0.8547至+2.7238 |
| latent_tilt_residual_outcome_offset_market25 | round127_latent_residual_outcome_offset_market25 | 142 | 142 | 0/0 | +0 | -0.000899 | +0.0000至+0.0000 |
| latent_tilt_residual_outcome_offset_round94_25 | round127_latent_residual_outcome_offset_round94_25 | 145 | 146 | 1/2 | -1 | -0.001117 | -1.2397至+0.0000 |
| latent_tilt_residual_joint_offset | round127_latent_residual_joint_offset | 144 | 138 | 6/0 | +6 | -0.006357 | +0.8264至+4.0000 |
| latent_tilt_residual_joint_offset_market25 | round127_latent_residual_joint_offset_market25 | 140 | 140 | 0/0 | +0 | -0.000580 | +0.0000至+0.0000 |
| latent_tilt_residual_joint_offset_round94_25 | round127_latent_residual_joint_offset_round94_25 | 146 | 147 | 0/1 | -1 | -0.000850 | -1.1905至+0.0000 |

| 规格 | 有效样本最小/中位 | h>Scott | 未截断theta最大 | 超界目标/坐标 | 截断概率最大变化 | 截断改变Top1 |
|---|---:|---:|---:|---:|---:|---:|
| latent_tilt_priced_outcome_offset | 15.7566/40.9874 | 172 | 0.756483 | 3/3 | 0.071516 | 4 |
| latent_tilt_residual_outcome_offset | 16.2625/44.0889 | 168 | 0.680288 | 4/4 | 0.054241 | 7 |
| latent_tilt_residual_joint_offset | 27.9463/66.7063 | 258 | 0.611701 | 1/1 | 0.043645 | 1 |

固定配对仅改变局部输出估计器。截断在凸拟合后应用，未冒称凸优化内约束。独立BFGS要求终点梯度<1e-8、参数差<2e-8、目标差<1e-12；候选Newton仍须<=1e-10。状态码与终点核验分别记录。全部258目标与57方案保留；31北京整日bootstrap为描述性区间，多轮搜索偏差未校正，不等同独立留出。超过65%需168命中，不自动激活生产。
