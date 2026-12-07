# 工程任务验证入口

所有验证均复用仓库现有脚本，项目内没有工程角色运行器，也不允许新建模型派发进程。
运行前重新核对脚本帮助与签名；证据目录必须是新目录，存放在工作区外（如 `$TMPDIR` 下）。
解释器统一为工作区共享 venv：`/Users/bytedance/trae_projects/.venv/bin/python3`（Python 3.13）。

## 1. 命令清单

```bash
cd /Users/bytedance/trae_projects/europe_leagues
PY=../.venv/bin/python3

# （1）开发直接影响的专项；模块列表由本次 QA 计划确定
$PY -B -m unittest test_market_repair_budget test_prematch_pilot

# （2）源码归属、静态引用、入口与保留证据；只读检查
$PY -B scripts/check_source_layout.py

# （3）文档链接、CLI 片段、保留证据散列与状态/索引一致性；只读检查
$PY -B scripts/check_project_consistency.py

# （4）QA 完整隔离源码副本与全量回归（macOS 沙箱禁外网，证据写入新目录）
$PY -B scripts/audit_source_checkout.py \
  --output "$TMPDIR/engineering-TASK_ID-REVISION" \
  --regression-timeout 1800
# 仅核对结构和帮助入口、不跑全量时加 --entries-only
# 依赖安装/打包类改动加 --install-core，在独立 venv 中按 requirements-core.lock.txt 验证
```

### 直接全量回归（不经隔离副本时）

```bash
cd /Users/bytedance/trae_projects/europe_leagues
../.venv/bin/python3 -B scripts/run_regression.py \
  --output "$TMPDIR/engineering-TASK_ID-REVISION/regression.json" \
  --timeout 1800
```

`run_regression.py` 在独立子进程执行 `unittest discover -s . -p "test_*.py"`，
回执含 `tested_source` 指纹、`source_stable`、`shutdown_verified` 与 `owned_cleanup`。

## 2. 源码归属变更后的索引重建

新增/删除/移动受管 Python 文件或改动 `config/source_layout.json` 后：

```bash
../.venv/bin/python3 -B scripts/check_source_layout.py --update
```

该命令重写 `docs/source_inventory.json` 与 `docs/SOURCE_INVENTORY.md`（生成产物，禁止手改），
随后必须再跑一次不带 `--update` 的只读检查确认 PASS。
`engineering/` 内只有 Markdown/JSON 规范资产，不被源码扫描发现，不进入指纹与回归计数。

## 3. 状态快照刷新

全量回归 PASS 且回执指纹等于当前源码指纹时，才能刷新 `docs/project_state_current.json` 的
源码计数（`source_layout.sources/counts/formal_commands`）：

```bash
../.venv/bin/python3 -B scripts/check_project_consistency.py \
  --update-state \
  --regression-report "$TMPDIR/engineering-TASK_ID-REVISION/regression.json" \
  --output "$TMPDIR/engineering-TASK_ID-REVISION/consistency.json"
```

回归报告非 PASS、`shutdown_verified/source_stable` 不合格或指纹不匹配时，
脚本以 `regression_not_verified_for_current_source` 拒绝更新。

## 4. 全量验收必须核验的字段

不能只看日志最后一行。`audit_source_checkout.py` 的 `verification.json` 与
`run_regression.py` 的 `regression.json` 必须同时满足：

- `status=PASS`、`suite_successful=true`、`failures=0`、`errors=0`、`worker_returncode=0`
- `shutdown_verified=true`、`source_stable=true`、`owned_cleanup.status=complete`
- 套件结束无遗留线程/子进程；测试前后源码与最终交付一致

跳过项逐个登记原因并与任务初始计划比较；新增或涉及本次需求的必需场景跳过即不能通过验收。
测试数量仅作异常检测，不固定要求等于任何历史数字（2384/2414/2422 等均为当时源码指纹下的历史值）。

## 5. 验证边界

- 全量 unittest 通过只是代码回归证据，不能代替业务场景验证；QA 还须给出功能/配置覆盖矩阵
  与未实测的在线边界（供应商、自然缺盘、真实消息交付）。
- 离线通过不得包装为线上成功或生产模型资格；涉及模型效果的改动需要真实新赛季前瞻指标。
- 访问验证（滑块等）导致抓取受阻时必须阻断并显式提示，禁止绕过。
- 本规范目录（`engineering/`）的改动至少跑检查（2）（3）确认链接与一致性；
  受管 Python 源码的任何改动按 G1 计划执行专项与全量回归。
