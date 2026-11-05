# 改判场景局部门控试验（2026-11-01）

本轮复用已验证的真实前序OOF修正，固定4类门控×4组模型。门控只作用于新增主/客胜→平局改判，其余比赛保留原概率，避免对所有比赛统一修正。研究队列此前已多轮观察，不自动上线。

实际结果：仅概率优势过滤的总平局修正为149/258、平局命中8、误报9；它比未门控148/258、误报11略好，但仍差于153/258、误报3的基准。历史门控全部启用0场，前序同类支持最多1场，无法满足至少4/8场要求。仅过滤1:1修正拒绝全部2场新改判，恢复基准，没有新增命中。

## 对照与门控结果

| 方案 | 命中/258 | 平局命中/误报 | 1:1命中 | NLL | Brier | 实际启用 |
|---|---:|---:|---:|---:|---:|---:|
| round94_best | 153 | 8/3 | 2 | 0.963128 | 0.571365 | — |
| oof_draw_ridge3.0 | 148 | 9/11 | 2 | 0.963612 | 0.572655 | — |
| oof_draw_ridge12.0 | 147 | 8/11 | 2 | 0.965999 | 0.573802 | — |
| oof_one_one_ridge3.0 | 151 | 8/5 | 2 | 0.964679 | 0.572605 | — |
| oof_one_one_ridge12.0 | 151 | 8/5 | 2 | 0.965075 | 0.572744 | — |
| oof_draw_ridge3.0_margin_only | 149 | 8/9 | 2 | 0.965787 | 0.573563 | 6 |
| oof_draw_ridge3.0_local_net4 | 153 | 8/3 | 2 | 0.963128 | 0.571365 | 0 |
| oof_draw_ridge3.0_direction_net8 | 153 | 8/3 | 2 | 0.963128 | 0.571365 | 0 |
| oof_draw_ridge3.0_local_noloss4 | 153 | 8/3 | 2 | 0.963128 | 0.571365 | 0 |
| oof_draw_ridge12.0_margin_only | 149 | 8/9 | 2 | 0.965129 | 0.573033 | 6 |
| oof_draw_ridge12.0_local_net4 | 153 | 8/3 | 2 | 0.963128 | 0.571365 | 0 |
| oof_draw_ridge12.0_direction_net8 | 153 | 8/3 | 2 | 0.963128 | 0.571365 | 0 |
| oof_draw_ridge12.0_local_noloss4 | 153 | 8/3 | 2 | 0.963128 | 0.571365 | 0 |
| oof_one_one_ridge3.0_margin_only | 153 | 8/3 | 2 | 0.963128 | 0.571365 | 0 |
| oof_one_one_ridge3.0_local_net4 | 153 | 8/3 | 2 | 0.963128 | 0.571365 | 0 |
| oof_one_one_ridge3.0_direction_net8 | 153 | 8/3 | 2 | 0.963128 | 0.571365 | 0 |
| oof_one_one_ridge3.0_local_noloss4 | 153 | 8/3 | 2 | 0.963128 | 0.571365 | 0 |
| oof_one_one_ridge12.0_margin_only | 153 | 8/3 | 2 | 0.963128 | 0.571365 | 0 |
| oof_one_one_ridge12.0_local_net4 | 153 | 8/3 | 2 | 0.963128 | 0.571365 | 0 |
| oof_one_one_ridge12.0_direction_net8 | 153 | 8/3 | 2 | 0.963128 | 0.571365 | 0 |
| oof_one_one_ridge12.0_local_noloss4 | 153 | 8/3 | 2 | 0.963128 | 0.571365 | 0 |

## 门控支持度

| 方案 | 原始新增改平 | 概率优势通过 | 最大前序同类样本 |
|---|---:|---:|---:|
| oof_draw_ridge3.0_margin_only | 9 | 6 | 0 |
| oof_draw_ridge3.0_local_net4 | 9 | 6 | 1 |
| oof_draw_ridge3.0_direction_net8 | 9 | 6 | 1 |
| oof_draw_ridge3.0_local_noloss4 | 9 | 6 | 1 |
| oof_draw_ridge12.0_margin_only | 8 | 6 | 0 |
| oof_draw_ridge12.0_local_net4 | 8 | 6 | 1 |
| oof_draw_ridge12.0_direction_net8 | 8 | 6 | 1 |
| oof_draw_ridge12.0_local_noloss4 | 8 | 6 | 1 |
| oof_one_one_ridge3.0_margin_only | 2 | 0 | 0 |
| oof_one_one_ridge3.0_local_net4 | 2 | 0 | 0 |
| oof_one_one_ridge3.0_direction_net8 | 2 | 0 | 0 |
| oof_one_one_ridge3.0_local_noloss4 | 2 | 0 | 0 |
| oof_one_one_ridge12.0_margin_only | 2 | 0 | 0 |
| oof_one_one_ridge12.0_local_net4 | 2 | 0 | 0 |
| oof_one_one_ridge12.0_direction_net8 | 2 | 0 | 0 |
| oof_one_one_ridge12.0_local_noloss4 | 2 | 0 | 0 |

margin_only仅根据赛前概率优势过滤，不具备历史收益验证；即便该对照改善也不能视为合格上线门。历史门另要求前序同联赛、同原方向改判的新增命中超过原命中损失、新增命中至少为误报两倍、NLL/Brier不差，局部零损失门还要求历史原命中损失0场。

## 原始修正的可挽回范围

- oof_draw_ridge3.0：原始可新增命中1场，原命中损失6场。门控仅从原始改判中筛选，不能创造原始模型从未提出的新平局命中。
- oof_draw_ridge12.0：原始可新增命中0场，原命中损失6场。门控仅从原始改判中筛选，不能创造原始模型从未提出的新平局命中。
- oof_one_one_ridge3.0：原始可新增命中0场，原命中损失2场。门控仅从原始改判中筛选，不能创造原始模型从未提出的新平局命中。
- oof_one_one_ridge12.0：原始可新增命中0场，原命中损失2场。门控仅从原始改判中筛选，不能创造原始模型从未提出的新平局命中。

## 结论

满足本批准确率、平局命中、误报和NLL/Brier研究条件的历史门控候选：无。
未启用只说明缺少可重复证据，不能表述为平局修复成功。预测未发生改判的场次保持原概率；固定概率优势过滤的收益代价及完整256场子集均保留在summary.json。逐场门控原因、前序证据ID见decisions.json。
当前不修改生产模型。
