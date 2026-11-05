"""旧 _InferenceScoresMixin 导入兼容；规则主体位于 domain.inference_rules.scores。"""

from domain.inference_rules import scores as rules


class _InferenceScoresMixin:
    _cap_all_outcomes_to_anchor = classmethod(rules._cap_all_outcomes_to_anchor)
    _apply_near_tie_stage_cap = classmethod(rules._apply_near_tie_stage_cap)
    _apply_cumulative_near_tie_cap = classmethod(rules._apply_cumulative_near_tie_cap)
    _build_laliga_model_draw_attribution_summary = classmethod(rules._build_laliga_model_draw_attribution_summary)
    _build_draw_mass_attribution_summary = classmethod(rules._build_draw_mass_attribution_summary)
    _calibrate_confidence_with_league_learning = classmethod(rules._calibrate_confidence_with_league_learning)
    _mix_cross_direction_scores = staticmethod(rules._mix_cross_direction_scores)
    _restore_league_directional_score_tail = staticmethod(rules._restore_league_directional_score_tail)
    _parse_score_name = staticmethod(rules._parse_score_name)
    _score_winner_label = staticmethod(rules._score_winner_label)
    _score_total_goals = staticmethod(rules._score_total_goals)
    _lookup_score_probability = staticmethod(rules._lookup_score_probability)
    _select_high_total_tail_score = staticmethod(rules._select_high_total_tail_score)
    _select_laliga_away_over_tail_score = staticmethod(rules._select_laliga_away_over_tail_score)
    _resolve_serie_a_tail_preserve_scores = staticmethod(rules._resolve_serie_a_tail_preserve_scores)
    _rerank_scores_for_under_three = staticmethod(rules._rerank_scores_for_under_three)
