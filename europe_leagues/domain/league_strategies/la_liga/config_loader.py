from __future__ import annotations

from typing import Any, Dict, Optional


class LaLigaStrategyConfigLoader:
    def __init__(self, review_bias_service=None):
        self.review_bias_service = review_bias_service

    def load_score_bias(self) -> Dict[str, Any]:
        if self.review_bias_service is None:
            return {}
        try:
            payload = self.review_bias_service.section("score", "la_liga")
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
        league_cfg = all_cfg.get("la_liga")
        return league_cfg if isinstance(league_cfg, dict) else {}

    def load_experiment_status(self) -> Dict[str, Any]:
        return {
            "league_code": "la_liga",
            "status": "stable",
            "score_schema": {
                "enabled": True,
                "version": "v1",
                "state": "kept_first_pass",
            },
            "note": "西甲第一版 schema 有效，第二轮已停止继续加码",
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
