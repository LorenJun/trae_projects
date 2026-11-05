# 移除阶段交互后的重新验证

本轮只训练跨季完整胜平负模型：12项方向特征＋截距，
没有阶段、赛季指示或任何交互列。共重新训练88份联赛/比赛日制品；
25–26数据仍按0.25权重参与，未同时调整L2或类别权重。

| 同180场三盘样本 | 总命中 | 准确率 | 客胜命中/55 | 平局命中/误报 | NLL↓ | Brier↓ |
|---|---:|---:|---:|---:|---:|---:|
| 本轮无交互 | 79 | 43.89% | 17 | 3 / 11 | 1.054845 | 0.628243 |
| 上轮阶段交互冻结对照 | 80 | 44.44% | 17 | 4 / 11 | 1.065167 | 0.634389 |
| 原门控冻结对照 | 84 | 46.67% | 19 | 2 / 3 | 1.035018 | 0.619079 |

移除阶段交互使概率损失改善，但总命中少1场、客胜命中不变，
仍未达到原门控对照。结果与此前无交互模型逐场一致。

五联赛命中分别为英超13/35、西甲23/54、意甲21/44、德甲10/21、法甲12/26。
全部260场仅特征诊断106场命中（40.77%），不得混称为三盘验收。
输入为1130条旧季合格特征、260条当前特征；当前144场球队历史不足仍未入队。

独立从原始赛程/xG复算特征与概率，最大差0；五联赛末日制品重新拟合，
最大系数差0。训练队列、原始散列及同日排除通过，泄漏违规0。
88份制品均仅包含`no_interaction`模型，每类13个系数，
没有训练阶段交互或其他诊断模型。产物保留旧阶段方案的冻结概率仅用于比较，
这些概率不进入本轮训练或推理。

相关回归25项通过，源码归属与入口检查通过。
未修改生产激活记录；本轮为历史重训验证，不是新的线上冻结验收。

[指标证据](computer:///Users/bytedance/trae_projects/direction_no_interaction_revalidation_2026-10-31/metrics.json) ·
[独立复核](computer:///Users/bytedance/trae_projects/direction_no_interaction_revalidation_2026-10-31/independent_verification.json)

复现：

```bash
.venv/bin/python3 -B europe_leagues/scripts/research_direction_away_diagnosis.py \
  --primary-only --source direction_season_transfer_2026-10-31 --output <新目录>
.venv/bin/python3 -B europe_leagues/scripts/verify_direction_away_diagnosis.py \
  --source direction_season_transfer_2026-10-31 --output <上述新目录>
```
