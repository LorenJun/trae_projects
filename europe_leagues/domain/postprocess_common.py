"""postprocess 包的无依赖公共常量。

抽出 OUTCOME_LABELS 供核心 postprocess.py 与各 sibling mixin 共享，
避免「核心模块 ↔ kelly mixin」互相 import 造成循环依赖。
"""

from __future__ import annotations

OUTCOME_LABELS = (
    ('主胜', 'home_win', 'home'),
    ('平局', 'draw', 'draw'),
    ('客胜', 'away_win', 'away'),
)
