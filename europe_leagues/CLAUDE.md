# CLAUDE.md

本项目的 AI 引导说明统一维护在 **[AGENTS.md](AGENTS.md)**，请以它为准（避免多份引导文档内容漂移）。

2.0 追加账本、发布/DAG、真实资格与未完成边界见
[V2_IMPLEMENTATION_STATUS](docs/V2_IMPLEMENTATION_STATUS.md)；旧三盘完整不能替代新发布资格。

快速指引：

- **上手引导 / 命令 / 约定 / 避坑**：见 [AGENTS.md](AGENTS.md)
- **架构地图 / 数据流 / 分层职责**：见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **逐文件源码归属 / 活动入口 / 结构检查**：见 [docs/SOURCE_LAYOUT.md](docs/SOURCE_LAYOUT.md) 和 [全量索引](docs/SOURCE_INVENTORY.md)
- **按场景找文档**：见 [docs/INDEX.md](docs/INDEX.md)
- **系统总览**：见 [README.md](README.md)

关键红线（详见 AGENTS.md 第 6、7 节）：

1. 欧赔、亚盘、大小球三盘任一缺失时禁止正式预测与持久化。
2. SoT（`<league>/teams_{season}.md`）只经 `result_manager.py::ResultManager` 读写。
3. `harness/` 闭环观测/护栏代码必须全程 try/except 隔离，不得阻断 nightly 主预测。
4. 静态配置（如 `config/review_bias_config.json`）只读，运行期产物落 `.okooo-scraper/runtime/` 旁路。
5. 改命令面改 `app/cli.py`，不改外壳 `prediction_system.py`。
6. 测试用 unittest：`python3 -m unittest discover -s . -p "test_*.py"`。
7. 定时预测当前链路、实际 launchd 配置和模型更新边界见
   [调度现状](docs/SCHEDULER_CURRENT.md)；影子实验不得自动转为正式调权。
