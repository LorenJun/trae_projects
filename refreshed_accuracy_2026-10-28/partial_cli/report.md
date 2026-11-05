# 当前代码逐日复算

> 部分证据：97 场包含 95 场平局、2 场非平局，存在明显选择偏差；禁止把下面的总体命中率作为最新全量准确率。严格生产可用日期下平局召回为 4/95。新模型可用日期前移的反事实研究另列，完整范围与阻断原因见 [总报告](../report.md)。

最新重抓盘口与当前正式CLI的历史研究复算；盘口采集于赛后，不得视为赛前实战准确率或用于生产模型训练。缺盘口比赛阻断，禁止旧数据补位。

样本 393；三盘合格 97；阻断 296。

| 联赛 | 样本 | 单选命中 | 平局选中/命中 | 平局召回 | NLL | Brier |
|---|---:|---:|---:|---:|---:|---:|
| premier_league | 23 | 2 | 2/2 | 8.70% | 1.2571 | 0.7892 |
| la_liga | 29 | 1 | 0/0 | 0.00% | 1.2590 | 0.7859 |
| serie_a | 14 | 0 | 0/0 | 0.00% | 1.2923 | 0.8026 |
| bundesliga | 13 | 1 | 1/1 | 7.69% | 1.3448 | 0.8621 |
| ligue_1 | 18 | 1 | 1/1 | 5.56% | 1.2788 | 0.8082 |

三分类候选逐联赛指标见 metrics.json。候选仍须同版本认证赛前样本联合验收。

总体：{"sample_count": 97, "top1_hits": 5, "top1_accuracy": 5.15, "brier": 0.803453, "nll": 1.278521, "n": 97, "single_direction_hits": 5, "single_direction_accuracy": 0.05154639175257732, "actual_draws": 95, "draw_picks": 4, "draw_hits": 4, "draw_precision": 1.0, "draw_recall": 0.042105263157894736, "score_top1_hits": 17, "score_top3_hits": 40}

配对旧重建：{"n": 0, "before": {"sample_count": 0, "n": 0, "single_direction_hits": 0, "single_direction_accuracy": null, "actual_draws": 0, "draw_picks": 0, "draw_hits": 0, "draw_precision": null, "draw_recall": null, "score_top1_hits": 0, "score_top3_hits": 0}, "after": {"sample_count": 0, "n": 0, "single_direction_hits": 0, "single_direction_accuracy": null, "actual_draws": 0, "draw_picks": 0, "draw_hits": 0, "draw_precision": null, "draw_recall": null, "score_top1_hits": 0, "score_top3_hits": 0}}
