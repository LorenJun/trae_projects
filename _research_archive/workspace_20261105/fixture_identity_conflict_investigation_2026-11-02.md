# 调度身份冲突排查记录（2026-11-02）

## 现象

v2账本 `scheduler_outcome` 中65次 `fixture_mapping_identity_or_status_conflict`，记录时间为2026-10-31 10时至11-01 19时（UTC）。涉及37场五大联赛比赛（英超、西甲、意甲、德甲、法甲均有），每场被nightly/prematch各拦1–2次。窗口内的五联赛比赛全部命中，说明是系统性问题，不是个别比赛的问题。

## 四项排查（37场逐场，读取当时的原始快照）

|项|检查|结果|
|---|---|---|
|1 MatchID与比赛身份|快照 `match_id` 与独立赛程证明 `identity_proof.match_id` 一致；主客顺序与请求一致；`identity_verified=True`|37/37 一致|
|2 比赛状态与页面变动|证明原文无推迟/延期/取消/中断；无旧新ID迁移|37/37 正常|
|3 赛程时间变更|证明 `kickoff_at` 与调度开球时间一致；北京日期一致|37/37 一致|
|4 UI布局与采集动作|三盘质量门 `assess_full_real_market` 37/37 PASS；大小球终盘为结构化盘口线2–4.25，未串到让球|37/37 正常|

四项全部正常，比赛身份与盘口都是真实且一致的。

## 根因

`storage/fixtures.py::bind_current_target`（2026-10-31启用）要求 `snapshot.league_code == league`，而采集器 `okooo_save_snapshot.py` 写快照时只写中文 `league`（如“西甲”），从不写 `league_code`。2414份快照中只有8份六月友谊赛带此字段。逐场拆条件复核：37场唯一不满足的条件都是 `league_code`；补上该字段后37/37返回 `current_fixture_fields_bound`。`direction_runtime` 的绑定复核同样比较 `league_code`。

## 修复

`okooo_save_snapshot.py` 写快照时增加 `"league_code": _league_slug(args.league)`（一行）。五联赛中文名→代码映射已核对。身份门本身没有放宽：缺 `league_code` 仍阻断。回归测试 `test_snapshot_league_code_binding.py`；相关228项测试通过。

## 真实链路复查

2026-11-02 12:56（北京）正式单场：萨索洛 vs 佛罗伦萨（意甲，澳客1328158）。
- 新快照带 `league_code=serie_a`，身份绑定获得 `fixture_id`，身份冲突消失。
- 随后被下一道门阻断：`direction_model_execution_blocked`，原因是 Understat 历史刷新失败 `NameResolutionError: understat.com`。
- 环境核验：understat.com DNS解析超时（本机DNS 10.71.128.1）；okooo、github、google解析正常。最后一次成功的Understat原文为2026-10-31 08:09 UTC。
- 归类为环境/访问阻断。按约束不绕过、不回退旧响应、不无限重试；预测保持阻断，未产生结论。重试次数1次。

## 待恢复

understat.com 恢复解析后，下一次nightly/prematch自动重试，不需要改代码。若该站点被网络策略屏蔽，需要由用户确认网络或代理方案。
