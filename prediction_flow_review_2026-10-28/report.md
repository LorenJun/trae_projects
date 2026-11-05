# 代码评审报告

- 仓库：trae_projects
- 检测模式：当前正式预测主链调用关系审查
- 检测范围：当前代码全文件范围；按关键调用分组；展示最高优先级五项
- 生成时间：2026-10-28 01:31
- 检查文件：71
- 变更行数：34608

## 缺陷统计

- P0：0
- P1：5
- P2：0
- 合计：5

## 缺陷详情

### 1. [P1][业务语义问题] 经验概率闸门重新检索时丢失比赛日截止条件

- 位置：`europe_leagues/domain/inference_xg.py:174-179`
- 置信度：10/10

**问题描述**

调用链为 DomainPredictor.predict_match -> EnhancedPredictor.predict_match -> InferencePipelineService.run -> apply_live_outcome_adjustment -> _apply_experience_gate -> HistoricalOddsReference.find_similar_matches。run 在 inference.py:1068-1076 已按 as_of_date=match_date 得到隔离后的历史参考，但经验闸门不复用该参考，而再次查询且不传 as_of_date。domain/odds.py:515-523 明确在缺少截止日期时放行全部记录，834-876 还使用全库特征标准化统计。当前 EXPERIENCE_GATE_ENABLED=True、启用联赛为英超。历史比赛复算或同日已有赛果时，只要全库近邻达到策略样本数和主方向占比，未来/同日赛果可进入经验概率并触发 experience_gate_locked；exclude_match_id 仅排除本场，不能隔离其他未来比赛。隔离 AST 小复现确认即使 current_odds 含 match_date，查询仍没有 as_of_date 参数。该问题是确定的时间接线缺陷，不是平局概率高低或模型收益问题。

**修复建议**

将可信 match_date 沿 apply_live_outcome_adjustment、_apply_experience_gate 显式传至 find_similar_matches；不要从快照或全库默认值猜测截止日。若复用已隔离参考，应保留经验闸门专属 top_k，并确保标准化统计也仅来自截止日前。增加同日/未来高相似案例不影响闸门概率与锁定方向的局部契约测试。

---

### 2. [P1][业务语义问题] 胜平负和比分学习绕过认证冻结证据并消费可变字段

- 位置：`europe_leagues/domain/review_learning.py:127-156`
- 置信度：10/10

**问题描述**

_load_completed_samples 在 127-137 行从统一样本的可变 predicted_winner/predicted_scores 取训练输入；138 行 certified_prediction 的失败并不跳过样本，139-156 行仅约束 OU。结果 legacy、赛后复跑或冻结版本与 SoT 展示字段不一致的记录仍参与胜平负和比分学习。result_manager_accuracy.py:655-710 将 archive 与 teams SoT 合并，认证版本独立放在 prematch_prediction（651 行），没有把上述两个字段切到冻结版本。review_learning.py:483-562、564-644 从这些样本生成非零胜平负 recommended shifts，956-1031 从可变比分生成推荐增益，1092-1118 和 1154-1164 将其写进预测学习上下文；正式调用 enhanced_prediction_workflow.py:1220-1224 确实传入 match_date，而 postprocess_review_adjust.py:147-160 消费这些 shifts。日期 cutoff 只能排除目标日及之后比赛，不能认证早日记录的预测生成时点。隔离复现中 3 个没有 prematch_prediction 的完赛记录生成 recommended_upset_shift=0.016；另一个认证样本的冻结 Top3 是 1-0、实际比分 0-1，但可变 predicted_scores=0-1 被计为命中。由此诊断/复跑数据进入实际反馈，而 OU 正确排除了未认证样本。

**修复建议**

将用于有效学习的样本与兼容诊断样本分流。有效学习先按 certified_evaluation_entries 或等价的认证、身份去重和严格日期 cutoff 筛选，再从冻结 version 读取 predicted_winner、Top3 及 market_snapshot；缺少这些冻结字段应排除对应学习项，不从可变字段补齐。旧记录可以保留在明确标记的诊断报表，但不得贡献 recommended shifts。增加未认证样本全部隔离、可变字段修改不改变学习结果、同日样本排除的回归测试。

---

### 3. [P1][业务语义问题] 联赛最终方向守护绕过概率账本预算和二次改判限制

- 位置：`europe_leagues/domain/inference.py:1909-1925`
- 置信度：10/10

**问题描述**

