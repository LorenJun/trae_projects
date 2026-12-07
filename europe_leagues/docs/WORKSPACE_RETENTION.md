# 工作区文件保留与整理

2026-11-05。应用根为 `europe_leagues/`，工作区根为其父目录。
本页负责文件生命周期；预测流程见 [PREDICTION_FLOW_CURRENT](PREDICTION_FLOW_CURRENT.md)，
逐文件源码职责见 [SOURCE_INVENTORY](SOURCE_INVENTORY.md)。

## 必须保留

| 流程 | 文件或目录 | 保留原因 |
|---|---|---|
| CLI 与 API | `prediction_system.py`、`app/` | 兼容发现、42个正式命令及本地API实现 |
| 预测编排 | `domain/predictor.py`、`enhanced_prediction_workflow.py`、`domain/inference*.py`、`domain/inference_rules/`、`domain/postprocess*` | 正式推理、后验账本、校准与结果装配 |
| 当前方向与三轴候选 | `domain/league_market_runtime.py`、`league_score_runtime.py`、`league_totals_runtime.py`、`league_clean_shot_runtime.py`、`league_trial_*` | 当前选定方向、比分、大小球、英超清洗层及冻结交付 |
| 对子与欧亚联动 | `domain/paired_odds.py`、`paired_asian.py`、`paired_odds_trial.py` | 已启用的概率调权、风险提示和不可变回执；文件整理不改变策略 |
| 比赛定位与采集 | `collectors/`、`okooo_*.py`、`runtime/browser.py`、`runtime/match_ids.py` | SFC固定期号、MatchID、三盘、首发与历史来源 |
| 14场 | `domain/fourteen_issue*`、`send_fourteen_issue_card.py`、对应技能 | 正式/专项分支、累计期号归档及公共输出 |
| 输出 | `presentation/`、`feishu_*.py`、`send_*.py`、页面构建脚本 | CLI、网页、飞书与归档保持同份诊断 |
| 赛后闭环 | `result_manager*.py`、`storage/`、`runtime/result_sync.py`、`harness/`、复盘构建脚本 | SoT、赛果回填、准确率、RAG和证据闭环 |
| 配置与模型资产 | `config/`、`models/`、实际路由引用的工作区训练/研究目录 | 源码研究模块可能被当前模型导入；输入路径和散列不能按文件年龄删除 |
| 事实数据 | 各联赛 `teams_*.md`、`players/`、历史原文、盘口快照、`.okooo-scraper/`、`data/`、RAG | 真实历史、当前赛程、预测归档与可复算依据 |
| 不可变证据 | `.okooo-scraper/runtime/v2_records.sqlite3`及WAL/SHM、冻结内容对象 | 追加账本、模型路由、回执和原文，不能当缓存清空 |
| 最新统计指针 | `runtime/latest_accuracy_source.json`及所指批次 | 待完成仍保留，不改指针去读取成绩更好的旧报告 |
| 源码验证 | 全部 `test_*.py`、源码登记及结构审计脚本 | 未跟踪文件、研究用途或没有直接调用者不等于临时文件 |
| 工作区支持 | `agent_runtime_registry.py`、`agents/`、依赖清单、`.trae/skills/`、shell入口 | 应用根的外部依赖与技能/调度调用 |
| 本地环境 | `.venv/`、`.browser/`、`node_modules/`、本地工具配置、凭据与浏览器profile | 是本机运行资产；不混入Git，也不凭本次报告删除 |

源码的590项研究职责包含当前模型复用的训练与数学实现，不能整目录删除。
未证实的外部调用、动态路径或用途归入保留，不用“没有导入”作为删除证明。
`stock_digest/`属于独立工作，不在足球项目清理范围内。

## 可从根目录归档的内容

已完成、带日期的研究报告、诊断图片、审计输出及没有外部机器引用的输出目录，
统一放入 `_research_archive/` 下本次整理子目录，保留逐字节内容和SHA256清单。
当前运行、候选重启用、技能或launchd实际消费的资产继续保留在原位置。
仅被旧研究程序或历史清单引用的文档，可以把原件移入集中归档；
若引用路径已被冻结，旧位置保留指向归档原件的相对符号链接。
不得改写冻结源码、清单或账本的散列来适配移动。
当天正在查看的报告及本次最终整理交付保留工作区根。
整理同时核对活动Markdown中的本地链接；历史正文不改写成当前规则。
归档目录提供仍保留资源的相对链接桥接，避免归档后的相对图片和文档链接失效。
移动不是删除，不把归档的历史试验结果升级为正式准确率。

