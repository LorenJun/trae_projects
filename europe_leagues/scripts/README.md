# Scripts Index

这个目录承接执行脚本；七份历史研究实现已迁到 `research/`，原路径保留兼容入口。

职责与入口统一在 [源码归属契约](../docs/SOURCE_LAYOUT.md)；本页只保留常用操作。
工作区报告与运行产物的整理口径见 [文件保留规则](../docs/WORKSPACE_RETENTION.md)。
所有源码逐项索引见 [SOURCE_INVENTORY](../docs/SOURCE_INVENTORY.md)，
包含研究、维护、库内示例和外发脚本，不能因为有 `main` 就视为正式预测入口。

## 结构维护

- `../.venv/bin/python3 -B scripts/check_source_layout.py`：只读核对归属、索引、入口及声明调用的静态路线。
- 新源码先更新 `config/source_layout.json` 对应分组，再运行同一命令加 `--update` 重建索引。
- `--git-status` 展示当前未跟踪非测试源码；`--launchagents "$HOME/Library/LaunchAgents"` 只读核对本机三个调度目标。
- 新脚本进入本目录；未知目录、根模块或无法唯一归类的脚本使检查失败，禁止默默忽略。
- `../.venv/bin/python3 -B scripts/audit_source_checkout.py --install-core --output ../source_checkout_validation_new`：
  复制完整源码与支持文件到临时根，用锁定核心依赖验证入口和全量 unittest；
  不共享现有 site-packages，证据持久保存，临时源码与测试派生物统一清理。
  输出须为新目录；`--entries-only` 仅验证结构与帮助入口。

## 数据库并发检查

`../.venv/bin/python3 -B scripts/audit_database_concurrency.py --output ../database_concurrency_test.json`
运行 11 个隔离场景：初始化、幂等追加、账本版本、赛果 CAS、并发导出、旧库迁移、
过期赛果、注册表回退、夜间首次预登记、跨实体快照及约 30 秒的长锁超时。
每次新建 `/tmp` 测试库并自动清理，不读取或写入在线库，也不发送外部通知。
输出路径必须为父目录已存在的新 `.json` 文件；省略 `--output` 只打印结果。

- `--workers 8` 控制正常并发场景的进程数（2–32）。
- `--case stale_result --case stale_registry` 只跑指定场景，可重复指定。
- `--skip-long-lock` 跳过长锁测试。
- `PASS` 表示保护有效，`FAIL` 表示缺陷被复现，`ERROR` 表示测试未完成；
  退出码分别为 0（全通过）、1（有缺陷）、2（执行错误或中断）。
  有缺陷返回 1 是测试正常发现问题，不能当成整套测试通过。
- 为稳定制造竞争，部分场景在读取或收尾后设置暂停钩子；实际写入仍走现有存储代码。
  测试数据固定为合成赛程和盘口，不是比赛预测或模型效果验证。
  后续重构若绕过暂停钩子，相关场景可能报 `ERROR`，应更新测试钩子后再判定修复效果。

## 历史研究实现

`research/` 已承接 `backtest_overall.py`、`backtest_score_ab.py`、`backtest_wc2022.py`、
`bundesliga_ev_backtest.py`、`bundesliga_upset_gate_ab.py`、
`diag_score_attribution.py` 和 `okooo_reliability_test.py`。
新路径与根目录旧入口均保留原参数和应用数据根；这不是正式预测或收益验收入口。
历史脚本可能读数据、改运行参数或联网，源码迁移验证不自动执行研究批次。

复盘和日报入口只承接编排与输出：近期复盘汇总函数由
`domain/recent_review.py` 提供，通用 HTML 页面和冻结预测截图卡片由
`presentation/prediction_html.py` 提供。原脚本继续导出同名函数以兼容既有调用；
领域层调用库模块，禁止反向导入这类执行脚本。

