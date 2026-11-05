# 全项目流程与文件统一整理

完成时间：2026-11-05T17:28:42.820915+08:00。本次已执行整理，未修改预测概率规则或模型路由。

根目录项目项 **540 → 403**，根目录文件 **378 → 260**。

归档 **119个根目录历史文件、18个输出目录**，共392份文件、132.36 MiB；删除79个缓存/元数据文件、1.21 MiB。归档释放根目录位置，不等于释放磁盘空间。

上述数字为首轮整理快照。后续按当前运行依赖与历史证据依赖追加整理，
将117份 `change_direction*.md` 原件集中移入
[方向研究历史证据归档](_research_archive/change_direction_20261105/INDEX.md)，
包括56份实验预登记和61份方法及阶段记录，共2.48 MiB。
旧根路径只保留兼容符号链接，并在工作区文件树中按具体名称隐藏。
当前13条模型路由的33项直接依赖、候选重启用所读取的清单未命中本批文档。
233项历史文档散列检查通过；五联赛候选交付继续为READY，路由与资格没有改变。

冻结文档正文和旧模型清单保持原文；维护导航改用归档新路径。
旧总报告中380处原有失效链接对应363个目标，已按压缩归档成员和上轮原件定位，
只展开其实际引用的357个成员（约209.62 MiB），另6个沿用上轮归档。
查看[历史引用的新位置](_research_archive/change_direction_20261105/REFERENCES.md)、
[追加迁移清单](_research_archive/change_direction_20261105/manifest.json)与
[链接修复清单](_research_archive/change_direction_20261105/link_repair_manifest.json)。
展开证据增加可浏览文件的占用，不修改或重新打包旧压缩归档；文件仍集中在归档目录。
最终验收1078处本地链接全部可读，363个恢复目标的SHA256复核通过；
文件树规则覆盖466个根目录兼容链接，核对确认没有隐藏实体运行资产。
源码归属与42个CLI入口检查通过。本次仅改文件位置、链接和维护文档，
未修改业务源码，因此没有重复模型回测或全量业务测试。

## 完整流程：哪些必须保留

采集定位 → 三盘质量门与身份/时间核对 → 联赛独立方向/比分/大小球与英超清洗层 → 后验账本及对子欧亚风险 → 冻结交付和公共呈现 → SoT/整期归档 → 赛果回填 → 复盘/RAG/准确率。nightly、prematch、review复用正式入口。

| 层级 | 保留范围 | 原因 |
|---|---|---|
| 应用与技能入口 | `europe_leagues/app/`、`prediction_system.py`、调度shell、`.trae/skills/` | 42个CLI命令、3个launchd入口与技能调用 |
| 核心预测 | `domain/`、`enhanced_prediction_workflow.py`、`ml_prediction_models.py`、`models/` | 当前模型、三轴、后验预算、风险提示与资格 |
| 采集与来源 | `collectors/`、`okooo_*.py`、浏览器/MatchID运行库、实际原文目录 | 强制最新三盘、SFC固定期号、历史特征 |
| 写回与闭环 | `storage/`、`result_manager*.py`、`runtime/`、`harness/`、事实源与RAG | 赛果、SoT、归档、准确率和可复算审计 |
| 公共输出 | `presentation/`、`feishu_*.py`、`send_*.py`、页面构建脚本 | CLI/网页/飞书/14场一致 |
| 当前模型输入 | 代码、JSON、路由账本引用的训练/研究目录 | 名称带研究也可能是真实执行依赖；保留原路径 |
| 不可变证据 | `v2_records.sqlite3`、冻结对象、快照、失败证据、模型路由 | 不清空账本、不删真实历史、不篡改散列 |
| 源码与回归 | 全部1076份登记源码，包括590项研究、137项测试 | 研究实现可能被当前模型导入；没有调用者不等于垃圾 |
| 工作区支持与环境 | `agent_runtime_registry.py`、`agents/`、依赖清单、`.venv/`、`.browser/`、本地配置 | 外部依赖与运行环境保留；`stock_digest/`不属本次范围 |

