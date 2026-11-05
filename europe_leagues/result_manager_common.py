"""result_manager 拆分后的无依赖公共资源。

集中放置被核心 result_manager.py 与各 sibling mixin 共享的「模块级常量」与 logger，
避免这些名字散落在多个模块里各自定义、或造成核心↔sibling 循环 import。
这些常量均为只读查表（历史上无任何 in-place 修改）。
"""

from __future__ import annotations

import logging

from domain.constants import COMPETITION_ALIASES as REGISTERED_COMPETITION_ALIASES

logger = logging.getLogger("result_manager")

# 联赛名称映射
LEAGUE_NAMES = {
    'premier_league': '英超联赛',
    'serie_a': '意甲联赛',
    'bundesliga': '德甲联赛',
    'ligue_1': '法甲联赛',
    'la_liga': '西甲联赛',
    'friendly': '友谊赛',
    'europa_league': '欧联',
    'champions_league': '欧冠',
    'conference_league': '欧协联',
    'uefa_nations_league': '欧国联',
    'international': '国家队赛事',
    'world_cup': '世界杯',
}

LEAGUE_SHORT_NAMES = {
    'premier_league': '英超',
    'serie_a': '意甲',
    'bundesliga': '德甲',
    'ligue_1': '法甲',
    'la_liga': '西甲',
    'friendly': '友谊赛',
    'europa_league': '欧联',
    'champions_league': '欧冠',
    'conference_league': '欧协联',
    'uefa_nations_league': '欧国联',
    'international': '国家队赛事',
    'world_cup': '世界杯',
}

COMPETITION_ALIASES = dict(REGISTERED_COMPETITION_ALIASES)

SNAPSHOT_DIR_ALIASES = {
    'friendly': ('friendly', 'world_cup', '友谊赛'),
    'europa_league': ('europa_league', '欧联', '欧罗巴'),
    'champions_league': ('champions_league', '欧冠'),
    'conference_league': ('conference_league', '欧协联'),
    'uefa_nations_league': ('uefa_nations_league', '欧国联', 'friendly'),
    'international': ('international', '国家队赛事', 'friendly'),
}

PREDICTED_WINNER_TEXT = {
    'home': '主胜',
    'draw': '平局',
    'away': '客胜',
}
