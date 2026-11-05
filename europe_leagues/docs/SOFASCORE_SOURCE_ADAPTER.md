# Sofascore 官方原文适配

2026-10-30：API 的 403 属于访问阻断，未宣称服务端限制解除。官网赛事主文档返回
200 时，可用项目 Chrome for Testing 读取其 `script#__NEXT_DATA__` 的
`/props/pageProps/event`，取得独立的赛事身份证据。该路径不提供未取得的统计或首发。

## 原文与身份

`domain.source_capture.capture_sofascore_event_page` 保存主文档实际响应字节，
标记 `document_format=sofascore_next_data_html`；不得把提取后的 JSON 冒充网络 JSON。
只接受官网赛事路径和指定 `#id:<event_id>`，固定节点须唯一且赛事 ID 一致。
消费、原生批次复核均从原始 HTML 重算；失败响应保留原文而不授予资格。

Understat 与 Sofascore 仍须独立核对联赛、赛季、开赛时间、主客位置与状态。
Sofascore 支持 `2026/2027` 或带联赛前缀的 `26/27` 赛季名称；原生
`year` 存在时必须一致，原生赛季 ID 须为正整数。

排印别名适配只折叠大小写、空白及明确的连字符，不删除球队类别、猜缩写或翻译。
`alias_binding` 保存两源各自原名与球队 ID，消费时由两个原文重新生成并比较。
绑定嵌入身份记录，共用既有五项原文闭包，不增加可脱离原文的别名白名单。
旧身份没有此字段时仍按当前原文与规则核验。

原生同队 `shortName` 可证明 `Lyon` / `Olympique Lyonnais`、
`Marseille` / `Olympique de Marseille` 等供应商实际给出的名称。需要该字段时使用
`native_source_named_alias_v1`，保存每源球队 ID、字段、原值及 JSON pointer，
消费时重新从原文生成；不扩大静态缩写表，也不放宽时间与主客位置校验。

中文静态别名只作定位建议；`PSG`、`Paris St Germain`、中文译名不能凭静态表授予
原生身份资格。中文展示赛事与英文原生身份不得在没有额外证据时强行合并。

## 中文翻译证据

`capture_dongqiudi_team_page` 使用同一项目浏览器采集懂球帝官方球队主文档，
保存 `document_format=dongqiudi_team_html`。固定 Nuxt `teamInfo` 的 `id`、
`contentId`、`sportType=soccer`、英文名和中文名必须与 URL、唯一 DOM 名称一致。
只解析 JSON 字面量和固定函数参数绑定，不执行网站脚本。请求 ID 与原生 ID 不一致
时拒绝，不能自行添加数字前缀或猜迁移关系。

`translation_sources` 分别绑定主客两队原文。消费时从原文重新证明中文名与英文名
属于同一原生球队，再同时核对 Understat、Sofascore 的英文原名及各自球队 ID。
懂球帝只提供翻译证据，不能代替两个赛事供应商。闭包扩展为九项：身份、两源赛事响应
与原文、两队翻译响应与原文；备份与特征收据必须保留完整闭包。

既有采集入口加 `--home-translation-team-id <主队原生ID>` 和
`--away-translation-team-id <客队原生ID>` 可采集中文证据并追加身份修订、冻结。
两队参数须一起提供；旧身份、旧冻结不覆盖。本次合格中文样例为勒阿弗尔 vs
巴黎圣日耳曼（Understat 32012、Sofascore 16310993），两队懂球帝 ID 分别为
50000757、50000731。

覆盖审计通过同一解码器读取合法 SSR，独立复核身份和模型激活，分阶段展示阻断。
覆盖计数不能授予目标比赛特征合同或发布资格；中文身份通过不等于生产准入通过。

历史特征样本归属也通过两供应商原生球队 ID 核对；展示名中英文差异不会漏掉
已合格的历史样本。同名不同 ID、单源 ID 一致而另一源冲突仍须阻断。
两源 ID 均一致且每场身份独立通过时，源展示名变化不再误拒绝样本。
联赛分母保持全窗口、同赛日与完整叶校验，规范化同名仍不得绑定到不同 ID。
特征原文、执行指纹及收据按当前实现重新生成；旧候选不能直接沿用旧验收升级发布。

## 访问阻断

`SourceAccessBlocked` 对 401/403/429 保留失败引用并停止同次采集：
不换别名重搜，不继续请求阵容或后续赛事；主队阻断时停止本次客队请求。
普通请求错误记入诊断。停止状态按调用范围生效，不设永久全局封禁。

## 证据采集入口

```bash
../.venv/bin/python3 -B scripts/capture_sofascore_fixture_identity.py \
  --understat-reference <已有网络响应引用.json> \
  --understat-event-id <Understat赛事ID> \
  --url 'https://www.sofascore.com/football/match/<slug>/<code>#id:<ID>' \
  --event-id <Sofascore赛事ID> --output <新报告.json>
```

此入口采用 Understat 原生英文名生成稳定供应商身份，只追加原文、身份、赛事修订及
赛前冻结证据。开赛前后均检查时间，不生成预测、不激活模型。
今天的观察可证明今天已经取得原文，不能倒签来源发布时间或授予历史在线资格。

完赛补证使用同一入口增加 `--historical`。核验后分别以 Understat 和 Sofascore
为主来源追加 xG 与 90 分钟赛果叶，并追加历史证据冻结，不覆盖旧冻结。
该模式采用原生英文名称，不接收中文翻译参数。开球冲突拒绝身份及叶追加；
统计或比分缺证也不得追加相应叶。调用失败可能已保存原始响应与已合格的独立记录，
应复读账本诊断，不以报告文件缺失认定从未捕获。

本次真实通过样例为马赛 vs 勒阿弗尔：Understat 32007 / Sofascore 16310988，
UTC 2026-10-25 16:15，90 分钟 4–3。已重算中文目标的五项主队历史均值/样本数，
样本仅一场，不代表完整窗口或相对强度。巴黎 vs 里昂 32011 / 16310990 的开球
仍冲突；官方当前时间与 Sofascore 一致，尚无授权迁移原 Understat 时间的证据。
完整状态与证据见工作区 `production_time_mapping_2026-10-30.md`。

真实样例与验证见工作区 `sofascore_alias_repair_2026-10-30/`。
