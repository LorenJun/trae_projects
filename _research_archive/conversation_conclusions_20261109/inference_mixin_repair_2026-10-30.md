# 十组辅助 mixin 拆分完成

日期：2026-10-30。主推理类已解除十重继承，82 个辅助方法迁入
`europe_leagues/domain/inference_rules/`，旧路径保留薄兼容类。
最终独立源码、全新核心依赖环境回归：**1,672 项、0 失败、0 错误、1 跳过**。

| 规则组 | 方法数 | 新归属 |
|---|---:|---|
| 策略配置 | 8 | `inference_rules/policy.py` |
| 概率工具 | 5 | `inference_rules/utils.py` |
| 比分与置信度 | 16 | `inference_rules/scores.py` |
| 平局守护 | 2 | `inference_rules/draw_guard.py` |
| 爆冷与重试门 | 6 | `inference_rules/upset.py` |
| 盘口、情绪与方向 | 19 | `inference_rules/market.py` |
| 三轴诊断 | 3 | `inference_rules/triaxis.py` |
| 进球强度校准 | 9 | `inference_rules/lambda_calib.py` |
| xG 与经验闸门 | 5 | `inference_rules/xg.py` |
| 大小球 | 9 | `inference_rules/over_under.py` |

主服务通过 82 条显式函数绑定组合规则，保留实例、静态与类方法的绑定约定。
内部原本写死旧类的静态工具调用已改为规则库函数；原来的 `self` / `cls`
回调继续遵守实例与子类覆写，不使用动态方法安装或 `__getattr__` 转发。
旧十个类只有常量及同函数绑定，现有研究脚本和测试仍可直接导入。
正式主服务和新规则库均不再依赖这些兼容类。

每组 `*Context` Protocol 具名登记状态、常量与回调，包含 `getattr` 隐式读取。
配置覆盖、历史队力诊断与 xG 缓存由原服务继续持有；冻结输入的 xG 缓存键
可以包含快照标识，不引入第二套状态。协议用于类型与依赖说明，不是运行期资格门。

本轮新增 11 个模块，修改 11 个既有源码模块；没有删除源码，没有修改测试。
全量源码索引由 **464 → 475**，原编排器的六个自身方法 AST 全部保持一致，
`run` 仍为 **482 行**。长规则主体保持原逻辑，内部进一步细分仍有空间；
本轮完成的是消除活动 mixin 继承及隐藏的规则归属，不代表所有服务状态已完全解耦。

验证结果：

- **82/82 方法等价**：AST 对比仅归一化函数缩进、首参类型注解、装饰器位置及
  已核验的静态工具归属；控制流、运算、阈值、业务字面量均一致。
  调用签名和 descriptor 一致，主服务、旧兼容类、新规则导出指向同一函数。
- **60/60 完整差分一致**：生产仲裁与候选仲裁各 30 组，覆盖六个完整推理夹具，
  以及六联赛 × 四种让球值；精确对比完整业务结果与 context。
  仅排除执行来源/观察元数据并归一化自动生成的夹具根路径。
  候选模式下三个生产专用断言在旧版与新版同样失败，原因一致；
  这些不是候选模式测试通过，也没有改成生产默认。
- **相关既有回归 308 项通过**；最终独立环境全量 1,672 项无失败、无错误，
  1 项跳过。全量 runner 293.922 秒；正式 CLI、兼容 CLI、API 模块帮助入口均通过。
- **执行证据覆盖 11/11**：实际调用原文包、前瞻执行清单、候选执行指纹，
  验证新增规则原文及 SHA256 全部纳入，沿用递归领域源码根。
- **入口检查通过**：475 个源码、25 个正式命令、13 个登记入口、
  7 个执行兼容入口、5 份外部技能来源及三个本机 launchd 路线。
  十个库级兼容类不是执行入口，因此不混入那 7 个 CLI 兼容入口计数。
- **4,383 项受保护文件 SHA256 未变**，包含本轮快照登记的数据；
  真实赛果、归档、MEMORY 未发生修改。临时源码、夹具、隔离 venv、
  验证脚本、日志及运行缓存已清理；压缩差分和最终验证证据单独保留。

源码归属、架构地图、Agent 指引及初始结构评审状态已同步。
本轮没有联网抓取、浏览器操作、commit、push 或外部消息发送。
既有三盘质量门、同日 cutoff、证据资格和生产阻断保持原样。
真实双源身份、原生特征证据与四阶段训练谱系验收仍未齐备；
此前 Sofascore 403 阻断不因本轮结构整理解除。

最终证据位于 [inference_mixin_repair_2026-10-30](file:///Users/bytedance/trae_projects/inference_mixin_repair_2026-10-30)：
`source_equivalence.json`、`differential_summary.json`、`full_differential.json.gz`、
`boundaries.json`、`source_hashes.json`、`isolated_verification.json`、
`isolated_regression.log`、`structure.log`、`data_verification.json`、
`cleanup.json` 和 `evidence_index.json`。
