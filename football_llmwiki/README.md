# 足球盘口与历史复盘 LLMWiki

[进入知识库](wiki/index.md) · [项目管理](PROJECT_MANAGEMENT.md) · [先看风险与缺口](wiki/gaps.md) · [历史首批解读](annotations/first_review.md) · [盘口概念与规则版本](annotations/market_rules.md)

2026-11-24 复核：首批 674 条归档按当前源资格检查，回顾与严格赛前可用样本均为 0。历史解读保留原生成日的观察，引用时必须重查案例资格；退出当前统计的模式只显示失效提示，不沿用旧分母。

这套知识库把项目已有证据编译为互相链接的 Markdown：按联赛找模式，沿模式找案例，再沿案例回到冻结证据。适合让 LLM 回答“这种变盘出现过哪些反例”“西甲与德甲有什么不同”“某条复盘结论有哪些证据”。可在编辑器或 Obsidian 中打开整个文件夹。

原始资料 → 精简证据与原文副本 → 联赛/模式/案例页 → 人工解读与矛盾登记。没有调用外部模型 API；本轮已完成首批整理，后续由本地工具刷新事实，LLM 在引用事实的基础上补充解释。

- `raw/`：只追加的内容寻址证据；整条归档保存逻辑散列，不复制大型 DOM/RAG。
- `wiki/`：工具维护的联赛、盘口模式、案例、来源与缺口页。
- `annotations/`：人工与 LLM 解读，刷新时保留。
- `manifest.json`：源版本、案例、资格、知识可用时间与页面散列。
- `log/`：每次有变化的编译记录。
- `AGENTS.md`：给后续 LLM 的摄取、检索与引用规则。

所有统计是独立派生的回顾观察，`production_qualified=false`。未接入在线预测或概率调权；它不能替代现行模型资格、真实三盘和时间门禁。原始项目数据只读。

同场多份归档全部保留，但统计只选一个版本：优先赛前证据完整版本，其次按源时间、源键确定顺序，不按赛果好坏挑选。模式按赛季分别分桶，不能把多个版本或不同赛季重复计为独立样本。

运行命令（从任何目录执行）：

```bash
/Users/bytedance/trae_projects/.venv/bin/python3 -B /Users/bytedance/trae_projects/football_llmwiki/tools/wiki.py build
/Users/bytedance/trae_projects/.venv/bin/python3 -B /Users/bytedance/trae_projects/football_llmwiki/tools/wiki.py lint
/Users/bytedance/trae_projects/.venv/bin/python3 -B /Users/bytedance/trae_projects/football_llmwiki/tools/verify.py
/Users/bytedance/trae_projects/.venv/bin/python3 -B /Users/bytedance/trae_projects/football_llmwiki/tools/wiki.py query --league la_liga --text home_deepen
/Users/bytedance/trae_projects/.venv/bin/python3 -B /Users/bytedance/trae_projects/football_llmwiki/tools/wiki.py query --mode predict --before 2026-11-13 --league la_liga
```

日常维护推荐一条命令：

```bash
/Users/bytedance/trae_projects/.venv/bin/python3 -B /Users/bytedance/trae_projects/football_llmwiki/tools/wiki.py refresh
/Users/bytedance/trae_projects/.venv/bin/python3 -B /Users/bytedance/trae_projects/football_llmwiki/tools/wiki.py status
```

`refresh` 顺序执行 build、lint、verify；任一步失败立即停止并返回失败状态。`status` 展示来源新鲜度、验收是否仍有效、联赛覆盖和缺口，未完成验收时返回非零状态。

构建和检索共用维护锁，并发操作明确返回 busy。生成页在内存中编译，发布前登记 `log/pending_build.json`，清单最后提交；进程中断后重新 build 可恢复，发现人工修改则阻断。缺失生成页可重建，未登记文件禁止覆盖。`raw/` 内容与首次知识时间保持只追加，来源原文按字节冻结。锁文件属于维护设施，不应在操作运行中删除。

查询校验清单案例与冻结投影、源记录散列、文档、页面登记、资格和全部分母。`--limit` 必须为正数，返回 `selected`、`returned` 与 `truncated`，截断案例展示不会截断统计分母。`predict` 不允许 `--include-gaps`，无效日期与未知联赛明确报错。

维护回归检查（临时知识库，不写正式源）：

```bash
/Users/bytedance/trae_projects/.venv/bin/python3 -B -m pytest \
  /Users/bytedance/trae_projects/football_llmwiki/tools/test_wiki.py -p no:cacheprovider
```

`research` 为回顾模式，可使用赛后生成资料，但分布不能称为模型准确率；`predict` 同时要求可信赛前证据、知识首次可用日期与源比赛日期严格早于截止日。今天整理的知识无法用于昨天的历史回放。检索会重新计算所选案例分布，不直接读取含未来案例的模式页聚合；源数据或工具改变时拒绝陈旧查询。

后续可以直接向 LLM 提问：

> 先 lint，再查询西甲主向升盘案例。列出三盘变化、知识时间、反向赛果和证据缺口；区分盘口信号、原模型首选及本轮解读。把有引用的总结写到 annotations/，不要改 raw/ 或线上权重。

本地文档、源归档与生成知识的权限边界均见 [AGENTS.md](AGENTS.md)。
整体知识治理、更新触发与生产候选边界见
[盘口知识管理契约](../europe_leagues/docs/KNOWLEDGE_MANAGEMENT.md)。
