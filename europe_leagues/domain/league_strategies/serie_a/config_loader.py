from __future__ import annotations

from typing import Any, Dict, Optional


class SerieAStrategyConfigLoader:
    """
    意甲策略配置读取器。

    责任边界：
    - 只负责读取与整理配置
    - 不做业务判断
    - 不修改排序/概率
    """

    def __init__(self, review_bias_service=None):
        self.review_bias_service = review_bias_service

    def load_score_bias(self) -> Dict[str, Any]:
        if self.review_bias_service is None:
            return {}
        try:
            payload = self.review_bias_service.section("score", "serie_a")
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
        league_cfg = all_cfg.get("serie_a")
        return league_cfg if isinstance(league_cfg, dict) else {}

    def load_score_distribution_profile(
        self,
        league_strategy_policy: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        policy = league_strategy_policy if isinstance(league_strategy_policy, dict) else {}
        profile = policy.get("score_distribution_profile")
        return profile if isinstance(profile, dict) else {}

    def load_fallback_score_bias(self) -> Dict[str, Any]:
        score_cfg = self.load_score_bias()
        fallback = score_cfg.get("fallback_score_bias")
        return fallback if isinstance(fallback, dict) else {}

    def load_experiment_status(self) -> Dict[str, Any]:
        return {
            "league_code": "serie_a",
            "status": "stable",
            "score_schema": {
                "enabled": True,
                "version": "v1",
                "state": "kept",
            },
            "note": "意甲当前采用已验证有效的第一版比分 schema",
        }

    def build_runtime_snapshot(
        self,
        *,
        league_strategy_policy: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        return {
            "score_bias": self.load_score_bias(),
            "template_bias": self.load_template_bias(),
            "score_distribution_profile": self.load_score_distribution_profile(
                league_strategy_policy
            ),
            "fallback_score_bias": self.load_fallback_score_bias(),
            "experiment_status": self.load_experiment_status(),
        }
