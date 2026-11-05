from __future__ import annotations

from typing import Any, Dict, Optional


class Ligue1StrategyConfigLoader:
    def __init__(self, review_bias_service=None):
        self.review_bias_service = review_bias_service

    def load_score_bias(self) -> Dict[str, Any]:
        if self.review_bias_service is None:
            return {}
        try:
            payload = self.review_bias_service.section("score", "ligue_1")
        except Exception:
            return {}
        return payload if isinstance(payload, dict) else {}

    def load_template_bias(self) -> Dict[str, Any]:
        score_cfg = self.load_score_bias()
        all_cfg = (
            score_cfg.get("template_bias_by_league")
            if isinstance(score_cfg.get("template_bias_by_league"), dict)
            else {}
        )
        league_cfg = all_cfg.get("ligue_1")
        return league_cfg if isinstance(league_cfg, dict) else {}

    def load_experiment_status(self) -> Dict[str, Any]:
        return {
            "league_code": "ligue_1",
            "status": "paused",
            "score_schema": {
                "enabled": True,
                "version": "v1",
                "state": "paused",
            },
            "note": "法甲保留 schema 能力，但当前收益不稳定，暂停继续加码",
        }

    def build_runtime_snapshot(
        self,
        *,
        league_strategy_policy: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        return {
            "score_bias": self.load_score_bias(),
            "template_bias": self.load_template_bias(),
            "league_strategy_policy": league_strategy_policy or {},
            "experiment_status": self.load_experiment_status(),
        }
