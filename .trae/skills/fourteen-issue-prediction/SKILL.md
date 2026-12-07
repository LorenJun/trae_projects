---
name: "fourteen-issue-prediction"
description: "足彩14场（传统足彩胜负彩）整期预测流程技能。按 `app/cli.py predict-fourteen-issue` 执行：从澳客14场专页直取MatchID→逐场抓盘→正式/轻量双模式预测→价值背离层→归档→飞书卡片。Invoke when user asks to predict a 足彩14场 issue (e.g. 26116), 胜负彩整期预测, or resend the 14场 Feishu card."
---

# 足彩 14 场整期预测（Fourteen Issue Prediction）

本 Skill 固化 `europe_leagues/` 里"传统足彩 14 场胜负彩整期预测"的完整流程。它是
[football-match-analysis](../football-match-analysis/SKILL.md) 主链在 14 场场景下的专用扩展，
聚焦解决三个历史痛点：**乱跳赛事页、非五大联赛无强度数据、预测全是正路**。

## 入口规则

与主链一致，始终按两层理解入口：

- 发现 / 兼容入口：`europe_leagues/prediction_system.py`
- 真实命令实现：`europe_leagues/app/cli.py` 的 `predict-fourteen-issue`
- 领域实现：`europe_leagues/domain/fourteen_issue_prediction.py`

## 核心命令

### 整期预测（默认从澳客14场专页 sfc 直取 MatchID）

当前用户沿用已授权的14场盘口试运行时，必须显式传入
`--issue-market-trial`。单场的自动候选交付授权不会把普通14场入口转换成试运行；
遗漏该参数会进入正式模型资格检查，不能据此认定三盘采集或模型登记失效。
沿用该授权的执行命令为：

```bash
cd /Users/bytedance/trae_projects/europe_leagues
../.venv/bin/python3 -B app/cli.py predict-fourteen-issue --issue <目标期号> --issue-source sfc --issue-market-trial --json
```

以下普通入口仅在明确要求正式模型资格路径时使用：

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 app/cli.py predict-fourteen-issue --issue 26116 --issue-source sfc
```

- `--issue-source sfc`（默认）：从 `https://m.okooo.com/sfc/` 结构化提取当期 14 场固定场次
  **及每场 MatchID**，逐场用 `history.php?MatchID=<id>` 直取数据 —— **这是根除"乱跳到美洲杯等错误
  赛事页"的关键**，绝不再走"联赛名导航"。
- `--issue-source notice`：体彩公告回退（按联赛名导航），仅在 sfc 专页解析失败时用。
- `--no-refresh-odds`：仅限调试/离线回归，复用盘口缓存不重抓；**不得作为"最新预测"或重算依据**。
- `--no-write`：只输出不写 markdown。
- `--json`：结构化输出，便于脚本消费。

### 自动发送与核对飞书回执

