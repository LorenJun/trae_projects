# 第129轮：盘口位置条件化趋势相似空间

## 已核验状态

双重核验已完成：当前主流水线最终PASS，独立比较PASS_DIAGNOSTIC_ONLY。方法记录在最终来源、指标、配对及Top1误差界审计前生成，最终审计状态以同轮回执为准。

第128轮主流程、独立比较和最终来源审计通过后，本轮才开始真实数据预检和训练。本轮训练前登记先于真实训练，未依据目标结果变更规格。

完整258目标、88联赛日折；原始3908、原生3686、三盘历史1433。264投影重拟合、774局部优化、528差分坐标、264次目标结果删除/扰动、88次同日及未来污染不变通过，258真实三盘原文和全部66项概率、整日风险及报告复读通过。没有筛样、事后联赛赢家拼接或生产激活。

## 固定模型及隔离

仅使用目标北京日前同联赛历史训练，旧季/当季权重0.25/1。训练标签、真实盘口、过程辅助按同比赛ID、日期、联赛绑定。目标标签、比分、xG及过程辅助不参与拟合；训练缩放、监督、投影和核均排除目标及同日结果。
保留第128轮36维趋势及依赖，追加主客对数比、平局相对主客几何均值对数比、盘口熵，得到39维；三项盘口位置由同ID原盘口逐项标量复算。仅历史训练行用于39维缩放，投影和核几何允许随新增输入变化。
三个规格采用one-hot、one-hot减盘口、one-hot减盘口加六维过程辅助乘0.5，rank固定2、2、4，投影正则0.3。核质量0.10、先验质量0.05、带宽下限1e-8、64次扩张、80次二分、求根残差1e-10保持。
局部历史逐场盘口凸似然加0.05*sum(theta²)，theta=(a,b,-a-b)。零初值二维Newton最多100步，终点梯度<=1e-10，Armijo1e-4、最多60次减半。输出为softmax(log目标盘口+0.6*tanh(theta/0.6))；输出截断在拟合后应用。独立逐行似然和BFGS要求终点梯度<1e-8、参数差<2e-8、目标差<1e-12，状态码不能替代终点核验。

[训练前冻结](file:///Users/bytedance/trae_projects/change_direction_round129_preregistration_2026-11-01.md)。各规格纯输出、25%模型+75%盘口、25%模型+75%第94轮共九项新增，全部固定父轮对照和基准保留，总计66项。

## 概率、命中与风险

| 新方案 | 命中/258 | NLL | Brier | ECE10 |
|---|---:|---:|---:|---:|
| latent_context_priced_outcome_offset | 138 | 0.976523 | 0.580059 | 0.028955 |
| latent_context_priced_outcome_offset_market25 | 139 | 0.960745 | 0.569617 | 0.096285 |
| latent_context_priced_outcome_offset_round94_25 | 145 | 0.960676 | 0.569483 | 0.047753 |
| latent_context_residual_outcome_offset | 136 | 0.979990 | 0.582807 | 0.042894 |
| latent_context_residual_outcome_offset_market25 | 142 | 0.961089 | 0.569978 | 0.065962 |
| latent_context_residual_outcome_offset_round94_25 | 146 | 0.961522 | 0.570309 | 0.051657 |
| latent_context_residual_joint_offset | 143 | 0.974223 | 0.578607 | 0.051791 |
| latent_context_residual_joint_offset_market25 | 140 | 0.961420 | 0.570018 | 0.094966 |
| latent_context_residual_joint_offset_round94_25 | 147 | 0.961676 | 0.570217 | 0.054188 |

固定报告顺序的最高新增方案为latent_context_residual_joint_offset_round94_25：147/258（56.9767%），相对第94轮新增5、丢失11，净-6。实际主/平/客混淆矩阵[[96, 1, 21], [38, 5, 20], [30, 1, 46]]，平局命中5、误报2。
31北京日、10000次整日bootstrap准确率95%描述区间49.5760%至63.7452%，相对第94轮差值-4.9329至+0.3922个百分点。概率质量与Top1分别记录，不把区间上端或局部改善当作目标达成。

| 规格 | 局部有效样本最小/中位 | h>Scott | theta最大 | 超界目标/坐标 | 截断改变Top1 |
|---|---:|---:|---:|---:|---:|
| latent_context_priced_outcome_offset | 16.3035/40.3404 | 170 | 0.697057 | 2/2 | 3 |
| latent_context_residual_outcome_offset | 17.3153/43.6084 | 168 | 0.677501 | 6/6 | 5 |
| latent_context_residual_joint_offset | 27.8581/66.8709 | 258 | 0.579809 | 0/0 | 3 |

## 独立完整复算

264个Cholesky投影、774个标量核根、774次独立BFGS和528差分坐标通过。投影最大误差1.295e-14、参数差2.184e-10、Newton终点梯度9.884e-11、BFGS终点梯度9.834e-12、概率误差6.909e-11。

| 固定方案 | 父命中 | 新命中 | 新增/丢失 | NLL差 | 整日95%差值区间 |
|---|---:|---:|---:|---:|---:|
| latent_context_priced_outcome_offset | 136 | 138 | 5/3 | +0.002265 | -1.3216至+2.9851 |
| latent_context_priced_outcome_offset_market25 | 140 | 139 | 0/1 | +0.000658 | -1.2048至+0.0000 |
| latent_context_priced_outcome_offset_round94_25 | 146 | 145 | 0/1 | +0.000512 | -1.1905至+0.0000 |
| latent_context_residual_outcome_offset | 136 | 136 | 2/2 | -0.000861 | -1.5038至+1.5790 |
| latent_context_residual_outcome_offset_market25 | 142 | 142 | 0/0 | -0.000363 | +0.0000至+0.0000 |
| latent_context_residual_outcome_offset_round94_25 | 145 | 146 | 1/0 | -0.000282 | +0.0000至+1.1905 |
| latent_context_residual_joint_offset | 144 | 143 | 0/1 | +0.000750 | -1.2739至+0.0000 |
| latent_context_residual_joint_offset_market25 | 140 | 140 | 0/0 | +0.000157 | +0.0000至+0.0000 |
| latent_context_residual_joint_offset_round94_25 | 146 | 147 | 2/1 | +0.000182 | -1.0453至+2.2222 |

[完整独立比较](file:///Users/bytedance/trae_projects/change_direction_round129_context_comparison_2026-11-01.md)保存全部新增及丢失ID、九项固定比较、局部风险和优化终点。

历史队列已反复查看，补抓盘口不是独立留出或线上赛前冻结证据；整日bootstrap为描述性区间，多轮搜索偏差未校正。本轮新增最高147/258；本轮与既有基准中的最高153/258（59.3023%），超过65%至少需168命中，仍差15场。目标仍未完成。不自动激活生产。

[研究总记录](file:///Users/bytedance/trae_projects/change_direction_research_2026-10-31.md)。
