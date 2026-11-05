from __future__ import annotations

from .shared.default_strategy import DefaultLeagueStrategy
from .serie_a.strategy import SerieAStrategy
from .la_liga.strategy import LaLigaStrategy
from .premier_league.strategy import PremierLeagueStrategy
from .bundesliga.strategy import BundesligaStrategy
from .ligue_1.strategy import Ligue1Strategy


class LeagueStrategyRegistry:
    _default = DefaultLeagueStrategy()
    _strategies = {
        "serie_a": SerieAStrategy(),
        "la_liga": LaLigaStrategy(),
        "premier_league": PremierLeagueStrategy(),
        "bundesliga": BundesligaStrategy(),
        "ligue_1": Ligue1Strategy(),
    }

    @classmethod
    def get(cls, league_code: str):
        return cls._strategies.get(str(league_code or "").strip(), cls._default)

    @classmethod
    def all_codes(cls):
        return sorted(cls._strategies.keys())