2026-11-05追加整理将117份 `change_direction*.md` 分为历史证据依赖，
其中56份实验预登记、61份方法和阶段记录，原件集中放入
[_research_archive/change_direction_20261105](../../_research_archive/change_direction_20261105/INDEX.md)。
审查了当前13条方向、比分、大小球及英超联合路由的33项直接依赖，
以及当前候选重启用所读取的清单；本批文档没有命中这些当前依赖。
旧根位置仅为兼容链接。工作区 `.vscode/settings.json` 按具体名称隐藏这些链接，
不隐藏归档原件或当前模型资产；撤销相应 `files.exclude` 项即可重新显示。
逐文件新位置、原SHA256、旧引用来源和验证结果见
[追加迁移清单](../../_research_archive/change_direction_20261105/manifest.json)。
历史正文内的冻结链接保持原文；归档导航使用新位置。
旧总报告原有失效链接所对应的证据从旧压缩归档选择性展开，
集中放在本批 `referenced_evidence/`；新导航见
[历史引用的新位置](../../_research_archive/change_direction_20261105/REFERENCES.md)。
保留旧压缩包原样，不从失败实验的同名文件中猜测或替换证据。
本批及维护导航最终核验1078处本地链接全部可读；
恢复的363个证据目标通过SHA256复核，文件树规则只覆盖466个根目录兼容链接。

## 可删除的内容

可删除核对范围内的 `__pycache__/`、`.pyc`、`.pyo`和`.DS_Store`等可再生成产物，
以及用户授权清理、已被当前契约覆盖且无运行、冻结或复算依赖的旧阶段Markdown。
不清理虚拟环境、浏览器安装/profile、其他工具配置或正在使用的锁文件。
已被证据清单引用的运行日志保留；无外部引用的历史日志可归档。
失败采集原文、抓取失败记录、真实盘口、训练行和冻结对象均不归入临时垃圾。

当前追加账本体积较大，历史 `run_snapshot`占主要部分。
本次保留账本原样；数据库压缩/迁移需要按不可变散列链与恢复流程另行实施，
不通过删除历史记录来节省空间。

## 文档更新与执行边界

当前状态集中维护于 [PROJECT_STATE_CURRENT](PROJECT_STATE_CURRENT.md)及同名JSON快照，
14场目录用 [README](../fourteen_matches/README.md)指向最新批次；旧报告与冻结原文保留原位。
入口说明更新不覆盖旧预测或改写历史清单，状态快照明确来源与核对时点。

入口文档统一指向本页、当前预测流程、源码索引和当前准入口径。
对子调权的当前回溯尚未证明整体提升，详细状态见 [PAIRED_ODDS_RUNTIME](PAIRED_ODDS_RUNTIME.md)。
历史强制翻转只是测试，不改变已启用规则；清理文件也不重绑模型或发送外部通知。
生产资格和用户授权的小样本候选交付继续分开显示。

未来产物默认写入各批次目录或 `_research_archive/`，用户明确需要的最终报告保存工作区根；
脚本与调试中间件写临时目录，完成后删除。不要重新把阶段性JSON、日志和图片平铺根目录。

2026-11-07用户明确要求清理不必要的生成Markdown。本次将近期两批的20份阶段报告
压缩留存原文和SHA256后删除分散文件，保留总报告、最终验收、真实预测、业务口径和
实验预登记及其引用依赖。当前文档与状态指针改用保留入口；历史证据清单保持原文，
删除文件的原目录与文件名可在 `_research_archive/markdown_reports_20261107.zip` 中定位。
同一批次后续优先更新总报告与最终验收，不再为每个接线步骤新增Markdown；
真实预测归档、预登记及模型实际依赖不适用此精简规则。

2026-11-09继续精简：14份已完成对话阶段报告迁入
`_research_archive/conversation_conclusions_20261109/`，根目录MD原件由84份减至70份。
旧位置保留相对兼容链接并逐项隐藏，冻结证据清单和报告原文不改写；
归档正文的相对资源链接通过桥接保持可读，同时恢复旧后验报告的证据目录链接。
根与应用目录的26158期采集报告经SHA256确认完全相同，根目录保留唯一原件，
应用目录副本替换为兼容链接并隐藏。150份测试源码保持原样。
逐文件散列、86处报告链接与迁移结果见
[本批清单](../../_research_archive/conversation_conclusions_20261109/manifest.json)。
最新临场总验收、展示一致性报告及真实预测/盘口/赛果/冻结证据继续保留。

2026-11-09按用户要求实际删除三份旧阶段说明：
`docs/score_template_schema_applicability.md`、
`docs/league_strategy_rollout_status.md`、
`docs/serie_a_away_big_score_tail_summary.md`。
这三份分别记录旧模板实验、旧迁移停点和意甲尾部调参建议；
全工作区文本引用仅来自使用指南、导航和历史市场总览，没有命中源码、配置或证据清单。
对应入口已清理，当前执行统一指向比分路由、联合交付契约与项目状态；
不再保留兼容链接。各联赛历史分桶、原始样本与154份旧回执复算依赖继续保留。

## 验证与索引

从应用根执行：

```bash
../.venv/bin/python3 -B scripts/check_source_layout.py
../.venv/bin/python3 -B scripts/check_source_layout.py --launchagents "$HOME/Library/LaunchAgents"
../.venv/bin/python3 -B app/cli.py automatic-candidate-delivery-status --json
```

以上检查用于读取结构和当前状态，不抓取盘口、不跑新预测、不发送飞书。
本次逐项保留/归档/删除及链接变更记录见工作区根
`workspace_cleanup_20261105.json`与`workspace_cleanup_20261105.md`。
