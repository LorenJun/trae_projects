# 第122轮压迫推进机会关联的独立比较

冻结产物完整235904项关联特征、132696项无转化对照坐标复读通过；7372次增广最小二乘独立重算，最大差异1.783e-15。
全历史3686行标签、比分、普通xG扰动已在预检通过，非点球xG独立过程字段保持真实。模型、258真实三盘、264重拟合及目标扰动、88未来扰动、概率和整日风险由完整流水线核验。
所有预先规定的匹配比较完整呈现；偏移与native不冒称相同信息量。

| 方案 | 对照 | 命中/258 | 对照命中 | 新增/丢失 | 净变化 | NLL差 |
|---|---|---:|---:|---:|---:|---:|
| pressure_conversion_native | conversion_trend_native | 128 | 137 | 13/22 | -9 | +0.037303 |
| pressure_conversion_native | round121_pressure_territory_native | 128 | 142 | 21/35 | -14 | +0.058494 |
| pressure_conversion_offset | round121_pressure_territory_offset | 141 | 139 | 12/10 | +2 | +0.009558 |
| pressure_conversion_native_market25 | conversion_trend_native_market25 | 138 | 143 | 4/9 | -5 | +0.002538 |
| pressure_conversion_native_market25 | round121_pressure_territory_native_market25 | 138 | 146 | 4/12 | -8 | +0.002465 |
| pressure_conversion_offset_market25 | round121_pressure_territory_offset_market25 | 142 | 143 | 3/4 | -1 | -0.000139 |
| pressure_conversion_native_round94_25 | conversion_trend_native_round94_25 | 146 | 148 | 4/6 | -2 | +0.002899 |
| pressure_conversion_native_round94_25 | round121_pressure_territory_native_round94_25 | 146 | 150 | 7/11 | -4 | +0.004117 |
| pressure_conversion_offset_round94_25 | round121_pressure_territory_offset_round94_25 | 144 | 145 | 3/4 | -1 | +0.000449 |

## 当前季完整机会误差诊断

404场原始中365场具备历史窗口，39场冷启动。以下均为赛前历史拟合后的机会创新误差，不消费胜平负，不替代Top1；107场不在三盘研究队列不表示没有真实盘口。

| 样本组 | 场次 | 固定预测 | 进攻机会MSE | 防守机会MSE |
|---|---:|---|---:|---:|
| all_native | 365 | shrunk_level | 0.101056 | 0.108719 |
| all_native | 365 | recent_goal_change | 0.108972 | 0.118758 |
| all_native | 365 | pressure_conditioned_level | 0.100375 | 0.110034 |
| three_market_target | 258 | shrunk_level | 0.097217 | 0.104838 |
| three_market_target | 258 | recent_goal_change | 0.104486 | 0.114045 |
| three_market_target | 258 | pressure_conditioned_level | 0.096115 | 0.106124 |
| outside_three_market_research_queue | 107 | shrunk_level | 0.110314 | 0.118078 |
| outside_three_market_research_queue | 107 | recent_goal_change | 0.119787 | 0.130120 |
| outside_three_market_research_queue | 107 | pressure_conditioned_level | 0.110646 | 0.119461 |

同场历史关联不是压迫的因果效果；近期过程变化存在噪声，不能据单轮误差挑参数。本队列已被多轮查看，差异仅为历史探索；65%以上至少168命中，未激活生产。

证据：同名JSON保存完整比较ID、预检机会误差、冻结来源散列及本文散列。
