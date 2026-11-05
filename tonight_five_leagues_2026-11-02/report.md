# 今晚五大联赛候选预测

生成于北京 2026-11-02T21:22:08.008511+08:00。比赛均为11月3日凌晨，德甲今晚无比赛。
当前143/257固定联赛组合已启用执行；它是已观察历史队列的研究组合，尚无线上冻结验收，不宣称正式生产资格或65%全量准确率。
每场均由正式predict-match强制刷新澳客三盘与FotMob历史。候选回执已逐场独立复读，报告没有替换正式公共投影的阻断状态。

## 概率与风险（风险较高场次在前）

| 时间 | 联赛/比赛 | 市场主/平/客 | 组合主/平/客 | 组合首选 | 应对 |
|---|---|---|---|---|---|
| 01:30 | 意甲 萨索洛–佛罗伦萨 | 34.29% / 25.58% / 40.13% | 33.87% / 28.66% / 37.47% | 客胜 | 客胜略优，另两项均需保护，优先观望 |
| 04:00 | 西甲 拉科鲁尼亚–奥萨苏纳 | 44.98% / 29.32% / 25.70% | 38.57% / 39.40% / 22.04% | 平局 | 平局/主胜保护，单选把握低，优先观望 |
| 03:45 | 法甲 洛里昂–布雷斯特 | 39.37% / 29.10% / 31.53% | 42.37% / 33.02% / 24.61% | 主胜 | 主胜/平局保护，单选把握低，优先观望 |
| 04:00 | 英超 纽卡斯尔联–埃弗顿 | 44.73% / 26.31% / 28.96% | 44.64% / 26.88% / 28.48% | 主胜 | 主胜略优，另两项均需保护，优先观望 |
| 03:45 | 意甲 亚特兰大–帕尔马 | 65.36% / 19.81% / 14.83% | 67.59% / 17.07% / 15.34% | 主胜 | 主胜为首选；临场复核三盘及首发再决定 |

## 萨索洛 vs 佛罗伦萨 · 01:30

澳客MatchID：1328158。

**风险提示**：三项概率接近，胜平负单选把握低；平局是重要保护方向。

模型：fixed_league_market_143_candidate_v1，真实三盘训练59场；市场结论：客胜；组合结论：客胜。独立xG分布仅为状态诊断，不作为另一个已上线模型。
基本面诊断主/平/客：32.41% / 24.28% / 43.31%。
应对策略：客胜略优，另两项均需保护，优先观望。

| 市场 | 初盘 | 最新盘 |
|---|---|---|
| 欧赔 | {"away": 2.4927, "draw": 3.5642, "home": 2.5777} | {"away": 2.3704, "draw": 3.6285, "home": 2.7504} |
| 亚值 | {"away_water": 1.98, "format": "decimal", "handicap": 0.25, "handicap_text": "受平/半", "handicap_value": 0.25, "home_water": 1.8133, "source_water_format": "decimal", "water_companies": ["Bet365", "香港马会", "10bet"], "water_format_source": "legacy_pair_inference", "water_raw": {"away_water": 1.98, "home_water": 1.8133}} | {"away_water": 2.0067, "format": "decimal", "handicap": 0.25, "handicap_text": "受平/半", "handicap_value": 0.25, "home_water": 1.8, "source_water_format": "decimal", "water_companies": ["Bet365", "香港马会", "10bet"], "water_format_source": "legacy_pair_inference", "water_raw": {"away_water": 2.0067, "home_water": 1.8}} |
| 大小球 | {"format": "decimal", "line": 2.75, "over": 1.825, "source_water_format": "decimal", "under": 2.03, "water_companies": ["澳门彩票", "Bet365", "皇冠", "利记"], "water_format_source": "legacy_pair_inference", "water_raw": {"over": 1.825, "under": 2.03}} | {"format": "decimal", "line": 3, "over": 1.9025, "source_water_format": "decimal", "under": 1.9625, "water_companies": ["澳门彩票", "Bet365", "皇冠", "利记"], "water_format_source": "legacy_pair_inference", "water_raw": {"over": 1.9025, "under": 1.9625}} |

凯利初始：{"away": 0.9254, "draw": 0.9423, "home": 0.9331}；即时：{"away": 0.9496, "draw": 0.9465, "home": 0.9304}。各公司凯利数值保留在逐场原始证据中。

