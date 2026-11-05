# Group 1: 基础模型与融合只读审查

## 结论与边界

- scope: full_file。审查当前完整文件，包含未跟踪的 fusion_learning.py、model_validation.py、league_model_profile.py，不限制于 diff。
- 仓库根 /Users/bytedance/trae_projects；源码引用均使用 europe_leagues/ 前缀。inference.py 只审基础融合及直接衔接调用段，未替 Group2/3 判定其责任域缺陷。
- 按 general-workflow Step3.1-3.4 完成：读取 HEAD diff、新文件完整上下文、直接调用方/返回值消费；检查七维度；Python 无专项；按类型、触发路径、severity/confidence 自检。
- **本组未发现足以列入 P0-P2 的确定功能缺陷，group_1.jsonl 为零条缺陷。** 不把公式型组件、尚未授权的候选、统计局限伪装成新 bug。
- 融合确有平局表达能力局限，但不能说当前加权计算错误。v6 合格 390 场：stage1_model_only 平局首选 0，stage2 市场融合平局首选 0，市场本身平局首选 0；最终 11 次选平、命中 6/94，召回 6.38%。最后这项是整条后处理结果，不是基础模型收益。

## 1. 哪些是真实拟合

| 组件 | 当前算法与训练事实 | 源码 |
|---|---|---|
| Poisson | 给定 lambda 的分布映射；本类不做赛果似然拟合，lambda 从攻防与日期隔离近期数据估算 | europe_leagues/ml_prediction_models.py:20-128；europe_leagues/domain/inference.py:685-727,982 |
| Dixon-Coles | 与 Poisson 共用 lambda；rho 是构造参数，基础融合实例默认 -0.1，不在这里拟合相关参数 | europe_leagues/ml_prediction_models.py:131-208,620-624,719-721 |
| Elo/Glicko | 有真实赛果驱动的评级更新，但不是拟合三分类平局回归；预测仍是固定二元公式加经验平局项。Glicko 使用固定 RD=150；在线更新使用另一固定 K，不是完整 Glicko-2 参数估计 | europe_leagues/ml_prediction_models.py:214-313,723-738；europe_leagues/storage/ratings.py:84-141 |
| LogisticRegression | 固定六项系数和 sigmoid，未 fit，无训练分类器工件 | europe_leagues/ml_prediction_models.py:318-397 |
| RandomForest | 手写连续优势评分和 sigmoid；没有树、bootstrap 或森林训练 | europe_leagues/ml_prediction_models.py:400-441 |
| xG | 把传入均值映射成另一组 Poisson；不是训练射门级 xG 模型 | europe_leagues/ml_prediction_models.py:446-502 |
| Bayesian | 固定先验与归一化 Poisson 证据的凸组合；不是独立似然模型/后验参数训练。默认证据系数 (0.3+0.2+0.15)/3=0.216667 | europe_leagues/ml_prediction_models.py:505-571,763-773 |
| Expert | 手写规则评分；包括市场热门与情报方向，再 sigmoid 映射 | europe_leagues/ml_prediction_models.py:903-1001 |
| ensemble | 历史兼容加权平均，不是训练 stacking；默认已关闭 | europe_leagues/ml_prediction_models.py:788-791,1003-1080 |
| 家族外层融合 | **真实拟合**：三家族 simplex 权重，NLL 加 Brier 梯度、正则与固定收缩；家族内部比例冻结。按联赛、历史日期拟合，不是逐场盘口条件的 gating network | europe_leagues/domain/fusion_learning.py:8-64,121-166 |
| model_validation | 指标/阶段门计算，不训练子模型，返回 weight_changes_applied=false | europe_leagues/domain/model_validation.py:9-51,54-118 |
| 联赛 profile | JSON 深合并、字段转换与策略元数据，不是训练模型或家族权重学习 | europe_leagues/domain/league_model_profile.py:17-94 |

