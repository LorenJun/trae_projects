# OU概率与比分候选审计

展示大小球、方向把握度、公平赔率和EV必须由同一个最终总进球分布生成。
`domain.actuarial_calibration.totals_distribution` 是共同结算入口。

对大、小两侧分别保留全赢、半赢、走盘、半输、全输概率。
赢注份额 `W=P(全赢)+0.5P(半赢)`，输注份额 `L=P(全输)+0.5P(半输)`。
展示概率为 `W/(W+L)`，标记 `nonpush_stake_share`；它不是无条件全赢概率。
净收益为 `W*(decimal_price-1)-L`，公平赔率为 `1+L/W`。
EV必须读取同公司、同盘口线的真实报价；共识价格不能充当可成交报价。

共振、复盘若只修改大/小份额，没有修改完整分布，候选份额保存在
`probability_consistency.pre_conviction/post_review`。
正式展示、把握度和EV恢复为完整分布的份额。已被否决的出手不能因此复活。
只有认证赛前概率校准和交易收益门均通过，才允许正式出手。

英超另要求同线市场基准验收：在相同日期外验证记录上，校准模型相对旧模型
以及同公司同线去水市场基准的NLL均须有稳定改善，RPS也须改善。
市场配对必须覆盖全部验证记录，至少30场、5个赛日；不能用缺报价记录补足门槛。
未通过时，`pricing_validation.basis=same_line_market_baseline`，报价概率与EV
采用该报价反解的完整亚洲盘分布。它是市场基准，不代表模型定价优势或盈利能力。
模型原均值、分布EV保存在`unvalidated_model_value`，只作诊断；正EV模型候选
冻结为`actuarial_candidate_pick.status=prematch_shadow_only`。
`actuarial_calibration.base_total_lambda`仍保存原模型均值，防止把市场回退结果
当作模型训练目标而切断后续验收。正式出手仍需独立通过收益门。

攻防倍率归一化与base λ生成必须共用同一赛前联赛分母。
`goal_baseline.scope=base_lambda`；OU市场校准不再次对混入市场、
近期状态与学习信号的总量乘联赛分母比率。静态参数不从当前影子批次寻优。

五大联赛主场优势是主客比率：单队基准 `b` 先乘 `2/(1+HA)`，
再分别乘主客队攻防倍率和主队 `HA`。平均队的总量仍为 `2b`，
融合层泊松与比分层共用这个场地基准，不能只增加主队均值。
`goal_generation` 冻结盘口调整前的球队均值，单独保留原始场地比率；
平手盘的盘口中立化不进入这个独立源。英超、西甲OU只对该源融合一次盘口，
双方球队证据均须早于截止日。缺失独立证据时使用市场基准，并标明来源。
意甲、德甲、法甲仍使用各自既有校准链；跨联赛替换未获验证。
下游节奏/复盘调整总量保存在 `excluded_downstream_total`，不重复进入英超/西甲OU定价。

比分支持按均值自适应扩展到每队遗漏质量低于 `1e-12`，`max_goals`
表示支持下限。原始泊松矩阵和1X2均归一化；Dixon–Coles在四格修正前
统一约束相关系数，避免逐格裁零改变总质量和主客均值。
OU底层四分盘也统一按原始赢输注份额生成，不平均子线的条件概率。
比分候选仍有复盘重排前12个候选的截断。
原始分布、前12候选、复盘完整排序、前三和最终恢复均须分别检查。
不能把候选得分当成经过校准的绝对比分概率，不能用已知实际总球数来选比分。
扩大候选池的实验必须保留后续护栏，同时检查各联赛总Top3与0:0覆盖。

专项验证入口：

```bash
python3 -B -m unittest test_accuracy_metrics test_ou_final_decision test_goal_distribution_generation
python3 -B prediction_system.py accuracy --json
```

旧四组实验脚本与产物已归档；当前结算使用 `domain/totals_settlement.py`。
最新代码统计的OU仅纳入非中性、可行动的预测，走盘排除，半赢半输按拆注判定。
历史复算保持影子身份；新版本通过证据日报逐日积累真实赛前记录。
