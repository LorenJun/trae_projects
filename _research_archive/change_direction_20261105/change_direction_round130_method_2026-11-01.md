# 第130轮：局部趋势位置的仿射盘口偏移

## 已核验状态

双重核验已完成：当前主流水线最终PASS，独立比较PASS_DIAGNOSTIC_ONLY。最终来源、指标、配对和Top1数值误差界以同轮最终审计回执为准。
本轮训练前登记先于第129轮真实结果；第129轮双重通过和最终审计后才开始真实预检。

## 固定模型和时间隔离

原始3908、原生3686、三盘历史1433、完整258目标及88联赛日折。仅目标北京日前同联赛历史训练，旧季/当季权重0.25/1。39维输入、缩放、投影、核、监督和历史依赖继承第129轮，264个完整父记录逐项一致。
仅局部估计器由常数改为仿射：u=[1,delta/sqrt(1+sum(delta²))]。三个规格rank=2/2/4，系数维数6/6/10，每输入坐标的三类系数之和为零。加权历史逐场盘口NLL加截距正则0.1和斜率正则0.3。核质量0.10、先验质量0.05保持，无类别重加权或邻居删选。
零初值Newton最多100步、终点梯度<=1e-10，Armijo1e-4、最多60次减半。输出只取目标截距，softmax(log目标盘口+0.6*tanh(截距/0.6))；截断在拟合后应用。
[训练前冻结](computer:///Users/bytedance/trae_projects/change_direction_round130_preregistration_2026-11-01.md)。

## 概率与Top1

| 固定新方案 | 命中/258 | NLL | Brier | ECE10 |
|---|---:|---:|---:|---:|
| latent_affine_priced_outcome_offset | 136 | 0.977987 | 0.581037 | 0.051675 |
| latent_affine_priced_outcome_offset_market25 | 139 | 0.960866 | 0.569679 | 0.096094 |
| latent_affine_priced_outcome_offset_round94_25 | 145 | 0.960795 | 0.569529 | 0.051586 |
| latent_affine_residual_outcome_offset | 136 | 0.981497 | 0.583870 | 0.059594 |
| latent_affine_residual_outcome_offset_market25 | 142 | 0.961146 | 0.570006 | 0.065979 |
| latent_affine_residual_outcome_offset_round94_25 | 146 | 0.961609 | 0.570364 | 0.056321 |
| latent_affine_residual_joint_offset | 141 | 0.974703 | 0.578939 | 0.032697 |
| latent_affine_residual_joint_offset_market25 | 140 | 0.961408 | 0.569980 | 0.098780 |
| latent_affine_residual_joint_offset_round94_25 | 147 | 0.961645 | 0.570165 | 0.058195 |

按固定报告顺序，最高新方案latent_affine_residual_joint_offset_round94_25为147/258（56.9767%）。相对第94轮新增5、丢失11，净-6。主/平/客混淆矩阵[[96, 1, 21], [38, 5, 20], [30, 1, 46]]，平局命中5、误报2。
31北京日、10000次整日bootstrap准确率95%描述区间49.5760%至63.7452%，相对第94轮差值-4.9329至+0.3922个百分点。

## 局部拟合风险

| 规格 | 局部有效样本最小/中位 | 斜率范数最大/中位 | 训练偏移最大 | 截断改变Top1 |
|---|---:|---:|---:|---:|
| latent_affine_priced_outcome_offset | 16.3035/40.3404 | 0.344667/0.198949 | 0.837812 | 7 |
| latent_affine_residual_outcome_offset | 17.3153/43.6084 | 0.432553/0.237368 | 0.795372 | 7 |
| latent_affine_residual_joint_offset | 27.8581/66.8709 | 0.439339/0.264693 | 0.698776 | 3 |

## 完整复算与固定配对

264个39维Cholesky投影、774个核根和774次独立全系数BFGS通过，1936个梯度/Hessian差分坐标通过。父轮774次常数拟合与774次新增仿射拟合分开计数。264目标结果删除/扰动和88同日/未来污染不变，258三盘及全部75项概率、风险和报告复读通过。
独立系数差2.308e-10、Newton终点梯度9.805e-11、BFGS终点梯度9.793e-12、概率差7.201e-11。

| 固定新方案 | 父命中 | 新命中 | 新增/丢失 | NLL差 | 整日95%差值区间 |
|---|---:|---:|---:|---:|---:|
| latent_affine_priced_outcome_offset | 138 | 136 | 0/2 | +0.001464 | -1.7442至+0.0000 |
| latent_affine_priced_outcome_offset_market25 | 139 | 139 | 0/0 | +0.000121 | +0.0000至+0.0000 |
| latent_affine_priced_outcome_offset_round94_25 | 145 | 145 | 0/0 | +0.000120 | +0.0000至+0.0000 |
| latent_affine_residual_outcome_offset | 136 | 136 | 1/1 | +0.001507 | -1.0909至+1.0753 |
| latent_affine_residual_outcome_offset_market25 | 142 | 142 | 0/0 | +0.000057 | +0.0000至+0.0000 |
| latent_affine_residual_outcome_offset_round94_25 | 146 | 146 | 1/1 | +0.000086 | -1.0417至+1.1070 |
| latent_affine_residual_joint_offset | 143 | 141 | 0/2 | +0.000480 | -2.1008至+0.0000 |
| latent_affine_residual_joint_offset_market25 | 140 | 140 | 0/0 | -0.000012 | +0.0000至+0.0000 |
| latent_affine_residual_joint_offset_round94_25 | 147 | 147 | 0/0 | -0.000031 | +0.0000至+0.0000 |

[独立完整比较](computer:///Users/bytedance/trae_projects/change_direction_round130_affine_comparison_2026-11-01.md)保留全部新增/丢失ID。
本轮最高147/258，既有对照最高153/258，超过65%需至少168命中，仍差15场。目标仍未完成。
历史队列已反复查看，补抓盘口不是线上赛前冻结证据；描述区间未校正多轮搜索。概率质量与Top1分别报告，不筛样、不拼接事后联赛赢家、不自动激活生产。
[研究总记录](computer:///Users/bytedance/trae_projects/change_direction_research_2026-10-31.md)。
