# FotMob 五联赛历史 xG 获取验证（2026-11-02）

## 验证范围与方法

验证当前网络下的公开联赛与比赛 HTML，不调用需认证接口，不绕过访问验证。按固定规则抽查英超、西甲、意甲、德甲、法甲的 2026/2027、2025/2026、2024/2025；每个联赛赛季选择首场与末场已完赛、非取消、非判罚比赛。季节选择参数由浏览器实际选择历史赛季后确认，未凭空推断。

赛程数量是联赛页列出的比赛数；比赛级 xG 仅验证抽查场次，不能将赛程数量当成已取得 xG 的分母。

## 验证结果

读取 15 个联赛赛季页面、30 场比赛页面；30 场同时通过双方 xG 数值有效性与比赛身份检查；目标抽查 30 场，尚未通过或未取得 0 场。初次记录 2 项读取超时，规范 MatchID URL 复查新记录 0 项错误。

|联赛|赛季|列出赛程|已完赛赛程|抽查|xG 与身份通过|
|---|---|---:|---:|---:|---:|
|英超|2026/2027|380|89|2|2|
|英超|2025/2026|380|380|2|2|
|英超|2024/2025|380|380|2|2|
|西甲|2026/2027|380|108|2|2|
|西甲|2025/2026|380|380|2|2|
|西甲|2024/2025|380|380|2|2|
|意甲|2026/2027|380|98|2|2|
|意甲|2025/2026|380|380|2|2|
|意甲|2024/2025|380|380|2|2|
|德甲|2026/2027|306|72|2|2|
|德甲|2025/2026|306|306|2|2|
|德甲|2024/2025|306|305|2|2|
|法甲|2026/2027|306|80|2|2|
|法甲|2025/2026|306|306|2|2|
|法甲|2024/2025|306|306|2|2|

## 比赛样本与来源