逐源码职责直接查[现有全量源码索引](europe_leagues/docs/SOURCE_INVENTORY.md)。逐根目录项的保留原因、1076份源码清单和全部归档散列保存在[JSON清单](workspace_cleanup_20261105.json)。

## 已更新与新增的文档

更新9份入口/规则文档，新增2份文件管理与归档导航。修正了过时的CLI数量、旧日期示例、已取消补证要求、强制刷新说明、对子回溯结果和一个原有失效调度链接。

- [README.md](README.md)
- [CLAUDE.md](CLAUDE.md)
- [europe_leagues/AGENTS.md](europe_leagues/AGENTS.md)
- [europe_leagues/scripts/README.md](europe_leagues/scripts/README.md)
- [europe_leagues/docs/SOURCE_LAYOUT.md](europe_leagues/docs/SOURCE_LAYOUT.md)
- [europe_leagues/docs/PREDICTION_FLOW_CURRENT.md](europe_leagues/docs/PREDICTION_FLOW_CURRENT.md)
- [europe_leagues/docs/PAIRED_ODDS_RUNTIME.md](europe_leagues/docs/PAIRED_ODDS_RUNTIME.md)
- [europe_leagues/docs/INDEX.md](europe_leagues/docs/INDEX.md)
- [europe_leagues/docs/SCHEDULER_CURRENT.md](europe_leagues/docs/SCHEDULER_CURRENT.md)
- [europe_leagues/docs/WORKSPACE_RETENTION.md](europe_leagues/docs/WORKSPACE_RETENTION.md)
- [_research_archive/INDEX.md](_research_archive/INDEX.md)

当前对子规则仍为用户授权的小样本候选调权；250场回溯没有首选提升的结论已写入运行文档。文件整理不代替撤销或放大规则的决定。

## 归档与删除策略

归档位置：[本次历史归档](_research_archive/workspace_20261105/)；历次记录统一从[归档索引](_research_archive/INDEX.md)查找。归档文件逐字节保持原文，392份SHA256复核通过。

首轮12个原本拟归档目标因历史报告相对链接而恢复原路径。
追加整理中属于方向研究的原件改为集中归档，旧路径通过符号链接继续兼容；
历史报告正文和机器证据没有改写，活动根没有重复原文副本。

删除内容仅为63个Python字节码和16个Finder元数据，清理6个缓存目录。运行锁、认证、浏览器profile、真实盘口、原文、历史数据与失败采集记录不删。

追加证据库约10.55 GB，旧run_snapshot正文约8.97 GB，是主要体积项之一。本次保留原样；不能将不可变记录当缓存删除。若以后压缩迁移，需按备份、恢复、散列链与回执验收独立实施。

## 验证结果

- 75项现有相关测试通过（4.833秒），覆盖冻结输入、14场归档、英超联合候选与对子调权。
- 1076份源码的归属与索引通过；42个CLI命令、18个登记入口、5份外部技能及3个launchd目标一致。
- 清理后五联赛候选交付均READY，资格仍为production_qualified=false。
- 当前入口与文档本地链接复查通过；历史报告通过保留路径与归档桥接继续读取。
- 未新增或修改业务源码，本次未重复全量模型回溯，也未把75项检查冒称全量回归。

## 已归档逐项清单

