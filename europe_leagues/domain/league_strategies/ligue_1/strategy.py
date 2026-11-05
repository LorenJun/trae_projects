from __future__ import annotations

from domain.league_strategies.base import LeagueStrategy
from domain.league_strategies.types import (
    InferencePolicyContext,
    InferencePolicyResult,
    ScoreRerankContext,
    ScoreRerankResult,
    StrategyStatus,
)
from domain.review_bias import ReviewBiasService

from .config_loader import Ligue1StrategyConfigLoader
from .score_logic import Ligue1ScoreLogic


class Ligue1Strategy(LeagueStrategy):
    league_code = "ligue_1"

    def __init__(self, review_bias_service=None):
        self.review_bias_service = review_bias_service or ReviewBiasService({}, None)
        self.config_loader = Ligue1StrategyConfigLoader(self.review_bias_service)
        self.score_logic = Ligue1ScoreLogic()

    def status(self) -> StrategyStatus:
        return StrategyStatus(
            league_code="ligue_1",
            enabled=True,
            status="active",
            score_schema={
                "enabled": True,
                "version": "v1",
                "state": "guarded",
                "features": [
                    "draw_follow_policy",
                    "template_bias",
                    "coverage_priority",
                ],
            },
            note="法甲采用转移期主队波动画像，保留平局跟随但对浅盘客胜保护更保守",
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
        policy.update({
            "recent_form_weight": min(max(base_recent, 0.12), 0.22),
            "xg_blend_weight": 0.18,
            "experience_gate_top_k": 24,
            "experience_gate_min_samples": 14,
            "experience_gate_dominant_rate": 0.61,
            "experience_gate_blend": 0.34 if depth_bucket in {"level_ball", "level_shallow"} else 0.40,
            "draw_promote_prob_min": 0.36,
            "draw_promote_ha_gap_max": 0.08,
            "outcome_probability_temperature": 0.80,
            "top1_confidence_calibration_enabled": True,
            "xg_overheat_margin_threshold": 0.34,
            "xg_overheat_confidence_scale": 0.88,
            "ligue1_draw_follow_enabled": True,
            "ligue1_draw_follow_top_gap_max": 0.05,
            "ligue1_draw_follow_away_prob_min": 0.31,
            "ligue1_draw_follow_away_shift_min": 0.05,
            "ligue1_draw_follow_draw_trim_min": 0.008,
            "ligue1_draw_follow_home_odds_max": 1.8,
            "ligue1_draw_follow_draw_odds_min": 4.0,
            "ligue1_draw_follow_away_odds_min": 4.0,
            "ligue1_draw_follow_near_tie_gap_max": 0.006,
            "ligue1_draw_follow_final_trim_gap_max": 0.02,
            "ligue1_review_cross_side_guard_enabled": True,
            "ligue1_final_away_draw_retention_enabled": True,
            "ligue1_final_away_draw_retention_gap_max": 0.002,
            "ligue1_final_away_draw_retention_margin": 0.0005,
            "ligue1_home_reversal_guard_enabled": True,
            "ligue1_home_reversal_home_odds_delta_min": 0.08,
            "ligue1_home_reversal_away_odds_delta_max": -0.30,
            "ligue1_home_reversal_home_water_delta_min": 0.10,
            "ligue1_home_reversal_flip_min_samples": 3,
            "ligue1_home_reversal_flip_min_miss_rate": 0.45,
            "ligue1_home_reversal_shadow_shift": 0.08,
            "ligue1_trap_home_guard_enabled": True,
            "ligue1_strong_draw_guard_enabled": True,
            "ligue1_strong_draw_prob_min": 0.30,
            "ligue1_strong_draw_top_gap_max": 0.10,
            "ligue1_strong_draw_high_prob_min": 0.35,
            "ligue1_strong_draw_max_abs_line": 0.75,
            "ligue1_strong_draw_top_prob_max": 0.60,
            "ligue1_strong_draw_odds_max": 3.75,
            "ligue1_strong_draw_min_evidence": 2,
            "ligue1_weak_draw_prob_min": 0.22,
            "ligue1_weak_draw_prob_max": 0.30,
            "ligue1_weak_draw_top_gap_max": 0.20,
            "ligue1_draw_guard_margin": 0.001,
            "ligue1_draw_top_clear_runner_up_enabled": True,
            "ligue1_draw_top_clear_runner_up_take": 0.04,
            "ligue1_draw_top_clear_runner_up_min": 0.30,
            "ligue1_draw_top_clear_draw_runner_gap_min": 0.03,
            "ligue1_draw_top_clear_draw_runner_gap_max": 0.08,
            "ligue1_draw_top_clear_skip_fragile_home": True,
            "ablation_mode": "ligue1_transition_draw_follow_v2",
        })
        diag.update({
            "owner": "strategy_overlay",
            "phase": "ligue1_transition_policy",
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
        merged_diag.setdefault("ligue_1_strategy", {})
        merged_diag["ligue_1_strategy"].update(
            {
                "phase": "overlay_v1",
                "template_bias_applied": bool(overlay.get("template_bias_applied")),
                "coverage_priority_applied": bool(overlay.get("coverage_priority_applied")),
            }
        )
        merged_diag["signals"] = list(
            dict.fromkeys((merged_diag.get("signals") or []) + (overlay.get("signals") or []))
        )

        return ScoreRerankResult(
            top_scores=merged_scores,
            diag=merged_diag,
        )