直接衔接的 conditional_outcome 是真正按日期隔离、标准化特征拟合三类 softmax 的候选（europe_leagues/domain/conditional_outcome.py:27-82）。它在 inference.py:1002-1006 计算/展示，仅在 1064-1077 通过独立认证后才进入账本。最新 live 五场均 training_n=425、applied=false、authorization.sample_count=0。**有拟合，不等于已部署调权**；这不是未使用参数的 bug。专项平局模型归 Group2，不在本组重新评审。

## 2. 哪些只能二分类补平

Elo、Glicko、固定 LR、手写 RF、Expert 都先估计主客方向再扣出经验平局质量。对默认系数：

- Elo/Glicko 实际平局最大值是 draw_base=0.28（尽管 clamp 上限写 0.32/0.34）；见 ml_prediction_models.py:249-257,296-304。
- LR 最大值 0.30，见 383-390；RF 最大值 0.30，见 430-434；Expert 最大值 0.30，见 986-992。
- 数学上若 p_draw<=0.30，则 max(p_home,p_away)>=(1-p_draw)/2>=0.35，所以它们**不可能独立产出平局首选**。不是“当前样本刚好没选中”，也不是 draw 恒为 0。
- 常规默认上述组件合计权重 54.5%；意甲停 LR 后合计 47.925608%。它们能影响融合平局质量，却无法作为独立平局判别器。
- Bayesian 不能列入“数学上永不选平”：极低 lambda 下它可以超过 1/3；本 v6 中它确实 390 场均未选平。固定先验使普通证据强烈收缩。

v6 分量平局首选/命中复算：

| 联赛 | n/实际平局 | Poisson | DC | xG | Elo/Glicko/LR/RF/Bayes/Expert | stage1/stage2 |
|---|---|---|---|---|---|---|
| 英超 | 78/22 | 1/0 | 1/0 | 0/0 | 均 0 | 0/0 次首选 |
| 西甲 | 98/27 | 1/1 | 2/1 | 3/1 | 均 0 | 0/0 次首选 |
| 意甲 | 80/14 | 0/0 | 3/1 | 0/0 | 均 0；LR 停用 | 0/0 次首选 |
| 德甲 | 63/13 | 1/1 | 4/2 | 0/0 | 均 0 | 0/0 次首选 |
| 法甲 | 71/18 | 0/0 | 0/0 | 4/2 | 均 0 | 0/0 次首选 |

这个结果支持“基础层缺乏区分平局的信息”，不能从分量首选次数直接证明某个调权方案有收益，也不能据此要求取消认证/预算/改判锁。

## 3. 当前实际权重与同源计权

源码 ml_prediction_models.py:592-614；已用 live 五场与 v6 全部合格场次核对 component_audit.effective_weights：

| 组件 | 英超/西甲/德甲/法甲 % | 意甲 % |
|---|---:|---:|
| Poisson | 15.625 | 17.88268956 |
| Dixon-Coles | 10.625 | 12.16022890 |
| Elo | 15.625 | 17.88268956 |
| Glicko | 10.625 | 12.16022890 |
| LR | 12.625 | 0 |
| RF | 10.625 | 12.16022890 |
| xG | 10.625 | 12.16022890 |
| Bayesian | 8.625 | 9.87124464 |
| Expert | 5 | 5.72246066 |
| ensemble | 0 | 0 |

家族总质量：常规进球 45.5%、评级 26.25%、手写 28.25%；意甲进球 52.07439199%、评级 30.04291845%、手写 17.88268956%。

默认 ensemble 二次投票问题已经修复，不再报告。旧版权重显式启用 ensemble 时，_effective_weights 会展开 component_weights，而非将 ensemble 当独立证据，见 1053-1080。这是代数等价展开，不等于消除了同源组件相关性。

Poisson/DC 共 lambda；Bayesian 又混入同一 Poisson；评级共享评级/队力来源；LR/RF/Expert 共享队力与状态。它们仍各自获得非零质量，输入同源会多路径影响输出，但这是当前显式权重策略，审计 warning 已说明非独立证据计数（795-818）。未发现隐式新增一次 ensemble 票或不归一化错误。

## 4. 家族/条件权重是否真实执行

真实调用链：

