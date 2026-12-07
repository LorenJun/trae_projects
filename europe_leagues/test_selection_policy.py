import json
import math
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from domain.fourteen_issue_prediction import analyze_issue
from domain.lightweight_prediction import build_lightweight_prediction_result
from domain.selection_policy import build_selection_policy, required_protection
from runtime.result_sync import register_prediction_result_sync
from runtime.result_sync import sync_due_prediction_results


def _complete_market():
    return {
        "欧赔": {
            "initial": {"home": 2.60, "draw": 3.60, "away": 2.30},
            "final": {"home": 2.10, "draw": 3.70, "away": 2.90},
        },
        "亚值": {
            "initial": {"handicap_value": 0.0, "home_water": 1.90, "away_water": 1.90},
            "final": {"handicap_value": -0.25, "home_water": 1.88, "away_water": 1.93},
        },
        "大小球": {
            "initial": {"line": 3.25, "over": 1.98, "under": 1.81},
            "final": {"line": 3.25, "over": 1.93, "under": 1.84},
        },
        "凯利": {"final": {"home": 0.81, "draw": 0.94, "away": 0.96}},
    }


class SelectionPolicyTest(unittest.TestCase):
    def _draw_candidate(self, league, draw):
        return {
            "league_code": league, "production_qualified": False,
            "final_probabilities": {"home_win": .65, "draw": draw, "away_win": .35-draw},
            "selection_context": {
                "semantics": {"schema": "candidate_selection_context_v1"},
                "totals": {"line": 3.25, "over": .60, "under": .40},
            },
        }

    def test_candidate_league_draw_limits_and_normalized_probabilities(self):
        for league, limit in (("premier_league", .22), ("ligue_1", .20)):
            for delta, protected in ((-1e-6, False), (0., True), (1e-6, True)):
                with self.subTest(league=league, delta=delta):
                    result = self._draw_candidate(league, limit+delta)
                    original = dict(result["final_probabilities"])
                    policy = build_selection_policy(result)
                    self.assertEqual("1" in policy["selection_codes"], protected)
                    self.assertEqual(policy["tail_audit"]["league_draw_protection"], protected)
                    self.assertEqual(result["final_probabilities"], original)
                    self._assert_consistent(policy)

    def test_candidate_market_draw_protects_when_model_underestimates(self):
        result = self._draw_candidate("premier_league", .18)
        result["market_snapshot"] = {"欧赔": {"final": {
            "home": 1/.65, "draw": 1/.23, "away": 1/.12}}}
        policy = build_selection_policy(result)
        self.assertIn("1", policy["required_cover_codes"])
        self.assertFalse(policy["single_allowed"])

    def test_high_totals_cannot_replace_candidate_draw_runner_up(self):
        result = self._draw_candidate("premier_league", .21)
        result["final_probabilities"] = {"home_win": .58, "draw": .21, "away_win": .21}
        policy = build_selection_policy(result)
        self.assertEqual(policy["scenario"], "probability_rank")
        self.assertEqual(policy["secondary"], "平局")
        self.assertEqual(policy["selection_codes"], ["3", "1"])

    def test_draw_policy_is_candidate_and_league_scoped(self):
        for override in (
            {"production_qualified": True},
            {"production_qualified": None},
            {"selection_context": {}},
            {"league_code": "la_liga"},
        ):
            result = {**self._draw_candidate("ligue_1", .21), **override}
            policy = build_selection_policy(result)
            self.assertIsNone(policy["tail_audit"].get("league_draw_cover_policy"))
            self.assertEqual(policy["selection_codes"], ["3"])

    def test_blocked_candidate_cannot_publish_draw_covers(self):
        result = self._draw_candidate("ligue_1", .25)
        result["prediction_blocked"] = True
        policy = build_selection_policy(result)
        self.assertFalse(policy["available"])
        self.assertEqual(policy["selection_codes"], [])

    def _result(self, probabilities=(0.60, 0.25, 0.15)):
        return {
            "league_name": "英超",
            "final_probabilities": dict(zip(("home_win", "draw", "away_win"), probabilities)),
            "upset_potential": {"index": 10},
        }

    def _assert_consistent(self, policy):
        self.assertEqual(policy["required_cover_codes"], policy["selection_codes"])
        self.assertEqual(policy["minimum_selection_count"], len(policy["selection_codes"]))
        self.assertEqual(policy["forbid_single"], not policy["single_allowed"])
        self.assertEqual(len(policy["selections"]), len(set(policy["selections"])))
        self.assertEqual(
            policy["selection_codes"],
            [{"主胜": "3", "平局": "1", "客胜": "0"}[label] for label in policy["selections"]],
        )
        if policy["single_allowed"]:
            self.assertEqual(policy["action"], "single_allowed")
            self.assertEqual(len(policy["selections"]), 1)

    def test_single_tail_gate_at_60_percent_without_market_risk(self):
        for top, action, codes in (
            (0.599999, "double_required", ["3", "1"]),
            (0.60, "single_allowed", ["3"]),
            (0.600001, "single_allowed", ["3"]),
        ):
            with self.subTest(top=top):
                policy = build_selection_policy(self._result((top, 0.25, 0.75 - top)))
                self.assertLess(policy["risk_index"], 45)
                self.assertEqual(policy["action"], action)
                self.assertEqual(policy["selection_codes"], codes)
                self.assertEqual(policy["single_allowed"], top >= 0.60)
                self._assert_consistent(policy)

    def test_no_direction_boundary_at_38_percent(self):
        for top, action, count in (
            (0.379999, "avoid", 3),
            (0.38, "triple_required", 3),
            (0.380001, "triple_required", 3),
        ):
            with self.subTest(top=top):
                policy = build_selection_policy(self._result((top, 0.33, 0.67 - top)))
                self.assertEqual(policy["action"], action)
                self.assertEqual(policy["minimum_selection_count"], count)
                self.assertFalse(policy["single_allowed"])
                self._assert_consistent(policy)

    def test_source_risk_gate_boundaries(self):
        for risk, action in (
            (44, "single_allowed"),
            (45, "double_required"),
            (69, "double_required"),
            (70, "exclude_or_cover"),
        ):
            with self.subTest(risk=risk):
                result = self._result()
                result["upset_potential"]["index"] = risk
                policy = build_selection_policy(result)
                self.assertEqual(policy["risk_index"], risk)
                self.assertEqual(policy["action"], action)
                self._assert_consistent(policy)

    def test_shallow_draw_protection_survives_low_risk_and_away_second(self):
        for line in (-0.25, 0.0, 0.25):
            with self.subTest(line=line):
                result = self._result((0.60, 0.15, 0.25))
                result["market_snapshot"] = _complete_market()
                result["market_snapshot"]["亚值"]["final"]["handicap_value"] = line
                policy = build_selection_policy(result)
                self.assertLess(policy["risk_index"], 45)
                self.assertEqual(policy["scenario"], "draw_protection")
                self.assertEqual(policy["secondary"], "平局")
                self.assertEqual(policy["selection_codes"], ["3", "1"])
                self.assertEqual(policy["action"], "double_required")
                self.assertFalse(policy["single_allowed"])
                self._assert_consistent(policy)

    def test_half_goal_line_does_not_trigger_shallow_draw_protection(self):
        result = self._result((0.60, 0.15, 0.25))
        result["market_snapshot"] = _complete_market()
        result["market_snapshot"]["亚值"]["final"]["handicap_value"] = -0.5
        policy = build_selection_policy(result)
        self.assertFalse(policy["favorite_overheat"])
        self.assertEqual(policy["scenario"], "probability_rank")
        self.assertEqual(policy["selection_codes"], ["3"])
        self._assert_consistent(policy)

    def test_required_protection_similarity_hedge_aliases_and_nested_source(self):
        for key in ("root", "upset"):
            for outcome, label in (
                ("home", "主胜"), ("draw", "平局"), ("away", "客胜"), ("客胜", "客胜")
            ):
                with self.subTest(source=key, outcome=outcome):
                    result = self._result()
                    similarity = {
                        "available": True,
                        "recommended_action": "hedge",
                        "dominant_outcome": outcome,
                    }
                    container = result if key == "root" else result["upset_potential"]
                    container["euro_upset_similarity"] = similarity
                    expected = list(dict.fromkeys(["主胜", label]))
                    self.assertEqual(required_protection(result, "主胜", "平局"), expected)
                    policy = build_selection_policy(result)
                    self.assertEqual(policy["selections"], expected)
                    self.assertEqual(policy["single_allowed"], len(expected) == 1)
                    self._assert_consistent(policy)

    def test_required_protection_ignores_inactive_similarity_and_trap(self):
        for similarity in (
            {"available": False, "recommended_action": "hedge", "dominant_outcome": "away"},
            {"available": True, "recommended_action": "observe", "dominant_outcome": "away"},
            {"available": True, "recommended_action": "hedge", "dominant_outcome": "unknown"},
        ):
            with self.subTest(similarity=similarity):
                result = self._result()
                result["euro_upset_similarity"] = similarity
                result["upset_potential"]["laliga_home_pump_away_over_trap"] = {"detected": False}
                result["dealer_operation_pattern"] = {"verdict": "normal"}
                self.assertEqual(required_protection(result, "主胜", "平局"), ["主胜"])
                self.assertTrue(build_selection_policy(result)["single_allowed"])

    def test_required_protection_laliga_trap_keeps_draw_and_away(self):
        for primary in ("主胜", "平局", "客胜"):
            with self.subTest(primary=primary):
                result = self._result()
                result["league_name"] = "西甲"
                result["upset_potential"]["laliga_home_pump_away_over_trap"] = {"detected": True}
                self.assertEqual(
                    required_protection(result, primary, "平局"),
                    list(dict.fromkeys([primary, "平局", "客胜", "主胜"])),
                )
        policy = build_selection_policy(result)
        self.assertEqual(policy["selection_codes"], ["3", "1", "0"])
        self.assertEqual(policy["minimum_selection_count"], 3)
        self.assertFalse(policy["single_allowed"])
        self._assert_consistent(policy)

    def test_required_protection_deceptive_keeps_secondary_from_both_sources(self):
        for source in ("root", "realtime"):
            with self.subTest(source=source):
                result = self._result((0.60, 0.15, 0.25))
                operation = {"verdict": "deceptive"}
                if source == "root":
                    result["dealer_operation_pattern"] = operation
                else:
                    result["realtime"] = {"context_applied": {"market_operation_pattern": operation}}
                self.assertEqual(required_protection(result, "主胜", "客胜"), ["主胜", "客胜"])
                policy = build_selection_policy(result)
                self.assertEqual(policy["selection_codes"], ["3", "0"])
                self.assertFalse(policy["single_allowed"])
                self._assert_consistent(policy)

    def test_combined_protection_deduplicates_and_retains_shallow_draw_cover(self):
        result = self._result((0.60, 0.15, 0.25))
        result["market_snapshot"] = _complete_market()
        result["euro_upset_similarity"] = {
            "available": True, "recommended_action": "hedge", "dominant_outcome": "away"
        }
        result["upset_potential"]["laliga_home_pump_away_over_trap"] = {"detected": True}
        result["dealer_operation_pattern"] = {"verdict": "deceptive"}
        self.assertEqual(required_protection(result, "主胜", "平局"), ["主胜", "客胜", "平局"])
        policy = build_selection_policy(result)
        self.assertEqual(policy["scenario"], "draw_protection")
        self.assertEqual(set(policy["selection_codes"]), {"3", "1", "0"})
        self.assertFalse(policy["single_allowed"])
        self._assert_consistent(policy)

    def test_market_avoid_is_consistent_for_both_sources_and_required_cover(self):
        for source in ("root", "betting_decision"):
            for protect in (False, True):
                with self.subTest(source=source, protect=protect):
                    result = self._result()
                    if source == "root":
                        result["market_avoid"] = True
                    else:
                        result["market_avoid"] = False
                        result["betting_decision"] = {"market_avoid": True}
                    if protect:
                        result["dealer_operation_pattern"] = {"verdict": "deceptive"}
                    policy = build_selection_policy(result)
                    self.assertEqual(policy["action"], "avoid")
                    self.assertTrue(policy["market_avoid"])
                    self.assertFalse(policy["single_allowed"])
                    self.assertNotIn("可单选", policy["advice"])
                    self.assertEqual(policy["selection_codes"], ["3", "1"] if protect else ["3"])
                    self._assert_consistent(policy)

    def test_nonfinite_or_incomplete_probabilities_disable_selection(self):
        for probabilities in (
            (math.nan, 0.25, 0.15),
            (0.60, math.inf, 0.15),
            (0.60, 0.25, -math.inf),
            (0.0, 0.0, 0.0),
            (1e308, 1e308, 1e308),
            (None, 0.25, 0.15),
            ("invalid", 0.25, 0.15),
        ):
            with self.subTest(probabilities=probabilities):
                policy = build_selection_policy(self._result(probabilities))
                self.assertEqual(policy["action"], "insufficient_probabilities")
                self.assertFalse(policy["available"])
                self.assertFalse(policy["single_allowed"])
                self.assertEqual(policy["minimum_selection_count"], 0)
                self.assertEqual(policy["selection_codes"], [])

    def test_probability_normalization_handles_percentages_and_negative_values(self):
        for probabilities, expected_top in (
            ((60, 25, 15), 0.60),
            (("60", "25", "15"), 0.60),
            ((0.60, -0.10, 0.40), 0.60),
        ):
            with self.subTest(probabilities=probabilities):
                policy = build_selection_policy(self._result(probabilities))
                self.assertEqual(policy["top_probability"], expected_top)
                self.assertEqual(policy["single_allowed"], probabilities != (0.60, -0.10, 0.40))
                self._assert_consistent(policy)

    def test_all_probabilities_fallback_and_blocked_precedence(self):
        result = {
            "all_probabilities": {"主胜": 60, "平局": 25, "客胜": 15},
            "final_probabilities": {},
        }
        policy = build_selection_policy(result)
        self.assertEqual(policy["selection_codes"], ["3"])
        self._assert_consistent(policy)
        result.update(prediction_blocked=True, blocked_reason="missing_market", market_avoid=True)
        policy = build_selection_policy(result)
        self.assertEqual(policy["action"], "blocked")
        self.assertEqual(policy["reasons"], ["missing_market"])
        self.assertFalse(policy["available"])
        self.assertFalse(policy["single_allowed"])
        self.assertEqual(policy["selection_codes"], [])

    def test_26141_slot14_overheat_shallow_market_forces_draw_cover(self):
        result = {
            "league_name": "美职",
            "prediction": "主胜",
            "confidence": 0.441,
            "final_probabilities": {"home_win": 0.441, "draw": 0.252, "away_win": 0.307},
            "market_snapshot": _complete_market(),
            "over_under": {"available": True, "line": 3.25, "over": 0.486, "under": 0.514},
            "upset_potential": {"index": 14},
        }

        policy = build_selection_policy(result)

        self.assertEqual(policy["action"], "triple_required")
        self.assertFalse(policy["single_allowed"])
        self.assertEqual(policy["selection_codes"], ["3", "1", "0"])
        self.assertEqual(policy["scenario"], "draw_protection")
        self.assertGreaterEqual(policy["risk_index"], 45)
        self.assertTrue(policy["favorite_overheat"])

    def test_high_upset_index_never_allows_single(self):
        result = {
            "league_name": "英超",
            "prediction": "主胜",
            "final_probabilities": {"home_win": 0.58, "draw": 0.24, "away_win": 0.18},
            "market_snapshot": _complete_market(),
            "upset_potential": {"index": 74},
        }

        policy = build_selection_policy(result)

        self.assertEqual(policy["action"], "exclude_or_cover")
        self.assertFalse(policy["single_allowed"])
        self.assertGreaterEqual(policy["minimum_selection_count"], 2)

    def test_top_probability_below_38_is_no_direction(self):
        policy = build_selection_policy(
            {
                "league_name": "英超",
                "final_probabilities": {"home_win": 0.37, "draw": 0.34, "away_win": 0.29},
                "market_snapshot": _complete_market(),
                "upset_potential": {"index": 20},
            }
        )

        self.assertEqual(policy["action"], "avoid")
        self.assertEqual(policy["selection_codes"], ["3", "1", "0"])

    def test_real_26141_snapshot_with_raw_sign_conflict_is_blocked(self):
        snapshot_path = (
            Path(__file__).resolve().parent
            / ".okooo-scraper"
            / "snapshots"
            / "runtime_only"
            / "美职"
            / "圣路易vs温哥华.json"
        )
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))

        result = build_lightweight_prediction_result(
            snapshot=snapshot,
            league_name="美职",
            league_code="runtime_only",
            home_team="圣路易",
            away_team="温哥华",
            match_date="2026-10-15",
            match_id="1324274",
        )

        self.assertTrue(result["prediction_blocked"])
        self.assertTrue(result["market_quality_gate"]["asian_source_conflicts"])
        self.assertEqual(result["selection_policy"]["selection_codes"], [])
        self.assertFalse(result["selection_policy"]["single_allowed"])