- `predict-fourteen-issue` 完成后默认用同一份结果交付，不重抓盘口。查看终端 `飞书交付` 或 `--json` 顶层 `feishu_delivery`；`ACCEPTED` 表示平台接受。`--no-feishu`、`--no-write`、`--no-refresh-odds` 均不发送。
- 整期卡需要 14 场均通过且具有有效发布凭证，或通过本期授权试运行的冻结复核。部分完成、断点恢复、过期和全阻断的报告不发整期卡。
- `UNKNOWN` 表示平台是否接受仍不明确，先核查群里是否已有卡，禁止自动重投。恢复已冻结的授权试运行报告时显式使用 `--report-path`；同一份报告已有接受回执会直接返回。

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 send_fourteen_issue_card.py --issue 26116 --issue-market-trial --report-path /path/to/report.json
```

默认使用 `FEISHU_WEBHOOK_URL`，未设置时读取本机 `feishu_credentials.sh`。

## 标准执行流程

1. **确认期号**（如 26116）。若用户没给，从澳客14场专页当前期次读取。
2. **整期预测**：`predict-fourteen-issue --issue <期号> --issue-source sfc`
   - sfc 专页提取 14 场对阵 + MatchID + 联赛 + 日期时间，缓存到 `.okooo-scraper/sfc/<期号>.json`
   - 逐场按联赛名路由到「正式」或「轻量」模式（见下）
   - 逐场用显式 MatchID 抓盘（欧赔/亚盘/大小球/凯利）
   - 结果写入多期归档文件 `fourteen_matches/14场赛事预测.md`（每期用
     `<!-- ctzc14:start:NNNNN -->` / `<!-- ctzc14:end:NNNNN -->` 标记块分隔）
3. **核对自动交付**：读取 `feishu_delivery`，报告预测状态和卡片接受状态。
4. **汇报**：胜平负方向 + 置信度 + 首选比分 + 大小球方向 + 值得注意的强胆/爆冷/均衡场。

## 双模式路由（关键）

路由表在 `domain/fourteen_issue_prediction.py`：

- **正式模式** `FORMAL_LEAGUE_CODES`：五大联赛（英超/西甲/意甲/德甲/法甲）+ 世界杯 + 欧战。
  有目录化球队强度，走 `DomainPredictor.predict_match`，SoT 联赛完整写回。
- **轻量模式** `LIGHTWEIGHT_LEAGUE_CODES`：英冠、葡超、意大利杯、德国杯、法国杯、沙特联等
  **非五大联赛/杯赛**。无强度数据，走 `predict_lightweight_match`，只归档不写 MEMORY/RAG/teams。
- 正式引擎对无配置联赛（如英冠）会报 `KeyError: 'championship'`，**必须走轻量模式**。

## 轻量模式：非五大联赛全维度评估

`domain/lightweight_prediction.py` 里 `build_lightweight_prediction_result` 的概率生成链（按顺序）：

1. **盘口基线** `_normalized_implied_probs`：欧赔隐含概率归一化，存为 `market_baseline` 作对照。
2. **亚盘让球调整** `_apply_handicap_adjustment`：按让球深度 + 水位微调方向。
3. **阵容数据面调整** `_apply_squad_adjustment`：`_build_squad_context` 从澳客`阵容`tab提取
   首发身价差、伤停人数差，形成主胜方向微调量与可读因子（如"主队首发身价明显占优"）。
4. **价值背离层** `_apply_value_divergence`（纠正"全是正路"的关键层）：
   - 仅当出现**真实胶着/低估信号**才逆盘上调平局与冷门，不是无脑逆盘：
     - 平局价值：低平赔(≤3.15)、浅盘(半球以内)、三盘口背离、风险层平局信号 → 上调平局（封顶+7.5%）
     - 冷门价值：阵容数据面强烈反对盘口热门、或欧赔走弱主队 → 逆向上调被低估一方（封顶±5%）
   - 保留每档最低概率保护（不低于2%）。
   - `value_divergence.factors` 会透出到结果，供报告/卡片显示逆盘理由。
5. **argmax 取方向**：在调整后的概率上取最大值。

> 设计取舍：强信号场（如高置信主胜）仍守正路；只有薄弱/胶着/背离场才翻出平局或冷门。

## 关键规则与踩坑

- **数据入口只认 sfc 专页 MatchID**：不要退回按联赛名从热门页点击，否则会跳到错误赛事页
  （历史 bug：意大利杯无 URL 映射 → 跳到美洲杯）。
- **发卡片前必须 `source feishu_credentials.sh`**：否则归档成功但卡片静默跳过。
- **大小球缺失要落缺失态**：正式引擎证据不足时标"中性/证据不足"，不默认按 2.5 解读。
- **专页队名可能截断为 3 字**（如"布里斯"）：仅用于展示；MatchID 驱动的快照返回完整队名，不影响抓数。
- **归档文件是多期累积的**：`14场赛事预测.md` 用标记块分隔各期，读某期先 grep
  `ctzc14:start:<期号>` 定位行范围，不要误读文件开头的旧期。
- **最新预测必须重抓盘**：重新预测、重算、发卡片时必须重新获取澳客最新盘口数据。
- **离线调试才可复用缓存**：`--no-refresh-odds` 只能用于验证代码逻辑或回归测试，不得作为赛前最新判断。
- 浏览器抓取遇沙箱限制（`TRAE Sandbox Error: hit restricted`）时用 `dangerouslyDisableSandbox=True`。
- 整期预测 + 发卡片都较耗时（10~20 分钟级），应放后台跑，完成后再读日志汇报。

## 输出最低标准

整期汇报至少覆盖：

- 每场：联赛、对阵、胜平负方向、置信度、首选比分、大小球方向
- 总体：主/平/客分布、平均置信、正式/轻量场次数
- 分级提示：强胆候选（高置信）、高爆冷场（复选防冷）、均衡场（概率差极小）
- 轻量场若被价值背离层翻出平局/冷门，需说明依据（`value_divergence.factors`）

## 相关文件

- `app/cli.py` → `predict-fourteen-issue` 命令
- `domain/fourteen_issue_prediction.py` → `load_issue_matches` / `analyze_issue` / 路由表
- `domain/lightweight_prediction.py` → 轻量模式概率链 + 价值背离层
- `okooo_fetch_sfc_issue.py` → 澳客14场专页 sfc 提取（MatchID 真源）
- `send_fourteen_issue_card.py` → 飞书汇总卡片
- `fourteen_matches/14场赛事预测.md` → 多期归档输出
- `feishu_credentials.sh` → 卡片凭据（发卡前必须 source）

如 skill 说明与当前代码实现冲突，以 `europe_leagues/app/cli.py` 及 `domain/` 实现为准。
