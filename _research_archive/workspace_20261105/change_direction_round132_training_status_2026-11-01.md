# 第132轮训练阶段观察，尚非最终验收

当前主流水线处于full_verification；独立比较与最终审计尚未产生。
下列数据来自训练产物的summary.json及predictions.json，仅报告训练阶段结果。
目标仍为完整258场至少168命中；已核验最佳153/258（59.3023%），差15场。
本轮暂算新增最高145/258（56.2016%），不能宣称提升或达标。

训练产物包含258个唯一目标及93项固定比较，未改变分母。
主胜、平局、客胜真实分布为118/63/77。
已核验第94轮对照命中分布101/8/44，平局误报3。
本轮新增最高的三个25%模型＋75%第94轮方案命中分布分别为94/5/46、
96/5/44及94/6/45，平局误报分别3/3/2。
因此本轮尚未弥补主胜及平局命中缺口。

| 固定新增方案 | 命中/258 | NLL | Brier |
|---|---:|---:|---:|
| latent_conversion_priced_outcome_offset | 135 | 0.979285 | 0.582042 |
| latent_conversion_priced_outcome_offset_market25 | 141 | 0.958959 | 0.568534 |
| latent_conversion_priced_outcome_offset_round94_25 | 145 | 0.958739 | 0.568366 |
| latent_conversion_residual_outcome_offset | 132 | 0.988948 | 0.589070 |
| latent_conversion_residual_outcome_offset_market25 | 140 | 0.960792 | 0.569988 |
| latent_conversion_residual_outcome_offset_round94_25 | 145 | 0.961430 | 0.570479 |
| latent_conversion_residual_joint_offset | 133 | 0.979592 | 0.583356 |
| latent_conversion_residual_joint_offset_market25 | 139 | 0.961430 | 0.570315 |
| latent_conversion_residual_joint_offset_round94_25 | 145 | 0.961783 | 0.570617 |
| round94_best（既有对照） | 153 | 0.963128 | 0.571365 |
| market（既有对照） | 139 | 0.960107 | 0.569127 |

部分方案NLL或Brier降低，同时Top1命中下降；概率质量改善不能替代命中率目标。
ECE、整日风险区间、逐日污染、独立BFGS及最终来源检查以随后正式验收产物为准。
第133轮固定三尺度平均已提前冻结、实现并通过合成验收；真实训练须等第132轮完整审计通过。
历史队列已多轮查看，不能将描述成绩作为独立留出或线上冻结证据。
不筛样、不拼接事后联赛赢家、不自动激活生产。
