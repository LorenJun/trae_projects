# Mac 完整迁移

更新时间：2026-12-07。正式应用为 `europe_leagues`，核心解释器为 Python 3.13。

## 已准备的迁移内容

`migration_delivery/project_mac_*.tar.gz` 包含当前工作区的源码、尚未提交文件、
模型/配置、球队与赛程、MEMORY、LLMWiki、项目内技能、历史研究及冻结原始证据。
Git 忽略的 `.okooo-scraper` 和 `runtime` 数据也在包内。数据库用 SQLite online
backup 导出并执行 `quick_check`，包含当前权威 `prediction_sot.sqlite3` 及
`v2_records.sqlite3` 等库。WAL 内容合并在备份库中，无需复制 WAL/SHM。
每个库独立一致，多个库与文件并非同一全局事务时点；导出后旧机新产生的数据不在包内。

不包含虚拟环境、Node 依赖、浏览器程序与用户 profile、Python 缓存、日志、
本机 AI 工具配置。Git 历史及当前未提交状态保留。完整排除清单、逐文件 SHA-256 和数据库检查结果
见 `MIGRATION_MANIFEST.json`；包的 `.sha256` 与 `.verification.json` 分别证明
压缩包及包内文件的完整性。原工作区文件不删除。

包中保留项目自有凭证文件（如已有 `feishu_credentials.sh`）供迁移使用，
请通过自己的设备传输。飞书/其他 CLI 登录、Keychain、TRAE 插件和云端记忆
属于机器或账户状态，需要在新机登录；项目内 `.trae/skills` 已保留。

## 新 Mac 操作

1. 复制压缩包、对应 `.sha256` 和 `.verification.json`。
2. 在压缩包所在目录运行 `shasum -a 256 -c project_mac_实际时间.tar.gz.sha256`。
3. 建议解压到用户目录：`tar -xzf project_mac_实际时间.tar.gz -C "$HOME"`，
   得到 `$HOME/trae_projects`。不要覆盖新机已有项目。
4. 安装 Homebrew 后执行 `brew install python@3.13 node`。
5. 执行 `cd "$HOME/trae_projects" && bash scripts/setup_mac.sh`。
   脚本按新机架构重建 `.venv`、锁定核心依赖、npm 依赖、Chrome for Testing
   与 Playwright Chromium，并检查源码结构、联赛列表和健康状态。
   若 Python 不在 PATH，可用 `MIGRATION_PYTHON="$(brew --prefix python@3.13)/bin/python3.13" bash scripts/setup_mac.sh`。
6. 用项目解释器运行正式命令，例如：
   `cd europe_leagues && ../.venv/bin/python3 -B app/cli.py list-leagues --json`。
7. 按实际使用的飞书 CLI 在新机重新登录，并核对消息目的地/应用权限；
   健康检查通过不等于联网三盘采集、飞书发送或生产资格已通过。

核心锁在本机 CPython 3.13 验证；Intel Mac 的二进制包可用性仍以新机实际安装为准。
可选 `browser-use` 不属于核心依赖，避免把未锁定可选库装入核心环境；
确需使用时另建环境并安装 `requirements-openclaw.txt`。
当前锁优先保留已验证版本，若新机镜像无法提供该版本，不要擅自升级模型依赖。

## 远程代码与迁移包衔接

当前远程代码分支为 `shijiebei`。已有迁移包是在本次 Git 提交之前生成的，
其中 `.git` 仍保留当时的提交状态。新机如需同时拿到最新远程代码和完整运行数据，
先执行 `git clone --branch shijiebei https://github.com/LorenJun/trae_projects.git "$HOME/trae_projects"`，
再执行 `tar --exclude='trae_projects/.git' -xzf project_mac_实际时间.tar.gz -C "$HOME"`，
保留新克隆的 Git 元数据，然后按上述步骤重建环境。
Git 分支提供源码与静态配置；数据库、运行证据及本地凭证由完整迁移包恢复。

## 定时任务交接

三个 wrapper 已按自身目录定位项目，支持不同用户名与带空格的路径。
`python3 scripts/mac_scheduler.py` 只在 `migration_delivery/LaunchAgents` 生成可审阅 plist，
保持原 nightly 周末18点/工作日20点、prematch每600秒、review每天13点（本机时区）。
确认旧机已停止这三个调度任务后，在新机运行
`python3 scripts/mac_scheduler.py --install` 启用，避免两机重复预测/发送。
本次未停用旧机调度，也未安装新任务。

## 历史绝对路径与冻结资格

迁移不批量改写历史 JSON、SQLite 中的原始 `source_path` 或冻结散列。
部分旧回放、授权回执、研究脚本仍引用 `/Users/bytedance/trae_projects`；
新机用户名/路径不同可能导致这部分旧资格、回放或历史链接失效。
新预测的相对路径及三个调度入口可正常解析，但历史资格是否继续有效须由正式
状态命令核验，不能承诺包完整就代表所有旧模型授权继续有效。

需要旧路径兼容时，可以由新机管理员把真实项目放在原目录，或给原路径建立符号链接；
注意部分散列/资格校验使用 `Path.resolve()`，符号链接不保证所有历史资格恢复。
不要为通过门禁改写冻结原文或重新使用赛后数据制造赛前证据。
清单中的 `external_symlinks` 是指向包外或已失效的链接，需要按实际来源恢复；
包内绝对符号链接已转换为相对链接。

## 重新导出

执行 `python3 scripts/mac_migration.py export`，再对实际输出的压缩包运行
`python3 scripts/mac_migration.py verify migration_delivery/project_mac_实际时间.tar.gz`。
导出期间不要编辑源码。若文件在读取期间变更，脚本报错并移除未完成压缩包。
切换前如需拿到最后一刻的全部数据，停止旧机调度/写入后重新导出。
工作区约37GB，建议新机至少准备80GB可用空间用于解压、依赖和后续证据增长。
