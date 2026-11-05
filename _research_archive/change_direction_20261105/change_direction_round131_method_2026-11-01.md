# 第131轮：真实三盘位置条件化的联赛趋势空间

双重核验已完成：当前主流水线PASS、独立比较PASS_DIAGNOSTIC_ONLY。最终来源散列与Top1数值界以本轮最终审计为准。预注册先于第130轮结果，真实执行仅在其最终审计通过后开始。

原始3908、原生3686、三盘历史1433、完整258目标及88联赛日折。仅目标北京日前同联赛历史训练，旧季/当季权重0.25/1。原39维趋势与欧赔位置追加让球值、大小球线及两个十进制水位对数比，共43维。四项全部从1433原盘口独立重算，水位比只代表非走盘投注权重。264折原39维均值、方差、监督、辅助和训练ID与第130轮核对；投影和核重新拟合。投影正则0.3、rank2/2/4，仿射截距/斜率正则0.1/0.3；核质量0.10、先验质量0.05。Newton梯度<=1e-10，独立BFGS重新拟合774组系数，输出截距在拟合后作0.6*tanh。

| 固定新方案 | 命中/258 | NLL | Brier | ECE10 |
|---|---:|---:|---:|---:|
| latent_secondary_priced_outcome_offset | 134 | 0.984580 | 0.586101 | 0.048348 |
| latent_secondary_priced_outcome_offset_market25 | 138 | 0.962274 | 0.570755 | 0.108464 |
| latent_secondary_priced_outcome_offset_round94_25 | 145 | 0.961927 | 0.570488 | 0.044876 |
| latent_secondary_residual_outcome_offset | 134 | 0.990043 | 0.590076 | 0.082669 |
| latent_secondary_residual_outcome_offset_market25 | 141 | 0.962908 | 0.571302 | 0.117901 |
| latent_secondary_residual_outcome_offset_round94_25 | 143 | 0.963255 | 0.571594 | 0.049040 |
| latent_secondary_residual_joint_offset | 134 | 0.979921 | 0.583268 | 0.045972 |
| latent_secondary_residual_joint_offset_market25 | 140 | 0.962547 | 0.570908 | 0.095428 |
| latent_secondary_residual_joint_offset_round94_25 | 146 | 0.962686 | 0.571062 | 0.052480 |

按固定报告顺序最高新方案latent_secondary_residual_joint_offset_round94_25为146/258（56.5891%）；相对第94轮新增4、丢失11，净-7。混淆矩阵[[94, 1, 23], [37, 6, 20], [30, 1, 46]]，平局命中6、误报2。
31北京日10000次bootstrap准确率95%描述区间49.4505%至63.6086%，相对第94轮差值-5.2863至+0.0000个百分点。

| 规格 | 局部有效样本最小/中位 | 斜率范数最大/中位 | 训练偏移最大 | 截断改变Top1 |
|---|---:|---:|---:|---:|
| latent_secondary_priced_outcome_offset | 17.4828/41.8239 | 0.393875/0.199740 | 0.884943 | 4 |
| latent_secondary_residual_outcome_offset | 17.1518/42.2305 | 0.424960/0.242755 | 0.791548 | 7 |
| latent_secondary_residual_joint_offset | 24.2796/65.8861 | 0.409794/0.269857 | 0.665276 | 2 |

完整258三盘、264目标结果删除/扰动及88同日/未来污染不变通过；264独立43维Cholesky投影、774标量核根与BFGS、1936差分坐标、84项概率和风险复读通过。
独立投影差1.565e-14、系数差2.799e-10、BFGS梯度9.998e-12、概率差7.040e-11。

| 固定新方案 | 父命中 | 新命中 | 新增/丢失 | NLL差 | 整日95%差值区间 |
|---|---:|---:|---:|---:|---:|
| latent_secondary_priced_outcome_offset | 136 | 134 | 3/5 | +0.006593 | -2.8342至+1.0067 |
| latent_secondary_priced_outcome_offset_market25 | 139 | 138 | 0/1 | +0.001408 | -1.2295至+0.0000 |
| latent_secondary_priced_outcome_offset_round94_25 | 145 | 145 | 0/0 | +0.001132 | +0.0000至+0.0000 |
| latent_secondary_residual_outcome_offset | 136 | 134 | 4/6 | +0.008545 | -3.3475至+1.4653 |
| latent_secondary_residual_outcome_offset_market25 | 142 | 141 | 0/1 | +0.001762 | -1.4337至+0.0000 |
| latent_secondary_residual_outcome_offset_round94_25 | 146 | 143 | 1/4 | +0.001647 | -2.5158至+0.0000 |
| latent_secondary_residual_joint_offset | 141 | 134 | 0/7 | +0.005218 | -4.7023至-0.9494 |
| latent_secondary_residual_joint_offset_market25 | 140 | 140 | 0/0 | +0.001140 | +0.0000至+0.0000 |
| latent_secondary_residual_joint_offset_round94_25 | 147 | 146 | 1/2 | +0.001042 | -2.1053至+1.2001 |

本轮最高146/258，既有对照最高153/258；超过65%需至少168命中，仍差15场。目标仍未完成。
反复查看的历史队列不是独立留出；补抓盘口不是线上赛前冻结证据。区间未校正多轮搜索；不筛样、不拼接事后联赛赢家、不自动激活生产。
[完整独立比较](file:///Users/bytedance/trae_projects/change_direction_round131_secondary_comparison_2026-11-01.md)。[研究总记录](file:///Users/bytedance/trae_projects/change_direction_research_2026-10-31.md)。
