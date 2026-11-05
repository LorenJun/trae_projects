"""旧 _MarketMixin 导入兼容；规则主体位于 domain.inference_rules.market。"""

from domain.inference_rules import market as rules


class _MarketMixin:
    OPERATION_WEIGHTS_MAX_AGE_DAYS = rules.OPERATION_WEIGHTS_MAX_AGE_DAYS
    apply_dynamic_weights = rules.apply_dynamic_weights
    _market_implied_1x2 = rules._market_implied_1x2
    _favor_label_from_side = staticmethod(rules._favor_label_from_side)
    _promote_runner_up_to_top = staticmethod(rules._promote_runner_up_to_top)
    _finalize_home_venue_draw_decision = rules._finalize_home_venue_draw_decision
    _apply_outcome_stability_guard = rules._apply_outcome_stability_guard
    _apply_draw_proximity_promotion = rules._apply_draw_proximity_promotion
    _allow_league_review_cross_side_flip = staticmethod(rules._allow_league_review_cross_side_flip)
    _apply_league_final_direction_guard = staticmethod(rules._apply_league_final_direction_guard)
    _resolve_market_alpha = rules._resolve_market_alpha
    _build_expert_signals = rules._build_expert_signals
    detect_market_odds_anomaly = rules.detect_market_odds_anomaly
    _euro_movement_evidence = rules._euro_movement_evidence
    detect_market_movement_sentiment = rules.detect_market_movement_sentiment
    apply_market_sentiment_adjustment = rules.apply_market_sentiment_adjustment
    classify_market_operation_pattern = rules.classify_market_operation_pattern
    _load_operation_weights = rules._load_operation_weights
    _direction_matrix_bias = classmethod(rules._direction_matrix_bias)
    apply_market_operation_adjustment = rules.apply_market_operation_adjustment