class FourteenIssuePersistenceTest(unittest.TestCase):
    def test_successful_match_is_registered_as_runtime_only(self):
        persisted = []

        class DummyPredictor:
            def __init__(self, base_dir=None):
                self.base_dir = base_dir

            def predict_match(self, **kwargs):
                return {
                    "league_code": "premier_league",
                    "league_name": "英超",
                    "home_team": "阿森纳",
                    "away_team": "切尔西",
                    "match_date": "2026-10-15",
                    "match_time": "20:00",
                    "match_id": "1324999",
                    "external_match_id": "1324999",
                    "prediction": "主胜",
                    "confidence": 0.56,
                    "final_probabilities": {"home_win": 0.56, "draw": 0.25, "away_win": 0.19},
                    "all_probabilities": {"主胜": 0.56, "平局": 0.25, "客胜": 0.19},
                    "top_scores": [["2-0", 0.14]],
                    "over_under": {"available": True, "line": 2.5, "over": 0.48, "under": 0.52},
                    "market_snapshot": _complete_market(),
                    "upset_potential": {"index": 20},
                    "runtime_profile": {},
                }

            def persist_archive_only_prediction(self, result, league_code, *, cache_params=None):
                persisted.append((dict(result), league_code, dict(cache_params or {})))
                result["persisted"] = {
                    "enabled": True,
                    "archived": True,
                    "archive_only": True,
                    "result_sync_registered": True,
                    "memory_updated": False,
                }
                return result

        issue_payload = {
            "issue": "26199",
            "notice_url": "https://example.test/26199",
            "source": "sfc",
            "warnings": [],
            "matches": [
                {
                    "issue": "26199",
                    "slot": 1,
                    "league_name": "英超",
                    "home_team": "阿森纳",
                    "away_team": "切尔西",
                    "match_date": "2026-10-15",
                    "match_time": "20:00",
                    "match_id": "1324999",
                }
            ],
        }

        with patch("domain.fourteen_issue_prediction.load_issue_matches", return_value=issue_payload), patch(
            "domain.fourteen_issue_prediction.DomainPredictor", DummyPredictor
        ), patch(
            "domain.publication.validate_for_publication", side_effect=lambda result, **kwargs: result
        ), patch(
            "domain.fourteen_issue_prediction.write_issue_markdown", return_value="isolated.md"
        ):
            report = analyze_issue(base_dir="/tmp", issue="26199", write_output=True)
            self.assertEqual(len(persisted), 1)
            no_write = analyze_issue(base_dir="/tmp", issue="26199", write_output=False)
            self.assertEqual(no_write["success_count"], 1)
            self.assertEqual(no_write["output_path"], "")
            self.assertEqual(len(persisted), 1)

        self.assertEqual(report["success_count"], 1)
        self.assertEqual(len(persisted), 1)
        payload, league_code, cache_params = persisted[0]
        self.assertEqual(league_code, "premier_league")
        self.assertEqual(payload["storage_mode"], "runtime_only")
        self.assertTrue(payload["archive_only"])
        self.assertEqual(payload["external_match_id"], "1324999")
        self.assertEqual(cache_params["issue"], "26199")

    def test_runtime_only_formal_league_registration_keeps_external_identity(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            entry = register_prediction_result_sync(
                temp_dir,
                {
                    "match_id": "1324999",
                    "external_match_id": "1324999",
                    "league_code": "premier_league",
                    "league_name": "英超",
                    "match_date": "2026-10-15",
                    "match_time": "20:00",
                    "home_team": "阿森纳",
                    "away_team": "切尔西",
                    "prediction": "主胜",
                    "confidence": 0.56,
                    "storage_mode": "runtime_only",
                },
            )

        self.assertEqual(entry["match_id"], "1324999")
        self.assertEqual(entry["teams_match_id"], "")
        self.assertEqual(entry["storage_mode"], "runtime_only")

    def test_runtime_only_formal_league_result_updates_archive_not_sot(self):
        calls = []

        class DummyResultManager:
            def __init__(self, base_dir=None):
                self.base_dir = base_dir

            def load_results(self):
                return []

            def save_result(self, *args, **kwargs):
                raise AssertionError("runtime-only 14场不得写入联赛 SoT")

            def save_runtime_only_result(self, entry, home_score, away_score, *, refresh_derivatives=True):
                if refresh_derivatives:
                    raise AssertionError("批量回填应在本轮结束刷新")
                calls.append((dict(entry), home_score, away_score))
                return {"actual_score": f"{home_score}-{away_score}", "actual_winner": "draw"}

            def _refresh_result_derivatives(self):
                return {"accuracy_refreshed": True}

        with tempfile.TemporaryDirectory() as temp_dir:
            register_prediction_result_sync(
                temp_dir,
                {
                    "match_id": "1324999",
                    "external_match_id": "1324999",
                    "league_code": "premier_league",
                    "league_name": "英超",
                    "match_date": "2026-10-15",
                    "match_time": "20:00",
                    "home_team": "阿森纳",
                    "away_team": "切尔西",
                    "prediction": "主胜",
                    "confidence": 0.56,
                    "storage_mode": "runtime_only",
                },
            )
            finished = {
                "match_id": "1324999",
                "league_code": "premier_league",
                "date": "2026-10-15",
                "home_team": "阿森纳",
                "away_team": "切尔西",
                "home_score": 1,
                "away_score": 1,
                "status": "已结束",
            }
            with patch("runtime.result_sync._fetch_match_by_match_id", return_value=finished), patch(
                "result_manager.ResultManager", DummyResultManager
            ):
                report = sync_due_prediction_results(
                    temp_dir,
                    now=datetime(2026, 10, 16, 1, 0, 0),
                    limit=10,
                )

        self.assertEqual(report["updated_count"], 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1:], (1, 1))


if __name__ == "__main__":
    unittest.main()
