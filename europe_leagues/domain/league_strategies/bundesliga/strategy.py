from __future__ import annotations

from domain.league_strategies.base import LeagueStrategy
from domain.league_strategies.types import (
    InferencePolicyContext,
    InferencePolicyResult,
    OutcomeAdjustmentContext,
    OutcomeAdjustmentPlanResult,
    StrategyStatus,
)


class BundesligaStrategy(LeagueStrategy):
    league_code = "bundesliga"

    def status(self) -> StrategyStatus:
        return StrategyStatus(
            league_code="bundesliga",
            enabled=True,
            status="active",
            score_schema={
                "enabled": False,
                "version": None,
                "state": "under_evaluation",
                "features": [
                    "high_variance_policy",
                    "outcome_plan",
                    "draw_arbitration",
                    "strong_away_rollback_gate",
                    "outcome_probability_calibration",
                    "open_total_guard",
                    "deep_favorite_score_overlay",
                ],
            },
            note="德甲独立接管胜平负仲裁，窄化平局提升并门控强客回撤",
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
        if depth_bucket in {"level_ball", "level_shallow"}:
            recent_weight = min(base_recent, 0.20)
            experience_blend = 0.18
            xg_weight = 0.05
        elif depth_bucket == "level_medium":
            recent_weight = min(base_recent, 0.24)
            experience_blend = 0.24
            xg_weight = 0.08
        else:
            recent_weight = min(max(base_recent, 0.26), 0.32)
            experience_blend = 0.30
            xg_weight = 0.10

        policy.update({
            "recent_form_weight": recent_weight,
            "xg_blend_weight": xg_weight,
            "experience_gate_top_k": 22,
            "experience_gate_min_samples": 14,
            "experience_gate_dominant_rate": 0.62,
            "experience_gate_blend": experience_blend,
            "draw_promote_prob_min": 0.99,
            "draw_promote_ha_gap_max": 0.0,
            "xg_overheat_margin_threshold": 0.36,
            "xg_overheat_confidence_scale": 0.94,
            "draw_promote_enabled": False,
            "outcome_migration_budget": 0.11,
            "outcome_stage_flip_permissions": {
                "live_outcome_adjustment": "draw_only",
                "review_outcome_adjustment": "draw_only",
                "review_outcome_adjustment_retry": "draw_only",
                "match_intelligence_adjustment": "draw_only",
                "real_market_over_under_outcome_adjustment": "draw_only",
                "draw_confirmation_guard": "draw_only",
                "market_sentiment_adjustment": "draw_only",
                "market_operation_adjustment": "draw_only",
                "euro_upset_similarity_adjustment": "draw_only",
                "final_direction_arbitration": True,
            },
            "outcome_policy_owner": self.league_code,
            "outcome_probability_temperature": 0.95,
            "outcome_walk_forward_calibration_enabled": False,
            "ablation_mode": "bundesliga_high_variance_v2",
        })
        diag.update({
            "owner": "strategy_overlay",
            "phase": "bundesliga_high_variance_policy",
            "handicap_depth_bucket": depth_bucket,
            "strategy": self.league_code,
        })
        return InferencePolicyResult(policy=policy, diag=diag)

    @staticmethod
    def _draw_shift_to_lead(
        probabilities,
        top_key: str,
        *,
        competing_shift: float = 0.0,
        margin: float = 0.0012,
    ) -> float:
        top_prob = float((probabilities or {}).get(top_key) or 0.0)
        draw_prob = float((probabilities or {}).get("draw") or 0.0)
        other_key = "away_win" if top_key == "home_win" else "home_win"
        other_prob = float((probabilities or {}).get(other_key) or 0.0)
        return max(
            0.0,
            (top_prob - competing_shift - draw_prob + margin) / 2.0,
            other_prob + competing_shift - draw_prob + margin,
        )

    def build_outcome_adjustment_plan(
        self,
        context: OutcomeAdjustmentContext,
        *,
        fallback,
    ) -> OutcomeAdjustmentPlanResult:
        legacy = fallback(context)
        plan = dict(legacy.plan or {})
        diag = dict(legacy.diag or {})
        if context.league_code != self.league_code:
            return OutcomeAdjustmentPlanResult(plan=plan, diag=diag)

        runtime = context.runtime_context if isinstance(context.runtime_context, dict) else {}
        probabilities = context.probabilities if isinstance(context.probabilities, dict) else {}
        signals = list(diag.get("signals") or [])
        top_key = context.top_key
        top_prob = float(runtime.get("top_prob") or 0.0)
        draw_prob = float(probabilities.get("draw") or 0.0)
        home_prob = float(probabilities.get("home_win") or 0.0)
        depth = str(runtime.get("handicap_depth_bucket") or "").strip()
        goal_pressure = str(runtime.get("goal_pressure") or "").strip()
        market_review = runtime.get("current_market_review")
        market_review = market_review if isinstance(market_review, dict) else {}
        euro_direction = str(((market_review.get("euro") or {}).get("direction")) or "").strip()
        asian_direction = str(((market_review.get("asian") or {}).get("direction")) or "").strip()
        totals_direction = str(((market_review.get("totals") or {}).get("direction")) or "").strip()
        market_alignment = str(market_review.get("alignment") or "").strip()
        strength_value = float(context.strength_diff or 0.0)

        strong_away_shallow_draw = bool(
            top_key == "away_win"
            and strength_value <= -15.0
            and depth == "level_ball"
            and top_prob <= 0.50
            and draw_prob >= 0.22
            and home_prob >= 0.27
            and euro_direction == "away"
            and asian_direction == "balanced"
            and market_alignment == "euro_asian_partial_divergence"
            and totals_direction == "over"
            and goal_pressure in {"balanced", ""}
        )
        if strong_away_shallow_draw:
            competing_shift_key = "home_shift" if top_key == "away_win" else "away_shift"
            plan[competing_shift_key] = 0.0
            draw_shift = self._draw_shift_to_lead(
                probabilities,
                top_key,
                competing_shift=float(plan.get(competing_shift_key) or 0.0),
            )
            plan["draw_shift"] = max(float(plan.get("draw_shift") or 0.0), draw_shift)
            signals.append("review-league-bundesliga-strong-away-shallow-draw")

        strong_away = bool(top_key == "away_win" and strength_value <= -15.0)
        plan["review_flip_policy"] = "draw_only" if strong_away_shallow_draw or not strong_away else False
        plan["outcome_policy_owner"] = self.league_code
        plan["bundesliga_strategy_owned"] = True
        diag.update({
            "owner": "strategy",
            "phase": "bundesliga_outcome_policy",
            "strategy": self.league_code,
            "signals": list(dict.fromkeys(signals)),
            "strong_away_rollback_gate": {
                "active": strong_away,
                "draw_exception": strong_away_shallow_draw,
                "strength_diff": round(strength_value, 4),
            },
        })
        return OutcomeAdjustmentPlanResult(plan=plan, diag=diag)
