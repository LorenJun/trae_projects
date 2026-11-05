import unittest
from copy import deepcopy

from result_manager_accuracy import _RMAccuracyMixin
from scripts.build_recent_five_leagues_review import _compute_ou_hit
from domain.review_learning import PredictionReviewLearningService
from domain.totals_settlement import totals_pick, settle_totals


class _AccuracyHarness(_RMAccuracyMixin):
    def __init__(self, samples):
        self.samples = samples

    def _build_unified_prediction_samples(self, days=30):
        return self.samples

    @staticmethod
    def _parse_completed_score(value):
        try:
            home, away = value.split('-')
            return int(home), int(away)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _normalize_predicted_ou_value(value):
        return value if isinstance(value, dict) and value.get('side') in {'大', '小'} else None

    def calculate_over_under_report(self, days=30, league=None):
        return {'overall': {'sample_count': 1, 'hit_count': 1, 'hit_rate': 100.0, 'push_count': 0}}


class AccuracyMetricsTest(unittest.TestCase):
    def test_no_ou_picks_do_not_penalize_model_weights_as_zero_accuracy(self):
        profiles = [
            _AccuracyHarness._build_league_accuracy_profile(
                total_predictions=30, win_accuracy=55, score_accuracy=25,
                ou_accuracy=rate, total_ou_predictions=0,
            ) for rate in (0, 100)
        ]
        self.assertEqual(profiles[0], profiles[1])
        self.assertEqual(profiles[0]["league_weight_factor"], 1.0)
        self.assertEqual(profiles[0]["confidence_adjustment"], 0.0)

    def test_totals_split_settlement_matches_price_profit(self):
        cases = [
            (2, 2.0, "小", "push", 0),
            (2, 2.25, "大", "half_loss", -.5),
            (2, 2.25, "小", "half_win", .5),
            (3, 2.75, "大", "half_win", .5),
            (3, 2.75, "小", "half_loss", -.5),
            (4, 3.0, "大", "win", 1),
            (1, 2.5, "大", "loss", -1),
        ]
        for goals, line, side, label, units in cases:
            with self.subTest(goals=goals, line=line, side=side):
                self.assertEqual(settle_totals(goals, line, side), {"units": units, "label": label})
                price_side = "over" if side == "大" else "under"
                self.assertEqual(_AccuracyHarness._totals_flat_profit(goals, line, price_side, 2), units)
                case = {"actual_score": f"{goals}-0", "ou_line": line,
                        "predicted_ou_direction": side + "球"}
                self.assertEqual(_compute_ou_hit(case), None if units == 0 else units > 0)

    def test_totals_pick_preserves_neutral_and_rejects_invalid_probabilities(self):
        ou = {"over": .6, "under": .4, "line": 2.75}
        self.assertEqual(totals_pick(ou), {"side": "大", "line": 2.75})
        for extra in ({"ou_neutral": True}, {"stakes_neutral": True},
                      {"conviction": {"commit": False}}, {"available": False},
                      {"over": .5, "under": .5}, {"under": None},
                      {"over": float("nan")}, {"line": 2.6}):
            with self.subTest(extra=extra):
                self.assertIsNone(totals_pick({**ou, **extra}))

    def test_totals_report_uses_frozen_prediction_and_audits_half_results(self):
        version = {
            "evidence_schema": 1, "generated_at": "2026-10-17T18:00",
            "recorded_at": "2026-10-17T18:01", "kickoff_at": "2026-10-17T20:00",
            "market_quality_gate": {"passed": True},
            "over_under": {"over": .7, "under": .3, "line": 2.75},
        }
        samples = {}
        for name, score, line, neutral in (
            ("half_win", "2-1", 2.75, False), ("half_loss", "1-1", 2.25, False),
            ("push", "1-1", 2.0, False), ("neutral", "0-0", 2.5, True),
        ):
            frozen = deepcopy(version)
            frozen["over_under"].update(line=line, ou_neutral=neutral)
            samples[name] = {
                "match_id": name, "league": "serie_a", "match_date": "2026-10-17",
                "actual_score": score, "prematch_prediction": frozen,
                "predicted_ou": {"side": "小", "line": .5},
                "over_under": {"over": .1, "under": .9, "line": .5},
            }
        before = deepcopy(samples)
        report = _RMAccuracyMixin.calculate_over_under_report(_AccuracyHarness(samples))
        self.assertEqual(report["overall"]["sample_count"], 2)
        self.assertEqual(report["overall"]["hit_count"], 1)
        self.assertEqual(report["overall"]["hit_rate"], 50)
        self.assertEqual(report["overall"]["push_count"], 1)
        self.assertEqual(report["overall"]["half_win_count"], 1)
        self.assertEqual(report["overall"]["half_loss_count"], 1)
        self.assertEqual(report["by_line_source"]["frozen_prematch"]["sample_count"], 2)
        self.assertEqual(report["skipped_reasons"], {"neutral_or_missing_frozen_ou": 1})
        self.assertEqual(samples, before)

    def test_score_prediction_does_not_create_missing_ou_pick(self):
        harness = _AccuracyHarness({})
        pick, reason = harness._derive_predicted_ou_for_accuracy(
            {"top_scores": [["3-0", .2]], "over_under": {"line": 2.5}}
        )
        self.assertIsNone(pick)
        self.assertEqual(reason, "neutral_or_invalid_ou")

    def test_learning_skips_observation_and_push_and_only_compensates_missed_side(self):
        service = PredictionReviewLearningService()
        rows = [
            {"predicted_ou": {"side": "大", "line": 2.75}, "actual_score": "2-1"},
            {"predicted_ou": {"side": "大", "line": 2.25}, "actual_score": "1-1"},
            {"predicted_ou": {"side": "小", "line": 2.0}, "actual_score": "1-1"},
            {"predicted_ou": {"side": "大", "line": 2.5}, "actual_score": "0-0",
             "ou_probs": {"line": 2.5, "over": .7, "under": .3, "ou_neutral": True}},
            {"predicted_ou": {"side": "小", "line": 2.5}, "actual_score": "4-0",
             "ou_evidence_verified": False},
        ]
        result = service._build_learning_context_bundle(rows)
        review, bias = result["over_under_review"], result["over_under_bias"]
        self.assertEqual(review["sample_count"], 2)
        self.assertEqual(review["hit_count"], 1)
        self.assertEqual(review["miss_count"], 1)
        self.assertEqual(review["push_count"], 1)
        self.assertEqual(review["abstained_count"], 2)
        self.assertEqual(review["settlements"], {"half_win": 1, "half_loss": 1, "push": 1})
        self.assertEqual(bias["recommended_over_shift"], 0)
        self.assertGreater(bias["recommended_under_shift"], 0)

    def test_walk_forward_ou_excludes_neutral_predictions_from_actionable_side(self):
        neutral = {
            'available': True,
            'line': 2.5,
            'over': 0.62,
            'under': 0.38,
            'ou_neutral': True,
            'conviction': {'commit': False},
        }

        self.assertIsNone(totals_pick(neutral))
        self.assertEqual(totals_pick({**neutral, 'ou_neutral': False,
                                     'conviction': {'commit': True}})['side'], '大')

    def test_walk_forward_ou_keeps_committed_predictions_actionable(self):
        committed = {
            'available': True,
            'line': 2.5,
            'over': 0.41,
            'under': 0.59,
            'conviction': {'commit': True},
        }

        self.assertEqual(totals_pick(committed)['side'], '小')

    def test_probability_metrics_brier_logloss_and_ece(self):
        metrics = _AccuracyHarness._probability_metrics([
            {'probabilities': {'home': 0.7, 'draw': 0.2, 'away': 0.1}, 'actual': 'home'},
            {'probabilities': {'home': 0.2, 'draw': 0.3, 'away': 0.5}, 'actual': 'draw'},
        ])
        self.assertEqual(metrics['sample_count'], 2)
        self.assertAlmostEqual(metrics['brier_score'], 0.46, places=6)
        self.assertAlmostEqual(metrics['log_loss'], 0.780324, places=6)
        self.assertAlmostEqual(metrics['ece'], 0.4, places=6)
        self.assertEqual(sum(item['count'] for item in metrics['reliability_bins']), 2)

    def test_quarter_line_settlement_supports_half_win_and_half_loss(self):
        self.assertAlmostEqual(_AccuracyHarness._asian_flat_profit(1, -0.75, 'home', 0.90), 0.45)
        self.assertAlmostEqual(_AccuracyHarness._asian_flat_profit(0, 0.25, 'away', 0.92), -0.5)
        self.assertAlmostEqual(_AccuracyHarness._totals_flat_profit(3, 2.75, 'over', 0.88), 0.44)
        self.assertAlmostEqual(_AccuracyHarness._totals_flat_profit(2, 2.25, 'over', 0.88), -0.5)

    def test_accuracy_reports_coverage_calibration_and_real_price_roi(self):
        complete_market = {
            '欧赔': {'final': {'home': 2.0, 'draw': 3.2, 'away': 4.0}},
            '亚值': {'final': {'handicap_value': -0.75, 'home_water': 0.9, 'away_water': 0.95}},
            '大小球': {'final': {'line': 2.75, 'over': 0.88, 'under': 0.98}},
        }
        samples = {
            'covered': {
                'league': 'la_liga',
                'actual_score': '1-0',
                'actual_winner': 'home',
                'predicted_winner': 'home',
                'predicted_scores': ['1-0'],
                'predicted_ou': {'side': '小', 'line': 2.75},
                'final_probabilities': {'home_win': 0.6, 'draw': 0.25, 'away_win': 0.15},
                'market_snapshot': complete_market,
                'closing_prices': _AccuracyHarness._extract_closing_prices(complete_market),
                'market_quality_gate': {'passed': True},
            },
            'abstained': {
                'league': 'la_liga',
                'actual_score': '0-0',
                'actual_winner': 'draw',
                'predicted_winner': '',
                'market_snapshot': complete_market,
                'market_quality_gate': {'passed': True},
            },
        }
        stats = _AccuracyHarness(samples).calculate_accuracy(league='la_liga')
        self.assertEqual(stats['probability_metrics']['sample_count'], 1)
        self.assertEqual(stats['coverage']['eligible_completed_count'], 2)
        self.assertEqual(stats['coverage']['covered_count'], 1)
        self.assertEqual(stats['coverage']['abstention_rate'], 50.0)
        self.assertEqual(stats['roi']['one_x_two']['roi'], 100.0)
        self.assertEqual(stats['roi']['asian_handicap']['roi'], 45.0)
        self.assertEqual(stats['roi']['over_under']['roi'], 98.0)

    def test_missing_settlement_prices_do_not_create_synthetic_roi(self):
        samples = {
            'sample': {
                'league': 'la_liga',
                'actual_score': '2-1',
                'actual_winner': 'home',
                'predicted_winner': 'home',
                'predicted_scores': ['2-1'],
                'predicted_ou': {'side': '大', 'line': 2.5},
                'final_probabilities': {'home_win': 0.5, 'draw': 0.3, 'away_win': 0.2},
                'market_snapshot': {},
                'closing_prices': {'euro': {}, 'asian': {'line': -0.5}, 'totals': {'line': 2.5}},
                'market_quality_gate': {'passed': False},
            },
        }
        stats = _AccuracyHarness(samples).calculate_accuracy(league='la_liga')
        self.assertEqual(stats['roi']['one_x_two']['bet_count'], 0)
        self.assertEqual(stats['roi']['asian_handicap']['bet_count'], 0)
        self.assertEqual(stats['roi']['over_under']['bet_count'], 0)
        self.assertEqual(stats['coverage']['eligible_completed_count'], 0)

    def test_score_bucket_accuracy_is_independent_from_exact_score_accuracy(self):
        samples = {
            'bucket_hit': {
                'league': 'champions_league',
                'actual_score': '3-0',
                'actual_winner': 'home',
                'predicted_winner': 'home',
                'predicted_scores': ['2-1'],
                'score_bucket': {
                    'available': True,
                    'prediction': '2-3',
                    'scheme': 'ucl_total_goals_v1',
                },
                'market_snapshot': {},
                'market_quality_gate': {'passed': False},
            },
            'bucket_miss': {
                'league': 'champions_league',
                'actual_score': '4-1',
                'actual_winner': 'home',
                'predicted_winner': 'home',
                'predicted_scores': ['2-1'],
                'score_bucket': {
                    'available': True,
                    'prediction': '2-3',
                    'scheme': 'ucl_total_goals_v1',
                },
                'market_snapshot': {},
                'market_quality_gate': {'passed': False},
            },
        }

        stats = _AccuracyHarness(samples).calculate_accuracy(league='champions_league')

        self.assertEqual(stats['total_score_predictions'], 2)
        self.assertEqual(stats['score_accuracy'], 0.0)
        self.assertEqual(stats['total_score_bucket_predictions'], 2)
        self.assertEqual(stats['correct_score_bucket_predictions'], 1)
        self.assertEqual(stats['score_bucket_accuracy'], 50.0)

    def test_betting_decision_stats_group_shadow_roi_and_drawdown(self):
        market = {
            '欧赔': {'final': {'home': 2.0, 'draw': 3.2, 'away': 4.0}},
            '亚值': {'final': {'handicap_value': -0.5, 'home_water': 0.9, 'away_water': 0.95}},
            '大小球': {'final': {'line': 2.5, 'over': 0.88, 'under': 0.98}},
        }
        samples = {
            'one': {
                'match_id': 'one',
                'match_date': '2026-01-01',
                'league': 'la_liga',
                'actual_score': '1-0',
                'actual_winner': 'home',
                'predicted_winner': 'home',
                'final_probabilities': {'home_win': 0.6, 'draw': 0.25, 'away_win': 0.15},
                'market_snapshot': market,
                'closing_prices': _AccuracyHarness._extract_closing_prices(market),
                'market_quality_gate': {'passed': True},
                'selection_policy': {'action': 'single_allowed'},
                'betting_decision': {
                    'action': 'shadow',
                    'recommended_market': '1x2',
                    'selection_action': 'single_allowed',
                    'evaluation_mode': 'shadow_replay',
                },
            },
            'two': {
                'match_id': 'two',
                'match_date': '2026-01-02',
                'league': 'la_liga',
                'actual_score': '0-1',
                'actual_winner': 'away',
                'predicted_winner': 'home',
                'final_probabilities': {'home_win': 0.6, 'draw': 0.25, 'away_win': 0.15},
                'market_snapshot': market,
                'closing_prices': _AccuracyHarness._extract_closing_prices(market),
                'market_quality_gate': {'passed': True},
                'selection_policy': {'action': 'single_allowed'},
                'betting_decision': {
                    'action': 'shadow',
                    'recommended_market': '1x2',
                    'selection_action': 'single_allowed',
                    'evaluation_mode': 'shadow_replay',
                },
            },
        }
        stats = _AccuracyHarness(samples).calculate_accuracy(league='la_liga')
        shadow = stats['betting_decision_stats']['by_action']['shadow']
        self.assertEqual(shadow['settled_count'], 2)
        self.assertEqual(shadow['roi'], 0.0)
        self.assertEqual(shadow['max_drawdown'], 1.0)
        self.assertEqual(stats['betting_decision_stats']['shadow_replay_count'], 2)


if __name__ == '__main__':
    unittest.main()
