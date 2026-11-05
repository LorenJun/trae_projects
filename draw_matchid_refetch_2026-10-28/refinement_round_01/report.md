# 平局模型持续炼化：第1轮

以认证赛前证据和非平局对照进行逐日扩展验证。新抓赛后报价仅用于发现差异，不进入训练。交锋限定同联赛、比赛日前最近六场；至少两场才生成收缩后的平局率及进球特征，四个伪样本向历史联赛基线收缩。

| 联赛 | 候选 | 单选命中 | 平局命中/实际平局 | 平局首选 | 救回/误改 | 下一步 |
|---|---|---:|---:|---:|---:|---|
| premier_league | current | 20/41 | 0/9 | 2 | 0/0 | remain_research |
| premier_league | paired_pressure | 19/41 | 0/9 | 3 | 0/1 | remain_research |
| premier_league | paired_h2h | 20/41 | 0/9 | 3 | 0/0 | remain_research |
| la_liga | current | 35/59 | 6/17 | 6 | 0/0 | remain_research |
| la_liga | paired_pressure | 36/59 | 7/17 | 7 | 1/0 | remain_research |
| la_liga | paired_h2h | 36/59 | 7/17 | 7 | 1/0 | remain_research |
| serie_a | current | 25/44 | 0/7 | 1 | 0/0 | remain_research |
| serie_a | paired_pressure | 25/44 | 0/7 | 1 | 0/0 | remain_research |
| serie_a | paired_h2h | 25/44 | 0/7 | 1 | 0/0 | remain_research |
| bundesliga | current | 12/21 | 0/4 | 0 | 0/0 | remain_research |
| bundesliga | paired_pressure | 12/21 | 0/4 | 0 | 0/0 | remain_research |
| bundesliga | paired_h2h | 12/21 | 0/4 | 0 | 0/0 | remain_research |
| ligue_1 | current | 20/37 | 0/6 | 4 | 0/0 | remain_research |
| ligue_1 | paired_pressure | 20/37 | 0/6 | 5 | 0/0 | remain_research |
| ligue_1 | paired_h2h | 21/37 | 0/6 | 4 | 1/0 | remain_research |

进入完整链验证的初筛要求：净增至少3场、平局命中增加、NLL与Brier同时优于当前模型和市场；交锋候选至少有30场可用交锋样本。初筛通过不等于正式上线，既有迁移预算和三盘质量门保持有效。

本轮重用了既往研究样本，不能当成新的独立测试集。后续按联赛保留有效特征、淘汰造成误改的组合，再用完整链与新赛前样本确认。

结果见[指标](metrics.json)、[逐场预测](predictions.csv)、[逐日参数](folds.json)。
