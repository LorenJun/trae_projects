"""公共嵌套字段白名单；未知扩展字段必须经过明确评审后加入。"""
import math
import re


NESTED_KEYS = frozenset("""
market_mean_divergence totals_mean_divergence totals_mean_warning
model_total_lambda market_total_lambda absolute_delta delta threshold triggered
market_quote probability_basis first_divergent_layer delta_from_market
schema_version status reason reasons checked_at passed action mode enabled available
match_id home_team away_team match_date match_time identity_verified companies
selections primary secondary minimum_selection_count scenario risk_index source_upset_index
derived_risk_index top_probability probability_gap asian_line totals_line draw_rate short_rest
favorite_overheat tail_audit selection_constraints selection_solver model_market_disagreement
market_primary limits single_remaining_probability remaining_probability omitted_probabilities
draw_omitted market_draw_probability market_draw_protection mandatory_labels mandatory_reasons
model_only_probabilities model_only_source model_runner_up_protection high_variance_two_ends
divergence_draw_protection mandatory_covers_passed budget_relaxation_allowed minimum_count
maximum_count ranking feasible_count selection_risk_profile unconfirmed_lineup_single_forbidden
single_min_probability max_omitted_outcome_probability high_variance_opposite_min_probability
home away draw home_win away_win 主胜 平局 客胜 over under total line probability
prediction predicted_winner confidence direction forecast_argmax analysis_direction
index level factors severity title strategy recommended_cover forbid_single
required_cover_codes selection_codes market_avoid market_caution market_grade
policy_id policy_version primary_market secondary_markets allowed_markets
preferred_markets prohibited_markets downgraded_markets stake_cap stake_fraction
minimum_sample evidence_sample sample_count selection_policy market_specialization
grade caution avoid note label score risk_breakdown top_drivers
market_quality_passed market_trajectory dynamic_evidence probability_policy
adjustment_applied initial final euro asian totals kelly alignment odds_delta
implied_initial implied_final implied_delta handicap_text handicap_value
home_water away_water water_format water_comparison raw_water home_raw away_raw
line_delta home_water_delta away_water_delta handicap_move lowest source
欧赔 亚值 大小球 凯利 captured_at initial_as_of latest_as_of bookmaker
quote_time fetched_at available_at format rules market_type
top3_absolute top3_mass top3_conditional tail_mass score_distribution
probability_sum normalized top_scores score probability_audit
model_components algorithm family poisson dixon_coles bayesian logistic_regression
random_forest xg expert ensemble elo glicko market_baseline upset_signal reliability
market_favorite definition heat heat_reason draw_component other_win_component
counterevidence release_condition probability_is_reliability calibration_support
real_qualification estimation_interval interval_reason model_js model market combined
n ess weight_sum relaxations probability_adjustment_authorized interval_method
support evidence_count historical_count hit_rate win_rate draw_rate away_rate
effective_sample_size similarity distance reference_only qualified
estimation_interval block_count confidence repetitions estimate qualification
available_groups roster_freshness_available competition_load_available quality
missing_is_neutral groups complete_groups home_attack away_attack home_defense
away_defense enabled archived memory_updated result_sync_registered archive_only
market recommended_market recommended_secondary_markets expected_goals
lower upper method checkpoint fee net_ev ev settlement profit
model_probability market_probability combined_probability disagreement
home_score away_score tail overflow total_goals risk_candidates
league_code league_name strong_teams downgrade_rules market_style tags summary tier
handicap_bucket matched_rule_id matched_downgrade_rule_id matched_rule_grade
matched_rule_note downgrade_note bet_allowed evaluation_mode source_market
league_route evidence_ready selection_action single_allowed recommended
source_strength attack defense rating form injuries venue style
line_source line_origin betting_pick final_decision decision_confidence
probability_confidence confidence_raw confidence_pct forecast_raw
decision_rule decision_reason cover_codes protect_draw protect_away
version draw_probability applied advice important_note selected_model
selected_draw_probability joint_applied
remaining_mass total_lambda probability_basis schema buckets prob states win half_win
push half_loss loss side decimal_odds joint_audit market_values q_final
warning_level strength injured_count real_qualification probability_basis
paired_odds_adjustment asian_movement comparisons price company pair_matches
control_matches delta_pp before after maximum_migration competition
eligible_history_matches market_expected residual_effect date_half_effects requested_delta
applied_to_risk probability_adjustment history_scope quoted_handicap quoted_water
orientation direction_review_required upper_side upper_handicap upper_initial_handicap
upper_initial_euro upper_euro upper_initial_water upper_water upper_water_bucket
upper_euro_change upper_line_change upper_water_change movement_basis usable_movement
water_format_source signal message history_matches exact_price_matches
upper_settlements lower_settlements exact_price_upper_settlements full_win full_loss
weight_eligible qualification_reason
weighting_mode effective_migration_limit sample_mode shrinkage statistical_validation
direction_pair_matches direction_control_matches direction_delta_pp requested_deltas
requested_probability_adjustment phase
two_step_experience reference_company experience_market_probabilities effective_at
combined_delta_pp
totals_experience relative_draw home_probability_delta same_line_water same_line_missing
schema calibrated production_qualified score_order probability_kind target_marginals
projected_marginals maximum_marginal_error raw_grid_mass primary_direction primary_scores
cover_scores global_top3 goal_intensities totals_fit target_over_price_weight
projected_over_stake_weight display_policy
review_learning policy eligible_count cutoff_exclusive as_of_time input_digest
requested_draw_shift requested_over_weight_shift actual_draw_shift actual_over_weight_shift
draw_cap over_weight_cap draw_prior_strength totals_prior_strength
raw_over_price_weight adjusted_over_stake_weight raw_target_over_price_weight
market_price_weights probability_semantics ou_neutral stakes_neutral neutral_reason conviction commit
""".split())


def nested_public_value(value, *, depth=0, field=None):
    """限制类型/深度/大小；不拷贝任意审计、凭证、制品或日志对象。"""
    if depth > 12:
        return None
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        return value[:4000]
    if isinstance(value, (list, tuple)):
        return [nested_public_value(item, depth=depth + 1) for item in value[:200]]
    if isinstance(value, dict):
        dynamic = (r"\d+-\d+" if field in ("q_final", "score_distribution")
                   else r"\d+\+?" if field == "buckets" else None)
        return {key: nested_public_value(item, depth=depth + 1, field=key)
                for key, item in value.items() if key in NESTED_KEYS
                or (dynamic and isinstance(key, str) and re.fullmatch(dynamic, key)
                    and isinstance(item, (int, float)) and not isinstance(item, bool))}
    return None
