# 第128轮：同核中的逐场赔率凸似然校正

## 已核验状态

双重核验已完成：当前主流水线最终PASS，独立比较PASS_DIAGNOSTIC_ONLY。方法记录在最终来源、指标、配对及Top1误差界审计前生成，最终审计状态以同轮回执为准。

首次Newton因近极小值损失相减而停滞，随后首次独立BFGS因终点梯度超阈值阻断。失败证据均保留。分别以稳定目标差表达式修复线搜索，未放松目标、梯度、迭代、先验、核或输出门槛；当前证据来自修复后从头重跑。见[Newton修复](file:///Users/bytedance/trae_projects/change_direction_round128_newton_repair_2026-11-01.md)和[BFGS修复](file:///Users/bytedance/trae_projects/change_direction_round128_bfgs_repair_2026-11-01.md)。

完整258目标、88联赛日折；原始3908、原生3686、三盘历史1433。264投影重拟合、774局部优化、528差分坐标、264次目标结果删除/扰动、88次同日及未来污染不变通过，258真实三盘原文和全部57项概率、整日风险及报告复读通过。没有筛样、事后联赛赢家拼接或生产激活。

## 固定模型及隔离

仅使用目标北京日前同联赛历史训练，旧季/当季权重0.25/1。训练标签、真实盘口、过程辅助按同比赛ID、日期、联赛绑定。目标标签、比分、xG及过程辅助不参与拟合；训练缩放、监督、投影和核均排除目标及同日结果。
36维趋势、投影与核完全继承第127轮，264个父记录逐项一致。
三个规格采用one-hot、one-hot减盘口、one-hot减盘口加六维过程辅助乘0.5，rank固定2、2、4，投影正则0.3。核质量0.10、先验质量0.05、带宽下限1e-8、64次扩张、80次二分、求根残差1e-10保持。
局部历史逐场盘口凸似然加0.05*sum(theta²)，theta=(a,b,-a-b)。零初值二维Newton最多100步，终点梯度<=1e-10，Armijo1e-4、最多60次减半。输出为softmax(log目标盘口+0.6*tanh(theta/0.6))；输出截断在拟合后应用。独立逐行似然和BFGS要求终点梯度<1e-8、参数差<2e-8、目标差<1e-12，状态码不能替代终点核验。

[训练前冻结](file:///Users/bytedance/trae_projects/change_direction_round128_preregistration_2026-11-01.md)。各规格纯输出、25%模型+75%盘口、25%模型+75%第94轮共九项新增，全部固定父轮对照和基准保留，总计57项。

## 概率、命中与风险

| 新方案 | 命中/258 | NLL | Brier | ECE10 |
|---|---:|---:|---:|---:|
| latent_tilt_priced_outcome_offset | 136 | 0.974258 | 0.578127 | 0.032251 |
| latent_tilt_priced_outcome_offset_market25 | 140 | 0.960087 | 0.569101 | 0.085669 |
| latent_tilt_priced_outcome_offset_round94_25 | 146 | 0.960164 | 0.569082 | 0.056993 |
| latent_tilt_residual_outcome_offset | 136 | 0.980851 | 0.583465 | 0.050029 |
| latent_tilt_residual_outcome_offset_market25 | 142 | 0.961452 | 0.570203 | 0.062115 |
| latent_tilt_residual_outcome_offset_round94_25 | 145 | 0.961804 | 0.570437 | 0.051868 |
| latent_tilt_residual_joint_offset | 144 | 0.973473 | 0.578086 | 0.060737 |
| latent_tilt_residual_joint_offset_market25 | 140 | 0.961263 | 0.569916 | 0.078847 |
| latent_tilt_residual_joint_offset_round94_25 | 146 | 0.961493 | 0.570073 | 0.061883 |

固定报告顺序的最高新增方案为latent_tilt_priced_outcome_offset_round94_25：146/258（56.5891%），相对第94轮新增6、丢失13，净-7。实际主/平/客混淆矩阵[[93, 0, 25], [37, 5, 21], [28, 1, 48]]，平局命中5、误报1。
31北京日、10000次整日bootstrap准确率95%描述区间49.0196%至64.0138%，相对第94轮差值-5.9576至+0.7843个百分点。概率质量与Top1分别记录，不把区间上端或局部改善当作目标达成。

| 规格 | 局部有效样本最小/中位 | h>Scott | theta最大 | 超界目标/坐标 | 截断改变Top1 |
|---|---:|---:|---:|---:|---:|
| latent_tilt_priced_outcome_offset | 15.7566/40.9874 | 172 | 0.756483 | 3/3 | 4 |
| latent_tilt_residual_outcome_offset | 16.2625/44.0889 | 168 | 0.680288 | 4/4 | 7 |
| latent_tilt_residual_joint_offset | 27.9463/66.7063 | 258 | 0.611701 | 1/1 | 1 |

## 独立完整复算

264个Cholesky投影、774个标量核根、774次独立BFGS和528差分坐标通过。投影最大误差5.496e-14、参数差2.060e-10、Newton终点梯度9.972e-11、BFGS终点梯度9.939e-12、概率误差5.094e-11。

| 固定方案 | 父命中 | 新命中 | 新增/丢失 | NLL差 | 整日95%差值区间 |
|---|---:|---:|---:|---:|---:|
| latent_tilt_priced_outcome_offset | 133 | 136 | 4/1 | -0.008596 | +0.0000至+2.3149 |
| latent_tilt_priced_outcome_offset_market25 | 142 | 140 | 0/2 | -0.000578 | -1.8988至+0.0000 |
| latent_tilt_priced_outcome_offset_round94_25 | 145 | 146 | 2/1 | -0.000840 | -0.8621至+1.7986 |
| latent_tilt_residual_outcome_offset | 134 | 136 | 3/1 | -0.009894 | -0.8547至+2.7238 |
| latent_tilt_residual_outcome_offset_market25 | 142 | 142 | 0/0 | -0.000899 | +0.0000至+0.0000 |
| latent_tilt_residual_outcome_offset_round94_25 | 146 | 145 | 1/2 | -0.001117 | -1.2397至+0.0000 |
| latent_tilt_residual_joint_offset | 138 | 144 | 6/0 | -0.006357 | +0.8264至+4.0000 |
| latent_tilt_residual_joint_offset_market25 | 140 | 140 | 0/0 | -0.000580 | +0.0000至+0.0000 |
| latent_tilt_residual_joint_offset_round94_25 | 147 | 146 | 0/1 | -0.000850 | -1.1905至+0.0000 |

[完整独立比较](file:///Users/bytedance/trae_projects/change_direction_round128_tilt_comparison_2026-11-01.md)保存全部新增及丢失ID、九项固定比较、局部风险和优化终点。

历史队列已反复查看，补抓盘口不是独立留出或线上赛前冻结证据；整日bootstrap为描述性区间，多轮搜索偏差未校正。本轮新增最高146/258；本轮与既有基准中的最高153/258（59.3023%），超过65%至少需168命中，仍差15场。目标仍未完成。不自动激活生产。

[研究总记录](file:///Users/bytedance/trae_projects/change_direction_research_2026-10-31.md)。
