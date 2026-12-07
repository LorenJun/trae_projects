# 原生赛前上下文采集

2026-11-07。采集入口为 `scripts/capture_fotmob_prematch_context.py`，
解析与身份核验由 `collectors/fotmob_prematch.py` 承接。
这是可选观察采集入口，未接入自动调度、正式预测输入或概率调整。

```bash
../.venv/bin/python3 -B scripts/capture_fotmob_prematch_context.py \
  --output /absolute/path/to/new-context-evidence \
  --per-league 1 --horizon-hours 48
```

必须指定尚不存在的输出目录，避免覆盖以前的采集时点。默认从五联赛当前赛季
原生赛程中各选未来48小时最早的一场；可用 `--leagues` 限定联赛。
队列、当前比赛、阵容及球队全赛事页面均重新请求，原文以 gzip 保存，
`observations.json` 包含请求/接收时间、正文散列、身份和失败记录。
仅允许一次 HTTPS 同站官方跳转；401/403/429立即停止整个批次，
不轮换配置、不重试验证页。HTTP200正文仍必须通过原生脚本解析。

核对联赛/赛事ID、双方球队ID、主客顺序、开球时间及未开赛状态。
球队页面的 `fallback["team-<id>"]` 是原生嵌入数据，不等于抓空；
`fixtures.allFixtures.fixtures` 是提供方未按联赛过滤的赛事列表。
列表须覆盖14日窗口、包含同身份目标，分页前界不得晚于窗口开始。
完整性口径是提供方原生单源列表，不冒称独立跨源核验。

负荷沿用 `domain/prematch_context.py::cross_competition_load`：
先排除目标北京日期当天，再统计此前7/14个北京日期的赛事数，
距上一场时间按两场开球计算。这不是运动员上场分钟或生理疲劳测量，
也不是从采集时刻倒推7×24小时的窗口。未解决赛事状态或缺失覆盖时
保持 unavailable，不能补0。采集后历史赛事只作当前目标的负荷证据，
不得回填成这些历史赛事当年的赛前可用上下文。

本场阵容必须由提供方明确标为 confirmed且两队各11名唯一球员，
且实际采集位于开赛前一小时内（0 < 剩余秒数 <= 3600），
才输出 `confirmed_xi_available=true`。predicted不因进入T60自动升级。
伤停名单逐人保存提供方原始状态；Doubtful、Back in training等
不升级为确定缺阵，未列出的球员也不自动认定健康。名单、身价和
赛季评分均不自动变成阵容强度特征。

采集结果只有FotMob身份，未绑定澳客三盘或推理回执；
不能将其计入预测效果分母。正式预测仍走 `app/cli.py predict-match`，
保持真实三盘、当前身份匹配、严格日期隔离及模型资格要求。
未来接入须把观察对象与实际推理截止、模型版本及完整决策绑定。
