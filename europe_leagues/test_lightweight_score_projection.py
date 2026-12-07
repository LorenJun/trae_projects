from copy import deepcopy
import math
import unittest

from domain.lightweight_score_projection import project_lightweight_scores, score_protection
from domain.fourteen_issue_prediction import _score_summary, _ou_summary, _ou_detail
from feishu_prediction_layout import compact_score_text, compact_score_protection
from scripts.build_league_daily_html import _scores_row


class TestLightweightScoreProjection(unittest.TestCase):
    def test_totals_neutral_is_consistent_for_legacy_ties_and_no_commit(self):
        from domain.totals_settlement import totals_pick
        from send_fourteen_issue_card import _ou_text
        for ou in ({"available": True, "line": 3.25, "over": .5, "under": .5},
                   {"available": True, "line": 3.25, "over": .6, "under": .4,
                    "conviction": {"commit": False}}):
            result = {"over_under": ou}
            self.assertIsNone(totals_pick(ou))
            self.assertIn("中性", _ou_summary(result))
            self.assertEqual(_ou_detail(result)["direction"], "中性")
            self.assertIn("不下注", _ou_text(_ou_detail(result)))

    def test_review_weights_are_not_presented_as_market_weights_or_win_probability(self):
        from send_fourteen_issue_card import _ou_text
        result = {"over_under": {"available": True, "line": 3.25, "over": .48, "under": .52,
                                 "probability_semantics": "review_adjusted_stake_weight"}}
        self.assertIn("复盘候选权重", _ou_summary(result))
        self.assertIn("复盘候选权重", _ou_text(_ou_detail(result)))
        # An explicitly committed value direction must display its own weight,
        # even when the opposite market direction has the larger weight.
        result["over_under"].update(over=.6, under=.4, side="小球")
        self.assertEqual(_ou_detail(result)["direction"], "小球")
        self.assertEqual(_ou_detail(result)["confidence"], .4)
        self.assertIn("40.0%", _ou_summary(result))

    def project(self, p=(.3, .3, .4), line=2.5, weight=.5):
        return project_lightweight_scores(
            dict(zip(("home_win", "draw", "away_win"), p)),
            line, weight, league_code="championship")

    def independent_grid(self, projected):
        rates = projected["goal_intensities"]
        groups = [[], [], []]
        for h in range(30):
            for a in range(30):
                value = (math.exp(-rates["home"] - rates["away"])
                         * rates["home"] ** h / math.factorial(h)
                         * rates["away"] ** a / math.factorial(a))
                groups[0 if h > a else 1 if h == a else 2].append((h, a, value))
        grid = []
        for probability, cells in zip(projected["target_marginals"], groups):
            mass = math.fsum(c[2] for c in cells)
            grid.extend((h, a, v * probability / mass) for h, a, v in cells)
        return grid

    def test_full_mass_marginals_and_global_ranking(self):
        projected = self.project()
        grid = self.independent_grid(projected)
        self.assertAlmostEqual(math.fsum(v for _, _, v in grid), 1, places=12)
        for index, expected in enumerate((.3, .3, .4)):
            marginal = math.fsum(v for h, a, v in grid
                                if (0 if h > a else 1 if h == a else 2) == index)
            self.assertAlmostEqual(marginal, expected, places=12)
        top = sorted(((f"{h}-{a}", v) for h, a, v in grid),
                     key=lambda item: (-item[1], item[0]))[:3]
        for actual, expected in zip(projected["global_top3"], top):
            self.assertEqual(actual[0], expected[0])
            self.assertAlmostEqual(actual[1], expected[1], places=12)
        self.assertEqual(projected["global_top3"][0][0], "1-1")
        self.assertLess(sum(v for _, v in projected["global_top3"]), 1)
        self.assertFalse(projected["calibrated"])

    def test_asian_lines_use_winning_stakes_and_exclude_pushes(self):
        for line in (2, 2.25, 2.5, 2.75, 3):
            with self.subTest(line=line):
                projected = self.project(line=line, weight=.57)
                wins = losses = 0
                parts = (line - .25, line + .25) if int(line * 4) % 2 else (line,)
                for h, a, p in self.independent_grid(projected):
                    # Independent split-stake oracle; no production settlement call.
                    wins += p * sum(h + a > part for part in parts) / len(parts)
                    losses += p * sum(h + a < part for part in parts) / len(parts)
                self.assertAlmostEqual(wins / (wins + losses), .57, places=9)
                self.assertLessEqual(wins + losses, 1 + 1e-12)
                if line != 2.5:
                    self.assertLess(wins + losses, .999)

    def test_totals_and_strength_change_score_shape_without_forced_diversity(self):
        low, high = self.project(line=1.5), self.project(line=4.5)
        self.assertNotEqual(low["global_top3"], high["global_top3"])
        self.assertGreater(sum(high["goal_intensities"].values()),
                           sum(low["goal_intensities"].values()))
        self.assertEqual(low, self.project(line=1.5))
        home = self.project(p=(.75, .15, .1))
        away = self.project(p=(.1, .15, .75))
        self.assertEqual(home["global_top3"][0][0],
                         "-".join(reversed(away["global_top3"][0][0].split("-"))))

    def test_required_cover_is_separate_and_channels_share_scores(self):
        projected = self.project()
        protection = score_protection(projected, {"required_cover_codes": ["3", "1", "0"]})
        self.assertEqual(set(protection), {"主胜"})
        self.assertEqual(protection["主胜"], list(projected["cover_scores"]["主胜"][0]))
        result = {"top_scores": projected["global_top3"], "score_protection": protection,
                  "score_probability_semantics": projected["schema"]}
        original = deepcopy(result)
        self.assertEqual(_score_summary(result), compact_score_text(result) + "；"
                         + compact_score_protection(result))
        page = _scores_row(result)
        self.assertIn("防主胜", page)
        for score, _ in projected["global_top3"]:
            self.assertIn(score, page)
        self.assertEqual(result, original)

    def test_invalid_or_unfittable_market_does_not_generate_template(self):
        for line, weight in ((2.3, .5), (float("nan"), .5), (2.5, 0),
                             (2.5, float("inf")), (8, .999999)):
            with self.subTest(line=line, weight=weight), self.assertRaises(ValueError):
                self.project(line=line, weight=weight)
        with self.assertRaises(ValueError):
            self.project(p=(.4, .4, .4))

    def test_pace_mixture_preserves_independent_marginals_and_quarter_stakes(self):
        from domain.lightweight_score_projection import projected_score_probability
        p = {"home_win": .55, "draw": .25, "away_win": .20}
        for line in (2, 2.25, 2.5, 2.75, 3):
            projected = project_lightweight_scores(
                p, line, .57, league_code="la_liga", pace_mixture=.15)
            rates = projected["goal_intensities"]
            grid = []
            masses = [0.0] * 3
            for h in range(30):
                for a in range(30):
                    # Independent slow/normal/fast Poisson mixture oracle.
                    v = sum(w * math.exp(-(rates["home"] + rates["away"]) * scale) *
                            (rates["home"] * scale) ** h / math.factorial(h) *
                            (rates["away"] * scale) ** a / math.factorial(a)
                            for w, scale in ((.85, 1), (.075, .6), (.075, 1.4)))
                    index = 0 if h > a else 1 if h == a else 2
                    masses[index] += v
                    grid.append((h, a, index, v))
            cells = [(h, a, i, v * list(p.values())[i] / masses[i]) for h, a, i, v in grid]
            for index, target in enumerate(p.values()):
                self.assertAlmostEqual(sum(v for h, a, i, v in cells if i == index), target, places=11)
            parts = (line - .25, line + .25) if int(line * 4) % 2 else (line,)
            win = sum(v * sum(h + a > part for part in parts) / len(parts) for h, a, i, v in cells)
            loss = sum(v * sum(h + a < part for part in parts) / len(parts) for h, a, i, v in cells)
            self.assertAlmostEqual(win / (win + loss), .57, places=9)
            ranked = sorted(((f"{h}-{a}", v) for h, a, i, v in cells),
                            key=lambda x: (-x[1], x[0]))[:3]
            self.assertEqual([s for s, _ in ranked], [s for s, _ in projected["global_top3"]])
            for score, value in ranked:
                self.assertAlmostEqual(value, projected_score_probability(
                    projected, list(map(int, score.split("-")))), places=10)

    def test_far_tail_changes_without_replacing_global_top3_with_protection(self):
        from domain.lightweight_score_projection import projected_score_probability
        p = {"home_win": .55, "draw": .25, "away_win": .20}
        baseline = project_lightweight_scores(p, 2.5, .5, league_code="la_liga")
        mixed = project_lightweight_scores(p, 2.5, .5, league_code="la_liga", pace_mixture=.15)
        self.assertGreater(projected_score_probability(mixed, [0, 8]),
                           projected_score_probability(baseline, [0, 8]))
        self.assertEqual(len(mixed["global_top3"]), 3)
        self.assertFalse(mixed["calibrated"])
        self.assertFalse(mixed["production_qualified"])
        self.assertEqual(baseline, project_lightweight_scores(
            p, 2.5, .5, league_code="la_liga", pace_mixture=0))
        for value in (-.01, .151, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                project_lightweight_scores(p, 2.5, .5, league_code="la_liga", pace_mixture=value)
