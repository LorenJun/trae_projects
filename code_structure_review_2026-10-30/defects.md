# 代码评审报告

- 仓库：europe_leagues
- 检测模式：通用检测：全量结构与关键调用链
- 检测范围：当前工作区全量源码，含未跟踪模块
- 生成时间：2026-10-30 11:30
- 检查文件：443
- 变更行数：143482

## 缺陷统计

- P0：0
- P1：5
- P2：0
- 合计：5

## 缺陷详情

### 1. [P1][逻辑错误] 反向匹配赛程行后没有交换比分，赛果写入相反球队

- 位置：`europe_leagues/result_manager_teams_io.py:369-376`
- 置信度：10/10

**问题描述**

触发路径：ResultManager.save_result('Beta vs Alpha', 2, 0, league='la_liga', date_override='2026-10-01')，日期窗口内存在未完赛的 Alpha vs Beta 行、没有更优正向行。直接被调函数在 :298-300 接受 orientation='reverse'，:335 选择该行并保留行内主队 Alpha/客队 Beta；本处仍将调用参数 home_score/away_score 原样写入 cols[3]。因此 Beta 的 2 球写到 Alpha，实际应为 Alpha 0-2 Beta 却保存 Alpha 2-0 Beta，actual_winner 也反转，随后 _finalize_saved_result 会传播到归档/MEMORY/ELO。调用方 :491-508 没有按行方向换分。仅内存执行当前完整方法确认输入 Beta vs Alpha:2-0 输出 Alpha 2-0 Beta，未触碰真实 teams 文件。

**修复建议**

优先拒绝无独立身份映射证明的反向匹配；如果反向输入作为受支持维护功能保留，则在 chosen['orientation']=='reverse' 时交换 home_score/away_score，再统一生成 actual_score、actual_winner 和返回的主客比分。补充非对称比分的反向匹配回归。

---

### 2. [P1][业务语义问题] 严格身份模式仍接受未核验日期及主客顺序的在线 MatchID

- 位置：`europe_leagues/okooo_save_snapshot.py:3885-3894`
- 置信度：10/10

**问题描述**

条件性功能缺陷。直接调用方为同文件 main():4857-4862（显式 MatchID）及 4881-4895（自动定位）；正式调用入口 domain/live.py:230-242 传 strict_identity=True。当联赛没有 _mobile_league_url 映射（例如欧协联）时，_find_match_id 在检查 strict_identity 前调用 _find_match_id_via_online_search 并直接返回。该函数 734-775 只传双方和 league_hint，完全没有日期或开赛时间参数；其调用的 okooo_match_finder.py:208-231 允许仅一个球队出现在标题中即通过。因此请求指定日期的 A 主场对 B，候选为旧日期的 A 对 B、反向 B 对 A，甚至 A 对 C 时，都存在直接被接受的代码路径。显式 ID 分支仅比较搜索所得 ID 与请求 ID，相同的错误 ID 也会通过；自动分支直接采用候选 ID。main():4925-4931 随后把请求日期和双方写入 payload，并仅依据 CLI 标志写 identity_verified=True、identity_source=independent_schedule，虽然真实来源是 online_match_finder。下游 snapshot_matches_request 只比较这份请求回填的字段，不能补做源身份验证。此结论限于采集身份误标与错场抓取，不声称已突破后续独立 fixture/发布资格门，也不重复三盘质量门问题。

**修复建议**

将在线搜索只作为候选生成器；严格模式必须在返回前独立核验实际来源的联赛、完整日期、时区后的开赛时间和主客顺序，不能靠请求参数填回完成验证。核验不完整则返回 identity_unverified 并阻断。显式 ID 也应核验该 ID 的源身份，而非只比较两个候选 ID。identity_verified 和 identity_source 应来自核验结果及真实来源，补充无 URL 映射联赛、旧日期、反向对阵、单队标题的离线回归用例。

---

### 3. [P1][业务语义问题] 重算入口在归档写保护后仍覆盖 teams 预测，造成同场版本分裂

- 位置：`europe_leagues/result_manager_reanalysis.py:1111-1119`
- 置信度：10/10

**问题描述**

