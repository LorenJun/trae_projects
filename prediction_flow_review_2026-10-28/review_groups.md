# 当前整体预测流程评审

scope: full_file
用户指定评审范围：当前正式预测全流程，包括未跟踪的新模块；不局限于 Git diff。
现有工作区差异超过 5000 行，按调用链分组；模型收益候选另列，不将未验证收益作为缺陷。

## Group 1：数据入口、赛前隔离与调度

- app/cli.py
- domain/live.py
- domain/features.py
- domain/odds.py
- domain/market_quality.py
- daily_auto_predict.py
- collectors/odds_snapshots.py
- domain/predictor.py（跨组边界）

检查最新盘口失败边界、身份与时间验证、历史 cutoff、调用链强制刷新。

## Group 2：概率推理、融合与后处理

- enhanced_prediction_workflow.py
- ml_prediction_models.py
- domain/inference*.py
- domain/postprocess*.py
- domain/league_strategies/*
- domain/predictor.py（跨组边界）
- domain/market_quality.py（跨组边界）

检查概率排序、调权预算、比分与大小球一致性；区分确定性缺陷和需独立验收的模型改进。

## Group 3：持久化、赛果与学习闭环

- domain/persistence.py
- domain/prediction_evidence.py
- domain/fusion_learning.py
- domain/review_learning.py
- runtime/result_sync.py
- storage/prediction_archive.py
- domain/predictor.py（跨组边界）
- domain/market_quality.py（跨组边界）

检查冻结预测、并发读改写、状态错误传播和证据认证。

## Group 4：最新准确率、看板与通知

- runtime/latest_accuracy.py
- scripts/build_accuracy_dashboard.py
- send_five_leagues_accuracy_card.py
- app/cli.py（跨组边界）
- enhanced_prediction_workflow.py（跨组边界）
- latest_code_accuracy_2026-10-28/*

检查新赛果更新、指纹覆盖、窗口语义、未来赛程展示与可复算入口。

其他历史数据、球员资源、文档和非主链差异不属于此次当前预测流程评审范围。