|联赛|赛季|比赛|比分|主/客 xG|原始页面|
|---|---|---|---|---|---|
|英超|2026/2027|Arsenal vs Coventry City|3 - 0|['1.88', '0.20']|[比赛 5795363](https://www.fotmob.com/matches/coventry-city-vs-arsenal/2tttz6#5795363)|
|英超|2026/2027|Liverpool vs Arsenal|0 - 1|['1.05', '0.96']|[比赛 5795501](https://www.fotmob.com/matches/liverpool-vs-arsenal/2tmaz7#5795501)|
|英超|2025/2026|West Ham United vs Leeds United|3 - 0|['2.61', '1.59']|[比赛 4813754](https://www.fotmob.com/matches/leeds-united-vs-west-ham-united/2f8a75#4813754)|
|西甲|2026/2027|Deportivo Alavés vs Getafe|3 - 0|['1.93', '0.24']|[比赛 5868011](https://www.fotmob.com/matches/getafe-vs-deportivo-alaves/2qawwk#5868011)|
|意甲|2026/2027|Inter vs Monza|4 - 1|['1.05', '1.23']|[比赛 5749645](https://www.fotmob.com/matches/monza-vs-inter/1w8tzq#5749645)|
|意甲|2026/2027|Juventus vs Napoli|2 - 0|['0.79', '0.52']|[比赛 5749735](https://www.fotmob.com/matches/napoli-vs-juventus/388ur9#5749735)|
|德甲|2026/2027|Bayern München vs VfB Stuttgart|5 - 1|['4.06', '0.79']|[比赛 5881143](https://www.fotmob.com/matches/bayern-munchen-vs-vfb-stuttgart/3c6nc5#5881143)|
|法甲|2026/2027|Marseille vs Strasbourg|4 - 0|['1.86', '0.18']|[比赛 5802905](https://www.fotmob.com/matches/marseille-vs-strasbourg/2t8gik#5802905)|
|法甲|2026/2027|Marseille vs Toulouse|2 - 0|['1.29', '1.90']|[比赛 5802977](https://www.fotmob.com/matches/marseille-vs-toulouse/2u9b78#5802977)|
|英超|2025/2026|Liverpool vs AFC Bournemouth|4 - 2|['2.21', '1.70']|[比赛 4813374](https://www.fotmob.com/match/4813374)|
|英超|2024/2025|Manchester United vs Fulham|1 - 0|['2.43', '0.44']|[比赛 4506263](https://www.fotmob.com/match/4506263)|
|英超|2024/2025|Wolverhampton Wanderers vs Brentford|1 - 1|['1.04', '1.43']|[比赛 4506602](https://www.fotmob.com/match/4506602)|
|西甲|2026/2027|Athletic Club vs Real Sociedad|2 - 1|['3.08', '1.15']|[比赛 5868111](https://www.fotmob.com/match/5868111)|
|西甲|2025/2026|Girona vs Rayo Vallecano|1 - 3|['0.56', '3.43']|[比赛 4837112](https://www.fotmob.com/match/4837112)|
|西甲|2025/2026|Villarreal vs Atletico Madrid|5 - 1|['2.48', '1.16']|[比赛 4837487](https://www.fotmob.com/match/4837487)|
|西甲|2024/2025|Athletic Club vs Getafe|1 - 1|['0.33', '0.84']|[比赛 4506745](https://www.fotmob.com/match/4506745)|
|西甲|2024/2025|Athletic Club vs Barcelona|0 - 3|['1.21', '3.51']|[比赛 4507126](https://www.fotmob.com/match/4507126)|
|意甲|2025/2026|Genoa vs Lecce|0 - 0|['0.50', '0.37']|[比赛 4803040](https://www.fotmob.com/match/4803040)|
|意甲|2025/2026|Torino vs Juventus|2 - 2|['0.85', '1.92']|[比赛 4803416](https://www.fotmob.com/match/4803416)|
|意甲|2024/2025|Genoa vs Inter|2 - 2|['2.11', '1.96']|[比赛 4535247](https://www.fotmob.com/match/4535247)|
|意甲|2024/2025|Venezia vs Juventus|2 - 3|['0.88', '1.96']|[比赛 4535611](https://www.fotmob.com/match/4535611)|
|德甲|2026/2027|Eintracht Frankfurt vs Hamburger SV|3 - 1|['1.95', '1.06']|[比赛 5881210](https://www.fotmob.com/match/5881210)|
|德甲|2025/2026|Bayern München vs RB Leipzig|6 - 0|['1.72', '0.54']|[比赛 4824901](https://www.fotmob.com/match/4824901)|
|德甲|2025/2026|Werder Bremen vs Borussia Dortmund|0 - 2|['0.49', '2.74']|[比赛 4829620](https://www.fotmob.com/match/4829620)|
|德甲|2024/2025|Borussia Mönchengladbach vs Bayer Leverkusen|2 - 3|['1.58', '2.70']|[比赛 4534540](https://www.fotmob.com/match/4534540)|
|德甲|2024/2025|St. Pauli vs Bochum|0 - 2|['0.79', '1.32']|[比赛 4534845](https://www.fotmob.com/match/4534845)|
|法甲|2025/2026|Rennes vs Marseille|1 - 0|['1.47', '1.71']|[比赛 4830466](https://www.fotmob.com/match/4830466)|
|法甲|2025/2026|Strasbourg vs Monaco|5 - 4|['1.50', '1.13']|[比赛 4830763](https://www.fotmob.com/match/4830763)|
|法甲|2024/2025|Le Havre vs Paris Saint-Germain|1 - 4|['0.21', '2.87']|[比赛 4513014](https://www.fotmob.com/match/4513014)|
|法甲|2024/2025|Paris Saint-Germain vs Auxerre|3 - 1|['3.11', '0.63']|[比赛 4513025](https://www.fotmob.com/match/4513025)|

## 身份与原文核验

逐场以赛程页为基准，校验比赛 ID、联赛 ID、主客队 ID 顺序、同源 UTC 开球时间、比分与完赛状态。主客顺序读取结构化字段；对阵 URL 可能以反向名称排列，不能用 URL 文字推断主客。

45 份原始 HTML 均重新读取并校验 SHA256 与字节数。最终采用的原文保存为 gzip；获取时点、最终 URL、HTTP 状态和散列见 evidence.json。初次被剔除的响应与错误另保留在 initial_fragment_attempts.json 及其所指原文中。

初次直接下载带 #MatchID 的对阵链接，仅 9/30 通过；其余部分串场或超时。# 片段不随 HTTP 请求发送，服务端可能返回其他同对阵比赛。根据来源页面 SportsEvent 的 /match/{id} URL 进行限定复查，恢复 21 场。这属于请求定位修正，未改动球队、比分、xG 或比赛日期。

射门级 xG 求和复核：21/30 与球队总 xG 在 0.015 容差内一致。未一致的样本保留原结果，未修改来源数据；详见 integrity_audit.json。

浏览器实读阿森纳 vs 考文垂（5795363）的 xG 为 1.88/0.20；另实读 2025/2026 巴塞罗那 vs 皇家马德里（4837452）的 xG 为 1.01/0.85。页面显示与结构化字段的交叉核对属于同源一致性验证，不冒称独立数据源补证。

## 接入条件与实际限制

本次证明抽查范围内可获取历史比赛级 xG。未验证所有完赛比赛的 xG 完整率、2010/2011 起每个赛季的 xG 覆盖、长期接口稳定性或正式批量服务权限。历史赛季下拉列表存在，不等于这些赛季全部有 xG。

FotMob 实际页面页脚声明：“The use of automatic services (robots, crawler, indexing etc.) as well as other methods for systematic or regular use is not permitted.”该声明限制将公开页面直接用作长期定时或全量自动采集源；需要联系提供方获取许可或授权数据入口。本次仅有限样本验证，没有接入生产调度。

现有方向模型的 refresh_history、source_facts 和 native_team_ids 使用 Understat 来源与 ID。FotMob 队伍 ID、xG 与原文不能伪装为 Understat；应新增来源适配、显式球队绑定、来源独立历史窗口、重新训练与逐日验证。不得直接混合两站 xG 序列或复用旧模型资格。

本次获取时点是历史数据现在可用的证据，不证明历史赛前曾可用；回溯研究仍严格排除目标北京比赛日当天记录。比分为同源报告值，未宣称独立 90 分钟证明。生产代码、数据账本与模型路由均未改动。

## 错误明细

初次超时（复查结果以最终样本为准）：
```json
[
  {
    "url": "https://www.fotmob.com/matches/athletic-club-vs-real-sociedad/2cs4ea#5868111",
    "error": "The read operation timed out"
  },
  {
    "url": "https://www.fotmob.com/matches/hamburger-sv-vs-eintracht-frankfurt/36dd0a#5881210",
    "error": "The read operation timed out"
  }
]
```

规范 URL 复查错误：
```json
[]
```

## 支持文件

- evidence.json：逐场提取、来源及原文散列。
- samples.csv：可筛选的比赛、比分和双方 xG 样本。
- integrity_audit.json：原文散列与射门 xG 求和核验。
- browser_checks.json：浏览器历史赛季及 xG 实读记录。
- initial_fragment_attempts.json：初次串场/超时证据，禁止作为正确比赛样本。
- league_*.html.gz / match_*.html.gz：来源原文证据。
