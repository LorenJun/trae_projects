# 第147轮两级损失与错误分解

描述性赛后诊断，不用于选择模型或拼接目标赢家。三类NLL严格分解为平局二元损失与非平局条件主客损失；完整258场及五联赛分母。
第148轮已在本诊断前预注册；本诊断不修改其策略。

| 分组 | 方案 | 分母 | 命中 | 平局NLL | 条件主客NLL/全部场 | 条件方向错导致错判 | 方向对但选平 | 真平未选平 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| all | market | 258 | 139 | 0.537507 | 0.422600 | 56 | 0 | 63 |
| all | round94_best | 258 | 153 | 0.542212 | 0.420916 | 49 | 1 | 55 |
| all | market_draw147_compact_depth1 | 258 | 138 | 0.537507 | 0.421361 | 57 | 0 | 63 |
| all | market_draw147_compact_depth2 | 258 | 138 | 0.537507 | 0.415840 | 57 | 0 | 63 |
| all | market_draw147_expanded_depth1 | 258 | 141 | 0.537507 | 0.418268 | 54 | 0 | 63 |
| all | market_draw147_expanded_depth2 | 258 | 140 | 0.537507 | 0.415895 | 55 | 0 | 63 |
| bundesliga | market | 36 | 20 | 0.539669 | 0.490191 | 8 | 0 | 8 |
| bundesliga | round94_best | 36 | 21 | 0.549172 | 0.470990 | 7 | 0 | 8 |
| bundesliga | market_draw147_compact_depth1 | 36 | 20 | 0.539669 | 0.492217 | 8 | 0 | 8 |
| bundesliga | market_draw147_compact_depth2 | 36 | 20 | 0.539669 | 0.494317 | 8 | 0 | 8 |
| bundesliga | market_draw147_expanded_depth1 | 36 | 20 | 0.539669 | 0.497263 | 8 | 0 | 8 |
| bundesliga | market_draw147_expanded_depth2 | 36 | 21 | 0.539669 | 0.484318 | 7 | 0 | 8 |
| la_liga | market | 69 | 36 | 0.561871 | 0.374149 | 13 | 0 | 20 |
| la_liga | round94_best | 69 | 43 | 0.565135 | 0.385663 | 13 | 0 | 13 |
| la_liga | market_draw147_compact_depth1 | 69 | 37 | 0.561871 | 0.363726 | 12 | 0 | 20 |
| la_liga | market_draw147_compact_depth2 | 69 | 35 | 0.561871 | 0.353343 | 14 | 0 | 20 |
| la_liga | market_draw147_expanded_depth1 | 69 | 37 | 0.561871 | 0.360575 | 12 | 0 | 20 |
| la_liga | market_draw147_expanded_depth2 | 69 | 35 | 0.561871 | 0.355223 | 14 | 0 | 20 |
| ligue_1 | market | 43 | 25 | 0.524278 | 0.376340 | 8 | 0 | 10 |
| ligue_1 | round94_best | 43 | 27 | 0.553009 | 0.369289 | 6 | 0 | 10 |
| ligue_1 | market_draw147_compact_depth1 | 43 | 24 | 0.524278 | 0.378523 | 9 | 0 | 10 |
| ligue_1 | market_draw147_compact_depth2 | 43 | 25 | 0.524278 | 0.370665 | 8 | 0 | 10 |
| ligue_1 | market_draw147_expanded_depth1 | 43 | 24 | 0.524278 | 0.372962 | 9 | 0 | 10 |
| ligue_1 | market_draw147_expanded_depth2 | 43 | 25 | 0.524278 | 0.375213 | 8 | 0 | 10 |
| premier_league | market | 50 | 23 | 0.575532 | 0.451012 | 14 | 0 | 13 |
| premier_league | round94_best | 50 | 27 | 0.582597 | 0.448767 | 10 | 0 | 13 |
| premier_league | market_draw147_compact_depth1 | 50 | 23 | 0.575532 | 0.456996 | 14 | 0 | 13 |
| premier_league | market_draw147_compact_depth2 | 50 | 24 | 0.575532 | 0.446699 | 13 | 0 | 13 |
| premier_league | market_draw147_expanded_depth1 | 50 | 23 | 0.575532 | 0.451012 | 14 | 0 | 13 |
| premier_league | market_draw147_expanded_depth2 | 50 | 23 | 0.575532 | 0.451630 | 14 | 0 | 13 |
| serie_a | market | 60 | 35 | 0.485985 | 0.447241 | 13 | 0 | 12 |
| serie_a | round94_best | 60 | 35 | 0.470284 | 0.445203 | 13 | 1 | 11 |
| serie_a | market_draw147_compact_depth1 | 60 | 34 | 0.485985 | 0.446134 | 14 | 0 | 12 |
| serie_a | market_draw147_compact_depth2 | 60 | 34 | 0.485985 | 0.447285 | 14 | 0 | 12 |
| serie_a | market_draw147_expanded_depth1 | 60 | 37 | 0.485985 | 0.442399 | 11 | 0 | 12 |
| serie_a | market_draw147_expanded_depth2 | 60 | 36 | 0.485985 | 0.443991 | 12 | 0 | 12 |
