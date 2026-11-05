# 第132轮：条件转化与残差波动的联赛趋势投影

双重核验已完成：主流水线PASS、独立比较PASS_DIAGNOSTIC_ONLY。来源散列和Top1数值界以最终审计为准。预注册先于第131轮真实预测产物，真实执行在其最终验收后。

原始3908、原生3686、真实三盘历史1433、完整258目标、88联赛日折。目标北京日前同联赛历史，旧季/当季权重0.25/1。原43维保持，追加历史cp[18:32]、cp[50:64]共28项，形成71维。每队新增八个条件关联系数、两个条件水平、两个未解释变化、两个残差标准差，以主客差和均值表示。原36维趋势逐行等于cp[:18]+cp[32:50]。第122轮64维直接分类失败证据保留，关联不解释为因果。
原43维缩放、监督、辅助和ID与第131轮一致，投影与核重新拟合。投影正则0.3、rank2/2/4；核质量0.10、先验质量0.05，仿射截距/斜率正则0.1/0.3。零初值Newton梯度<=1e-10，774全系数独立BFGS复拟合；目标截距拟合后作0.6*tanh。

| 固定新方案 | 命中/258 | NLL | Brier | ECE10 |
|---|---:|---:|---:|---:|
| latent_conversion_priced_outcome_offset | 135 | 0.979285 | 0.582042 | 0.054132 |
| latent_conversion_priced_outcome_offset_market25 | 141 | 0.958959 | 0.568534 | 0.057553 |
| latent_conversion_priced_outcome_offset_round94_25 | 145 | 0.958739 | 0.568366 | 0.044197 |
| latent_conversion_residual_outcome_offset | 132 | 0.988948 | 0.589070 | 0.069638 |
| latent_conversion_residual_outcome_offset_market25 | 140 | 0.960792 | 0.569988 | 0.050133 |
| latent_conversion_residual_outcome_offset_round94_25 | 145 | 0.961430 | 0.570479 | 0.058892 |
| latent_conversion_residual_joint_offset | 133 | 0.979592 | 0.583356 | 0.041797 |
| latent_conversion_residual_joint_offset_market25 | 139 | 0.961430 | 0.570315 | 0.061034 |
| latent_conversion_residual_joint_offset_round94_25 | 145 | 0.961783 | 0.570617 | 0.056975 |

按固定报告顺序最高新增latent_conversion_priced_outcome_offset_round94_25为145/258（56.2016%）；相对第94轮新增3、丢失11、净-8。混淆矩阵[[94, 1, 23], [36, 5, 22], [29, 2, 46]]，平局命中5、误报3。
31北京日10000次bootstrap准确率95%描述区间49.6350%至62.7196%；相对第94轮差值-5.5556至+0.0000个百分点。

| 规格 | 局部有效样本最小/中位 | 最大斜率范数 | 最大训练偏移 | 截断改变Top1 |
|---|---:|---:|---:|---:|
| latent_conversion_priced_outcome_offset | 16.0540/41.3083 | 0.521377 | 0.937721 | 5 |
| latent_conversion_residual_outcome_offset | 18.3339/42.7925 | 0.437676 | 0.936914 | 8 |
| latent_conversion_residual_joint_offset | 26.5931/66.6055 | 0.457541 | 0.784998 | 6 |

3686原生历史、7372独立QR拟合、235904历史坐标与嵌套依赖复算通过；真实三盘完整性、1433盘口四位置原叶重建、严格同日排除保持。264目标删除/扰动、88同日/未来污染，264独立71维Cholesky、774核根和BFGS、1936差分坐标及93项概率复读通过。
独立投影差3.376e-14、系数差2.117e-10、BFGS梯度9.958e-12、概率差5.772e-11。

| 固定新方案 | 父命中 | 新命中 | 新增/丢失 | NLL差 | 整日95%差值区间 |
|---|---:|---:|---:|---:|---:|
| latent_conversion_priced_outcome_offset | 134 | 135 | 10/9 | -0.005295 | -3.3558至+3.9371 |
| latent_conversion_priced_outcome_offset_market25 | 138 | 141 | 4/1 | -0.003315 | -0.4274至+3.0172 |
| latent_conversion_priced_outcome_offset_round94_25 | 145 | 145 | 3/3 | -0.003188 | -2.2365至+2.0325 |
| latent_conversion_residual_outcome_offset | 134 | 132 | 13/15 | -0.001095 | -4.2945至+3.5533 |
| latent_conversion_residual_outcome_offset_market25 | 141 | 140 | 1/2 | -0.002116 | -1.6951至+0.8876 |
| latent_conversion_residual_outcome_offset_round94_25 | 143 | 145 | 5/3 | -0.001826 | -1.5094至+3.3196 |
| latent_conversion_residual_joint_offset | 134 | 133 | 6/7 | -0.000329 | -4.3166至+3.1250 |
| latent_conversion_residual_joint_offset_market25 | 140 | 139 | 1/2 | -0.001118 | -1.6951至+0.8811 |
| latent_conversion_residual_joint_offset_round94_25 | 146 | 145 | 2/3 | -0.000903 | -2.1148至+1.2988 |

本轮最高145/258，既有对照最高153/258，超过65%需168命中，仍差15场。目标未完成。
历史队列已反复查看，不是独立留出；补抓盘口不是线上赛前冻结证据。区间未校正多轮搜索；不筛样、不拼接事后联赛赢家、不激活生产。
[独立比较](file:///Users/bytedance/trae_projects/change_direction_round132_conversion_comparison_2026-11-01.md)。[研究记录](file:///Users/bytedance/trae_projects/change_direction_research_2026-10-31.md)。