触发路径：ResultManager.apply_reanalysis_predictions(input_path=包含同场不同方向的 replay 文件, dry_run=False)，且既有 archive 记录已有 actual_winner 或已冻结 prematch_prediction。_archive_prediction_transaction 在 result_manager_archive.py:760-781 将 archive_entry 标记 prediction_write_protected，并恢复旧 prediction/full_prediction；本处不消费该标记，仍将未被归档层修改的 prediction_payload 传给 update_teams_md_prediction_notes。update_completed 默认 True（本文件:887），writeback.py:384-390 因而覆盖已完赛 teams 备注。结果是 archive 保留赛前主胜，teams 写成赛后 replay 客胜；_build_unified_prediction_samples 优先消费 teams_sot 方向（result_manager_accuracy.py:384-390），展示/统计版本与受保护归档分裂。问题不是禁止文档声明的显式 apply 维护，而是其未处理已经执行的归档写保护。局部仅内存验证已确认写保护后仍调用真实文本写回函数并返回 teams_updated=1；未修改业务文件。

**修复建议**

消费 _archive_prediction 的实际写保护结果；prediction_write_protected 时仅追加 replay/postmatch 审计，不写 teams，返回明确 skipped 状态。若维护流必须修改展示版本，应另建显式 replay 投影并隔离于赛前事实源，不能绕过受保护归档写另一个正式方向。补充既有 archive 含 actual_winner/prematch_prediction 且 replay 方向不同的回归场景。

---

### 4. [P1][并发问题] 共享 CDP 浏览器被启动进程的退出清理中断

- 位置：`europe_leagues/okooo_save_snapshot.py:1754-1763`
- 置信度：10/10

**问题描述**

条件性功能缺陷。直接调用方包括同文件 main():4836-4840、okooo_fetch_daily_schedule.py:162-163、okooo_fetch_sfc_issue.py:142-143，以及 runtime/result_sync.py:844-850。可触发时序：进程 A 在默认端口 9222 启动 Chrome，注册此处 atexit _cleanup；A 仍抓取时，进程 B 进入 _ensure_local_chrome，1705-1712 发现合法 CDP 端口即复用并创建自己的 target；B 尚未完成，A 正常结束（okooo_live_snapshot.refresh_snapshot 每次通过独立 subprocess.run 执行脚本），atexit 无条件 _p.kill() 并删除 profile。B 的 WebSocket/target 随整个浏览器退出而断开，后续 CDP 请求失败。LocalChromeSession.close():1648-1661 只关闭本 target，session_name/UUID 也只隔离 target，无法保护浏览器进程寿命；keep_schedule_session_alive 只保护 A 内部的赛程 target。当前没有跨进程租约、引用计数或串行锁来排除此时序。这是实际并发调用条件下的采集中断，不是线程安全风格建议；未执行浏览器验证。

**修复建议**

选择一种明确的进程所有权模型：每次采集分配独占端口、profile 和 Chrome，仅清理自有实例；或者由独立常驻管理进程持有专用 Chrome，采集进程仅借还 target，结合跨进程租约保护关闭。禁止可被其他任务借用的浏览器同时由单个采集 subprocess 的 atexit 无条件 kill。补充 A 启动、B 借用、A 退出而 B 继续的离线生命周期回归用例。

---

### 5. [P1][并发问题] API 预测期限为六分钟但节点租约仅两分钟，同键慢请求可重复执行

- 位置：`europe_leagues/app/api.py:110-117`
- 置信度：10/10

**问题描述**

API 将首次请求期限固定为六分钟，但此处 RunDAG.execute 使用默认 lease_seconds=120、max_attempts=2。预测或等待 predict_lock 超过120秒时，同键请求可以接管仍在执行的节点；锁只串行调用而不会取消第二次预测，DAG幂等键也未传给 self.predictor。隔离临时账本以显式时钟模拟第121秒接管，记录两次同键实际函数调用；第二次成功、第一次回写抛 node_lease_lost。探针未联网或调用真实预测，不声称已出现重复外发。日常调度器显式加长租约，但API未同步。

**修复建议**

将 API 预测期限、等待期限与租约统一；排队后重核截止时间和节点所有权，把幂等身份传到实际预测边界。长任务需可靠续租和执行者隔离。补同键慢请求及排队跨期限验证；不能只依靠输出记录去重。

---
