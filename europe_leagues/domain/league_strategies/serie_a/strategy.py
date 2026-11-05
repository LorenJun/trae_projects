from __future__ import annotations

from domain.league_strategies.base import LeagueStrategy
from domain.league_strategies.types import (
    InferencePolicyContext,
    InferencePolicyResult,
    ScorePreserveContext,
    ScorePreserveResult,
    ScoreRerankContext,
    ScoreRerankResult,
    StrategyStatus,
)
from domain.review_bias import ReviewBiasService

from .config_loader import SerieAStrategyConfigLoader
from .score_logic import SerieAScoreLogic


class SerieAStrategy(LeagueStrategy):
    league_code = "serie_a"

    def __init__(self, review_bias_service=None):
        self.review_bias_service = review_bias_service or ReviewBiasService({}, None)
        self.config_loader = SerieAStrategyConfigLoader(self.review_bias_service)
        self.score_logic = SerieAScoreLogic()

    def status(self) -> StrategyStatus:
        return StrategyStatus(
            league_code="serie_a",
            enabled=True,
            status="stable",
            score_schema={
                "enabled": True,
                "version": "v1",
                "state": "kept",
                "features": [
                    "template_bias",
                    "coverage_priority",
                    "tail_rescue",
                ],
            },
            note="意甲当前采用已验证有效的第一版比分 schema",
        )

    def build_inference_policy(
        self,
        context: InferencePolicyContext,
        *,
        fallback,
    ) -> InferencePolicyResult:
        legacy = fallback(context)
        policy = dict(legacy.policy or {})
        diag = dict(legacy.diag or {})

        if context.league_code != self.league_code:
            return InferencePolicyResult(policy=policy, diag=diag)

        depth_bucket = str(policy.get("handicap_depth_bucket") or "unknown").strip()
        base_recent = float(context.base_recent_form_weight or 0.0)
        if depth_bucket in {"level_ball", "level_shallow", "level_medium"}:
            experience_blend = 0.24
            dominant_rate = 0.66
            recent_weight = min(base_recent, 0.22)
        else:
            experience_blend = 0.32
            dominant_rate = 0.62
            recent_weight = min(max(base_recent, 0.24), 0.28)

        policy.update({
            "recent_form_weight": recent_weight,
            "xg_blend_weight": 0.22,
            "experience_gate_top_k": 26,
            "experience_gate_min_samples": 18,
            "experience_gate_dominant_rate": dominant_rate,
            "experience_gate_blend": experience_blend,
            "draw_promote_prob_min": 0.99,
            "draw_promote_ha_gap_max": 0.0,
            "outcome_probability_temperature": 0.80,
            "xg_overheat_margin_threshold": 0.32,
            "xg_overheat_confidence_scale": 0.90,
            "ablation_mode": "serie_a_tactical_away_shape_v2",
        })
        diag.update({
            "owner": "strategy_overlay",
            "phase": "serie_a_tactical_policy",
            "handicap_depth_bucket": depth_bucket,
            "strategy": self.league_code,
        })
        return InferencePolicyResult(policy=policy, diag=diag)

    def rerank_scores(
        self,
        context: ScoreRerankContext,
        *,
        fallback,
    ) -> ScoreRerankResult:
        legacy = fallback(context)

        diag = dict(legacy.diag or {})
        diag.setdefault("league_strategy", self.metadata())

        if context.league_code != self.league_code:
            legacy.diag = diag
            return legacy

        score_bias_cfg = self.config_loader.load_score_bias()
        template_bias_cfg = self.config_loader.load_template_bias()

        overlay = self.score_logic.apply_after_legacy_rerank(
            top_scores=legacy.top_scores,
            context=context,
            legacy_diag=diag,
            score_bias_cfg=score_bias_cfg,
            template_bias_cfg=template_bias_cfg,
        )

        merged_scores = overlay.get("top_scores", legacy.top_scores)
        merged_diag = dict(diag)
        merged_diag.setdefault("serie_a_strategy", {})
        merged_diag["serie_a_strategy"].update(
            {
                "phase": "overlay_v1",
                "template_bias_applied": bool(overlay.get("template_bias_applied")),
                "coverage_priority_applied": bool(overlay.get("coverage_priority_applied")),
                "tail_rescue_candidates": overlay.get("tail_rescue_candidates", []),
            }
        )
        merged_diag["signals"] = list(
            dict.fromkeys((merged_diag.get("signals") or []) + (overlay.get("signals") or []))
        )

        return ScoreRerankResult(
            top_scores=merged_scores,
            diag=merged_diag,
        )

    def resolve_preserve_scores(
        self,
        context: ScorePreserveContext,
        *,
        fallback,
    ) -> ScorePreserveResult:
        legacy = fallback(context)

        if context.league_code != self.league_code:
            return legacy
        if context.main_prediction != "客胜":
            return legacy

        preserve_scores = self.score_logic.resolve_preserve_scores(
            top_scores=context.top_scores,
            review_score_diag=context.review_score_diag,
        )
        if len(preserve_scores) < 2:
            return legacy

        diag = dict(legacy.diag or {})
        diag.setdefault("serie_a_strategy", {})
        diag["serie_a_strategy"].update(
            {
                "preserve_phase": "strategy_owned",
                "tail_rescue_candidates": preserve_scores[1:],
            }
        )

        return ScorePreserveResult(
            preserve_top_n=2,
            lock_preserved_order=True,
            preserve_scores=preserve_scores[:2],
            diag=diag,
        )