| 原根目录名称 | 归档位置 |
|---|---|
| accuracy_65_optimization_progress_2026-11-02.md | [查看](_research_archive/workspace_20261105/accuracy_65_optimization_progress_2026-11-02.md) |
| accuracy_gap_diagnosis_2026-11-02.md | [查看](_research_archive/workspace_20261105/accuracy_gap_diagnosis_2026-11-02.md) |
| admission_source_completion_2026-10-31.md | [查看](_research_archive/workspace_20261105/admission_source_completion_2026-10-31.md) |
| automatic_epl_clean_shot_switch_2026-11-03.json | [查看](_research_archive/workspace_20261105/automatic_epl_clean_shot_switch_2026-11-03.json) |
| automatic_epl_clean_shot_switch_2026-11-03.md | [查看](_research_archive/workspace_20261105/automatic_epl_clean_shot_switch_2026-11-03.md) |
| automatic_totals_switch_2026-11-03.json | [查看](_research_archive/workspace_20261105/automatic_totals_switch_2026-11-03.json) |
| automatic_totals_switch_2026-11-03.md | [查看](_research_archive/workspace_20261105/automatic_totals_switch_2026-11-03.md) |
| away_missed_analysis_2026-10-31.png | [查看](_research_archive/workspace_20261105/away_missed_analysis_2026-10-31.png) |
| away_missed_analysis_2026-10-31.svg | [查看](_research_archive/workspace_20261105/away_missed_analysis_2026-10-31.svg) |
| away_missed_rootcause_2026-10-31.md | [查看](_research_archive/workspace_20261105/away_missed_rootcause_2026-10-31.md) |
| change_direction_draw_auc_day_risk_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_draw_auc_day_risk_2026-11-01.md) |
| change_direction_draw_ranking_diagnostic_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_draw_ranking_diagnostic_2026-11-01.md) |
| change_direction_fixture_reference_verification_2026-11-01_results.md | [查看](_research_archive/workspace_20261105/change_direction_fixture_reference_verification_2026-11-01_results.md) |
| change_direction_round103_preregistration_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round103_preregistration_2026-11-01.md) |
| change_direction_round110_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round110_method_2026-11-01.md) |
| change_direction_round111_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round111_method_2026-11-01.md) |
| change_direction_round112_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round112_method_2026-11-01.md) |
| change_direction_round113_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round113_method_2026-11-01.md) |
| change_direction_round114_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round114_method_2026-11-01.md) |
| change_direction_round115_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round115_method_2026-11-01.md) |
| change_direction_round116_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round116_method_2026-11-01.md) |
| change_direction_round116_process_diagnostic_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round116_process_diagnostic_2026-11-01.md) |
| change_direction_round117_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round117_method_2026-11-01.md) |
| change_direction_round118_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round118_method_2026-11-01.md) |
| change_direction_round119_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round119_method_2026-11-01.md) |
| change_direction_round120_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round120_method_2026-11-01.md) |
| change_direction_round120_quadratic_comparison_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round120_quadratic_comparison_2026-11-01.md) |
| change_direction_round121_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round121_method_2026-11-01.md) |
| change_direction_round121_pressure_comparison_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round121_pressure_comparison_2026-11-01.md) |
| change_direction_round122_conversion_comparison_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round122_conversion_comparison_2026-11-01.md) |
| change_direction_round122_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round122_method_2026-11-01.md) |
| change_direction_round123_latent_comparison_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round123_latent_comparison_2026-11-01.md) |
| change_direction_round123_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round123_method_2026-11-01.md) |
| change_direction_round124_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round124_method_2026-11-01.md) |
| change_direction_round124_quadratic_comparison_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round124_quadratic_comparison_2026-11-01.md) |
| change_direction_round125_local_comparison_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round125_local_comparison_2026-11-01.md) |
| change_direction_round125_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round125_method_2026-11-01.md) |
| change_direction_round126_mass_comparison_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round126_mass_comparison_2026-11-01.md) |
| change_direction_round126_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round126_method_2026-11-01.md) |
| change_direction_round127_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round127_method_2026-11-01.md) |
| change_direction_round127_residual_comparison_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round127_residual_comparison_2026-11-01.md) |
| change_direction_round132_training_status_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round132_training_status_2026-11-01.md) |
| change_direction_round133_training_status_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round133_training_status_2026-11-01.md) |
| change_direction_round135_implementation_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round135_implementation_2026-11-01.md) |
| change_direction_round136_pool_diagnostic_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round136_pool_diagnostic_2026-11-01.md) |
| change_direction_round141_diagnostic_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round141_diagnostic_2026-11-01.md) |
| change_direction_round145_preflight_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round145_preflight_2026-11-01.md) |
| change_direction_round145_ranking_risk_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round145_ranking_risk_2026-11-01.md) |
| change_direction_round147_two_head_diagnostic_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round147_two_head_diagnostic_2026-11-01.md) |
| change_direction_round148_error_factorization_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round148_error_factorization_2026-11-01.md) |
| change_direction_round151_target_capacity_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round151_target_capacity_2026-11-01.md) |
| change_direction_round152_cache_boundary_audit_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round152_cache_boundary_audit_2026-11-01.md) |
| change_direction_round152_target_capacity_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round152_target_capacity_2026-11-01.md) |
| change_direction_round154_branch_transfer_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round154_branch_transfer_2026-11-01.md) |
| change_direction_round154_pipeline_preflight_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round154_pipeline_preflight_2026-11-01.md) |
| change_direction_round155_branch_transfer_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round155_branch_transfer_2026-11-01.md) |
| change_direction_round155_eligibility_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round155_eligibility_2026-11-01.md) |
| change_direction_round155_history_support_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round155_history_support_2026-11-01.md) |
| change_direction_round155_preflight_counter_repair_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round155_preflight_counter_repair_2026-11-01.md) |
| change_direction_round156_branch_transfer_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round156_branch_transfer_2026-11-01.md) |
| change_direction_round156_penalty_effect_diagnostic_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round156_penalty_effect_diagnostic_2026-11-01.md) |
| change_direction_round160_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round160_method_2026-11-01.md) |
| change_direction_round160_preregistration_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round160_preregistration_2026-11-01.md) |
| change_direction_round161_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round161_method_2026-11-01.md) |
| change_direction_round162_method_2026-11-01.md | [查看](_research_archive/workspace_20261105/change_direction_round162_method_2026-11-01.md) |
| chinese_alias_admission_2026-10-30.md | [查看](_research_archive/workspace_20261105/chinese_alias_admission_2026-10-30.md) |
| data_model_completion_2026-10-30.md | [查看](_research_archive/workspace_20261105/data_model_completion_2026-10-30.md) |
| direction_away_diagnosis_2026-10-31.md | [查看](_research_archive/workspace_20261105/direction_away_diagnosis_2026-10-31.md) |
| direction_formal_training_2026-10-31.md | [查看](_research_archive/workspace_20261105/direction_formal_training_2026-10-31.md) |
| direction_grouped_shrink_2026-10-31.md | [查看](_research_archive/workspace_20261105/direction_grouped_shrink_2026-10-31.md) |
| direction_grouped_shrink_training_log_2026-10-31.txt | [查看](_research_archive/workspace_20261105/direction_grouped_shrink_training_log_2026-10-31.txt) |
| direction_market_repair_2026-10-31.md | [查看](_research_archive/workspace_20261105/direction_market_repair_2026-10-31.md) |
| direction_no_interaction_revalidation_2026-10-31.md | [查看](_research_archive/workspace_20261105/direction_no_interaction_revalidation_2026-10-31.md) |
| direction_production_release_2026-10-31.md | [查看](_research_archive/workspace_20261105/direction_production_release_2026-10-31.md) |
| direction_release_regression_2026-10-31.log | [查看](_research_archive/workspace_20261105/direction_release_regression_2026-10-31.log) |
| direction_runtime_connection_2026-10-31.md | [查看](_research_archive/workspace_20261105/direction_runtime_connection_2026-10-31.md) |
| direction_season_transfer_2026-10-31.md | [查看](_research_archive/workspace_20261105/direction_season_transfer_2026-10-31.md) |
| draw_classifier_validation_2026-10-28/ | [查看](_research_archive/workspace_20261105/draw_classifier_validation_2026-10-28/) |
| draw_fusion_audit_2026-10-28/ | [查看](_research_archive/workspace_20261105/draw_fusion_audit_2026-10-28/) |
| draw_improvement_diagnosis_2026-11-01/ | [查看](_research_archive/workspace_20261105/draw_improvement_diagnosis_2026-11-01/) |
| draw_ranking_evidence_strategy_2026-10-28/ | [查看](_research_archive/workspace_20261105/draw_ranking_evidence_strategy_2026-10-28/) |
| draw_season_transfer_2026-10-31/ | [查看](_research_archive/workspace_20261105/draw_season_transfer_2026-10-31/) |
| draw_season_transfer_2026-10-31.md | [查看](_research_archive/workspace_20261105/draw_season_transfer_2026-10-31.md) |
| dynamic_strength_residual_2026-10-31.md | [查看](_research_archive/workspace_20261105/dynamic_strength_residual_2026-10-31.md) |
| eighty_exclusions_audit_2026-10-31.md | [查看](_research_archive/workspace_20261105/eighty_exclusions_audit_2026-10-31.md) |
| epl_clean_shot_runtime_audit_2026-11-03.json | [查看](_research_archive/workspace_20261105/epl_clean_shot_runtime_audit_2026-11-03.json) |
| epl_laliga_decision_strategy_2026-11-02/ | [查看](_research_archive/workspace_20261105/epl_laliga_decision_strategy_2026-11-02/) |
| epl_laliga_draw_commonality_2026-11-02.md | [查看](_research_archive/workspace_20261105/epl_laliga_draw_commonality_2026-11-02.md) |
| epl_laliga_draw_features_verified_2026-11-02/ | [查看](_research_archive/workspace_20261105/epl_laliga_draw_features_verified_2026-11-02/) |
| feature_transform_daily_2026-10-30/ | [查看](_research_archive/workspace_20261105/feature_transform_daily_2026-10-30/) |
| feature_transform_evidence_index_2026-10-30.json | [查看](_research_archive/workspace_20261105/feature_transform_evidence_index_2026-10-30.json) |
| feature_transform_repair_2026-10-30.md | [查看](_research_archive/workspace_20261105/feature_transform_repair_2026-10-30.md) |
| fixture_identity_conflict_investigation_2026-11-02.md | [查看](_research_archive/workspace_20261105/fixture_identity_conflict_investigation_2026-11-02.md) |
| fotmob_history_verification_2026-11-02/ | [查看](_research_archive/workspace_20261105/fotmob_history_verification_2026-11-02/) |
| fotmob_migration_evidence_manifest_2026-11-02.json | [查看](_research_archive/workspace_20261105/fotmob_migration_evidence_manifest_2026-11-02.json) |
| fotmob_route_switch_before_2026-11-02.json | [查看](_research_archive/workspace_20261105/fotmob_route_switch_before_2026-11-02.json) |
| fourteen_26158_refresh_20261104_165743_changes.md | [查看](_research_archive/workspace_20261105/fourteen_26158_refresh_20261104_165743_changes.md) |
| inference_mixin_repair_2026-10-30/ | [查看](_research_archive/workspace_20261105/inference_mixin_repair_2026-10-30/) |
| joint_data_improvement_2026-11-03.md | [查看](_research_archive/workspace_20261105/joint_data_improvement_2026-11-03.md) |
| joint_top1_utility_method_2026-11-02.md | [查看](_research_archive/workspace_20261105/joint_top1_utility_method_2026-11-02.md) |
| lille_lens_name_binding_2026-10-30/ | [查看](_research_archive/workspace_20261105/lille_lens_name_binding_2026-10-30/) |
| market_model_admission_repair_2026-10-31.md | [查看](_research_archive/workspace_20261105/market_model_admission_repair_2026-10-31.md) |
| model_dynamic_capture_review_2026-10-31.md | [查看](_research_archive/workspace_20261105/model_dynamic_capture_review_2026-10-31.md) |
| native_consumption_repair_2026-10-30.md | [查看](_research_archive/workspace_20261105/native_consumption_repair_2026-10-30.md) |
| native_draw_diagnosis_2026-10-31.md | [查看](_research_archive/workspace_20261105/native_draw_diagnosis_2026-10-31.md) |
| native_dynamic_capture_2026-10-31/ | [查看](_research_archive/workspace_20261105/native_dynamic_capture_2026-10-31/) |
| native_walkforward_2026-10-31.md | [查看](_research_archive/workspace_20261105/native_walkforward_2026-10-31.md) |
| okooo_405_repair_2026-10-30.md | [查看](_research_archive/workspace_20261105/okooo_405_repair_2026-10-30.md) |
| posterior_score_repair_2026-10-30/ | [查看](_research_archive/workspace_20261105/posterior_score_repair_2026-10-30/) |
| prediction_v2_boundary_regression_2026-10-29.log | [查看](_research_archive/workspace_20261105/prediction_v2_boundary_regression_2026-10-29.log) |
| prediction_v2_stability_2026-10-29.log | [查看](_research_archive/workspace_20261105/prediction_v2_stability_2026-10-29.log) |
| prematch_candidate_delivery_fix_2026-11-03.md | [查看](_research_archive/workspace_20261105/prematch_candidate_delivery_fix_2026-11-03.md) |
| prematch_failure_diagnosis_2026-11-03.md | [查看](_research_archive/workspace_20261105/prematch_failure_diagnosis_2026-11-03.md) |
| production_data_completion_2026-10-30.md | [查看](_research_archive/workspace_20261105/production_data_completion_2026-10-30.md) |
| production_time_mapping_2026-10-30/ | [查看](_research_archive/workspace_20261105/production_time_mapping_2026-10-30/) |
| score_market_optimization_2026-11-03.json | [查看](_research_archive/workspace_20261105/score_market_optimization_2026-11-03.json) |
| score_market_optimization_registration_2026-11-03.json | [查看](_research_archive/workspace_20261105/score_market_optimization_registration_2026-11-03.json) |
| score_model_switch_2026-11-03.md | [查看](_research_archive/workspace_20261105/score_model_switch_2026-11-03.md) |
| score_optimization_2026-11-03.json | [查看](_research_archive/workspace_20261105/score_optimization_2026-11-03.json) |
| score_optimization_registration_2026-11-03.json | [查看](_research_archive/workspace_20261105/score_optimization_registration_2026-11-03.json) |
| score_switch_activation_2026-11-03.json | [查看](_research_archive/workspace_20261105/score_switch_activation_2026-11-03.json) |
| score_switch_immutable_inputs_2026-11-03.json | [查看](_research_archive/workspace_20261105/score_switch_immutable_inputs_2026-11-03.json) |
| score_switch_live_verification_2026-11-03.json | [查看](_research_archive/workspace_20261105/score_switch_live_verification_2026-11-03.json) |
| score_switch_recomputation_2026-11-03.json | [查看](_research_archive/workspace_20261105/score_switch_recomputation_2026-11-03.json) |
| score_switch_regression_2026-11-03.json | [查看](_research_archive/workspace_20261105/score_switch_regression_2026-11-03.json) |
| score_top1_optimization_2026-11-03.md | [查看](_research_archive/workspace_20261105/score_top1_optimization_2026-11-03.md) |
| score_topk_research_2026-11-03.json | [查看](_research_archive/workspace_20261105/score_topk_research_2026-11-03.json) |
| season_league_training_2026-11-02/ | [查看](_research_archive/workspace_20261105/season_league_training_2026-11-02/) |
| serie_a_card_brief_20261029.md | [查看](_research_archive/workspace_20261105/serie_a_card_brief_20261029.md) |
| serie_a_card_optimized_20261029.md | [查看](_research_archive/workspace_20261105/serie_a_card_optimized_20261029.md) |
| serie_a_predictions_20261029.html | [查看](_research_archive/workspace_20261105/serie_a_predictions_20261029.html) |
| serie_a_predictions_20261029.png | [查看](_research_archive/workspace_20261105/serie_a_predictions_20261029.png) |
| sofascore_alias_repair_2026-10-30.md | [查看](_research_archive/workspace_20261105/sofascore_alias_repair_2026-10-30.md) |
| source_layout_evidence_index_2026-10-30.json | [查看](_research_archive/workspace_20261105/source_layout_evidence_index_2026-10-30.json) |
| source_stage_entries_2026-10-30/ | [查看](_research_archive/workspace_20261105/source_stage_entries_2026-10-30/) |
| weak_league_protected_routes_2026-11-02/ | [查看](_research_archive/workspace_20261105/weak_league_protected_routes_2026-11-02/) |
| weak_league_routes_2026-11-02/ | [查看](_research_archive/workspace_20261105/weak_league_routes_2026-11-02/) |
