# 三赛季五联赛独立特征训练

入口：`scripts/research/research_season_league_features.py`。

```bash
.venv/bin/python -B europe_leagues/scripts/research/research_season_league_features.py \
  --output season_league_training_2026-11-02
.venv/bin/python -B europe_leagues/scripts/research/research_season_league_features.py \
  --output season_league_training_2026-11-02 --verify
```

仅研究，不修改生产路由。使用 FotMob 2024-25、2025-26、2026-27
五联赛3950场正常完赛事实；全量原文重新解析核验。

每个联赛赛季独立训练八个固定特征分支：12特征对照、精简攻防、
平局均衡、节奏、进球转化率、近期趋势、主客场、不确定性。
标准化和标签训练仅使用目标北京日前、同联赛同赛季记录。
历史窗口至少双方各3场，拟合至少20条可复算样本；不足分母保留。
旧2025赛季的两天粗粒度间隔替换为原生精确开球时间的北京日前日排除。
优化器使用收敛的多分类L2拟合，不能冒称正式180步旧方向模型。

同季逐日验证、前后日期半段和前季训练跨季直推分别列报。
原生基本面分母与当前257场真实三盘分母分开，旧季市场数据不填补。
当前三盘残差使用固定143/257研究组合为基线；每联赛独立训练平局头和
主客方向头，只消费此前日期合格盘口样本及此前日期原生模型输出。
两旧季稳定条件及当前联赛保留条件见产物`registration.json`。
任何本组事后最低NLL分支只作诊断，不代表未观察样本的胜率。

结果目录：`season_league_training_2026-11-02/`；
`summary.json`含完整消融、冷启动分母、半段和跨季指标，
`market_summary.json`含当前三盘独立联赛验证；
`folds.json`保留逐折模型和训练ID；
`verification.json`和`manifest.json`供独立复查。

双重冷启动补查入口：`scripts/research/verify_season_league_transfer.py`。
使用上一季单独训练并冻结的模型为当前三盘构造基本面输出；
独立BFGS复拟合80个前季模型，核对15280条跨季预测，
再逐日期拟合当前联赛残差，输出到`previous_season_frozen_market/`。
该追加实验明示是在观察到冷启动后进行的诊断，不冒称提前注册的实战策略。
