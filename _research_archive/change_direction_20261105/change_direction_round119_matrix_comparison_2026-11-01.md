# 第119轮配对投影独立复读

全部3686行以独立4×16稀疏矩阵重算，与存档4维坐标误差小于1e-12；矩阵秩4，主客交换仅反转前两项，后两项不变。全部非过程字段及依赖原样继承118。
这是固定线性约束，不新增信息。以下全部258场逐规格对照，不拼接联赛赢家。

| 本轮固定规格 | 命中/258 | 较116新增/丢失 | 较118新增/丢失 |
|---|---:|---:|---:|
| paired_fixture_native | 131 | 19/10 | 19/11 |
| paired_fixture_native_market25 | 140 | 4/2 | 1/2 |
| paired_fixture_native_round94_25 | 147 | 5/3 | 9/5 |
| paired_fixture_offset | 139 | 14/13 | 15/9 |
| paired_fixture_offset_market25 | 141 | 1/1 | 1/2 |
| paired_fixture_offset_round94_25 | 144 | 3/3 | 2/1 |
| paired_fixture_joint_offset | 131 | 2/1 | 2/1 |
| paired_fixture_joint_offset_market25 | 141 | 0/1 | 0/1 |
| paired_fixture_joint_offset_round94_25 | 148 | 0/1 | 2/1 |

31个北京日、10000次整日重采样差值区间见JSON；所有区间均为未经历史选择偏差校正的描述统计，不是未来成功概率。
本诊断不训练、不择优、不自动激活，不证明65%目标已完成。
