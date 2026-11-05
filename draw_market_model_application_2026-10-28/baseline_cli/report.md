# 当前代码逐日复算

逐日隔离的当前代码重建；历史盘口采集和规则发现时间未全部赛前认证，不能视为实战增益。

样本 393；三盘合格 390；阻断 3。

| 联赛 | 样本 | 单选命中 | 平局选中/命中 | 平局召回 | NLL | Brier |
|---|---:|---:|---:|---:|---:|---:|
| premier_league | 78 | 39 | 3/1 | 4.55% | 1.0256 | 0.6147 |
| la_liga | 98 | 51 | 3/2 | 7.41% | 0.9623 | 0.5695 |
| serie_a | 80 | 47 | 2/0 | 0.00% | 0.9303 | 0.5441 |
| bundesliga | 63 | 35 | 1/1 | 7.69% | 1.0146 | 0.6093 |
| ligue_1 | 71 | 38 | 0/0 | 0.00% | 0.9852 | 0.5888 |

三分类候选逐联赛指标见 metrics.json。候选仍须同版本认证赛前样本联合验收。

总体：{"sample_count": 390, "top1_hits": 210, "top1_accuracy": 53.85, "brier": 0.583282, "nll": 0.981031, "n": 390, "single_direction_hits": 210, "single_direction_accuracy": 0.5384615384615384, "actual_draws": 94, "draw_picks": 9, "draw_hits": 4, "draw_precision": 0.4444444444444444, "draw_recall": 0.0425531914893617, "score_top1_hits": 36, "score_top3_hits": 108}

配对旧重建：{"n": 390, "before": {"sample_count": 390, "top1_hits": 217, "top1_accuracy": 55.64, "brier": 0.578947, "nll": 0.974749, "n": 390, "single_direction_hits": 217, "single_direction_accuracy": 0.5564102564102564, "actual_draws": 94, "draw_picks": 7, "draw_hits": 4, "draw_precision": 0.5714285714285714, "draw_recall": 0.0425531914893617, "score_top1_hits": 40, "score_top3_hits": 112}, "after": {"sample_count": 390, "top1_hits": 210, "top1_accuracy": 53.85, "brier": 0.583282, "nll": 0.981031, "n": 390, "single_direction_hits": 210, "single_direction_accuracy": 0.5384615384615384, "actual_draws": 94, "draw_picks": 9, "draw_hits": 4, "draw_precision": 0.4444444444444444, "draw_recall": 0.0425531914893617, "score_top1_hits": 36, "score_top3_hits": 108}}