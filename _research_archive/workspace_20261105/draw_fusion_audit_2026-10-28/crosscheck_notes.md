# Step4 跨组校验结论

仓库 `/Users/bytedance/trae_projects`；WORK `/tmp/europe_draw_audit_20261028_2138`。
已读取 review_groups、三组 JSONL 和三组 notes，按 general-workflow Step4 检查现存候选及必要的一层直接调用契约。未重新初始化主审查会话，未运行全量评审/预测/训练/抓盘，未修改生产源、参数、数据或主 agent 的汇总产物。

## 给主 Agent

| 候选 | 结论 | 等级/置信度 | 可否进入最终5条 |
| --- | --- | --- | --- |
| 意甲 bridge.applied | keep | P1 / 10 | 可以，保留候选被恢复入口的精确影响 |
| 账本 decision lock | revise | P1 / 10 | 可以，限定账本决策状态覆盖，不声称主展示必翻回 |
| Top1 candidate vs ledger.after | revise | P1 / 9 | 可以，限定缺 top1.before 且候选与执行不同；研究冻结不是生产训练事实 |
| 球员 cutoff | keep | P1 / 10 | 可以，与已修复进球/xG截止日问题不同 |
| manifest 漏依赖 | revise | P1 / 10 | 可以，只列已确认接线模块，不声称全部认证失效/自动部署 |

最终保留5条，无新增、无重复根因、无P0。详细依据和必改措辞见 crosscheck.json。主 agent 应采用 revise 后的标题、影响和证据边界，而不是无条件照搬原 rationale。

## 当前独立局部验证

- bridge：调用当前 `_apply_draw_confirmation_guard`，入口主/平/客 `[0.35,0.33,0.32]`，意甲 level_ball、防平信号、欧赔 `[2.7,2.8,2.9]`、OU line=2.25 / under=0.6 / over=0.4。结果 `[0.3288,0.3512,0.32]`、qualified=true、applied=false。`inference.py:1402-1420` 明确恢复入口。修复后仍须通过阶段限幅与账本。
- ledger：当前类以 `[0.4,0.35,0.25]` 接受 decision=draw；随后 T=1.1、allow_flip=false 概率更新仍接受，final_decision=home_win、flip_target=draw；快照恢复成功且决策仍home_win。证实状态不一致。温度主调用保留原 ranked 顺序，故不能据此直接推断主展示翻回。
- manifest：只读调用生成清单，确认 collectors/aliasing.py、odds_snapshots.py、sofascore.py 和 agent_runtime_registry.py 不在 code_hashes。静态检查已确认其调用；没有修改文件来制造漂移。使用 loaded_run_hash 的函数字节码不会包含这些模块源码。
- 命令均使用 `.venv/bin/python3 -B`，无模型/归档写入。Top1和球员样本数值沿用组内证据，本轮只独立检查生产端、归档端、消费者、回放复制和cutoff接线，不重跑数据集或完整链。

## 证据边界

1. 最新390场历史冻结没有桥接触发或接受的decision_only；不计算这两项造成的漏判数，不宣称修复能提高该批平局召回。
2. Top1六场温度候选与执行不同不等于六场错误回退。法甲三场已有top1.before，不受此分支影响。意甲/西甲关闭Top1仍可供全局分组使用，但历史重建冻结不能直接提升为生产认证训练证据。
3. 球员问题为累计信号没有时点隔离，并非仅因last_updated晚就把所有历史记录认定污染。attack/defense已有严格前缀不能保护仍来自最新分位的strength。
4. manifest缺项影响版本一致性和代码漂移检测；其他身份、时序、完整盘口及最终阶段认证检查仍存在。daily_validation是描述性监控并明确不部署。
5. 旧预算投影二次改判、空账本验收、EWMA次序、xG联赛分母、攻防拍平、Sofascore历史拉取已修，不重复报告。家族融合未绑定执行版本的风险当前样本远少于90，未证明误授权，不新增第六条。

## 关键定位

- bridge：`inference_draw_guard.py:70-109,668-670` -> `inference.py:1392-1420`。
- ledger：`adjustment_ledger.py:62-115,178-183,223-248`；调用 `inference.py:1875-1898,1964-1967,2020-2022`；温度展示更新 `2034-2044`。
- Top1：`inference_utils.py:75-111` -> `inference.py:1059-1063,2016-2045` -> `result_manager_archive.py:79-81` -> `outcome_calibration.py:363-374`；自动构建 `enhanced_prediction_workflow.py:1156-1167`。
- 球员：`team_strength.py:285-337,385-395,840` -> `inference.py:589-615,668`；回放当前源复制 `replay_latest_accuracy.py:75-83`。
- manifest：`prospective_validation.py:25-40,43-95,110-112`；实际依赖 `team_strength.py:16`、`features.py:87`、`enhanced_prediction_workflow.py:15,424,1523`。
