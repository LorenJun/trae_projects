---
name: update-five-leagues-schedules
description: 刷新五大联赛当前赛季赛程与比分 SoT，并校验轮次、近端校时和延期状态。用户要求检查或更新英超、西甲、意甲、德甲、法甲最新赛程时使用；赛后闭环或非五大联赛不要使用。
---

# Update Five Leagues Schedules

本 Skill 用于把“五大联赛赛程更新”封装为一套可重复执行的 SoT 维护流程。

## 作用边界

它服务于五大联赛 SoT：

- `premier_league/teams_2026-27.md`
- `la_liga/teams_2026-27.md`
- `bundesliga/teams_2026-27.md`
- `serie_a/teams_2026-27.md`
- `ligue_1/teams_2026-27.md`

当前默认赛季为 `2026-27`，实际路径由 `runtime.paths.current_season()` 决定，可用 `SEASON` 覆盖。

它不会直接负责：

- 预测推理
- archive 迁移
- 非 SoT 赛事的 `archive_only` 归档写回
- `MEMORY.md` 维护

## 与当前架构的关系

- 对五大联赛而言，`teams_{season}.md` 是赛程、比分与预测备注的 SoT
- 下游消费方包括：`collect-data`、`predict-match`、`predict-fourteen-issue`、`save-result`、`accuracy`
- 赛程 SoT 更新后，正式 CLI 和结果闭环会继续以这些文件为准
- 欧战 / 杯赛不属于本 Skill 的 SoT 写回目标

## 更新原则

- 主数据源：`data.7m.com.cn` 的联赛 `fixture.js`
- 西甲、意甲近端时间后备源：`m.qiumiwu.com`
- 修改范围：仅修改当前 `teams_{season}.md` 的 `## 赛程信息` 段落
- 只有已结束比赛才写真实比分
- 未结束 / 未开赛一律写 `比分 = '-'`
- 不把更新结果写到旧模板目录或 runtime archive

## 适用场景

- 赛程或比分需要批量刷新
- 生成预测报告前希望先确保五大联赛赛程段落正确
- 某个联赛赛程出现错时、漏轮次或比分误写，需要重刷 SoT

## 标准执行流程

在仓库根目录按顺序执行，不跳过校验步骤。

### 1. 确认当前赛季与目标文件

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 -c "from runtime.paths import current_season; print(current_season())"
```

确认五个 `teams_{season}.md` 都存在。除非用户明确要求历史赛季，不要设置 `SEASON`。

### 2. 运行定向测试

```bash
python3 -m unittest -v test_update_five_leagues_schedule_times
```

测试失败时停止，不得带病覆盖 SoT。

### 3. 批量刷新五大联赛

```bash
python3 update_five_leagues_schedule_times.py
```

需要单联赛刷新时：

```bash
python3 update_five_leagues_schedule_times.py --league la_liga
```

### 4. 检查延期与近端时间调整

```bash
python3 update_five_leagues_schedule_times.py --sync-postponed
python3 update_five_leagues_schedule_times.py --sync-upcoming
```

必须在全量刷新后再跑这两步：

- `--sync-postponed` 检出已错过原开球日且被权威源延后的比赛，并保留备注、追加延期标记。
- `--sync-upcoming` 对未来 8 天未开赛比赛做双向校时，可修正“权威时间早于占位时间”的情况。

### 5. 验收

逐联赛确认：

- 英超、西甲、意甲各 38 轮、380 场。
- 德甲、法甲各 34 轮、306 场。
- 同一主客队组合无重复。
- SoT 中有比分的场次数与权威源 `finished=True` 数一致。
- 未完赛比赛比分仍为 `-`。
- 再次运行 `--sync-postponed` 和 `--sync-upcoming` 应为 0 或只报告新出现的权威调整。
- 修改过更新脚本时，必须保存首次刷新结果并再跑一次全量刷新；五份 SoT 应字节完全一致，禁止轮次空行或其它无业务意义的文本漂移。

报告结果时列出当前赛季、各联赛轮次/总场次/已完赛/未完赛、延期数、近端校时数及最近一轮待赛时间。

## 与正式主链的衔接

更新完成后，下游仍通过正式 CLI 消费这些 SoT：

- `prediction_system.py collect-data`
- `prediction_system.py predict-match`
- `prediction_system.py predict-fourteen-issue`
- `prediction_system.py save-result`
- `prediction_system.py accuracy --refresh`

如果用户真正要做的是“赛后批量回填”或“清理 runtime 污染”，应优先考虑：

- `bulk_fetch_and_update.py`
- `prediction_system.py auto-sync-results`
- `prediction_system.py sync-pending-results-review`
- `prediction_system.py purge-nonreal-data`

## 数据净化相关命令

如果发现 runtime 里存在历史演示数据、错日期赛程或污染缓存，可先预览：

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py purge-nonreal-data --json
```

确认后正式执行：

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 prediction_system.py purge-nonreal-data --yes --json
```

## 输出文件

本 Skill 直接更新的目标文件只有五大联赛 SoT：

- `premier_league/teams_2026-27.md`
- `la_liga/teams_2026-27.md`
- `bundesliga/teams_2026-27.md`
- `serie_a/teams_2026-27.md`
- `ligue_1/teams_2026-27.md`

## 常见问题

- 若某个联赛更新失败，优先检查 `fixture.js` 可访问性、数组字段是否齐全及数组长度是否一致
- 西甲或意甲后备源失败时，不要把它误报为五个联赛主数据源全部失败；先核验 7m 主源结果
- 若希望补更早轮次，需要扩展脚本的起始轮次策略
- 若需求其实是“补录赛后比分”，不要误用本 Skill 去代替结果同步主链

## 最终规则

这个 Skill 的职责是维护五大联赛赛程 SoT；如果描述与 `europe_leagues/README.md`、`README_使用指南.md`、`app/cli.py` 的当前实现冲突，以当前代码实现为准。
