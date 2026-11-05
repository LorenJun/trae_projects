# 当前代码逐日复算

最新重抓盘口与当前正式CLI的历史研究复算；盘口采集于赛后，不得视为赛前实战准确率或用于生产模型训练。缺盘口比赛阻断，禁止旧数据补位。

样本 393；三盘合格 97；阻断 296。

| 联赛 | 样本 | 单选命中 | 平局选中/命中 | 平局召回 | NLL | Brier |
|---|---:|---:|---:|---:|---:|---:|
| premier_league | 23 | 2 | 2/2 | 8.70% | 1.2445 | 0.7787 |
| la_liga | 29 | 1 | 0/0 | 0.00% | 1.2595 | 0.7860 |
| serie_a | 14 | 0 | 0/0 | 0.00% | 1.2939 | 0.8043 |
| bundesliga | 13 | 1 | 1/1 | 7.69% | 1.3611 | 0.8683 |
| ligue_1 | 18 | 0 | 0/0 | 0.00% | 1.2608 | 0.7930 |

三分类候选逐联赛指标见 metrics.json。候选仍须同版本认证赛前样本联合验收。

总体：{"sample_count": 97, "top1_hits": 4, "top1_accuracy": 4.12, "brier": 0.799248, "nll": 1.27474, "n": 97, "single_direction_hits": 4, "single_direction_accuracy": 0.041237113402061855, "actual_draws": 95, "draw_picks": 3, "draw_hits": 3, "draw_precision": 1.0, "draw_recall": 0.031578947368421054, "score_top1_hits": 18, "score_top3_hits": 41}

配对旧重建：{"n": 0, "before": {"sample_count": 0, "n": 0, "single_direction_hits": 0, "single_direction_accuracy": null, "actual_draws": 0, "draw_picks": 0, "draw_hits": 0, "draw_precision": null, "draw_recall": null, "score_top1_hits": 0, "score_top3_hits": 0}, "after": {"sample_count": 0, "n": 0, "single_direction_hits": 0, "single_direction_accuracy": null, "actual_draws": 0, "draw_picks": 0, "draw_hits": 0, "draw_precision": null, "draw_recall": null, "score_top1_hits": 0, "score_top3_hits": 0}}