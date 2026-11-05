from __future__ import annotations

import os

from domain.league_strategies.base import LeagueStrategy
from domain.league_strategies.types import (
    InferencePolicyContext,
    InferencePolicyResult,
    OutcomeAdjustmentContext,
    OutcomeAdjustmentPlanResult,
    ScoreRerankContext,
    ScoreRerankResult,
    StrategyStatus,
)
from domain.review_bias import ReviewBiasService

from .config_loader import LaLigaStrategyConfigLoader
from .score_logic import LaLigaScoreLogic


class LaLigaStrategy(LeagueStrategy):
    league_code = "la_liga"

    def __init__(self, review_bias_service=None):
        self.review_bias_service = review_bias_service or ReviewBiasService({}, None)
        self.config_loader = LaLigaStrategyConfigLoader(self.review_bias_service)
        self.score_logic = LaLigaScoreLogic()

    def status(self) -> StrategyStatus:
        return StrategyStatus(
            league_code="la_liga",
            enabled=True,
            status="stable",
            score_schema={
                "enabled": True,
                "version": "v1",
                "state": "kept_first_pass",
                "features": [
                    "policy_overlay",
                    "outcome_plan",
                    "template_bias",
                    "coverage_priority",
                ],
            },
            note="西甲已接管推理与胜平负策略，比分 schema 保留第一版",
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

        raw_xg_weight = os.environ.get("AB_LA_LIGA_XG")
        try:
            xg_weight = float(raw_xg_weight) if raw_xg_weight not in (None, "") else 0.0
        except (TypeError, ValueError):
            xg_weight = 0.0
        policy.update({
            "recent_form_weight": float(context.base_recent_form_weight or 0.0),
            "xg_blend_weight": xg_weight,
            "experience_gate_top_k": 0,
            "experience_gate_blend": 0.0,
            "draw_promote_prob_min": 0.99,
            "draw_promote_ha_gap_max": 0.0,
            "outcome_probability_temperature": 0.80,
            "xg_overheat_confidence_scale": 1.0,
            "draw_retention_cap": 0.012,
            "draw_retention_trim_max": 0.010,
            "draw_bias_dampen": 0.012,
            "draw_confirmation_shallow_boost": 0.012,
            "draw_confirmation_medium_boost": 0.006,
            "draw_to_side_relief_shift": 0.024,
            "draw_to_side_gap_max": 0.08,
            "draw_to_side_draw_prob_max": 0.43,
            "draw_to_side_side_prob_min": 0.28,
            "draw_to_side_market_gap_min": 0.45,
            "fragile_false_draw_suppression_enabled": True,
            "fragile_false_draw_gap_max": 0.015,
            "fragile_false_draw_draw_prob_min": 0.34,
            "fragile_false_draw_away_shift_min": 0.04,
            "laliga_home_pump_trap_flip_min_samples": 3,
            "laliga_home_pump_trap_flip_min_miss_rate": 0.45,
            "outcome_stage_flip_permissions": {
                "live_outcome_adjustment": True,
                "review_outcome_adjustment": True,
                "review_outcome_adjustment_retry": False,
                "match_intelligence_adjustment": False,
                "real_market_over_under_outcome_adjustment": False,
                "draw_confirmation_guard": False,
                "market_sentiment_adjustment": "draw_only",
                "market_operation_adjustment": "draw_only",
                "euro_upset_similarity_adjustment": "draw_only",
                "laliga_home_pump_trap_adjustment": True,
                "final_direction_arbitration": True,
            },
            "ablation_mode": "la_liga_conservative",
            "outcome_policy_owner": self.league_code,
        })
        diag.update({
            "owner": "strategy",
            "phase": "la_liga_inference_policy",
            "strategy": self.league_code,
        })
        return InferencePolicyResult(policy=policy, diag=diag)

    @staticmethod
    def _project_shifts(probabilities, top_key, draw_shift, away_shift, home_shift):
        projected = {
            key: max(0.0, float((probabilities or {}).get(key) or 0.0))
            for key in ("home_win", "draw", "away_win")
        }
        total_shift = max(0.0, draw_shift) + max(0.0, away_shift) + max(0.0, home_shift)
        available = max(0.0, projected.get(top_key, 0.0) - 0.02)
        actual_shift = min(total_shift, available)
        scale = actual_shift / total_shift if total_shift > 0 else 0.0
        if top_key in projected:
            projected[top_key] -= actual_shift
        projected["draw"] += max(0.0, draw_shift) * scale
        projected["away_win"] += max(0.0, away_shift) * scale
        projected["home_win"] += max(0.0, home_shift) * scale
        total = sum(projected.values()) or 1.0
        return {key: value / total for key, value in projected.items()}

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
        policy = context.strategy_policy if isinstance(context.strategy_policy, dict) else {}
        signals = list(diag.get("signals") or [])
        top_key = context.top_key
        top_prob = float(runtime.get("top_prob") or 0.0)
        top_lead = float(runtime.get("top_lead") or 0.0)
        draw_prob = float(probabilities.get("draw") or 0.0)
        other_side_key = "away_win" if top_key == "home_win" else "home_win" if top_key == "away_win" else ""
        other_side_prob = float(probabilities.get(other_side_key) or 0.0) if other_side_key else 0.0
        depth = str(runtime.get("handicap_depth_bucket") or "").strip()
        strength_bucket = str(runtime.get("strength_gap_bucket") or "").strip()
        euro_support = str(runtime.get("euro_support_bucket") or "").strip()
        goal_pressure = str(runtime.get("goal_pressure") or "").strip()
        supports_upset = bool(runtime.get("supports_upset"))
        model_draw = runtime.get("model_draw_attribution") if isinstance(runtime.get("model_draw_attribution"), dict) else {}
        market_review = runtime.get("current_market_review") if isinstance(runtime.get("current_market_review"), dict) else {}
        euro_direction = str(((market_review.get("euro") or {}).get("direction")) or "").strip()
        asian_direction = str(((market_review.get("asian") or {}).get("direction")) or "").strip()
        market_alignment = str(market_review.get("alignment") or "").strip()

        near_draw = bool(
            top_key in {"home_win", "away_win"}
            and not supports_upset
            and strength_bucket == "balanced"
            and depth in {"level_ball", "level_shallow", "level_medium"}
            and euro_support in {"strong_support", "soft_support", "draw_guarded", "market_opposes"}
            and goal_pressure in {"under", "balanced", ""}
            and (
                (depth in {"level_ball", "level_shallow"} and draw_prob >= 0.32 and other_side_prob >= 0.30 and top_prob <= 0.37 and top_lead <= 0.05)
                or (depth == "level_medium" and draw_prob >= 0.31 and other_side_prob >= 0.28 and top_prob <= 0.38 and top_lead <= 0.03)
            )
        )
        medium_gap = bool(
            not near_draw
            and top_key in {"home_win", "away_win"}
            and not supports_upset
            and strength_bucket == "balanced"
            and depth in {"level_shallow", "level_medium"}
            and euro_support in {"strong_support", "soft_support", "draw_guarded", "market_opposes"}
            and goal_pressure in {"under", "balanced", ""}
            and (
                (depth == "level_shallow" and draw_prob >= 0.29 and other_side_prob >= 0.29 and top_prob <= (0.41 if euro_support == "market_opposes" else 0.375) and top_lead <= (0.09 if euro_support == "market_opposes" else 0.06))
                or (depth == "level_medium" and draw_prob >= 0.30 and other_side_prob >= 0.27 and top_prob <= 0.395 and top_lead <= 0.06)
            )
        )
        weakest_source = str(model_draw.get("weakest_draw_source") or "").strip()
        weakest_value = float(model_draw.get("weakest_draw_value") or 0.0)
        market_draw = float(model_draw.get("market_draw") or 0.0)
        model_only_draw = float(model_draw.get("model_only_draw") or 0.0)
        fusion_draw = float(model_draw.get("fusion_final_draw") or 0.0)
        source_aware = bool(
            top_key in {"home_win", "away_win"}
            and not supports_upset
            and strength_bucket == "balanced"
            and depth in {"level_shallow", "level_medium"}
            and euro_support in {"strong_support", "soft_support", "draw_guarded", "market_opposes"}
            and goal_pressure in {"under", "balanced", ""}
            and draw_prob >= 0.28
            and top_lead <= 0.08
            and weakest_source in {"elo", "glicko"}
            and weakest_value <= 0.19
            and market_draw >= 0.27
            and model_only_draw >= 0.19
            and market_draw - fusion_draw >= 0.005
            and model_only_draw - weakest_value >= 0.04
        )
        micro_gap = bool(
            top_key == "home_win"
            and not supports_upset
            and strength_bucket == "balanced"
            and depth in {"level_ball", "level_medium"}
            and euro_support in {"strong_support", "soft_support", "draw_guarded"}
            and goal_pressure in {"under", "balanced", ""}
            and draw_prob >= (0.29 if depth == "level_ball" else 0.30)
            and float(probabilities.get("away_win") or 0.0) >= (0.24 if depth == "level_ball" else 0.27)
            and top_prob <= (0.39 if depth == "level_ball" else 0.38)
            and top_lead <= (0.03 if depth == "level_ball" else 0.035)
        )

        draw_shift = float(plan.get("draw_shift") or 0.0)
        if near_draw:
            draw_shift = max(draw_shift, min(0.05 if depth in {"level_ball", "level_shallow"} else 0.03, max(0.0, top_lead + 0.0012), max(0.0, top_prob - 0.02)))
            signals.append("review-league-la-liga-near-draw-lift")
        if medium_gap:
            competing_shift = float(plan.get("away_shift") or 0.0) if top_key == "home_win" else float(plan.get("home_shift") or 0.0)
            draw_shift = max(draw_shift, min(
                0.06 if depth == "level_shallow" else 0.04,
                max(0.018 if depth == "level_shallow" else 0.014, max(0.0, top_lead + 0.0012), max(0.0, competing_shift + max(0.0, other_side_prob - draw_prob) + 0.0008)),
                max(0.0, top_prob - 0.02),
            ))
            signals.append("review-league-la-liga-medium-gap-draw-lift")
        if source_aware:
            draw_shift = max(draw_shift, min(0.032, max(0.012, top_lead + 0.001), max(0.0, top_prob - 0.02)))
            signals.append("review-league-la-liga-source-aware-draw-lift")
        if micro_gap:
            draw_shift = max(draw_shift, 0.008 if depth == "level_ball" else 0.006)
            signals.append("review-league-la-liga-micro-gap-draw-lift")
        plan["draw_shift"] = draw_shift

        projected = self._project_shifts(
            probabilities,
            top_key,
            draw_shift,
            float(plan.get("away_shift") or 0.0),
            float(plan.get("home_shift") or 0.0),
        )
        ou_signals = {str(item).strip() for item in (runtime.get("ou_signal_names") or []) if str(item).strip()}
        home_bias_qualified = bool(runtime.get("home_bias_qualified"))
        low_tempo_retention = bool(
            top_key == "home_win"
            and depth == "level_ball"
            and strength_bucket == "balanced"
            and "review-fragile-home-favorite-correction" in signals
            and goal_pressure == "under"
            and "ou_line_down" in ou_signals
            and projected["draw"] >= 0.36
            and projected["away_win"] >= 0.255
            and 0.0 < projected["home_win"] - projected["draw"] <= 0.012
        )
        medium_retention = bool(
            top_key == "home_win"
            and depth == "level_medium"
            and strength_bucket == "balanced"
            and euro_support == "strong_support"
            and "review-bias-config-floor" in signals
            and not home_bias_qualified
            and goal_pressure in {"balanced", ""}
            and projected["home_win"] <= 0.37
            and projected["draw"] >= 0.34
            and projected["away_win"] >= 0.29
            and 0.0 < projected["home_win"] - projected["draw"] <= 0.03
        )
        plan["draw_retention_mode"] = "low_tempo" if low_tempo_retention else "medium_home" if medium_retention else ""

        home_price = runtime.get("home_price")
        draw_price = runtime.get("draw_price")
        away_price = runtime.get("away_price")
        draw_to_side = bool(
            top_key == "draw"
            and depth in {"level_ball", "level_shallow", "level_medium"}
            and projected["draw"] <= float(policy.get("draw_to_side_draw_prob_max") or 0.43)
            and max(projected["home_win"], projected["away_win"]) >= float(policy.get("draw_to_side_side_prob_min") or 0.28)
            and abs(projected["home_win"] - projected["away_win"]) <= float(policy.get("draw_to_side_gap_max") or 0.08)
            and home_price is not None
            and draw_price is not None
            and away_price is not None
            and float(draw_price) - min(float(home_price), float(away_price)) >= float(policy.get("draw_to_side_market_gap_min") or 0.45)
            and goal_pressure in {"balanced", "", "under"}
        )
        plan["draw_to_side_target"] = (
            "home_win" if draw_to_side and float(home_price) <= float(away_price)
            else "away_win" if draw_to_side
            else ""
        )
        plan["draw_to_side_relief_shift"] = float(policy.get("draw_to_side_relief_shift") or 0.024)
        strength_value = float(context.strength_diff or 0.0)
        review_flip_policy = True
        if (
            top_key == "away_win"
            and depth == "level_shallow"
            and strength_bucket == "huge"
            and euro_support == "market_opposes"
            and draw_prob >= 0.29
        ):
            review_flip_policy = False
        elif (
            top_key == "home_win"
            and depth == "level_medium"
            and strength_value <= -12.0
            and euro_direction == "away"
            and asian_direction == "home"
            and market_alignment == "euro_asian_divergence"
        ):
            review_flip_policy = "draw_only"
        plan["review_flip_policy"] = review_flip_policy
        plan["la_liga_strategy_owned"] = True
        diag.update({
            "owner": "strategy",
            "phase": "la_liga_outcome_policy",
            "strategy": self.league_code,
            "signals": list(dict.fromkeys(signals)),
        })
        return OutcomeAdjustmentPlanResult(plan=plan, diag=diag)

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
        merged_diag.setdefault("la_liga_strategy", {})
        merged_diag["la_liga_strategy"].update(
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
