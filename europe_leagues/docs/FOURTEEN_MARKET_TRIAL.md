# 14场用户授权盘口试运行

本入口使用现有轻量三盘盘口模型，仅本期交付；`production_qualified=false`。
真实欧赔、亚盘、大小球以及比赛身份、状态、开球时间核验仍然执行。

```bash
../.venv/bin/python3 -B app/cli.py predict-fourteen-issue \
  --issue 26158 --issue-source sfc --issue-market-trial \
  --issue-output /Users/bytedance/trae_projects/fourteen_26158_prediction.md --json
```

默认重新采集全部未开球场次，不自动复用已有报告。
只有显式添加 `--issue-trial-resume` 才复用已完成结果；恢复前复查快照散列、
三盘、来源页身份/时间和原赛前持久化门。恢复结果保留原采集时点，
不能称为最新刷新；证据失效的场次重新采集，已开球则阻断。

每批快照保存至 `.okooo-scraper/snapshots/runtime_only/trial_runs/<issue>/<run_id>/`，
目录独立。覆盖同一输出文件前，将原 JSON/Markdown 复制到本批目录。
输出 JSON 与 Markdown 分别原子替换，同一输出路径使用非阻塞进程锁；
JSON 为权威批次记录，两个文件不是跨文件事务，应核对更新时间。

状态区分 `running`、`complete`、`partial`、`failed`、
`access_verification_required`，并列出 `pending_slots`。
遇到访问验证停止后续采集，不自动绕过验证。

概率口径：

- 胜平负为轻量盘口模型估计，尚未取得本期/该联赛校准验收。
- 比分模板仅排序，`score_probability_semantics=heuristic_rank_only`；
  `top_scores` 保留 `[比分, null]`，不输出固定20%之类伪事件概率。
- 大小球两侧价格归一化值为 `price_implied_weight`，非赢盘概率；
  亚洲整数与四分之一盘口存在走水和拆分注，不能从两侧价格推得完整结算分布。
- 两版聚合赔率比较应核对原生公司 ID 集合；集合变化时不能把全部变化归因于变盘。
  输出 `market_comparison_basis` 核对已记录的公司集合，集合变化自动提示；
  缺少公司信息显示未核验，不用名称猜原生ID。

旧赛前冻结报告保留；展示纠错另生成文档并注明原批次，不倒签新预测。