变盘审计：优势方去抽水概率变化+2.37个百分点；亚盘0.25→0.25；大小球2.75→3.0。同公司欧赔初即配对0家。这只是初即端点对比，不冒称资金成交轨迹。

球队状态（近5场，目标北京日排除）：

| 队伍 | 近期xG/xGA | 进/失球 | 对手校正净xG | 近期样本 |
|---|---|---|---|---|
| 萨索洛 | 1.15/2.18 | 1.20/3.00 | -0.82 | 5 |
| 佛罗伦萨 | 1.16/1.72 | 1.20/2.00 | -0.34 | 5 |

比分参考（独立Poisson状态诊断，未获联合比分资格）：1-1 11.0%、1-2 8.6%、2-1 8.2%。
大小球仅展示真实盘口，当前组合没有独立认证的OU投注输出。

历史依据：联赛独立训练、历史交锋内容与滚动状态按已有FotMob球队ID取窗口；本路由没有消费RAG回忆，不伪造相似盘案例。本次不包含已冻结的完整首发伤停或欧战全负荷，临场这些变量仍需复核。

冻结时间：2026-11-02T21:07:27.042419+08:00；盘口采集时间：2026-11-02T21:05:34。回执：1e20912f-541d-44c7-8384-596a32634502。[逐场原始证据](1328158.evidence.json)。

## 拉科鲁尼亚 vs 奥萨苏纳 · 04:00

澳客MatchID：1335572。

**风险提示**：三项概率接近，胜平负单选把握低；市场与组合方向背离；独立Poisson基本面诊断与组合方向背离；平局是重要保护方向。

模型：fixed_league_market_143_candidate_v1，真实三盘训练69场；市场结论：主胜；组合结论：平局。独立xG分布仅为状态诊断，不作为另一个已上线模型。
基本面诊断主/平/客：50.78% / 25.37% / 23.85%。
应对策略：平局/主胜保护，单选把握低，优先观望。

| 市场 | 初盘 | 最新盘 |
|---|---|---|
| 欧赔 | {"away": 3.2415, "draw": 3.1723, "home": 2.2104} | {"away": 3.6135, "draw": 3.1904, "home": 2.1285} |
| 亚值 | {"away_water": 1.894, "format": "decimal", "handicap": -0.25, "handicap_text": "平/半", "handicap_value": -0.25, "home_water": 1.922, "source_water_format": "decimal", "water_companies": ["澳门彩票", "Bet365", "皇冠", "香港马会", "10bet"], "water_format_source": "legacy_pair_inference", "water_raw": {"away_water": 1.894, "home_water": 1.922}} | {"away_water": 2.014, "format": "decimal", "handicap": -0.25, "handicap_text": "平/半", "handicap_value": -0.25, "home_water": 1.81, "source_water_format": "decimal", "water_companies": ["澳门彩票", "Bet365", "皇冠", "香港马会", "10bet"], "water_format_source": "legacy_pair_inference", "water_raw": {"away_water": 2.014, "home_water": 1.81}} |
| 大小球 | {"format": "decimal", "line": 2.25, "over": 1.954, "source_water_format": "decimal", "under": 1.83, "water_companies": ["澳门彩票", "Bet365", "伟德", "香港马会", "利记"], "water_format_source": "legacy_pair_inference", "water_raw": {"over": 1.954, "under": 1.83}} | {"format": "decimal", "line": 2.25, "over": 1.926, "source_water_format": "decimal", "under": 1.864, "water_companies": ["澳门彩票", "Bet365", "伟德", "香港马会", "利记"], "water_format_source": "legacy_pair_inference", "water_raw": {"over": 1.926, "under": 1.864}} |

凯利初始：{"away": 0.9185, "draw": 0.9219, "home": 0.9427}；即时：{"away": 0.9519, "draw": 0.9365, "home": 0.9427}。各公司凯利数值保留在逐场原始证据中。

变盘审计：优势方去抽水概率变化+2.28个百分点；亚盘-0.25→-0.25；大小球2.25→2.25。同公司欧赔初即配对0家。这只是初即端点对比，不冒称资金成交轨迹。

球队状态（近5场，目标北京日排除）：