2.0 实施与真实资格见 [V2_IMPLEMENTATION_STATUS](../docs/V2_IMPLEMENTATION_STATUS.md)。
`audit_candidate_order.py --source <固定实验baseline目录> --output <新JSON>` 仅做固定历史
候选顺序敏感性诊断；不重算上游或完整保留阶段锁，不授权仲裁上线。

## 赛程更新
- 当前正式赛程/比分更新以各联赛 `teams_2026-27.md` 为 SoT（可由 `SEASON` 覆盖；世界杯固定 `teams_2026.md`）
- 单场预测后的正式写回入口是 `python3 prediction_system.py predict-match ...`（SoT 联赛完整写回，其他赛事走 `archive_only`）
- 足彩14场用 `predict-fourteen-issue --issue <期号> --issue-source sfc`；
  逐场固定不持久化，普通分支写累计Markdown，授权盘口试运行写本期Markdown/JSON和冻结证据。
  当前状态见 [PROJECT_STATE_CURRENT](../docs/PROJECT_STATE_CURRENT.md)，完整约束见
  [FOURTEEN_MARKET_TRIAL](../docs/FOURTEEN_MARKET_TRIAL.md)
- 赛后回填入口是 `python3 prediction_system.py save-result ...`、`auto-sync-results ...`、`result-sync-daemon ...`、`sync-pending-results-review ...`
- 不再引用不存在的 `update_schedules_from_500.py`

## 球员数据更新
- `python3 generate_premier_league_players_csv.py`：英超官网名单 → `premier_league_players_2026.csv`
- `python3 fill_premier_league_player_name_cn.py`：英超补常用中文名
- `python3 import_players_from_csv.py --csv premier_league_players_2026.csv --league premier_league`：导入英超 CSV → `players/*.json`
- `python3 enrich_premier_league_players_from_live_stats.py`：英超补 FPL/Understat 统计/热区
- `python3 sync_other_leagues_players_from_understat.py`：西甲/德甲/意甲/法甲用 Understat 刷新 players
- `python3 fill_other_leagues_player_name_cn_from_wikidata.py`：四联赛补 Wikidata 中文名/号码
- `python3 supplement_rosters_and_numbers_from_sofascore.py`：四联赛用 Sofascore 补齐阵容与号码
- `python3 audit_players_completeness.py`：四联赛完整性审计报告

## 记忆维护
- `python3 scripts/sync_memory_rag_explanations.py`：把 `prediction_archive.json` 中已有的 `RAG` 记忆解释回填到 `MEMORY.md` 对应预测记录

## 准确率诊断
- `../.venv/bin/python3 -B scripts/research_direction_away_diagnosis.py --source <方向跨季冻结目录> --output <新目录>`：
  从原始赛程/xG重算12项特征，只重训无阶段/赛季交互的完整三分类主方案；
  保留逐日系数相等与逐场概率相等核验。温和类别平衡、历史降权、加强L2、
  精简方向特征只作固定诊断对照，不按结果筛选生产模型。
  加`--primary-only`仅重训无交互主方案，不训练权重或精简特征诊断头。
  加`--grouped-shrink`固定比较无交互、统一L2=.15及分组L2；
  基础攻防特征L2=.15，近期/主客场变化、转化率和节奏项L2=.45，
  不添加阶段交互、不强行提高客胜概率；选项与`--primary-only`互斥。
  输出类别/赛季/联赛分布、客胜丢失和补回场次、交互项logit分解及特征相关性。
- `../.venv/bin/python3 -B scripts/verify_direction_away_diagnosis.py --source <原方向跨季冻结目录> --output <上述诊断目录>`：
  独立原始特征、逐日队列、概率、命中矩阵和客胜差异复核，
  五联赛末日各重训五个无交互制品，并给出按比赛日聚类的配对区间。
