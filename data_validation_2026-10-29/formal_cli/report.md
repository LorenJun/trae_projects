# 当前代码逐日复算

最新重抓盘口与当前正式CLI的历史研究复算；盘口采集于赛后，不得视为赛前实战准确率或用于生产模型训练。缺盘口比赛阻断，禁止旧数据补位。

样本 393；三盘合格 392；阻断 1。

| 联赛 | 样本 | 单选命中 | 平局选中/命中 | 平局召回 | NLL | Brier |
|---|---:|---:|---:|---:|---:|---:|
| premier_league | 80 | 38 | 4/2 | 8.70% | 1.0432 | 0.6292 |
| la_liga | 98 | 49 | 1/0 | 0.00% | 0.9634 | 0.5709 |
| serie_a | 80 | 46 | 5/0 | 0.00% | 0.9200 | 0.5386 |
| bundesliga | 63 | 33 | 1/1 | 7.69% | 1.0110 | 0.6062 |
| ligue_1 | 71 | 38 | 0/0 | 0.00% | 0.9720 | 0.5782 |

三分类候选逐联赛指标见 metrics.json。候选仍须同版本认证赛前样本联合验收。

总体：{"sample_count": 392, "top1_hits": 204, "top1_accuracy": 52.04, "brier": 0.5832, "nll": 0.980023, "n": 392, "single_direction_hits": 204, "single_direction_accuracy": 0.5204081632653061, "actual_draws": 95, "draw_picks": 11, "draw_hits": 3, "draw_precision": 0.2727272727272727, "draw_recall": 0.031578947368421054, "score_top1_hits": 45, "score_top3_hits": 117}

配对旧重建：{"n": 0, "before": {"sample_count": 0, "n": 0, "single_direction_hits": 0, "single_direction_accuracy": null, "actual_draws": 0, "draw_picks": 0, "draw_hits": 0, "draw_precision": null, "draw_recall": null, "score_top1_hits": 0, "score_top3_hits": 0}, "after": {"sample_count": 0, "n": 0, "single_direction_hits": 0, "single_direction_accuracy": null, "actual_draws": 0, "draw_picks": 0, "draw_hits": 0, "draw_precision": null, "draw_recall": null, "score_top1_hits": 0, "score_top3_hits": 0}}