| 队伍 | 近期xG/xGA | 进/失球 | 对手校正净xG | 近期样本 |
|---|---|---|---|---|
| 拉科鲁尼亚 | 1.42/1.03 | 0.80/1.40 | +0.24 | 5 |
| 奥萨苏纳 | 1.44/1.86 | 1.00/2.40 | -0.54 | 5 |

比分参考（独立Poisson状态诊断，未获联合比分资格）：1-1 13.2%、0-1 11.4%、1-0 11.3%。
大小球仅展示真实盘口，当前组合没有独立认证的OU投注输出。

历史依据：联赛独立训练、历史交锋内容与滚动状态按已有FotMob球队ID取窗口；本路由没有消费RAG回忆，不伪造相似盘案例。本次不包含已冻结的完整首发伤停或欧战全负荷，临场这些变量仍需复核。

冻结时间：2026-11-02T21:20:12.051141+08:00；盘口采集时间：2026-11-02T21:18:13。回执：1a81fe3c-43db-45a9-b921-028286f6c1bb。[逐场原始证据](1335572.evidence.json)。

## 洛里昂 vs 布雷斯特 · 03:45

澳客MatchID：1328565。

**风险提示**：三项概率接近，胜平负单选把握低；独立Poisson基本面诊断与组合方向背离；平局是重要保护方向。

模型：fixed_league_market_143_candidate_v1，真实三盘训练43场；市场结论：主胜；组合结论：主胜。独立xG分布仅为状态诊断，不作为另一个已上线模型。
基本面诊断主/平/客：33.38% / 29.81% / 36.81%。
应对策略：主胜/平局保护，单选把握低，优先观望。

| 市场 | 初盘 | 最新盘 |
|---|---|---|
| 欧赔 | {"away": 2.6496, "draw": 3.3588, "home": 2.5328} | {"away": 2.9844, "draw": 3.2196, "home": 2.4184} |
| 亚值 | {"away_water": 1.9325, "format": "decimal", "handicap": 0, "handicap_text": "平手", "handicap_value": 0, "home_water": 1.89, "source_water_format": "decimal", "water_companies": ["Bet365", "皇冠", "伟德", "利记"], "water_format_source": "legacy_pair_inference", "water_raw": {"away_water": 1.9325, "home_water": 1.89}} | {"away_water": 1.7875, "format": "decimal", "handicap": -0.25, "handicap_text": "平/半", "handicap_value": -0.25, "home_water": 2.0525, "source_water_format": "decimal", "water_companies": ["Bet365", "皇冠", "伟德", "利记"], "water_format_source": "legacy_pair_inference", "water_raw": {"away_water": 1.7875, "home_water": 2.0525}} |
| 大小球 | {"format": "decimal", "line": 2.5, "over": 1.8975, "source_water_format": "decimal", "under": 1.88, "water_companies": ["皇冠", "伟德", "香港马会", "利记"], "water_format_source": "legacy_pair_inference", "water_raw": {"over": 1.8975, "under": 1.88}} | {"format": "decimal", "line": 2.5, "over": 2.075, "source_water_format": "decimal", "under": 1.73, "water_companies": ["皇冠", "伟德", "香港马会", "利记"], "water_format_source": "legacy_pair_inference", "water_raw": {"over": 2.075, "under": 1.73}} |

凯利初始：{"away": 0.9376, "draw": 0.9324, "home": 0.9272}；即时：{"away": 0.9416, "draw": 0.9488, "home": 0.9448}。各公司凯利数值保留在逐场原始证据中。

变盘审计：优势方去抽水概率变化+2.24个百分点；亚盘0.0→-0.25；大小球2.5→2.5。同公司欧赔初即配对0家。这只是初即端点对比，不冒称资金成交轨迹。

球队状态（近5场，目标北京日排除）：

| 队伍 | 近期xG/xGA | 进/失球 | 对手校正净xG | 近期样本 |
|---|---|---|---|---|
| 洛里昂 | 0.95/0.88 | 1.00/0.80 | +0.01 | 5 |
| 布雷斯特 | 1.75/1.20 | 1.60/1.40 | +0.48 | 5 |

比分参考（独立Poisson状态诊断，未获联合比分资格）：0-1 14.6%、1-1 11.9%、0-2 11.2%。
大小球仅展示真实盘口，当前组合没有独立认证的OU投注输出。