- `../.venv/bin/python3 -B scripts/research_direction_season_transfer.py --output <新目录>`：
  将本地25–26数据用于完整主胜/平局/客胜学习，五联赛独立参数，比较当季方向、
  历史降权方向与联赛内赛季进度/赛季切换交互。12项带方向攻防、转化和节奏特征；
  按北京日逐日重训，旧窗口保守排除前一日，跨季不按名称拼接球队窗口。
  三盘180场、全部260特征场与新增74场分列；历史盘口只作评价对照，不输入训练。
  历史研究不更新生产模型或准确率指针。
- `../.venv/bin/python3 -B scripts/verify_direction_season_transfer.py --source <研究目录>`：
  原始赛程/xG独立复读、特征/训练队列/三分类概率复算，五联赛各重训首末日制品，
  核对胜平负混淆矩阵，生成按比赛日聚类的配对95%区间。
- `../.venv/bin/python3 -B scripts/research_draw_season_transfer.py --output <新目录>`：
  复读本地25–26赛程和嵌入xG，研究七项赛前平局特征，并对26–27逐日扩展窗口做
  当季、历史降权、等权与开季匹配对照。旧历史缺原生ID，仅保留隔离本地同赛季键；
  不按名称猜测跨季ID，旧日期保守排除目标日前一日；三盘180场与仅特征260场分别统计。
  输出仅为历史探索，不更新生产资格。
- `../.venv/bin/python3 -B scripts/verify_draw_season_transfer.py --source <研究目录>`：
  从原始引用独立复算特征、逐场概率，核对来源散列并生成按比赛日聚类的AUC和配对区间。
- `../.venv/bin/python3 -B prediction_system.py replay-latest-accuracy --inputs <最新重抓且校验的输入文件> --output <新的复算目录>`：
  执行当前正式 CLI 的逐日历史复算，禁止网络与预测写回，保留三盘门、执行版本、
  输入指纹、联赛独立三分类影子指标和同样本配对比较；输出目录不得已存在。
  该记录仍是历史重建，不自动授予模型上线资格。
- 同一命令支持 `--disable-model <组件>`、`--disable-source <来源>`、
  `--candidate-arbitration` 做完整链研究；实际停用与候选提交保留账本证据。
  参数、概率/方向统计口径与生产边界见 [研究说明](../docs/DRAW_ABLATION_RESEARCH.md)。
- 最新展示只读取 `runtime/latest_accuracy_source.json` 指定且认证的批次，
  禁止按 `latest_code_accuracy_*` 目录名或修改时间自动选择、禁止失配回退。
  旧日期研究命令在下文仅用于复现历史实验，不是最新统计入口。
  `scripts/refetch_accuracy_cohort.py` 补抓全队列，
  `scripts/build_refetched_accuracy_inputs.py` 只从重抓原始文件构造输入，
  缺盘口阻断，赛后阵容排除，生产训练不变。
- `python3 scripts/research_draw_changes.py --source ../latest_code_accuracy_2026-10-28 --output ../draw_change_research_2026-10-28 --fetch-xg`：
  按联赛研究初终盘、真实比分与独立xG的平局增量信息；新取xG须精确匹配事实源身份与比分。
  输出为历史探索，不能据此自动改生产概率；复现时省略 `--fetch-xg` 使用本研究冻结源。
- `python3 scripts/verify_draw_research.py --source ../latest_code_accuracy_2026-10-28 --output ../draw_change_research_2026-10-28`：
  对非空验证窗口执行同日/未来标签与攻防数据扰动，核对换线水位排除及文本、网页、两类卡片、冻结归档一致性。
- OU展示份额、把握度与EV的共同结算口径见
  [OU_PROBABILITY_CONTRACT.md](../docs/OU_PROBABILITY_CONTRACT.md)；
  当前结算契约由 `test_accuracy_metrics`、`test_ou_final_decision` 和
  `test_goal_distribution_generation` 验证，旧四组实验已归档。
- `../.venv/bin/python3 -B scripts/build_evidence_daily_report.py`：生成当前推理版本的证据日报。
  默认北京时间当天截止，产物在 `.okooo-scraper/runtime/evidence_daily/`；
  `run_daily_review.sh` 已在赛果同步后自动调用。`latest_status.json` 标明本次运行成功或失败。