1. inference.py:569 调 apply_dynamic_weights。
2. inference_market.py:27-42 取 diagnostics.final_weights 并 set_model_weights；异常时恢复当联赛默认，不会沿用上一场调整。
3. enhanced_prediction_workflow.py:306-326 调 validated_fusion_weights，返回 None 才取 base_weights，并保持停用分量为零。
4. fusion_learning.py:140-166 要求至少 90 条认证完整分量记录，60 场训练、30 场验证、至少 5 个验证日期，且相对原融合和市场均通过配对验收。
5. ml_prediction_models.py:794,1088-1099 使用实例实际权重融合。

因此不是“只展示家族权重而不执行”。当前返回 None 是有意授权门：v6 全 390 场均 enabled=false/insufficient_certified_fusion_pairs；五联赛各历史截止点最多 10/15/14/14/13 条（德/西/法/英/意）。最新意甲 live 是 18 条，远低于 90。研究 family_diagnostics.json 的 fitted_family_weights 不等于生产已选权重。

统计边界：学习只改变三个家族的联赛外层质量，内部比例固定，不能自动创造新的平局特征；目标 NLL/Brier 与总 Top1 不退步，也不是直接最大化平局召回。model_validation._stage_validation 是阶段局部配对指标，不等于完整链因果消融收益。此处 gate 未逐条绑定“当前执行版本哈希”（fusion_learning.py:97-118）；跨版本稳定性是后续上线验收要核对的候选接点，本次未证明它已使真实调权误授权，不强报确定 bug。

## 5. 市场概率是否重复注入

**显式 1X2 凸组合只有一次**，ml_prediction_models.py:820-901。但不能把 stage1_model_only 当成纯无市场基线：

- inference.py:704-707 先按平手亚盘中立化主场系数，712-726 的基础 lambda 因而已可能带盘口信息。
- Poisson/DC/Bayesian 现在用 expected_goals=(base_home_lambda,base_away_lambda)，见 inference.py:982、ml_prediction_models.py:711-720。它们没有再用完整市场校准后的 lambda；这个已修复边界不能反向报成旧漏洞。
- xG 缺观测时 fallback 却用 **校准与 OU/情报调整后的** home_lambda*0.8、away_lambda*0.8（inference.py:761-831,903-905）；随后又作为 xG 分量进入第一层。
- Expert 输入欧赔热门与强度（inference.py:924-932；inference_market.py:769-778），评分采用该信号（ml_prediction_models.py:971-977），再进入第一层。
- 之后完整市场分布再通过 alpha 进入第二层。故“市场多路径重复影响”仍存在，不能用 alpha 单值解释全部市场影响；不能将非线性代理贡献简单加成第二次 alpha。

最新 live 与 v6：意甲/德甲/英超/法甲 alpha=0.5；西甲 v6=0.35。类默认 0.35 不是全部正式场次实际值。alpha 来自 inference_market.py:653-738：学习未授权使 has_enough_samples=false，按 data_poor 策略选择 0.5（西甲例外 0.35），不是每个分量准确率再次自动加权。

复现例：v6 乌迪内斯-科莫（2026-08-23），融合基础 lambda=(1.0840149456,1.6598324130)，后市场 lambda=(1.0235723436,1.7061644650)，xG 输入=(0.8188578749,1.3649315720)，恰为后一组 *0.8。完整值、来源哈希和其他联赛例子在 group_1_evidence.json.v6.*.proxy_examples。这是明确标注 lambda_proxy 的保留分支，缺乏已授权改用独立观测的证据时不把“代理非独立”报为新算术 bug。

## 6. 独立 xG 是否真实观测

当前不能再说“所有 xG 都是 lambda*0.8”：

