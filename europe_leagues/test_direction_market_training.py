"""三盘先验、同比分数学、时间边界与不可执行制品的隔离验证。"""
from copy import deepcopy
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from domain import direction_market_training as training
from domain.candidate_execution import calculate_candidate, validate_documents
from domain.training_candidates import TrainingCandidateRegistry


class DirectionMarketTrainingTest(unittest.TestCase):
    def setUp(self):
        self.market = {"欧赔": {"final": {"home": 2.1, "draw": 3.2, "away": 3.6}},
                       "亚值": {"final": {"handicap": "平/半", "home_water": .9, "away_water": .95}},
                       "大小球": {"final": {"line": 2.5, "over": .9, "under": .95}}}
        self.rows = [{"id": "fotmob:"+str(i), "league": "premier_league", "season": "2026",
                      "date": "2026-09-01", "label": i % 3,
                      "market_prior": [.45, .3, .25],
                      "direction_features": [i/20]*len(training.FEATURES)} for i in range(20)]

    def test_score_features_symmetric_and_diagonal_mass(self):
        values = training.score_features(math.log(2), 3.)
        self.assertEqual(values, training.score_features(-math.log(2), 3.))
        self.assertAlmostEqual(values[0], math.exp(-3))
        self.assertAlmostEqual(values[1], math.exp(-3)*2)
        self.assertAlmostEqual(values[2], math.exp(-3))
        self.assertAlmostEqual(sum(values[:4]), values[4])
        self.assertLess(values[4], training.score_features(0, 3.)[4])

    def test_market_features_requires_each_real_market(self):
        observed = training.market_features(self.market)
        self.assertAlmostEqual(sum(observed["market_prior"]), 1)
        self.assertEqual(observed["market_features"][5], -.25)
        for key in self.market:
            missing = deepcopy(self.market)
            missing.pop(key)
            with self.assertRaisesRegex(ValueError, "three_markets"):
                training.market_features(missing)

    def test_deep_line_text_fallback_and_water_format_equivalence(self):
        self.market["亚值"]["final"]["handicap"] = "两球半/三球"
        self.assertEqual(training.market_features(self.market)["market_features"][5], -2.75)
        decimal = deepcopy(self.market)
        for key, fields in (("亚值", ("home_water", "away_water")), ("大小球", ("over", "under"))):
            decimal[key]["final"]["format"] = "decimal"
            for field in fields:
                decimal[key]["final"][field] += 1
        self.assertEqual(training.market_features(self.market)["market_features"],
                         training.market_features(decimal)["market_features"])

    def test_fit_blocks_same_day_other_league_and_missing_prior(self):
        for key, value in (("date", "2026-09-02"), ("league", "la_liga"),
                           ("market_prior", None)):
            rows = deepcopy(self.rows)
            rows[0][key] = value
            with self.assertRaises(ValueError):
                training.fit(rows, league="premier_league", cutoff="2026-09-02")

    def test_zero_residual_exact_prior_and_independent_executor(self):
        model = training.fit(self.rows, league="premier_league", cutoff="2026-09-02")
        docs = training.documents(model, input_schema=training.INPUT_SCHEMA)
        validate_documents(docs, input_schema=training.INPUT_SCHEMA)
        values, prior = self.rows[0]["direction_features"], [.55, .27, .18]
        feature = {"passed": True, "features": {n: {"value": v} for n, v in zip(training.FEATURES, values)}}
        result = calculate_candidate(docs, prior, feature)["candidate"]
        self.assertEqual(result, training.probabilities(model, values, prior))
        model["coefficients"] = [[0.]*(len(training.FEATURES)+1) for _ in range(3)]
        self.assertTrue(all(abs(a-b) < 1e-12 for a, b in zip(
            training.probabilities(model, values, prior), prior)))
        with self.assertRaises(ValueError):
            training.probabilities(model, values, None)

    def test_vector_ignores_target_score_and_same_day_history(self):
        past = [{"id": str(i), "league": "premier_league", "season": "2026",
                 "date": "2026-08-0"+str(i+1), "home_id": "1", "away_id": "2",
                 "goals": [1, 1], "xg": [1.5, 1.]} for i in range(3)]
        target = {"league": "premier_league", "season": "2026", "date": "2026-09-02",
                  "home_id": "1", "away_id": "2", "goals": [9, 0]}
        expected = training.vector(target, past, self.market)
        target["goals"] = [0, 9]
        past.append({**past[0], "id": "future", "date": target["date"], "xg": [100., 0.]})
        self.assertEqual(training.vector(target, past, self.market), expected)
        self.assertEqual(len(expected["direction_features"]), len(training.FEATURES))

    def test_registry_never_executes_embedded_producer(self):
        model = training.fit(self.rows, league="premier_league", cutoff="2026-09-02")
        artifact = {"status": "TRAINED_CANDIDATE", "league": "premier_league", "model": model,
                    "evidence_mode": "POSTHOC_EXPLORATION", "production_activation_authorized": False,
                    "native_feature_qualified": False}
        with TemporaryDirectory() as root:
            registry = TrainingCandidateRegistry(root)
            source = ("FEATURES = "+repr(training.FEATURES)+"\nraise RuntimeError('must not execute')").encode()
            linked = registry.register_research(league="premier_league", producer=training.PRODUCER,
                artifacts={"trained.json": json.dumps(artifact).encode()},
                inputs={"producer.py": source}, metadata={})
            result = registry.candidate_documents(linked, artifact_name="trained.json",
                                                  input_schema=training.INPUT_SCHEMA)
            self.assertFalse(result["deployment_authorized"])
            self.assertEqual(result["documents"], training.documents(model, input_schema=training.INPUT_SCHEMA))