- `scripts/build_live_validation_report.py --output <JSON>`：从不可变台账生成逐日冻结监测；
  正式交付、内部候选和盘口试运行分账，不拟合或自动升级模型。
- `scripts/check_project_consistency.py`：默认只读核对活动文档、CLI示例、源码计数及冻结散列。
  `--update-state` 更新当前元数据；`--regression-report <JSON>` 只接受当前源码的完整成功回归。
- `scripts/run_regression.py --output <JSON>`：完整unittest及正常退出核验，保留残留线程栈；
  `audit_source_checkout.py` 已复用该runner。详细边界见
  [维护与验证链](../docs/MAINTENANCE_RELIABILITY.md)。
- `../.venv/bin/python3 -B scripts/audit_native_source_facts.py --source-report <已保存响应审计JSON> --output <原生事实审计JSON>`：
  从原始引用逐行登记并复读原生 ID、UTC、比分口径、xG与阵容缺项；
  不改源首次观察时间或提升跨源/模型资格。加 `--recover` 时 source-report
  改为原生事实审计JSON，执行所选完整闭包的隔离备份恢复。
  协议见 [NATIVE_FACT_PROTOCOL.md](../docs/NATIVE_FACT_PROTOCOL.md)。
- `python3 prediction_system.py accuracy --json`：默认读取并核验最新代码全量CLI复算，
  统一胜平负单选、前三比分和可行动OU口径；代码或输入变化即阻断展示旧数值。
- `python3 scripts/validate_league_draw_models.py --source ../latest_code_accuracy_2026-10-28 --output ../league_draw_validation_2026-10-28`：
  联赛独立、同日隔离的平局候选验证，保持影子身份。
- `../.venv/bin/python3 -B scripts/validate_draw_classifier.py --source <当前正式CLI复算目录> --inputs <audited_inputs.json.gz> --output <新的研究目录>`：
  训练独立的联赛平局/非平局二分类器（`domain/draw_classifier.py`），对照静态盘口与
  变盘、赛前比分/xG两组固定特征。不设平局概率上限，不做类别过采样。
  排除三盘不全和赛后采集样本；按整日 expanding walk-forward 训练，筛选阈值
  仅使用此前日期外预测。报告召回、精确率、AUC/AP、总命中及同场NLL/Brier，
  保留逐折参数、逐场特征与截止日模型。历史探索不能自动上线。
- `python3 prediction_system.py accuracy --diagnostics --json`：只读检查近 30 天赛前证据、模型实际 Top1/Brier/NLL、同场配对、阶段局部变化与联赛误差。
- 加 `--as-of-date YYYY-MM-DD`：读取历史并严格排除指定日及之后的比赛；该命令不拟合权重，也不执行历史重预测。
- 新预测必须保留生成／记录／开球时间和三盘门证据；缺时间的历史记录不补造赛前版本。模型调权的收益仍须联赛独立、同日隔离的 expanding walk-forward 验证。
- `train_joint_draw_models.py` 与 `validate_draw_market_model.py` 的旧 `--install` /
  `--install-bootstrap` 已停用，传入即在文件操作前拒绝。两入口只导出研究结果；
  可加 `--register-candidate` 将实际输入和结果原字节登记为不可变研究候选。
  `candidate_registration.json` 是复核引用，不能启用生产模型。候选策略始终关闭；
  历史结果、参数或配置开关不能替代 `ManifestRegistry` 的整包与真实独立验收。
- `../.venv/bin/python3 -B scripts/audit_training_candidates.py --candidate-output <研究目录> --output <审计JSON>`：
  复读已登记原文，核对导出文件、幂等候选ID、hash篡改拒绝与隔离备份恢复。
  伪LIVE激活探针只在临时库执行，恢复不覆盖正式库，审计结束清理隔离目录。
