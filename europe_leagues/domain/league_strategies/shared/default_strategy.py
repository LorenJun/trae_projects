from __future__ import annotations

from domain.league_strategies.base import LeagueStrategy
from domain.league_strategies.types import StrategyStatus


class DefaultLeagueStrategy(LeagueStrategy):
    league_code = "default"

    def status(self) -> StrategyStatus:
        return StrategyStatus(
            league_code="default",
            enabled=True,
            status="shared-default",
            score_schema={
                "enabled": False,
                "version": None,
                "state": "shared-default",
            },
            note="未注册联赛时回退到共享默认策略",
        )
