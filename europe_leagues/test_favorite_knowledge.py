from copy import deepcopy
from datetime import datetime, timedelta
from tempfile import TemporaryDirectory
import unittest

from domain.favorite_anomaly import lightweight_observation, display_lines
from domain.favorite_knowledge import CASE_KIND, RULE_KIND, RULE, context, rag_documents
from domain.lightweight_score_projection import project_lightweight_scores
from domain.market_settlement import settle_market
from domain.prediction_evidence import BEIJING
from domain.selection_decision import seal, verified, sha, PREVIOUS_BOUND_FIELDS
from runtime.rag_store import _is_strictly_before_query, _rag_source_state
from storage.revisions import RevisionRepository


class FavoriteKnowledgeTest(unittest.TestCase):
    def result(self):
        p = {"home_win": .8, "draw": .12, "away_win": .08}
        projection = project_lightweight_scores(p, 2.5, .5, league_code="championship")
        return {"final_probabilities": p, "league_code": "championship", "match_date": "2099-11-21",
                "as_of_time": "2099-11-20T20:00:00+08:00", "score_projection_status": "complete",
                "score_projection": projection,
                "market_snapshot": {"captured_at": "2099-11-20T20:00:00+08:00",
                    "欧赔": {"final": {"home": 1.2, "draw": 6., "away": 12.}},
                    "大小球": {"final": {"line": 2.5, "over": 1.9, "under": 1.9}},
                    "亚值": {"final": {"handicap_value": -1.25, "home_water": 1.9, "away_water": 1.9},
                        "companies": [{"company": "Bet365", "final": {"line": -1.25,
                            "home_water": 1.9, "away_water": 1.9, "format": "decimal"}}]}}}

    def test_market_only_probabilities_match_independent_settlement(self):
        from test_lightweight_score_projection import TestLightweightScoreProjection
        result = self.result()
        original = deepcopy(result)
        with TemporaryDirectory() as root:
            observation = lightweight_observation(root, result)
        self.assertTrue(observation["available"])
        expected = dict.fromkeys(observation["primary_quote"]["states"], 0.)
        oracle = TestLightweightScoreProjection().independent_grid(result["score_projection"])
        win_lose = 0.
        for h, a, probability in oracle:
            settlement = settle_market(h, a, market="AH", side="home", line=-1.25, decimal_odds=1.9)
            expected[settlement["label"]] += probability
            if h > a and settlement["units"] < 0:
                win_lose += probability
        for key, value in expected.items():
            self.assertAlmostEqual(observation["primary_quote"]["states"][key], value, places=10)
        self.assertAlmostEqual(observation["primary_quote"]["win_but_lose_handicap_probability"], win_lose)
        self.assertFalse(observation["club_form"]["available"])
        self.assertFalse(observation["form_price_conflict"])
        self.assertEqual(result, original)

    def test_missing_market_or_grid_cannot_produce_diagnostic(self):
        with TemporaryDirectory() as root:
            result = self.result()
            result["market_snapshot"].pop("大小球")
            self.assertEqual(lightweight_observation(root, result)["reason"], "three_markets_required")
            result = self.result()
            result["score_projection_status"] = "unavailable"
            self.assertFalse(lightweight_observation(root, result)["available"])
            result = self.result()
            result["score_projection"]["goal_intensities"]["home"] += .1
            with self.assertRaisesRegex(ValueError, "grid_binding"):
                lightweight_observation(root, result)

    def test_knowledge_time_league_and_cache_semantics(self):
        with TemporaryDirectory() as root:
            repo = RevisionRepository(root)
            before = _rag_source_state(root)
            repo.append(RULE_KIND, "rule", RULE)
            day = datetime.now(BEIJING).date()
            body = {**RULE, "league_code": "championship", "match_date": str(day-timedelta(days=2)),
                    "match_id": "m1", "match": "主队—客队", "actual_score": "1-0",
                    "wdl_prediction_missed": False, "actual_handicap": None}
            repo.append(CASE_KIND, "m1", body)
            changed = _rag_source_state(root)
            self.assertNotEqual(before["favorite_anomaly_knowledge"], changed["favorite_anomaly_knowledge"])
            self.assertEqual(changed, _rag_source_state(root))
            clock = (datetime.now(BEIJING)+timedelta(days=3)).isoformat()
            same_day = context(root, league="championship", as_of=clock, match_date=str(day))
            tomorrow = context(root, league="championship", as_of=clock, match_date=str(day+timedelta(days=1)))
            other = context(root, league="serie_a", as_of=clock, match_date=str(day+timedelta(days=1)))
            self.assertEqual(len(same_day["case_references"]), 0)
            self.assertEqual(len(tomorrow["case_references"]), 1)
            self.assertEqual(len(other["case_references"]), 0)
            docs = rag_documents(root)
            self.assertEqual(docs[0]["case_type"], "favorite_observation")
            self.assertFalse(docs[0]["training_eligible"])
            self.assertFalse(_is_strictly_before_query(docs[0], {"match_date": str(day)}))
            self.assertTrue(_is_strictly_before_query(docs[0], {"match_date": str(day+timedelta(days=1))}))
            self.assertFalse(_is_strictly_before_query(docs[0], {"match_date": ""}))

    def test_new_seal_rejects_diagnostic_tampering_and_reads_old_v3(self):
        result = {"selection_policy": {"available": True, "selection_codes": ["3"],
                                      "required_cover_codes": ["3"]},
                  "favorite_data_anomaly": {"available": False, "reason": "missing"}}
        seal(result)
        self.assertEqual(verified(result)["schema"], "selection_decision_v4")
        result["favorite_data_anomaly"]["reason"] = "forged"
        with self.assertRaisesRegex(ValueError, "integrity"):
            verified(result)
        result.pop("favorite_data_anomaly")
        seal(result)
        body = {k: v for k, v in result["selection_decision"].items() if k != "sha256"}
        body.update(schema="selection_decision_v3",
                    input_sha256=sha({k: result.get(k) for k in PREVIOUS_BOUND_FIELDS}))
        result["selection_decision"] = {**body, "sha256": sha(body)}
        self.assertEqual(verified(result)["schema"], "selection_decision_v3")
        result["favorite_data_anomaly"] = {"available": True}
        with self.assertRaisesRegex(ValueError, "integrity"):
            verified(result)

    def test_shared_lines_keep_handicap_and_wdl_distinct(self):
        with TemporaryDirectory() as root:
            result = self.result()
            result["favorite_data_anomaly"] = lightweight_observation(root, result)
        lines = display_lines(result)
        self.assertIn("赢球仍输盘", "\n".join(lines))
        self.assertIn("未知", "\n".join(lines))
        self.assertIn("爆冷知识库", "\n".join(lines))
        self.assertEqual(display_lines({}), [])


if __name__ == "__main__":
    unittest.main()
