# 代码评审报告

- 仓库：europe_leagues
- 检测模式：通用检测
- 检测范围：正式预测基础融合、平局门控与时点证据完整功能（22文件，含新增模块）
- 生成时间：2026-10-28 22:00
- 检查文件：22
- 变更行数：6734

## 缺陷统计

- P0：0
- P1：5
- P2：0
- 合计：5

## 缺陷详情

### 1. [P1][逻辑错误] 意甲浅盘桥接通过确认后仍标记未应用，主调用方丢弃提平概率

- 位置：`europe_leagues/domain/inference_draw_guard.py:668-670`
- 置信度：10/10

**问题描述**

70-109行桥接已改变概率但未设置applied；668-670行确认通过直接返回。inference.py:1392-1420以applied决定提交候选还是恢复入口。本次当前函数只读复现得到[0.3288,0.3512,0.32]、qualified=true、applied=false，与组内证据一致。 证据边界：确认的是候选在账本前被丢弃，不保证修复后一定通过阶段限幅、策略权限、重复来源或预算门。组内最新390场冻结未触发桥接，不能宣称该批漏判或收益。

**修复建议**

以最终返回概率相对原入口是否变化维护applied，并保留所有既有阶段和账本约束。

---

### 2. [P1][业务语义问题] 同数值首选的概率更新可覆盖已锁定的账本最终决策

- 位置：`europe_leagues/domain/adjustment_ledger.py:112-115`
- 置信度：10/10

**问题描述**

arbitrate_decision允许决策与概率argmax分离且设置flip_target；apply用概率argmax作为top_before并无条件覆盖decision_top。本次复现baseline=[0.4,0.35,0.25]决策改为draw后，T=1.1且allow_flip=false的候选accepted=true，final_decision=home_win、flip_target=draw；from_snapshot仍接受。直接调用inference.py:1875-1898有已启用属性路线决策仲裁，1964-1967与2020-2022在后续调用apply。 证据边界：当前MARKET_TEAM_ATTRIBUTE_ROUTE_ENABLED=True，五联赛可达，但需路线条件满足且决策仲裁获接受。组内390场无已接受decision_only，未证明这批实际受影响。旧英超draw_promote已关闭，不作当前生产触发证据。

**修复建议**

分离概率首选与授权决策状态，概率更新不得静默改写锁定决策；恢复时验证决策连续性。

---

### 3. [P1][业务语义问题] 历史预测仍读取晚于截止日的球员累计产出分位

- 位置：`europe_leagues/domain/team_strength.py:385-395`
- 置信度：10/10

**问题描述**

team_strength.py:314-337读取当前players/*.json累计产出，缓存键仅league；385-395调用时未传cutoff。840行在无市值路径调用该分位；inference.py:589-615传入match_date但不能隔离分位，668行进入实力差并用于基础模型。replay_latest_accuracy.py:75-83复制当前项目至隔离目录，隔离写入并不使球员数据成为历史快照。 证据边界：独立验证静态调用契约，组内阿森纳2026-08-22/last_updated=2026-09-08数值与内存扰动作为已有局部证据，不在本轮重新跑历史预测。球员采集日晚本身不证明每项数据未来泄漏；累计产出无时点筛选且可改变固定cutoff输入才是根因。

**修复建议**

按available_at和历史cutoff选球员冻结快照；不存在可用快照时使用明确先验，确保未来累计统计扰动不改变历史输入。

---

### 4. [P1][逻辑错误] 执行版本指纹漏掉已调用依赖，无法识别其代码漂移

- 位置：`europe_leagues/domain/prospective_validation.py:25-30`
- 置信度：10/10

**问题描述**

execution_manifest只枚举domain/models/runtime/storage与四个根级文件，stamps使用同一不足集合。本次只读生成manifest确认collectors/aliasing.py、collectors/odds_snapshots.py、collectors/sofascore.py及agent_runtime_registry.py均缺失。已确认调用：team_strength.py:16及历史攻防路径使用aliasing；features.py:87调用Sofascore（历史as_of_date路径正确跳过）；enhanced_prediction_workflow.py:15使用OddsSnapshotRepository、424/1523使用runtime registry。freeze_execution只检查stamps，execution_status不校验依赖完整性，daily_validation按version_hash聚合。 证据边界：loaded_run_hash不递归哈希被调用函数，input_hash也不是代码版本。遗漏模块单独变化不会进入代码哈希或changed_files，但样本仍需满足身份、时间、完整盘口与最终阶段检查。daily_validation明确deployment_authorized=false，本条不声称其自动上线模型。

**修复建议**

以统一完整执行依赖集合生成code_hashes与stamps，验证已调用漏依赖变化会改变version_hash或source_stable。

---

### 5. [P1][逻辑错误] Top1归档回退使用预算前温度候选而非实际校准入口

- 位置：`europe_leagues/domain/outcome_calibration.py:363-366`
- 置信度：9/10

**问题描述**

inference_utils.py:75-111的after是温度候选；inference.py:2016-2022通过账本产生实际概率，1059-1063仅附加adjustment_ledger与执行阶段而不重写诊断after。result_manager_archive.py:79-81原样保存；outcome_calibration.py:363-374在缺top1.before时优先选outcome.after，直接消费者enhanced_prediction_workflow.py:1156-1167会建立全局/联赛Top1模型。 证据边界：组内例证candidate=[0.427594269,0.326619003,0.245786729]、ledger.after=[0.420155,0.323910,0.255935]且Top1 disabled。跨联赛全局基线存在输入污染路径，但未证明已改变当前部署模型或真实比赛结果。

**修复建议**

优先冻结top1.before；缺失时取温度执行阶段或账本实际after，不直接回退预算前候选或后续最终概率。

---
