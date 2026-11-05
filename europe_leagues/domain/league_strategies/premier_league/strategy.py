from __future__ import annotations

import os

from domain.league_strategies.base import LeagueStrategy
from domain.league_strategies.types import (
    InferencePolicyContext,
    InferencePolicyResult,
    OutcomeAdjustmentContext,
    OutcomeAdjustmentPlanResult,
    RetryReviewContext,
    RetryReviewResult,
    ScorePreserveContext,
    ScorePreserveResult,
    ScoreRerankContext,
    ScoreRerankResult,
    StrategyStatus,
)


class PremierLeagueStrategy(LeagueStrategy):
    league_code = "premier_league"

    def status(self) -> StrategyStatus:
        return StrategyStatus(
            league_code="premier_league",
            enabled=True,
            status="stabilizing",
            score_schema={
                "enabled": True,
                "version": "v1",
                "state": "migrated_majority",
                "features": [
                    "policy_overlay",
                    "outcome_plan",
                    "retry_gate",
                    "score_rerank",
                    "preserve",
                ],
            },
            note="英超已迁入 major behavior ownership，当前处于 shared control-flow 与 diagnostics 收口期",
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

        if depth_bucket == "level_ball":
            policy.update({
                "recent_form_weight": min(base_recent, 0.18),
                "xg_blend_weight": 0.0,
                "experience_gate_top_k": 30,
                "experience_gate_min_samples": 16,
                "experience_gate_dominant_rate": 0.64,
                "experience_gate_blend": 0.40,
                "draw_promote_prob_min": 0.31,
                "draw_promote_ha_gap_max": 0.14,
                "xg_overheat_margin_threshold": 0.24,
                "xg_overheat_confidence_scale": 0.80,
            })
        elif depth_bucket == "level_shallow":
            policy.update({
                "recent_form_weight": min(base_recent, 0.24),
                "xg_blend_weight": 0.0,
                "experience_gate_top_k": 28,
                "experience_gate_min_samples": 14,
                "experience_gate_dominant_rate": 0.62,
                "experience_gate_blend": 0.44,
                "draw_promote_prob_min": 0.34,
                "draw_promote_ha_gap_max": 0.10,
                "xg_overheat_margin_threshold": 0.26,
                "xg_overheat_confidence_scale": 0.82,
            })
        elif depth_bucket == "level_medium":
            policy.update({
                "recent_form_weight": base_recent,
                "xg_blend_weight": 0.10,
                "experience_gate_top_k": 25,
                "experience_gate_min_samples": 12,
                "experience_gate_dominant_rate": 0.60,
                "experience_gate_blend": 0.50,
                "draw_promote_prob_min": 0.32,
                "draw_promote_ha_gap_max": 0.12,
                "xg_overheat_margin_threshold": 0.30,
                "xg_overheat_confidence_scale": 0.85,
            })
        elif depth_bucket == "level_deep":
            policy.update({
                "recent_form_weight": max(base_recent, 0.42),
                "xg_blend_weight": 0.22,
                "experience_gate_top_k": 20,
                "experience_gate_min_samples": 10,
                "experience_gate_dominant_rate": 0.57,
                "experience_gate_blend": 0.55,
                "draw_promote_prob_min": 0.34,
                "draw_promote_ha_gap_max": 0.10,
                "xg_overheat_margin_threshold": 0.34,
                "xg_overheat_confidence_scale": 0.89,
            })
        elif depth_bucket == "level_very_deep":
            policy.update({
                "recent_form_weight": max(base_recent, 0.50),
                "xg_blend_weight": 0.30,
                "experience_gate_top_k": 18,
                "experience_gate_min_samples": 8,
                "experience_gate_dominant_rate": 0.55,
                "experience_gate_blend": 0.58,
                "draw_promote_prob_min": 0.36,
                "draw_promote_ha_gap_max": 0.08,
                "xg_overheat_margin_threshold": 0.40,
                "xg_overheat_confidence_scale": 0.92,
            })
        else:
            policy.update({
                "recent_form_weight": min(base_recent, 0.24),
                "xg_blend_weight": 0.0,
                "experience_gate_top_k": 28,
                "experience_gate_min_samples": 14,
                "experience_gate_dominant_rate": 0.62,
                "experience_gate_blend": 0.42,
                "draw_promote_prob_min": 0.31,
                "draw_promote_ha_gap_max": 0.14,
                "xg_overheat_margin_threshold": 0.26,
                "xg_overheat_confidence_scale": 0.82,
            })

        ablation = str(os.environ.get("EPL_HANDICAP_ABLATION") or "").strip().lower()
        if ablation == "draw_only":
            policy["xg_blend_weight"] = 0.0
            policy["experience_gate_blend"] = 0.0
        elif ablation == "experience_only":
            policy["xg_blend_weight"] = 0.0
            policy["draw_promote_prob_min"] = 0.99
            policy["draw_promote_ha_gap_max"] = 0.0
        elif ablation == "xg_only":
            policy["experience_gate_blend"] = 0.0
            policy["draw_promote_prob_min"] = 0.99
            policy["draw_promote_ha_gap_max"] = 0.0
        elif ablation == "recent_only":
            policy["xg_blend_weight"] = 0.0
            policy["experience_gate_blend"] = 0.0
            policy["draw_promote_prob_min"] = 0.99
            policy["draw_promote_ha_gap_max"] = 0.0
        policy.update({
            # The legacy draw promotion only reorders the label without moving
            # probability mass. EPL decisions must come from an auditable
            # posterior stage instead.
            "draw_promote_enabled": False,
            "premier_final_draw_retention_enabled": True,
            "premier_final_draw_retention_margin": 0.0005,
            "premier_final_draw_retention_max_shift": 0.09,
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
        })
        policy["ablation_mode"] = ablation or "full"

        diag.update({
            "owner": "strategy_overlay",
            "phase": "phase_a_policy_only",
            "handicap_depth_bucket": depth_bucket,
            "strategy": self.league_code,
            "overridden_fields": [
                "recent_form_weight",
                "xg_blend_weight",
                "experience_gate_top_k",
                "experience_gate_min_samples",
                "experience_gate_dominant_rate",
                "experience_gate_blend",
                "draw_promote_prob_min",
                "draw_promote_ha_gap_max",
                "xg_overheat_margin_threshold",
                "xg_overheat_confidence_scale",
                "draw_promote_enabled",
                "outcome_stage_flip_permissions",
                "outcome_policy_owner",
                "ablation_mode",
            ],
        })
        return InferencePolicyResult(policy=policy, diag=diag)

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
        top_prob = float(runtime.get("top_prob") or 0.0)
        top_lead = float(runtime.get("top_lead") or 0.0)
        supports_upset = bool(runtime.get("supports_upset"))
        pressure_side = str(runtime.get("pressure_side") or "").strip()
        favored_side = str(runtime.get("favored_side") or "").strip()
        risk_score = float(runtime.get("risk_score") or 0.0)
        premier_home_draw_relief = runtime.get("premier_home_draw_relief") if isinstance(runtime.get("premier_home_draw_relief"), dict) else {}
        motivation_min_score = float(runtime.get("motivation_min_score") or 8.0)

        premier_strong_away_upset = bool(
            supports_upset
            and favored_side == "away"
            and pressure_side == "home"
            and risk_score >= max(12.0, motivation_min_score)
        )
        premier_home_prob_max = float(premier_home_draw_relief.get("home_prob_max") or 0.38)
        premier_draw_prob_min = float(premier_home_draw_relief.get("draw_prob_min") or 0.33)
        premier_away_prob_min = float(premier_home_draw_relief.get("away_prob_min") or 0.29)
        if premier_strong_away_upset:
            premier_home_prob_max += 0.015
            premier_draw_prob_min = max(0.0, premier_draw_prob_min - 0.04)
            premier_away_prob_min = max(0.0, premier_away_prob_min - 0.02)

        premier_balanced_unknown_case = bool(
            str(runtime.get("handicap_depth_bucket") or "").strip() == "unknown"
            and top_prob <= 0.43
            and float(probabilities.get("draw", 0.0)) >= 0.30
            and float(probabilities.get("away_win", 0.0)) >= 0.27
            and top_lead <= 0.12
        )
        premier_balanced_medium_case = bool(
            str(runtime.get("handicap_depth_bucket") or "").strip() == "level_medium"
            and top_prob <= 0.405
            and float(probabilities.get("draw", 0.0)) >= 0.31
            and float(probabilities.get("away_win", 0.0)) >= 0.255
            and top_lead <= 0.07
            and str(runtime.get("euro_support_bucket") or "").strip() in {"strong_support", "unknown", "market_opposes"}
        )
        premier_balanced_guard_case = bool(
            str(runtime.get("scenario_name") or "").strip() == "balanced_draw_guard"
            and str(runtime.get("handicap_depth_bucket") or "").strip() in {"level_ball", "level_medium"}
            and top_prob <= 0.405
            and float(probabilities.get("draw", 0.0)) >= 0.265
            and float(probabilities.get("away_win", 0.0)) >= 0.275
            and top_lead <= 0.09
        )
        premier_balanced_case = premier_balanced_unknown_case or premier_balanced_medium_case or premier_balanced_guard_case
        premier_allowed_buckets = {
            str(item).strip() for item in (premier_home_draw_relief.get("allowed_buckets") or []) if str(item).strip()
        }

        if (
            context.top_key == "home_win"
            and premier_home_draw_relief.get("enabled", True)
            and float(probabilities.get("home_win", 0.0)) <= premier_home_prob_max
            and (
                float(probabilities.get("draw", 0.0)) >= premier_draw_prob_min
                or premier_balanced_case
            )
            and (
                float(probabilities.get("away_win", 0.0)) >= premier_away_prob_min
                or premier_balanced_case
            )
            and str(runtime.get("handicap_depth_bucket") or "").strip() in premier_allowed_buckets
        ):
            plan["draw_shift"] = max(float(plan.get("draw_shift") or 0.0), float(premier_home_draw_relief.get("draw_shift") or 0.028))
            diag.setdefault("signals", [])
            diag["signals"].append("review-league-premier-home-draw-relief")
            if premier_strong_away_upset:
                plan["away_shift"] = max(float(plan.get("away_shift") or 0.0), float(premier_home_draw_relief.get("strong_away_shift") or 0.026), 0.026)
                diag["signals"].append("review-league-premier-away-upset-support")
            elif premier_balanced_case:
                plan["away_shift"] = max(float(plan.get("away_shift") or 0.0), float(premier_home_draw_relief.get("balanced_away_floor") or 0.022), 0.022)
                diag["signals"].append("review-league-premier-balanced-away-floor")
            max_draw_ratio = float(premier_home_draw_relief.get("max_draw_ratio_vs_away") or 1.0)
            if float(plan.get("away_shift") or 0.0) > 0 and float(plan.get("draw_shift") or 0.0) > float(plan.get("away_shift") or 0.0) * max_draw_ratio:
                plan["draw_shift"] = float(plan.get("away_shift") or 0.0) * max_draw_ratio

        follow_through_cfg = premier_home_draw_relief.get("follow_through") if isinstance(premier_home_draw_relief.get("follow_through"), dict) else {}
        follow_through_active = bool(
            follow_through_cfg.get("enabled", True)
            and (
                "review-league-premier-away-upset-support" in (diag.get("signals") or [])
                or "review-league-premier-balanced-away-floor" in (diag.get("signals") or [])
            )
        )
        plan["follow_through_active"] = follow_through_active
        if follow_through_active:
            plan["follow_through_draw_away_gap_max"] = float(follow_through_cfg.get("draw_away_gap_max") or 0.04)
            plan["follow_through_max_trim"] = float(follow_through_cfg.get("max_trim") or 0.02)
            plan["follow_through_target_margin"] = float(follow_through_cfg.get("target_margin") or 0.001)

        plan["suppress_tie_force"] = bool(
            str(runtime.get("handicap_depth_bucket") or "").strip() == "level_ball"
            and "review-fragile-home-favorite-correction" in (diag.get("signals") or [])
            and (
                "review-motivation-risk-correction" in (diag.get("signals") or [])
                or "review-narrow-away-bump" in (diag.get("signals") or [])
                or bool(float(plan.get("draw_shift") or 0.0) > 0.0)
            )
        )
        review_flip_policy = "draw_only"
        if context.top_key == "away_win" and float(context.strength_diff or 0.0) <= -15.0:
            # A clear away strength edge must not be diluted into a draw merely
            # because the nominal home side still owns a shallow handicap.
            review_flip_policy = False
        elif (
            context.top_key == "home_win"
            and str(runtime.get("handicap_depth_bucket") or "").strip() == "level_ball"
            and not supports_upset
        ):
            # Level-ball EPL draw protection needs an independent upset signal;
            # otherwise the generic fragile-favorite rule over-corrects.
            review_flip_policy = False
        plan["review_flip_policy"] = review_flip_policy
        plan["outcome_policy_owner"] = self.league_code

        diag.update({
            "owner": "strategy",
            "phase": "premier_league_outcome_policy",
            "strategy": self.league_code,
        })
        if "signals" in diag:
            diag["signals"] = list(dict.fromkeys(diag["signals"]))
        return OutcomeAdjustmentPlanResult(plan=plan, diag=diag)

    def resolve_retry_review(
        self,
        context: RetryReviewContext,
        *,
        fallback,
    ) -> RetryReviewResult:
        legacy = fallback(context)
        if context.league_code != self.league_code:
            return legacy

        retry_has_premier_away_support = bool(
            set(context.review_outcome_signals or []).intersection({
                "review-league-premier-away-upset-support",
                "review-league-premier-balanced-away-floor",
                "review-league-premier-away-follow-through",
            })
        )
        retry_strong_away_motivation = bool(
            bool((context.motivation_risk or {}).get("supports_upset"))
            and str((context.motivation_risk or {}).get("favored_side") or "").strip() == "away"
            and str((context.motivation_risk or {}).get("pressure_side") or "").strip() == "home"
            and float((context.motivation_risk or {}).get("score") or 0.0) >= 12.0
        )
        retry_balanced_home_top_case = bool(
            context.top_label == "主胜"
            and float(context.home_prob or 0.0) <= 0.392
            and float(context.draw_prob or 0.0) >= 0.318
            and float(context.away_prob or 0.0) >= 0.272
            and float(context.top_lead or 0.0) <= 0.07
        )
        eligible = bool(
            context.top_label == "主胜"
            and not retry_has_premier_away_support
            and (retry_strong_away_motivation or retry_balanced_home_top_case)
        )
        retry_upset_signal = dict(context.preliminary_upset_potential or {}) if isinstance(context.preliminary_upset_potential, dict) else {}
        if eligible and retry_balanced_home_top_case and not retry_strong_away_motivation:
            retry_upset_signal["motivation_risk"] = {
                "available": True,
                "supports_upset": True,
                "favored_side": "away",
                "pressure_side": "home",
                "score": 12.0,
            }
        return RetryReviewResult(
            eligible=eligible,
            retry_upset_signal=retry_upset_signal if eligible else None,
            diag={
                "league_code": self.league_code,
                "top_label": context.top_label,
                "motivation_risk": context.motivation_risk,
                "strong_away_motivation": retry_strong_away_motivation,
                "balanced_home_top_case": retry_balanced_home_top_case,
                "top_lead": round(float(context.top_lead or 0.0), 4),
                "has_premier_away_support": retry_has_premier_away_support,
            },
        )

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

        reranked = list(legacy.top_scores or [])
        legacy_diag = dict(legacy.diag or {})
        ranked_adjusted = list(legacy_diag.get("ranked_adjusted") or [])
        league_ou_learning = legacy_diag.get("league_ou_learning") if isinstance(legacy_diag.get("league_ou_learning"), dict) else {}
        signals = list(diag.get("signals") or [])

        if (
            context.predicted_outcome_label == "主胜"
            and bool(legacy_diag.get("open_match"))
            and not bool(legacy_diag.get("low_tempo_guard"))
            and context.confidence <= 0.45
            and any(score in {"2-1", "2-0"} for score, _prob in reranked)
            and any(score in {"1-1", "1-0"} for score, _prob in reranked)
            and (
                bool(legacy_diag.get("double_pick"))
                or bool((legacy_diag.get("coverage_profile") or {}).get("all_low_templates"))
                or bool((legacy_diag.get("coverage_profile") or {}).get("same_total_layer"))
            )
        ):
            coverage_candidate_name = str(legacy_diag.get("coverage_expansion_candidate") or "").strip()
            coverage_candidate = next(
                ((score, prob) for score, prob in ranked_adjusted if str(score).strip() == coverage_candidate_name),
                None,
            )
            if coverage_candidate and coverage_candidate[0] in {"3-0", "3-1"}:
                prioritized_candidate = (coverage_candidate[0], float(coverage_candidate[1] or 0.0))
                if (
                    coverage_candidate[0] == "3-1"
                    and str(legacy_diag.get("handicap_depth_bucket") or "").strip() == "level_very_deep"
                    and legacy_diag.get("line") is not None
                    and float(legacy_diag.get("line") or 0.0) >= 3.25
                    and legacy_diag.get("over_prob") is not None
                    and legacy_diag.get("under_prob") is not None
                    and float(legacy_diag.get("under_prob") or 0.0) > float(legacy_diag.get("over_prob") or 0.0)
                    and not bool((legacy_diag.get("motivation_risk") or {}).get("supports_upset"))
                ):
                    clean_sheet_candidate = next(
                        ((score, prob) for score, prob in ranked_adjusted if str(score).strip() == "3-0"),
                        None,
                    )
                    if clean_sheet_candidate:
                        prioritized_candidate = (clean_sheet_candidate[0], float(clean_sheet_candidate[1] or 0.0))
                        signals.append("score-home-open-clean-sheet-preference")
                replacement_score = "1-1" if any(score == "1-1" for score, _prob in reranked) else "2-0" if any(score == "2-0" for score, _prob in reranked) else ""
                lead_score = "2-1" if any(score == "2-1" for score, _prob in reranked) else "1-0" if any(score == "1-0" for score, _prob in reranked) else prioritized_candidate[0]
                replaced = False
                reordered = []
                for score, prob in reranked:
                    if replacement_score and not replaced and score == replacement_score:
                        reordered.append(prioritized_candidate)
                        replaced = True
                        continue
                    if score != prioritized_candidate[0]:
                        reordered.append((score, prob))
                if not replaced:
                    reordered.append(prioritized_candidate)
                reranked = sorted(
                    self._rescale_score_list(reordered),
                    key=lambda item: (
                        0 if item[0] == lead_score else 1 if item[0] == prioritized_candidate[0] else 2,
                        -float(item[1] or 0.0),
                    ),
                )[: context.limit]
                signals.append("score-home-open-coverage-priority")

        if (
            context.predicted_outcome_label == "主胜"
            and not bool(legacy_diag.get("open_match"))
            and not bool(legacy_diag.get("double_pick"))
            and bool(legacy_diag.get("low_tempo_guard"))
            and float(context.confidence or 0.0) <= 0.44
            and float(legacy_diag.get("secondary_gap") or 0.0) <= 0.08
            and legacy_diag.get("line") is not None
            and float(legacy_diag.get("line") or 0.0) <= 2.5
            and legacy_diag.get("over_prob") is not None
            and legacy_diag.get("under_prob") is not None
            and float(legacy_diag.get("under_prob") or 0.0) > float(legacy_diag.get("over_prob") or 0.0)
            and (float(legacy_diag.get("under_prob") or 0.0) - float(legacy_diag.get("over_prob") or 0.0)) <= 0.12
            and any(score == "1-0" for score, _prob in reranked)
            and any(score == "2-1" for score, _prob in reranked)
            and not any(score in {"3-1", "3-2"} for score, _prob in reranked)
            and float(league_ou_learning.get("over25_rate") or 0.0) >= 0.60
            and float(league_ou_learning.get("over35_rate") or 0.0) >= 0.28
            and float(league_ou_learning.get("btts_rate") or 0.0) >= 0.56
            and float(league_ou_learning.get("recent_avg_goals") or 0.0) >= 2.8
            and legacy_diag.get("market_initial_line") is not None
            and legacy_diag.get("market_final_line") is not None
            and float(legacy_diag.get("market_initial_line") or 0.0) >= 3.0
            and float(legacy_diag.get("market_final_line") or 0.0) <= 2.5
            and (float(legacy_diag.get("market_initial_line") or 0.0) - float(legacy_diag.get("market_final_line") or 0.0)) >= 0.5
        ):
            preferred_ceiling_scores = ["3-2", "3-1"]
            if float(league_ou_learning.get("btts_rate") or 0.0) >= 0.6 and float(context.away_lambda or 0.0) >= 1.1:
                preferred_ceiling_scores = ["4-2", "3-2", "3-1"]
            ceiling_candidate = None
            for preferred_score in preferred_ceiling_scores:
                ceiling_candidate = next(
                    ((score, prob) for score, prob in ranked_adjusted if score == preferred_score),
                    None,
                )
                if ceiling_candidate:
                    break
            if ceiling_candidate:
                replaced = False
                retained_ceiling = (ceiling_candidate[0], float(ceiling_candidate[1] or 0.0))
                reordered = []
                for score, prob in reranked:
                    if not replaced and score == "2-0":
                        reordered.append(retained_ceiling)
                        replaced = True
                        continue
                    if score != retained_ceiling[0]:
                        reordered.append((score, prob))
                if not replaced:
                    reordered.append(retained_ceiling)
                reranked = sorted(
                    self._rescale_score_list(reordered),
                    key=lambda item: (
                        0 if item[0] == "2-1" else 1 if item[0] == retained_ceiling[0] else 2 if item[0] == "1-0" else 3,
                        -float(item[1] or 0.0),
                    ),
                )[: context.limit]
                signals.append("score-premier-home-ceiling-retention")

        if (
            context.predicted_outcome_label == "平局"
            and bool(legacy_diag.get("open_match"))
            and bool(legacy_diag.get("double_pick"))
            and str(legacy_diag.get("secondary_label") or "").strip() == "主胜"
            and legacy_diag.get("line") is not None
            and float(legacy_diag.get("line") or 0.0) >= 3.0
            and legacy_diag.get("over_prob") is not None
            and legacy_diag.get("under_prob") is not None
            and (float(legacy_diag.get("under_prob") or 0.0) - float(legacy_diag.get("over_prob") or 0.0)) >= 0.3
            and float(context.confidence or 0.0) <= 0.37
            and bool((legacy_diag.get("motivation_risk") or {}).get("supports_upset"))
            and str((legacy_diag.get("motivation_risk") or {}).get("pressure_side") or "").strip() == "home"
            and any(score == "1-1" for score, _prob in reranked)
            and any(score == "1-0" for score, _prob in reranked)
        ):
            zero_zero_candidate = next(
                ((score, prob) for score, prob in ranked_adjusted if str(score).strip() == "0-0"),
                None,
            )
            if zero_zero_candidate:
                replaced = False
                retained_zero_zero = (zero_zero_candidate[0], float(zero_zero_candidate[1] or 0.0))
                reordered = []
                for score, prob in reranked:
                    if not replaced and score == "1-0":
                        reordered.append(retained_zero_zero)
                        replaced = True
                        continue
                    if score != "0-0":
                        reordered.append((score, prob))
                if not replaced:
                    reordered.append(retained_zero_zero)
                reranked = sorted(
                    self._rescale_score_list(reordered),
                    key=lambda item: (
                        0 if item[0] == "1-1" else 1 if item[0] == "0-0" else 2,
                        -float(item[1] or 0.0),
                    ),
                )[: context.limit]
                signals.append("score-premier-draw-zero-zero-retention")

        merged_diag = dict(diag)
        merged_diag["signals"] = list(dict.fromkeys(signals))
        merged_diag.setdefault("premier_league_strategy", {})
        merged_diag["premier_league_strategy"].update(
            {
                "rerank_phase": "strategy_owned",
                "home_ceiling_retention_applied": "score-premier-home-ceiling-retention" in signals,
                "home_open_coverage_applied": "score-home-open-coverage-priority" in signals,
                "home_open_clean_sheet_applied": "score-home-open-clean-sheet-preference" in signals,
                "draw_zero_zero_retention_applied": "score-premier-draw-zero-zero-retention" in signals,
            }
        )
        return ScoreRerankResult(top_scores=reranked, diag=merged_diag)

    @staticmethod
    def _rescale_score_list(scores):
        total = sum(float(prob or 0.0) for _score, prob in scores)
        if total <= 0:
            return [(str(score).strip(), float(prob or 0.0)) for score, prob in scores if str(score).strip()]
        return [
            (str(score).strip(), float(prob or 0.0) / total)
            for score, prob in scores
            if str(score).strip()
        ]

    def resolve_preserve_scores(
        self,
        context: ScorePreserveContext,
        *,
        fallback,
    ) -> ScorePreserveResult:
        legacy = fallback(context)

        if context.league_code != self.league_code:
            return legacy

        review_score_diag = context.review_score_diag if isinstance(context.review_score_diag, dict) else {}
        review_score_signals = {
            str(item).strip() for item in (review_score_diag.get("signals") or []) if str(item).strip()
        }

        preserve_top_n = 0
        preserve_scores = []
        preserve_case = ""
        if "score-premier-home-ceiling-retention" in review_score_signals and len(context.top_scores) >= 3:
            preserve_top_n = 3
            preserve_case = "home_ceiling_retention"
            preserve_scores = [
                str(score).strip() for score, _prob in context.top_scores[:3] if str(score).strip()
            ]
        elif (
            (
                "score-home-open-coverage-priority" in review_score_signals
                or "score-home-open-clean-sheet-preference" in review_score_signals
            )
            and len(context.top_scores) >= 2
        ):
            preserve_top_n = 2
            preserve_case = "home_open_coverage"
            preserve_scores = [
                str(score).strip() for score, _prob in context.top_scores[:2] if str(score).strip()
            ]
        elif "score-premier-draw-zero-zero-retention" in review_score_signals and len(context.top_scores) >= 2:
            preserve_top_n = 2
            preserve_case = "draw_zero_zero_retention"
            preserve_scores = [
                str(score).strip() for score, _prob in context.top_scores[:2] if str(score).strip()
            ]

        if not preserve_scores:
            return legacy

        diag = dict(legacy.diag or {})
        diag.setdefault("premier_league_strategy", {})
        diag["premier_league_strategy"].update(
            {
                "preserve_phase": "strategy_owned",
                "preserve_case": preserve_case,
                "preserve_top_n": preserve_top_n,
                "lock_preserved_order": True,
                "preserve_scores": preserve_scores,
            }
        )

        return ScorePreserveResult(
            preserve_top_n=preserve_top_n,
            lock_preserved_order=True,
            preserve_scores=preserve_scores,
            diag=diag,
        )
