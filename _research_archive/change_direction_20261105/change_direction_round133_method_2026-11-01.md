# 第133轮：三个历史邻域的固定概率平均

双重核验已完成：主流水线PASS、独立比较PASS_DIAGNOSTIC_ONLY。来源散列和Top1数值界以最终审计为准。预注册先于第132轮真实训练，真实执行须在第132轮最终验收后。

原始3908、原生3686、真实三盘历史1433、完整258目标、88联赛日折。目标北京日前同联赛历史，旧季/当季权重0.25/1。71维输入、投影正则0.3、rank2/2/4不变。分别求核质量0.05/0.10/0.20的带宽，各自以先验质量0.05重新拟合局部仿射似然。截距/斜率正则0.1/0.3；每尺度目标截距经0.6*tanh与目标欧赔softmax后，逐类平均三份概率。仅发布九项平均输出；单尺度仅作诊断，不择优。
Scott值继承第132轮实际代码语义：初始化求根区间上界；最终下限为1e-8。0.10尺度逐行恢复父轮的概率、局部核和仿射诊断。投影与两个缩放及训练/监督/辅助ID逐折保持。

| 固定新方案 | 命中/258 | NLL | Brier | ECE10 |
|---|---:|---:|---:|---:|
| latent_multiscale_priced_outcome_offset | 137 | 0.977434 | 0.580907 | 0.044651 |
| latent_multiscale_priced_outcome_offset_market25 | 141 | 0.959022 | 0.568578 | 0.054687 |
| latent_multiscale_priced_outcome_offset_round94_25 | 144 | 0.958792 | 0.568411 | 0.037431 |
| latent_multiscale_residual_outcome_offset | 133 | 0.986188 | 0.587297 | 0.064733 |
| latent_multiscale_residual_outcome_offset_market25 | 140 | 0.960626 | 0.569880 | 0.059519 |
| latent_multiscale_residual_outcome_offset_round94_25 | 145 | 0.961234 | 0.570340 | 0.051931 |
| latent_multiscale_residual_joint_offset | 134 | 0.978126 | 0.582358 | 0.026685 |
| latent_multiscale_residual_joint_offset_market25 | 139 | 0.961358 | 0.570258 | 0.064224 |
| latent_multiscale_residual_joint_offset_round94_25 | 145 | 0.961659 | 0.570532 | 0.056275 |

按固定报告顺序最高新增latent_multiscale_residual_outcome_offset_round94_25为145/258（56.2016%）；相对第94轮新增2、丢失10、净-8。混淆矩阵[[96, 1, 21], [37, 5, 21], [31, 2, 44]]，平局命中5、误报3。
31北京日10000次bootstrap准确率95%描述区间49.5237%至62.3967%；相对第94轮差值-5.2817至-0.9091个百分点。

| 规格 | 核质量 | 局部有效样本最小/中位 | 最大斜率范数 | 最大训练偏移 | 截断改变Top1 |
|---|---:|---:|---:|---:|---:|
| latent_multiscale_priced_outcome_offset | 0.05 | 6.4872/23.0385 | 0.495188 | 0.896255 | 6 |
| latent_multiscale_priced_outcome_offset | 0.1 | 16.0540/41.3083 | 0.521377 | 0.937721 | 5 |
| latent_multiscale_priced_outcome_offset | 0.2 | 36.0187/76.3384 | 0.508776 | 0.866315 | 9 |
| latent_multiscale_residual_outcome_offset | 0.05 | 7.5783/22.6857 | 0.471862 | 0.935278 | 5 |
| latent_multiscale_residual_outcome_offset | 0.1 | 18.3339/42.7925 | 0.437676 | 0.936914 | 8 |
| latent_multiscale_residual_outcome_offset | 0.2 | 37.8885/78.1266 | 0.448881 | 0.840866 | 7 |
| latent_multiscale_residual_joint_offset | 0.05 | 11.0159/39.6945 | 0.494247 | 0.829161 | 4 |
| latent_multiscale_residual_joint_offset | 0.1 | 26.5931/66.6055 | 0.457541 | 0.784998 | 6 |
| latent_multiscale_residual_joint_offset | 0.2 | 57.2795/107.0570 | 0.445024 | 0.662746 | 3 |

3686原生历史、7372独立QR拟合、235904历史坐标与嵌套依赖复算通过；真实三盘完整性、1433盘口四位置原叶重建、严格同日排除保持。264目标删除/扰动、88同日/未来污染，264独立71维Cholesky、2322核根和BFGS、5808差分坐标及102项概率复读通过。
独立投影差3.376e-14、系数差2.266e-10、概率差7.645e-11。

| 固定新方案 | 父命中 | 新命中 | 新增/丢失 | NLL差 | 整日95%差值区间 |
|---|---:|---:|---:|---:|---:|
| latent_multiscale_priced_outcome_offset | 135 | 137 | 2/0 | -0.001851 | +0.0000至+1.7545 |
| latent_multiscale_priced_outcome_offset_market25 | 141 | 141 | 0/0 | +0.000064 | +0.0000至+0.0000 |
| latent_multiscale_priced_outcome_offset_round94_25 | 145 | 144 | 0/1 | +0.000053 | -1.2295至+0.0000 |
| latent_multiscale_residual_outcome_offset | 132 | 133 | 4/3 | -0.002760 | -2.1741至+2.9046 |
| latent_multiscale_residual_outcome_offset_market25 | 140 | 140 | 0/0 | -0.000166 | +0.0000至+0.0000 |
| latent_multiscale_residual_outcome_offset_round94_25 | 145 | 145 | 0/0 | -0.000196 | +0.0000至+0.0000 |
| latent_multiscale_residual_joint_offset | 133 | 134 | 1/0 | -0.001466 | +0.0000至+1.2766 |
| latent_multiscale_residual_joint_offset_market25 | 139 | 139 | 1/1 | -0.000072 | -1.1236至+1.0831 |
| latent_multiscale_residual_joint_offset_round94_25 | 145 | 145 | 0/0 | -0.000124 | +0.0000至+0.0000 |

本轮最高145/258，既有对照最高153/258，超过65%需168命中，仍差15场。目标未完成。
历史队列已反复查看，不是独立留出；补抓盘口不是线上赛前冻结证据。区间未校正多轮搜索；不筛样、不拼接事后联赛赢家、不激活生产。
[独立比较](file:///Users/bytedance/trae_projects/change_direction_round133_multiscale_comparison_2026-11-01.md)。[研究记录](file:///Users/bytedance/trae_projects/change_direction_research_2026-10-31.md)。
