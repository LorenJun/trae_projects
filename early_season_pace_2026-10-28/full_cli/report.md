# 当前代码逐日复算

逐日隔离的当前代码重建；历史盘口采集和规则发现时间未全部赛前认证，不能视为实战增益。

样本 393；三盘合格 390；阻断 3。

| 联赛 | 样本 | 单选命中 | 平局选中/命中 | 平局召回 | NLL | Brier |
|---|---:|---:|---:|---:|---:|---:|
| premier_league | 78 | 39 | 3/1 | 4.55% | 1.0255 | 0.6146 |
| la_liga | 98 | 53 | 5/4 | 14.81% | 0.9413 | 0.5571 |
| serie_a | 80 | 47 | 2/0 | 0.00% | 0.9303 | 0.5441 |
| bundesliga | 63 | 35 | 1/1 | 7.69% | 1.0146 | 0.6093 |
| ligue_1 | 71 | 38 | 0/0 | 0.00% | 0.9852 | 0.5888 |

三分类候选逐联赛指标见 metrics.json。候选仍须同版本认证赛前样本联合验收。

总体：{"sample_count": 390, "top1_hits": 212, "top1_accuracy": 54.36, "brier": 0.580128, "nll": 0.975737, "n": 390, "single_direction_hits": 212, "single_direction_accuracy": 0.5435897435897435, "actual_draws": 94, "draw_picks": 11, "draw_hits": 6, "draw_precision": 0.5454545454545454, "draw_recall": 0.06382978723404255, "score_top1_hits": 37, "score_top3_hits": 109}

配对旧重建：{"n": 390, "before": {"sample_count": 390, "top1_hits": 212, "top1_accuracy": 54.36, "brier": 0.580128, "nll": 0.975737, "n": 390, "single_direction_hits": 212, "single_direction_accuracy": 0.5435897435897435, "actual_draws": 94, "draw_picks": 11, "draw_hits": 6, "draw_precision": 0.5454545454545454, "draw_recall": 0.06382978723404255, "score_top1_hits": 37, "score_top3_hits": 109}, "after": {"sample_count": 390, "top1_hits": 212, "top1_accuracy": 54.36, "brier": 0.580128, "nll": 0.975737, "n": 390, "single_direction_hits": 212, "single_direction_accuracy": 0.5435897435897435, "actual_draws": 94, "draw_picks": 11, "draw_hits": 6, "draw_precision": 0.5454545454545454, "draw_recall": 0.06382978723404255, "score_top1_hits": 37, "score_top3_hits": 109}}