# 历史原生单源资格

本文描述保留的 Understat 单源历史叶入口。2026-11-02 用户授权的五联赛方向
历史来源迁移另走 [FOTMOB_HISTORY](FOTMOB_HISTORY.md) 的不可变批次；
`direction_model_route.source_provider` 决定预测刷新来源。
旧 `capture_understat_history.py` 与 `complete_production_data.py --phase history`
仍用于原 Understat 叶，不作为 FotMob 方向执行的刷新前置条件。

2026-10-31 按用户要求取消历史依赖的双源时间、独立90分钟比分和跨源球队补证门。
历史 xG 和赛果使用 `native_single_source_history_v1`，仅接受五大联赛
Understat 原文中的完赛赛事。`provider_unspecified` 比分口径保持原值，
不得标成已获独立90分钟核验。

`domain/historical_native.py` 重读来源响应和字节散列、赛事ID、球队ID及名称、
赛事时间、联赛、赛季、完赛状态和实际采集时间。`record_native_leaf` 从原文生成
xG/比分，再通过统一消费门重算。历史叶与目标球队使用双方已有的 Understat ID
匹配，不猜中文译名。单源身份仅用于完赛历史，不能登记未开赛目标身份。

采集现在入账，不能把新取得的历史数据倒签为过去的赛前可用证据；
消费窗口仍要求北京比赛日严格早于目标日。目标赛事身份、真实三盘、盘口合同、
候选冻结与真实滚动验收继续由各自门控制。

默认历史补证入口不访问 Sofascore，也不要求处理该站验证码：

```bash
../.venv/bin/python3 -B scripts/capture_understat_history.py \
  --understat-reference /absolute/path/source_reference.json --event-id 32012
```

批量历史入口 `scripts/complete_production_data.py --phase history` 同样使用此口径。
既有双源记录仍按原合同复读；旧可选双源工具不作为单源历史的前置条件。
备份、恢复和执行指纹均包含此资格链。
