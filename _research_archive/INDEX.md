# 历史研究与整理索引

这里保存历史研究、审计及已完成报告。当前运行入口与资格见
[当前预测流程](../europe_leagues/docs/PREDICTION_FLOW_CURRENT.md)、
[文件保留规则](../europe_leagues/docs/WORKSPACE_RETENTION.md)。

- [2026-11-05 工作区整理清单](../workspace_cleanup_20261105.md)：
  保留、归档、缓存删除、文档更新及验证记录。
- [2026-11-09 分联赛比分调权续研](../five_leagues_two_days_accuracy_20261109.md#11月9日续研分联赛比分残差调权与top123)：
  257场历史及34场旧冻结反事实，固定三种残差校准，独立保留Top1/2/3得失。
  前三局部增加伴随首项损失，未启用新比分路由。
  [汇总](score_distribution_20261109/residual_summary.json)、
  [验收](score_distribution_20261109/residual_verification.json)。
- [2026-11-09 对话结论归档清单](conversation_conclusions_20261109/manifest.json)：
  14份已完成阶段报告原件集中归档，SHA256和旧路径保持可读；
  根目录兼容链接隐藏，重复采集报告只保留一个原件。
  修复旧后验报告的证据目录链接；当前阅读保留
  [临场最终验收](../single_match_prematch_all_repairs_20261108.md)与
  [展示一致性核验](../prematch_display_consistency_20261109.md)。
- [2026–27五联赛周际大小球核验](weekly_totals_20261109/analysis.json)：
  截至2026-11-09 01:37北京时，487场比分与完赛状态双源一致；
  2.5球口径“大—小—大”仅西甲、法甲各一段，未支持固定周际交替；
  250场历史盘口拆注研究覆盖不足，不作为生产规则。
  [原文与复算证据包](weekly_totals_20261109/source_evidence.zip)。
- [2026–27五联赛官方轮次与大小球水位研究](round_totals_water_20261109/analysis.json)：
  250场历史盘口匹配487场最新完赛记录；主比较纳入盘口覆盖至少80%的24轮、227场。
  意甲第5轮、法甲第4轮出现升盘后转小的反例；德甲第6/7轮及西甲第10轮
  显示2.5球“大轮”与真实盘口拆注结果可相反。均为待验证研究候选，不改生产规则。
  [逐轮数据](round_totals_water_20261109/rounds.csv)、
  [复算脚本](round_totals_water_20261109/reproduce.py)、
  [散列清单](round_totals_water_20261109/manifest.json)。
  同份JSON已补公司级凯利核验：250场中仅意甲第9轮10场有公司来源，
  另4场无公司名不入比较；平局凯利与大小球未见可推广的一致方向。
  [五联赛凯利补抓队列](round_totals_water_20261109/kelly_refetch_20261109/queue.json)
  240场缺口首次成功补抓5场后，意甲1328092出现页面访问验证信号，整批停止。
  11月9日10:33，首页和该场赔率页均恢复真实HTTP 200，
  该场欧赔/凯利各25家公司通过核验，随后恢复剩余234场。
  [访问恢复证据](round_totals_water_20261109/kelly_refetch_20261109/access_recovery_20261109.json)
  保留原失败快照与日志；最新数量及状态以队列为准。
  按MatchID保存新原文、失败证据与四项核查，
  赛后补抓单独标注；
  [欧赔/亚盘/大小球/凯利联合增量研究](round_totals_water_20261109/kelly_refetch_20261109/study.json)
  使用同联赛严格前日扩展窗口、固定公司敏感性与亚洲盘拆注，
  并独立核验赛前不可变记录。恢复批次每处理10场自动复算，结束或阻断时再次复算；
  可配对样本、前推评估分母与收益以研究JSON为准，赛后补抓不能证明生产收益。
  意甲第9轮平局凯利下降3场全部大球，但上升7场也有4场大球，仅作探索描述。
- [2026-11-05 归档目录](workspace_20261105/)：
  保持原始相对结构；符号链接仅桥接仍保留的资源，不复制数据或替代运行入口。
- [2026-11-05 方向研究历史证据](change_direction_20261105/INDEX.md)：
  117份原件集中归档，按当前运行依赖与历史证据依赖区分；
  [旧报告引用的新位置](change_direction_20261105/REFERENCES.md)集中导航历史证据。
  冻结路径通过兼容链接保留，编辑器文件树隐藏这些根目录链接。
- [2026-11-01 研究归档清单](manifest_2026-11-01.txt)：
  对应 `research_artifacts_2026-11-01.tar.zst`。
- [2026-11-01 失败研究清单](failed_research_2026-11-01.manifest.json)：
  对应 `failed_research_2026-11-01.tar.zst`。
- [2026-10-28 旧整理目录](../.cleanup_archive/2026-10-28-latest-only/)：
  保留原路径以兼容已有文档和历史引用。

归档不表示历史结论仍有效；当前模型输入、真实盘口、
失败采集证据与不可变账本继续按保留清单管理。
仅为历史核验所用的文档可迁移原件；其冻结旧路径必须继续可读，
不能改旧散列来绕过检查。
