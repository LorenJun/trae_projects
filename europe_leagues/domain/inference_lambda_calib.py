"""旧 _LambdaCalibMixin 导入兼容；规则主体位于 domain.inference_rules.lambda_calib。"""

from domain.inference_rules import lambda_calib as rules


class _LambdaCalibMixin:
    _resolve_goal_baseline = staticmethod(rules._resolve_goal_baseline)
    _resolve_home_advantage = rules._resolve_home_advantage
    _neutralize_home_advantage_on_level_handicap = rules._neutralize_home_advantage_on_level_handicap
    _resolve_historical_ratings = rules._resolve_historical_ratings
    _apply_recent_form_lambda = rules._apply_recent_form_lambda
    _resolve_league_strategy_policy = rules._resolve_league_strategy_policy
    _resolve_effective_rho = staticmethod(rules._resolve_effective_rho)
    calibrate_lambdas_from_market = rules.calibrate_lambdas_from_market
    apply_league_ou_learning = rules.apply_league_ou_learning
