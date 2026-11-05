# 第118轮：固定残差均值与本场参考坐标

## 研究边界

本轮检验本场参考坐标是否带来增量信息。前置诊断已核对观察值的坐标还原，但这不能证明胜平负模型提升。仍以全部258场真实三盘队列为分母、168场命中为超过65%的门槛。历史队列已经反复查看，不具备独立留出资格；结果仅作为历史研究，不自动激活生产。

## 唯一新增机制

继承第116轮固定拆分均值与111–116完整父链，在8维残差均值之后附加8维本场参考。每队每过程按进攻、反向防守两个方向读取赛前同联赛状态，计算log1p(主客基准×对手因子)。先排列四个主客差，再排列四个主客平均；过程维度16，联合原生特征维度114。

参考读取目标联赛、日期、赛季、主客球队ID与之前原始观测。状态窗口365天、半衰60天、6场先验、24次阻尼更新全部沿用OutcomeHistory。旧季至少间隔2个北京日，2026季至少间隔1个北京日；不得读取目标日赛果或过程统计。

第117轮配对权重不参与本轮。第116轮月初冻结攻防权重、四周趋势、旧季0.25权重及当前季1权重保持不变。三个规格为纯过程ridge0.03、市场偏移ridge0.3、联合市场偏移ridge0.3，截距0.1、偏移界0.6和固定25%融合均不变。报告第116轮三个纯规格与既有固定融合对照，禁止按事后联赛赢家拼接。

## 核验范围

预检完整重建3686条特征并核对22116条冻结父记录。新增参考逐通道用标量math.log1p独立核算；独立解码主客坐标；按原始记录枚举每场参考的依赖窗口。历史状态继续使用独立字典累加校验张量实现，审计包含本场新增状态以及全部历史嵌套依赖。

正式评估覆盖258目标、88个联赛日折、264个模型拟合。复算每个拟合的缩放和目标标量概率；每个联赛首折逐坐标检查梯度。全部264次目标结果污染测试、88次同日及未来原始结果污染测试、88次月初权重污染测试必须通过；污染后的参考、依赖及历史状态逐项比较。

概率核验独立复算NLL、Brier和ECE；整日风险核验列全部分母、主平客混淆、误报、相对94新增与丢失及整日bootstrap描述区间。最后重新核对来源散列并复读全部报告行。整日区间不校正所有历史轮次选择偏差，不作为未来成功概率。

## 当前执行状态与证据入口

实现和依赖导入检查通过；源码索引包含720个Python来源。全量预检PASS：29488个独立参考坐标、29488个主客还原、1035833条本场参考依赖、22116条冻结父记录、367644条历史状态嵌套依赖及全部258真实三盘通过；1387项来源散列一致。

完整流程退出0并PASS：258目标、88折、264拟合与264目标污染不变、88未来及88月初权重污染不变、264缩放、774标量概率、2235梯度坐标、128概率指标组和128风险指标组通过。全部16行报告与原文一致，末次2781项来源散列核对通过。

三个纯规格为123/258、133/258、130/258。最高新固定融合reference_mean_joint_offset_round94_25为147/258（56.9767%），低于116同融合149/258以及94最佳153/258。NLL0.962633，Brier0.571486，ECE0.051263；主平客命中96/6/45、平局误报2、客胜误报41，较94新增4丢失10。31北京日10000次整日bootstrap准确率描述区间50.4715%–63.5001%，相对94差值-4.4177至+0.4609个百分点；未修正历史选择偏差。

本场参考坐标无已证Top1增益。纯过程模型NLL较116恶化，联合纯规格NLL较116改善但命中相同；不能以概率质量局部变化宣称方向提升。仍保留153/258历史最佳和168目标，差15场，未激活生产。

- [预登记](file:///Users/bytedance/trae_projects/change_direction_round118_preregistration_2026-11-01.md)
- [参考坐标实现](file:///Users/bytedance/trae_projects/europe_leagues/scripts/research_change_reference_mean_history.py)
- [因果评估实现](file:///Users/bytedance/trae_projects/europe_leagues/scripts/research_change_causal_reference_mean.py)
- [执行流程](file:///Users/bytedance/trae_projects/europe_leagues/scripts/research_change_reference_pipeline.py)
- [前置参考诊断](file:///Users/bytedance/trae_projects/change_direction_fixture_reference_verification_2026-11-01.json)
- [本轮全量预检](file:///Users/bytedance/trae_projects/change_direction_round118_preflight_2026-10-31.json)
- [本轮完整流程回执](file:///Users/bytedance/trae_projects/change_direction_round118_pipeline_2026-11-01.json)
- [本轮完整模型核验](file:///Users/bytedance/trae_projects/change_direction_round118_verification_2026-10-31.json)
- [本轮整日风险](file:///Users/bytedance/trae_projects/change_direction_round118_day_risk_audit_2026-10-31.json)