run 在1909-1910冻结 adjustment_ledger/posterior_outcome_pipeline，随后1913直接调用 _apply_league_final_direction_guard 并采用其概率，不经过 arbitrate_outcome_stage。domain/inference_market.py:352-651 的法甲强平、成熟主队反转、浅盘客转平及英超强制留平分支可修改质量和方向；诊断内同名 adjustment_ledger 只是手工字典，不会更新真实账本或执行其预算、来源去重、第二次翻转限制。法甲默认策略开启强平守护。隔离复现以基线主/平/客=.55/.30/.15、预算=.10，前置阶段得到.45/.40/.15并耗尽预算；在draw_guard共振、亚盘-.5、平赔3.4、总球偏小下，守护仍输出.424/.426/.15，实际相对基线迁移=.126而快照仍为.10。另一复现中账本已从平改主，最终守护又从主改平。输出随后进入校准、比分、凯利和结果装配，故新方向和概率会正式下发，账本无法准确解释它们。

**修复建议**

将联赛最终守护产生的候选接回同一账本，明确其来源及联赛翻转权限，之后再冻结最终后验快照。校准可以单独保留价格概率阶段，但方向性守护不能伪装成校准逃过预算。覆盖预算耗尽、先前已翻转、经验锁定及来源重复场景；保持现有三项排序护栏和方向改判预算检查，不回退到已删除逻辑。

---

### 4. [P1][业务语义问题] 合格的再次赛前预测覆盖已冻结认证版本

- 位置：`europe_leagues/result_manager_archive.py:710-723`
- 置信度：10/10

**问题描述**

触发条件：同一 archive_key 已有 prematch_prediction，尚无 actual_winner，随后 nightly/prematch 再提交一个 verified_prematch 版本。710-714 行虽复制旧冻结字段，但 722-723 行随即无条件用新 applied_prediction 覆盖 prematch_prediction；719-720 行的 settled 保护此时不生效。实际入口 result_manager.py:269-295 为每次提交生成新版本，daily_auto_predict.py 的 nightly/prematch 会再次预测同场。domain/prediction_evidence.py:48-70 只认证 prematch_prediction、不会回退 original_prediction，73-119 行跨记录选择最早版本也无法找回同一键已被覆盖的版本。因此原赛前概率、模型特征、记录时间及后续校准/投注验证基线会随重预测改变，违反不可覆盖的认证证据契约。隔离目录调用两次实际 save_prediction_from_enhanced：original_prediction 保留，但 certified_prediction 返回的方向由主胜变为客胜。该复现没有赛果且两次都在开球前；已结算记录的保护分支本身未判为缺陷。

**修复建议**

将认证冻结版本设为只写一次：已有合格 prematch_prediction 时不得替换；最新临场版本保留在 applied_prediction 或追加式版本日志。若业务需要首次与临场双口径，显式定义各自不可变版本及评估选择规则，不能复用一个可覆盖字段。增加同键连续两次合格赛前提交的回归断言，验证认证版本和 recorded_at 均不变，同时最新展示版本仍可更新。

---

### 5. [P1][并发问题] 无事务锁的整文件读改写可丢掉同步期间新增队列和归档

- 位置：`europe_leagues/runtime/result_sync.py:1158-1159`
- 置信度：10/10

**问题描述**

触发时序：review 在 988 行读取 registry 快照，随后 1064-1081 行查询赛果期间，预测经 register_prediction_result_sync:532-593 读取当前文件并提交新增比赛 B；review 在 1042-1043 批间保存或 1158-1159 末尾保存旧 registry，B 被整文件覆盖删除。75-76 行及 storage/_jsonio.py:40-46 的原子 replace 只防截断，不提供读改写事务。已核对本机 LaunchAgents：com.europeleagues.review.plist 调 run_daily_review.sh，该脚本 24-29 行直接进入 CLI；app/cli.py:598-629 不取锁。预测锁只在 daily_auto_predict.py:189-225、995-1000 覆盖 nightly/prematch，两条生产入口不共享该锁，不能用预测互斥排除此交错。隔离复现调用实际 sync_due_prediction_results，在被替换的赛果查询函数中调用实际 register_prediction_result_sync，确认 B 提交后存在、同步返回后消失。同根因也存在于 result_manager_archive.py:689-739 的预测保存和 769-828/844-877 的赛果回填：无锁快照保存可删除另一写入者新增的归档或覆盖赛果；实际 _archive_prediction 的受控交错也复现了新增 B 丢失。后果为比赛失去自动同步登记或预测/赛果证据丢失。本次未执行生产任务，未声称生产已发生丢失。

**修复建议**

统一为所有写入者提供跨进程事务机制，覆盖 load、验证、合并和 save，而不只是 replace。赛果网络查询宜放在锁外，提交时在同一文件锁内重读最新 registry，仅合并本轮 touched entries，保留并发新增项，并校验预测版本/赛程是否已变更；归档同样使用锁内重读并合并或版本化存储。让 review、预测、手动 CLI、daemon 和迁移入口均遵守协议，避免仅加调度器外层锁。补充上述受控交错测试，验证队列新增项、完成状态及归档赛果不会被旧快照抹掉。

---
