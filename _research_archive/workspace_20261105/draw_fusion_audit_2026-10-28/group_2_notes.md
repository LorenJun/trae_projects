# Group 2：平局候选与执行护栏只读审查

## 范围与流程

- 根目录：`/Users/bytedance/trae_projects`；范围为 `review_groups.md` Group 2 的九个文件。`inference.py` 只审查平局相关接线、前后概率/决策仲裁与校准交互，不承接其他组的基础融合审查。
- `scope: full_file`：覆盖完整功能，不限 diff。八个未跟踪的新模块通过 `/dev/null -> 当前文件` 的新增 diff 确认方向；读取完整源码。`inference.py` 读取 `git diff HEAD` 并进一步读取相关完整调用段。`git diff --no-index` 返回 1 表示有差异，不表示评审失败。
- Step 3.1：读取 diff、完整函数及直接调用方；公共特征契约读 `draw_research.py`，策略权限读各联赛 strategy，归档契约读 `result_manager_archive.py`，入口读 `enhanced_prediction_workflow.py`。未递归扩大间接调用链。
- Step 3.2：按 `review-dimensions.md` 检查逻辑、业务语义、安全、并发、健壮性、性能、质量。没有为凑数报告风格、理论空值或无证据并发问题。
- Step 3.3：Python 无专项规则，使用通用维度。
- Step 3.4：按 `review-rule.md` 先定缺陷类型，再定 severity/confidence。三条为具体条件触发的功能缺陷，P1；没有 P0。低置信猜测和纯模型效果问题不写入 JSONL。
- 未修改生产源码、训练库、模型配置、归档或看板。未运行初始化、收尾、安装、训练导出或全量 CLI。仅新增本组两个审查产物。

## 证据与局部验证

最新冻结证据：`/Users/bytedance/trae_projects/early_season_training_2026-10-28/full_cli/latest_*.json.gz`。

- 当前九个审查文件的 SHA256 均与该冻结执行 `execution_provenance.manifest.code_hashes` 一致。
- 用当前 `restore(..., evidence_mode="research")` 还原全部 390 个三盘合格入口状态，无失败。这里是研究恢复，不提升为认证证据。
- 当前训练 361 行的内容 fingerprint、数据声明 SHA256、策略 `training_sha256` 三者一致：`af030f572f5a0a8c4c905facd5db85d128fe6967c0bb1023e61846f67e9139ff`。
- 读取既有早期训练、节奏、状态修正报告；旧 `failure_diagnosis/report.md` 中“空账本验收”和“德法节奏全空”的描述已被后续代码修复，不重复报告旧缺陷。
- 运行 `.venv/bin/python3 -B -m unittest test_draw_classifier test_draw_joint_model test_draw_state_fusion_repair test_draw_early_season test_adjustment_ledger test_outcome_calibration`：76 项通过，4.904 秒。测试通过不等于下面边界已覆盖。
- 三条缺陷另做当前局部函数复现；未启动完整预测或网络取盘。所有模型拟合只在内存中进行，用于查看当前训练前缀尺度和参数，没有写出模型。

冻结汇总是历史重建：393 场、390 合格、3 阻断，212/390 单选命中，实际平局 94 场，选平 11、命中平局 6。不能把这些数字当成新特征上线后的独立实战收益。

## 缺陷 1：意甲桥接返回契约