- inference.py:907-917 加载 team_xg_understat.json，匹配 identity_checked_xg_v1 且 matchup_xg 有值后，来源改成 prior_date_understat_xg_xga。
- 直接函数 xg_data.py:70-97 只取日期早于 cutoff 的最近 6 场，每队至少 3 场；对阵期望值为主 xGF/客 xGA 及客 xGF/主 xGA 的均值。这里的 xG 是历史外部观测估计的**赛前期望值**，不是这场未来比赛已经观测到的 xG。
- 上游 schema 和身份核对在 xg_data.py:10-43,46-67；只表明与本地赛程身份/比分交叉一致，不能替代外部数据真实性独立验证。
- 最新 2026-10-28T21:04:37+08:00 的 serie_a_live_20261029_batch.json，五场全部独立历史 xG，代理 0。当前意甲表 identity_audit accepted=75、no_exact_sot_identity=5，冲突隔离。
- v6 合格 390 场真实历史 xG 244、lambda_proxy 146。按英/西/意/德/法分别真实 50/68/47/36/43，代理 28/30/33/27/28；早期不足不能冒称观测完整。

联赛 xg_strength_weight 是队力融合接点，不是 xG 子组件概率权重。profile 的 lambda_recent_form_weight、calibration_rho_override、score_rho_override 也分属队力/近期 lambda/市场反解/比分阶段；基础 DC 实例仍 rho=-0.1。不要把 score_rho_override 误解为基础融合 rho 已同步应用（inference_lambda_calib.py:298-389；ml_prediction_models.py:623,720）。

## 7. 优化接点（只建议，不实施）

- 优先改善真实三类区分信息，不靠抬统一平局先验。现有 conditional softmax 与平局残差候选具备拟合入口，但必须保留认证赛前、版本一致、日期隔离和账本验收。
- 按家族做受控消融，保留 within-family 与外层贡献说明；分别比较有真实 xG/代理 xG 的样本，避免把同源公式数量当模型多样性。
- 将纯球队/近期 lambda、市场条件化 lambda、历史观测 xG 的来源明确分层；若候选要删除代理或专家市场输入，先在相同完整链上验证 NLL/Brier、单选和平局误报，不能凭本组现象直接修改生产。
- 校验模型/策略版本与冻结分量的兼容性，区分“认证样本数足够”与“已证明权重收益”；现在 has_enough_samples 实际等于学习 enabled，会同时影响市场 alpha，未来调权候选要把这一联动纳入验收。
- 不放宽最低样本、版本认证、市场质量、预算或一次改判限制；不把回溯候选增益称为实战已验证提升。

## 8. 验证与产物

- 读取既有 live batch、最新 v6 gzip 冻结执行载荷与 metrics.json；没有重跑全量预测 CLI、抓盘、训练或遥测，没有修改生产源码/参数。
- group_1_probe.py 从每场 v6 core.fusion_result 重新计算权重凸组合；最大 stage1 误差 1.11e-16。stage2 与四舍五入六位市场诊断比较最大误差约 2.50e-7。
- live 展示模型概率只有四位，重算误差约 4.89e-5/6.80e-5 属于展示舍入，不能报融合错误。live 5 场尚无赛果，不能计算真实召回；脚本 live.actual_draws=0 仅为无标签占位，不是“实际无平局”的事实。
- 原有 58 项专项回归全部通过：test_market_fusion、test_fusion_learning、test_model_validation、test_draw_state_fusion_repair。测试进程临时目录与 runtime 创建接点重定向 /tmp，-B 禁止 pyc。
- 已修复项不重复报告：默认 ensemble 停用与旧兼容展开、Bayesian 非法强度残余平局证据、Poisson 尾部/归一化、DC rho 四格保护、调权异常恢复联赛默认、意甲 LR 停用不可被训练恢复。
- group_1.jsonl：零条确定缺陷。group_1_notes.md：本备注。group_1_evidence.json：逐联赛诊断、live 权重、来源 SHA256。group_1_tests.log：58 项结果。

复现（仅输出 /tmp）：

```bash
/Users/bytedance/trae_projects/.venv/bin/python3 -B /tmp/europe_draw_audit_20261028_2138/group/group_1_probe.py > /tmp/europe_draw_audit_20261028_2138/group/group_1_evidence.json
/Users/bytedance/trae_projects/.venv/bin/python3 -B /tmp/europe_draw_audit_20261028_2138/group/group_1_tests.py > /tmp/europe_draw_audit_20261028_2138/group/group_1_tests.log 2>&1
```
