# 跨季衰减滚动状态增量

基线为固定联赛组合142/257；257场保留。此前同季5＋5窗口可用仅27场，英超、法甲、德甲为0；本轮用球队ID匹配同联赛此前最多10场，旧赛季权重0.25、180天时间衰减、窗口支持度收缩。不跨联赛借用升级队数据，不把缺失窗口解释为状态稳定。[输入及逐条权重](input_rows.json)

| 联赛 | 双方滚动趋势可用 | 基础命中 | 概率/命中均合格候选 |
|---|---|---|---|
| bundesliga | 25/36 | 21 | rolling_trend_r1, rolling_joint_r1, rolling_trend_r4, finishing_r1, rolling_joint_r4, finishing_r4 |
| ligue_1 | 34/43 | 25 | finishing_r1, finishing_r4, rolling_trend_r4 |
| premier_league | 40/50 | 23 | rolling_trend_r1, rolling_joint_r1, rolling_trend_r4, rolling_joint_r4, finishing_r1, finishing_r4 |
| serie_a | 54/59 | 34 | finishing_r1, finishing_r4 |
| la_liga | 54/69 | 39 | 无 |

旧赛季队员、教练和战术迁移仍是信息不确定性，衰减权重仅为研究假设。滚动进攻/防守变化、低比分趋势、进失球超额与净xG背离分组消融，各组L2=1/4，共6个候选；严格同联赛前日训练、原两场平局保护、目标市场最大概率≤65%、赛前盘口要求均继承上一轮。

| 候选 | 命中/257 | NLL | Brier | 平局命中/误报 |
|---|---|---|---|
| base | 142 | 0.951591 | 0.564755 | 5/3 |
| rolling_trend_r1 | 141 | 0.949318 | 0.563509 | 5/3 |
| rolling_trend_r4 | 142 | 0.950681 | 0.564241 | 6/3 |
| finishing_r1 | 142 | 0.952709 | 0.565792 | 5/3 |
| finishing_r4 | 143 | 0.951804 | 0.564983 | 6/3 |
| rolling_joint_r1 | 142 | 0.950312 | 0.564181 | 5/3 |
| rolling_joint_r4 | 142 | 0.951059 | 0.564504 | 6/3 |
| prequential | 141 | 0.953194 | 0.565886 | 5/3 |

88日期折独立BFGS复拟合通过，真实拟合624个头，训练依赖23328条，最大误差1.15e-08；同日/未来目标标签污染、NumPy指标复算、源散列均通过。[核验](verification.json)[完整逐联赛统计](summary.json)

结果为已观察历史队列研究，不是新的赛前冻结验收，不自动激活生产。