位置：[inference_draw_guard.py:70-109](file:///Users/bytedance/trae_projects/europe_leagues/domain/inference_draw_guard.py#L70-L109)、[668-670](file:///Users/bytedance/trae_projects/europe_leagues/domain/inference_draw_guard.py#L668-L670)；直接调用：[inference.py:1392-1420](file:///Users/bytedance/trae_projects/europe_leagues/domain/inference.py#L1392-L1420)。

局部输入：主/平/客 `[0.35,0.33,0.32]`、意甲 `level_ball`、防平市场信号、欧赔 `[2.7,2.8,2.9]`、总球 2.25、小球概率 0.6。桥接后返回 `[0.3288,0.3512,0.32]`，平局为数值首选，`qualified=true`，但 `applied=false`。主调用方据此恢复入口概率。

这不是授权不足：候选在进入账本之前已被错误标记为无改动。最新冻结中没有该 bridge 信号，不能量化已造成多少漏判。建议修正返回契约，再保留既有阶段限幅、联赛权限和账本仲裁；不要通过直接绕过账本补救。

## 缺陷 2：决策锁与概率首选混用

位置：[adjustment_ledger.py:62-115](file:///Users/bytedance/trae_projects/europe_leagues/domain/adjustment_ledger.py#L62-L115)、[178-183](file:///Users/bytedance/trae_projects/europe_leagues/domain/adjustment_ledger.py#L178-L183)、[223-248](file:///Users/bytedance/trae_projects/europe_leagues/domain/adjustment_ledger.py#L223-L248)。

局部复现：

```text
baseline = [0.40, 0.35, 0.25]
arbitrate_decision(draw) -> accepted, decision_top=draw, flip_target=draw
apply(temperature=1.1, allow_flip=False) -> accepted
current = [0.394015686, 0.348974392, 0.257009922]
final_decision=home_win, flip_target=draw
```

数值首选未变，所以两个翻转检查都跳过，决策方向却被覆盖。快照恢复也没有核对条目 `top_before` 与此前决策的连续性。

当前直接调用：[inference.py:1875-1898](file:///Users/bytedance/trae_projects/europe_leagues/domain/inference.py#L1875-L1898) 的已启用球队属性路线可以提交决策改判，随后 [1964-1973](file:///Users/bytedance/trae_projects/europe_leagues/domain/inference.py#L1964-L1973)、[2020-2022](file:///Users/bytedance/trae_projects/europe_leagues/domain/inference.py#L2020-L2022) 执行概率调整。主输出排序与账本决策可能进一步分离。

特别排除误报：英超旧 `draw_promote` 已在 [premier_league/strategy.py:156-160](file:///Users/bytedance/trae_projects/europe_leagues/domain/league_strategies/premier_league/strategy.py#L156-L160) 禁用，不能宣称旧提平在当前英超实战被温度层翻回。最新冻结无已接受 `decision_only` 条目，也无入口 `final_decision != argmax`，所以本条不宣称该批历史输出已受影响。

建议把概率首选、最终决策及决策预算约束明确分开，修正同首选概率更新对最终决策的覆盖，并增加决策连续性恢复校验。`arbitrate_decision` 只检查最小改判成本而不预留成本是进一步设计局限，本次不另计一条缺陷或主张扩大预算。

## 缺陷 3：Top1训练入口与账本实际输入不一致

位置：[outcome_calibration.py:363-374](file:///Users/bytedance/trae_projects/europe_leagues/domain/outcome_calibration.py#L363-L374)。

生产端：[inference_utils.py:70-111](file:///Users/bytedance/trae_projects/europe_leagues/domain/inference_utils.py#L70-L111) 先填写温度候选 `after`；[inference.py:2016-2045](file:///Users/bytedance/trae_projects/europe_leagues/domain/inference.py#L2016-L2045) 再仲裁，没有把该字段替换为实际账本输出。冻结端：[result_manager_archive.py:79-81](file:///Users/bytedance/trae_projects/europe_leagues/result_manager_archive.py#L79-L81)。直接消费者：[enhanced_prediction_workflow.py:1156-1167](file:///Users/bytedance/trae_projects/europe_leagues/enhanced_prediction_workflow.py#L1156-L1167) 自动建立 Top1 模型。

最新冻结中六场温度候选与账本实际输出不同：意甲 2、西甲 1、法甲 3。法甲三场有 `top1.before`，构建器优先选该入口，不能把六场都说成错误训练输入。意甲/西甲关闭 Top1 时没有 `before`，才落入本条错误回退。

明确样本：`serie_a_20260920_帕尔马_热那亚`，温度 0.8：

```text
diagnostic.after = [0.427594269, 0.326619003, 0.245786729]
ledger.after     = [0.420155,    0.323910,    0.255935]
reason = applied_with_budget_cap
top1 = disabled_by_policy
```

用该样本数值局部复现构建器，记录源为 `outcome_after`，确认读取前者。归档校准会跨联赛建立全局分组，意甲/西甲自身不启用 Top1 不代表这些样本不会影响法甲全局基线。冻结历史重建本身不能直接拿去认证学习；局部验证只隔离入口选择分支，不伪造认证记录。

建议缺失 `top1.before` 时使用执行认证绑定的真实温度阶段或其账本实际 `after`。最终概率还可能受后续平局层影响，不应无条件当作 Top1 入口。

## 五信号 Ridge 与分类重分配

契约：[draw_joint_model.py:30-67](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_joint_model.py#L30-L67)、[draw_classifier.py:32-82](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_classifier.py#L32-L82)、[draw_research.py:166-172](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_research.py#L166-L172)。

- 固定市场平局 logit 系数为 1，不再学习市场偏置的系数。五个残差信号各有数值项与缺失标志，共 11 个系数；“五信号”不是五个参数。
- 均值/尺度只用同联赛、查询日前训练前缀；预测复用同一 artifact。非缺失值使用 `(v-center)/scale` 后截断到 `[-4,4]`，缺失数值填标准化零并另置缺失标志。不用赛后全量尺度。
- Ridge=0.15 作用于非截距系数，未做类别重采样。尺度下限 `max(0.05, sd)` 不是严格单位方差标准化：西甲 `paired_draw_change` 当前 91 个值、sd=0.018794、scale=0.05，标准化方差约 0.1413；同等信息效应相对单位方差尺度受到约 7.08 倍系数惩罚。该项 beta=-0.038389，未被直接删除。
- 尺度下限和截断可防止短样本、小波动放大，属于稳定性/过拟合防护；也会使小尺度盘口信号更弱、系数不具单位不变性。本次未认定它为确定 bug，未修改尺度、反号或为了选平重训。建议预先固定尺度方案后做同联赛日期外消融及稳定性报告。
- [draw_classifier.py:85-96](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_classifier.py#L85-L96) 保留已有胜负条件比例：令较强胜负侧条件占比为 `s`，平局排第一需 `q >= s/(1+s)`，门槛从约 1/3 接近 1/2；并列时 Python argmax 的顺序还需考虑主胜优先。q=0.30 是风险信号，不够成为三分类首选，不是输出重分配错误。
- 固定低风险阈值不能强制类别排序：[draw_classifier.py:100-134](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_classifier.py#L100-L134)。完整正式链用实际候选概率及账本，不应把研究 adaptive threshold 当上线授权。

当前 10-28 日前训练覆盖（非空条数；不是已获部署资格）：

| 联赛 | 总训练 / 平局 | 真实进球差 | xG差 | 关键其他真实信号 |
|---|---:|---:|---:|---|
| 英超 | 73 / 19 | 49 | 49 | 近期平局率49 |
| 西甲 | 91 / 27 | 65 | 65 | 热门升水68，配对平赔91 |
| 意甲 | 74 / 12 | 47 | 44 | 休息日差47 |
| 德甲 | 56 / 11 | 非所选信号 | 36 | 进球节奏27，xG节奏27 |
| 法甲 | 67 / 17 | 非所选信号 | 43 | 进球节奏36，xG节奏34，近期平局率45 |

部分早期行缺真实特征但仍进入训练并带缺失标志；全样本达到30/5不等于每个特征有30条成熟事实。这是需要统计监控的模型识别局限，不是代码承诺了完整特征训练后又偷偷缺失。

## 早期训练与成熟门

位置：[draw_joint_model.py:43-50](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_joint_model.py#L43-L50)、[70-123](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_joint_model.py#L70-L123)、[draw_market_model.py:215-225](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_market_model.py#L215-L225)。

- 完整模型：同联赛此前至少30场、平/非平各至少5场。德法早期模型：至少8场、两类各至少2场，只拟合中性先验收缩截距，始终 monitor_only；不能申请预算、不能改判。只计算出概率而不提交是显式授权防护，不是死路由。
- 早期截距并不保证上调：德甲既有44场早期研究中的18场平均由市场20.56%降到18.74%；法甲26场由24.71%升到26.76%；两者没有新增选平。解决早期可计算性不等于改善条件区分。
- 当前查询基本均值要求两队各至少3场进球与xG；德法还各需至少4场事实形成自适应节奏。4-5场用两个2场窗口并收缩0.4；6-7场用两个3场窗口收缩0.6；至少8场恢复最近5场对比前3-5场，不重叠。位置：[draw_history.py:18-55](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_history.py#L18-L55)、[168-188](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_history.py#L168-L188)。
- 前三联赛所选五信号不依赖旧 pace_change，不能因它为空一律拒绝；德法新版明确要求 adaptive_pace 版本及 available。旧“德法节奏全部空”结论已过时。
- 最新冻结：英超成熟候选41，西甲59，意甲47，德甲21，法甲37；德甲早期18、法甲26。法甲37是训练可计算，不等于全部节奏成熟；既有节奏研究只有34场进入完整节奏对照。
- 当前窗口只使用当前赛季、严格前日 SoT 和身份核验 xG：[draw_history.py:64-142](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_history.py#L64-L142)。晚取得的历史xG重建不是原时点已获特征证据，不拿其反事实结果授权上线。

## 资格、预算锁与零误伤门的可达性

位置：[draw_market_model.py:75-110](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_market_model.py#L75-L110)、[128-156](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_joint_model.py#L128-L156)、[163-197](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_joint_model.py#L163-L197)、[draw_market_model.py:243-279](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_market_model.py#L243-L279)。

1. 同类盘口桶固定为低总球均衡、热门升水且多数公司升水、配对平赔概率上升三轴。至少3场且市场首选错失率>=45%才允许调整。这衡量热门方向错失，不是平局率；把该错失率说成模型平局胜率是错误解释。缺失变化在桶里被归到false，形成粗分桶局限，但模型数值缺失标志仍保留；未凭粗分桶设计另报确定 bug。
2. 联合门需至少20个此前OOF、至少5个真实平局、救回至少2、误伤0，NLL/Brier同时不差于reference及市场。零误伤是严格推广/过拟合防护；没通过不能当成逻辑错误。
3. 当前361条bootstrap没有验证入口状态，因此可供历史训练但不能构成认证上线验收；冻结中成熟候选的认证 gate.n=0 符合这一边界，不是模型把“验收不通过”当作错误。研究状态恢复成功也不改变 `deployment_authorized=false`。
4. 此后认证赛前冻结、执行版本、状态绑定、身份和历史成熟同时通过，才追加可用证据：[draw_market_model.py:140-191](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_market_model.py#L140-L191)、[draw_validation_state.py:24-55](file:///Users/bytedance/trae_projects/europe_leagues/domain/draw_validation_state.py#L24-L55)。即使当前新模型未调权也可冻结成熟候选观测，所以不是必须先上线才能收集上线证据的循环依赖。
5. 局部合成门可达性检查：baseline/market=[0.4,0.3,0.3]、q=0.5，经10%预算投影后为[0.342857,0.4,0.257143]；20条真实标签为draw的合成评估通过固定门。仅证明数值门不恒假，不证明真实未来数据能通过，也未构造认证授权。
6. 预算以更早原始融合锚点计算全局净质量迁移，不是当前概率差，也不是逐阶段累计路径长度。德甲11%，其余默认10%：[bundesliga/strategy.py:76-78](file:///Users/bytedance/trae_projects/europe_leagues/domain/league_strategies/bundesliga/strategy.py#L76-L78)。同一来源去重、一次改判、经验锁和预算投影后的方向复查均是授权/风险限制。上次已修正的预算投影二次翻转漏洞不重报，本次仅报告决策与概率分离时的残余问题。
7. 西甲联合门不通过时保留原市场保护模型，其他四联赛保持既有综合概率。`selected_model`、`selected_probabilities` 与 `joint_applied` 区分实际采用模型，新模型可用而未应用并非显示 bug。

## 方向校准能否提高召回

当前 [outcome_calibration.py:43-50](file:///Users/bytedance/trae_projects/europe_leagues/domain/outcome_calibration.py#L43-L50) 正温度变换严格单调，正常数值范围不改变类别排序；[107-141](file:///Users/bytedance/trae_projects/europe_leagues/domain/outcome_calibration.py#L107-L141) Top1校准显式保留首选及其他侧比例。直接调用还设置 `allow_flip=False`：[inference.py:2020-2022](file:///Users/bytedance/trae_projects/europe_leagues/domain/inference.py#L2020-L2022)、[2075-2077](file:///Users/bytedance/trae_projects/europe_leagues/domain/inference.py#L2075-L2077)。

因此这两层不能直接增加平局单选召回。它们可以改变置信度、概率质量和之后候选的入口分布；下游平局层仍需获得认证、模式及预算资格。要研究改判，必须另定义可改变类别排序的有监督模型与认证方案，不能把校准温度当作提高平局召回的旋钮。

原状态修正共同201场研究：新精简原始候选107命中、选平28、平局命中9；真实入口账本后110命中、选平8、平局命中4；正式参考111命中、平局命中4/43。德法新节奏研究55场没有新增平局命中。以上说明信息区分和执行风险均限制召回，但不是解除合法门控的证据。

建议优先修复本组三条契约缺陷，再维护“训练前缀、各信号有效数、候选排序、模式资格、认证状态、账本接受/拒绝原因”的分层观测。固定研究方案后只用未来同版本赛前冻结评价平局召回、精度、总命中和NLL/Brier，不反复按本批94个平局选择阈值。