历史依据：联赛独立训练、历史交锋内容与滚动状态按已有FotMob球队ID取窗口；本路由没有消费RAG回忆，不伪造相似盘案例。本次不包含已冻结的完整首发伤停或欧战全负荷，临场这些变量仍需复核。

冻结时间：2026-11-02T21:11:37.550166+08:00；盘口采集时间：2026-11-02T21:09:50。回执：b15efdc6-1eba-448e-bdee-2ca6195be12c。[逐场原始证据](1328565.evidence.json)。

## 纽卡斯尔联 vs 埃弗顿 · 04:00

澳客MatchID：1331856。

**风险提示**：三项概率接近，胜平负单选把握低；独立Poisson基本面诊断与组合方向背离。

模型：fixed_league_market_143_candidate_v1，真实三盘训练50场；市场结论：主胜；组合结论：主胜。独立xG分布仅为状态诊断，不作为另一个已上线模型。
基本面诊断主/平/客：33.44% / 25.54% / 41.02%。
应对策略：主胜略优，另两项均需保护，优先观望。

| 市场 | 初盘 | 最新盘 |
|---|---|---|
| 欧赔 | {"away": 3.0269, "draw": 3.5619, "home": 2.1638} | {"away": 3.2269, "draw": 3.5335, "home": 2.1392} |
| 亚值 | {"away_water": 1.92, "format": "decimal", "handicap": -0.25, "handicap_text": "平/半", "handicap_value": -0.25, "home_water": 1.8886, "source_water_format": "decimal", "water_companies": ["澳门彩票", "Bet365", "皇冠", "伟德", "香港马会", "利记", "10bet"], "water_format_source": "legacy_pair_inference", "water_raw": {"away_water": 1.92, "home_water": 1.8886}} | {"away_water": 1.9514, "format": "decimal", "handicap": -0.25, "handicap_text": "平/半", "handicap_value": -0.25, "home_water": 1.8686, "source_water_format": "decimal", "water_companies": ["澳门彩票", "Bet365", "皇冠", "伟德", "香港马会", "利记", "10bet"], "water_format_source": "legacy_pair_inference", "water_raw": {"away_water": 1.9514, "home_water": 1.8686}} |
| 大小球 | {"format": "decimal", "line": 2.75, "over": 1.864, "source_water_format": "decimal", "under": 1.928, "water_companies": ["澳门彩票", "Bet365", "香港马会", "利记", "10bet"], "water_format_source": "legacy_pair_inference", "water_raw": {"over": 1.864, "under": 1.928}} | {"format": "decimal", "line": 2.75, "over": 1.876, "source_water_format": "decimal", "under": 1.928, "water_companies": ["澳门彩票", "Bet365", "香港马会", "利记", "10bet"], "water_format_source": "legacy_pair_inference", "water_raw": {"over": 1.876, "under": 1.928}} |

凯利初始：{"away": 0.9312, "draw": 0.9319, "home": 0.9312}；即时：{"away": 0.9504, "draw": 0.9462, "home": 0.9365}。各公司凯利数值保留在逐场原始证据中。

变盘审计：优势方去抽水概率变化+0.96个百分点；亚盘-0.25→-0.25；大小球2.75→2.75。同公司欧赔初即配对0家。这只是初即端点对比，不冒称资金成交轨迹。

球队状态（近5场，目标北京日排除）：

| 队伍 | 近期xG/xGA | 进/失球 | 对手校正净xG | 近期样本 |
|---|---|---|---|---|
| 纽卡斯尔联 | 1.22/1.64 | 1.20/2.00 | -0.70 | 5 |
| 埃弗顿 | 1.22/1.38 | 0.60/1.20 | -0.11 | 5 |

比分参考（独立Poisson状态诊断，未获联合比分资格）：1-1 11.2%、0-1 10.0%、1-2 9.7%。
大小球仅展示真实盘口，当前组合没有独立认证的OU投注输出。

历史依据：联赛独立训练、历史交锋内容与滚动状态按已有FotMob球队ID取窗口；本路由没有消费RAG回忆，不伪造相似盘案例。本次不包含已冻结的完整首发伤停或欧战全负荷，临场这些变量仍需复核。

