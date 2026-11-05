# 当前代码逐日复算

逐日隔离的当前代码重建；历史盘口采集和规则发现时间未全部赛前认证，不能视为实战增益。

样本 393；三盘合格 390；阻断 3。

| 联赛 | 样本 | 单选命中 | 平局选中/命中 | 平局召回 | NLL | Brier |
|---|---:|---:|---:|---:|---:|---:|
| premier_league | 78 | 39 | 3/2 | 9.09% | 1.0504 | 0.6320 |
| la_liga | 98 | 49 | 0/0 | 0.00% | 0.9610 | 0.5689 |
| serie_a | 80 | 48 | 1/0 | 0.00% | 0.9282 | 0.5425 |
| bundesliga | 63 | 34 | 1/1 | 7.69% | 1.0054 | 0.6033 |
| ligue_1 | 71 | 38 | 0/0 | 0.00% | 0.9653 | 0.5748 |

三分类候选逐联赛指标见 metrics.json。候选仍须同版本认证赛前样本联合验收。

总体：{"sample_count": 390, "top1_hits": 208, "top1_accuracy": 53.33, "brier": 0.582738, "nll": 0.980098, "n": 390, "single_direction_hits": 208, "single_direction_accuracy": 0.5333333333333333, "actual_draws": 94, "draw_picks": 5, "draw_hits": 3, "draw_precision": 0.6, "draw_recall": 0.031914893617021274, "score_top1_hits": 42, "score_top3_hits": 105}

配对旧重建：{"n": 390, "before": {"sample_count": 390, "top1_hits": 208, "top1_accuracy": 53.33, "brier": 0.585145, "nll": 0.983853, "n": 390, "single_direction_hits": 208, "single_direction_accuracy": 0.5333333333333333, "actual_draws": 94, "draw_picks": 9, "draw_hits": 5, "draw_precision": 0.5555555555555556, "draw_recall": 0.05319148936170213, "score_top1_hits": 37, "score_top3_hits": 111}, "after": {"sample_count": 390, "top1_hits": 208, "top1_accuracy": 53.33, "brier": 0.582738, "nll": 0.980098, "n": 390, "single_direction_hits": 208, "single_direction_accuracy": 0.5333333333333333, "actual_draws": 94, "draw_picks": 5, "draw_hits": 3, "draw_precision": 0.6, "draw_recall": 0.031914893617021274, "score_top1_hits": 42, "score_top3_hits": 105}}