冻结时间：2026-11-02T21:17:58.124094+08:00；盘口采集时间：2026-11-02T21:16:10。回执：575d6429-2c35-455f-a607-c2a27f383f33。[逐场原始证据](1331856.evidence.json)。

## 亚特兰大 vs 帕尔马 · 03:45

澳客MatchID：1328150。

**风险提示**：当前未触发强背离标记，仍有赛果不确定性。

模型：fixed_league_market_143_candidate_v1，真实三盘训练59场；市场结论：主胜；组合结论：主胜。独立xG分布仅为状态诊断，不作为另一个已上线模型。
基本面诊断主/平/客：49.36% / 23.99% / 26.65%。
应对策略：主胜为首选；临场复核三盘及首发再决定。

| 市场 | 初盘 | 最新盘 |
|---|---|---|
| 欧赔 | {"away": 7.0115, "draw": 4.5385, "home": 1.4223} | {"away": 5.9538, "draw": 4.5435, "home": 1.4881} |
| 亚值 | {"away_water": 1.9, "format": "decimal", "handicap": -1.5, "handicap_text": "球半", "handicap_value": -1.5, "home_water": 1.9, "source_water_format": "decimal", "water_companies": ["Bet365", "10bet"], "water_format_source": "legacy_pair_inference", "water_raw": {"away_water": 1.9, "home_water": 1.9}} | {"away_water": 2.025, "format": "decimal", "handicap": -1, "handicap_text": "一球", "handicap_value": -1, "home_water": 1.785, "source_water_format": "decimal", "water_companies": ["Bet365", "10bet"], "water_format_source": "legacy_pair_inference", "water_raw": {"away_water": 2.025, "home_water": 1.785}} |
| 大小球 | {"format": "decimal", "line": 2.75, "over": 1.9467, "source_water_format": "decimal", "under": 1.9067, "water_companies": ["澳门彩票", "皇冠", "利记"], "water_format_source": "legacy_pair_inference", "water_raw": {"over": 1.9467, "under": 1.9067}} | {"format": "decimal", "line": 3, "over": 1.9133, "source_water_format": "decimal", "under": 1.9533, "water_companies": ["澳门彩票", "皇冠", "利记"], "water_format_source": "legacy_pair_inference", "water_raw": {"over": 1.9133, "under": 1.9533}} |

凯利初始：{"away": 0.9469, "draw": 0.9281, "home": 0.935}；即时：{"away": 0.9535, "draw": 0.9488, "home": 0.94}。各公司凯利数值保留在逐场原始证据中。

变盘审计：优势方去抽水概率变化-2.97个百分点；亚盘-1.5→-1.0；大小球2.75→3.0。同公司欧赔初即配对0家。这只是初即端点对比，不冒称资金成交轨迹。

球队状态（近5场，目标北京日排除）：

| 队伍 | 近期xG/xGA | 进/失球 | 对手校正净xG | 近期样本 |
|---|---|---|---|---|
| 亚特兰大 | 1.88/1.97 | 2.20/2.40 | -0.04 | 5 |
| 帕尔马 | 0.90/1.56 | 0.60/1.80 | -0.63 | 5 |

比分参考（独立Poisson状态诊断，未获联合比分资格）：1-0 10.6%、2-0 10.4%、1-1 10.1%。
大小球仅展示真实盘口，当前组合没有独立认证的OU投注输出。

历史依据：联赛独立训练、历史交锋内容与滚动状态按已有FotMob球队ID取窗口；本路由没有消费RAG回忆，不伪造相似盘案例。本次不包含已冻结的完整首发伤停或欧战全负荷，临场这些变量仍需复核。

冻结时间：2026-11-02T21:09:33.454460+08:00；盘口采集时间：2026-11-02T21:07:44。回执：6bdca4d1-53b0-43da-8c8c-cf410540caaa。[逐场原始证据](1328150.evidence.json)。

## 核验

88个日期折、257场原组合配方核验；新目标特征提取另做257场原文重算核验。身份/发布边界56项、实时刷新/三盘/FotMob37项通过；完整回归1861项通过（跳过1项），耗时452.6秒。所有今晚候选均未写入正式MEMORY/RAG或官方准确率，未发送飞书消息。
